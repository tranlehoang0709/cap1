# Laptop: Backend 3000 + Frontend 3100. PC B580 over SSH: MySQL aiva_iot, llama 8001,
# AI_SERVER 8002, robot gateway 8081. Called by run.bat when the file .run-b580 exists.
#   run.bat            start everything
#   run.bat status     show what is listening
#   run.bat stop       stop only what this launcher started
#   run.bat dry-run    show the plan, connect to nothing
#   run.bat setup-env  copy the PC Backend settings to BE\.env (contains secrets; git-ignored)
param([ValidateSet('start', 'stop', 'status', 'dry-run', 'setup-env', 'setup-pc')][string]$Action = 'start')

$ErrorActionPreference = 'Stop'
# One readable line in cmd instead of a PowerShell stack trace.
trap { Write-Host "[FAIL] $($_.Exception.Message)" -ForegroundColor Red; exit 1 }
$Root = $PSScriptRoot
$ReadyFile = Join-Path $Root '.run-b580.ready'
$Target = 'thmze@100.88.134.32'
$PcProject = 'F:/codecapstone/tichhopv5'
$PcScript = 'F:\codecapstone\tichhopv5\AI_SERVER\scripts\b580_stack.py'
$Ssh = Join-Path $env:SystemRoot 'System32\OpenSSH\ssh.exe'
$Scp = Join-Path $env:SystemRoot 'System32\OpenSSH\scp.exe'
$Database = 'aiva_iot'
$BeDir = Join-Path $Root 'BE'
$FeDir = Join-Path $Root 'frontend\next-app'
$BeEnv = Join-Path $BeDir '.env'
$FeEnv = Join-Path $FeDir '.env.local'
$PidFile = Join-Path $Root '.run-b580.pids'
$Forwards = @('-L', '127.0.0.1:3307:127.0.0.1:3306', '-L', '127.0.0.1:8001:127.0.0.1:8001',
    '-L', '127.0.0.1:8002:127.0.0.1:8002', '-R', '127.0.0.1:3000:127.0.0.1:3000')

function Test-Port([int]$Port) {
    [bool](Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue)
}

function Invoke-Pc([string]$Verb) {
    & $Ssh -o BatchMode=yes -o ConnectTimeout=15 $Target "py -3 $PcScript $Verb"
    if ($LASTEXITCODE -ne 0) { throw "PC B580: '$Verb' failed (exit $LASTEXITCODE)." }
}

function Wait-Port([int]$Port, [string]$Name, [int]$Seconds) {
    for ($i = 0; $i -lt $Seconds; $i++) {
        if (Test-Port $Port) { return }
        Start-Sleep -Seconds 1
    }
    throw "$Name did not open port $Port in $Seconds seconds. Check its window."
}

function Start-Window([string]$Name, [string]$File, [string[]]$Arguments, [string]$Directory) {
    $process = Start-Process -FilePath $File -ArgumentList $Arguments -WorkingDirectory $Directory -PassThru
    Add-Content -LiteralPath $PidFile -Value "$($process.Id) $($process.StartTime.Ticks) $Name"
    Write-Host "[START] $Name (PID $($process.Id))"
}

function Show-Status {
    foreach ($entry in @(@(3000, 'Backend (laptop)'), @(3100, 'Frontend (laptop)'), @(3307, "Tunnel to PC MySQL $Database"),
            @(8001, 'Tunnel to PC llama'), @(8002, 'Tunnel to PC AI_SERVER'))) {
        $state = if (Test-Port $entry[0]) { 'RUNNING' } else { 'STOPPED' }
        Write-Host ("  {0,-32} :{1}  {2}" -f $entry[1], $entry[0], $state)
    }
}

function Stop-Ours {
    if (-not (Test-Path -LiteralPath $PidFile)) { Write-Host 'Nothing was started by this launcher.'; return }
    foreach ($line in Get-Content -LiteralPath $PidFile) {
        $id, $ticks, $name = $line -split ' ', 3
        $process = Get-Process -Id $id -ErrorAction SilentlyContinue
        # The start time guards against a reused process id.
        if ($process -and $process.StartTime.Ticks -eq [long]$ticks) {
            & taskkill /PID $id /T /F | Out-Null
            Write-Host "[STOP] $name (PID $id)"
        }
    }
    Remove-Item -LiteralPath $PidFile
}

function Set-EnvValue([System.Collections.Generic.List[string]]$Lines, [string]$Key, [string]$Value) {
    for ($i = 0; $i -lt $Lines.Count; $i++) {
        if ($Lines[$i] -match "^\s*$Key\s*=") { $Lines[$i] = "$Key=$Value"; return }
    }
    $Lines.Add("$Key=$Value")
}

