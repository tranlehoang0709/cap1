# Read-only status of llama-server, AI_SERVER Local, Robot Gateway and ngrok.
# Never starts, stops or changes anything and never prints secrets.
# -Gateway / -Tunnel: those parts are expected and count for the exit code.
# -Deep calls /ready, which loads STT/TTS. -CheckPublic sends one request to the public host.
# Exit code: 0 = ready, 1 = not ready / unavailable, 2 = configuration invalid.
[CmdletBinding()]
param(
    [ValidateRange(1, 65535)][int]$LlamaPort = 8001,
    [ValidateRange(1, 65535)][int]$AiPort = 8002,
    [string]$ModelAlias = '',
    [string]$Python = '',
    [string]$EnvFile = '',
    [switch]$ConfigOnly,
    [ValidateRange(1, 65535)][int]$GatewayPort = 8081,
    [ValidateRange(1, 65535)][int]$NgrokApiPort = 4040,
    [switch]$Gateway,
    [switch]$Tunnel,
    [switch]$Deep,
    [switch]$CheckPublic,
    [ValidateRange(1, 120)][int]$TimeoutSec = 15
)
$ErrorActionPreference = 'Stop'
$ServerRoot = Split-Path $PSScriptRoot -Parent
if (-not $Python) { $Python = Join-Path $ServerRoot '.venv\Scripts\python.exe' }
if (-not $EnvFile) { $EnvFile = Join-Path $ServerRoot '.env.local' }

# Configuration is validated by the application's own settings classes.
# Only field names and validator messages are printed, never input values.
$ConfigCheck = @'
import os, sys
from urllib.parse import urlsplit
if sys.version_info < (3, 14):
    print("python: AI_SERVER requires Python 3.14 or newer"); sys.exit(2)
root, env_file, port = sys.argv[1], sys.argv[2], int(sys.argv[3])
sys.path.insert(0, root)
from dotenv import load_dotenv
from pydantic import ValidationError
load_dotenv(env_file, override=False)
from app.core.runtime_config import LocalLLMSettings
from app.core.local_stt_config import LocalSTTSettings
from app.core.local_tts_config import LocalTTSSettings
from app.core.backend_config import BackendSettings
bad = []
loaded = {}
for cls in (LocalLLMSettings, LocalSTTSettings, LocalTTSSettings, BackendSettings):
    try:
        loaded[cls] = cls()
    except ValidationError as error:
        for item in error.errors(include_input=False, include_url=False, include_context=False):
            field = ".".join(str(part) for part in item["loc"]) or "-"
            bad.append(f"{cls.__name__}.{field}: {item['msg']}")
llm = loaded.get(LocalLLMSettings)
if llm is not None:
    if llm.api_key is None or not llm.api_key.get_secret_value().strip():
        bad.append("LOCAL_LLM_API_KEY: missing")
    if llm.chat_token is None:
        bad.append("LOCAL_LLM_CHAT_TOKEN: required for /ready")
    if urlsplit(llm.base_url).port != port:
        bad.append(f"LOCAL_LLM_BASE_URL: port does not match llama port {port}")
stt = loaded.get(LocalSTTSettings)
if stt is not None:
    print(f"stt: device={stt.device} compute_type={stt.compute_type}")
if len(sys.argv) > 4:
    from app.core.gateway_routing_config import GatewayRoutingSettings
    from app.robot_gateway import GatewayPublicSettings, _upstream_ws_url
    public = None
    for cls in (GatewayPublicSettings, GatewayRoutingSettings):
        try:
            value = cls()
            public = public or getattr(value, "public_host", None)
        except ValidationError as error:
            for item in error.errors(include_input=False, include_url=False, include_context=False):
                field = ".".join(str(part) for part in item["loc"]) or "-"
                bad.append(f"{cls.__name__}.{field}: {item['msg']}")
    try:
        _upstream_ws_url()
    except ValueError as error:
        bad.append(str(error))
    backend = loaded.get(BackendSettings)
    if backend is not None and backend.mode != "integrated":
        bad.append("AI_SERVER_BACKEND_MODE: the gateway requires integrated")
    if sys.argv[4] == "tunnel" and public is None:
        bad.append("AI_SERVER_GATEWAY_PUBLIC_HOST: required for the tunnel")
for line in bad:
    print(line)
sys.exit(2 if bad else 0)
'@

