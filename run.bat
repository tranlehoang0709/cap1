@echo off
setlocal EnableExtensions EnableDelayedExpansion

rem Default: official AIVA-IoT runtime (BE 3000, Frontend 3100, Gemma 8001, AI Cloud 8000, AI Local 8002, Gateway 8081) on MySQL aiva_iot.
rem Uses classic conhost.exe + cmd.exe /c windows (PowerShell for stop).

set "ROOT=%~dp0"
set "BE_DIR=%ROOT%BE"
set "FE_DIR=%ROOT%frontend\next-app"
set "AI_DIR=%ROOT%AI_SERVER"
set "CONHOST=%SystemRoot%\System32\conhost.exe"

if /I "%~1"=="_be" goto be_worker
if /I "%~1"=="_fe" goto fe_worker
if /I "%~1"=="_llama" goto llama_worker
if /I "%~1"=="_cloud" goto cloud_worker
if /I "%~1"=="_local" goto local_worker
if /I "%~1"=="_gw" goto gw_worker

set "ACTION=%~1"
if not defined ACTION set "ACTION=start"
if /I "%ACTION%"=="start" goto start_all
if /I "%ACTION%"=="stop" goto stop_all
if /I "%ACTION%"=="status" goto status_all
if /I "%ACTION%"=="dry-run" (
  set "DRY_RUN=1"
  goto start_all
)
if /I "%ACTION%"=="legacy-start" goto start_all
if /I "%ACTION%"=="legacy-stop" goto stop_all

echo Usage: run.bat [start^|stop^|status^|dry-run]
exit /b 2

:start_all
call :require_file "%BE_DIR%\package.json" || exit /b 1
call :require_file "%FE_DIR%\package.json" || exit /b 1
call :require_file "%AI_DIR%\.venv\Scripts\python.exe" || exit /b 1
call :require_file "%AI_DIR%\.env.local" || exit /b 1
call :require_file "%AI_DIR%\scripts\run_dev.py" || exit /b 1
call :require_file "%AI_DIR%\scripts\run_local.py" || exit /b 1
call :require_file "%AI_DIR%\scripts\run_robot_gateway.py" || exit /b 1

where npm.cmd >nul 2>nul
if errorlevel 1 (
  echo [FAIL] npm.cmd was not found in PATH.
  exit /b 1
)

if not defined DRY_RUN (
  for %%P in (3000 3100 8000 8001 8002 8081) do (
    call :is_listening %%P
    if not errorlevel 1 (
      echo [FAIL] Port %%P is busy. No process was stopped.
      exit /b 1
    )
  )
)

call :start_if_free 3000 "AIVA Backend :3000" "%BE_DIR%" _be
call :start_if_free 3100 "AIVA Frontend NEW :3100" "%FE_DIR%" _fe
call :start_if_free 8001 "AIVA Llama Gemma :8001" "%ROOT%" _llama
call :start_if_free 8000 "AIVA AI Cloud :8000" "%AI_DIR%" _cloud
call :start_if_free 8002 "AIVA AI Local :8002" "%AI_DIR%" _local
call :start_if_free 8081 "AIVA Robot Gateway :8081" "%AI_DIR%" _gw

echo.
echo AIVA-IoT processes were requested in classic CMD windows.
echo New frontend: http://127.0.0.1:3100/login
echo Backend:      http://127.0.0.1:3000/health
echo AI Local:     http://127.0.0.1:8002/ready
echo AI Cloud:     http://127.0.0.1:8000/health
echo Robot GW:     http://127.0.0.1:8081
echo Run "run.bat status" after the model finishes loading.
exit /b 0

:status_all
echo AIVA-IoT listener status:
call :show_port 3306 "Official MySQL aiva_iot"
call :show_port 3000 "Backend"
call :show_port 3100 "Frontend NEW"
call :show_port 8001 "Llama.cpp"
call :show_port 8000 "AI_SERVER Cloud"
call :show_port 8002 "AI_SERVER Local"
call :show_port 8081 "Robot Gateway"
call :show_port 8501 "Streamlit (optional)"
call :show_port 13306 "Docker MySQL (optional)"
exit /b 0

:stop_all
rem Only target cmd workers launched by this exact batch path.
set "AIVA_BATCH=%~f0"
powershell.exe -NoProfile -Command "$workers = Get-CimInstance Win32_Process -ErrorAction Stop | Where-Object Name -eq 'cmd.exe'; foreach ($worker in $workers) { foreach ($role in '_be','_fe','_cloud','_local','_gw','_llama') { $suffix = '/c call ' + [char]34 + $env:AIVA_BATCH + [char]34 + ' ' + $role; if ($worker.CommandLine -and $worker.CommandLine.EndsWith($suffix,[StringComparison]::OrdinalIgnoreCase)) { taskkill.exe /PID $worker.ProcessId /T } } }"
echo If a worker remains open, press Ctrl+C in its own console.
exit /b %ERRORLEVEL%