function Initialize-Env {
    if (Test-Path -LiteralPath $BeEnv) { throw "$BeEnv already exists. Nothing was overwritten." }
    & $Scp -q -o BatchMode=yes "${Target}:$PcProject/BE/.env" $BeEnv
    if ($LASTEXITCODE -ne 0) { throw 'Could not copy the PC Backend .env.' }
    $lines = [System.Collections.Generic.List[string]]([IO.File]::ReadAllLines($BeEnv))
    $token = ($lines | Where-Object { $_ -match '^\s*AI_TOOL_SERVICE_TOKEN\s*=' } | Select-Object -First 1) -replace '^[^=]*=', ''
    $token = $token.Trim().Trim('"').Trim("'")
    if (-not $token) { throw 'AI_TOOL_SERVICE_TOKEN is missing from the PC Backend .env.' }
    $hmac = New-Object System.Security.Cryptography.HMACSHA256 (, [Text.Encoding]::UTF8.GetBytes($token))
    $proof = -join ($hmac.ComputeHash([Text.Encoding]::UTF8.GetBytes('aiva-voice-proof')) | ForEach-Object { $_.ToString('x2') })
    Set-EnvValue $lines 'DB_HOST' '127.0.0.1'
    Set-EnvValue $lines 'DB_PORT' '3307'
    Set-EnvValue $lines 'DB_NAME' $Database
    Set-EnvValue $lines 'HOST' '127.0.0.1'
    Set-EnvValue $lines 'AI_SERVER_URL' 'http://127.0.0.1:8002'
    Set-EnvValue $lines 'CALENDAR_WRITES_ENABLED' 'true'
    Set-EnvValue $lines 'ADMIN_SEED_ENABLED' 'false'
    Set-EnvValue $lines 'AI_USAGE_REPORT_TIMEOUT_SECONDS' '300'
    Set-EnvValue $lines 'VOICE_MUTATION_SECRET' $proof
    [IO.File]::WriteAllLines($BeEnv, $lines)
    if (-not (Test-Path -LiteralPath $FeEnv)) {
        [IO.File]::WriteAllLines($FeEnv, @('AIVA_BACKEND_URL=http://127.0.0.1:3000'))
    }
    Write-Host "Created $BeEnv (database $Database) and $FeEnv."
}

function Copy-ToPc([string]$Source, [string]$Relative) {
    & $Scp -q -o BatchMode=yes $Source "${Target}:$PcProject/$Relative"
    if ($LASTEXITCODE -ne 0) { throw "Could not copy $Relative to the PC." }
}

function Invoke-PcStep([string]$Step) {
    & $Ssh -o BatchMode=yes -o ConnectTimeout=15 $Target "powershell -NoProfile -ExecutionPolicy Bypass -File F:\codecapstone\tichhopv5\run_b580_pc.ps1 -Step $Step"
}

function Initialize-Pc {
    Write-Host ''
    Write-Host 'One-time setup. It will change the PC B580, WITHOUT backups:' -ForegroundColor Yellow
    Write-Host '  1. sshd_config: allow forwarding (3306, 8001, 8002, reverse 3000) and restart sshd'
    Write-Host '     (every open SSH tunnel to the PC drops once)'
    Write-Host '  2. stop the old Backend, AI_SERVER and gateway there (the robot goes offline)'
    Write-Host '  3. overwrite AI_SERVER code with the new version'
    Write-Host "  4. add missing columns/keys to the official database $Database"
    if ((Read-Host 'Continue? (y/N)') -ne 'y') { throw 'Setup cancelled. Nothing was changed.' }
    if (-not (Test-Path -LiteralPath $BeEnv)) { Initialize-Env }
    if (Test-Port 3307) { throw 'Port 3307 is in use on this laptop.' }

    Copy-ToPc (Join-Path $Root 'run_b580_pc.ps1') 'run_b580_pc.ps1'
    Write-Host '[1/4] sshd'
    Invoke-PcStep 'sshd'
    # The restart may drop this very session, so verify by reconnecting.
    $back = $false
    for ($i = 0; $i -lt 10 -and -not $back; $i++) {
        Start-Sleep -Seconds 3
        & $Ssh -o BatchMode=yes -o ConnectTimeout=10 $Target exit
        $back = $LASTEXITCODE -eq 0
    }
    if (-not $back) { throw 'The PC does not accept SSH after the sshd step.' }
    # Running it again changes nothing and fails only if the first run did not take.
    Invoke-PcStep 'sshd'
    if ($LASTEXITCODE -ne 0) { throw 'The sshd step did not succeed. Nothing else was changed.' }

    Write-Host '[2/4] stop old services'
    Invoke-PcStep 'stop'
    if ($LASTEXITCODE -ne 0) { throw 'Could not stop the old services.' }
    # Port 3000 on the PC is free now, so the reverse forward can be proven.
    & $Ssh -o BatchMode=yes -o ExitOnForwardFailure=yes -R 127.0.0.1:3000:127.0.0.1:3000 $Target exit
    if ($LASTEXITCODE -ne 0) { throw 'The PC still refuses the reverse forward to port 3000; no code or database was changed.' }

    Write-Host '[3/4] copy AI_SERVER code'
    $files = & git -C $Root diff --name-only 32e0f084 dc31289d -- AI_SERVER/app
    if ($LASTEXITCODE -ne 0 -or -not $files) { throw 'Cannot list the updated AI_SERVER files.' }
    $package = Join-Path $Root '.git\aiva-local-patches\b580-dc31289d\b580-merged'
    foreach ($file in $files) {
        # Two files carry PC-only fixes; take the merged copies for those.
        $local = Join-Path $package (Split-Path $file -Leaf)
        if ($file -notmatch '/(calendar_voice|live_local)\.py$') { $local = Join-Path $Root $file }
        if (-not (Test-Path -LiteralPath $local)) { throw "Missing $local" }
        Copy-ToPc $local $file
    }
    Copy-ToPc (Join-Path $Root 'AI_SERVER\scripts\b580_stack.py') 'AI_SERVER/scripts/b580_stack.py'
    Write-Host "      $($files.Count + 1) files"

    Write-Host "[4/4] database $Database"
    $tunnel = Start-Process -FilePath $Ssh -PassThru -WindowStyle Hidden -ArgumentList @('-N', '-o', 'BatchMode=yes',
        '-o', 'ExitOnForwardFailure=yes', '-L', '127.0.0.1:3307:127.0.0.1:3306', $Target)
    try {
        Wait-Port 3307 'Database tunnel' 30
        & node (Join-Path $Root 'run_b580_schema.cjs')
        if ($LASTEXITCODE -ne 0) { throw 'Database step failed; see the lines above. Run run.bat again after fixing.' }
    }
    finally {
        if (-not $tunnel.HasExited) { Stop-Process -Id $tunnel.Id -Force }
    }
    Set-Content -LiteralPath $ReadyFile -Value (Get-Date -Format s)
    Write-Host 'Setup finished.' -ForegroundColor Green
}

