$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$repo = (Resolve-Path '..\xzxg-shop').Path
function Test-ShopPort($port) {
    $c = New-Object Net.Sockets.TcpClient
    try { $c.Connect('127.0.0.1',$port); return $true } catch { return $false } finally { $c.Dispose() }
}
function Wait-ShopPort($port) {
    for ($i=0;$i -lt 60;$i++) {
        if (Test-ShopPort $port) { return }
        Start-Sleep -Milliseconds 500
    }
    throw "Port $port unavailable. Check logs in $PSScriptRoot"
}
function Start-ShopService($exe,$arguments,$dir,$name) {
    $opts = @{FilePath=$exe;WorkingDirectory=$dir;WindowStyle='Hidden';RedirectStandardOutput="$PSScriptRoot\$name.log";RedirectStandardError="$PSScriptRoot\$name.err"}
    if ($arguments) { $opts.ArgumentList=$arguments }
    Start-Process @opts
}
$data = "$PSScriptRoot\mysql-data"
if (!(Test-Path db.key)) { [guid]::NewGuid().ToString('N') | Set-Content db.key -Encoding ascii }
$key = (Get-Content db.key -Raw).Trim()
if (!(Test-ShopPort 13306)) {
    if (!(Test-Path $data)) {
        mysqld.exe --no-defaults --initialize-insecure --datadir=$data --console
        if ($LASTEXITCODE) { throw 'MySQL initialization failed' }
    }
    @("ALTER USER 'root'@'localhost' IDENTIFIED BY '$key';","CREATE DATABASE IF NOT EXISTS xzxg_shop CHARACTER SET utf8mb4;") | Set-Content init.sql -Encoding ascii
    Start-ShopService 'mysqld.exe' "--no-defaults --datadir=$data --bind-address=127.0.0.1 --port=13306 --mysqlx=OFF --init-file=$PSScriptRoot\init.sql --console" $PSScriptRoot 'db'
    Wait-ShopPort 13306
}
$localAI = Test-Path "$PSScriptRoot\local.key"
if ($localAI) {
    & "$PSScriptRoot\services.ps1" -Services asr,vectors,storage,gpu
}
if (!(Test-ShopPort 8080)) {
    Push-Location "$repo\backend"
    try {
        & "$PSScriptRoot\go\bin\go.exe" build -o "$PSScriptRoot\shop-api.exe" ./cmd/api
        if ($LASTEXITCODE) { throw 'Go build failed' }
        $shopDb='xzxg_shop'
        $previousMigration=$env:RUN_MIGRATIONS
        if(Test-Path "$PSScriptRoot\use-eval100"){ $shopDb='xzxg_eval100_v1'; $env:RUN_MIGRATIONS='false' }
        $env:MYSQL_DSN="root:$key@tcp(127.0.0.1:13306)/${shopDb}?parseTime=true&loc=Local"
        $env:API_ADDR='127.0.0.1:8080'
        $env:BOOTSTRAP_VECTOR_INDEX='false'
        if ($localAI) {
            $env:SHOP_LOCAL_TOKEN=(Get-Content "$PSScriptRoot\local.key" -Raw).Trim()
            $env:SHOP_ASR_LOCAL='1'
            $env:BOOTSTRAP_VECTOR_INDEX='true'
        }
        $oldKey = $env:DEEPSEEK_API_KEY
        try {
            $env:SHOP_USE_DEEPSEEK='true'
            if (Test-Path "$PSScriptRoot\deepseek.dpapi") {
                $secret = Get-Content "$PSScriptRoot\deepseek.dpapi" | ConvertTo-SecureString
                try { $env:DEEPSEEK_API_KEY = [Net.NetworkCredential]::new('', $secret).Password }
                finally { $secret.Dispose() }
            }
            Start-ShopService "$PSScriptRoot\shop-api.exe" '' "$repo\backend" 'api'
        } finally {
            $env:DEEPSEEK_API_KEY = $oldKey
            Remove-Item Env:SHOP_USE_DEEPSEEK -ErrorAction SilentlyContinue
            Remove-Item Env:SHOP_LOCAL_TOKEN,Env:SHOP_ASR_LOCAL -ErrorAction SilentlyContinue
        }
    } finally { $env:RUN_MIGRATIONS=$previousMigration; Pop-Location; Remove-Item Env:MYSQL_DSN -ErrorAction SilentlyContinue }
    Wait-ShopPort 8080
}
if (!(Test-ShopPort 5173)) {
    Start-ShopService (Get-Command node.exe).Source 'node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5173 --strictPort' "$repo\frontend" 'vite'
    Wait-ShopPort 5173
}
Invoke-RestMethod http://127.0.0.1:5173/api/v1/health
Write-Host 'http://127.0.0.1:5173/'