:be_worker
title AIVA Backend :3000
cd /d "%BE_DIR%"
call npm.cmd run start:dev
exit /b %ERRORLEVEL%

:fe_worker
title AIVA Frontend NEW :3100
cd /d "%FE_DIR%"
call npm.cmd run dev -- --webpack
exit /b %ERRORLEVEL%

:cloud_worker
title AIVA AI Cloud :8000
set "AI_RUNTIME=cloud"
set "AI_SERVER_PORT=8000"
cd /d "%AI_DIR%"
"%AI_DIR%\.venv\Scripts\python.exe" -B -X utf8 scripts\run_dev.py
exit /b %ERRORLEVEL%

:local_worker
title AIVA AI Local :8002
cd /d "%AI_DIR%"
"%AI_DIR%\.venv\Scripts\python.exe" -B -X utf8 scripts\run_local.py
exit /b %ERRORLEVEL%

:gw_worker
title AIVA Robot Gateway :8081
cd /d "%AI_DIR%"
"%AI_DIR%\.venv\Scripts\python.exe" -B -X utf8 scripts\run_robot_gateway.py
exit /b %ERRORLEVEL%

:llama_worker
title AIVA Llama Gemma :8001
if not defined AIVA_GPU_LAYERS set "AIVA_GPU_LAYERS=99"
if not defined AIVA_CONTEXT set "AIVA_CONTEXT=16384"
if not defined AIVA_MODEL_ALIAS set "AIVA_MODEL_ALIAS=ggml-org/gemma-4-e4b-it-GGUF:Q4_0"
set "LLAMA_EXE=%AIVA_LLAMA_SERVER%"
set "GGUF_MODEL=%AIVA_GGUF_MODEL%"

if not defined LLAMA_EXE (
  for /d %%D in ("%USERPROFILE%\llama-*-bin-win-cuda-*-x64") do if not defined LLAMA_EXE if exist "%%~fD\llama-server.exe" set "LLAMA_EXE=%%~fD\llama-server.exe"
)
if not defined GGUF_MODEL (
  for /d %%S in ("%USERPROFILE%\.cache\huggingface\hub\models--ggml-org--gemma-4-e4b-it-GGUF\snapshots\*") do if not defined GGUF_MODEL if exist "%%~fS\gemma-4-E4B-it-Q4_0.gguf" set "GGUF_MODEL=%%~fS\gemma-4-E4B-it-Q4_0.gguf"
)

if not exist "!LLAMA_EXE!" (
  echo [FAIL] llama-server.exe not found. Set AIVA_LLAMA_SERVER to its full path.
  exit /b 1
)
if not exist "!GGUF_MODEL!" (
  echo [FAIL] Gemma GGUF not found. Set AIVA_GGUF_MODEL to its full path.
  exit /b 1
)

set "LOCAL_LLM_API_KEY="
for /f "usebackq tokens=1,* delims==" %%A in ("%AI_DIR%\.env.local") do if "%%A"=="LOCAL_LLM_API_KEY" set "LOCAL_LLM_API_KEY=%%B"
if not defined LOCAL_LLM_API_KEY (
  echo [FAIL] LOCAL_LLM_API_KEY is missing from AI_SERVER\.env.local.
  exit /b 1
)

"!LLAMA_EXE!" -m "!GGUF_MODEL!" --alias "!AIVA_MODEL_ALIAS!" --host 127.0.0.1 --port 8001 -c "!AIVA_CONTEXT!" -np 1 -ngl "!AIVA_GPU_LAYERS!" -fa auto --jinja --api-key "!LOCAL_LLM_API_KEY!"
exit /b %ERRORLEVEL%

:start_if_free
if defined DRY_RUN (
  echo [DRY-RUN] %~2 -- conhost.exe cmd.exe /c call "%~f0" %~4
  exit /b 0
)
call :is_listening %~1
if not errorlevel 1 (
  echo [SKIP] %~2 already listens on port %~1.
  exit /b 0
)
echo [START] %~2
start "%~2" /D "%~3" "%CONHOST%" cmd.exe /c call "%~f0" %~4
exit /b 0

:show_port
call :is_listening %~1
if errorlevel 1 (
  echo [STOPPED] %~2 :%~1
) else (
  echo [RUNNING] %~2 :%~1
)
exit /b 0

:is_listening
netstat -ano -p tcp | findstr /R /C:":%~1 .*LISTENING" >nul 2>nul
exit /b %ERRORLEVEL%

:require_file
if exist "%~1" exit /b 0
echo [FAIL] Required file is missing: %~1
exit /b 1
