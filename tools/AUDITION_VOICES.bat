@echo off
rem ============================================================================
rem  AUDITION_VOICES.bat - hear SHADOW in 6 different deep voices.
rem
rem  Renders the same 4 lines in each voice (with the new "menace" sound) into
rem  theme\voice_audition\ and opens that folder. Listen, pick your favourite,
rem  then run:   RENDER_VOICE.bat <voice>     e.g.  RENDER_VOICE.bat bm_lewis
rem
rem  Uses a Python 3.11 that has Kokoro + pedalboard (py -3.11), which has the Kokoro speech engine.
rem  Takes a minute or two.
rem ============================================================================
cd /d "%~dp0.."
py -3.11 "%~dp0render_shadow_lines.py" --audition
pause
