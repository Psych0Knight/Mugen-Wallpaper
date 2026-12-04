r"""
km_config.py — Kill Mode Desktop: paths, logging and settings
==============================================================

WHAT THIS FILE DOES (plain language)
    Every other helper file imports this one. It knows where the project
    lives on disk, sets up the log file, and loads / saves the JSON settings
    files in the config folder. If a settings file is missing or broken, it
    writes a fresh default one instead of crashing.

FOLDER LAYOUT (relative to the project root, e.g. D:\KillMode\)
    helper\         the Python helper (this file lives here)
    config\         settings.json, apps.json, events.json (created on first run)
    logs\           helper.log (rotates at ~2 MB, keeps 3 old copies)
    wallpaper\      the Lively wallpaper (HTML / JS)
    theme\          theme pack (cursors, sounds, images, Windhawk, Opera GX, Steam, Discord)
    runtime\        portable Python (created by setup\1_get_runtime)
    apps\           portable tools (Windhawk portable goes in apps\Windhawk)
    setup\          one-time setup scripts (run again after reinstalling Windows)

VERSION HISTORY
    v1.0  2026-12-01  Initial build.
    v1.2  2026-12-01  Voice settings (stage 4). Version 1.2.0.
    v1.1  2026-12-01  Portable layout: theme\, runtime\ (portable Python) and
                      apps\ (portable tools) folders. Version 1.1.0.
    v2.8  2026-12-03  "widgets" (show/hide each on-screen piece) and "mode_lock"
                      ("" / "passive" / "kill": keep that mode 24/7).
    v2.7  2026-12-03  "afk_sleep_seconds" (600): after 10 min with no keyboard/mouse
                      input the wallpaper goes into a temporary Sleep and wakes back
                      to the previous mode on the next input. Replaces the dim
                      idle "trance" (no longer used).
    v2.5  2026-12-02  "desktop_click_backup" (on): the helper also delivers desktop
                      clicks to the wallpaper when Lively drops them.
    v2.0  2026-12-02  hide_taskbar default false (auto-hide instead) + one-time
                      "_taskbar_auto_v20" switch-back.
    v1.9  2026-12-02  "hide_taskbar" setting (taskbar lock).
    v1.7  2026-12-01  One-time voice pause (voice_enabled/voice_replies -> false,
                      marked by "_voice_paused_v17").
    v1.3  2026-12-01  Autostart failsafe: "start_at_login" setting and the
                      AUTOSTART_OFF.txt switch file. JSON files saved by
                      PowerShell (with a BOM) now load instead of being
                      treated as broken. Version 1.3.0.
"""

from __future__ import annotations

import copy
import json
import logging
import logging.handlers
import os
import tempfile
import threading
from pathlib import Path
from typing import Any

# ── Paths ───────────────────────────────────────────────────────────────────
# The project root is the folder ABOVE helper\. Resolved from this file's own
# location, so the whole project folder can be moved anywhere (fully portable).
HELPER_DIR: Path = Path(__file__).resolve().parent
PROJECT_ROOT: Path = HELPER_DIR.parent
CONFIG_DIR: Path = PROJECT_ROOT / "config"
LOGS_DIR: Path = PROJECT_ROOT / "logs"
WALLPAPER_DIR: Path = PROJECT_ROOT / "wallpaper"
THEME_DIR: Path = PROJECT_ROOT / "theme"
RUNTIME_DIR: Path = PROJECT_ROOT / "runtime"        # portable Python lives here
PORTABLE_APPS_DIR: Path = PROJECT_ROOT / "apps"     # portable Windhawk etc.

SETTINGS_FILE: Path = CONFIG_DIR / "settings.json"
APPS_FILE: Path = CONFIG_DIR / "apps.json"
EVENTS_FILE: Path = CONFIG_DIR / "events.json"
LOG_FILE: Path = LOGS_DIR / "helper.log"
# Failsafe switch: while this file exists, the helper refuses to start at
# login (manual starts still work). Made by STOP_KILLMODE.bat and by
# "Emergency stop" / "Start at login: OFF". Delete it to undo.
AUTOSTART_FLAG_FILE: Path = PROJECT_ROOT / "AUTOSTART_OFF.txt"

APP_NAME = "Kill Mode Desktop"
APP_VERSION = "3.0.0"

