# 实时运行统一评测（购物类用例）。用法：.\scripts\eval\run_live.ps1 -Dataset basic_skill -Limit 3 -Label live-basic-smoke
param([string]$Dataset='basic_skill',[int]$Limit=3,[string]$Label='',[int]$Concurrency=3)
$ErrorActionPreference='Stop'
$root=(Resolve-Path "$PSScriptRoot/../..").Path
$oldProvider=$env:SHOP_LLM_PROVIDER; $oldKey=$env:DMXAPI_API_KEY
$oldProtocol=$env:SHOP_PROTOCOL; $oldCart=$env:SHOP_CART_PROMPT
$oldRouting=$env:SHOP_ROUTING; $oldTail=$env:SHOP_PARALLEL_TAIL
Push-Location $root
try {
    $env:SHOP_LLM_PROVIDER='dmxapi'; $env:SHOP_PROTOCOL='v2'; $env:SHOP_CART_PROMPT='p3'
    $env:SHOP_ROUTING='cases'; $env:SHOP_PARALLEL_TAIL='1'
    if (!$oldKey) {
        $secret=Get-Content -LiteralPath '../../xzxg-local/dmxapi.dpapi' | ConvertTo-SecureString
        $env:DMXAPI_API_KEY=[Net.NetworkCredential]::new('',$secret).Password
    }
    $args2 = @('-X','utf8','-m','scripts.eval.runner','--live','--dataset',$Dataset,'--limit',$Limit,'--concurrency',$Concurrency)
    if ($Label) { $args2 += @('--label',$Label) }
    & .venv/Scripts/python.exe @args2
    if ($LASTEXITCODE) { throw 'eval runner failed' }
} finally {
    $env:SHOP_LLM_PROVIDER=$oldProvider; $env:DMXAPI_API_KEY=$oldKey
    $env:SHOP_PROTOCOL=$oldProtocol; $env:SHOP_CART_PROMPT=$oldCart
    $env:SHOP_ROUTING=$oldRouting; $env:SHOP_PARALLEL_TAIL=$oldTail
    Pop-Location
}
