$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$python = (Get-Command python.exe -ErrorAction Stop).Source
$task = 'IndianHistoryStudioHost'
# The worker needs the interactive session for GetLastInputInfo.
$launcher = Join-Path $root 'Start-Host.cmd'
$action = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument ('/c ""' + $launcher + '""') -WorkingDirectory $root
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
Register-ScheduledTask -TaskName $task -Action $action -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $user) -Principal (New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive) -Settings (New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries) -Force
Write-Host 'Host worker registered for next login. Enable Docker Desktop startup separately.'
