# SysGuard

**Centralised Windows infrastructure monitoring for multiple computers**

SysGuard is a lightweight, self-hosted monitoring hub for Windows workstations and servers. A central FastAPI application receives periodic reports from small outbound-only Windows agents, stores metrics in SQLite and presents fleet health, resource usage and alerts in one dashboard.

## Architecture

- **Central hub:** FastAPI API, SQLite history, alert engine and web dashboard.
- **Windows agent:** lightweight Python collector installed on each monitored computer.
- **Communication:** agents initiate outbound HTTP POST requests to the hub; no inbound port is opened on monitored computers.
- **Identity:** each agent receives its own random bearer token during enrollment. Tokens are stored as SHA-256 hashes on the hub.
- **Administration:** the web dashboard and management API use HTTP Basic authentication when an administrator password is configured.

## Features

- Multi-host inventory with online/offline status and last-seen timestamps
- CPU, memory, disk capacity, uptime and hardware/OS information
- Network interface inventory and ICMP reachability checks
- Windows stopped-service inspection
- Centralised SQLite metric history
- Threshold alerts for high CPU, memory, disk usage and connectivity failures
- Per-agent credentials and authenticated report ingestion
- Lightweight agents using Python, psutil and the standard library
- API documentation at `/docs`

## Requirements

**Hub:** Python 3.10+ on a Windows or Linux machine that remains available on the network.

**Agents:** Windows 10/11 or Windows Server, Python 3.10+, and network access to the hub.

The hub can run on a modest PC. Agents report every 60 seconds by default and do not run a permanent web server.

## Run locally (single-computer mode)

For a local-only dashboard on the hub computer:

1. Install Python 3.10 or newer.
2. Clone or download this repository.
3. Double-click `run_sysguard.bat`.
4. Open **http://127.0.0.1:8765**.

The launcher creates a virtual environment, installs dependencies and starts the local server. This mode binds to loopback and is not reachable by other computers.

## Run the central hub on a private LAN

1. Install the project dependencies:

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

2. In the same PowerShell window, configure strong secrets:

```powershell
$env:SYSGUARD_ADMIN_USER = "admin"
$env:SYSGUARD_ADMIN_PASSWORD = "REPLACE-WITH-A-LONG-UNIQUE-PASSWORD"
$env:SYSGUARD_ENROLLMENT_TOKEN = "REPLACE-WITH-A-LONG-RANDOM-ENROLLMENT-SECRET"
$env:SYSGUARD_BIND_HOST = "0.0.0.0"
```

Generate random values rather than using the example strings. For example:

```powershell
[Convert]::ToBase64String([Security.Cryptography.RandomNumberGenerator]::GetBytes(32))
```

3. Start the hub:

```powershell
python -m uvicorn app.main:app --host 0.0.0.0 --port 8765
```

4. Open `http://HUB-IP:8765` from an administrator computer and sign in with the configured username and password.

5. Allow inbound TCP port 8765 only from the trusted private LAN subnet in Windows Firewall. Do not create a public internet port-forward.

**Transport security:** use HTTPS (for example, through a properly configured reverse proxy or private VPN) when reports cross an untrusted network. Plain HTTP is suitable only for a controlled, isolated LAN test because credentials and monitoring reports are not encrypted in transit.

## Install an agent on each Windows computer

On each monitored computer, copy the `agent` folder and run these commands in PowerShell:

```powershell
cd agent
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python agent.py --server http://HUB-IP:8765 --enrollment-token YOUR-ENROLLMENT-SECRET --name "Office-PC-01"
```

Use the hub's HTTPS URL instead of HTTP when TLS is configured. Enrollment exchanges the shared enrollment secret for a unique agent token. The agent stores its configuration under `%LOCALAPPDATA%\SysGuard\agent.json`.

Then start the agent:

```powershell
python agent.py
```

It sends a report every 60 seconds. To send one report and exit, use `python agent.py --once`. The agent can be configured to run at user logon or through Windows Task Scheduler for continuous monitoring.

## API

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Hub health and version |
| POST | `/api/agents/enroll` | Exchange enrollment secret for an agent token |
| POST | `/api/agents/report` | Receive an authenticated agent snapshot |
| GET | `/api/overview` | Latest snapshot, history, alerts and fleet |
| GET | `/api/systems` | Registered systems and their latest health |
| POST | `/api/collect` | Collect metrics from the hub computer |
| GET | `/api/history?limit=30` | Retrieve historical samples |
| GET | `/api/alerts` | Retrieve recent alerts |
| POST | `/api/alerts/{alert_id}/acknowledge` | Acknowledge an alert |

Interactive API documentation is available at **/docs**.

## Security model and limitations

- Agents make outbound connections only; the hub does not remotely execute commands on endpoints.
- Each agent has a separate random bearer token. The hub stores only its SHA-256 hash.
- The enrollment secret is shared by new agents; rotate it after enrolling the intended devices.
- Agent credentials are stored in the local user's SysGuard configuration file. Protect the Windows account and its files.
- Configure an administrator password before binding the hub to a network interface. The application refuses network binding without it.
- Use HTTPS or a private VPN outside a trusted isolated LAN. Do not expose the hub directly to the public internet.
- SQLite is intended for a small lab or office fleet, not a large enterprise deployment.
- SysGuard is monitoring and diagnostics software, not an RMM tool: it does not provide remote shell, remote desktop, patch deployment or arbitrary remote actions.

## Tests

```powershell
python -m pytest -q
```

## Project status

Portfolio project — multi-host foundation **version 0.2.0**.

## License

MIT
