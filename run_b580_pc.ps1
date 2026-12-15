# Runs ON the PC B580, sent there by run_b580.ps1 during the one-time setup.
param(
    [Parameter(Mandatory)][ValidateSet('sshd', 'stop')][string]$Step,
    [string]$ConfigPath = 'C:\ProgramData\ssh\sshd_config',
    [switch]$EditOnly
)
$ErrorActionPreference = 'Stop'

if ($Step -eq 'stop') {
    # Only the old Backend, AI_SERVER and gateway of this project. llama, MySQL, ngrok stay.
    Get-CimInstance Win32_Process |
        Where-Object { $_.CommandLine -match 'tichhopv5' -and $_.CommandLine -match 'BE\\dist\\main\.js|run_local\.py|run_robot_gateway\.py' } |
        ForEach-Object {
            Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
            Write-Host "  stopped $($_.Name) PID $($_.ProcessId)"
        }
    exit 0
}

$old = [IO.File]::ReadAllLines($ConfigPath)
$listen = @('127.0.0.1:3000')
foreach ($line in $old) {
    if ($line -match '^\s*PermitListen\s+(.+)$') { $listen += $Matches[1].Trim() -split '\s+' }
}
$listen = $listen | Select-Object -Unique
$new = foreach ($line in $old) {
    if ($line -match '^\s*PermitListen\s') { continue }
    elseif ($line -match '^\s*AllowTcpForwarding\s') { 'AllowTcpForwarding yes' }
    elseif ($line -match '^\s*PermitOpen\s+(.+)$') {
        $open = @($Matches[1].Trim() -split '\s+') + '127.0.0.1:3306', '127.0.0.1:8001', '127.0.0.1:8002' |
            Select-Object -Unique
        "PermitOpen $($open -join ' ')"
        "PermitListen $($listen -join ' ')"
    }
    else { $line }
}
if (($new -join "`n") -ceq ($old -join "`n")) { Write-Host '  sshd already configured'; exit 0 }
[IO.File]::WriteAllLines($ConfigPath, [string[]]$new)
if ($EditOnly) { exit 0 }

& "$env:SystemRoot\System32\OpenSSH\sshd.exe" -t -f $ConfigPath
if ($LASTEXITCODE -ne 0) {
    [IO.File]::WriteAllLines($ConfigPath, $old)
    throw 'sshd rejected the new configuration; the previous text was written back.'
}
# Restart from a SYSTEM task: restarting from inside this SSH session could cut itself off.
& schtasks /create /tn AivaRestartSshd /tr 'powershell -NoProfile -Command Restart-Service sshd -Force' /sc once /st 00:00 /ru SYSTEM /f | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Cannot create the restart task (administrator rights needed).' }
& schtasks /run /tn AivaRestartSshd | Out-Null
Start-Sleep -Seconds 8
& schtasks /delete /tn AivaRestartSshd /f | Out-Null
Write-Host '  sshd configured and restarted'
