param([Parameter(Mandatory=$true)][string]$Zip)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$zipPath = (Resolve-Path -LiteralPath $Zip).Path
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$releaseRoot = Split-Path $zipPath
$stage = Join-Path $releaseRoot ('stage-v068-' + $stamp)
Set-Location $root
if (git status --porcelain) { throw 'Working tree is not clean. Preserve or commit changes before upgrade.' }
. (Join-Path $root 'Load-Storage.ps1')
$jobs = Invoke-RestMethod ($env:STUDIO_URL + '/api/jobs')
if (@($jobs | Where-Object { $_.status -in @('queued','running') }).Count) { throw 'Finish or cancel active jobs before upgrading.' }
if (Test-Path -LiteralPath (Join-Path $root 'Stop-WorkerForMaintenance.ps1')) {
    & (Join-Path $root 'Stop-WorkerForMaintenance.ps1')
} else {
    foreach ($taskName in @('IndianHistoryStudioHostWatchdog','IndianHistoryStudioHost')) {
        if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) { Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue }
    }
}
docker compose down
if ($LASTEXITCODE -ne 0) { throw 'Docker shutdown failed.' }
New-Item -ItemType Directory -Path $stage | Out-Null
Expand-Archive -LiteralPath $zipPath -DestinationPath $stage
if (-not (Test-Path -LiteralPath (Join-Path $stage 'compose.yaml'))) { throw 'Invalid release package.' }
docker compose --env-file (Join-Path $root '.env') -f (Join-Path $stage 'compose.yaml') config | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Staged Compose validation failed.' }
robocopy $stage $root /E /R:2 /W:2 /XD '.git' 'node_modules' '__pycache__' 'Projects' 'Data' /XF '.env' '*.sqlite*' '*.db*' '*.log' '*.key' '*.pem' '*.zip'
if ($LASTEXITCODE -ge 8) { throw 'Source update failed. Restore source from Git; external data was not modified.' }
docker compose up -d --build
if ($LASTEXITCODE -ne 0) { throw 'Build failed. Follow UPGRADE-V068.md rollback instructions. Backup: ' + $backup }
& (Join-Path $root 'Install-Worker.ps1')
& (Join-Path $root 'Start-WorkerAfterMaintenance.ps1')
Write-Host 'Upgrade staged. Run WINDOWS-WORKER-RECOVERY-V068.md and ACCEPTANCE-TEST-V068.md.'
