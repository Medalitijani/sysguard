# SysGuard agent automatic startup

1. Install SysGuard on the hub PC and enroll the endpoint once using `SysGuardAgent.exe --server ... --enrollment-token ...`.
2. Open PowerShell in the SysGuard installation directory.
3. Run:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install_agent_task.ps1
```

The task runs as the current Windows user at logon, with standard user privileges. It does not install a Windows service or require administrator rights. The agent sends reports outbound to the configured hub and writes rotating logs to `%LOCALAPPDATA%\SysGuard\logs\agent.log`.

To remove automatic startup:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\uninstall_agent_task.ps1
```

If SysGuard is installed in a custom directory, supply the full executable path with `-AgentPath`.
