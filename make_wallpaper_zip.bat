@echo off
rem ============================================================================
rem  make_wallpaper_zip.bat - packs the wallpaper folder into a zip that you
rem  drag into Lively's library. Run it again after any wallpaper change, then
rem  drag the new zip in (Lively will ask to replace the old one).
rem ============================================================================
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "Compress-Archive -Path '%~dp0wallpaper\*' -DestinationPath '%~dp0KillMode_Wallpaper.zip' -Force"
if %errorlevel%==0 (
  echo Created KillMode_Wallpaper.zip - drag it into the Lively window.
) else (
  echo Zip failed.
)
pause
