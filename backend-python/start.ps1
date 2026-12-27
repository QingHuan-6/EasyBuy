param([int]$Port=8081,[switch]$UseDeepSeek,[switch]$UseDmxApi)
if ($UseDeepSeek -and $UseDmxApi) { throw 'Choose one model provider' }
$ErrorActionPreference='Stop'
$python=Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$base="http://127.0.0.1:$Port/api/v1"
if (Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue) { throw "Port $Port in use" }
& "$PSScriptRoot\vectors.ps1"
$previous=$env:DEEPSEEK_API_KEY
$previousDmx=$env:DMXAPI_API_KEY
$previousProvider=$env:SHOP_LLM_PROVIDER
$previousRouting=$env:SHOP_ROUTING
$previousProtocol=$env:SHOP_PROTOCOL
$previousCart=$env:SHOP_CART_PROMPT
try {
    $env:SHOP_LLM_PROVIDER='deepseek'
    $env:DMXAPI_API_KEY=$null
    $env:DEEPSEEK_API_KEY=$null
    if ($UseDmxApi) {
        $env:SHOP_LLM_PROVIDER='dmxapi'
        # Keep explicit overrides and restrict tested defaults to the Flash profile.
        if ((!$env:SHOP_DMX_MODEL -or $env:SHOP_DMX_MODEL -ceq 'qwen3.8-flash')) {
            if (!$env:SHOP_PROTOCOL) { $env:SHOP_PROTOCOL='v2' }
            if (!$env:SHOP_CART_PROMPT -and $env:SHOP_PROTOCOL -eq 'v2') { $env:SHOP_CART_PROMPT='p3' }
            if (!$env:SHOP_ROUTING) {
                if (Test-Path -LiteralPath "$PSScriptRoot/.local/case-router/bge-m3.json" -PathType Leaf) {
                    $env:SHOP_ROUTING='cases'
                } else {
                    Write-Warning 'Case index missing. Using two-stage routing. Build with python -m scripts.build_case_index.'
                    $env:SHOP_ROUTING='two'
                }
            }
            Write-Output "Flash routing=$env:SHOP_ROUTING protocol=$env:SHOP_PROTOCOL cart=$env:SHOP_CART_PROMPT"
        }
        $env:DMXAPI_API_KEY=$previousDmx
        if (!$previousDmx) {
            $secret=Get-Content (Join-Path $PSScriptRoot '..\..\xzxg-local\dmxapi.dpapi') | ConvertTo-SecureString
            $env:DMXAPI_API_KEY=[Net.NetworkCredential]::new('',$secret).Password
        }
    }
    if ($UseDeepSeek) {
        $env:DEEPSEEK_API_KEY=$previous
        if (!$previous) {
            $secret=Get-Content (Join-Path $PSScriptRoot '..\..\xzxg-local\deepseek.dpapi') | ConvertTo-SecureString
            $env:DEEPSEEK_API_KEY=[Net.NetworkCredential]::new('',$secret).Password
        }
    }
    $server=Start-Process -FilePath $python -ArgumentList "-B -m uvicorn app.main:app --host 127.0.0.1 --port $Port --no-access-log" -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -RedirectStandardError "$PSScriptRoot\server-$Port.log" -RedirectStandardOutput "$PSScriptRoot\out-$Port.log" -PassThru
} finally {
    $env:DEEPSEEK_API_KEY=$previous
    $env:DMXAPI_API_KEY=$previousDmx
    $env:SHOP_LLM_PROVIDER=$previousProvider
    $env:SHOP_ROUTING=$previousRouting
    $env:SHOP_PROTOCOL=$previousProtocol
    $env:SHOP_CART_PROMPT=$previousCart
}
for ($i=0;$i -lt 40;$i++) {
    if ($server.HasExited) { break }
    Start-Sleep -Milliseconds 500
    try { $health=Invoke-RestMethod "$base/health" -TimeoutSec 2 } catch { continue }
    if ($health.status -eq 'ok') {
        $server.Id | Set-Content "$PSScriptRoot\server-$Port.pid"
        Write-Output "Python $base (DeepSeek=$UseDeepSeek DMXAPI=$UseDmxApi)"
        return
    }
}
throw "Check server-$Port.log"
