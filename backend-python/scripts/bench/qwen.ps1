# 默认只跑三个案例。断点续跑时只处理未完成任务，保留失败结果。
param([ValidateRange(1,30)][int]$Limit=3,[ValidateSet('v1','v2')][string]$Protocol='v1',[switch]$CartP3)
if ($CartP3 -and $Protocol -ne 'v2') { throw 'CartP3 requires -Protocol v2' }
$ErrorActionPreference='Stop'
$root=(Resolve-Path "$PSScriptRoot/../..").Path
$oldProvider=$env:SHOP_LLM_PROVIDER
$oldRun=$env:SHOP_BENCH_RUN
$oldKey=$env:DMXAPI_API_KEY
$oldProtocol=$env:SHOP_PROTOCOL
$oldCart=$env:SHOP_CART_PROMPT
Push-Location $root
try {
    $env:SHOP_LLM_PROVIDER='dmxapi'
    $env:SHOP_PROTOCOL=$Protocol
    $prefix = switch ($env:SHOP_DMX_MODEL) {
        'qwen4-35b-a3b' { 'qwen4' }
        'qwen3.8-flash' { 'qwen38-flash' }
        default { if ($env:SHOP_DMX_MODEL) { throw 'Unsupported benchmark model' }; 'qwen38-flash' }
    }
    $env:SHOP_BENCH_RUN=if ($Protocol -eq 'v2') {"$prefix-protocol-v2"} else {"$prefix-dmx-json-v1"}
    $env:SHOP_CART_PROMPT='p0'
    if ($CartP3) {
        $env:SHOP_CART_PROMPT='p3'
        $env:SHOP_BENCH_RUN="$prefix-cart-p3"
    }
    if (!$oldKey) {
        $secret=Get-Content -LiteralPath '../../xzxg-local/dmxapi.dpapi' | ConvertTo-SecureString
        $env:DMXAPI_API_KEY=[Net.NetworkCredential]::new('',$secret).Password
    }
    & .venv/Scripts/python.exe -B -X utf8 -u -m scripts.bench.run $Limit
    if ($LASTEXITCODE) { throw "Benchmark failed" }
    if ($Limit -eq 30) {
        & .venv/Scripts/python.exe -B -X utf8 -u -m scripts.bench.retry_network
        if ($LASTEXITCODE) { throw "Network retry failed" }
        & .venv/Scripts/python.exe -B -X utf8 -m scripts.bench.report
        if ($LASTEXITCODE) { throw "Report failed" }
    }
} finally {
    $env:SHOP_LLM_PROVIDER=$oldProvider
    $env:SHOP_PROTOCOL=$oldProtocol
    $env:SHOP_CART_PROMPT=$oldCart
    $env:SHOP_BENCH_RUN=$oldRun
    $env:DMXAPI_API_KEY=$oldKey
    Pop-Location
}
