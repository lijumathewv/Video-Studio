$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$workerTask = 'IndianHistoryStudioHost'
$watchdogTask = 'IndianHistoryStudioHostWatchdog'
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive

$workerAction = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + (Join-Path $root 'Start-WorkerBackground.ps1') + '"') -WorkingDirectory $root
$workerSettings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -StartWhenAvailable
$workerTrigger = New-ScheduledTaskTrigger -AtLogOn -User $user
Register-ScheduledTask -TaskName $workerTask -Action $workerAction -Trigger $workerTrigger -Principal $principal -Settings $workerSettings -Force | Out-Null

$watchdogAction = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + (Join-Path $root 'Watch-Worker.ps1') + '"') -WorkingDirectory $root
$watchdogSettings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
$watchdogAtLogOn = New-ScheduledTaskTrigger -AtLogOn -User $user
$watchdogPeriodic = New-ScheduledTaskTrigger -Once -At ((Get-Date).AddMinutes(1)) -RepetitionInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $watchdogTask -Action $watchdogAction -Trigger @($watchdogAtLogOn, $watchdogPeriodic) -Principal $principal -Settings $watchdogSettings -Force | Out-Null

. (Join-Path $root 'Load-Storage.ps1')
$maintenanceFile = Join-Path (Join-Path (Split-Path -Parent $env:STUDIO_DB) 'Logs') 'windows-worker.maintenance'
if (-not (Test-Path -LiteralPath $maintenanceFile)) { Start-ScheduledTask -TaskName $workerTask }
Start-ScheduledTask -TaskName $watchdogTask
Get-ScheduledTask -TaskName $workerTask, $watchdogTask | Select-Object TaskName, State
Write-Host 'Installed for the current interactive user. The worker runs only after that user logs on; no password is stored and SYSTEM is not used.'
