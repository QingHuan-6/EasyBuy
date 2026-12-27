# 运行感知模块（意图识别）评测。用法：.\scripts\eval\run_intent.ps1 -Label eval-intent-01
param([string]$Label='eval-intent-01',[int]$Limit=0,[int]$Concurrency=4)
$ErrorActionPreference='Stop'
$root=(Resolve-Path "$PSScriptRoot/../..").Path
$oldProvider=$env:SHOP_LLM_PROVIDER; $oldKey=$env:DMXAPI_API_KEY; $oldRouting=$env:SHOP_ROUTING
Push-Location $root
try {
    $env:SHOP_LLM_PROVIDER='dmxapi'; $env:SHOP_ROUTING='cases'
    if (!$oldKey) {
        $secret=Get-Content -LiteralPath '../../xzxg-local/dmxapi.dpapi' | ConvertTo-SecureString
        $env:DMXAPI_API_KEY=[Net.NetworkCredential]::new('',$secret).Password
    }
    & .venv/Scripts/python.exe -X utf8 -m scripts.eval.intent_eval --label $Label --limit $Limit --concurrency $Concurrency
    if ($LASTEXITCODE) { throw 'intent eval failed' }
} finally {
    $env:SHOP_LLM_PROVIDER=$oldProvider; $env:DMXAPI_API_KEY=$oldKey; $env:SHOP_ROUTING=$oldRouting
    Pop-Location
}
