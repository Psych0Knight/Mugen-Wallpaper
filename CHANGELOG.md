# Changelog

All notable changes to Kill Mode Desktop. The core and the Mugen theme share one version number
until the second theme ships.

## v3.0.0 (2026-12-03): first public release, Mugen theme

- **Public release.** MIT licence, credits, GitHub issue templates (bug report, theme request),
  support link.
- **No built-in location.** Weather and the real-sunrise glow stay off until you set your city:
  **SYS → SYSTEM → WEATHER CITY**. Lookups use Open-Meteo's free geocoding; no account or key.
- **Voice is opt-in.** START_HERE no longer downloads the ~630 MB speech model unless you run
  `START_HERE.bat -Voice`.
- **RESCAN APPS** reports its result in the SYS panel ("Rescan done - 14 found, 2 new: …").
- Lively wallpaper renamed **Kill Mode - Mugen**, with a thumbnail and preview.

## v2.8: make it yours

- The SYS panel has three tabs: **SYSTEM**, **DOCK** and **WIDGETS**.
- **DOCK:** 0 to 6 categories.
  - Change each category's kanji, rename it (a small Windows name box opens), move it, or remove it.
  - Take apps out of the dock (they're kept as "unsorted"), drop any app into a category, or
    browse for a program.
- **WIDGETS:**
  - Show or hide each on-screen piece: status, clock, active windows, dock, favourites, mode
    buttons, side kanji, side clock, embers and scanlines.
  - **MODE LOCK** (Passive or Kill, 24/7) and **AFK SLEEP** time.
- The SYS button itself can't be hidden.

## v2.7

- **Each screen pauses on its own** whenever a window fully covers it (maximized, fullscreen or
  borderless). The other screen keeps animating.
- **AFK sleep:** after 10 minutes with no keyboard or mouse input the wallpaper sleeps. The next
  input returns to the previous mode.
- **Passive eye** drifts slowly and smoothly; Kill keeps its sharp jolts.
- Embers and falling ash sit behind the eye.
- **Animated busy cursors:** the three blades spin.

## v2.6

- Games get the whole GPU: the wallpaper stops drawing while it's covered. This catches the
  borderless-windowed games Lively's own pause missed.
- New still images of the current eye for the Windows desktop picture, lock screen and Opera GX.

## v2.5

- **Backup click route.** Lively sometimes stops passing clicks to the wallpaper while mouse
  moves still arrive. The helper now watches left-clicks on the desktop and hands them to the
  wallpaper itself, skipping any click Lively already delivered.

## v2.1 – v2.4

- **Dark mode with blood-red accents everywhere:**
  - Windows accent `#A30000`, transparency off.
  - Solid black Start menu, taskbar, Explorer, notifications, Steam, Discord, cursors and Opera GX.
- Quieter Windows sounds and Opera GX sounds.
- Updated sound files get new names, so Windows can't block an update with "file in use".

## v2.0

- The taskbar is back, themed and on **auto-hide**, so the tray is reachable.
- A **TASKBAR** button locks it away or brings it back.
- Everything at the bottom of the wallpaper sits above the taskbar.
- New Start menu theme. **SYS → LIVELY** opens Lively without the tray.

## v1.4 – v1.9

- **Cinematic rebuild:**
  - A GPU-rendered eye with real eyelids, blinks, a wet cornea and saccade gaze.
  - A static crest that only transforms into its six-blade shutter form on entering Kill.
- **Kill ignition:** the eye narrows, then tears open with a shockwave, screen shake, red flash and
  an ember burst. Veins creep in.
- The bottom app dock replaced the rotating rings.
- Side screen: smoke, one huge kanji, the clock and floating vitals.
- Restart button and auto-restart after updates.
- Clickable mode switch. Recycle Bin in Files. Input diagnostics in the log.

## v1.3

- **`START_HERE.bat`**: one-click setup that skips whatever is already done.
- The **SYS settings panel**, the start-at-login failsafe, **EMERGENCY STOP** and
  **`STOP_KILLMODE.bat`**.

## v1.0 – v1.2

- First build:
  - Wallpaper with Passive, Kill and Sleep modes, Numpad 7+4 hotkey, launcher, vitals, weather.
  - Portable Python helper, Task Scheduler autostart, theme pack.
  - Push-to-talk voice commands.
