r"""
killmode_helper.py — Kill Mode Desktop: the helper (start this one)
=====================================================================

WHAT THIS FILE DOES (plain language)
    This is the small background program that does everything the wallpaper
    can't do by itself. It shows a red eye icon in the system tray and:
      - owns the current MODE (Passive / Kill / Sleep) and tells the wallpaper
      - listens for the Numpad 7 + 4 hotkey (tap = cycle modes, hold = talk)
      - launches apps from the HUD and checks they really started
      - reads vitals (CPU, GPU, temps, RAM, network), VPN status, idle time
      - fetches weather + sunrise/sunset, and your calendar events
      - serves all of that to the wallpaper on http://127.0.0.1:47474

HOW TO RUN
    Normally it starts by itself at login (START_HERE.bat sets that up).
    By hand (no console window):  start_helper.bat
    With a console for testing:   runtime\python\python.exe helper\killmode_helper.py --no-tray --verbose
    Self-test:                    runtime\python\python.exe helper\killmode_helper.py --test
    Autostart switch:             ... --autostart-on | --autostart-off | --autostart-status

SETTINGS + FAILSAFE (v1.3)
    The taskbar (and so the tray icon) is hidden once Windhawk is set up, so
    the settings live on the wallpaper too: the SYS button bottom-left of the
    main screen, or say "open settings". It has:
      START AT LOGIN on/off, WINDHAWK AT LOGIN on/off, SHADOW REPLIES on/off,
      START MODE, rescan apps, open config / log, QUIT, and EMERGENCY STOP
      (autostart off for everything, wallpaper closed, normal taskbar back,
      helper quits). The tray menu has the same switches.
    The login task starts the helper with --autostart; if autostart is off
    (settings.json or the AUTOSTART_OFF.txt file) it quits straight away.
    STOP_KILLMODE.bat does the emergency stop without the helper.

VOICE (stage 4)
    Hold Numpad 7+4, say a command, let go. Whisper writes it down, the
    command matcher (commands.py) picks the closest command:
      sure       -> it runs, and SHADOW answers ("Kill mode." / "Launcher. Online.")
      not sure   -> the HUD shows "Did you mean...?" with up to 3 choices:
                    click one, or TAP 7+4 to accept the first. Your choice is
                    remembered, so the same mishearing works straight away next time.
      no idea    -> "Unclear."
    Needs the voice step of START_HERE.bat once (packages + Whisper model into runtime\).
    Without it everything else works and the HUD says VOICE OFFLINE.

VERSION HISTORY
    v1.0  2026-12-01  Initial build.
    v1.2  2026-12-01  Stage 4 voice: push-to-talk commands, "Did you mean",
                      learned corrections, SHADOW's spoken replies.
    v1.3  2026-12-01  SYS settings panel API, start-at-login failsafe
                      (--autostart), emergency stop, tray Settings submenu,
                      "open settings" voice command.
    v1.3.1 2026-12-01 Flush printed output before exiting (self-test result
                      and --autostart-* messages were lost).
    v2.8  2026-12-03  Customising: POST /dock edits the dock categories (add / rename
                      via a Windows name box, glyph, move, remove, put apps in or out;
                      0-6 categories). Settings "widget" (show/hide pieces, sent to
                      both screens in /state) and "mode_lock" (Passive or Kill 24/7).
    v2.7  2026-12-03  AFK sleep (_afk_loop): 10 min without input -> temporary Sleep,
                      next input -> back to the previous mode. The idle "trance"
                      is switched off (idle_trance_seconds sent as 0).
                      Covered-screen pause is now per monitor (system_info v1.2).
    v2.6  2026-12-02  Game pause: /state vitals now carry fullscreen_app / covered_role
                      (system_info.py) and the wallpaper stops drawing while a game
                      or maximized window covers it.
    v2.5  2026-12-02  Desktop click backup (deskclick.py): left-clicks on the desktop
                      are also sent to the wallpaper as "desk_click" events, so the
                      icons and mode switch keep working when Lively stops passing
                      clicks on (seen in helper.log: moves arrive, clicks don't).
    v2.0  2026-12-02  SYS "OPEN LIVELY" (/system open_lively). Taskbar lock is now
                      opt-in (auto-hide by default).
    v1.9  2026-12-02  Taskbar lock (taskbar.py): hidden on every screen and kept
                      hidden; restored whenever the helper stops. SYS "TASKBAR".
    v1.7  2026-12-01  One voice switch (SYS "VOICE", tray) for commands + SHADOW;
                      voice paused by default for now.
    v1.5  2026-12-01  Restart (tray, SYS panel, /system "restart") so updates load
                      without hunting for the process.
    v1.4  2026-12-01  Voice: a category with only one app launches it directly
                      ("open unity" -> Unity Hub). Self-test checks the new
                      origin rules (Lively virtual hosts) and short names.
"""

from __future__ import annotations

import argparse
import collections
import logging
import os
import subprocess
import sys
import threading
import time
from typing import Any, Optional

# Make sibling modules importable whether started from the project root or helper\.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from km_config import (  # noqa: E402
    APP_NAME, APP_VERSION, CONFIG_DIR, LOG_FILE, SETTINGS_FILE, ensure_folders, get_logger, load_settings,
    setup_logging, write_json_atomic,
)

log = get_logger("core")

MODES = ("passive", "kill", "sleep")
CYCLE = {"passive": "kill", "kill": "sleep", "sleep": "passive"}


# ══════════════════════════════════════════════════════════════════════════════
# SHARED STATE
# ══════════════════════════════════════════════════════════════════════════════
class HelperState:
    """
    SPEC:
    - Holds the current mode, the push-to-talk "listening" flag, and a short
      queue of numbered events (mode changes, launch results, notices) that
      the wallpaper picks up by asking "anything since event N?".
    - Thread-safe. Keeps the last 50 events.
    """

    def __init__(self, start_mode: str) -> None:
        self._lock = threading.Lock()
        self.mode = start_mode if start_mode in MODES else "passive"
        self.lock = ""   # v2.8: "" or a mode that can't be left (SYS -> MODE LOCK)
        self.mode_changed_at = time.time()
        self.listening = False
        self._seq = 0
        self._events: "collections.deque[dict[str, Any]]" = collections.deque(maxlen=50)
        self.listeners: list = []   # called with every event (e.g. SHADOW's replies)
        self.push_event({"type": "mode", "mode": self.mode, "source": "startup"})

    def push_event(self, event: dict[str, Any]) -> int:
        with self._lock:
            self._seq += 1
            evt = dict(event)
            evt["seq"] = self._seq
            evt["at"] = time.time()
            self._events.append(evt)
            seq = self._seq
        for fn in list(self.listeners):
            try:
                fn(evt)
            except Exception as exc:
                log.error("Event listener failed: %s", exc)
        return seq

    def events_since(self, since: int) -> tuple[list[dict[str, Any]], int]:
        with self._lock:
            # If the wallpaper's counter is ahead (helper restarted), send everything.
            if since > self._seq:
                since = 0
            return [e for e in self._events if e["seq"] > since], self._seq

    def set_mode(self, mode: str, source: str) -> bool:
        with self._lock:
            if mode not in MODES:
                return False
            if self.lock and mode != self.lock:
                return False
            if mode == self.mode:
                return True
            self.mode = mode
            self.mode_changed_at = time.time()
        log.info("Mode -> %s (%s)", mode.upper(), source)
        self.push_event({"type": "mode", "mode": mode, "source": source})
        return True


