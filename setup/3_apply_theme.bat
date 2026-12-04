@echo off
rem Runs 3_apply_theme.ps1 (PowerShell) without needing to change any Windows settings.
rem Option: 3_apply_theme.bat -Restore   (put your previous Windows look back)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp03_apply_theme.ps1" %*
pause
