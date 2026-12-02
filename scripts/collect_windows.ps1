<#
.SYNOPSIS
  Collects a concise Windows host inventory and optionally exports it as JSON.
.DESCRIPTION
  This standalone collector is read-only. It does not change services,
  accounts, firewall rules, registry settings, or system configuration.
#>
[CmdletBinding()]
param([string]$OutputPath = ".\reports\windows-inventory.json")
$ErrorActionPreference = 'Stop'
$os = Get-CimInstance Win32_OperatingSystem
$computer = Get-CimInstance Win32_ComputerSystem
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$disks = Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3" | ForEach-Object {
  [pscustomobject]@{ Drive=$_.DeviceID; SizeGB=[math]::Round($_.Size/1GB,2); FreeGB=[math]::Round($_.FreeSpace/1GB,2); UsedPercent=if($_.Size){[math]::Round((1-($_.FreeSpace/$_.Size))*100,1)}else{0} }
}
$stoppedServices = Get-Service | Where-Object Status -ne 'Running' | Select-Object -First 25 Name,DisplayName,Status
$report = [pscustomobject]@{
  CollectedAt=(Get-Date).ToUniversalTime().ToString('o')
  ComputerName=$env:COMPUTERNAME
  Manufacturer=$computer.Manufacturer
  Model=$computer.Model
  OperatingSystem=$os.Caption
  Version=$os.Version
  BuildNumber=$os.BuildNumber
  LastBoot=$os.LastBootUpTime
  TotalMemoryGB=[math]::Round($computer.TotalPhysicalMemory/1GB,2)
  Processor=$cpu.Name
  LogicalProcessors=$computer.NumberOfLogicalProcessors
  PhysicalCores=$cpu.NumberOfCores
  Disks=@($disks)
  StoppedServices=@($stoppedServices)
}
$directory = Split-Path -Parent $OutputPath
if ($directory -and -not (Test-Path $directory)) { New-Item -ItemType Directory -Path $directory -Force | Out-Null }
$report | ConvertTo-Json -Depth 5 | Set-Content -Path $OutputPath -Encoding UTF8
Write-Host "Inventory exported to $OutputPath" -ForegroundColor Green
