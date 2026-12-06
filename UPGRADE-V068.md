# PowerShell 5.1 upgrade and rollback

For the Windows supervisor/watchdog reliability correction, use the exact deployment and recovery commands in `WINDOWS-WORKER-RECOVERY-V068.md`. No database migration is introduced.

For the fresh-install host-status correction and the AMD laptop deployment commands, use `FRESH-INSTALL-CORRECTION-V068.md`.

Run these commands in an elevated Windows PowerShell 5.1 window. They are intentionally staged; Codex does not modify the production installation.

## 1. Variables and Git inspection

```powershell
$ErrorActionPreference = 'Stop'
$App = 'D:\Youtube\VideoStudio'
$Data = 'D:\Youtube\VideoStudioData'
$Projects = 'D:\Youtube\VideoStudioProjects'
$Releases = 'D:\Youtube\VideoStudioReleases'
$Zip = Join-Path $Releases 'VideoStudio-v0.6.8.zip'
$Stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$Stage = Join-Path $Releases ('stage-v068-' + $Stamp)
$Backup = Join-Path $Releases ('backup-v067-' + $Stamp)
Set-Location $App
git status --short --branch
git log -1 --oneline
```

Stop if Git reports unexpected changes. Do not reset or discard them.

## 2. Back up application metadata, runtime data, and projects

```powershell
New-Item -ItemType Directory -Path $Backup | Out-Null
Copy-Item -LiteralPath (Join-Path $App '.git') -Destination (Join-Path $Backup '.git') -Recurse -Force
if (Test-Path -LiteralPath (Join-Path $App '.env')) { Copy-Item -LiteralPath (Join-Path $App '.env') -Destination $Backup -Force }
Copy-Item -LiteralPath $Data -Destination (Join-Path $Backup 'VideoStudioData') -Recurse -Force
Copy-Item -LiteralPath $Projects -Destination (Join-Path $Backup 'VideoStudioProjects') -Recurse -Force
Get-FileHash -Algorithm SHA256 -LiteralPath $Zip
```

The data backup includes the SQLite database, encrypted provider credentials/key, historical library, and logs. Confirm free disk space first.

## 3. Stop jobs, scheduled worker, and Compose

```powershell
$Jobs = Invoke-RestMethod 'http://localhost:8766/api/jobs'
if (@($Jobs | Where-Object { $_.status -in @('queued','running') }).Count -ne 0) { throw 'Finish or cancel active jobs first.' }
if (Get-ScheduledTask -TaskName 'IndianHistoryStudioHost' -ErrorAction SilentlyContinue) { Stop-ScheduledTask -TaskName 'IndianHistoryStudioHost' -ErrorAction SilentlyContinue }
Set-Location $App
docker compose down
if ($LASTEXITCODE -ne 0) { throw 'Docker Compose stop failed.' }
```

## 4. Extract and validate staging

```powershell
New-Item -ItemType Directory -Path $Stage | Out-Null
Expand-Archive -LiteralPath $Zip -DestinationPath $Stage
if (-not (Test-Path -LiteralPath (Join-Path $Stage 'compose.yaml'))) { throw 'Invalid release archive.' }
docker compose --env-file (Join-Path $App '.env') -f (Join-Path $Stage 'compose.yaml') config | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Staged Compose validation failed.' }
```

## 5. Preserve `.git`/`.env`, update source, and validate storage

`robocopy /E` copies release files without deleting unrelated existing files. `.git`, `.env`, runtime databases, media, logs, caches, and dependencies are excluded.

```powershell
robocopy $Stage $App /E /R:2 /W:2 /XD '.git' 'node_modules' '__pycache__' 'Projects' 'Data' /XF '.env' '*.sqlite*' '*.db*' '*.log' '*.key' '*.pem' '*.zip'
if ($LASTEXITCODE -ge 8) { throw 'Source update failed.' }
$EnvFile = Join-Path $App '.env'
if (-not (Test-Path -LiteralPath $EnvFile)) { throw '.env was not preserved.' }
Get-Content -LiteralPath $EnvFile
foreach ($Path in @($Data,$Projects,'D:\Youtube')) { if (-not (Test-Path -LiteralPath $Path)) { throw ('Missing storage path: ' + $Path) } }
```

## 6. Rebuild and start services

```powershell
Set-Location $App
docker compose config | Out-Null
docker compose build --pull
if ($LASTEXITCODE -ne 0) { throw 'Docker build failed.' }
docker compose up -d
if ($LASTEXITCODE -ne 0) { throw 'Docker startup failed.' }
docker compose ps
$Health = Invoke-RestMethod 'http://localhost:8766/api/jobs'
$Tts = Invoke-RestMethod 'http://localhost:8766/api/health/tts'
if (-not $Tts.online) { throw 'Kokoro is unavailable; verify indian-history-tts and indian-history-tts-net.' }
docker inspect -f '{{json .NetworkSettings.Networks}}' indian-history-tts
```

## 7. Install/start and verify the Windows worker

```powershell
Set-Location $App
& (Join-Path $App 'Install-Worker.ps1')
Start-ScheduledTask -TaskName 'IndianHistoryStudioHost'
Start-Sleep -Seconds 15
Get-ScheduledTaskInfo -TaskName 'IndianHistoryStudioHost'
$HostState = Invoke-RestMethod 'http://localhost:8766/api/host'
$HostState | Format-List
if (-not $HostState.online) { throw 'Windows host heartbeat is offline.' }
```

`qsv` should be `True` on the target Intel system. If it is false, CPU fallback remains available but QSV acceptance has failed.

## 8. Acceptance and Git synchronization

Run every item in `ACCEPTANCE-TEST-V068.md`. Only after approval:

```powershell
Set-Location $App
git status --short --branch
git log -1 --oneline
git push origin feature/v0.6.8-non-ai-visuals
```

Do not merge `main` or `develop` and do not publish the official release until acceptance is signed off.

## 9. Rollback

```powershell
Set-Location $App
if (Get-ScheduledTask -TaskName 'IndianHistoryStudioHost' -ErrorAction SilentlyContinue) { Stop-ScheduledTask -TaskName 'IndianHistoryStudioHost' -ErrorAction SilentlyContinue }
docker compose down
robocopy (Join-Path $Backup '.git') (Join-Path $App '.git') /E /R:2 /W:2
if ($LASTEXITCODE -ge 8) { throw 'Git metadata rollback failed.' }
if (Test-Path -LiteralPath (Join-Path $Backup '.env')) { Copy-Item -LiteralPath (Join-Path $Backup '.env') -Destination $App -Force }
robocopy (Join-Path $Backup 'VideoStudioData') $Data /E /R:2 /W:2
if ($LASTEXITCODE -ge 8) { throw 'Runtime data rollback failed.' }
robocopy (Join-Path $Backup 'VideoStudioProjects') $Projects /E /R:2 /W:2
if ($LASTEXITCODE -ge 8) { throw 'Project rollback failed.' }
Set-Location $App
git reset --hard HEAD
docker compose up -d --build
& (Join-Path $App 'Install-Worker.ps1')
```

The final `git reset --hard HEAD` is intentionally restricted to the restored, backed-up application repository. Do not run it if the pre-upgrade Git status was not clean.
