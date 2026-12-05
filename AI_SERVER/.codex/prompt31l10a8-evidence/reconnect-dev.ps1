$ErrorActionPreference='Stop'
$root='E:\learn\AI_Project\cap1\AI_SERVER'
$binding=[pscustomobject]@{pid=19792}
$listener=netstat -ano -p tcp | Select-String '^\s*TCP\s+127\.0\.0\.1:48002\s+\S+\s+LISTENING\s+(\d+)\s*$'|Select-Object -First 1
if(-not $listener -or [int]$listener.Matches[0].Groups[1].Value -ne $binding.pid){throw 'AI listener/capture PID mismatch'}
$process=Get-CimInstance Win32_Process -Filter "ProcessId=$($binding.pid)"
if($process.CommandLine -notlike '*start_isolated.py*'){throw 'Unexpected AI process'}
Stop-Process -Id $binding.pid
$env:SMOKE_TEST_DEVICE_ID='6'
$env:CALENDAR_CREATE_TEST_CONFIG=Join-Path $root 'config/native-development.json'
$env:AIVA_EXPERIMENTAL_CONVERSATION_RECOVERY='false'
$env:AIVA_NOTIFY_AUDIO_ORIGIN='https://desktop-m27leua.tail022082.ts.net:8443'
Start-Process (Join-Path $root '.venv/Scripts/python.exe') -ArgumentList '-B','-X','utf8','.codex/prompt31l9b2-evidence/start_isolated.py' -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput (Join-Path $root '.codex/prompt31l10a8-evidence/reconnect-admin.out.log') -RedirectStandardError (Join-Path $root '.codex/prompt31l10a8-evidence/reconnect-admin.err.log')

