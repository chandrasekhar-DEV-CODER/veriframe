@echo off
setlocal
cd /d D:\veriframe
set PYTHONPATH=src
set VENV_PY=D:\veriframe\.venv\Scripts\python.exe
set LOG_DIR=D:\veriframe\runs\daily_logs
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"

for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set TS=%%i
set TOPIC=%~1
if "%TOPIC%"=="" set TOPIC=India technology and AI policy 2026

echo [%DATE% %TIME%] Starting daily VeriFrame briefing for topic: %TOPIC% >> "%LOG_DIR%\daily_%TS%.log"
"%VENV_PY%" -m veriframe.cli_live --topic "%TOPIC%" --max-pages 16 --max-hops 2 --render >> "%LOG_DIR%\daily_%TS%.log" 2>&1
echo [%DATE% %TIME%] Finished with exit code %ERRORLEVEL% >> "%LOG_DIR%\daily_%TS%.log"
