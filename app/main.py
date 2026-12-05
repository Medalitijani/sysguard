from __future__ import annotations

import asyncio
import csv
import io
import hashlib
import logging
import os
import secrets
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles

from . import database, fleet
from .collector import collect_snapshot

STATIC_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "static"
APP_VERSION = "2.0.0"
logger = logging.getLogger("sysguard")
security = HTTPBasic(auto_error=False)


async def _periodic_local_collection(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=60)
            break
        except asyncio.TimeoutError:
            pass
        try:
            snapshot = await asyncio.to_thread(collect_snapshot)
            await asyncio.to_thread(database.save_snapshot, snapshot)
            await asyncio.to_thread(evaluate_alerts, snapshot)
        except Exception:
            logger.exception("Scheduled local monitoring collection failed")


@asynccontextmanager
async def lifespan(_: FastAPI):
    bind_host = os.getenv("SYSGUARD_BIND_HOST", "127.0.0.1")
    if bind_host not in {"127.0.0.1", "localhost", "::1"} and not os.getenv("SYSGUARD_ADMIN_PASSWORD"):
        raise RuntimeError("Set SYSGUARD_ADMIN_PASSWORD before exposing the SysGuard hub to the network.")
    database.initialize()
    fleet.initialize()
    try:
        retention_days = int(os.getenv('SYSGUARD_RETENTION_DAYS', '180'))
    except ValueError:
        retention_days = 180
    database.prune_history(retention_days)
    if database.latest_snapshot() is None:
        snapshot = collect_snapshot()
        database.save_snapshot(snapshot)
        evaluate_alerts(snapshot)
    stop_event = asyncio.Event()
    collector_task = asyncio.create_task(_periodic_local_collection(stop_event))
    try:
        yield
    finally:
        stop_event.set()
        await collector_task


app = FastAPI(
    title="SysGuard API",
    description="Centralised Windows infrastructure monitoring with authenticated lightweight agents.",
    version=APP_VERSION,
)
app.router.lifespan_context = lifespan
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def require_admin(credentials: HTTPBasicCredentials | None = Depends(security)) -> None:
    expected = os.getenv("SYSGUARD_ADMIN_PASSWORD")
    if not expected:
        return
    supplied = credentials.password if credentials else ""
    username_ok = secrets.compare_digest(credentials.username if credentials else "", os.getenv("SYSGUARD_ADMIN_USER", "admin"))
    password_ok = secrets.compare_digest(supplied, expected)
    if not (username_ok and password_ok):
        raise HTTPException(status_code=401, detail="Administrator authentication required", headers={"WWW-Authenticate": "Basic"})


def _fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:24]


def evaluate_alerts(snapshot: dict[str, Any]) -> None:
    now = snapshot.get("collected_at") or datetime.now(timezone.utc).isoformat()
    hostname = str(snapshot.get("hostname", "Unknown host"))
    thresholds = fleet.thresholds_for_agent(snapshot.get("agent_id"))
    network = snapshot.get("network_check") if isinstance(snapshot.get("network_check"), dict) else {}
    dns = snapshot.get("dns_check") if isinstance(snapshot.get("dns_check"), dict) else {}
    rules = [
        (snapshot.get("cpu_percent", 0) >= thresholds["cpu"], "warning", "High CPU usage", f"CPU utilization is {snapshot.get('cpu_percent', 0)}% (threshold {thresholds['cpu']}%).", "cpu-high"),
        (snapshot.get("memory_percent", 0) >= thresholds["memory"], "warning", "High memory usage", f"Memory utilization is {snapshot.get('memory_percent', 0)}% (threshold {thresholds['memory']}%).", "memory-high"),
        (snapshot.get("disk_percent", 0) >= thresholds["disk"], "critical", "Low disk capacity", f"System disk utilization is {snapshot.get('disk_percent', 0)}% (threshold {thresholds['disk']}%).", "disk-critical"),
        (not network.get("reachable", True) and not dns.get("resolved", False), "warning", "Connectivity check failed", "Both external ICMP reachability and DNS resolution are failing.", "network-check-failed"),
    ]
    for condition, severity, title, details, key in rules:
        fingerprint = _fingerprint(f"{hostname}:{key}")
        if condition:
            database.create_alert(now, severity, f"{hostname}: {title}", details, fingerprint)
        else:
            database.resolve_alert(fingerprint, now)

    active_services = set()
    services = snapshot.get("stopped_services", [])
    if not isinstance(services, list):
        services = []
    for service in services:
        if not isinstance(service, dict):
            continue
        name = str(service.get("name", "")).strip()
        if not name:
            continue
        fingerprint = f"service:{hostname}:{name}"
        active_services.add(fingerprint)
        title = f"{hostname}: Stopped service: {service.get('display_name') or name}"
        database.create_alert(now, "warning", title, f"Windows service {name} is {service.get('status', 'stopped')}.", fingerprint)
    with database.session() as conn:
        rows = conn.execute(
            "SELECT fingerprint FROM alerts WHERE fingerprint LIKE ? AND status IN ('open','acknowledged')",
            (f"service:{hostname}:%",),
        ).fetchall()
    for row in rows:
        if row["fingerprint"] not in active_services:
            database.resolve_alert(row["fingerprint"], now)


def sync_offline_alerts() -> None:
    now = datetime.now(timezone.utc).isoformat()
    for system in fleet.list_systems():
        fingerprint = _fingerprint(f"{system['agent_id']}:agent-offline")
        if system["status"] == "offline":
            database.create_alert(
                now, "critical", f"{system['display_name']}: Agent offline",
                f"No heartbeat received since {system.get('last_seen') or 'registration'}.",
                fingerprint,
            )
        else:
            database.resolve_alert(fingerprint, now)


