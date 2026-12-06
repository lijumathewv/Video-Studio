# Video Studio v0.6.8 fresh-install correction

This correction fixes the empty-host HTTP 500 defect without changing the database schema or application version. It does not add AMD AMF or LAN exposure. No database, key, project, media, Kokoro, or Docker-image backup is required.

## Upgrade the newly installed AMD laptop

Do not start while a job is queued or running. Run these commands in Windows PowerShell 5.1, adjusting `$App` only if the repository was installed elsewhere.

```powershell
$ErrorActionPreference = 'Stop'
$App = 'D:\Youtube\VideoStudio'
Set-Location -LiteralPath $App

git status --short --branch
$Jobs = Invoke-RestMethod -Uri 'http://localhost:8766/api/jobs' -TimeoutSec 10
if (@($Jobs | Where-Object { $_.status -in @('queued','running') }).Count) {
    throw 'Finish or cancel queued/running jobs before upgrading.'
}

if (Test-Path -LiteralPath (Join-Path $App 'Stop-WorkerForMaintenance.ps1')) {
    & (Join-Path $App 'Stop-WorkerForMaintenance.ps1')
} elseif (Get-ScheduledTask -TaskName 'IndianHistoryStudioHost' -ErrorAction SilentlyContinue) {
    Stop-ScheduledTask -TaskName 'IndianHistoryStudioHost' -ErrorAction SilentlyContinue
}

git fetch origin
git switch feature/v0.6.8-non-ai-visuals
git pull --ff-only origin feature/v0.6.8-non-ai-visuals
git rev-parse HEAD

$env:STUDIO_PROJECTS_ROOT = 'D:\Youtube\VideoStudioProjects'
$env:STUDIO_DATA_ROOT = 'D:\Youtube\VideoStudioData'
docker compose config --quiet
docker compose up -d --build web worker
docker compose ps

& (Join-Path $App 'Install-Worker.ps1')
```

The rebuild intentionally touches only the Video Studio `web` and Linux `worker` services. It does not replace or reconfigure the external Kokoro container.

## Verify the empty/fresh state

Before starting the native worker, or while it is in maintenance, the host endpoint must return HTTP 200 rather than HTTP 500:

```powershell
$HostResponse = Invoke-WebRequest -UseBasicParsing -Uri 'http://localhost:8766/api/host' -TimeoutSec 10
$HostResponse.StatusCode
$HostResponse.Content | ConvertFrom-Json | Format-List online,ready,worker_available,heartbeat_age_seconds,availability

$ProjectsResponse = Invoke-WebRequest -UseBasicParsing -Uri 'http://localhost:8766/api/projects' -TimeoutSec 10
$ProjectsResponse.StatusCode
$ProjectsResponse.Content

docker compose logs worker --tail 50
```

With no heartbeat, the required values are `online=False`, `ready=False`, `worker_available=False`, `heartbeat_age_seconds` empty/null, and `availability=offline`. An empty project list is valid.

## Verify the first Windows heartbeat

```powershell
& (Join-Path $App 'Start-WorkerAfterMaintenance.ps1')
$Timer = [Diagnostics.Stopwatch]::StartNew()
do {
    Start-Sleep -Seconds 2
    $HostState = Invoke-RestMethod -Uri 'http://localhost:8766/api/host' -TimeoutSec 10
} until ($HostState.online -or $Timer.Elapsed.TotalSeconds -ge 120)
$Timer.Stop()
if (-not $HostState.online) { throw 'Windows heartbeat was not registered within 120 seconds.' }
$HostState | Format-List online,ready,worker_available,heartbeat_age_seconds,availability,worker_pid,supervisor_pid,qsv,qsv_encoder_listed,qsv_probe_error,cpu_fallback
```

On the Ryzen 5 7530U laptop, `qsv=false` is expected because Intel Quick Sync is not available. `cpu_fallback=true` is required. The application does not attempt AMD AMF in this correction.

## Verify expiry and recovery

This test stops only the native Windows worker and leaves Docker/Kokoro running:

```powershell
& (Join-Path $App 'Stop-WorkerForMaintenance.ps1')
Start-Sleep -Seconds 35
$Expired = Invoke-RestMethod -Uri 'http://localhost:8766/api/host' -TimeoutSec 10
$Expired | Format-List online,ready,worker_available,heartbeat_age_seconds,availability
if ($Expired.online) { throw 'Heartbeat did not expire.' }

& (Join-Path $App 'Start-WorkerAfterMaintenance.ps1')
$Timer = [Diagnostics.Stopwatch]::StartNew()
do {
    Start-Sleep -Seconds 2
    $Recovered = Invoke-RestMethod -Uri 'http://localhost:8766/api/host' -TimeoutSec 10
} until ($Recovered.online -or $Timer.Elapsed.TotalSeconds -ge 120)
$Timer.Stop()
if (-not $Recovered.online) { throw 'Heartbeat did not recover.' }
[pscustomobject]@{RecoverySeconds=[math]::Round($Timer.Elapsed.TotalSeconds,1);WorkerPid=$Recovered.worker_pid;SupervisorPid=$Recovered.supervisor_pid}
```

Maintenance state intentionally remains `maintenance` even after its heartbeat becomes old. That distinguishes a planned stop from an unexpected offline worker.

## Queue compatibility

Confirm in the UI that Linux narration/non-AI work can start while the Windows host is offline. A Windows render must remain queued until an eligible Windows heartbeat exists. On the AMD laptop, select CPU-only rendering for acceptance until a separately scoped AMF implementation exists.

## Rollback

No database rollback is needed. If the correction must be backed out, stop the native worker with `Stop-WorkerForMaintenance.ps1`, inspect `git log --oneline -5`, and create a non-destructive `git revert` commit. Do not delete or replace the external database, projects, credentials, or Kokoro container.
