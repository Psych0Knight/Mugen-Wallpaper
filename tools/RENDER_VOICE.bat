@echo off
rem ============================================================================
rem  RENDER_VOICE.bat - record all of SHADOW's replies in the voice you picked.
rem
rem  Usage:  RENDER_VOICE.bat bm_lewis
rem          RENDER_VOICE.bat am_onyx shadow     (the original SHADOW sound)
rem  Voices: am_onyx  am_fenrir  am_michael  bm_george  bm_lewis  bm_daniel
rem          (run AUDITION_VOICES.bat first to hear them)
rem  Replaces the files in theme\voice\. The helper uses them on its next
rem  reply - no restart needed. Uses a Python 3.11 that has Kokoro + pedalboard (py -3.11).
rem ============================================================================
cd /d "%~dp0.."
set VOICE=%~1
set PRESET=%~2
if "%VOICE%"=="" set VOICE=am_onyx
if "%PRESET%"=="" set PRESET=menace
py -3.11 "%~dp0render_shadow_lines.py" --voice %VOICE% --preset %PRESET%
pause
