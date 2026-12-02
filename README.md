# SysGuard

**Local-first Windows infrastructure monitoring and diagnostics**

SysGuard is a lightweight monitoring dashboard that collects health indicators from the workstation it runs on. It is designed as a practical systems-administration portfolio project: simple to run, transparent about what it checks, and intentionally local-first.

## Features

- CPU utilization, physical memory, disk capacity and system uptime
- Hostname, operating system, processor and network-interface inventory
- ICMP reachability check to `1.1.1.1` with measured response time
- Windows service inspection (stopped services)
- Resource history persisted in SQLite
- Threshold alerts for high CPU, memory, disk usage and connectivity failures
- Responsive browser dashboard and documented FastAPI endpoints
- Read-only PowerShell inventory script for exporting a Windows host report

## Technology

Python · FastAPI · psutil · SQLite · PowerShell · HTML · CSS · JavaScript · pytest

## Run on Windows

1. Install Python 3.10 or newer.
2. Download or clone this repository.
3. Double-click `run_sysguard.bat`.
4. Open **http://127.0.0.1:8765** in your browser.

The launcher creates a virtual environment, installs the dependencies and starts the local server.

## Run manually

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

Then open http://127.0.0.1:8765.

## API

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Application health and version |
| GET | `/api/overview` | Latest snapshot, recent history and alerts |
| GET | `/api/systems` | Monitored host summary |
| POST | `/api/collect` | Run a fresh metrics collection |
| GET | `/api/history?limit=30` | Retrieve up to 120 historical samples |
| GET | `/api/alerts` | Retrieve recent alerts |
| POST | `/api/alerts/{alert_id}/acknowledge` | Acknowledge an alert |

Interactive API documentation is available at **/docs** while the local server is running.

## Windows inventory script

The standalone PowerShell collector exports a JSON inventory report:

```powershell
.\scripts\collect_windows.ps1
```

By default, the report is written to `reports/windows-inventory.json`. The script is read-only: it does not modify services, accounts, firewall rules, registry settings or system configuration.

## Tests

```powershell
python -m pytest -q
```

The test suite covers API health, dashboard delivery and the history response shape.

## Data and security

- Monitoring data is stored locally in `data/sysguard.db`.
- Local database and report files are excluded from Git.
- The server binds to `127.0.0.1` by default. Do not expose this demo directly to the public internet; it has no authentication or remote-access controls.
- The connectivity check uses an ICMP ping to `1.1.1.1`; a failed ping can also reflect network policy or ICMP filtering, not only a complete internet outage.

## Project status

Portfolio demonstration — version **0.1.0**.

## License

MIT
