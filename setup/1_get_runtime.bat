@echo off
rem Runs 1_get_runtime.ps1 (PowerShell) without needing to change any Windows settings.
rem Option: 1_get_runtime.bat -Force   (wipe and re-download the runtime)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp01_get_runtime.ps1" %*
pause