# ── Default settings ────────────────────────────────────────────────────────
# Written to config\settings.json on first run. Edit that file (not this one)
# to change anything; restart the helper afterwards.
DEFAULT_SETTINGS: dict[str, Any] = {
    "_comment": "Kill Mode Desktop settings. Restart the helper after editing.",
    # Local HTTP port the wallpaper talks to. Must match the wallpaper's
    # "Helper port" setting in Lively (default 47474).
    "port": 47474,
    # Location for weather + real sunrise/sunset (the "dawn" effect).
    # Empty = weather off. Set it from SYS -> SYSTEM -> WEATHER CITY (type a
    # city name) or fill in name/lat/lon/timezone here by hand.
    "location": {
        "name": "",
        "lat": None,
        "lon": None,
        "timezone": "auto",
    },
    "weather_refresh_minutes": 15,
    # (old) idle "trance" - replaced by afk_sleep_seconds in v2.7, kept for
    # compatibility but no longer used.
    "idle_trance_seconds": 300,
    # Seconds with no keyboard or mouse input before the wallpaper goes into a
    # temporary Sleep. The next key press or mouse move puts it back in the mode
    # it was in. 0 = never.
    "afk_sleep_seconds": 600,
    # v2.8: which on-screen pieces are shown (SYS -> WIDGETS). false = hidden.
    "widgets": {
        "readout": True, "clock": True, "active": True, "dock": True,
        "favourites": True, "modes": True, "side_glyph": True, "side_clock": True,
        "particles": True, "scanlines": True,
    },
    # v2.8: "" = normal. "passive" or "kill" = stay in that mode 24/7 (the
    # hotkey, mode buttons and AFK sleep can't change it).
    "mode_lock": "",
    # Start automatically when you sign in to Windows (the \KillMode\Helper
    # task). false = the task still fires but the helper quits straight away.
    # Change it from the HUD (SYS button) or the tray menu.
    "start_at_login": True,
    # Lock the Windows taskbar away (hidden on every screen, can't pop up).
    # Off = normal auto-hide (themed by Windhawk, tray reachable at the bottom
    # edge). Toggle: the TASKBAR button next to the mode switch, or SYS.
    "hide_taskbar": False,
    # Backup route for clicks on the wallpaper: the helper watches left-clicks on
    # the desktop and passes them to the wallpaper too, for when Lively stops
    # passing clicks on. The wallpaper skips any click Lively already delivered.
    "desktop_click_backup": True,
    # Mode the desktop starts in when the helper launches.
    "start_mode": "passive",
    # App ids shown in the Passive-mode favourites strip (max 6, in order).
    "favourites": ["opera_gx", "explorer", "steam", "discord", "brave"],
    # Numpad 7+4 chord: released faster than this = tap (cycle modes);
    # held longer = push-to-talk.
    "hotkey_tap_max_ms": 350,
    # Extra page origins allowed to send commands (launch / mode). The
    # wallpaper normally has origin "null" (a local file), which is always
    # allowed. Only add something here if helper.log says an origin was
    # blocked AND you know it is Lively.
    "allowed_origins": [],
    # Seconds to watch for a launched app's process before calling it failed.
    "launch_verify_seconds": 25,
    # ── Voice (stage 4) ──
    # Push-to-talk speech commands. Needs setup\4_get_voice.bat once.
    "voice_enabled": True,
    # Whisper model in runtime\models\: "small.en" (accurate) or "base.en" (faster).
    "voice_model": "small.en",
    "voice_cpu_threads": 4,
    # Microphone: null = Windows default, or a device name / number.
    "voice_input_device": None,
    # Match scores 0-100: at/above "accept" the command runs; between the two
    # the HUD asks "Did you mean...?"; below "suggest" SHADOW says "Unclear."
    "voice_accept_score": 82,
    "voice_suggest_score": 55,
    # SHADOW's spoken replies (theme\voice\, made by tools\render_shadow_lines.py).
    "voice_replies": True,
}

DEFAULT_EVENTS: dict[str, Any] = {
    "_comment": (
        "Calendar events shown on the HUD. 'date' is YYYY-MM-DD for a one-off "
        "event, or MM-DD for one that repeats every year. Keep titles short."
    ),
    "events": [
        {"date": "12-25", "title": "Christmas"},
        {"date": "01-01", "title": "New Year"},
    ],
}

