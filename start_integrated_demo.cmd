@echo off
setlocal
cd /d "%~dp0"
set "SUNROUTE_SHADE_OUTPUT=data\processed\integrated-zero-2026-10-13"
if not "%~1"=="" set "SUNROUTE_SHADE_OUTPUT=%~1"
if not exist "%SUNROUTE_SHADE_OUTPUT%\exposure_snapshot.development.json" (
    echo Integrated snapshot not found. See docs\integrated-preview.md for preparation.
    pause
    exit /b 1
)
call "%~dp0start_map.cmd" --port 8766 --network data/processed/batch-2 --exposure "%SUNROUTE_SHADE_OUTPUT%\exposure_snapshot.development.json" --shade-output "%SUNROUTE_SHADE_OUTPUT%"
