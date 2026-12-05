# Video Studio v0.6.8 Windows worker recovery

This correction retains version 0.6.8 and the interactive user-session model. It introduces no database migration and requires no application, project, Docker-image, database, or key backup. Source rollback is available in Git. Do not deploy or test while a render is active.

## Deployment from the feature branch

Run in Windows PowerShell 5.1. The Docker rebuild is required because the correction changes backend claim safety and host diagnostics as well as native scripts.

```powershell
$App = 'D:\Youtube\VideoStudio'
Set-Location -LiteralPath $App
git status --short --branch
if (Get-ScheduledTask -TaskName 'IndianHistoryStudioHost' -ErrorAction SilentlyContinue) {
    Stop-ScheduledTask -TaskName 'IndianHistoryStudioHost' -ErrorAction SilentlyContinue
}
git fetch origin
git switch feature/v0.6.8-non-ai-visuals
git pull --ff-only origin feature/v0.6.8-non-ai-visuals
(Get-Command python.exe -ErrorAction Stop).Source
python --version
$env:STUDIO_PROJECTS_ROOT = 'D:\Youtube\VideoStudioProjects'
$env:STUDIO_DATA_ROOT = 'D:\Youtube\VideoStudioData'
docker compose config --quiet
docker compose up -d --build
docker compose ps
& (Join-Path $App 'Install-Worker.ps1')
Get-ScheduledTask -TaskName 'IndianHistoryStudioHost','IndianHistoryStudioHostWatchdog' | Select-Object TaskName,State
```

Interactive logon is intentional: user-idle detection depends on the signed-in desktop. The worker starts after that user logs on, not at the sign-in screen. The installer does not use `SYSTEM` and does not request or store the Windows password. Docker Desktop must also start for that user.

## Diagnostics

```powershell
$Logs = 'D:\Youtube\VideoStudioData\Logs'
$HostState = Invoke-RestMethod -Uri 'http://localhost:8766/api/host' -TimeoutSec 10
$HostState | Format-List online,availability,heartbeat_age_seconds,worker_pid,supervisor_pid,ram,memory_threshold_gib,ready,qsv,cpu_fallback
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'Start-WorkerBackground\.ps1|StudioApp[\\/]worker\.py' } | Select-Object ProcessId,ParentProcessId,Name,CommandLine
Get-Content -LiteralPath (Join-Path $Logs 'windows-worker-supervisor.log') -Tail 30
Get-Content -LiteralPath (Join-Path $Logs 'windows-worker-watchdog.log') -Tail 30 -ErrorAction SilentlyContinue
Get-Content -LiteralPath (Join-Path $Logs 'windows-worker.log') -Tail 30
```

The supervisor resolves and logs `sys.executable`. If the `python.exe` selected by `PATH` is not the intended Python 3.11 installation, add an absolute forward-slash path such as `STUDIO_PYTHON=C:/Users/your-user/AppData/Local/Programs/Python/Python311/python.exe` to `.env`, then reinstall/restart the native worker. The release never embeds a user-specific interpreter path.

## Continuous heartbeat for 15 minutes

```powershell
$Samples = for ($Index = 0; $Index -lt 91; $Index++) {
    $State = Invoke-RestMethod -Uri 'http://localhost:8766/api/host' -TimeoutSec 10
    [pscustomobject]@{Time=Get-Date;Online=$State.online;AgeSeconds=$State.heartbeat_age_seconds;WorkerPid=$State.worker_pid;SupervisorPid=$State.supervisor_pid;Availability=$State.availability}
    if ($Index -lt 90) { Start-Sleep -Seconds 10 }
}
$Samples | Format-Table -AutoSize
if ($Samples.Where({ -not $_.Online -or $_.AgeSeconds -ge 30 }).Count) { throw 'Heartbeat continuity test failed.' }
$Samples | Measure-Object -Property AgeSeconds -Minimum -Maximum -Average
```

## Python child recovery

```powershell
$Before = Invoke-RestMethod -Uri 'http://localhost:8766/api/host' -TimeoutSec 10
$OldWorkerPid = [int]$Before.worker_pid
$Timer = [Diagnostics.Stopwatch]::StartNew()
Stop-Process -Id $OldWorkerPid -Force
do {
    Start-Sleep -Seconds 2
    try { $After = Invoke-RestMethod -Uri 'http://localhost:8766/api/host' -TimeoutSec 5 } catch { $After = $null }
} until (($After -and $After.online -and [int]$After.worker_pid -ne $OldWorkerPid) -or $Timer.Elapsed.TotalSeconds -ge 180)
$Timer.Stop()
if (-not $After -or -not $After.online -or [int]$After.worker_pid -eq $OldWorkerPid) { throw 'Worker child did not recover within 180 seconds.' }
[pscustomobject]@{OldPid=$OldWorkerPid;NewPid=$After.worker_pid;RecoverySeconds=[math]::Round($Timer.Elapsed.TotalSeconds,1)}
```

## PowerShell supervisor recovery

```powershell
$Before = Invoke-RestMethod -Uri 'http://localhost:8766/api/host' -TimeoutSec 10
$OldSupervisorPid = [int]$Before.supervisor_pid
$OldWorkerPid = [int]$Before.worker_pid
$Timer = [Diagnostics.Stopwatch]::StartNew()
Stop-Process -Id $OldSupervisorPid -Force
do {
    Start-Sleep -Seconds 2
    try { $After = Invoke-RestMethod -Uri 'http://localhost:8766/api/host' -TimeoutSec 5 } catch { $After = $null }
} until (($After -and $After.online -and [int]$After.supervisor_pid -ne $OldSupervisorPid) -or $Timer.Elapsed.TotalSeconds -ge 180)
$Timer.Stop()
if (-not $After -or -not $After.online -or [int]$After.supervisor_pid -eq $OldSupervisorPid) { throw 'Supervisor did not recover within 180 seconds.' }
[pscustomobject]@{OldSupervisorPid=$OldSupervisorPid;NewSupervisorPid=$After.supervisor_pid;WorkerPidBefore=$OldWorkerPid;WorkerPidAfter=$After.worker_pid;RecoverySeconds=[math]::Round($Timer.Elapsed.TotalSeconds,1)}
```

