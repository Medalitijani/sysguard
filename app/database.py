from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any

DB_PATH = Path(os.getenv("SYSGUARD_DB", "data/sysguard.db"))


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def session():
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def initialize() -> None:
    with session() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            collected_at TEXT NOT NULL,
            hostname TEXT NOT NULL,
            cpu_percent REAL NOT NULL,
            memory_percent REAL NOT NULL,
            disk_percent REAL NOT NULL,
            payload TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_snapshots_collected_at ON snapshots(collected_at DESC);
        CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            severity TEXT NOT NULL,
            title TEXT NOT NULL,
            details TEXT NOT NULL,
            fingerprint TEXT NOT NULL,
            acknowledged INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_alerts_created_at ON alerts(created_at DESC);
        """)


def save_snapshot(snapshot: dict[str, Any]) -> int:
    with session() as conn:
        cur = conn.execute(
            "INSERT INTO snapshots(collected_at,hostname,cpu_percent,memory_percent,disk_percent,payload) VALUES(?,?,?,?,?,?)",
            (snapshot["collected_at"], snapshot["hostname"], snapshot["cpu_percent"], snapshot["memory_percent"], snapshot["disk_percent"], json.dumps(snapshot)),
        )
        return int(cur.lastrowid)


def latest_snapshot() -> dict[str, Any] | None:
    with session() as conn:
        row = conn.execute("SELECT payload FROM snapshots ORDER BY id DESC LIMIT 1").fetchone()
    return json.loads(row["payload"]) if row else None


def history(limit: int = 30) -> list[dict[str, Any]]:
    with session() as conn:
        rows = conn.execute("SELECT collected_at,cpu_percent,memory_percent,disk_percent FROM snapshots ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(row) for row in reversed(rows)]


def create_alert(created_at: str, severity: str, title: str, details: str, fingerprint: str) -> None:
    with session() as conn:
        exists = conn.execute("SELECT id FROM alerts WHERE fingerprint=? AND acknowledged=0", (fingerprint,)).fetchone()
        if not exists:
            conn.execute("INSERT INTO alerts(created_at,severity,title,details,fingerprint) VALUES(?,?,?,?,?)", (created_at, severity, title, details, fingerprint))


def list_alerts(limit: int = 30) -> list[dict[str, Any]]:
    with session() as conn:
        rows = conn.execute("SELECT id,created_at,severity,title,details,acknowledged FROM alerts ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(row) for row in rows]


def acknowledge_alert(alert_id: int) -> bool:
    with session() as conn:
        cur = conn.execute("UPDATE alerts SET acknowledged=1 WHERE id=?", (alert_id,))
        return cur.rowcount > 0
