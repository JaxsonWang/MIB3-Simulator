@echo off
setlocal
cd /d "%~dp0"
if exist ".local" type nul > ".local\stop-4420"
