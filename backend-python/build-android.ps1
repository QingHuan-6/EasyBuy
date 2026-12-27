param([string]$Sdk='D:\androidsdk',[string]$Jdk='D:\androidstudio\jbr',[int]$Port=8081)
$ErrorActionPreference='Stop'
if ($Port -lt 1 -or $Port -gt 65535) {throw 'Invalid port'}
$source=Join-Path $PSScriptRoot '..\android-native'
$root=Join-Path $PSScriptRoot '.local\android'
$dest=Join-Path $root 'app'
New-Item -ItemType Directory -Path $dest -Force | Out-Null
foreach ($name in 'settings.gradle','build.gradle','gradle.properties') {
    Copy-Item -LiteralPath (Join-Path $source $name) -Destination $root -Force
}
# Copy only the app sources into a separate debug project, never touch Go client outputs.
$project=Get-Content -LiteralPath "$source\app\build.gradle" -Raw -Encoding utf8
if (!$project.Contains('http://10.0.2.2:8080/api/v1') -or !$project.Contains("applicationId 'com.xzxg.shop'")) {throw 'Inspect the Android template first'}
$project=$project.Replace('http://10.0.2.2:8080/api/v1',"http://10.0.2.2:$Port/api/v1").Replace("applicationId 'com.xzxg.shop'","applicationId 'com.xzxg.shop.python'")
$encoding=[Text.UTF8Encoding]::new($false)
[IO.File]::WriteAllText("$dest\build.gradle",$project,$encoding)
Copy-Item -LiteralPath "$source\app\src" -Destination $dest -Recurse -Force
$strings="$dest\src\main\res\values\strings.xml"
$xml=[IO.File]::ReadAllText($strings).Replace('name="app_name">','name="app_name">Py · ')
[IO.File]::WriteAllText($strings,$xml,$encoding)
$previousSdk=$env:ANDROID_HOME
$previousJava=$env:JAVA_HOME
try {
    $env:ANDROID_HOME=$Sdk
    $env:JAVA_HOME=$Jdk
    $aapt=Join-Path $Sdk 'build-tools\36.0.0\aapt2.exe'
    & "$source\gradlew.bat" --offline --no-daemon -p $root '-PshopCompileSdk=36' '-PshopBuildTools=36.0.0' "-Pandroid.aapt2FromMavenOverride=$aapt" ':app:assembleDebug'
    if ($LASTEXITCODE -ne 0) {throw 'Android build failed'}
    Copy-Item -LiteralPath "$dest\build\outputs\apk\debug\app-debug.apk" -Destination "$PSScriptRoot\.local\ShopAgent-Python-debug.apk" -Force
} finally {
    $env:ANDROID_HOME=$previousSdk
    $env:JAVA_HOME=$previousJava
}
