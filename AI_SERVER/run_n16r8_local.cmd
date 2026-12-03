@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Missing AI_SERVER Python environment. See docs/n16r8-local.md.
  exit /b 1
)
".venv\Scripts\python.exe" scripts\run_n16r8_local.py
