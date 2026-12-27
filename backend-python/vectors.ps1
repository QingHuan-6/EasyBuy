$ErrorActionPreference='Stop'
function Test-ShopVectorServer {
    try { return (Invoke-RestMethod http://127.0.0.1:19532/health -TimeoutSec 2).service -eq 'python-vectors' } catch {return $false}
}
if (Test-ShopVectorServer) {return}
$python=Join-Path $PSScriptRoot '..\..\xzxg-local\vector-env\Scripts\python.exe'
$server=Start-Process -FilePath $python -ArgumentList '-X utf8 -B -u vector_server.py' -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -RedirectStandardError "$PSScriptRoot\vectors.log" -RedirectStandardOutput "$PSScriptRoot\vectors-out.log" -PassThru
for ($i=0;$i -lt 25;$i++) {
    if ($server.HasExited) { break }
    if (Test-ShopVectorServer) { $server.Id | Set-Content "$PSScriptRoot\vectors.pid"; return }
    Start-Sleep -Milliseconds 500
}
throw "Check vectors.log"
