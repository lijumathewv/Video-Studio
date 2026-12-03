$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
if (-not (Test-Path 'frontend/dist/index.html')) { throw 'Run Install-Studio.ps1 first' }
Write-Host 'Open http://127.0.0.1:8765 in your browser. Ctrl+C stops the server. Do not stop during rendering.'
python -m uvicorn server:app --host 127.0.0.1 --port 8765
