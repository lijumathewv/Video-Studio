$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$taskName = 'IndianHistoryStudioHost'
$fallbackLogDir = Join-Path $env:LOCALAPPDATA 'VideoStudio\Logs'
$logDir = $fallbackLogDir

try {
    . (Join-Path $root 'Load-Storage.ps1')
    $logDir = Join-Path (Split-Path -Parent $env:STUDIO_DB) 'Logs'
} catch {
    [IO.Directory]::CreateDirectory($fallbackLogDir) | Out-Null
    Add-Content -LiteralPath (Join-Path $fallbackLogDir 'windows-worker-watchdog.log') -Encoding UTF8 -Value ("{0} watchdog_pid={1} startup_error={2}" -f (Get-Date -Format o), $PID, $_.Exception.Message)
    exit 1
}

[IO.Directory]::CreateDirectory($logDir) | Out-Null
$logFile = Join-Path $logDir 'windows-worker-watchdog.log'
$maintenanceFile = Join-Path $logDir 'windows-worker.maintenance'
$supervisorPidFile = Join-Path $logDir 'windows-worker-supervisor.pid'

function Write-WatchdogLog([string]$Message) {
    if ((Test-Path -LiteralPath $logFile) -and (Get-Item -LiteralPath $logFile).Length -ge 2097152) {
        if (Test-Path -LiteralPath "$logFile.3") { [IO.File]::Delete("$logFile.3") }
        if (Test-Path -LiteralPath "$logFile.2") { Move-Item -LiteralPath "$logFile.2" -Destination "$logFile.3" -Force }
        if (Test-Path -LiteralPath "$logFile.1") { Move-Item -LiteralPath "$logFile.1" -Destination "$logFile.2" -Force }
        Move-Item -LiteralPath $logFile -Destination "$logFile.1" -Force
    }
    Add-Content -LiteralPath $logFile -Encoding UTF8 -Value ("{0} watchdog_pid={1} {2}" -f (Get-Date -Format o), $PID, $Message)
}

function Test-SupervisorProcess([int]$ProcessId) {
    try {
        $process = Get-CimInstance Win32_Process -Filter "ProcessId=$ProcessId" -ErrorAction Stop
        return [bool]($process -and $process.CommandLine -match '(?i)Start-WorkerBackground\.ps1')
    } catch { return $false }
}

if (Test-Path -LiteralPath $maintenanceFile) { exit 0 }
$supervisorPid = 0
try { $supervisorPid = [int](Get-Content -LiteralPath $supervisorPidFile -Raw -ErrorAction Stop).Trim() } catch { }
if (Test-SupervisorProcess $supervisorPid) { exit 0 }

try {
    $task = Get-ScheduledTask -TaskName $taskName -ErrorAction Stop
    if ($task.State -eq 'Running') {
        Write-WatchdogLog ("stale task state detected supervisor_pid={0}; resetting task" -f $supervisorPid)
        Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 2
    }
    Start-ScheduledTask -TaskName $taskName -ErrorAction Stop
    Write-WatchdogLog ("recovery_started previous_supervisor_pid={0}" -f $supervisorPid)
} catch {
    Write-WatchdogLog ("recovery_failed error={0}" -f $_.Exception.Message)
    exit 1
}
