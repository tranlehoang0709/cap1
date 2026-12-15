@echo off
setlocal EnableExtensions

rem Safe start of the same stack as run.bat. run.bat start stops listeners on the isolated
rem ports and force-kills llama-server.exe; this refuses to continue while any such process
rem or any stack port is present, so nothing is ever stopped. run.bat itself is unchanged.
rem
rem This starts the OFFICIAL stack on the real database aiva_iot. It is not a test launcher:
rem never use it to run tests. It adds no tunnel and publishes nothing to the Internet.

if /I "%~1"=="dry-run" goto delegate
if not "%~1"=="" if /I not "%~1"=="start" (
  echo Usage: run_safe.bat [start^|dry-run]
  exit /b 2
)

set "BUSY="
for %%P in (3000 3100 8001 8000 8002 8081 43000 48002 48081) do call :check_port %%P
tasklist /NH /FI "IMAGENAME eq llama-server.exe" 2>nul | findstr /I /C:"llama-server.exe" >nul
if not errorlevel 1 (
  echo [FAIL] llama-server.exe is already running.
  set "BUSY=1"
)
if defined BUSY (
  echo [FAIL] Nothing was started or stopped. Check "run.bat status" and close those processes yourself.
  exit /b 1
)

:delegate
if /I "%~1"=="dry-run" (call "%~dp0run.bat" dry-run) else (call "%~dp0run.bat" start)
exit /b %ERRORLEVEL%

:check_port
netstat -ano -p tcp | findstr /R /C:":%~1 .*LISTENING" >nul 2>nul
if not errorlevel 1 (
  echo [FAIL] Port %~1 is already in use.
  set "BUSY=1"
)
exit /b 0
