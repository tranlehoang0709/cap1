$ErrorActionPreference='Stop'
$root='E:\learn\AI_Project\cap1\AI_SERVER'
foreach($port in @(48002,43000)) {
 $line=netstat -ano -p tcp | Select-String "^\s*TCP\s+127\.0\.0\.1:$port\s+\S+\s+LISTENING\s+(\d+)\s*$" | Select-Object -First 1
 if($line) {
  $servicePid=[int]$line.Matches[0].Groups[1].Value
  $process=Get-CimInstance Win32_Process -Filter "ProcessId=$servicePid"
  if($port -eq 48002 -and $process.CommandLine -notlike '*start_isolated.py*'){throw 'Unexpected AI process'}
  if($port -eq 43000 -and $process.CommandLine -notlike '*src/main.ts*'){throw 'Unexpected Backend process'}
  Stop-Process -Id $servicePid
 }
}
& (Join-Path $root 'scripts/start-native-dev.ps1') -CalendarCreateTestConfig (Join-Path $root 'config/native-development.json')
