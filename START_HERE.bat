@echo off
rem ============================================================================
rem  START_HERE.bat - Kill Mode Desktop: set up and start everything.
rem
rem  Double-click it. It checks every setup step and only does the ones that
rem  aren't done yet, then starts Kill Mode. Safe to run again any time:
rem    - first install
rem    - after a Windows reinstall (copy the KillMode folder back, run this)
rem    - after STOP_KILLMODE.bat, to turn everything back on
rem  Windows may ask for admin permission once or twice - click Yes.
rem
rem  Options:  START_HERE.bat -Theme       apply the Windows theme without asking
rem            START_HERE.bat -NoTheme     don't ask about the Windows theme
rem            START_HERE.bat -Wallpaper   put the wallpaper on both screens again
rem            START_HERE.bat -Voice       also install voice commands (experimental, ~630 MB)
rem            START_HERE.bat -SkipVoice   skip the voice download this time
rem ============================================================================
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup\0_start_here.ps1" %*
