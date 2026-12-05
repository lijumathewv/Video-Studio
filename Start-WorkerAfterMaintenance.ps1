$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
. (Join-Path $root 'Load-Storage.ps1')
$maintenanceFile = Join-Path (Join-Path (Split-Path -Parent $env:STUDIO_DB) 'Logs') 'windows-worker.maintenance'
if (Test-Path -LiteralPath $maintenanceFile) { [IO.File]::Delete($maintenanceFile) }
if (-not (Get-ScheduledTask -TaskName 'IndianHistoryStudioHost' -ErrorAction SilentlyContinue)) { throw 'IndianHistoryStudioHost is not installed. Run Install-Worker.ps1.' }
Start-ScheduledTask -TaskName 'IndianHistoryStudioHost'
if (Get-ScheduledTask -TaskName 'IndianHistoryStudioHostWatchdog' -ErrorAction SilentlyContinue) { Start-ScheduledTask -TaskName 'IndianHistoryStudioHostWatchdog' }
Write-Host 'Maintenance ended and Windows worker startup requested.'
