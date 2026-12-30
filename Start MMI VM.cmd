@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PACKAGE=D:\Downloads\Other\B9-40XX"
if not "%~1"=="" set "PACKAGE=%~1"
set "MIB3_SERIAL_LOG=1"
set "PATH=D:\Tools\QEMU-MSYS2\msys64\ucrt64\bin;%PATH%"
echo MIB3 OEM Xen diagnostic only. No fallback kernel. No web UI.
python -X utf8 -u mib3.py run "%PACKAGE%" --dual --seconds 12
set "RESULT=%ERRORLEVEL%"
if not defined MIB3_NO_PAUSE pause
exit /b %RESULT%
