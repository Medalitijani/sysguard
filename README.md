# SysGuard

**Local-first Windows infrastructure monitoring dashboard** built with Python, FastAPI, SQLite, psutil and PowerShell.

SysGuard collects health metrics from the machine on which it runs and presents them in a lightweight web dashboard. It is designed as a practical systems-administration portfolio project and runs locally rather than requiring a hosted monitoring service.

## Features
- CPU, memory, disk and uptime metrics
- Host and operating-system inventory
- Network interface inventory and connectivity check
- Windows service status overview
- Threshold-based alerts with acknowledgement
- SQLite history for metric snapshots
- FastAPI JSON endpoints and interactive dashboard

## Requirements
- Windows 10/11 (recommended for the PowerShell service collector)
- Python 3.10 or newer

## Quick start (Windows PowerShell)
```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Then open **http://127.0.0.1:8000**. Keep the server bound to `127.0.0.1` unless you have deliberately configured network access and authentication.

## Run tests
```powershell
python -m pytest -q
```

## API
- `GET /api/health` — application health
- `GET /api/overview` — latest snapshot, recent history and alerts
- `GET /api/systems` — monitored host summary
- `POST /api/collect` — run a fresh host metrics collection
- `GET /api/history` — recent metric history
- `GET /api/alerts` — recent alerts
- `POST /api/alerts/{alert_id}/acknowledge` — acknowledge an alert
- `GET /docs` — interactive API documentation

## Configuration
Copy `.env.example` to `.env` to set `SYSGUARD_DB`, the SQLite database path. The default is `data/sysguard.db`.

## Notes and limitations
SysGuard is an educational portfolio demonstration, not an enterprise monitoring or security product. It does not provide authentication, remote fleet management, alert delivery, or tamper-resistant auditing. Keep it on localhost and do not expose it directly to the public internet.

**Version:** 0.1.0  
**License:** MIT
