@echo off
rem ============================================================================
rem  RESTART_HELPER.bat - Kill Mode Desktop: restart the helper.
rem
rem  Run it after unzipping an update (so the new files are used), or if the
rem  helper seems stuck. Asks for admin permission once. Changes nothing else.
rem  (When the wallpaper is connected you can also use SYS -> RESTART HELPER,
rem   or the tray icon -> Restart helper.)
rem ============================================================================
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup\restart_helper.ps1" %*