switch ($Action) {
    'setup-pc' { Initialize-Pc; exit 0 }
    'dry-run' {
        Write-Host "1. ssh tunnel $Target $($Forwards -join ' ')"
        Write-Host "2. laptop Backend 3000 (BE: npm run start:dev), database $Database on the PC"
        Write-Host "3. PC: py -3 $PcScript start  (llama 8001, AI_SERVER 8002, gateway 8081, ngrok)"
        Write-Host '4. laptop Frontend 3100 -> http://127.0.0.1:3100/login'
        exit 0
    }
    'setup-env' { Initialize-Env; exit 0 }
    'status' { Show-Status; Invoke-Pc 'status'; exit 0 }
    'stop' {
        try { Invoke-Pc 'stop' } catch { Write-Warning $_ }
        Stop-Ours
        exit 0
    }
}

if (-not (Test-Path -LiteralPath $ReadyFile)) { Initialize-Pc }

foreach ($required in @($BeEnv, $FeEnv, (Join-Path $BeDir 'node_modules'), (Join-Path $FeDir 'node_modules'))) {
    if (-not (Test-Path -LiteralPath $required)) { throw "Missing: $required (run 'run.bat setup-env' and npm ci)." }
}
$nameLine = Get-Content -LiteralPath $BeEnv | Where-Object { $_ -match '^\s*DB_NAME\s*=' } | Select-Object -First 1
Write-Host "Database from BE\.env: $(($nameLine -replace '^[^=]*=', '').Trim())"
$busy = @(3000, 3100, 3307, 8001, 8002 | Where-Object { Test-Port $_ })
if ($busy) { throw "Ports already in use on this laptop: $($busy -join ', '). Nothing was started or stopped." }

try {
    # The tunnel window closes on failure, so prove the forwards here and show the reason.
    $ErrorActionPreference = 'Continue'
    $probe = & $Ssh -o BatchMode=yes -o ConnectTimeout=15 -o ExitOnForwardFailure=yes @Forwards $Target exit 2>&1
    $probeExit = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($probeExit -ne 0) { throw "SSH tunnel refused: $($probe -join ' ') (check sshd forwarding and that PC port 3000 is free)" }
    Start-Window 'SSH tunnel'$Ssh (@('-N', '-o', 'BatchMode=yes', '-o', 'ExitOnForwardFailure=yes',
            '-o', 'ServerAliveInterval=30', '-o', 'ServerAliveCountMax=3') + $Forwards + @($Target)) $Root
    Wait-Port 3307 'SSH tunnel' 30
    Start-Window 'Backend' 'cmd.exe' @('/k', 'title AIVA Backend :3000 && npm.cmd run start:dev') $BeDir
    Wait-Port 3000 'Backend' 120
    Invoke-Pc 'start'
    Start-Window 'Frontend' 'cmd.exe' @('/k', 'title AIVA Frontend :3100 && npm.cmd run dev -- --webpack') $FeDir
    Wait-Port 3100 'Frontend' 120
}
catch {
    Write-Host "[FAIL] $_" -ForegroundColor Red
    Write-Host "Run 'run.bat stop' to close what was started."
    exit 1
}
Write-Host ''
Write-Host 'Frontend: http://127.0.0.1:3100/login'
Write-Host 'Backend:  http://127.0.0.1:3000/health'
Write-Host 'AI:       http://127.0.0.1:8002/ready'
