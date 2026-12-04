@echo off
rem ============================================================================
rem  start_helper.bat - starts the Kill Mode helper by hand.
rem  Normally it starts by itself at login (START_HERE.bat sets that up).
rem  Works even when "start at login" is OFF - that switch only affects login.
rem  1) If the \KillMode\HelperNow task exists, run it (admin rights, no UAC).
rem  2) Otherwise run the portable Python directly (no admin rights - the
rem     7+4 hotkey won't work over apps/games running as admin).
rem  Already running? The second copy notices and quits by itself.
rem  For a console with the live log instead:
rem      runtime\python\python.exe helper\killmode_helper.py --no-tray --verbose
rem ============================================================================
cd /d "%~dp0"
schtasks /Run /TN "\KillMode\HelperNow" >nul 2>&1 && exit /b 0
if exist "%~dp0runtime\python\pythonw.exe" (
  start "" "%~dp0runtime\python\pythonw.exe" "%~dp0helper\killmode_helper.py"
  exit /b 0
)
echo Portable Python not found - run START_HERE.bat first.
pause
