# Opens an SSH tunnel so that V9 on this PC uses llama-server on the B580 PC.
# Nothing is started, stopped or changed on the B580 and nothing is published to the Internet.
# Keep this window open while V9 runs; Ctrl+C closes the tunnel.
param(
    [string]$Target = 'thmze@100.88.134.32',
    [ValidateRange(1, 65535)][int]$LocalPort = 8001,
    [ValidateRange(1, 65535)][int]$RemotePort = 8001
)
$ErrorActionPreference = 'Stop'

# Windows OpenSSH reads the key already loaded in the Windows ssh-agent.
$ssh = Join-Path $env:SystemRoot 'System32\OpenSSH\ssh.exe'
if (-not (Test-Path -LiteralPath $ssh)) { throw "Windows OpenSSH not found: $ssh" }
if (Get-NetTCPConnection -State Listen -LocalPort $LocalPort -ErrorAction SilentlyContinue) {
    throw "Port $LocalPort is already in use on this PC. Nothing was stopped; pass -LocalPort."
}

Write-Host "Tunnel: http://127.0.0.1:$LocalPort/v1 -> B580 llama-server port $RemotePort (Ctrl+C to close)"
Write-Host "AI_SERVER\.env.local needs LOCAL_LLM_BASE_URL=http://127.0.0.1:$LocalPort/v1 and the B580 API key."
& $ssh -N -o BatchMode=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 `
    -L "127.0.0.1:${LocalPort}:127.0.0.1:$RemotePort" $Target
exit $LASTEXITCODE
