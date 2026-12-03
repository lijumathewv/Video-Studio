param([Parameter(Mandatory=$true)][string]$Zip)
$ErrorActionPreference='Stop'
$root=$PSScriptRoot
Set-Location $root
$Zip=(Resolve-Path $Zip).Path
. (Join-Path $root 'Load-Storage.ps1')
$jobs=Invoke-RestMethod ($env:STUDIO_URL+'/api/jobs')
if (@($jobs | Where-Object {$_.status -in @('queued','running')}).Count) {throw 'Finish or cancel active jobs before upgrading.'}
foreach ($task in @('IndianHistoryStudioHost','IndianHistoryVideoStudio-Worker')) {if(Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue){Stop-ScheduledTask -TaskName $task;Disable-ScheduledTask -TaskName $task | Out-Null}}
# Foreground workers must be stopped by the operator before running this script.
docker compose down
if($LASTEXITCODE){throw 'Docker shutdown failed'}
$backup=Join-Path (Split-Path $root) ('StudioBackup-'+(Get-Date -Format yyyyMMdd-HHmmss))
New-Item -ItemType Directory $backup | Out-Null
Copy-Item (Split-Path $env:STUDIO_DB) $backup -Recurse
if(Test-Path '.env'){Copy-Item '.env' $backup}
Expand-Archive -Path $Zip -DestinationPath $root -Force
docker compose up -d --build
if($LASTEXITCODE){throw 'Build failed; backup retained'}
& (Join-Path $root 'Install-Worker.ps1')
