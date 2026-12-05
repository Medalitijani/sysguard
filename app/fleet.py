"""Multi-host agent registry and snapshot storage."""
from __future__ import annotations

import hashlib
import json
import math
import secrets
from datetime import datetime, timezone
from typing import Any

from . import database


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def initialize() -> None:
    with database.session() as conn:
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(snapshots)")}
        if "agent_id" not in columns:
            conn.execute("ALTER TABLE snapshots ADD COLUMN agent_id TEXT")
        conn.execute("""CREATE TABLE IF NOT EXISTS agents (
            agent_id TEXT PRIMARY KEY,
            hostname TEXT NOT NULL,
            display_name TEXT NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            registered_at TEXT NOT NULL,
            last_seen TEXT,
            enabled INTEGER NOT NULL DEFAULT 1,
            agent_version TEXT NOT NULL DEFAULT '1.0.0',
            cpu_threshold REAL NOT NULL DEFAULT 90,
            memory_threshold REAL NOT NULL DEFAULT 90,
            disk_threshold REAL NOT NULL DEFAULT 90
        )""")
        agent_columns = {row["name"] for row in conn.execute("PRAGMA table_info(agents)")}
        for column in ("cpu_threshold", "memory_threshold", "disk_threshold"):
            if column not in agent_columns:
                conn.execute(f"ALTER TABLE agents ADD COLUMN {column} REAL NOT NULL DEFAULT 90")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_snapshots_agent_id ON snapshots(agent_id, id DESC)")


def register_agent(hostname: str, display_name: str | None, agent_version: str) -> dict[str, str]:
    agent_id = secrets.token_urlsafe(18)
    token = secrets.token_urlsafe(36)
    now = datetime.now(timezone.utc).isoformat()
    label = (display_name or hostname).strip()[:80] or hostname
    with database.session() as conn:
        conn.execute(
            "INSERT INTO agents(agent_id,hostname,display_name,token_hash,registered_at,agent_version) VALUES(?,?,?,?,?,?)",
            (agent_id, hostname[:255], label, _hash_token(token), now, agent_version[:32]),
        )
    return {"agent_id": agent_id, "agent_token": token, "registered_at": now}


def authenticate_agent(token: str) -> dict[str, Any] | None:
    with database.session() as conn:
        row = conn.execute(
            "SELECT agent_id,hostname,display_name,enabled FROM agents WHERE token_hash=?",
            (_hash_token(token),),
        ).fetchone()
    if not row or not row["enabled"]:
        return None
    return dict(row)


def save_agent_snapshot(agent: dict[str, Any], snapshot: dict[str, Any]) -> int:
    now = datetime.now(timezone.utc).isoformat()
    payload = dict(snapshot)
    payload["hostname"] = agent["hostname"]
    payload["agent_id"] = agent["agent_id"]
    payload["collected_at"] = payload.get("collected_at") or now
    required = ("cpu_percent", "memory_percent", "disk_percent")
    if any(key not in payload for key in required):
        raise ValueError("Snapshot is missing required resource metrics")

    metrics: dict[str, float] = {}
    for key in required:
        value = payload[key]
        if isinstance(value, bool):
            raise ValueError(f"{key} must be a number between 0 and 100")
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{key} must be a number between 0 and 100") from exc
        if not math.isfinite(number) or not 0 <= number <= 100:
            raise ValueError(f"{key} must be a finite number between 0 and 100")
        metrics[key] = number

    with database.session() as conn:
        cur = conn.execute(
            """INSERT INTO snapshots(collected_at,hostname,cpu_percent,memory_percent,disk_percent,payload,agent_id)
               VALUES(?,?,?,?,?,?,?)""",
            (payload["collected_at"], agent["hostname"], metrics["cpu_percent"],
             metrics["memory_percent"], metrics["disk_percent"], json.dumps(payload), agent["agent_id"]),
        )
        conn.execute("UPDATE agents SET last_seen=? WHERE agent_id=?", (now, agent["agent_id"]))
        return int(cur.lastrowid)


def latest_snapshot() -> dict[str, Any] | None:
    """Return the newest snapshot reported by a registered agent, if any."""
    with database.session() as conn:
        row = conn.execute(
            "SELECT payload FROM snapshots WHERE agent_id IS NOT NULL ORDER BY id DESC LIMIT 1"
        ).fetchone()
    return json.loads(row["payload"]) if row else None


