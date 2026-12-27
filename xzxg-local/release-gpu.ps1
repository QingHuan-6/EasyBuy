$ErrorActionPreference='Stop'
$pidPath="$PSScriptRoot\gpu.pid"
if (!(Test-Path $pidPath)){return}
$saved=Get-Content $pidPath | ConvertFrom-Json
$p=Get-Process -Id $saved.id -ErrorAction SilentlyContinue
if (!$p) {return}
if ($p.StartTime.Ticks.ToString() -ne $saved.started -or $p.Path -ne 'D:\miniconda\envs\new\python.exe'){throw 'GPU service identity mismatch'}
Stop-Process -InputObject $p
$p.WaitForExit(10000) | Out-Null
Write-Host 'GPU worker stopped. Run start.ps1 to reload models.'
