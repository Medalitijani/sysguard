$ErrorActionPreference = "Stop"
$taskName = "SysGuard Monitoring Agent"
$task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($task) {
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
    Write-Host "Removed scheduled task: $taskName"
} else {
    Write-Host "No SysGuard agent scheduled task was found."
}
