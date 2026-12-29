@echo off
setlocal
cd /d "%~dp0" || exit /b 1
where py >nul 2>&1
if errorlevel 1 (
    python mib3.py hmi %*
) else (
    py -3 mib3.py hmi %*
)
if errorlevel 1 (
    pause
    exit /b 1
)