function Test-Configuration {
    if (-not (Test-Path -LiteralPath $EnvFile -PathType Leaf)) {
        Write-Host "config: CONFIG_INVALID (missing env file $EnvFile)"; return $false
    }
    if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
        Write-Host "config: CONFIG_INVALID (missing Python $Python)"; return $false
    }
    $mode = @()
    if ($Tunnel) { $mode = @('tunnel') } elseif ($Gateway) { $mode = @('gateway') }
    $output = $ConfigCheck | & $Python -B - $ServerRoot $EnvFile $LlamaPort @mode
    $ok = $LASTEXITCODE -eq 0
    $output | ForEach-Object { Write-Host "  $_" }
    Write-Host ("config: " + $(if ($ok) { 'VALID (settings only, not runtime readiness)' } else { 'CONFIG_INVALID' }))
    return $ok
}

function Get-EnvSetting([string]$Name) {
    # Process environment wins, matching run_local.py (override=False).
    $value = [Environment]::GetEnvironmentVariable($Name)
    if ($value) { return $value }
    if (Test-Path -LiteralPath $EnvFile -PathType Leaf) {
        foreach ($line in Get-Content -LiteralPath $EnvFile) {
            if ($line -match ('^\s*' + $Name + '\s*=\s*(.*?)\s*$')) { return $Matches[1].Trim('"', "'") }
        }
    }
    return ''
}

function Test-PortListening([int]$Port) {
    [bool](Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue)
}

function Invoke-Probe([string]$Url, [hashtable]$Headers = @{}) {
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri $Url -Headers $Headers -TimeoutSec $TimeoutSec -MaximumRedirection 0
        return @{ Code = [int]$response.StatusCode; Body = [string]$response.Content }
    } catch {
        $code = 0
        if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode }
        return @{ Code = $code; Body = [string]$_.ErrorDetails.Message }
    }
}

function ConvertFrom-Body([string]$Body) {
    try { return ($Body | ConvertFrom-Json) } catch { return $null }
}

function Get-LlamaStatus {
    $listening = Test-PortListening $LlamaPort
    $running = $listening -or [bool](Get-Process -Name 'llama-server' -ErrorAction SilentlyContinue)
    $health = $false; $model = ''; $state = 'UNAVAILABLE'
    if ($running) { $state = 'PROCESS_RUNNING' }
    if ($listening) {
        $state = 'PORT_LISTENING'
        $health = (Invoke-Probe "http://127.0.0.1:$LlamaPort/health").Code -eq 200
    }
    if ($health) {
        $state = 'HEALTH_READY'
        $headers = @{}
        $key = Get-EnvSetting 'LOCAL_LLM_API_KEY'
        if ($key) { $headers['Authorization'] = "Bearer $key" }
        $reply = Invoke-Probe "http://127.0.0.1:$LlamaPort/v1/models" $headers
        if ($reply.Code -eq 401 -or $reply.Code -eq 403) { $state = 'CONFIG_INVALID' }
        $json = ConvertFrom-Body $reply.Body
        if ($reply.Code -eq 200 -and $json -and @($json.data).Count -eq 1 -and $json.data[0].id) {
            $model = [string]$json.data[0].id
            $state = 'MODEL_LOADED'
            if ($ModelAlias -and $model -cne $ModelAlias) { $state = 'CONFIG_INVALID' }
        }
    }
    Write-Host "llama-server: process_running=$running port_listening=$listening health_ready=$health model='$model' state=$state"
    return $state
}

function Get-ProcessByScript([string]$Script) {
    [bool](Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -like "*$Script*" })
}

function Get-AiServerStatus {
    $listening = Test-PortListening $AiPort
    $running = $listening -or (Get-ProcessByScript 'run_local.py')
    $state = 'UNAVAILABLE'; $health = $false; $voice = 'NOT_CHECKED'
    if ($running) { $state = 'PROCESS_RUNNING' }
    if ($listening) {
        $state = 'PORT_LISTENING'
        # /health and /ready load STT/TTS; the OpenAPI document has no side effects.
        $json = ConvertFrom-Body (Invoke-Probe "http://127.0.0.1:$AiPort/openapi.json").Body
        if ($json -and $json.info.title -eq 'AIVA-IoT AI Server' -and $json.paths.'/local/chat') {
            $health = $true; $state = 'HEALTH_READY'
        }
    }
    if ($Deep -and $listening) {
        $reply = Invoke-Probe "http://127.0.0.1:$AiPort/ready"
        $json = ConvertFrom-Body $reply.Body
        $voice = 'False'
        if ($json -and $json.runtime -eq 'local') {
            Write-Host ("  llm=$($json.llama_server.status) $($json.llama_server.reason) " +
                "stt=$($json.stt.status) $($json.stt.reason) tts=$($json.tts.status) $($json.tts.reason) " +
                "chat_auth=$($json.chat_auth)")
            if ($json.llama_server.reason -eq 'invalid_local_configuration') { $state = 'CONFIG_INVALID' }
            if ($reply.Code -eq 200 -and $json.status -eq 'READY') { $voice = 'True' }
        }
    }
    Write-Host "ai-server-local: process_running=$running port_listening=$listening health_ready=$health voice_ready=$voice state=$state"
    if ($Deep -and $voice -ne 'True' -and $state -eq 'HEALTH_READY') { return 'VOICE_NOT_READY' }
    return $state
}

