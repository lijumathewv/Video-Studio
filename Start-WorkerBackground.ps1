$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
Set-Location -LiteralPath $root

function Get-ConfiguredDataRoot {
    $envFile = Join-Path $root '.env'
    if (-not (Test-Path -LiteralPath $envFile)) { return $null }
    foreach ($line in Get-Content -LiteralPath $envFile -ErrorAction SilentlyContinue) {
        if ($line -match '^\s*STUDIO_DATA_ROOT\s*=\s*(.*)$') { return $Matches[1].Trim().Trim('"').Trim("'") }
    }
    return $null
}

$fallbackLogDir = Join-Path $env:LOCALAPPDATA 'VideoStudio\Logs'
$configuredDataRoot = Get-ConfiguredDataRoot
$logDir = if ($configuredDataRoot) { Join-Path $configuredDataRoot 'Logs' } else { $fallbackLogDir }
[IO.Directory]::CreateDirectory($logDir) | Out-Null
$logFile = Join-Path $logDir 'windows-worker-supervisor.log'

function Rotate-Log([string]$Path, [long]$MaximumBytes = 5242880, [int]$Keep = 5) {
    if (-not (Test-Path -LiteralPath $Path) -or (Get-Item -LiteralPath $Path).Length -lt $MaximumBytes) { return }
    for ($index = $Keep - 1; $index -ge 1; $index--) {
        $source = "$Path.$index"
        $target = "$Path." + ($index + 1)
        if (Test-Path -LiteralPath $source) { Move-Item -LiteralPath $source -Destination $target -Force }
    }
    Move-Item -LiteralPath $Path -Destination "$Path.1" -Force
}

function Write-SupervisorLog([string]$Message) {
    try {
        Rotate-Log -Path $logFile
        Add-Content -LiteralPath $logFile -Encoding UTF8 -Value ("{0} supervisor_pid={1} {2}" -f (Get-Date -Format o), $PID, $Message)
    } catch {
        $fallback = Join-Path $fallbackLogDir 'windows-worker-supervisor-bootstrap.log'
        [IO.Directory]::CreateDirectory($fallbackLogDir) | Out-Null
        Add-Content -LiteralPath $fallback -Encoding UTF8 -Value ("{0} supervisor_pid={1} logging_error={2} message={3}" -f (Get-Date -Format o), $PID, $_.Exception.Message, $Message)
    }
}

function Test-WorkerProcess([int]$ProcessId) {
    if ($ProcessId -le 0) { return $false }
    try {
        $process = Get-CimInstance Win32_Process -Filter "ProcessId=$ProcessId" -ErrorAction Stop
        return [bool]($process -and $process.CommandLine -match '(?i)StudioApp[\\/]worker\.py')
    } catch { return $false }
}

function Read-Pid([string]$Path) {
    try { return [int](Get-Content -LiteralPath $Path -Raw -ErrorAction Stop).Trim() } catch { return 0 }
}

$mutex = $null
$ownsMutex = $false
$exitCode = 1
$shutdownReason = 'unexpected supervisor termination'
$supervisorPidFile = $null
$workerPidFile = $null
$maintenanceFile = $null

