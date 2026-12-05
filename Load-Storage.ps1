$cfg=@{}
Get-Content (Join-Path $PSScriptRoot '.env') | ForEach-Object { if($_ -match '^\s*(STUDIO_[A-Z_]+)\s*=\s*(.*)$'){$cfg[$Matches[1]]=$Matches[2].Trim().Trim('"').Trim("'")} }
foreach($k in @('STUDIO_PROJECTS_ROOT','STUDIO_DATA_ROOT')){if(-not $cfg[$k]){throw "Missing $k in .env"}}
$env:STUDIO_PROJECTS=$cfg['STUDIO_PROJECTS_ROOT']
$env:STUDIO_DB=Join-Path $cfg['STUDIO_DATA_ROOT'] 'studio.sqlite3'
$env:STUDIO_SOURCE_ROOT=$cfg['STUDIO_SOURCE_ROOT']
$port=if($cfg['STUDIO_PORT']){$cfg['STUDIO_PORT']}else{'8766'}
$env:STUDIO_URL="http://127.0.0.1:$port"
if($cfg['STUDIO_MIN_AVAILABLE_RAM_GIB']){$env:STUDIO_MIN_AVAILABLE_RAM_GIB=$cfg['STUDIO_MIN_AVAILABLE_RAM_GIB']}
if($cfg['STUDIO_PYTHON']){$env:STUDIO_PYTHON=$cfg['STUDIO_PYTHON']}