_file_lock = threading.Lock()


# ══════════════════════════════════════════════════════════════════════════════
# LOGGING
# ══════════════════════════════════════════════════════════════════════════════
def setup_logging(verbose: bool = False) -> logging.Logger:
    """
    SPEC:
    - Creates logs\\ if missing and attaches a rotating file handler
      (2 MB x 3 backups) plus a console handler.
    - Output: the "killmode" logger. Safe to call more than once (handlers
      are only added the first time).
    - Never raises: if the log file can't be opened, console logging only.
    """
    logger = logging.getLogger("killmode")
    if getattr(logger, "_km_configured", False):
        return logger
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    console = logging.StreamHandler()
    console.setFormatter(fmt)
    logger.addHandler(console)

    try:
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        fh = logging.handlers.RotatingFileHandler(
            LOG_FILE, maxBytes=2_000_000, backupCount=3, encoding="utf-8"
        )
        fh.setFormatter(fmt)
        logger.addHandler(fh)
    except Exception as exc:  # pragma: no cover - disk problems
        logger.warning("Could not open log file %s: %s", LOG_FILE, exc)

    logger._km_configured = True  # type: ignore[attr-defined]
    return logger


def get_logger(name: str) -> logging.Logger:
    """Child logger, e.g. get_logger('apps') -> 'killmode.apps'."""
    return logging.getLogger(f"killmode.{name}")


# ══════════════════════════════════════════════════════════════════════════════
# JSON FILES
# ══════════════════════════════════════════════════════════════════════════════
def write_json_atomic(path: Path, data: Any) -> bool:
    """
    SPEC:
    - Writes JSON to a temp file in the same folder, then renames it over the
      target, so a crash mid-write can never leave a half-written file.
    - Output: True on success, False on any error (logged). Never raises.
    """
    log = get_logger("config")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with _file_lock:
            fd, tmp = tempfile.mkstemp(prefix=path.stem + "_", suffix=".tmp", dir=str(path.parent))
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(data, fh, indent=2, ensure_ascii=False)
                os.replace(tmp, path)
            finally:
                if os.path.exists(tmp):
                    try:
                        os.remove(tmp)
                    except OSError:
                        pass
        return True
    except Exception as exc:
        log.error("Could not write %s: %s", path, exc)
        return False


def read_json(path: Path, default: Any) -> Any:
    """
    SPEC:
    - Reads a JSON file. Missing file -> writes `default` there and returns a
      copy of it. Broken JSON -> renames the bad file to *.broken (so nothing
      is lost), writes `default`, returns a copy of it.
    - Never raises.
    """
    log = get_logger("config")
    try:
        if not path.exists():
            write_json_atomic(path, default)
            return copy.deepcopy(default)
        # utf-8-sig: also reads files saved by Windows PowerShell 5, which
        # adds an invisible "BOM" mark at the start that plain utf-8 rejects.
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except json.JSONDecodeError as exc:
        log.error("%s is not valid JSON (%s) - saving it as .broken and using defaults.", path.name, exc)
        try:
            os.replace(path, path.with_suffix(path.suffix + ".broken"))
        except OSError:
            pass
        write_json_atomic(path, default)
        return copy.deepcopy(default)
    except Exception as exc:
        log.error("Could not read %s: %s", path, exc)
        return copy.deepcopy(default)


def _merge_defaults(loaded: dict, defaults: dict) -> tuple[dict, bool]:
    """Fill in any keys missing from `loaded` (one level deep for dicts).
    Returns (merged, changed)."""
    changed = False
    out = dict(loaded)
    for key, val in defaults.items():
        if key not in out:
            out[key] = copy.deepcopy(val)
            changed = True
        elif isinstance(val, dict) and isinstance(out[key], dict):
            for sub_k, sub_v in val.items():
                if sub_k not in out[key]:
                    out[key][sub_k] = copy.deepcopy(sub_v)
                    changed = True
    return out, changed


