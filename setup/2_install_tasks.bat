@echo off
rem Runs 2_install_tasks.ps1 (PowerShell) without needing to change any Windows settings.
rem Option: 2_install_tasks.bat -Remove   (delete the scheduled tasks)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp02_install_tasks.ps1" %*

