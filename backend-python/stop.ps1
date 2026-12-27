param([int]$Port=8081)
$ErrorActionPreference='Stop'
$pidFile=Join-Path $PSScriptRoot "server-$Port.pid"
$launcher=[int](Get-Content -LiteralPath $pidFile)
$listener=Get-NetTCPConnection -State Listen -LocalPort $Port -LocalAddress '127.0.0.1'
$server=Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
if (($server.ParentProcessId -ne $launcher -and $server.ProcessId -ne $launcher) -or
    $server.CommandLine -notmatch "uvicorn (?:app|shop)\.main:app --host 127\.0\.0\.1 --port $Port( |$)") {
    throw 'Port owner does not match the Python service'
}
Stop-Process -Id $server.ProcessId
Wait-Process -Id $server.ProcessId -Timeout 5 -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $pidFile
