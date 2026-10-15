@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    set "SUNROUTE_PYTHON=.venv\Scripts\python.exe"
) else (
    set "SUNROUTE_PYTHON=python"
)
echo Starting Sunroute. Keep this window open while using the map.
echo Press Ctrl+C to stop the local server.
"%SUNROUTE_PYTHON%" scripts\serve.py --open-browser %*
if errorlevel 1 (
    echo.
    echo Startup failed. Python 3.10 or newer is required. See docs\api-map.md.
    pause
)
