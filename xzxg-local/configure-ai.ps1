$ErrorActionPreference = 'Stop'
$secret = Read-Host 'Paste NEW DeepSeek official API key and press Enter' -AsSecureString
try {
    if ([Net.NetworkCredential]::new('', $secret).Password -notmatch '^sk-[^\s]+$') {
        throw 'Expected a DeepSeek API key starting with sk- and no spaces.'
    }
    $headers = @{Authorization='Bearer ' + [Net.NetworkCredential]::new('', $secret).Password}
    try {
        $models = Invoke-RestMethod -Uri 'https://api.deepseek.com/models' -Headers $headers -MaximumRedirection 0 -TimeoutSec 25
        if ($models.data.id -notcontains 'deepseek-flash') {throw 'Model not available'}
    } catch {throw 'DeepSeek API key or model check failed. Check the official account and network. Nothing saved.'}
    finally { $headers.Clear() }
    $secret | ConvertFrom-SecureString | Set-Content "$PSScriptRoot\deepseek.dpapi" -Encoding ascii
} finally { $secret.Dispose() }
Get-Process -Name shop-api -ErrorAction SilentlyContinue |
    Where-Object { $_.Path -eq "$PSScriptRoot\shop-api.exe" } |
    ForEach-Object { Stop-Process -InputObject $_; $_.WaitForExit(10000) | Out-Null }
& "$PSScriptRoot\start.ps1"
