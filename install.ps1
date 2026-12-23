param(
    [Parameter(Mandatory)][string]$Root,
    [Parameter(Mandatory)][string]$State,
    [Parameter(Mandatory)][string]$Workspace,
    [string]$Python = 'pythonw.exe'
)
$ErrorActionPreference = 'Stop'
$executable = (Get-Command $Python -CommandType Application | Select-Object -First 1).Source
$scriptPath = Join-Path $PSScriptRoot 'sam.py'
$paths = foreach ($folder in @($Root, $State, $Workspace)) {
    if (![IO.Path]::IsPathRooted($folder)) { throw 'Use absolute paths' }
    [IO.Path]::GetFullPath($folder).TrimEnd('\')
}
$arguments = '-B "{0}" --root "{1}" --state "{2}" --workspace "{3}"' -f $scriptPath,$paths[0],$paths[1],$paths[2]
$action = New-ScheduledTaskAction -Execute $executable -Argument $arguments
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddSeconds(10) -RepetitionInterval (New-TimeSpan -Minutes 5)
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable
$principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'Structured Agent Memory' -Action $action -Trigger $trigger -Settings $settings -Principal $principal
