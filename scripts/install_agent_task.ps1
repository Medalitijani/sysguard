param(
    [string]$AgentPath = "$env:LOCALAPPDATA\Programs\SysGuard\SysGuardAgent.exe"
)

$ErrorActionPreference = "Stop"
$taskName = "SysGuard Monitoring Agent"

if (-not (Test-Path -LiteralPath $AgentPath)) {
    throw "SysGuardAgent.exe was not found at '$AgentPath'. Install SysGuard or pass -AgentPath."
}

$action = New-ScheduledTaskAction -Execute $AgentPath
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description "Runs the SysGuard outbound-only monitoring agent at user logon." -Force | Out-Null
Start-ScheduledTask -TaskName $taskName
Write-Host "SysGuard agent scheduled to start at logon for $env:USERNAME."
Write-Host "Agent logs: $env:LOCALAPPDATA\SysGuard\logs\agent.log"
