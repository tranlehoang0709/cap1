# Starts llama-server (Vulkan build, loopback only) and then AI_SERVER Local
# (scripts/run_local.py, 127.0.0.1:8002). Only on request:
#   -StartGateway  Robot Gateway (scripts/run_robot_gateway.py, 127.0.0.1:8081)
#   -StartNgrok    ngrok tunnel to the gateway port only (this exposes it to the Internet)
# Never stops or restarts a running process and never writes configuration.
# The NVIDIA launcher (run.bat) is independent of this script.
#
# Example (paths are machine specific):
#   .\start_local_stack.ps1 -LlamaExe <llama-server.exe> -ModelPath <model.gguf> `
#       -ModelAlias <Backend local model code> -ApiKeyFile <api-keys.txt> -DryRun
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$LlamaExe,
    [Parameter(Mandatory = $true)][string]$ModelPath,
    # Must equal the model code the Backend resolves for the Local provider.
    [Parameter(Mandatory = $true)][ValidatePattern('^[A-Za-z0-9._:/-]+$')][string]$ModelAlias,
    [Parameter(Mandatory = $true)][string]$ApiKeyFile,
    [ValidateRange(1, 65535)][int]$LlamaPort = 8001,
    [ValidateRange(512, 131072)][int]$ContextSize = 8192,
    [ValidateRange(0, 999)][int]$GpuLayers = 999,
    # 0 / empty = leave the llama-server default.
    [ValidateRange(0, 64)][int]$Parallel = 0,
    [ValidateRange(0, 8192)][int]$BatchSize = 0,
    [ValidatePattern('^[A-Za-z0-9,]*$')][string]$Device = '',
    # Empty = leave the llama-server default.
    [ValidateSet('', 'auto', 'on', 'off')][string]$FlashAttention = '',
    [string]$Python = '',
    [string]$EnvFile = '',
    [string]$LogDir = '',
    [ValidateRange(5, 900)][int]$StartTimeoutSec = 180,
    [switch]$DryRun,
    [switch]$StartGateway,
    [switch]$StartNgrok,
    [ValidateRange(1, 65535)][int]$GatewayPort = 8081,
    [string]$NgrokExe = '',
    # ngrok reads its own authtoken from this file or NGROK_AUTHTOKEN; never passed as an argument.
    [string]$NgrokConfig = '',
    [string]$NgrokTrafficPolicy = '',
    [ValidateRange(1, 65535)][int]$NgrokApiPort = 4040
)
$ErrorActionPreference = 'Stop'
$ServerRoot = Split-Path $PSScriptRoot -Parent
$StatusScript = Join-Path $PSScriptRoot 'status_local_stack.ps1'
$AiPort = 8002  # fixed by run_local.py
$DefaultEnvFile = Join-Path $ServerRoot '.env.local'
if (-not $Python) { $Python = Join-Path $ServerRoot '.venv\Scripts\python.exe' }
if (-not $EnvFile) { $EnvFile = $DefaultEnvFile }
if (-not $LogDir) { $LogDir = Join-Path $env:LOCALAPPDATA 'AIVA-IoT\logs' }

foreach ($file in @($LlamaExe, $ModelPath, $ApiKeyFile, $Python, $EnvFile, (Join-Path $PSScriptRoot 'run_local.py'))) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "Required file not found: $file" }
}
if ([IO.Path]::GetExtension($ModelPath) -ne '.gguf') { throw 'ModelPath must be a .gguf file.' }

