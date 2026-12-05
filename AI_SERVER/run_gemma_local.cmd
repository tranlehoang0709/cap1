@echo off
setlocal
set "LLAMA_DIR=%USERPROFILE%\llama-b12283-bin-win-cuda-12.4-x64"
set "CUDA_DLL_DIR=%LOCALAPPDATA%\Programs\Ollama\lib\ollama\cuda_v12"
set "PATH=%CUDA_DLL_DIR%;%PATH%"
"%LLAMA_DIR%\llama-server.exe" --list-devices | findstr /C:"CUDA0:" >nul
if errorlevel 1 (
    echo CUDA device unavailable. Verify the llama.cpp build and CUDA DLL path.
    exit /b 1
)
cd /d "%LLAMA_DIR%"
llama-server.exe --offline -hf ggml-org/gemma-4-e4b-it-GGUF:Q4_0 --host 0.0.0.0 --port 8001 -c 16384 -np 1 -ngl 99 -fa auto --jinja
exit /b %ERRORLEVEL%
