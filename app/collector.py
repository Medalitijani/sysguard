"""Lightweight Windows/local host inventory and health collection."""
from __future__ import annotations

import json
import platform
import re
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
        "Get-CimInstance Win32_Service | Where-Object {$_.StartMode -eq 'Auto' -and $_.State -ne 'Running'} | Select-Object Name,DisplayName,State | ConvertTo-Json -Compress",
    ]
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=8, check=False)
        if completed.returncode != 0 or not completed.stdout.strip():
            return []
        payload = json.loads(completed.stdout)
        if isinstance(payload, dict):
            payload = [payload]
        return [{"name": str(x.get("Name", "")), "display_name": str(x.get("DisplayName", "")), "status": str(x.get("State", x.get("Status", "Unknown")))} for x in payload]
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


def _default_gateway() -> str | None:
    if platform.system() != "Windows":
        return None
    command = [
        "powershell", "-NoProfile", "-NonInteractive", "-Command",
        "Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue | Sort-Object RouteMetric | Select-Object -First 1 -ExpandProperty NextHop",
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=3, check=False)
        value = result.stdout.strip().splitlines()
        return value[0].strip() if result.returncode == 0 and value else None
    except (OSError, subprocess.SubprocessError):
        return None


def _dns_check() -> dict[str, Any]:
    hostname = "example.com"
    started = time.perf_counter()
    if platform.system() == "Windows":
        command = [
            "powershell", "-NoProfile", "-NonInteractive", "-Command",
            "try { Resolve-DnsName -Name example.com -Type A -DnsOnly -ErrorAction Stop | Select-Object -First 1 -ExpandProperty IPAddress } catch { exit 1 }",
        ]
    else:
        command = ["getent", "ahosts", hostname]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=3, check=False)
        resolved = result.returncode == 0 and bool(result.stdout.strip())
        return {"hostname": hostname, "resolved": resolved, "latency_ms": round((time.perf_counter() - started) * 1000, 1) if resolved else None}
    except (OSError, subprocess.SubprocessError):
        return {"hostname": hostname, "resolved": False, "latency_ms": None}


def _ping_gateway() -> dict[str, Any]:
    target = "1.1.1.1"
    windows = platform.system() == "Windows"
    command = ["ping", "-n", "3", "-w", "1000", target] if windows else ["ping", "-c", "3", "-W", "1", target]
    started = time.perf_counter()
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=4.5, check=False)
        output = result.stdout + result.stderr
        match = re.search(r"Received\s*=\s*(\d+)", output, re.IGNORECASE) if windows else re.search(r"(\d+)\s+received", output, re.IGNORECASE)
        received = int(match.group(1)) if match else (3 if result.returncode == 0 else 0)
        loss = round((3 - min(3, received)) / 3 * 100, 1)
        reachable = received > 0
        elapsed = round((time.perf_counter() - started) * 1000 / max(1, received), 1) if reachable else None
        average = re.search(r"Average\s*=\s*([\d.]+)\s*ms", output, re.IGNORECASE) if windows else re.search(r"=\s*[\d.]+/([\d.]+)/", output)
        latency = float(average.group(1)) if average else elapsed
        return {"target": target, "reachable": reachable, "latency_ms": latency, "packet_loss_percent": loss, "packets_sent": 3, "packets_received": received}
    except (OSError, subprocess.SubprocessError):
        return {"target": target, "reachable": False, "latency_ms": None, "packet_loss_percent": 100.0, "packets_sent": 3, "packets_received": 0}


_last_network_io: tuple[float, int, int] | None = None


def _network_io_rates() -> dict[str, Any]:
    global _last_network_io
    counters = psutil.net_io_counters()
    now = time.monotonic()
    sent, received = int(counters.bytes_sent), int(counters.bytes_recv)
    upload = download = None
    if _last_network_io:
        previous_time, previous_sent, previous_received = _last_network_io
        elapsed = max(0.001, now - previous_time)
        upload = round(max(0, sent - previous_sent) / elapsed, 1)
        download = round(max(0, received - previous_received) / elapsed, 1)
    _last_network_io = (now, sent, received)
    return {
        "bytes_sent": sent,
        "bytes_received": received,
        "upload_bytes_per_sec": upload,
        "download_bytes_per_sec": download,
    }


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
    network_io = _network_io_rates()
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
        "network_io": network_io,
        "network_check": _ping_gateway(),
        "default_gateway": _default_gateway(),
        "dns_check": _dns_check(),
        "stopped_services": _windows_services(),
    }