& $StatusScript -ConfigOnly -Python $Python -EnvFile $EnvFile -LlamaPort $LlamaPort `
    -Gateway:$StartGateway -Tunnel:$StartNgrok
if ($LASTEXITCODE -ne 0) { throw 'Configuration invalid; nothing was started.' }

function Get-EnvSetting([string]$Name) {
    $value = [Environment]::GetEnvironmentVariable($Name)
    if ($value) { return $value }
    foreach ($line in Get-Content -LiteralPath $EnvFile) {
        if ($line -match ('^\s*' + $Name + '\s*=\s*(.*?)\s*$')) { return $Matches[1].Trim('"', "'") }
    }
    return ''
}
$key = Get-EnvSetting 'LOCAL_LLM_API_KEY'
if (-not (@(Get-Content -LiteralPath $ApiKeyFile | ForEach-Object { $_.Trim() }) -ccontains $key)) {
    throw 'LOCAL_LLM_API_KEY does not match any key in ApiKeyFile; nothing was started.'
}
if (-not $ModelAlias.ToLowerInvariant().Contains('gemma-4')) {
    Write-Warning "ModelAlias does not contain 'gemma-4': AI_SERVER will not suppress Gemma 4 reasoning for it."
}

function Test-PortListening([int]$Port) {
    [bool](Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue)
}
function Test-Http200([string]$Url, [hashtable]$Headers = @{}) {
    try { (Invoke-WebRequest -UseBasicParsing -Uri $Url -Headers $Headers -TimeoutSec 15 -MaximumRedirection 0).StatusCode -eq 200 }
    catch { $false }
}
function Get-LoadedModel {
    try {
        $reply = Invoke-RestMethod -Uri "http://127.0.0.1:$LlamaPort/v1/models" -TimeoutSec 15 `
            -Headers @{ Authorization = "Bearer $key" }
        return [string](@($reply.data)[0].id)
    } catch { return '' }
}
function Wait-Ready($Process, [string]$Url, [string]$Name) {
    $end = (Get-Date).AddSeconds($StartTimeoutSec)
    while ((Get-Date) -lt $end) {
        if ($Process.HasExited) { throw "$Name exited during startup; see $LogDir" }
        if (Test-Http200 $Url) { return }
        Start-Sleep -Seconds 2
    }
    throw "$Name did not become ready in $StartTimeoutSec s (process left running); see $LogDir"
}
function ConvertTo-Argument([string]$Value) { '"' + $Value + '"' }
function Start-Detached([string]$Exe, [string[]]$Arguments, [string]$Name, [hashtable]$Environment = @{}) {
    New-Item -ItemType Directory -Force $LogDir | Out-Null
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $previous = @{}
    try {
        foreach ($item in $Environment.GetEnumerator()) {
            $previous[$item.Key] = [Environment]::GetEnvironmentVariable($item.Key)
            [Environment]::SetEnvironmentVariable($item.Key, $item.Value)
        }
        Start-Process -FilePath $Exe -ArgumentList $Arguments -WorkingDirectory $ServerRoot -WindowStyle Hidden -PassThru `
            -RedirectStandardOutput (Join-Path $LogDir "$Name-$stamp.out.log") `
            -RedirectStandardError (Join-Path $LogDir "$Name-$stamp.err.log")
    } finally {
        foreach ($item in $previous.GetEnumerator()) { [Environment]::SetEnvironmentVariable($item.Key, $item.Value) }
    }
}
function Get-ServiceEnvironment([hashtable]$Overrides) {
    # Env file values for a child process only; variables already set in this session win.
    $values = @{}
    foreach ($line in Get-Content -LiteralPath $EnvFile) {
        if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$') {
            $name = $Matches[1]; $value = $Matches[2].Trim('"', "'")
            if (-not [Environment]::GetEnvironmentVariable($name)) { $values[$name] = $value }
        }
    }
    foreach ($item in $Overrides.GetEnumerator()) { $values[$item.Key] = $item.Value }
    return $values
}
function Test-GatewayReady {
    try {
        $reply = Invoke-RestMethod -Uri "http://127.0.0.1:$GatewayPort/gateway/health" -TimeoutSec 15
        return ($reply.service -eq 'aiva-robot-gateway' -and [bool]$reply.authorization_ready)
    } catch { return $false }
}
function Get-Tunnels {
    try { return @((Invoke-RestMethod -Uri "http://127.0.0.1:$NgrokApiPort/api/tunnels" -TimeoutSec 5).tunnels | Where-Object { $_ }) }
    catch { return @() }
}
function Test-GatewayTunnel($Tunnel) {
    $Tunnel.public_url -eq "https://$publicHost" -and
        [string]$Tunnel.config.addr -match ('^(https?://)?(127\.0\.0\.1|localhost):' + $GatewayPort + '$')
}

