param([string[]]$Services = @('vectors','storage','asr','gpu'))
$ErrorActionPreference='Stop'
$homeDir=$PSScriptRoot
$repo=(Resolve-Path "$homeDir\..\xzxg-shop").Path
if (!(Test-Path "$homeDir\local.key")) {
    [guid]::NewGuid().ToString('N') | Set-Content "$homeDir\local.key" -Encoding ascii
}
$token=(Get-Content "$homeDir\local.key" -Raw).Trim()
$ports=@{vectors=19531;storage=19000;asr=18004;gpu=18001}
$python=@{vectors="$homeDir\vector-env\Scripts\python.exe";asr='D:\miniconda\envs\sensevoice\python.exe';gpu='D:\miniconda\envs\new\python.exe'}
foreach($name in $Services){
    $port=$ports[$name]
    if(!$port){throw "Unknown service $name"}
    $pidPath="$homeDir\$name.pid"
    if(Test-Path $pidPath){
        $saved=Get-Content $pidPath | ConvertFrom-Json
        $existing=Get-Process -Id $saved.id -ErrorAction SilentlyContinue
        if ($existing -and $existing.StartTime.Ticks.ToString() -eq $saved.started) {continue}
    }
    $start=New-Object System.Diagnostics.ProcessStartInfo
    $start.UseShellExecute=$false
    $start.CreateNoWindow=$true
    $start.WorkingDirectory=$homeDir
    $vars=$start.EnvironmentVariables
    foreach($v in 'DASHSCOPE_API_KEY','AI_API_KEY','DEEPSEEK_API_KEY','MYSQL_DSN'){ $vars.Remove($v) }
    if($name -eq 'storage'){
        New-Item -ItemType Directory -Path "$homeDir\objects" -Force | Out-Null
        $start.FileName="$homeDir\rclone.exe"
        $sha=[Security.Cryptography.SHA256]::Create()
        $s3key=[BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes("s3-$token"))).Replace('-','').ToLowerInvariant()
        $sha.Dispose()
        $start.Arguments="serve s3 --addr 127.0.0.1:19000 --config NUL --auth-key xzxglocal,$s3key --log-file storage.log .\objects"
    }else{
        $start.FileName=$python[$name]
        $vars['SHOP_AI_HOME']=$homeDir
        if($name -eq 'vectors' -and (Test-Path "$homeDir\use-eval100")) { $vars['SHOP_AI_HOME']="$homeDir\eval100-v1" }
        $vars['SHOP_LOCAL_TOKEN']=$token
        $vars['HF_HUB_OFFLINE']='1'
        $vars['PYTHONUTF8']='1'
        $vars['PYTHONPATH']=if($name -eq 'gpu'){"$homeDir\gpu-libs"}else{''}
        $start.Arguments="-B -u ""$repo\deployments\local-ai\serve.py"" $name"
    }
    $proc=[Diagnostics.Process]::Start($start)
    @{id=$proc.Id;started=$proc.StartTime.Ticks.ToString()} | ConvertTo-Json | Set-Content $pidPath
}
foreach($name in $Services){
    $port=$ports[$name]
    $saved=Get-Content "$homeDir\$name.pid" | ConvertFrom-Json
    $ready=$false
    for($i=0;$i -lt 240;$i++){
        if(!(Get-Process -Id $saved.id -ErrorAction SilentlyContinue)){throw "$name failed: check $homeDir\$name.log"}
        if($name -eq 'storage'){
            $ready=[bool](Get-NetTCPConnection -LocalPort $port -State Listen -OwningProcess $saved.id -ErrorAction SilentlyContinue)
        }else{
            try{$ready=(Invoke-RestMethod "http://127.0.0.1:$port/health" -TimeoutSec 2).service -eq $name}catch{}
        }
        if($ready){break}
        Start-Sleep -Milliseconds 1000
    }
    if(!$ready){throw "$name timeout"}
    Write-Host "$name ready on 127.0.0.1:$port"
}
