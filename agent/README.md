# SysGuard Windows Agent

The SysGuard 2.0 agent runs on each Windows computer you want to monitor. It reports CPU, memory, disk, uptime, network interfaces, default gateway, DNS resolution, packet loss and stopped automatic Windows services. It collects lightweight host metrics and sends outbound reports to the central SysGuard hub. It does not accept inbound connections and does not execute remote commands.

## Requirements

- Windows 10/11 or Windows Server
- Python 3.10+
- Network access to the SysGuard hub
- HTTPS recommended; use plain HTTP only on a trusted, isolated LAN

## Install and enroll

Open PowerShell in this directory:

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python agent.py --server https://YOUR-SYSGUARD-HUB --enrollment-token YOUR-ONE-TIME-ENROLLMENT-TOKEN --name "Office-PC-01"
```

Enrollment exchanges the one-time enrollment token for a unique agent token. The agent saves its configuration under `%LOCALAPPDATA%\SysGuard\agent.json`.

## Run

```powershell
python agent.py
```

The agent reports every 60 seconds by default. Logs are written to `%LOCALAPPDATA%\\SysGuard\\logs\\agent.log` with rotation. To send one report only:

```powershell
python agent.py --once
```

The agent uses outbound HTTPS POST requests only. It does not open a listening port, change Windows settings, install services, or run remote commands. The token file grants permission to submit metrics for this agent; protect the Windows user account and its local files.
