[CmdletBinding()]
param(
    [ValidateSet('Gateway', 'Gemma')][string]$Mode = 'Gateway',
    [switch]$StopGateway
)
# Starts llama-server -> AI_SERVER dev gateway -> ngrok. Idempotent; never prints secrets.
$ErrorActionPreference = 'Stop'
$Root    = 'F:\codecapstone\tichhopv5'
$LogDir  = Join-Path $Root 'reports\logs'
$Ngrok   = 'F:\ngrok.exe'
$Policy  = Join-Path $Root 'reports\ngrok\dev-robot-policy.yml'
$Domain  = 'thickness-outshine-gathering.ngrok-free.dev'
$Llama   = 'F:\ai-models\llama-vulkan\llama-server.exe'
New-Item -ItemType Directory -Force $LogDir | Out-Null

function Test-PortListen([int]$Port) {
    [bool](Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue)
}
function Wait-Until([scriptblock]$Cond, [int]$TimeoutSec) {
    $end = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $end) { if (& $Cond) { return $true }; Start-Sleep -Seconds 2 }
    return $false
}
function Test-Health {
    try { (Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8001/health' -TimeoutSec 3).StatusCode -eq 200 } catch { $false }
}

if ($StopGateway) {
    # Stop whatever owns 8081 plus its whole process tree (uvicorn children), then verify the port is free.
    $pids = @(Get-NetTCPConnection -State Listen -LocalPort 8081 -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique)
    foreach ($p in $pids) { & taskkill.exe /PID $p /T /F | Out-Null }
    $gone = Wait-Until { -not (Test-PortListen 8081) } 15
    if (-not $gone) { throw 'Port 8081 still in use after stopping gateway' }
    Write-Host 'Gateway stopped; port 8081 is free.'
    return
}

# 1. llama-server
if (Test-PortListen 8001) {
    Write-Host '[1/3] llama-server: port 8001 already listening, skip'
} else {
    $ok = $false
    for ($try = 1; $try -le 2 -and -not $ok; $try++) {
        Write-Host "[1/3] starting llama-server (attempt $try/2)"
        $p = Start-Process -FilePath $Llama -WindowStyle Hidden -PassThru `
            -RedirectStandardOutput (Join-Path $LogDir 'llama.out.log') `
            -RedirectStandardError (Join-Path $LogDir 'llama.err.log') `
            -ArgumentList @('-m','F:\ai-models\gemma4-12b-q4_k_m.gguf','--host','127.0.0.1','--port','8001',
                            '-c','8192','-ngl','999','--api-key-file','F:\ai-models\llama-vulkan\api-keys.txt')
        $ok = Wait-Until { (Test-Health) -or $p.HasExited } 180
        $ok = $ok -and (Test-Health)
        if (-not $ok -and -not $p.HasExited) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }
    }
    if (-not $ok) { throw 'llama-server failed to become healthy; see reports\logs\llama.err.log' }
    Write-Host '      llama-server healthy'
}

# 2. AI_SERVER dev gateway
if ($Mode -eq 'Gateway') {
    $gwOk = $false
    if (Test-PortListen 8081) {
        try { $gwOk = ((Invoke-RestMethod -Uri 'http://127.0.0.1:8081/health' -TimeoutSec 3).status -eq 'ok') } catch {}
    }
    if ($gwOk) {
        Write-Host '[2/3] AI_SERVER: 8081 listening and /health ok, skip'
    } else {
        if (Test-PortListen 8081) { throw 'Port 8081 is in use but /health is not ok; run with -StopGateway first' }
        $tokenFile = Join-Path $env:LOCALAPPDATA 'aiva\dev-robot.token'
        if (-not (Test-Path $tokenFile)) { throw "Missing token file $tokenFile" }
        $envFile = Join-Path $Root 'AI_SERVER\.env.local'
        if (Test-Path $envFile) {
            foreach ($line in Get-Content $envFile) {
                $l = $line.Trim()
                if (-not $l -or $l.StartsWith('#') -or $l -notmatch '^([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$') { continue }
                $v = $Matches[2].Trim()
                if ($v.Length -ge 2 -and (($v[0] -eq '"' -and $v[-1] -eq '"') -or ($v[0] -eq "'" -and $v[-1] -eq "'"))) { $v = $v.Substring(1, $v.Length - 2) }
                Set-Item -Path "Env:$($Matches[1])" -Value $v
            }
        }
        $env:AI_SERVER_HOST = '127.0.0.1'
        $env:AI_SERVER_PORT = '8081'
        # 'cloud' only selects the app branch that mounts /ws/dev-robot; no Cloud provider is used.
        $env:AI_RUNTIME = 'cloud'
        $env:AI_SERVER_BACKEND_MODE = 'development-mock'
        $env:AI_SERVER_ROBOT_ENABLED = 'true'
        $env:AI_SERVER_ROBOT_AI_MODE = 'local'
        $env:AI_SERVER_ROBOT_ENERGY_THRESHOLD = '300'
        $env:OPENBLAS_NUM_THREADS = '1'
        # Reload (watchfiles) is disabled for stability; valid env per app/core/config.py.
        $env:AI_SERVER_RELOAD = 'false'
        $env:AI_SERVER_ROBOT_TOKEN = (Get-Content -Raw $tokenFile).Trim()
        Write-Host '[2/3] starting AI_SERVER dev gateway (reload disabled)'
        Start-Process -FilePath (Join-Path $Root 'AI_SERVER\.venv\Scripts\python.exe') -WindowStyle Hidden `
            -WorkingDirectory (Join-Path $Root 'AI_SERVER') `
            -RedirectStandardOutput (Join-Path $LogDir 'dev_gateway.out.log') `
            -RedirectStandardError (Join-Path $LogDir 'dev_gateway.err.log') `
            -ArgumentList @('scripts\run_dev.py') | Out-Null
        Remove-Item Env:AI_SERVER_ROBOT_TOKEN -ErrorAction SilentlyContinue
        if (-not (Wait-Until { Test-PortListen 8081 } 90)) { throw 'AI_SERVER did not listen on 8081; see reports\logs\dev_gateway.err.log' }
        Write-Host '      AI_SERVER listening on 8081'
    }
    $target = '127.0.0.1:8081'
} else {
    Write-Host '[2/3] Gemma rollback mode: gateway skipped'
    $target = '8001'
}

# 3. ngrok
$running = $false
try {
    $t = Invoke-RestMethod -Uri 'http://127.0.0.1:4040/api/tunnels' -TimeoutSec 3
    $running = [bool]($t.tunnels | Where-Object { $_.public_url -like "*$Domain*" })
} catch {}
if ($running) {
    Write-Host '[3/3] ngrok already running; verify target with status_local_stack.ps1 (stop ngrok first when switching Mode)'
} else {
    Write-Host "[3/3] starting ngrok -> $target"
    Start-Process -FilePath $Ngrok -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $LogDir 'ngrok.out.log') `
        -RedirectStandardError (Join-Path $LogDir 'ngrok.err.log') `
        -ArgumentList @('http', $target, "--url=$Domain", "--traffic-policy-file=$Policy") | Out-Null
    if (-not (Wait-Until { try { [bool](Invoke-RestMethod 'http://127.0.0.1:4040/api/tunnels' -TimeoutSec 3).tunnels } catch { $false } } 30)) {
        throw 'ngrok tunnel did not come up; see reports\logs\ngrok.err.log'
    }
}
Write-Host 'Done. Run status_local_stack.ps1 to verify.'