# Preflight for the optional parts, before anything is started.
$publicHost = Get-EnvSetting 'AI_SERVER_GATEWAY_PUBLIC_HOST'
if ($StartGateway -and -not $DryRun -and $GatewayPort -ne 8081 -and -not (Test-PortListening $GatewayPort)) {
    throw 'run_robot_gateway.py listens on 8081; -GatewayPort cannot move it. Nothing was started.'
}
if ($StartNgrok) {
    if (-not $NgrokExe -or -not (Test-Path -LiteralPath $NgrokExe -PathType Leaf)) {
        throw "ngrok executable not found: '$NgrokExe'. Nothing was started."
    }
    if ($NgrokTrafficPolicy -and -not (Test-Path -LiteralPath $NgrokTrafficPolicy -PathType Leaf)) {
        throw "Traffic policy file not found: $NgrokTrafficPolicy. Nothing was started."
    }
    $configFile = if ($NgrokConfig) { $NgrokConfig } else { Join-Path $env:LOCALAPPDATA 'ngrok\ngrok.yml' }
    $hasToken = [bool]$env:NGROK_AUTHTOKEN -or ((Test-Path -LiteralPath $configFile -PathType Leaf) -and
        [bool](Select-String -LiteralPath $configFile -Pattern '^\s*authtoken\s*:\s*\S' -Quiet))
    if (-not $hasToken) { throw 'ngrok authtoken is not configured. Nothing was started.' }
    if (-not $StartGateway -and -not (Test-GatewayReady)) {
        throw "Robot Gateway on $GatewayPort is not ready; use -StartGateway. Nothing was started."
    }
}

$llamaArguments = @('-m', (ConvertTo-Argument $ModelPath), '--alias', $ModelAlias,
    '--host', '127.0.0.1', '--port', "$LlamaPort", '-c', "$ContextSize", '-ngl', "$GpuLayers",
    '--jinja', '--api-key-file', (ConvertTo-Argument $ApiKeyFile))
if ($Parallel -gt 0) { $llamaArguments += @('-np', "$Parallel") }
if ($BatchSize -gt 0) { $llamaArguments += @('-b', "$BatchSize") }
if ($Device) { $llamaArguments += @('--device', $Device) }
if ($FlashAttention) { $llamaArguments += @('-fa', $FlashAttention) }

# 1. llama-server
if (Test-PortListening $LlamaPort) {
    $loaded = Get-LoadedModel
    if (-not (Test-Http200 "http://127.0.0.1:$LlamaPort/health") -or $loaded -cne $ModelAlias) {
        throw "Port $LlamaPort is in use but is not a ready llama-server with alias '$ModelAlias' (reported '$loaded'). Nothing was stopped."
    }
    Write-Host "[1/2] llama-server already ready on $LlamaPort; not started again"
} elseif ($DryRun) {
    Write-Host "[1/2] DRY RUN: $LlamaExe $($llamaArguments -join ' ')"
} else {
    Write-Host "[1/2] starting llama-server on 127.0.0.1:$LlamaPort"
    $process = Start-Detached $LlamaExe $llamaArguments 'llama'
    Wait-Ready $process "http://127.0.0.1:$LlamaPort/health" 'llama-server'
    if ((Get-LoadedModel) -cne $ModelAlias) { throw 'llama-server is healthy but did not report the expected model alias.' }
}