@app.get("/", include_in_schema=False, dependencies=[Depends(require_admin)])
def dashboard() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "SysGuard", "version": APP_VERSION}


@app.post("/api/agents/enroll")
def enroll_agent(payload: dict[str, Any], x_enrollment_token: str | None = Header(default=None)) -> dict[str, Any]:
    expected = os.getenv("SYSGUARD_ENROLLMENT_TOKEN")
    if not expected:
        raise HTTPException(status_code=503, detail="Agent enrollment is not configured on this hub")
    if not x_enrollment_token or not secrets.compare_digest(x_enrollment_token, expected):
        raise HTTPException(status_code=401, detail="Invalid enrollment token")
    hostname = str(payload.get("hostname", "")).strip()
    if not hostname or len(hostname) > 255:
        raise HTTPException(status_code=422, detail="A valid hostname is required")
    try:
        registered = fleet.register_agent(hostname, payload.get("display_name"), str(payload.get("agent_version", "unknown")))
    except Exception as exc:
        raise HTTPException(status_code=409, detail="Could not register this agent") from exc
    return {**registered, "interval_seconds": 60}


@app.post("/api/agents/report")
def receive_agent_report(payload: dict[str, Any], authorization: str | None = Header(default=None)) -> dict[str, Any]:
    scheme, _, token = (authorization or "").partition(" ")
    agent = fleet.authenticate_agent(token) if scheme.lower() == "bearer" and token else None
    if not agent:
        raise HTTPException(status_code=401, detail="Invalid or disabled agent token")
    try:
        fleet.save_agent_snapshot(agent, payload)
    except (TypeError, ValueError, KeyError) as exc:
        raise HTTPException(status_code=422, detail="Invalid monitoring snapshot") from exc
    snapshot = dict(payload)
    snapshot["hostname"] = agent["hostname"]
    snapshot["agent_id"] = agent["agent_id"]
    snapshot.setdefault("collected_at", "")
    for key in ("cpu_percent", "memory_percent", "disk_percent"):
        snapshot[key] = float(snapshot[key])
    evaluate_alerts(snapshot)
    return {"accepted": True, "agent_id": agent["agent_id"]}


@app.get("/api/overview", dependencies=[Depends(require_admin)])
def overview() -> dict[str, Any]:
    sync_offline_alerts()
    systems = fleet.list_systems()
    # Prefer the newest remote-agent report; fall back to the local hub snapshot.
    snapshot = fleet.latest_snapshot() or database.latest_snapshot()
    if snapshot and snapshot.get("agent_id"):
        snapshot["thresholds"] = fleet.thresholds_for_agent(snapshot["agent_id"])
    history = fleet.history_for_agent(snapshot["agent_id"], 24) if snapshot and snapshot.get("agent_id") else database.history(24)
    return {"snapshot": snapshot, "history": history, "alerts": database.list_alerts(8), "systems": systems}


@app.get("/api/systems", dependencies=[Depends(require_admin)])
def systems() -> list[dict[str, Any]]:
    sync_offline_alerts()
    registered = fleet.list_systems()
    if registered:
        return registered
    snapshot = database.latest_snapshot()
    if not snapshot:
        return []
    return [{
        "id": snapshot["hostname"], "hostname": snapshot["hostname"], "display_name": snapshot["hostname"],
        "platform": snapshot["platform"], "status": "online", "last_seen": snapshot["collected_at"],
        "cpu_percent": snapshot["cpu_percent"], "memory_percent": snapshot["memory_percent"], "disk_percent": snapshot["disk_percent"],
    }]


@app.post("/api/collect", dependencies=[Depends(require_admin)])
def collect() -> dict[str, Any]:
    snapshot = collect_snapshot()
    database.save_snapshot(snapshot)
    evaluate_alerts(snapshot)
    return snapshot


@app.get("/api/history", dependencies=[Depends(require_admin)])
def get_history(limit: int = 30) -> list[dict[str, Any]]:
    return database.history(max(1, min(limit, 120)))


@app.get("/api/alerts", dependencies=[Depends(require_admin)])
def alerts() -> list[dict[str, Any]]:
    return database.list_alerts(50)


@app.post("/api/alerts/{alert_id}/acknowledge", dependencies=[Depends(require_admin)])
def acknowledge(alert_id: int) -> dict[str, bool]:
    if not database.acknowledge_alert(alert_id):
        raise HTTPException(status_code=404, detail="Alert not found")
    return {"success": True}


@app.post("/api/agents/{agent_id}/disable", dependencies=[Depends(require_admin)])
def disable_agent(agent_id: str) -> dict[str, bool]:
    if not fleet.disable_agent(agent_id):
        raise HTTPException(status_code=404, detail="Agent not found or already disabled")
    return {"success": True}


@app.patch("/api/agents/{agent_id}/thresholds", dependencies=[Depends(require_admin)])
def set_agent_thresholds(agent_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        thresholds = fleet.update_thresholds(agent_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if thresholds is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return {"agent_id": agent_id, "thresholds": thresholds}


@app.get("/api/export/snapshots.csv", dependencies=[Depends(require_admin)])
def export_snapshots_csv(limit: int = 500000) -> Response:
    rows = database.export_snapshots(limit)
    output = io.StringIO()
    fields = ["id", "collected_at", "hostname", "cpu_percent", "memory_percent", "disk_percent", "agent_id"]
    writer = csv.DictWriter(output, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="sysguard-monitoring-history.csv"'},
    )
