param([string]$PlanningGrantFile)
$ErrorActionPreference='Stop'
$root='E:\learn\AI_Project\cap1\AI_SERVER'
if($PlanningGrantFile) {
  $grant=Get-Content -LiteralPath $PlanningGrantFile -Raw -Encoding UTF8 | ConvertFrom-Json
  $remaining=([DateTimeOffset]::Parse($grant.expiresAt)-[DateTimeOffset]::UtcNow).TotalSeconds
  if($grant.userId -ne '9' -or $grant.deviceId -ne '6' -or $grant.mode -ne 'development' -or
      @($grant.scopes).Count -ne 1 -or $grant.scopes[0] -ne 'planning.commit' -or
      $remaining -le 0 -or $remaining -gt 3600 -or $grant.allowReconnect -ne $true) {
    throw 'Only a finite isolated Planning fixture grant is permitted'
  }
  $env:ISOLATED_CALENDAR_CREATE_GRANTS=ConvertTo-Json -InputObject @($grant) -Compress
} else {
  Remove-Item Env:ISOLATED_CALENDAR_CREATE_GRANTS -ErrorAction SilentlyContinue
}
$listener=Get-NetTCPConnection -State Listen -LocalPort 43000 -ErrorAction SilentlyContinue | Select-Object -First 1
if($listener) {
  $service=Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
  if($service.CommandLine -notlike '*src/main.ts*'){throw 'Unexpected development Backend process'}
  Stop-Process -Id $listener.OwningProcess
}
Start-Process node.exe -WindowStyle Hidden -WorkingDirectory $root -ArgumentList (Join-Path $root '.codex/prompt31l9b2a-evidence/start-backend.cjs')