Write-SupervisorLog 'startup requested'
try {
    . (Join-Path $root 'Load-Storage.ps1')
    $logDir = Join-Path (Split-Path -Parent $env:STUDIO_DB) 'Logs'
    [IO.Directory]::CreateDirectory($logDir) | Out-Null
    $logFile = Join-Path $logDir 'windows-worker-supervisor.log'
    $supervisorPidFile = Join-Path $logDir 'windows-worker-supervisor.pid'
    $workerPidFile = Join-Path $logDir 'windows-worker.pid'
    $maintenanceFile = Join-Path $logDir 'windows-worker.maintenance'
    Write-SupervisorLog ("storage loaded db={0}" -f $env:STUDIO_DB)

    $pythonCandidate = if ($env:STUDIO_PYTHON) { $env:STUDIO_PYTHON } else { (Get-Command python.exe -ErrorAction Stop).Source }
    if (-not (Test-Path -LiteralPath $pythonCandidate -PathType Leaf)) { throw "Configured Python executable not found: $pythonCandidate" }
    $python = (& $pythonCandidate -c 'import sys; print(sys.executable)' 2>&1 | Select-Object -Last 1).ToString().Trim()
    if (-not $python -or -not (Test-Path -LiteralPath $python -PathType Leaf)) { throw "Unable to resolve Python executable from $pythonCandidate" }
    $python = [IO.Path]::GetFullPath($python)
    Write-SupervisorLog ("python_resolved={0}" -f $python)

    $mutex = New-Object System.Threading.Mutex($false, 'Local\VideoStudioHostWorker')
    try { $ownsMutex = $mutex.WaitOne(0) }
    catch [System.Threading.AbandonedMutexException] {
        $ownsMutex = $true
        Write-SupervisorLog 'abandoned mutex recovered'
    }
    if (-not $ownsMutex) {
        Write-SupervisorLog 'duplicate supervisor rejected by mutex'
        $shutdownReason = 'duplicate supervisor'
        $exitCode = 0
        return
    }

    [IO.File]::WriteAllText($supervisorPidFile, [string]$PID)
    $env:STUDIO_SUPERVISOR_PID = [string]$PID
    $workerScript = Join-Path $root 'StudioApp\worker.py'
    if (-not (Test-Path -LiteralPath $workerScript -PathType Leaf)) { throw "Worker script not found: $workerScript" }
    $restartFailures = 0
    $exitCode = 0

    while ($true) {
        if (Test-Path -LiteralPath $maintenanceFile) {
            $shutdownReason = 'intentional maintenance shutdown'
            Write-SupervisorLog $shutdownReason
            break
        }
        $existingWorkerPid = Read-Pid $workerPidFile
        if (Test-WorkerProcess $existingWorkerPid) {
            Write-SupervisorLog ("adopting existing worker_pid={0}" -f $existingWorkerPid)
            while ((Test-WorkerProcess $existingWorkerPid) -and -not (Test-Path -LiteralPath $maintenanceFile)) { Start-Sleep -Seconds 5 }
            if (Test-Path -LiteralPath $maintenanceFile) { continue }
            Write-SupervisorLog ("adopted worker_pid={0} exited; scheduling restart" -f $existingWorkerPid)
        }

        $startedAt = Get-Date
        $child = Start-Process -FilePath $python -ArgumentList @('-u', ('"' + $workerScript + '"')) -WorkingDirectory $root -WindowStyle Hidden -PassThru
        [IO.File]::WriteAllText($workerPidFile, [string]$child.Id)
        Write-SupervisorLog ("worker_started worker_pid={0}" -f $child.Id)
        $child.WaitForExit()
        $childExit = $child.ExitCode
        $runtime = ((Get-Date) - $startedAt).TotalSeconds
        if ((Read-Pid $workerPidFile) -eq $child.Id) { [IO.File]::Delete($workerPidFile) }
        $exitMeaning = if (($childExit -band 0xffffffffL) -eq 0xC000013AL) { ' control_event_termination=true' } else { '' }
        Write-SupervisorLog ("worker_exited worker_pid={0} exit_code={1} runtime_seconds={2:N1}{3}" -f $child.Id, $childExit, $runtime, $exitMeaning)
        if (Test-Path -LiteralPath $maintenanceFile) { continue }
        $restartFailures = if ($runtime -ge 300) { 1 } else { $restartFailures + 1 }
        $restartDelay = [Math]::Min(60, [Math]::Max(5, 5 * [Math]::Pow(2, [Math]::Min($restartFailures - 1, 4))))
        Write-SupervisorLog ("worker_restart_scheduled delay_seconds={0} consecutive_failures={1}" -f $restartDelay, $restartFailures)
        Start-Sleep -Seconds ([int]$restartDelay)
    }
} catch {
    $shutdownReason = 'supervisor exception'
    Write-SupervisorLog ("exception={0}`n{1}" -f $_.Exception.Message, $_.ScriptStackTrace)
    $exitCode = 1
} finally {
    if ($supervisorPidFile -and (Test-Path -LiteralPath $supervisorPidFile) -and (Read-Pid $supervisorPidFile) -eq $PID) { [IO.File]::Delete($supervisorPidFile) }
    if ($ownsMutex -and $mutex) {
        try { $mutex.ReleaseMutex() } catch { Write-SupervisorLog ("mutex release failed: {0}" -f $_.Exception.Message) }
    }
    if ($mutex) { $mutex.Dispose() }
    Write-SupervisorLog ("shutdown reason={0} exit_code={1}" -f $shutdownReason, $exitCode)
}
exit $exitCode
