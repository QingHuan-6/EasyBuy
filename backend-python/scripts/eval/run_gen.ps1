# 生成评测集候选并质检。用法：.\scripts\eval\run_gen.ps1 -Name gen-knowledge-01 -N 30 -Sample 20
param([string]$Name='gen-knowledge-01',[int]$N=30,[int]$Sample=20,[int]$Seed=20261227)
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
    & .venv/Scripts/python.exe -X utf8 -m scripts.eval.gen_eval generate --name $Name --n $N --sample $Sample --seed $Seed
    if ($LASTEXITCODE) { throw 'gen_eval failed' }
} finally {
    $env:SHOP_LLM_PROVIDER=$oldProvider; $env:DMXAPI_API_KEY=$oldKey
    Pop-Location
}
