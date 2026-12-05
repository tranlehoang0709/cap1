@echo off
setlocal
cd /d "%~dp0"
if not defined AIVA_NOTIFY_AUDIO_ORIGIN set "AIVA_NOTIFY_AUDIO_ORIGIN=https://desktop-m27leua.tail022082.ts.net"
"%~dp0.venv\Scripts\python.exe" scripts\run_local.py
exit /b %ERRORLEVEL%
