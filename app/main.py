from __future__ import annotations

import hashlib
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import database
from .collector import collect_snapshot

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
APP_VERSION = "0.1.0"


@asynccontextmanager
async def lifespan(_: FastAPI):
    database.initialize()
    if database.latest_snapshot() is None:
        snapshot = collect_snapshot()
        database.save_snapshot(snapshot)
        evaluate_alerts(snapshot)
    yield


app = FastAPI(
    title="SysGuard API",
    description="Local-first Windows infrastructure monitoring and diagnostics.",
    version=APP_VERSION,
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def evaluate_alerts(snapshot: dict[str, Any]) -> None:
    now = snapshot["collected_at"]
    rules = [
        (snapshot["cpu_percent"] >= 90, "warning", "High CPU usage", f"CPU utilization is {snapshot['cpu_percent']}%.", "cpu-high"),
        (snapshot["memory_percent"] >= 90, "warning", "High memory usage", f"Memory utilization is {snapshot['memory_percent']}%.", "memory-high"),
        (snapshot["disk_percent"] >= 90, "critical", "Low disk capacity", f"System disk utilization is {snapshot['disk_percent']}%.", "disk-critical"),
        (not snapshot["network_check"]["reachable"], "warning", "Connectivity check failed", f"No response received from {snapshot['network_check']['target']}.", "network-check-failed"),
    ]
    for condition, severity, title, details, key in rules:
        if condition:
            fingerprint = hashlib.sha256(f"{snapshot['hostname']}:{key}".encode()).hexdigest()[:24]
            database.create_alert(now, severity, title, details, fingerprint)
    for service in snapshot.get("stopped_services", []):
        title = f"Stopped service: {service['display_name'] or service['name']}"
        fingerprint = hashlib.sha256(f"{snapshot['hostname']}:service:{service['name']}".encode()).hexdigest()[:24]
        database.create_alert(now, "warning", title, f"Windows service {service['name']} is {service['status']}.", fingerprint)


@app.get("/", include_in_schema=False)
def dashboard() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "SysGuard", "version": APP_VERSION}


@app.get("/api/overview")
def overview() -> dict[str, Any]:
    return {"snapshot": database.latest_snapshot(), "history": database.history(24), "alerts": database.list_alerts(8)}


@app.get("/api/systems")
def systems() -> list[dict[str, Any]]:
    snapshot = database.latest_snapshot()
    if not snapshot:
        return []
    return [{
        "id": snapshot["hostname"], "hostname": snapshot["hostname"], "platform": snapshot["platform"],
        "status": "online", "last_seen": snapshot["collected_at"],
        "cpu_percent": snapshot["cpu_percent"], "memory_percent": snapshot["memory_percent"], "disk_percent": snapshot["disk_percent"],
    }]


@app.post("/api/collect")
def collect() -> dict[str, Any]:
    snapshot = collect_snapshot()
    database.save_snapshot(snapshot)
    evaluate_alerts(snapshot)
    return snapshot


@app.get("/api/history")
def get_history(limit: int = 30) -> list[dict[str, Any]]:
    return database.history(max(1, min(limit, 120)))


@app.get("/api/alerts")
def alerts() -> list[dict[str, Any]]:
    return database.list_alerts(50)


@app.post("/api/alerts/{alert_id}/acknowledge")
def acknowledge(alert_id: int) -> dict[str, bool]:
    if not database.acknowledge_alert(alert_id):
        raise HTTPException(status_code=404, detail="Alert not found")
    return {"success": True}
