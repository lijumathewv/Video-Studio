$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
python -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Python dependency installation failed' }
Push-Location frontend
try {
 npm.cmd install
 if ($LASTEXITCODE -ne 0) { throw 'npm install failed' }
 npm.cmd run build
 if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed' }
} finally { Pop-Location }
