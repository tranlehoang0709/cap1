@echo off
set "IDF_TOOLS_PATH=C:\Users\troc\.espressif"
set "IDF_PYTHON_ENV_PATH=C:\Espressif\tools\python\v6.0.3\venv"
set "PATH=C:\Espressif\tools\python\v6.0.3\venv\Scripts;%PATH%"
call E:\esp\v6.0.3\esp-idf\export.bat
if errorlevel 1 exit /b %errorlevel%
cd /d E:\learn\AI_Project\cap1\xiaozhi-esp32
python E:\esp\v6.0.3\esp-idf\tools\idf.py -B build-ag02-functional-20261203 -D SDKCONFIG=E:/learn/AI_Project/cap1/xiaozhi-esp32/build-ag02-functional-20261203/sdkconfig build > E:\learn\AI_Project\cap1\AI_SERVER\.codex\ag02-functional-build.log 2>&1
exit /b %errorlevel%

