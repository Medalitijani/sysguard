"""Lightweight SysGuard Windows agent. Uses outbound HTTPS requests only."""
from __future__ import annotations

import argparse
import json
import logging
import os
import platform
import re
import socket
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from logging.handlers import RotatingFileHandler
from typing import Any

import psutil

AGENT_VERSION = "2.0.0"
DEFAULT_INTERVAL = 60


def config_path() -> Path:
    override = os.getenv("SYSGUARD_AGENT_CONFIG")
    if override:
        return Path(override)
    base = Path(os.getenv("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
    return base / "SysGuard" / "agent.json"


def request_json(url: str, payload: dict[str, Any], headers: dict[str, str] | None = None) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", **(headers or {})}, method="POST")
    with urllib.request.urlopen(request, timeout=12) as response:
        return json.loads(response.read().decode("utf-8"))


def default_gateway() -> str | None:
    if platform.system() != "Windows":
        return None
    command = [
        "powershell", "-NoProfile", "-NonInteractive", "-Command",
        "Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue | Sort-Object RouteMetric | Select-Object -First 1 -ExpandProperty NextHop",
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=3, check=False)
        lines = result.stdout.strip().splitlines()
        return lines[0].strip() if result.returncode == 0 and lines else None
    except (OSError, subprocess.SubprocessError):
        return None


def dns_check() -> dict[str, Any]:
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


def network_check() -> dict[str, Any]:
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
    cpu = psutil.cpu_percent(interval=0.2)
    memory = psutil.virtual_memory()
    disk_path = os.getenv("SystemDrive", "C:") + "\\" if platform.system() == "Windows" else "/"
    disk = psutil.disk_usage(disk_path)
    boot = datetime.fromtimestamp(psutil.boot_time(), tz=timezone.utc)
    interfaces = []
    for name, stats in psutil.net_if_stats().items():
        ipv4 = [item.address for item in psutil.net_if_addrs().get(name, []) if item.family == socket.AF_INET]
        interfaces.append({"name": name, "is_up": stats.isup, "speed_mbps": stats.speed or None, "ipv4": ipv4})
    check = network_check()
    gateway = default_gateway()
    dns = dns_check()
    services = []
    if platform.system() == "Windows":
        command = ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                   "Get-CimInstance Win32_Service | Where-Object {$_.StartMode -eq 'Auto' -and $_.State -ne 'Running'} | Select-Object Name,DisplayName,State | ConvertTo-Json -Compress"]
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=8, check=False)
            if result.returncode == 0 and result.stdout.strip():
                raw = json.loads(result.stdout)
                for item in raw if isinstance(raw, list) else [raw]:
                    services.append({"name": str(item.get("Name", "")), "display_name": str(item.get("DisplayName", "")), "status": str(item.get("State", item.get("Status", "Unknown")))})
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
    frequency = psutil.cpu_freq()
    network_io = _network_io_rates()
    return {
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "hostname": socket.gethostname(), "platform": platform.platform(),
        "os": platform.system(), "os_release": platform.release(), "architecture": platform.machine(),
        "processor": platform.processor() or "Unknown processor",
        "cpu_percent": cpu, "cpu_cores": psutil.cpu_count(logical=False) or psutil.cpu_count() or 1,
        "cpu_threads": psutil.cpu_count(logical=True) or 1,
        "cpu_frequency_mhz": round(frequency.current, 0) if frequency else None,
        "memory_total_gb": round(memory.total / (1024 ** 3), 2),
        "memory_used_gb": round(memory.used / (1024 ** 3), 2), "memory_percent": memory.percent,
        "disk_total_gb": round(disk.total / (1024 ** 3), 2),
        "disk_used_gb": round(disk.used / (1024 ** 3), 2), "disk_percent": disk.percent,
        "uptime_seconds": max(0, int(time.time() - psutil.boot_time())), "boot_time": boot.isoformat(),
        "network_interfaces": interfaces, "network_io": network_io, "network_check": check, "default_gateway": gateway, "dns_check": dns, "stopped_services": services,
    }


def enroll(server: str, enrollment_token: str, display_name: str | None) -> dict[str, str]:
    result = request_json(server.rstrip("/") + "/api/agents/enroll",
                          {"hostname": socket.gethostname(), "display_name": display_name, "agent_version": AGENT_VERSION},
                          {"X-Enrollment-Token": enrollment_token})
    cfg = {"server_url": server.rstrip("/"), "agent_id": result["agent_id"], "agent_token": result["agent_token"],
           "interval_seconds": int(result.get("interval_seconds", DEFAULT_INTERVAL))}
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return cfg


def run_once(cfg: dict[str, str]) -> None:
    snapshot = collect_snapshot()
    request_json(cfg["server_url"] + "/api/agents/report", snapshot,
                 {"Authorization": "Bearer " + cfg["agent_token"]})


def main() -> None:
    log_dir = config_path().parent / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            logging.StreamHandler(),
            RotatingFileHandler(log_dir / "agent.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"),
        ],
    )
    logger = logging.getLogger("sysguard.agent")
    parser = argparse.ArgumentParser(description="SysGuard lightweight Windows monitoring agent")
    parser.add_argument("--server", help="Central SysGuard URL, for example https://monitor.example.com")
    parser.add_argument("--enrollment-token", help="Shared enrollment secret configured on the hub")
    parser.add_argument("--name", help="Optional friendly name shown in the dashboard")
    parser.add_argument("--once", action="store_true", help="Collect and send one report, then exit")
    parser.add_argument("--interval", type=int, default=DEFAULT_INTERVAL, help="Reporting interval in seconds (30–3600)")
    args = parser.parse_args()
    path = config_path()
    if args.server or args.enrollment_token:
        if not args.server or not args.enrollment_token:
            parser.error("--server and --enrollment-token must be supplied together")
        cfg = enroll(args.server, args.enrollment_token, args.name)
        cfg["interval_seconds"] = max(30, min(args.interval, 3600))
        path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        logger.info("Enrolled %s with SysGuard hub %s", socket.gethostname(), cfg["server_url"])
    else:
        if not path.exists():
            parser.error("Agent is not enrolled. Supply --server and --enrollment-token first.")
        cfg = json.loads(path.read_text(encoding="utf-8"))
    interval = max(30, min(int(cfg.get("interval_seconds", DEFAULT_INTERVAL)), 3600))
    while True:
        try:
            run_once(cfg)
            logger.info("Monitoring report sent")
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as exc:
            logger.warning("Report failed: %s", exc)
        if args.once:
            break
        time.sleep(interval)


if __name__ == "__main__":
    main()
