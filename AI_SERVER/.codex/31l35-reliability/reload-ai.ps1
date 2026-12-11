$ErrorActionPreference='Stop'
$root='E:\learn\AI_Project\cap1'
$out=Join-Path $root 'AI_SERVER\.codex\31l35-reliability'
$ports=3000,3100,8000,8001,8002,8081
$before=@(Get-NetTCPConnection -State Listen|Where-Object LocalPort -in $ports|Select-Object LocalPort,OwningProcess)
$ids=@($before|Where-Object LocalPort -eq 8002|Select-Object -ExpandProperty OwningProcess -Unique)
if($ids.Count -ne 1){throw 'Expected exactly one AI local listener'}
$proc=Get-CimInstance Win32_Process -Filter "ProcessId=$($ids[0])"
if($proc.CommandLine -notlike '*E:\learn\AI_Project\cap1\AI_SERVER\.venv\Scripts\python.exe*' -or $proc.CommandLine -notlike '*scripts\run_local.py*'){throw 'Unexpected AI source'}
$parent=Get-CimInstance Win32_Process -Filter "ProcessId=$($proc.ParentProcessId)"
$before|ConvertTo-Json|Set-Content -Encoding utf8 (Join-Path $out 'listeners-before.json')
Stop-Process -Id $proc.ProcessId -ErrorAction Stop
if($parent -and $parent.CommandLine -like '*cap1\AI_SERVER\.venv\Scripts\python.exe*' -and $parent.CommandLine -like '*scripts\run_local.py*'){
    Stop-Process -Id $parent.ProcessId -ErrorAction SilentlyContinue
}
$launch=Start-Process -FilePath $env:ComSpec -ArgumentList '/d','/c','call "E:\learn\AI_Project\cap1\run.bat" _local' -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput (Join-Path $out 'reload-stdout.log') -RedirectStandardError (Join-Path $out 'reload-stderr.log') -PassThru
[pscustomobject]@{started_utc=[DateTime]::UtcNow.ToString('o');launcher_pid=$launch.Id;stopped_pid=$proc.ProcessId;method='existing run.bat _local';scope='AI 8002 only'}|ConvertTo-Json|Set-Content -Encoding utf8 (Join-Path $out 'reload.json')
for($i=0;$i -lt 15;$i++){
    Start-Sleep -Seconds 1
    try{$ready=Invoke-RestMethod 'http://127.0.0.1:8002/ready' -TimeoutSec 3;if($ready.status -eq 'READY'){break}}catch{}
}
$after=@(Get-NetTCPConnection -State Listen|Where-Object LocalPort -in $ports|Select-Object LocalPort,OwningProcess)
foreach($p in $before|Where-Object LocalPort -ne 8002){if(!($after|Where-Object {$_.LocalPort -eq $p.LocalPort -and $_.OwningProcess -eq $p.OwningProcess})){throw "Unexpected changed listener $($p.LocalPort)"}}
$after|ConvertTo-Json|Set-Content -Encoding utf8 (Join-Path $out 'listeners-after.json')
$ready|ConvertTo-Json -Depth 8|Set-Content -Encoding utf8 (Join-Path $out 'readiness.json')
[pscustomobject]@{status=$ready.status;voice=$ready.voice;ai_pid=($after|Where-Object LocalPort -eq 8002).OwningProcess;other_services='unchanged'}|ConvertTo-Json -Compress
