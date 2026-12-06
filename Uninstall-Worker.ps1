$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$workerTask = 'IndianHistoryStudioHost'
$watchdogTask = 'IndianHistoryStudioHostWatchdog'
$maintenanceFile = $null
$workerPidFile = $null
try {
    . (Join-Path $root 'Load-Storage.ps1')
    $logDir = Join-Path (Split-Path -Parent $env:STUDIO_DB) 'Logs'
    [IO.Directory]::CreateDirectory($logDir) | Out-Null
    $maintenanceFile = Join-Path $logDir 'windows-worker.maintenance'
    $workerPidFile = Join-Path $logDir 'windows-worker.pid'
    [IO.File]::WriteAllText($maintenanceFile, ("{0} uninstall requested" -f (Get-Date -Format o)))
} catch { }

foreach ($taskName in @($watchdogTask, $workerTask)) {
    if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
        Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction Stop
    }
}

if ($workerPidFile) {
    $workerPid = 0
    try { $workerPid = [int](Get-Content -LiteralPath $workerPidFile -Raw -ErrorAction Stop).Trim() } catch { }
    if ($workerPid -gt 0) {
        try {
            $process = Get-CimInstance Win32_Process -Filter "ProcessId=$workerPid" -ErrorAction Stop
            if ($process.CommandLine -match '(?i)StudioApp[\\/]worker\.py') { Stop-Process -Id $workerPid -Force -ErrorAction Stop }
        } catch { }
    }
    if (Test-Path -LiteralPath $workerPidFile) { [IO.File]::Delete($workerPidFile) }
}
if ($maintenanceFile -and (Test-Path -LiteralPath $maintenanceFile)) { [IO.File]::Delete($maintenanceFile) }
Write-Host 'Video Studio Windows worker scheduled tasks are not installed and no recorded worker child remains.'