function Get-GatewayStatus {
    $listening = Test-PortListening $GatewayPort
    $running = $listening -or (Get-ProcessByScript 'run_robot_gateway.py')
    $state = 'UNAVAILABLE'; $health = $false
    if ($running) { $state = 'PROCESS_RUNNING' }
    if ($listening) {
        $state = 'PORT_LISTENING'
        $json = ConvertFrom-Body (Invoke-Probe "http://127.0.0.1:$GatewayPort/gateway/health").Body
        if ($json -and $json.service -eq 'aiva-robot-gateway') {
            if ($json.authorization_ready) { $health = $true; $state = 'HEALTH_READY' }
            else { $state = 'CONFIG_INVALID' }
        }
    }
    Write-Host "robot-gateway: process_running=$running port_listening=$listening health_ready=$health state=$state"
    return $state
}

function Get-TunnelStatus {
    $publicHost = Get-EnvSetting 'AI_SERVER_GATEWAY_PUBLIC_HOST'
    $running = [bool](Get-Process -Name 'ngrok' -ErrorAction SilentlyContinue)
    $established = $false; $state = 'UNAVAILABLE'
    if ($running) { $state = 'PROCESS_RUNNING' }
    $json = ConvertFrom-Body (Invoke-Probe "http://127.0.0.1:$NgrokApiPort/api/tunnels").Body
    foreach ($item in @($json.tunnels)) {
        if (-not $item) { continue }
        $target = [string]$item.config.addr
        if ($target -notmatch ('^(https?://)?(127\.0\.0\.1|localhost):' + $GatewayPort + '$')) {
            Write-Host "  tunnel targets '$target': only the gateway port $GatewayPort may be public"
            $state = 'CONFIG_INVALID'
        } elseif ($publicHost -and $item.public_url -eq "https://$publicHost") {
            $established = $true
            if ($state -ne 'CONFIG_INVALID') { $state = 'TUNNEL_ESTABLISHED' }
        }
    }
    $endpoint = 'NOT_CHECKED'
    if ($CheckPublic -and $publicHost) {
        # The gateway answers an unknown path with its own 404; this proves the whole route.
        $reply = Invoke-Probe "https://$publicHost/"
        $endpoint = if ($reply.Code -eq 404 -and $reply.Body -eq 'Not found') { 'AVAILABLE' } else { 'UNAVAILABLE' }
    }
    Write-Host "ngrok: process_running=$running public_host_configured=$([bool]$publicHost) tunnel_established=$established public_endpoint=$endpoint state=$state"
    if ($endpoint -eq 'UNAVAILABLE' -and $state -eq 'TUNNEL_ESTABLISHED') { return 'PUBLIC_UNAVAILABLE' }
    return $state
}

$valid = Test-Configuration
if ($ConfigOnly) { if ($valid) { exit 0 } else { exit 2 } }
$llama = Get-LlamaStatus
$ai = Get-AiServerStatus
$gatewayState = Get-GatewayStatus
$tunnelState = Get-TunnelStatus
if (-not $Deep) { Write-Host 'runtime: voice readiness NOT_CHECKED (use -Deep)' }
$states = @($llama, $ai)
if ($Gateway -or $Tunnel) { $states += $gatewayState }
if ($Tunnel) { $states += $tunnelState }
# A tunnel to anything but the gateway is an exposure, whatever was requested.
if (-not $valid -or ($states -contains 'CONFIG_INVALID') -or $tunnelState -eq 'CONFIG_INVALID') { exit 2 }
$ready = $llama -eq 'MODEL_LOADED' -and $ai -eq 'HEALTH_READY'
if ($Gateway -or $Tunnel) { $ready = $ready -and $gatewayState -eq 'HEALTH_READY' }
if ($Tunnel) { $ready = $ready -and $tunnelState -eq 'TUNNEL_ESTABLISHED' }
if ($ready) { exit 0 }
exit 1
