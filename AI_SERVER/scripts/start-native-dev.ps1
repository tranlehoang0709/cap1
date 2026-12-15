param([switch]$LogsOnly,[switch]$ElevateIfNeeded,[switch]$BusinessTrace,[string]$CalendarCreateTestConfig)
$ErrorActionPreference='Stop'
if ($ElevateIfNeeded -and -not $LogsOnly) {
    $identity=[Security.Principal.WindowsIdentity]::GetCurrent()
    $principal=New-Object Security.Principal.WindowsPrincipal($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        try {
            $arguments='-NoProfile -ExecutionPolicy Bypass -File "' + $PSCommandPath + '"'
            $child=Start-Process powershell.exe -Verb RunAs -ArgumentList $arguments -Wait -PassThru
            exit $child.ExitCode
        } catch { Write-Error 'Startup needs Tailscale access. Administrator approval was cancelled or failed.'; exit 1 }
    }
}
$repoRoot=Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$serverRoot=Join-Path $repoRoot 'AI_SERVER'
$evidence=Join-Path $serverRoot '.codex/prompt31l9b2c-evidence'
if ($BusinessTrace) {
    $active=Get-Content (Join-Path $serverRoot '.codex/prompt31l9b2-evidence/active-capture.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    Write-Output "Business trace: $($active.file)"
    while (-not (Test-Path -LiteralPath $active.file)) { Start-Sleep -Milliseconds 500 }
    Get-Content -LiteralPath $active.file -Tail 20 -Wait -Encoding UTF8
    exit
}
if ($LogsOnly) { Get-Content (Join-Path $serverRoot '.codex/prompt31l9b2-evidence/logs/ai_server.log') -Tail 40 -Wait -Encoding UTF8; exit }
function Listener([int]$Port) {
    $line=netstat -ano -p tcp | Select-String "^\s*TCP\s+\S+:$Port\s+\S+\s+LISTENING\s+(\d+)\s*$" | Select-Object -First 1
    if ($line) { return [int]$line.Matches[0].Groups[1].Value }
    return $null
}
function Launch([string]$Exe,[string[]]$Arguments,[string]$Name) {
    Start-Process -FilePath $Exe -ArgumentList $Arguments -WorkingDirectory $serverRoot -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $evidence "$Name-start.out.log") `
        -RedirectStandardError (Join-Path $evidence "$Name-start.err.log") | Out-Null
}
function WaitHttp([string]$Url,[int]$Seconds=50) {
    $end=(Get-Date).AddSeconds($Seconds)
    do { try { $r=Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec 4; if ($r.StatusCode -eq 200) { return } } catch {}
        Start-Sleep -Milliseconds 500
    } while ((Get-Date) -lt $end)
    throw "Readiness failed: $Url"
}
$privateFile=Join-Path $env:LOCALAPPDATA 'AIVA-IoT/native-dev/credentials.json'
if (-not (Test-Path -LiteralPath $privateFile)) { throw 'Missing preserved device configuration; do not reissue credentials.' }
$settings=Get-Content (Join-Path $evidence 'restart-settings.json') -Raw | ConvertFrom-Json
$python=Join-Path $serverRoot '.venv/Scripts/python.exe'
if (-not (Listener 43316)) {
    if (-not (Test-Path -LiteralPath (Join-Path $settings.mysqlData 'auto.cnf'))) { throw 'Existing test MySQL datadir missing. Do not initialize a replacement.' }
    Launch $settings.mysqlExe @('--no-defaults',"--datadir=$($settings.mysqlData)",'--port=43316','--bind-address=127.0.0.1','--mysqlx=0',"--log-error=$($settings.mysqlData)/mysql-native-dev.log") 'mysql'
    $end=(Get-Date).AddSeconds(30);while (-not (Listener 43316) -and (Get-Date) -lt $end) { Start-Sleep -Milliseconds 500 }
    if (-not (Listener 43316)) { throw 'MySQL 43316 not ready' }
}
if (-not (Listener 8001)) { Launch $settings.gemmaExe @('-m',$settings.gemmaModel,'--alias','ggml-org/gemma-4-e4b-it-GGUF:Q4_0','--host','0.0.0.0','--port','8001','-c','16384','-np','1','-ngl','99','-fa','auto','--jinja') 'gemma' }
WaitHttp 'http://127.0.0.1:8001/health'
if (-not $CalendarCreateTestConfig) { $CalendarCreateTestConfig=Join-Path $serverRoot 'config/native-development.json' }
if (Test-Path -LiteralPath $CalendarCreateTestConfig) {
    $env:CALENDAR_CREATE_TEST_CONFIG=(Resolve-Path -LiteralPath $CalendarCreateTestConfig).Path
    $grant=Get-Content -LiteralPath $CalendarCreateTestConfig -Raw | ConvertFrom-Json
    $env:ISOLATED_CALENDAR_CREATE_GRANTS=ConvertTo-Json -InputObject @($grant) -Compress
}
if (-not (Listener 43000)) { Launch 'node.exe' @('.codex/prompt31l9b2a-evidence/start-backend.cjs') 'backend' }
WaitHttp 'http://127.0.0.1:43000/health'
$env:SMOKE_TEST_DEVICE_ID='6'
if (-not $env:AIVA_NOTIFY_AUDIO_ORIGIN) {
    $env:AIVA_NOTIFY_AUDIO_ORIGIN='https://desktop-m27leua.tail022082.ts.net:8443'
}
if ($CalendarCreateTestConfig) {
    $env:CALENDAR_CREATE_TEST_CONFIG=(Resolve-Path -LiteralPath $CalendarCreateTestConfig).Path
}
if (-not (Listener 48002)) { Launch $python @('-B','-X','utf8','.codex/prompt31l9b2-evidence/start_isolated.py') 'ai' }
WaitHttp 'http://127.0.0.1:48002/ready'
if (-not (Listener 48081)) { Launch $python @('-B','-X','utf8','.codex/prompt31l9b2a-evidence/start-gateway.py') 'gateway' }
$end=(Get-Date).AddSeconds(20);while (-not (Listener 48081) -and (Get-Date) -lt $end) { Start-Sleep -Milliseconds 500 }
if (-not (Listener 48081)) { throw 'Gateway 48081 not ready' }
# Read-only: this launcher never publishes the Gateway. Publishing is a separate manual step.
if (Get-Command tailscale.exe -ErrorAction SilentlyContinue) {
    $funnel=& tailscale.exe funnel status --json
    if ($LASTEXITCODE -ne 0) { Write-Warning 'Funnel state not verified.' }
    elseif (($funnel -join '') -match '"AllowFunnel"') { Write-Warning 'A Funnel is already configured on this machine; this launcher did not create or change it.' }
} else { Write-Warning 'tailscale.exe not found; Funnel state not verified.' }
Write-Output 'NATIVE_DEV_SERVICES_READY (local only, nothing published; device handshake must be checked separately).'
Write-Output 'ws://127.0.0.1:48081/ws/robot'
