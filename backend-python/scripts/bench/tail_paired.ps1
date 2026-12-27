# 尾部并发配对实测：SHOP_PARALLEL_TAIL=1/0 各跑一次 30 条任务（40 轮）。
# 用法（backend-python 目录）：.\scripts\bench\tail_paired.ps1 -Arm off
param([ValidateSet('on','off')][string]$Arm='off',[ValidateSet('on','off')][string]$Receipt='on')
$ErrorActionPreference='Stop'
$root=(Resolve-Path "$PSScriptRoot/../..").Path
$oldProvider=$env:SHOP_LLM_PROVIDER
$oldRun=$env:SHOP_BENCH_RUN
$oldKey=$env:DMXAPI_API_KEY
$oldProtocol=$env:SHOP_PROTOCOL
$oldCart=$env:SHOP_CART_PROMPT
$oldRouting=$env:SHOP_ROUTING
$oldTail=$env:SHOP_PARALLEL_TAIL
$oldReceipt=$env:SHOP_CART_RECEIPT
Push-Location $root
try {
    $env:SHOP_LLM_PROVIDER='dmxapi'
    $env:SHOP_PROTOCOL='v2'
    $env:SHOP_CART_PROMPT='p3'
    $env:SHOP_ROUTING='cases'
    $env:SHOP_PARALLEL_TAIL=if ($Arm -eq 'on') {'1'} else {'0'}
    $env:SHOP_CART_RECEIPT=if ($Receipt -eq 'on') {'1'} else {'0'}
    $env:SHOP_BENCH_RUN=if ($Receipt -eq 'off') {"receipt-off-30"} else {"parallel-tail-$Arm"}
    if (!$oldKey) {
        $secret=Get-Content -LiteralPath '../../xzxg-local/dmxapi.dpapi' | ConvertTo-SecureString
        $env:DMXAPI_API_KEY=[Net.NetworkCredential]::new('',$secret).Password
    }
    & .venv/Scripts/python.exe -B -X utf8 -u -m scripts.bench.run 30
    if ($LASTEXITCODE) { throw "Benchmark failed" }
    & .venv/Scripts/python.exe -B -X utf8 -u -m scripts.bench.retry_network
    if ($LASTEXITCODE) { throw "Network retry failed" }
    & .venv/Scripts/python.exe -B -X utf8 -u -m scripts.bench.report
    if ($LASTEXITCODE) { throw "Report failed" }
} finally {
    $env:SHOP_LLM_PROVIDER=$oldProvider
    $env:SHOP_PROTOCOL=$oldProtocol
    $env:SHOP_CART_PROMPT=$oldCart
    $env:SHOP_ROUTING=$oldRouting
    $env:SHOP_PARALLEL_TAIL=$oldTail
    $env:SHOP_CART_RECEIPT=$oldReceipt
    $env:SHOP_BENCH_RUN=$oldRun
    $env:DMXAPI_API_KEY=$oldKey
    Pop-Location
}