# ══════════════════════════════════════════════════════════════════════════════
# HELPER CORE
# ══════════════════════════════════════════════════════════════════════════════
class KillModeHelper:
    """
    SPEC:
    - Wires every part together: settings -> state, system monitor, app
      catalog, weather, hotkey, API server, tray icon.
    - start() returns False if the API port is taken (another copy running).
    - run_forever(tray=True) blocks until Quit (tray) or Ctrl+C.
    """

    def __init__(self) -> None:
        from apps import AppCatalog
        from system_info import SystemMonitor
        from weather import WeatherService

        self.settings = load_settings()
        _lock = self.settings.get("mode_lock") or ""
        self.state = HelperState(_lock or self.settings["start_mode"])
        self.state.lock = _lock
        self.monitor = SystemMonitor()
        self.catalog = AppCatalog(
            verify_seconds=self.settings["launch_verify_seconds"],
            on_event=self.state.push_event,
            running_names=self.monitor.running_process_names,
        )
        self.weather = WeatherService(self.settings["location"], self.settings["weather_refresh_minutes"])

        # ── Voice (stage 4) ──
        from commands import CommandMatcher
        from voice import VoiceEngine, VoicePlayer

        self.matcher = CommandMatcher()
        self.player = VoicePlayer(enabled=bool(self.settings["voice_replies"]))
        self.voice = None
        if self.settings["voice_enabled"]:
            self.voice = self._make_voice()
        self._pending: Optional[dict[str, Any]] = None   # "Did you mean...?" waiting for an answer
        self._pending_lock = threading.Lock()
        self.state.listeners.append(self._speak_for_event)
        self.hotkey = None
        self.deskclick = None
        self.server = None
        self._stop = threading.Event()
        self._afk_prev: Optional[str] = None   # mode to return to after an AFK sleep
        self._tray = None
        # Cached for the tray menu (reading task state takes ~0.1 s).
        self.restart_pending = False
        from taskbar import TaskbarLock

        self.taskbar = TaskbarLock()
        self._login_on = bool(self.settings.get("start_at_login", True))
        self._wh_task = "unknown"

    def _make_voice(self):
        from voice import VoiceEngine

        return VoiceEngine(
            model_name=self.settings["voice_model"],
            cpu_threads=self.settings["voice_cpu_threads"],
            input_device=self.settings["voice_input_device"],
            on_text=self.on_heard,
            hotwords=self.matcher.hotwords,
        )

    def set_voice(self, on: bool) -> str:
        """
        SPEC:
        - One switch for all voice: push-to-talk commands AND SHADOW's replies.
        - Off: holding 7+4 does nothing, SHADOW is silent (the Whisper model,
          if loaded, just sits idle). On: loads Whisper if it isn't yet.
        - Saved to settings.json (voice_enabled + voice_replies).
        """
        on = bool(on)
        self._save_setting("voice_enabled", on)
        self._save_setting("voice_replies", on)
        self.player.enabled = on
        if on and self.voice is None:
            self.voice = self._make_voice()
            self.voice.load_async()
        return "Voice is ON (commands + SHADOW)." if on else "Voice is OFF (commands + SHADOW)."

    # -- API callbacks -------------------------------------------------------------
    def _afk_loop(self) -> None:
        """
        SPEC (v2.7):
        - Once a second, read how long it's been since the last keyboard/mouse
          input (system monitor's idle_seconds).
        - At afk_sleep_seconds or more (and not already asleep): remember the
          current mode and switch to Sleep (source "afk").
        - On the next input (idle under 2 s) while that AFK sleep is still on:
          switch back to the remembered mode (source "back").
        - If the mode was changed some other way meanwhile (hotkey, HUD), forget
          the remembered mode - the user's choice wins.
        - afk_sleep_seconds = 0 turns it off. Never raises.
        """
        while not self._stop.wait(1.0):
            try:
                limit = int(self.settings.get("afk_sleep_seconds", 600) or 0)
                idle = (self.monitor.snapshot() or {}).get("idle_seconds")
                if idle is None:
                    continue
                mode = self.state.mode
                if self._afk_prev is not None:
                    if mode != "sleep":
                        self._afk_prev = None              # woken some other way
                    elif idle < 2.0:
                        prev, self._afk_prev = self._afk_prev, None
                        self.state.set_mode(prev, "back")
                elif limit > 0 and idle >= limit and mode != "sleep":
                    self._afk_prev = mode
                    log.info("No input for %d min - temporary Sleep (returns to %s on input).",
                             limit // 60, mode.upper())
                    self.state.set_mode("sleep", "afk")
            except Exception as exc:
                log.debug("AFK check failed: %s", exc)

    def api_state(self, since: int) -> dict[str, Any]:
        events, seq = self.state.events_since(since)
        return {
            "ok": True,
            "version": APP_VERSION,
            "mode": self.state.mode,
            "mode_changed_at": self.state.mode_changed_at,
            "listening": self.state.listening,
            "voice": self._voice_status(),
            "hotkey": bool(self.hotkey and self.hotkey.active),
            "vitals": self.monitor.snapshot(),
            "idle_trance_seconds": 0,   # v2.7: trance replaced by AFK sleep
            "widgets": dict(self.settings.get("widgets") or {}),
            "mode_lock": self.state.lock,
            "events": events,
            "seq": seq,
            "server_time": time.time(),
        }

    def api_apps(self) -> dict[str, Any]:
        return self.catalog.public_view(self.settings["favourites"])

    def api_windows(self) -> list[dict[str, Any]]:
        return self.monitor.open_windows()

    def api_weather(self) -> dict[str, Any]:
        return self.weather.data()

    def api_set_mode(self, mode: str) -> dict[str, Any]:
        mode = mode.strip().lower()
        if self.state.lock and mode != self.state.lock:
            return {"ok": False, "locked": True, "mode": self.state.mode,
                    "message": f"Locked to {self.state.lock.title()} (SYS -> WIDGETS -> MODE LOCK)."}
        if mode == "cycle":
            mode = CYCLE[self.state.mode]
        ok = self.state.set_mode(mode, "hud")
        return {"ok": ok, "mode": self.state.mode}

    def api_dock(self, body: dict[str, Any]) -> dict[str, Any]:
        """
        SPEC (v2.8):
        - SYS -> DOCK tab edits. body = {"action", ...} - see AppCatalog.edit.
        - "add" and "rename" need a name typed in: the helper opens a small
          Windows name box (Lively doesn't pass typing to the wallpaper), so
          they answer {"ok": True, "pending": True} straight away and the
          result arrives later as a "dock" event.
        - Every finished change pushes {"type": "dock", "ok", "message"} so
          both screens reload the app list, and rebuilds the voice commands.
        """
        action = str(body.get("action", ""))

        def done(r: dict[str, Any]) -> dict[str, Any]:
            if r.get("ok"):
                try:
                    self.matcher.rebuild(self.catalog.public_view(self.settings["favourites"]))
                except Exception:
                    pass
            self.state.push_event({"type": "dock", "ok": bool(r.get("ok")), "message": r.get("message", "")})
            return r

        if action in ("add", "rename"):
            from apps import ask_text

            cid = str(body.get("id", ""))
            current = ""
            if action == "rename":
                cat = next((c for c in self.catalog.public_view([])["categories"] if c["id"] == cid), None)
                if cat is None:
                    return {"ok": False, "message": "Unknown category."}
                current = cat["name"]

            def work() -> None:
                name = ask_text("Kill Mode", "Category name (up to 14 letters):" if action == "add"
                                else f"New name for {current}:", current)
                if not name:
                    self.state.push_event({"type": "dock", "ok": False, "message": "Cancelled."})
                    return
                done(self.catalog.edit(action, id=cid, name=name))

            threading.Thread(target=work, name="dock-name", daemon=True).start()
            return {"ok": True, "pending": True, "message": "Type the name in the box that opened."}
        return done(self.catalog.edit(action, **{k: v for k, v in body.items() if k != "action"}))

    def api_launch(self, app_id: str) -> dict[str, Any]:
        return self.catalog.launch(app_id)

    def api_focus(self, hwnd: int) -> dict[str, Any]:
        from system_info import focus_window

        return {"ok": focus_window(hwnd)}

    def api_add_app(self, category: str) -> dict[str, Any]:
        return self.catalog.add_interactive(category)

    # -- SYS panel: settings + failsafe ------------------------------------------------
    def _save_setting(self, key: str, value: Any) -> bool:
        """Save one key to settings.json (re-read first so hand edits aren't lost)."""
        fresh = load_settings()
        fresh[key] = value
        self.settings[key] = value
        return write_json_atomic(SETTINGS_FILE, fresh)

    def _refresh_autostart_cache(self) -> None:
        import autostart as au

        try:
            self._login_on = not au.check_autostart()[0]
            self._wh_task = au.task_state(au.TASK_WINDHAWK)
        except Exception as exc:
            log.debug("Autostart status check failed: %s", exc)
        if self._tray is not None:
            try:
                self._tray.update_menu()
            except Exception:
                pass

    def api_settings_get(self) -> dict[str, Any]:
        """
        SPEC:
        - Everything the SYS panel shows. "start_at_login" is the real answer
          (setting AND the AUTOSTART_OFF.txt file); "login_task" says whether
          Windows' task is enabled / disabled / missing / unknown.
        """
        import autostart as au

        blocked, why = au.check_autostart()
        self._login_on = not blocked
        self._wh_task = au.task_state(au.TASK_WINDHAWK)
        return {
            "ok": True,
            "version": APP_VERSION,
            "start_at_login": not blocked,
            "start_at_login_why": why,
            "login_task": au.task_state(au.TASK_LOGIN),
            "windhawk_task": self._wh_task,
            "voice_replies": bool(self.player.enabled),
            "voice": bool(self.settings.get("voice_enabled")),
            "hide_taskbar": bool(self.settings.get("hide_taskbar")),
            "voice_lines": self.player.available(),
            "start_mode": self.settings["start_mode"],
            "widgets": dict(self.settings.get("widgets") or {}),
            "mode_lock": self.state.lock,
            "weather_city": str((self.settings.get("location") or {}).get("name") or ""),
            "afk_sleep_seconds": int(self.settings.get("afk_sleep_seconds", 600) or 0),
            "admin": au.is_admin(),
            "lively": bool(au.lively_exe()),
        }

    def api_settings_set(self, key: str, value: Any) -> dict[str, Any]:
        """
        SPEC:
        - Changes one SYS-panel setting and returns the full panel view plus
          "message" (a plain-language result line shown in the panel).
        - Keys: start_at_login, windhawk_at_login, voice_replies (bools),
          start_mode ("passive" | "kill" | "sleep"). Anything else is refused.
        """
        import autostart as au

        ok, message = True, ""
        if key == "start_at_login":
            r = au.set_login_start(bool(value))
            self.settings["start_at_login"] = bool(value)
            ok, message = r["ok"], r["message"]
        elif key == "windhawk_at_login":
            r = au.set_windhawk_login(bool(value))
            ok, message = r["ok"], r["message"]
        elif key in ("voice", "voice_replies"):
            message = self.set_voice(bool(value))
        elif key == "hide_taskbar":
            on = bool(value)
            ok = self._save_setting("hide_taskbar", on)
            if on:
                self.taskbar.enable()
                message = "Taskbar locked away."
            else:
                self.taskbar.disable()
                message = "Taskbar is back."
        elif key == "widget":
            # value = {"name": "dock", "on": false}
            try:
                name, on = str(value.get("name")), bool(value.get("on"))
            except Exception:
                return {"ok": False, "message": "Bad widget value."}
            widgets = dict(self.settings.get("widgets") or {})
            if name not in widgets:
                return {"ok": False, "message": "Unknown widget."}
            widgets[name] = on
            ok = self._save_setting("widgets", widgets)
            message = f"{name.replace('_', ' ').title()} {'shown' if on else 'hidden'}."
        elif key == "mode_lock":
            lock = str(value or "").lower()
            if lock not in ("", "passive", "kill"):
                return {"ok": False, "message": "Unknown lock."}
            ok = self._save_setting("mode_lock", lock)
            self.state.lock = ""
            if lock:
                self.state.set_mode(lock, "lock")
            self.state.lock = lock
            self._afk_prev = None
            message = f"Locked to {lock.title()} Mode - stays on 24/7." if lock else "Mode lock off."
        elif key == "weather_city":
            # v3.0: type a city in a small Windows box -> look it up -> save.
            from apps import ask_text
            from weather import geocode

            current = str((self.settings.get("location") or {}).get("name") or "")

            def work() -> None:
                name = ask_text("Kill Mode", "Your city (for weather and the real sunrise glow):",
                                current.split(",")[0])
                if not name:
                    self.state.push_event({"type": "sys", "ok": False, "message": "Cancelled."})
                    return
                loc = geocode(name)
                if not loc:
                    self.state.push_event({"type": "sys", "ok": False,
                                           "message": f"Couldn't find '{name}' (or you're offline). Try 'City, Country'."})
                    return
                self._save_setting("location", loc)
                self.weather.set_location(loc)
                log.info("Weather city set: %s (%.3f, %.3f).", loc["name"], loc["lat"], loc["lon"])
                self.state.push_event({"type": "sys", "ok": True, "message": f"Weather city: {loc['name']}."})

            threading.Thread(target=work, name="city", daemon=True).start()
            return {"ok": True, "pending": True, "message": "Type your city in the box that opened."}
        elif key == "afk_sleep_seconds":
            try:
                secs = max(0, min(86400, int(value)))
            except Exception:
                return {"ok": False, "message": "Bad time."}
            ok = self._save_setting("afk_sleep_seconds", secs)
            message = f"AFK sleep after {secs // 60} min." if secs else "AFK sleep off."
        elif key == "start_mode":
            mode = str(value).lower()
            if mode not in MODES:
                return {"ok": False, "message": "Unknown mode."}
            ok = self._save_setting("start_mode", mode)
            message = f"Starts in {mode.title()} Mode."
        else:
            return {"ok": False, "message": "Unknown setting."}
        log.info("SYS panel: %s = %r -> %s", key, value, message)
        view = self.api_settings_get()
        view["ok"] = bool(ok)
        view["message"] = message
        if self._tray is not None:
            try:
                self._tray.update_menu()
            except Exception:
                pass
        return view

    def api_system(self, action: str) -> dict[str, Any]:
        """
        SPEC:
        - SYS panel buttons: rescan, open_config, open_log, quit, emergency_stop.
        - quit / emergency_stop answer first, then act ~1 s later so the HUD
          can show the reply before the helper (and wallpaper) go away.
        """
        if action == "rescan":
            self.rescan()
            return {"ok": True, "message": "Rescanning apps..."}
        if action == "open_config":
            _open(str(CONFIG_DIR))
            return {"ok": True, "message": "Config folder opened."}
        if action == "open_log":
            _open(str(LOG_FILE))
            return {"ok": True, "message": "Log opened."}
        if action == "open_lively":
            import autostart as au

            exe = au.lively_exe()
            if not exe:
                return {"ok": False, "message": "Lively not found."}
            try:
                # Through Explorer, so Lively doesn't inherit the helper's admin rights.
                subprocess.Popen(["explorer.exe", str(exe)], creationflags=0x08000000)
                return {"ok": True, "message": "Opening Lively."}
            except Exception as exc:
                return {"ok": False, "message": f"Couldn't open Lively: {exc}"}
        if action == "restart":
            log.info("Restart requested from the HUD.")
            threading.Timer(0.8, self.restart_self).start()
            return {"ok": True, "message": "Restarting the helper - back in a few seconds."}
        if action == "quit":
            log.info("Quit requested from the HUD.")
            threading.Timer(1.0, self.request_quit).start()
            return {"ok": True, "message": "Helper shutting down. Start it again with start_helper.bat."}
        if action == "emergency_stop":
            log.warning("EMERGENCY STOP requested from the HUD.")
            threading.Thread(target=self._emergency_then_quit, args=(1.2,), name="emergency", daemon=True).start()
            return {"ok": True, "message": "Emergency stop: turning everything off."}
        return {"ok": False, "message": "Unknown action."}

    def _emergency_then_quit(self, delay: float = 0.0) -> None:
        import autostart as au

        if delay:
            time.sleep(delay)
        try:
            au.emergency_stop()
        except Exception as exc:
            log.error("Emergency stop step failed: %s", exc)
        self.request_quit()

    def restart_self(self) -> None:
        """
        SPEC:
        - Asks the helper to stop; main() then starts a fresh copy of itself
          (same rights, picks up updated files) as the very last thing before
          the process exits - so nothing is still holding the port.
        """
        log.info("Restart: stopping this helper...")
        self.restart_pending = True
        self.request_quit()

    def request_quit(self) -> None:
        """Stop everything and let run_forever() return (tray or console)."""
        if self._stop.is_set():
            return
        self.shutdown()
        if self._tray is not None:
            try:
                self._tray.stop()
            except Exception:
                pass

    # -- hotkey callbacks ------------------------------------------------------------
    def on_tap(self) -> None:
        # A tap while "Did you mean...?" is showing accepts the first choice.
        if self._take_pending_choice(0, source="tap"):
            return
        self.state.set_mode(CYCLE[self.state.mode], "hotkey")

    def on_hold_start(self) -> None:
        if not self.settings.get("voice_enabled"):
            return                                   # voice switched off: hold does nothing
        self.state.listening = True
        self.state.push_event({"type": "listening", "on": True})
        if self.voice is not None and self.voice.ready:
            if not self.voice.start_capture():
                self.state.push_event({"type": "notice", "text": "Mic error", "detail": "Microphone didn't open - see helper.log"})
        else:
            log.info("Push-to-talk held, but voice isn't ready (%s).", self.voice.status if self.voice else "disabled")

    def on_hold_end(self) -> None:
        if not self.settings.get("voice_enabled"):
            return
        self.state.listening = False
        self.state.push_event({"type": "listening", "on": False})
        if self.voice is not None and self.voice.ready:
            self.state.push_event({"type": "voice", "stage": "thinking"})
            self.voice.stop_capture()   # -> on_heard() when Whisper is done
        else:
            note = self.voice.note if self.voice is not None else "Voice is turned off in settings.json."
            self.state.push_event({"type": "notice", "text": "Voice offline", "detail": note or "Voice is still loading."})

    # -- voice ---------------------------------------------------------------------
    def _voice_status(self) -> dict[str, Any]:
        v = self.voice
        with self._pending_lock:
            pend = self._pending if self._pending and self._pending["expires"] > time.time() else None
            options = [o.label for o in pend["options"]] if pend else []
            heard = pend["text"] if pend else ""
        return {
            "available": bool(v and v.ready),
            "status": v.status if v else "disabled",
            "note": v.note if v else "Voice is turned off in settings.json.",
            "replies": self.player.available(),
            "pending": {"text": heard, "options": options} if options else None,
        }

    def on_heard(self, text: str, seconds: float) -> None:
        """
        SPEC:
        - Called by VoiceEngine with what Whisper heard.
        - Decides: run / ask "Did you mean...?" / "Unclear." (see module docstring).
        - "Sure" = score >= voice_accept_score AND clearly ahead of the runner-up
          (6+ points), or 95+. This stops near-ties like kill/sleep mode from
          running the wrong one.
        """
        if not text:
            self.state.push_event({"type": "voice", "stage": "nothing"})
            if seconds > 0.6:
                self.player.say("unclear")
            return
        self.matcher.rebuild(self.catalog.public_view(self.settings["favourites"]))
        matches = self.matcher.match(text)
        accept = float(self.settings["voice_accept_score"])
        suggest = float(self.settings["voice_suggest_score"])
        top = matches[0] if matches else None
        second = matches[1].score if len(matches) > 1 else 0.0
        if top and top.score >= accept and (top.score >= 95 or top.score - second >= 6):
            log.info("Voice: %r -> %s (%.0f)", text, top.command.id, top.score)
            self.state.push_event({"type": "voice", "stage": "heard", "text": text,
                                   "command": top.command.label, "score": top.score})
            self._execute(top.command)
            return
        if top and top.score >= suggest:
            options = [m.command for m in matches[:3] if m.score >= suggest * 0.85]
            with self._pending_lock:
                self._pending = {"text": text, "options": options, "expires": time.time() + 12}
            log.info("Voice: %r -> unsure, asking: %s", text, [o.id for o in options])
            self.state.push_event({"type": "voice", "stage": "suggest", "text": text,
                                   "options": [o.label for o in options]})
            self.player.say("choose", fallback="unclear")
            return
        log.info("Voice: %r -> no match (best %.0f)", text, top.score if top else 0)
        self.state.push_event({"type": "voice", "stage": "unknown", "text": text})
        self.player.say("unclear")

    def _take_pending_choice(self, index: int, source: str) -> bool:
        with self._pending_lock:
            pend = self._pending
            if not pend or pend["expires"] < time.time():
                self._pending = None
                return False
            self._pending = None
        if index < 0 or index >= len(pend["options"]):
            self.state.push_event({"type": "voice", "stage": "cancelled"})
            return True
        cmd = pend["options"][index]
        self.matcher.learn(pend["text"], cmd.id)
        self.state.push_event({"type": "voice", "stage": "heard", "text": pend["text"],
                               "command": cmd.label, "score": 100, "learned": True})
        self._execute(cmd)
        return True

    def api_voice_choose(self, index: int) -> dict[str, Any]:
        ok = self._take_pending_choice(index, source="hud")
        return {"ok": ok}

    def _execute(self, cmd) -> None:
        if cmd.kind == "mode":
            if not self.state.set_mode(cmd.target, "voice") or self.state.mode == cmd.target:
                pass
        elif cmd.kind == "app":
            self.catalog.launch(cmd.target)          # SHADOW speaks when it's ONLINE / FAILED
        elif cmd.kind == "category":
            # A category with just one app (e.g. Unity -> Unity Hub): launch it.
            view = self.catalog.public_view(self.settings["favourites"])
            members = [a for a in view.get("apps", []) if a.get("category") == cmd.target]
            if len(members) == 1:
                self.catalog.launch(members[0]["id"])
                return
            if self.state.mode != "kill":
                self.state.set_mode("kill", "voice")
            self.state.push_event({"type": "open_category", "id": cmd.target})
        elif cmd.kind == "vitals":
            self.state.push_event({"type": "vitals", "show": cmd.target == "show"})
            self.player.say("open")
        elif cmd.kind == "panel":
            self.state.push_event({"type": "settings", "show": cmd.target == "show"})

    def _speak_for_event(self, evt: dict[str, Any]) -> None:
        """SHADOW's replies, driven by events (so hotkey/tray/HUD changes speak too)."""
        t = evt.get("type")
        if t == "mode" and evt.get("source") != "startup":
            self.player.say(str(evt.get("mode")))
        elif t == "launch":
            if evt.get("status") == "online":
                app = self.catalog.get(str(evt.get("id"))) or {}
                self.player.say(str(app.get("category", "open")), fallback="open")
            elif evt.get("status") == "failed":
                self.player.say("failed")
        elif t == "app_added":
            self.matcher.rebuild(self.catalog.public_view(self.settings["favourites"]))

    # -- lifecycle -----------------------------------------------------------------
    def start(self) -> bool:
        from hotkey import HotkeyListener
        from server import Api, ApiServer

        api = Api(
            state=self.api_state, apps=self.api_apps, windows=self.api_windows, weather=self.api_weather,
            set_mode=self.api_set_mode, launch=self.api_launch, focus=self.api_focus,
            add_app=self.api_add_app, allowed_origins=list(self.settings["allowed_origins"]),
            voice_choose=self.api_voice_choose,
            settings_get=self.api_settings_get, settings_set=self.api_settings_set,
            system=self.api_system, dock=self.api_dock,
        )
        self.server = ApiServer(api)
        if not self.server.start(self.settings["port"]):
            return False
        self.monitor.start()
        self.catalog.load()
        self.matcher.rebuild(self.catalog.public_view(self.settings["favourites"]))
        if self.voice is not None:
            self.voice.load_async()
        self.weather.start()
        self.hotkey = HotkeyListener(self.on_tap, self.on_hold_start, self.on_hold_end,
                                     self.settings["hotkey_tap_max_ms"])
        self.hotkey.start()
        if self.settings.get("desktop_click_backup", True):
            from deskclick import DeskClickWatcher

            self.deskclick = DeskClickWatcher(
                lambda c: self.state.push_event(dict(c, type="desk_click")))
            self.deskclick.start()
        threading.Thread(target=self._afk_loop, name="afk-sleep", daemon=True).start()
        threading.Thread(target=self._refresh_autostart_cache, name="autostart-status", daemon=True).start()
        if self.settings.get("hide_taskbar"):
            self.taskbar.enable()
        log.info("%s helper v%s running. Mode: %s.", APP_NAME, APP_VERSION, self.state.mode.upper())
        return True

    def shutdown(self) -> None:
        log.info("Shutting down.")
        self._stop.set()
        try:
            self.taskbar.disable()          # never leave the taskbar hidden behind us
        except Exception as exc:
            log.warning("Couldn't show the taskbar again: %s", exc)
        for part in (self.hotkey, self.deskclick, self.monitor, self.weather, self.server):
            try:
                if part is not None:
                    part.stop()
            except Exception:
                pass

    def rescan(self) -> None:
        def _go() -> None:
            res = self.catalog.scan()
            detail = f"{len(res['found'])} found, {len(res['added'])} new"
            if res["added"]:
                detail += ": " + ", ".join(res["added"][:6])
            self.state.push_event({"type": "notice", "text": "Apps rescanned", "detail": detail})
            # v3.0: also reported in the SYS panel (and the app list reloads).
            self.state.push_event({"type": "sys", "ok": res.get("method") != "error",
                                   "message": "Rescan done - " + detail})
            try:
                self.matcher.rebuild(self.catalog.public_view(self.settings["favourites"]))
            except Exception:
                pass
        threading.Thread(target=_go, name="rescan", daemon=True).start()

    # -- tray icon -----------------------------------------------------------------
    def _make_icon_image(self):
        from PIL import Image, ImageDraw

        size = 64
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse((4, 4, 60, 60), fill=(8, 0, 0, 255), outline=(204, 17, 17, 255), width=4)
        d.ellipse((18, 18, 46, 46), fill=(204, 17, 17, 255))
        d.ellipse((27, 27, 37, 37), fill=(8, 0, 0, 255))
        return img

    def run_forever(self, tray: bool = True) -> None:
        if tray:
            try:
                import pystray  # type: ignore

                def _mode(m: str):
                    return lambda icon, item: self.state.set_mode(m, "tray")

                def _checked(m: str):
                    return lambda item: self.state.mode == m

                def _toggle_login(icon, item) -> None:
                    r = self.api_settings_set("start_at_login", not self._login_on)
                    log.info("Tray: %s", r.get("message"))

                def _toggle_windhawk(icon, item) -> None:
                    r = self.api_settings_set("windhawk_at_login", self._wh_task != "enabled")
                    log.info("Tray: %s", r.get("message"))

                def _toggle_replies(icon, item) -> None:
                    self.api_settings_set("voice", not self.settings.get("voice_enabled"))

                def _emergency(icon, item) -> None:
                    if _confirm("Emergency stop",
                                "Turn Kill Mode off?\n\n"
                                "- it will NOT start at login (Windhawk too)\n"
                                "- the Lively wallpaper closes\n"
                                "- Windhawk stops and the normal taskbar comes back\n"
                                "  (open File Explorer windows will close)\n"
                                "- the helper quits\n\n"
                                "Bring it all back later with START_HERE.bat."):
                        threading.Thread(target=self._emergency_then_quit, name="emergency", daemon=True).start()

                settings_menu = pystray.Menu(
                    pystray.MenuItem("Start Kill Mode at login", _toggle_login,
                                     checked=lambda item: self._login_on),
                    pystray.MenuItem("Start Windhawk at login", _toggle_windhawk,
                                     checked=lambda item: self._wh_task == "enabled",
                                     enabled=lambda item: self._wh_task in ("enabled", "disabled")),
                    pystray.MenuItem("Hide taskbar", lambda i, it: self.api_settings_set(
                        "hide_taskbar", not self.settings.get("hide_taskbar")),
                                     checked=lambda item: bool(self.settings.get("hide_taskbar"))),
                    pystray.MenuItem("Voice (commands + SHADOW)", _toggle_replies,
                                     checked=lambda item: bool(self.settings.get("voice_enabled"))),
                    pystray.Menu.SEPARATOR,
                    pystray.MenuItem("Open settings.json", lambda i, it: _open(str(SETTINGS_FILE))),
                )

                menu = pystray.Menu(
                    pystray.MenuItem(f"{APP_NAME} v{APP_VERSION}", None, enabled=False),
                    pystray.Menu.SEPARATOR,
                    pystray.MenuItem("Kill Mode", _mode("kill"), checked=_checked("kill"), radio=True),
                    pystray.MenuItem("Passive Mode", _mode("passive"), checked=_checked("passive"), radio=True),
                    pystray.MenuItem("Sleep Mode", _mode("sleep"), checked=_checked("sleep"), radio=True),
                    pystray.Menu.SEPARATOR,
                    pystray.MenuItem("Settings", settings_menu),
                    pystray.MenuItem("Rescan apps", lambda i, it: self.rescan()),
                    pystray.MenuItem("Refresh weather", lambda i, it: self.weather.refresh_now()),
                    pystray.MenuItem("Reload calendar events", lambda i, it: self.weather.reload_events()),
                    pystray.MenuItem("Open config folder", lambda i, it: _open(str(CONFIG_DIR))),
                    pystray.MenuItem("Open log", lambda i, it: _open(str(LOG_FILE))),
                    pystray.Menu.SEPARATOR,
                    pystray.MenuItem("Emergency stop (turn everything off)...", _emergency),
                    pystray.MenuItem("Restart helper", lambda icon, it: threading.Thread(
                        target=self.restart_self, name="restart", daemon=True).start()),
                    pystray.MenuItem("Quit", lambda icon, it: self.request_quit()),
                )
                self._tray = pystray.Icon("killmode", self._make_icon_image(), APP_NAME, menu)
                self._tray.run()
                return
            except Exception as exc:
                log.warning("Tray icon unavailable (%s) - running without it. Close from Task Manager.", exc)
        try:
            while not self._stop.is_set():
                time.sleep(0.5)
        except KeyboardInterrupt:
            self.shutdown()


def _confirm(title: str, text: str) -> bool:
    """Yes/No box on top of everything (Windows). Elsewhere: always yes."""
    if not sys.platform.startswith("win"):
        return True
    try:
        import ctypes

        MB_YESNO, MB_ICONWARNING, MB_TOPMOST, MB_SETFOREGROUND, IDYES = 0x4, 0x30, 0x40000, 0x10000, 6
        flags = MB_YESNO | MB_ICONWARNING | MB_TOPMOST | MB_SETFOREGROUND
        return ctypes.windll.user32.MessageBoxW(None, text, title, flags) == IDYES  # type: ignore[attr-defined]
    except Exception as exc:
        log.warning("Confirm box failed (%s) - not stopping.", exc)
        return False


def _open(path: str) -> None:
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception as exc:
        log.warning("Could not open %s: %s", path, exc)


# ══════════════════════════════════════════════════════════════════════════════
# SELF-TEST
# ══════════════════════════════════════════════════════════════════════════════
def self_test() -> int:
    """
    SPEC:
    - Checks that don't need you to press anything: settings load, hotkey
      chord logic (simulated key presses), sunrise maths, origin rules, the
      API server answering on a spare port, app catalog validation.
    - Prints PASS/FAIL per check; returns the number of failures.
    """
    import json as _json
    import urllib.request

    from apps import AppCatalog
    from deskclick import ClickLogic, role_for_size
    from hotkey import SCAN_NUMPAD4, SCAN_NUMPAD7, ChordLogic
    from server import Api, ApiServer, origin_allowed
    from weather import sun_times

    failures = 0

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal failures
        print(f"  [{'PASS' if cond else 'FAIL'}] {name}{(' - ' + detail) if detail else ''}")
        if not cond:
            failures += 1

    print(f"{APP_NAME} v{APP_VERSION} self-test")
    s = load_settings()
    check("settings load", isinstance(s, dict) and s["port"] > 0, f"port {s['port']}")

    # Desktop click backup: press/release pairing + screen role
    cl = ClickLogic()
    cl.down(100, 200, 1.0)
    check("desk click: quick press+release = click", cl.up(103, 198, 1.2) == (100, 200))
    cl.down(100, 200, 1.0)
    check("desk click: drag is not a click", cl.up(160, 200, 1.2) is None)
    cl.down(100, 200, 1.0)
    check("desk click: long hold is not a click", cl.up(100, 200, 2.5) is None)
    check("desk click: release without press ignored", cl.up(100, 200, 3.0) is None)
    check("desk click: 1920x1080 is main, 1680x1050 is side",
          role_for_size(1920, 1080) == "main" and role_for_size(1680, 1050) == "side")

    # Chord logic
    got: list[str] = []
    c = ChordLogic(got.append, tap_max_ms=120)
    check("7 alone passes through", c.key_down(SCAN_NUMPAD7, False) is False)
    check("4 completes chord (swallowed)", c.key_down(SCAN_NUMPAD4, False) is True)
    check("repeat during chord swallowed", c.key_down(SCAN_NUMPAD7, True) is True)
    check("release 4 swallowed", c.key_up(SCAN_NUMPAD4) is True)
    check("release 7 passes", c.key_up(SCAN_NUMPAD7) is False)
    check("quick chord = tap", got == ["tap"], str(got))
    got.clear()
    c.key_down(SCAN_NUMPAD4, False)
    c.key_down(SCAN_NUMPAD7, False)
    time.sleep(0.25)
    c.key_up(SCAN_NUMPAD7)
    c.key_up(SCAN_NUMPAD4)
    check("held chord = hold_start + hold_end", got == ["hold_start", "hold_end"], str(got))
    got.clear()
    c.key_down(SCAN_NUMPAD7, False)
    c.key_up(SCAN_NUMPAD7)
    c.key_down(SCAN_NUMPAD4, False)
    c.key_up(SCAN_NUMPAD4)
    check("7 then 4 one after another = nothing", got == [], str(got))

    # Sunrise maths (a test location at 51.5 N (London): long June day, short December day)
    rise, sset = sun_times(1782043200, 51.5074, -0.1278)  # 2026-06-21 12:00 UTC
    ok = rise is not None and sset is not None and 14.0 < (sset - rise) / 3600 < 17.5
    check("summer day length plausible", ok, f"{((sset or 0) - (rise or 0)) / 3600:.2f} h")
    rise, sset = sun_times(1797854400, 51.5074, -0.1278)  # 2026-12-21 12:00 UTC
    ok = rise is not None and sset is not None and 7.0 < (sset - rise) / 3600 < 9.0
    check("winter day length plausible", ok, f"{((sset or 0) - (rise or 0)) / 3600:.2f} h")

    # Origin rules
    check("origin null allowed", origin_allowed("null", []))
    check("no origin allowed", origin_allowed(None, []))
    check("website blocked", not origin_allowed("https://evil.com", []))
    check("allowed_origins list works", origin_allowed("https://lively.local", ["https://lively.local"]))

    # Catalog validation (no disk write)
    cat = AppCatalog()
    v = cat._validate({"categories": [{"id": "x", "name": "X"}],
                       "apps": [{"id": "a", "name": "A", "category": "nope", "target": "a.exe"},
                                {"id": "b", "name": "B", "category": "x"}]})
    check("catalog: bad category moved, no-target app dropped, explorer + recycle bin added",
          [a["id"] for a in v["apps"]] == ["explorer", "recycle_bin", "a"] and v["apps"][2]["category"] == "x")

    # v2.8: dock editing (in memory - save() is swapped out so nothing is written)
    ed = AppCatalog()
    ed.save = lambda: None  # type: ignore[assignment]
    ed._data = ed._validate({"categories": [{"id": "games", "name": "Games", "glyph": "戦"},
                                            {"id": "files", "name": "Files", "glyph": "蔵"}],
                             "apps": [{"id": "steam", "name": "Steam", "category": "games", "target": "s.exe"}]})
    r1 = ed.edit("add", name="Music")
    r2 = ed.edit("rename", id="games", name="Play")
    r3 = ed.edit("move", id="music", dir=-1)
    r4 = ed.edit("remove", id="games")
    ids = [c["id"] for c in ed._data["categories"]]
    steam = next(a for a in ed._data["apps"] if a["id"] == "steam")
    check("dock: add / rename / move / remove; removed category's apps become unsorted",
          all(r["ok"] for r in (r1, r2, r3, r4)) and ids == ["music", "files"] and steam["category"] == "",
          f"{ids} steam={steam['category']!r}")
    r5 = ed.edit("assign", app_id="steam", category="music")
    check("dock: put an app into a category", r5["ok"] and steam["category"] == "music")
    for n in range(6):
        ed.edit("add", name=f"C{n}")
    check("dock: max 6 categories", len(ed._data["categories"]) == 6 and not ed.edit("add", name="X")["ok"])
    for c in list(ed._data["categories"]):
        ed.edit("remove", id=c["id"])
    ev = ed._validate(ed._data)
    check("dock: 0 categories allowed (clean dock) and kept on reload", ev["categories"] == [])

    # v2.8: mode lock
    hs = HelperState("passive")
    hs.lock = "kill"
    check("mode lock: other modes refused", not hs.set_mode("sleep", "test") and hs.mode == "passive")
    check("mode lock: the locked mode is allowed", hs.set_mode("kill", "test") and hs.mode == "kill")

    # Voice command matching (no microphone / model needed)
    from commands import CommandMatcher

    mt = CommandMatcher()
    mt.rebuild({"categories": [{"id": "launchers", "name": "Games"}, {"id": "comms", "name": "Comms"}],
                "apps": [{"id": "steam", "name": "Steam", "category": "launchers"},
                         {"id": "discord", "name": "Discord", "category": "comms"},
                         {"id": "proton_vpn", "name": "Proton VPN", "category": "vpn"}]})
    check("voice: 'open stem' -> Steam", mt.match("Open stem.")[0].command.id == "app:steam")
    check("voice: 'pro tone vpn' -> Proton VPN", mt.match("launch pro tone VPN")[0].command.id == "app:proton_vpn")
    check("voice: 'activate kill mood' -> Kill Mode", mt.match("Activate kill mood")[0].command.id == "mode:kill")
    check("voice: 'open the game launchers' -> category", mt.match("open the game launchers")[0].command.id == "cat:launchers")
    check("voice: 'thank you' matches nothing well", mt.match("thank you")[0].score < 55)
    check("voice: 'open settings' -> SYS panel", mt.match("open settings")[0].command.id == "panel:show")
    check("voice: 'open steam' still -> Steam", mt.match("open steam")[0].command.id == "app:steam")
    check("voice: 'open games' -> Games category", mt.match("open games")[0].command.id == "cat:launchers")
    check("voice: old name 'open game launchers' still works",
          mt.match("open game launchers")[0].command.id == "cat:launchers")
    check("origin: Lively virtual host (*.localhost / *.example) allowed",
          origin_allowed("https://lively.localhost", []) and origin_allowed("https://appassets.example", []))
    check("origin: look-alike website still blocked", not origin_allowed("https://evil.example.com", []))

    # Autostart failsafe decision
    from autostart import autostart_blocked

    check("autostart: on, no switch file -> starts", autostart_blocked(True, False)[0] is False)
    check("autostart: AUTOSTART_OFF.txt -> blocked", autostart_blocked(True, True)[0] is True)
    check("autostart: setting off -> blocked", autostart_blocked(False, False)[0] is True)

    # API server on a spare port
    hs = HelperState("passive")
    api = Api(state=lambda since: {"ok": True, "mode": hs.mode}, apps=lambda: {}, windows=lambda: [],
              weather=lambda: {}, set_mode=lambda m: {"ok": hs.set_mode(m, "test"), "mode": hs.mode},
              launch=lambda i: {"ok": False}, focus=lambda h: {"ok": False},
              add_app=lambda c: {"ok": False}, allowed_origins=[],
              settings_get=lambda: {"ok": True, "start_at_login": True},
              system=lambda a: {"ok": a == "rescan"})
    srv = ApiServer(api)
    if srv.start(0):
        base = f"http://127.0.0.1:{srv.port}"
        try:
            with urllib.request.urlopen(base + "/ping", timeout=3) as r:
                check("API /ping", _json.loads(r.read())["ok"] is True)
            with urllib.request.urlopen(base + "/settings", timeout=3) as r:
                check("API /settings", _json.loads(r.read())["start_at_login"] is True)
            req = urllib.request.Request(base + "/system", data=b'{"action":"rescan"}', method="POST",
                                         headers={"Content-Type": "application/json", "X-KillMode": "1"})
            with urllib.request.urlopen(req, timeout=3) as r:
                check("API POST /system", _json.loads(r.read())["ok"] is True)
            req = urllib.request.Request(base + "/mode", data=b'{"mode":"kill"}', method="POST",
                                         headers={"Content-Type": "application/json", "X-KillMode": "1"})
            with urllib.request.urlopen(req, timeout=3) as r:
                check("API POST /mode", _json.loads(r.read())["mode"] == "kill")
            req = urllib.request.Request(base + "/mode", data=b'{"mode":"sleep"}', method="POST",
                                         headers={"Content-Type": "application/json", "Origin": "https://evil.com",
                                                  "X-KillMode": "1"})
            try:
                urllib.request.urlopen(req, timeout=3)
                check("API blocks website origin", False)
            except urllib.error.HTTPError as e:  # type: ignore[attr-defined]
                check("API blocks website origin", e.code == 403)
        finally:
            srv.stop()
    else:
        check("API server start", False)

    print(f"\n{'ALL PASSED' if failures == 0 else str(failures) + ' FAILED'}")
    return failures


# ══════════════════════════════════════════════════════════════════════════════
# ENTRY POINT
# ══════════════════════════════════════════════════════════════════════════════
def main() -> int:
    parser = argparse.ArgumentParser(description=f"{APP_NAME} helper")
    parser.add_argument("--no-tray", action="store_true", help="Run without the tray icon (console mode).")
    parser.add_argument("--verbose", action="store_true", help="More detail in the log.")
    parser.add_argument("--test", action="store_true", help="Run the self-test and exit.")
    parser.add_argument("--scan", action="store_true", help="Rescan apps, print the result and exit.")
    parser.add_argument("--autostart", action="store_true",
                        help="Used by the login task: quit at once if start-at-login is turned off.")
    parser.add_argument("--autostart-on", action="store_true", help="Turn start-at-login on and exit.")
    parser.add_argument("--autostart-off", action="store_true", help="Turn start-at-login off and exit.")
    parser.add_argument("--autostart-status", action="store_true", help="Print the autostart status and exit.")
    args = parser.parse_args()

    ensure_folders()
    setup_logging(verbose=args.verbose)

    if args.test:
        return 1 if self_test() else 0

    if args.scan:
        from apps import AppCatalog

        cat = AppCatalog()
        cat.load()
        res = cat.scan()
        print(f"Scan method: {res['method']}\nFound: {', '.join(res['found']) or 'nothing'}\nNew: {', '.join(res['added']) or 'none'}")
        return 0

    if args.autostart_on or args.autostart_off:
        import autostart as au

        r = au.set_login_start(bool(args.autostart_on))
        print(r["message"])
        return 0 if r["ok"] else 1

    if args.autostart_status:
        import autostart as au

        print("\n".join(au.status_lines()))
        return 0

    if args.autostart:
        import autostart as au

        blocked, why = au.check_autostart()
        if blocked:
            log.info("Login start skipped: %s. Turn it back on from the HUD (SYS button), "
                     "the tray menu, or START_HERE.bat.", why)
            return 0

    helper = KillModeHelper()
    if not helper.start():
        return 2
    helper.run_forever(tray=not args.no_tray)
    log.info("Helper stopped.")
    if helper.restart_pending:
        spawn_fresh_helper()
    return 0


def spawn_fresh_helper() -> None:
    """Start a new copy of the helper (no console, no --autostart) - used by Restart."""
    exe = sys.executable
    pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")
    if os.path.exists(pyw):
        exe = pyw
    script = os.path.abspath(__file__)
    time.sleep(0.5)
    try:
        flags = (0x00000008 | 0x00000200) if sys.platform.startswith("win") else 0  # DETACHED | NEW_GROUP
        subprocess.Popen([exe, script], cwd=os.path.dirname(os.path.dirname(script)), creationflags=flags,
                         close_fds=True, start_new_session=not sys.platform.startswith("win"),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log.info("Restart: new helper started.")
    except Exception as exc:
        log.error("Restart failed to start a new helper: %s - run start_helper.bat", exc)


if __name__ == "__main__":
    code = main()
    # Make sure no leftover background thread keeps a hidden pythonw alive.
    # os._exit skips Python's normal clean-up, so flush printed text first
    # (v1.3.1 fix: the self-test's "ALL PASSED" line was being lost).
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None:
                stream.flush()
        except Exception:
            pass
    logging.shutdown()
    os._exit(code)
