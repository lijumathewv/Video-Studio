$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
Set-Location $root
. (Join-Path $root 'Load-Storage.ps1')
$logDir=Join-Path (Split-Path $env:STUDIO_DB) 'Logs'
$python = (Get-Command python.exe -ErrorAction Stop).Source
New-Item -ItemType Directory -Force $logDir | Out-Null
$mutex = New-Object System.Threading.Mutex($false, 'Local\VideoStudioHostWorker')
if (-not $mutex.WaitOne(0)) { exit 0 }
try {
    while ($true) {
        try {
            & $python -u (Join-Path $root 'StudioApp\worker.py') *>> (Join-Path $logDir 'windows-worker.log')
            $code = $LASTEXITCODE
            Add-Content (Join-Path $logDir 'windows-worker.log') "$(Get-Date -Format o) Worker exited ($code); restarting in 30 seconds"
        } catch {
            Add-Content (Join-Path $logDir 'windows-worker.log') "$(Get-Date -Format o) Worker launch failed: $_"
        }
        Start-Sleep -Seconds 30
    }
} finally { $mutex.ReleaseMutex(); $mutex.Dispose() }
