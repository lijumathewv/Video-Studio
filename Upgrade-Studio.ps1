param([Parameter(Mandatory=$true)][string]$Zip)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$zipPath = (Resolve-Path -LiteralPath $Zip).Path
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$releaseRoot = Split-Path $zipPath
$stage = Join-Path $releaseRoot ('stage-v068-' + $stamp)
$backup = Join-Path $releaseRoot ('backup-v067-' + $stamp)
Set-Location $root
if (git status --porcelain) { throw 'Working tree is not clean. Preserve or commit changes before upgrade.' }
. (Join-Path $root 'Load-Storage.ps1')
$jobs = Invoke-RestMethod ($env:STUDIO_URL + '/api/jobs')
if (@($jobs | Where-Object { $_.status -in @('queued','running') }).Count) { throw 'Finish or cancel active jobs before upgrading.' }
New-Item -ItemType Directory -Path $backup | Out-Null
if (Test-Path -LiteralPath (Join-Path $root '.env')) { Copy-Item -LiteralPath (Join-Path $root '.env') -Destination $backup -Force }
$dataRoot = Split-Path $env:STUDIO_DB
Copy-Item -LiteralPath $dataRoot -Destination (Join-Path $backup 'VideoStudioData') -Recurse -Force
if (Get-ScheduledTask -TaskName 'IndianHistoryStudioHost' -ErrorAction SilentlyContinue) { Stop-ScheduledTask -TaskName 'IndianHistoryStudioHost' -ErrorAction SilentlyContinue }
docker compose down
if ($LASTEXITCODE -ne 0) { throw 'Docker shutdown failed.' }
New-Item -ItemType Directory -Path $stage | Out-Null
Expand-Archive -LiteralPath $zipPath -DestinationPath $stage
if (-not (Test-Path -LiteralPath (Join-Path $stage 'compose.yaml'))) { throw 'Invalid release package.' }
docker compose --env-file (Join-Path $root '.env') -f (Join-Path $stage 'compose.yaml') config | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Staged Compose validation failed.' }
robocopy $stage $root /E /R:2 /W:2 /XD '.git' 'node_modules' '__pycache__' 'Projects' 'Data' /XF '.env' '*.sqlite*' '*.db*' '*.log' '*.key' '*.pem' '*.zip'
if ($LASTEXITCODE -ge 8) { throw 'Source update failed. Backup retained at ' + $backup }
docker compose up -d --build
if ($LASTEXITCODE -ne 0) { throw 'Build failed. Follow UPGRADE-V068.md rollback instructions. Backup: ' + $backup }
& (Join-Path $root 'Install-Worker.ps1')
Write-Host ('Upgrade staged. Run ACCEPTANCE-TEST-V068.md. Backup: ' + $backup)
