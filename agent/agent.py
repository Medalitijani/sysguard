"""Lightweight SysGuard Windows agent. Uses outbound HTTPS requests only."""
from __future__ import annotations

import argparse
import json
import os
import platform
import secrets
import socket
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil

AGENT_VERSION = "1.0.0"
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
    check = {"target": "1.1.1.1", "reachable": False, "latency_ms": None}
    ping_flag = "-n" if platform.system() == "Windows" else "-c"
    started = time.perf_counter()
    try:
        result = subprocess.run(["ping", ping_flag, "1", "-w", "1200", "1.1.1.1"], capture_output=True, timeout=2.5, check=False)
        check["reachable"] = result.returncode == 0
        if check["reachable"]:
            check["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
    except (OSError, subprocess.SubprocessError):
        pass
    services = []
    if platform.system() == "Windows":
        command = ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                   "Get-Service | Where-Object {$_.Status -ne 'Running'} | Select-Object -First 8 Name,DisplayName,Status | ConvertTo-Json -Compress"]
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=8, check=False)
            if result.returncode == 0 and result.stdout.strip():
                raw = json.loads(result.stdout)
                for item in raw if isinstance(raw, list) else [raw]:
                    services.append({"name": str(item.get("Name", "")), "display_name": str(item.get("DisplayName", "")), "status": str(item.get("Status", "Unknown"))})
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
    frequency = psutil.cpu_freq()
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
        "network_interfaces": interfaces, "network_check": check, "stopped_services": services,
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
    parser = argparse.ArgumentParser(description="SysGuard lightweight Windows monitoring agent")
    parser.add_argument("--server", help="Central SysGuard URL, for example https://monitor.example.com")
    parser.add_argument("--enrollment-token", help="One-time enrollment token configured on the hub")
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
        print(f"Enrolled {socket.gethostname()} with SysGuard hub {cfg['server_url']}")
    else:
        if not path.exists():
            parser.error("Agent is not enrolled. Supply --server and --enrollment-token first.")
        cfg = json.loads(path.read_text(encoding="utf-8"))
    interval = max(30, min(int(cfg.get("interval_seconds", DEFAULT_INTERVAL)), 3600))
    while True:
        try:
            run_once(cfg)
            print(datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "report sent")
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as exc:
            print("Report failed:", exc)
        if args.once:
            break
        time.sleep(interval)


if __name__ == "__main__":
    main()
