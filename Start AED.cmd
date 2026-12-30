@echo off
setlocal
cd /d "%~dp0" || exit /b 1
echo AED offline browser preview only. No VM is started.
python -X utf8 -u mib3.py hmi "D:\Downloads\Other\B9-40XX" --slot 11 --aed
if errorlevel 1 pause