def load_settings() -> dict[str, Any]:
    """
    SPEC:
    - Loads config\\settings.json, adds any new default keys (and saves them
      back so the file documents every option), validates types.
    - Output: a settings dict that always has every DEFAULT_SETTINGS key.
    """
    raw = read_json(SETTINGS_FILE, DEFAULT_SETTINGS)
    if not isinstance(raw, dict):
        raw = copy.deepcopy(DEFAULT_SETTINGS)
    merged, changed = _merge_defaults(raw, DEFAULT_SETTINGS)

    # v1.7 (feedback): voice paused for now. One-time switch-off of commands and
    # SHADOW; turn it back on from the HUD (SYS -> VOICE) whenever you like.
    # v2.0 (feedback): taskbar back to auto-hide instead of locked away.
    if not merged.get("_taskbar_auto_v20"):
        merged["hide_taskbar"] = False
        merged["_taskbar_auto_v20"] = True
        changed = True

    if not merged.get("_voice_paused_v17"):
        merged["voice_enabled"] = False
        merged["voice_replies"] = False
        merged["_voice_paused_v17"] = True
        changed = True

    # Light validation - fall back to the default for anything nonsensical.
    def _int(key: str, lo: int, hi: int) -> None:
        nonlocal changed
        try:
            v = int(merged[key])
            if not lo <= v <= hi:
                raise ValueError
            merged[key] = v
        except Exception:
            merged[key] = DEFAULT_SETTINGS[key]
            changed = True

    _int("port", 1024, 65535)
    _int("weather_refresh_minutes", 5, 240)
    _int("idle_trance_seconds", 30, 7200)
    _int("afk_sleep_seconds", 0, 86400)
    w_in = merged.get("widgets") if isinstance(merged.get("widgets"), dict) else {}
    merged["widgets"] = {k: bool(w_in.get(k, dv)) for k, dv in DEFAULT_SETTINGS["widgets"].items()}
    if merged.get("mode_lock") not in ("", "passive", "kill"):
        merged["mode_lock"] = ""
        changed = True
    _int("hotkey_tap_max_ms", 150, 1000)
    _int("launch_verify_seconds", 5, 120)
    _int("voice_cpu_threads", 1, 32)
    _int("voice_accept_score", 50, 100)
    _int("voice_suggest_score", 20, 95)
    if merged.get("voice_model") not in ("tiny.en", "base.en", "small.en", "medium.en"):
        merged["voice_model"] = "small.en"
        changed = True
    if merged.get("start_mode") not in ("passive", "kill", "sleep"):
        merged["start_mode"] = "passive"
        changed = True
    if not isinstance(merged.get("favourites"), list):
        merged["favourites"] = list(DEFAULT_SETTINGS["favourites"])
        changed = True
    for key in ("start_at_login", "voice_enabled", "voice_replies", "hide_taskbar"):
        if not isinstance(merged.get(key), bool):
            merged[key] = bool(DEFAULT_SETTINGS[key])
            changed = True
    if not isinstance(merged.get("allowed_origins"), list):
        merged["allowed_origins"] = []
        changed = True

    if changed:
        write_json_atomic(SETTINGS_FILE, merged)
    return merged


def load_events() -> list[dict[str, str]]:
    """
    SPEC:
    - Loads config\\events.json -> list of {"date", "title"} with valid dates
      (YYYY-MM-DD or MM-DD). Bad entries are skipped and logged.
    """
    log = get_logger("config")
    raw = read_json(EVENTS_FILE, DEFAULT_EVENTS)
    items = raw.get("events", []) if isinstance(raw, dict) else []
    out: list[dict[str, str]] = []
    for item in items if isinstance(items, list) else []:
        try:
            date = str(item.get("date", "")).strip()
            title = str(item.get("title", "")).strip()[:60]
            parts = date.split("-")
            if title and (
                (len(parts) == 3 and len(parts[0]) == 4 and 1 <= int(parts[1]) <= 12 and 1 <= int(parts[2]) <= 31)
                or (len(parts) == 2 and 1 <= int(parts[0]) <= 12 and 1 <= int(parts[1]) <= 31)
            ):
                out.append({"date": date, "title": title})
            else:
                log.warning("Skipping calendar event with a bad date/title: %r", item)
        except Exception:
            log.warning("Skipping unreadable calendar event: %r", item)
    return out


def ensure_folders() -> None:
    """Create config\\ and logs\\ if they don't exist yet."""
    for folder in (CONFIG_DIR, LOGS_DIR):
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
