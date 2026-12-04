@echo off
rem Runs 4_get_voice.ps1 (PowerShell) without needing to change any Windows settings.
rem Options: 4_get_voice.bat -Model base.en   (smaller/faster model)
rem          4_get_voice.bat -WithVosk        (also get Vosk, for tools\voice_benchmark --vosk)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp04_get_voice.ps1" %*
pause
