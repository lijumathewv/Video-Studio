param([string]$Destination = 'D:\Youtube\VideoStudioReleases\VideoStudio-v0.6.8.zip')
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$destinationPath = [IO.Path]::GetFullPath($Destination)
$stage = Join-Path ([IO.Path]::GetTempPath()) ('VideoStudio-v068-release-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $stage | Out-Null
try {
    robocopy $root $stage /E /R:1 /W:1 /XD '.git' '.venv' 'node_modules' 'dist' '__pycache__' 'Projects' 'Data' 'Logs' /XF '.env' '*.sqlite*' '*.db*' '*.log' '*.pyc' '*.key' '*.pem' '*.zip' '*.bak' '*.tmp' '*~'
    if ($LASTEXITCODE -ge 8) { throw 'Release staging failed.' }
    if (Test-Path -LiteralPath $destinationPath) { throw 'Destination already exists: ' + $destinationPath }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::CreateFromDirectory($stage,$destinationPath,[IO.Compression.CompressionLevel]::Optimal,$false)
    Get-FileHash -Algorithm SHA256 -LiteralPath $destinationPath
} finally {
    if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
}
