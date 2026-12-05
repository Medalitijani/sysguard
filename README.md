# SysGuard 2.0

**Lightweight Windows infrastructure monitoring for workstations and small office fleets.**

SysGuard collects host health and network diagnostics from Windows computers, stores the results in SQLite, tracks alert lifecycles and presents the fleet in a browser dashboard. It is designed for small labs and offices, with a deliberately modest resource footprint.

## What is included

- Windows desktop hub with a local web dashboard
- Optional central hub mode for a trusted private LAN
- Separate lightweight Windows agent for monitored computers
- CPU, memory, disk, uptime, OS and hardware inventory
- Network interface inventory and external ICMP reachability checks
- Windows stopped-service inspection
- Multi-host registration with unique per-agent bearer tokens
- Online/offline status based on agent heartbeats
- Alert acknowledgement, recovery and offline alert lifecycle
- SQLite history with 180-day default retention, dashboard refresh and CSV export
- API documentation at `/docs`

## Download the Windows application

The Windows build workflow creates three x64 files:

| File | Purpose |
| --- | --- |
| `SysGuard-Setup.exe` | Per-user Windows installer for the desktop hub |
| `SysGuard.exe` | Portable desktop hub executable |
| `SysGuardAgent.exe` | Command-line monitoring agent |

To download the latest build from this development branch:

1. Open [SysGuard Windows build workflow](https://github.com/Medalitijani/sysguard/actions/workflows/windows-build.yml).
2. Open the latest successful run on `feature/sysguard-2.0`.
3. Download the `SysGuard-Windows-x64` artifact.
4. Extract the artifact ZIP and run `SysGuard-Setup.exe`.

GitHub may require you to sign in to download workflow artifacts. The installer is currently a CI build artifact; a signed public release will be published after the release candidate has passed Windows testing.

## Start the desktop hub

1. Install SysGuard using `SysGuard-Setup.exe`.
2. Launch **SysGuard** from the Start menu or desktop.
3. Keep the console window open while using the application.
4. The dashboard opens at [http://127.0.0.1:8765](http://127.0.0.1:8765).
5. Close the console window or press Ctrl+C to stop the hub.

The desktop build binds to loopback by default. Its database is stored under:

```text
%LOCALAPPDATA%\SysGuard\data\sysguard.db
```

The application does not require a Python installation on the target PC.

## Monitor additional Windows computers

For multi-computer monitoring, run the hub on a trusted machine that remains available on the private LAN. Configure administrator and enrollment secrets before binding it to the LAN.

In PowerShell on the hub computer:

```powershell
$env:SYSGUARD_ADMIN_USER = "admin"
$env:SYSGUARD_ADMIN_PASSWORD = "replace-with-a-long-unique-password"
$env:SYSGUARD_ENROLLMENT_TOKEN = "replace-with-a-long-random-secret"
$env:SYSGUARD_BIND_HOST = "0.0.0.0"
```

Then launch SysGuard from that same PowerShell session. Allow inbound TCP 8765 only from the trusted LAN. Do not expose the hub directly to the public internet; use HTTPS or a private VPN when traffic crosses an untrusted network.

On each monitored Windows PC, open PowerShell in the SysGuard installation folder (normally `%LOCALAPPDATA%\\Programs\\SysGuard`) and run the agent:

```powershell
.\SysGuardAgent.exe --server http://HUB-IP:8765 --enrollment-token YOUR-ENROLLMENT-SECRET --name "Office-PC-01"
```

After enrollment, the agent saves its unique token in `%LOCALAPPDATA%\SysGuard\agent.json`. Start it on subsequent runs with:

```powershell
.\SysGuardAgent.exe
```

The agent reports every 60 seconds by default. Use `--once` to send one report and exit. Agent logs are written to `%LOCALAPPDATA%\\SysGuard\\logs\\agent.log`.\n\nTo start the agent automatically at user logon, run the included script from PowerShell:\n\n```powershell\npowershell -ExecutionPolicy Bypass -File .\\scripts\\install_agent_task.ps1\n```\n\nRemove the scheduled task with `uninstall_agent_task.ps1`. The task runs under the current user and does not install a Windows service. Protect the agent configuration file because it contains its individual credential.

## Run from source

Requirements: Python 3.10+.

For local single-computer mode, extract or clone the repository and double-click:

```text
run_sysguard.bat
```

Then open [http://127.0.0.1:8765](http://127.0.0.1:8765).

For manual setup:

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

## Build Windows executables locally

On Windows with Python 3.10+ and Inno Setup installed:

```powershell
python -m pip install -r requirements-build.txt
pyinstaller --noconfirm --clean --onefile --name SysGuard --add-data "static;static" --collect-all uvicorn --collect-all fastapi sysguard_launcher.py
pyinstaller --noconfirm --clean --onefile --name SysGuardAgent agent_launcher.py
iscc packaging/sysguard.iss
```

The installer and executables are written to `dist\`.

## Configure alert thresholds

Each enrolled endpoint has independent CPU, memory and disk warning thresholds. The default for each metric is 90%. Configure one or more thresholds through the protected API:

```powershell
$body = @{ cpu = 85; memory = 88; disk = 92 } | ConvertTo-Json
Invoke-RestMethod -Method Patch -Uri "http://HUB-IP:8765/api/agents/AGENT-ID/thresholds" -Credential (Get-Credential) -ContentType "application/json" -Body $body
```

Values must be between 1 and 100. The dashboard evaluates the latest reporting host against its configured thresholds.

## Security and operating boundaries

- Agents initiate outbound report connections only; the hub does not expose a remote shell.
- Each agent receives a unique random bearer token. The hub stores its SHA-256 hash. Administrators can disable an agent to revoke its token without deleting its history.
- Configure a strong administrator password and enrollment secret before enabling LAN binding.
- Use HTTPS or a private VPN outside a trusted isolated LAN.
- No arbitrary remote command execution, remote desktop, patch deployment or unattended repair actions are provided.
- SQLite is appropriate for a small lab or office fleet, not a large enterprise deployment.

## Tests

```powershell
python -m pytest -q
```

GitHub Actions runs the test suite and builds Windows x64 binaries on pushes to the SysGuard 2.0 development branch.

## Project status

SysGuard 2.0 development branch. Validate the Windows installer and agent on a real Windows 10/11 machine before treating the build as a production release.

## License

MIT
