# 运行 LLM-as-Judge 并做人工校准。用法：.\scripts\eval\run_judge.ps1 -RunDir ..\quality\agent_eval\runs\live-phase2-01
param([string]$RunDir='',[string]$Judge='')
$ErrorActionPreference='Stop'
$root=(Resolve-Path "$PSScriptRoot/../..").Path
$oldProvider=$env:SHOP_LLM_PROVIDER; $oldKey=$env:DMXAPI_API_KEY
Push-Location $root
try {
    $env:SHOP_LLM_PROVIDER='dmxapi'
    if (!$oldKey) {
        $secret=Get-Content -LiteralPath '../../xzxg-local/dmxapi.dpapi' | ConvertTo-SecureString
        $env:DMXAPI_API_KEY=[Net.NetworkCredential]::new('',$secret).Password
    }
    $args2 = @('-X','utf8','-m','scripts.eval.judge')
    if ($RunDir) { $args2 += @('--run-dir',$RunDir) }
    if ($Judge) { $args2 += @('--judge',$Judge) }
    & .venv/Scripts/python.exe @args2
    if ($LASTEXITCODE) { throw 'judge failed' }
} finally {
    $env:SHOP_LLM_PROVIDER=$oldProvider; $env:DMXAPI_API_KEY=$oldKey
    Pop-Location
}
