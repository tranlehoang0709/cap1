[CmdletBinding()]
param(
    [ValidateSet('Gateway', 'Gemma')][string]$Mode = 'Gateway'
)
# Read-only status of the local stack. Never prints secrets.
$ErrorActionPreference = 'SilentlyContinue'
$Domain = 'thickness-outshine-gathering.ngrok-free.dev'
$rows = @()
function Add-Row($n, $v) { $script:rows += [pscustomobject]@{ Item = $n; Value = $v } }
function Get-Health($url, [switch]$Json) {
    try {
        $r = Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 4
        if ($Json) { try { return [string](($r.Content | ConvertFrom-Json).status) } catch { return "http $($r.StatusCode)" } }
        return [int]$r.StatusCode
    } catch {
        if ($_.Exception.Response) { return [int]$_.Exception.Response.StatusCode }
        return 'unreachable'
    }
}

$llama = @(Get-Process llama-server)
$ngrok = @(Get-Process ngrok)
Add-Row 'process llama-server' $(if ($llama) { "running (pid $($llama.Id -join ','))" } else { 'not running' })
Add-Row 'process ngrok'        $(if ($ngrok) { "running (pid $($ngrok.Id -join ','))" } else { 'not running' })

$l8001 = [bool](Get-NetTCPConnection -State Listen -LocalPort 8001)
$l8081 = [bool](Get-NetTCPConnection -State Listen -LocalPort 8081)
Add-Row 'port 8001' $(if ($l8001) { 'LISTEN' } else { 'closed' })
Add-Row 'port 8081' $(if ($l8081) { 'LISTEN' } else { 'closed' })

$h8001 = Get-Health 'http://127.0.0.1:8001/health'
$h8081 = Get-Health 'http://127.0.0.1:8081/health' -Json
Add-Row 'GET 8001/health (llama)'   $h8001
Add-Row 'GET 8081/health (gateway)' $h8081

$tun = $null
try { $tun = (Invoke-RestMethod -Uri 'http://127.0.0.1:4040/api/tunnels' -TimeoutSec 4).tunnels } catch {}
if ($tun) { foreach ($t in $tun) { Add-Row 'ngrok tunnel' "$($t.public_url) -> $($t.config.addr)" } }
else { Add-Row 'ngrok tunnel' 'none / API unreachable' }

# LOCAL_LLM_BASE_URL: print host:port only
$base = 'n/a'
$envFile = 'F:\codecapstone\tichhopv5\AI_SERVER\.env.local'
if (Test-Path $envFile) {
    $m = Select-String -Path $envFile -Pattern '^\s*LOCAL_LLM_BASE_URL\s*=\s*(.+?)\s*$' | Select-Object -First 1
    if ($m) {
        $u = $m.Matches[0].Groups[1].Value.Trim('"', "'")
        try { $uri = [uri]$u; $base = "$($uri.Host):$($uri.Port)" } catch { $base = 'unparseable' }
    } else { $base = 'not set' }
}
Add-Row 'LOCAL_LLM_BASE_URL host:port' $base

$os = Get-CimInstance Win32_OperatingSystem
Add-Row 'RAM free (GB)' ([math]::Round($os.FreePhysicalMemory / 1MB, 2))
$vram = 'n/a'
if (Get-Command nvidia-smi) {
    $q = & nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader 2>$null
    if ($q) { $vram = ($q -join '; ') }
}
Add-Row 'VRAM used/total' $vram
Add-Row 'COM4 present' ([System.IO.Ports.SerialPort]::GetPortNames() -contains 'COM4')

$rows | Format-Table -AutoSize | Out-String | Write-Host

$reasons = @()
if (-not $llama)        { $reasons += 'llama-server process not running' }
if ($h8001 -ne 200)     { $reasons += "llama /health on 8001 is '$h8001' (need 200)" }
if (-not $tun)          { $reasons += 'no ngrok tunnel' }
$mine = @($tun | Where-Object { $_.public_url -like "*$Domain*" })
if ($tun -and -not $mine) { $reasons += "ngrok domain is not $Domain" }
if ($Mode -eq 'Gateway') {
    if ($h8081 -ne 'ok') { $reasons += "gateway /health on 8081 is '$h8081' (need status ok)" }
    if ($mine -and -not ($mine | Where-Object { $_.config.addr -match '^(https?://)?(127\.0\.0\.1|localhost):8081/?$' })) {
        $reasons += "ngrok addr is '$($mine[0].config.addr)', not 8081"
    }
    if ($base -ne '127.0.0.1:8001') { $reasons += "LOCAL_LLM_BASE_URL is '$base' (need 127.0.0.1:8001)" }
} else {
    if ($mine -and -not ($mine | Where-Object { $_.config.addr -match '^(https?://)?(127\.0\.0\.1|localhost):8001/?$' })) {
        $reasons += "ngrok addr is '$($mine[0].config.addr)', not 8001"
    }
}
Write-Host "MODE: $Mode"
if ($reasons) { Write-Host 'RESULT: NOT READY'; $reasons | ForEach-Object { Write-Host " - $_" } }
else { Write-Host 'RESULT: READY' }