# 2. AI_SERVER Local
if (Test-PortListening $AiPort) {
    if (-not (Test-Http200 "http://127.0.0.1:$AiPort/ready")) {
        throw "Port $AiPort is in use but /ready is not READY. Nothing was stopped; check status_local_stack.ps1."
    }
    Write-Host "[2/2] AI_SERVER Local already ready on $AiPort; not started again"
} elseif ($DryRun) {
    Write-Host "[2/2] DRY RUN: $Python scripts\run_local.py"
} else {
    Write-Host "[2/2] starting AI_SERVER Local on 127.0.0.1:$AiPort"
    $overrides = @{}
    if (-not $env:AI_SERVER_LOG_DIR) { $overrides['AI_SERVER_LOG_DIR'] = $LogDir }
    $process = Start-Detached $Python @('scripts\run_local.py') 'ai-local' (Get-ServiceEnvironment $overrides)
    Wait-Ready $process "http://127.0.0.1:$AiPort/ready" 'AI_SERVER Local'
}
# 3. Robot Gateway (loopback listener; authenticates every robot with the Backend)
if ($StartGateway) {
    if (Test-PortListening $GatewayPort) {
        if (-not (Test-GatewayReady)) {
            throw "Port $GatewayPort is in use but is not a ready Robot Gateway. Nothing was stopped."
        }
        Write-Host "[gateway] already ready on $GatewayPort; not started again"
    } elseif ($DryRun) {
        Write-Host "[gateway] DRY RUN: $Python scripts\run_robot_gateway.py (127.0.0.1:$GatewayPort)"
    } else {
        Write-Host "[gateway] starting Robot Gateway on 127.0.0.1:$GatewayPort"
        $environment = Get-ServiceEnvironment @{ AI_RUNTIME = 'cloud'; AI_SERVER_LOG_DIR = (Join-Path $LogDir 'gateway') }
        $process = Start-Detached $Python @('scripts\run_robot_gateway.py') 'gateway' $environment
        $end = (Get-Date).AddSeconds($StartTimeoutSec)
        while (-not (Test-GatewayReady)) {
            if ($process.HasExited -or (Get-Date) -ge $end) { throw "Robot Gateway did not become ready; see $LogDir" }
            Start-Sleep -Seconds 2
        }
    }
}

# 4. ngrok: the only component reachable from the Internet.
if ($StartNgrok) {
    $ngrokArguments = @('http', "127.0.0.1:$GatewayPort", "--url=https://$publicHost")
    if ($NgrokConfig) { $ngrokArguments += "--config=$(ConvertTo-Argument $NgrokConfig)" }
    if ($NgrokTrafficPolicy) { $ngrokArguments += "--traffic-policy-file=$(ConvertTo-Argument $NgrokTrafficPolicy)" }
    $tunnels = Get-Tunnels
    if (@($tunnels | Where-Object { Test-GatewayTunnel $_ }).Count -eq 1 -and @($tunnels).Count -eq 1) {
        Write-Host '[ngrok] tunnel to the gateway already established; not started again'
    } elseif (@($tunnels).Count -gt 0 -or (Get-Process -Name 'ngrok' -ErrorAction SilentlyContinue)) {
        throw 'ngrok is already running with another configuration. Nothing was stopped.'
    } elseif ($DryRun) {
        Write-Host "[ngrok] DRY RUN: $NgrokExe $($ngrokArguments -join ' ')"
    } else {
        if (-not (Test-GatewayReady)) { throw 'Robot Gateway is not ready; ngrok was not started.' }
        Write-Host "[ngrok] starting tunnel https://$publicHost -> 127.0.0.1:$GatewayPort"
        $process = Start-Detached $NgrokExe $ngrokArguments 'ngrok'
        $end = (Get-Date).AddSeconds($StartTimeoutSec)
        while (-not @(Get-Tunnels | Where-Object { Test-GatewayTunnel $_ }).Count) {
            if ($process.HasExited -or (Get-Date) -ge $end) { throw "ngrok tunnel was not established; see $LogDir" }
            Start-Sleep -Seconds 2
        }
    }
}
Write-Host 'Done. Verify with status_local_stack.ps1.'
