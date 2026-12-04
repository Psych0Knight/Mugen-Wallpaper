@echo off
rem ============================================================================
rem  STOP_KILLMODE.bat - Kill Mode Desktop: the emergency off switch.
rem
rem  Use it if Kill Mode misbehaves and you can't reach the SYS panel.
rem  (Taskbar hidden? Press Win+R, or Win+E for File Explorer, then go to
rem   the KillMode folder and double-click this file.)
rem
rem  It: turns autostart OFF, stops the helper, closes the Lively wallpaper,
rem  stops Windhawk and brings the normal taskbar back. Deletes nothing.
rem  Turn it all back on: START_HERE.bat
rem
rem  Option:  STOP_KILLMODE.bat -KeepWindhawk   (leave Windhawk alone)
rem ============================================================================
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup\stop_killmode.ps1" %*
