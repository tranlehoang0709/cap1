param(
    [ValidateSet('Build', 'Flash')][string]$Action = 'Build',
    [Parameter(Mandatory=$true)][string]$IdfPath,
    [Parameter(Mandatory=$true)][string]$ToolsPath,
    [Parameter(Mandatory=$true)][string]$PythonEnv,
    [string]$Port = 'COM4',
    [string]$BuildConfig = 'config.json',
    [string]$BuildName = 'esp32-s3-n16r8-tft-inmp441-max98357a'
)
$ErrorActionPreference = 'Stop'
$firmwareRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $firmwareRoot
$python = Join-Path $PythonEnv 'Scripts/python.exe'
$exportScript = Join-Path $IdfPath 'export.ps1'
if (-not (Test-Path -LiteralPath $python) -or -not (Test-Path -LiteralPath $exportScript)) {
    throw 'ESP-IDF SDK/Python environment missing. Update custom_idf_* in platformio.ini.'
}
$env:IDF_PATH = $IdfPath
$env:IDF_TOOLS_PATH = $ToolsPath
$env:IDF_PYTHON_ENV_PATH = $PythonEnv
. $exportScript
$name = 'esp32-s3-n16r8-tft-inmp441-max98357a'
if ($Action -eq 'Build') {
    & $python 'scripts/build.py' 'custom/esp32-s3-n16r8' --config $BuildConfig --name $BuildName
    exit $LASTEXITCODE
}
$selection = 'CONFIG_BOARD_TYPE_ESP32_S3_N16R8_TFT_INMP441_MAX98357A=y'
if (-not (Test-Path -LiteralPath 'sdkconfig') -or
    -not ((Get-Content -LiteralPath 'sdkconfig') -contains $selection)) {
    throw 'Wrong board selected. Run PlatformIO Build before Upload.'
}
& $python (Join-Path $IdfPath 'tools/idf.py') -p $Port flash
exit $LASTEXITCODE