def list_systems(online_seconds: int = 180) -> list[dict[str, Any]]:
    with database.session() as conn:
        rows = conn.execute("""
            SELECT a.agent_id,a.hostname,a.display_name,a.registered_at,a.last_seen,a.enabled,
                   a.cpu_threshold,a.memory_threshold,a.disk_threshold,s.payload
            FROM agents a
            LEFT JOIN snapshots s ON s.id=(
                SELECT id FROM snapshots WHERE agent_id=a.agent_id ORDER BY id DESC LIMIT 1
            )
            ORDER BY a.display_name COLLATE NOCASE
        """).fetchall()
    now = datetime.now(timezone.utc)
    systems = []
    for row in rows:
        snapshot = json.loads(row["payload"]) if row["payload"] else None
        last_seen = row["last_seen"]
        try:
            age = (now - datetime.fromisoformat(last_seen)).total_seconds() if last_seen else None
        except ValueError:
            age = None
        status = "disabled" if not row["enabled"] else ("online" if age is not None and age <= online_seconds else "offline")
        systems.append({
            "id": row["agent_id"], "agent_id": row["agent_id"], "hostname": row["hostname"],
            "display_name": row["display_name"], "status": status, "last_seen": last_seen,
            "registered_at": row["registered_at"],
            "thresholds": {"cpu": row["cpu_threshold"], "memory": row["memory_threshold"], "disk": row["disk_threshold"]},
            "cpu_percent": snapshot.get("cpu_percent") if snapshot else None,
            "memory_percent": snapshot.get("memory_percent") if snapshot else None,
            "disk_percent": snapshot.get("disk_percent") if snapshot else None,
            "platform": (str(snapshot.get("os") or "Unknown") + " " + str(snapshot.get("os_release") or "")) if snapshot else "Waiting for first report",
            "snapshot": snapshot,
        })
    return systems


def history_for_agent(agent_id: str, limit: int = 24) -> list[dict[str, Any]]:
    with database.session() as conn:
        rows = conn.execute(
            "SELECT collected_at,cpu_percent,memory_percent,disk_percent FROM snapshots WHERE agent_id=? ORDER BY id DESC LIMIT ?",
            (agent_id, max(1, min(limit, 120))),
        ).fetchall()
    return [dict(row) for row in reversed(rows)]


def disable_agent(agent_id: str) -> bool:
    """Revoke an agent credential without deleting its historical reports."""
    with database.session() as conn:
        cur = conn.execute("UPDATE agents SET enabled=0 WHERE agent_id=? AND enabled=1", (agent_id,))
        return cur.rowcount > 0


def thresholds_for_agent(agent_id: str | None) -> dict[str, float]:
    defaults = {"cpu": 90.0, "memory": 90.0, "disk": 90.0}
    if not agent_id:
        return defaults
    with database.session() as conn:
        row = conn.execute(
            "SELECT cpu_threshold,memory_threshold,disk_threshold FROM agents WHERE agent_id=?",
            (agent_id,),
        ).fetchone()
    if not row:
        return defaults
    return {"cpu": row["cpu_threshold"], "memory": row["memory_threshold"], "disk": row["disk_threshold"]}


def update_thresholds(agent_id: str, values: dict[str, Any]) -> dict[str, float] | None:
    columns = {"cpu": "cpu_threshold", "memory": "memory_threshold", "disk": "disk_threshold"}
    updates: dict[str, float] = {}
    for key, column in columns.items():
        if key not in values:
            continue
        value = values[key]
        if isinstance(value, bool):
            raise ValueError(f"{key} threshold must be between 1 and 100")
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{key} threshold must be between 1 and 100") from exc
        if not math.isfinite(number) or not 1 <= number <= 100:
            raise ValueError(f"{key} threshold must be between 1 and 100")
        updates[column] = number
    if not updates:
        raise ValueError("Provide at least one threshold: cpu, memory or disk")
    assignments = ",".join(f"{column}=?" for column in updates)
    with database.session() as conn:
        cur = conn.execute(
            f"UPDATE agents SET {assignments} WHERE agent_id=?",
            (*updates.values(), agent_id),
        )
        if cur.rowcount == 0:
            return None
    return thresholds_for_agent(agent_id)
