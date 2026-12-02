"""Lightweight Windows/local host inventory and health collection."""
from __future__ import annotations

import json
import platform
import socket
import subprocess
import time
from datetime import datetime, timezone
from typing import Any

import psutil


def _windows_services() -> list[dict[str, str]]:
    if platform.system() != "Windows":
        return []
    command = [
        "powershell", "-NoProfile", "-NonInteractive", "-Command",
        "Get-Service | Where-Object {$_.Status -ne 'Running'} | Select-Object -First 12 Name,DisplayName,Status | ConvertTo-Json -Compress",
    ]
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=8, check=False)
        if completed.returncode != 0 or not completed.stdout.strip():
            return []
        payload = json.loads(completed.stdout)
        if isinstance(payload, dict):
            payload = [payload]
        return [{"name": str(x.get("Name", "")), "display_name": str(x.get("DisplayName", "")), "status": str(x.get("Status", "Unknown"))} for x in payload]
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


def _ping_gateway() -> dict[str, Any]:
    target = "1.1.1.1"
    flag = "-n" if platform.system() == "Windows" else "-c"
    start = time.perf_counter()
    try:
        result = subprocess.run(["ping", flag, "1", "-w", "1200", target], capture_output=True, text=True, timeout=2.5, check=False)
        elapsed = round((time.perf_counter() - start) * 1000, 1)
        return {"target": target, "reachable": result.returncode == 0, "latency_ms": elapsed if result.returncode == 0 else None}
    except (OSError, subprocess.SubprocessError):
        return {"target": target, "reachable": False, "latency_ms": None}


def collect_snapshot() -> dict[str, Any]:
    cpu_percent = psutil.cpu_percent(interval=0.15)
    virtual = psutil.virtual_memory()
    disk_path = "C:\\" if platform.system() == "Windows" else "/"
    disk = psutil.disk_usage(disk_path)
    boot_time = datetime.fromtimestamp(psutil.boot_time(), tz=timezone.utc)
    interfaces = []
    stats = psutil.net_if_stats()
    addrs = psutil.net_if_addrs()
    for name, info in stats.items():
        addresses = [a.address for a in addrs.get(name, []) if a.family == socket.AF_INET]
        interfaces.append({"name": name, "is_up": info.isup, "speed_mbps": info.speed or None, "ipv4": addresses})
    cpu_freq = psutil.cpu_freq()
    return {
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "hostname": socket.gethostname(),
        "platform": platform.platform(),
        "os": platform.system(),
        "os_release": platform.release(),
        "architecture": platform.machine(),
        "processor": platform.processor() or "Unknown processor",
        "cpu_percent": cpu_percent,
        "cpu_cores": psutil.cpu_count(logical=False) or psutil.cpu_count() or 1,
        "cpu_threads": psutil.cpu_count(logical=True) or 1,
        "cpu_frequency_mhz": round(cpu_freq.current, 0) if cpu_freq else None,
        "memory_total_gb": round(virtual.total / (1024 ** 3), 2),
        "memory_used_gb": round(virtual.used / (1024 ** 3), 2),
        "memory_percent": virtual.percent,
        "disk_total_gb": round(disk.total / (1024 ** 3), 2),
        "disk_used_gb": round(disk.used / (1024 ** 3), 2),
        "disk_percent": disk.percent,
        "uptime_seconds": max(0, int(time.time() - psutil.boot_time())),
        "boot_time": boot_time.isoformat(),
        "network_interfaces": interfaces,
        "network_check": _ping_gateway(),
        "stopped_services": _windows_services(),
    }