The worker PID may remain unchanged because the replacement supervisor adopts a surviving child. That is the expected duplicate-prevention path.

## Docker backend restart

```powershell
$App = 'D:\Youtube\VideoStudio'
$Before = Invoke-RestMethod -Uri 'http://localhost:8766/api/host' -TimeoutSec 10
Set-Location -LiteralPath $App
docker compose stop web
Start-Sleep -Seconds 30
Get-Process -Id ([int]$Before.worker_pid) -ErrorAction Stop
docker compose start web
$Timer = [Diagnostics.Stopwatch]::StartNew()
do {
    Start-Sleep -Seconds 2
    try { $After = Invoke-RestMethod -Uri 'http://localhost:8766/api/host' -TimeoutSec 5 } catch { $After = $null }
} until (($After -and $After.online) -or $Timer.Elapsed.TotalSeconds -ge 180)
$Timer.Stop()
if (-not $After -or -not $After.online) { throw 'Heartbeat did not recover after Docker restart.' }
[pscustomobject]@{WorkerPidBefore=$Before.worker_pid;WorkerPidAfter=$After.worker_pid;RecoverySeconds=[math]::Round($Timer.Elapsed.TotalSeconds,1)}
```

## Duplicate prevention and intentional maintenance

```powershell
Start-ScheduledTask -TaskName 'IndianHistoryStudioHost'
Start-ScheduledTask -TaskName 'IndianHistoryStudioHost'
Start-Sleep -Seconds 10
$Processes = Get-CimInstance Win32_Process
$Supervisors = @($Processes | Where-Object { $_.CommandLine -match 'Start-WorkerBackground\.ps1' })
$Workers = @($Processes | Where-Object { $_.CommandLine -match 'StudioApp[\\/]worker\.py' })
if ($Supervisors.Count -ne 1 -or $Workers.Count -ne 1) { throw "Duplicate prevention failed: supervisors=$($Supervisors.Count), workers=$($Workers.Count)" }
& 'D:\Youtube\VideoStudio\Stop-WorkerForMaintenance.ps1'
Start-Sleep -Seconds 130
$Maintenance = Invoke-RestMethod -Uri 'http://localhost:8766/api/host' -TimeoutSec 10
if ($Maintenance.availability -ne 'maintenance') { throw 'Maintenance state was not retained.' }
$Unexpected = @(Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'Start-WorkerBackground\.ps1|StudioApp[\\/]worker\.py' })
if ($Unexpected.Count) { throw 'Watchdog restarted a process during maintenance.' }
& 'D:\Youtube\VideoStudio\Start-WorkerAfterMaintenance.ps1'
```

## Low-memory safety test

Do not deliberately consume memory. Temporarily set the threshold above current free RAM, restart only the native worker, and verify the heartbeat remains online while a Windows render remains queued.

```powershell
$App = 'D:\Youtube\VideoStudio'
$EnvFile = Join-Path $App '.env'
$OriginalEnv = [IO.File]::ReadAllText($EnvFile)
try {
    $TestEnv = if ($OriginalEnv -match '(?m)^STUDIO_MIN_AVAILABLE_RAM_GIB=') { $OriginalEnv -replace '(?m)^STUDIO_MIN_AVAILABLE_RAM_GIB=.*$','STUDIO_MIN_AVAILABLE_RAM_GIB=99' } else { $OriginalEnv.TrimEnd() + "`r`nSTUDIO_MIN_AVAILABLE_RAM_GIB=99`r`n" }
    [IO.File]::WriteAllText($EnvFile,$TestEnv)
    & (Join-Path $App 'Stop-WorkerForMaintenance.ps1')
    & (Join-Path $App 'Start-WorkerAfterMaintenance.ps1')
    Start-Sleep -Seconds 20
    $State = Invoke-RestMethod -Uri 'http://localhost:8766/api/host' -TimeoutSec 10
    $State | Format-List online,availability,heartbeat_age_seconds,ram,memory_threshold_gib
    if (-not $State.online -or $State.availability -ne 'low_memory') { throw 'Low-memory heartbeat gate failed.' }
    Write-Host 'Queue one immediate Windows sample render in the UI and verify it remains Queued.'
} finally {
    [IO.File]::WriteAllText($EnvFile,$OriginalEnv)
    & (Join-Path $App 'Stop-WorkerForMaintenance.ps1')
    & (Join-Path $App 'Start-WorkerAfterMaintenance.ps1')
}
```

## Reboot, queue compatibility, and rollback

Restart Windows, log on as the installation user, wait for Docker Desktop, then run the diagnostics section. Record time from logon to `online=True`. Confirm immediate and idle Windows sample renders complete, only one job runs globally, `qsv=True`, and `cpu_fallback=True`.

For a safe source rollback, run `Uninstall-Worker.ps1`, inspect `git log --oneline -5`, and use `git revert` to create a non-destructive rollback commit. Do not use `git reset --hard`. To disable only the worker during investigation, leave source unchanged and run `Stop-WorkerForMaintenance.ps1`.
