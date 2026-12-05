$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
. (Join-Path $root 'Load-Storage.ps1')
$logDir = Join-Path (Split-Path -Parent $env:STUDIO_DB) 'Logs'
[IO.Directory]::CreateDirectory($logDir) | Out-Null
$maintenanceFile = Join-Path $logDir 'windows-worker.maintenance'
$workerPidFile = Join-Path $logDir 'windows-worker.pid'
$message = "{0} requested_by={1} process_id={2}" -f (Get-Date -Format o), [System.Security.Principal.WindowsIdentity]::GetCurrent().Name, $PID
[IO.File]::WriteAllText($maintenanceFile, $message)
try {
    Invoke-RestMethod -Method Post -Uri ($env:STUDIO_URL + '/api/host') -ContentType 'application/json' -Body (@{ maintenance=$true; maintenance_since=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds(); shutdown_reason='intentional maintenance'; supervisor_pid=0; worker_pid=0 } | ConvertTo-Json) -TimeoutSec 5 | Out-Null
} catch { }
Stop-ScheduledTask -TaskName 'IndianHistoryStudioHost' -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
$workerPid = 0
try { $workerPid = [int](Get-Content -LiteralPath $workerPidFile -Raw -ErrorAction Stop).Trim() } catch { }
if ($workerPid -gt 0) {
    try {
        $process = Get-CimInstance Win32_Process -Filter "ProcessId=$workerPid" -ErrorAction Stop
        if ($process.CommandLine -match '(?i)StudioApp[\\/]worker\.py') { Stop-Process -Id $workerPid -Force -ErrorAction Stop }
    } catch { }
}
Write-Host 'Worker stopped for intentional maintenance. The watchdog will not restart it until Start-WorkerAfterMaintenance.ps1 is run.'
