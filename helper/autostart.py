r"""
autostart.py — Kill Mode Desktop: start-at-login switches and the emergency stop
=================================================================================

WHAT THIS FILE DOES (plain language)
    Kill Mode starts at login through Windows Task Scheduler (made by
    setup\2_install_tasks.bat). This file is the "off switch" side of that:

      - Start at login ON / OFF
          OFF does three things, so it works even if one of them can't:
            1. settings.json  "start_at_login": false
            2. creates D:\KillMode\AUTOSTART_OFF.txt  (a plain file - the
               helper checks for it before anything else at login)
            3. disables the \KillMode\Helper task (needs admin - the helper
               normally has admin because the task starts it that way)
          ON undoes all three.
      - Windhawk at login ON / OFF  (enables / disables \KillMode\Windhawk)
      - Emergency stop: start-at-login OFF for the helper AND Windhawk,
        closes the Lively wallpaper on every screen, stops Windhawk and
        restarts Explorer so the normal taskbar comes back. Then the helper
        quits. To bring everything back: START_HERE.bat.

    The same switch without the helper running: STOP_KILLMODE.bat in the
    KillMode folder (works even if the helper or Python is broken).

TASK NAMES
    \KillMode\Helper     at login, runs the helper with --autostart
    \KillMode\HelperNow  no trigger - used by start_helper.bat to start the
                         helper with admin rights without a UAC prompt
    \KillMode\Windhawk   at login, portable Windhawk (only if apps\Windhawk exists)

VERSION HISTORY
    v1.0  2026-12-01  Initial build (v1.3 of the project).
    v1.1  2026-12-01  Finds Lively wherever it's installed (D:\Lively Wallpaper,
                      registry install record, running process, "lively_path").
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Optional

from km_config import (
    AUTOSTART_FLAG_FILE, SETTINGS_FILE, get_logger, load_settings, write_json_atomic,
)

log = get_logger("autostart")

TASK_LOGIN = r"\KillMode\Helper"
TASK_NOW = r"\KillMode\HelperNow"
TASK_WINDHAWK = r"\KillMode\Windhawk"

IS_WINDOWS = sys.platform.startswith("win")
_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0   # CREATE_NO_WINDOW - no console flash

FLAG_TEXT = (
    "Kill Mode autostart is OFF.\r\n"
    "\r\n"
    "While this file exists, Kill Mode will NOT start when you sign in to Windows.\r\n"
    "Starting it by hand (start_helper.bat) still works.\r\n"
    "\r\n"
    "To turn autostart back on, do any ONE of these:\r\n"
    "  - HUD: SYS button -> START AT LOGIN -> ON\r\n"
    "  - run START_HERE.bat and answer Y when it asks\r\n"
    "  - delete this file and run setup\\2_install_tasks.bat\r\n"
)


# ══════════════════════════════════════════════════════════════════════════════
# SMALL HELPERS
# ══════════════════════════════════════════════════════════════════════════════
def is_admin() -> bool:
    """True if this process has administrator rights (always False off Windows)."""
    if not IS_WINDOWS:
        return False
    try:
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())  # type: ignore[attr-defined]
    except Exception:
        return False


def _run(cmd: list[str], timeout: float = 15.0) -> tuple[int, str]:
    """
    SPEC:
    - Runs a command with no console window. Returns (exit code, output text).
    - Never raises: a missing program or timeout returns (-1, reason).
    """
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                             creationflags=_NO_WINDOW, errors="replace")
        return res.returncode, (res.stdout or "") + (res.stderr or "")
    except Exception as exc:
        return -1, str(exc)


# ══════════════════════════════════════════════════════════════════════════════
# THE DECISION (pure - used by the self-test)
# ══════════════════════════════════════════════════════════════════════════════
def autostart_blocked(start_at_login: bool, flag_exists: bool) -> tuple[bool, str]:
    """
    SPEC:
    - Decides whether a login start (--autostart) should quit straight away.
    - Blocked if the AUTOSTART_OFF.txt file exists OR the setting is false.
      The file wins on purpose: it can be made without Python (STOP_KILLMODE.bat)
      and survives a broken settings.json.
    - Output: (blocked, reason text for the log).
    """
    if flag_exists:
        return True, f"{AUTOSTART_FLAG_FILE.name} exists"
    if not start_at_login:
        return True, 'settings.json has "start_at_login": false'
    return False, ""


def check_autostart() -> tuple[bool, str]:
    """autostart_blocked() with the real setting and file."""
    try:
        s = load_settings()
        on = bool(s.get("start_at_login", True))
    except Exception:
        on = True
    return autostart_blocked(on, AUTOSTART_FLAG_FILE.exists())


# ══════════════════════════════════════════════════════════════════════════════
# SCHEDULED TASKS
# ══════════════════════════════════════════════════════════════════════════════
def task_state(name: str) -> str:
    """
    SPEC:
    - Returns "enabled", "disabled", "missing" or "unknown" for a task.
    - Reads the task's XML (<Enabled>false</Enabled>) rather than the status
      column, so it works whatever language Windows is set to.
    - "unknown" = Windows wouldn't say (usually: no admin rights to read it).
    """
    if not IS_WINDOWS:
        return "unknown"
    code, out = _run(["schtasks", "/Query", "/TN", name, "/XML"])
    if code != 0:
        low = out.lower()
        if "cannot find" in low or "does not exist" in low or "the system cannot find" in low:
            return "missing"
        if "access is denied" in low:
            return "unknown"
        # Other languages: if the folder has no such task, schtasks still fails.
        return "missing" if code == 1 else "unknown"
    m = re.search(r"<Settings>.*?<Enabled>\s*(true|false)\s*</Enabled>", out, re.S | re.I)
    if m and m.group(1).lower() == "false":
        return "disabled"
    return "enabled"


def set_task_enabled(name: str, on: bool) -> tuple[bool, str]:
    """
    SPEC:
    - Enables or disables a task. Returns (ok, short message).
    - Missing task -> (False, "task not installed").
    - Usually needs admin rights; the message says so when that's the cause.
    """
    if not IS_WINDOWS:
        return False, "not Windows"
    state = task_state(name)
    if state == "missing":
        return False, "task not installed"
    if (state == "enabled" and on) or (state == "disabled" and not on):
        return True, "already " + state
    code, out = _run(["schtasks", "/Change", "/TN", name, "/ENABLE" if on else "/DISABLE"])
    if code == 0:
        log.info("Task %s %s.", name, "enabled" if on else "disabled")
        return True, "enabled" if on else "disabled"
    if "access is denied" in out.lower() or not is_admin():
        return False, "needs admin rights"
    log.warning("schtasks /Change %s failed: %s", name, out.strip()[:200])
    return False, "schtasks failed"


# ══════════════════════════════════════════════════════════════════════════════
# START AT LOGIN
# ══════════════════════════════════════════════════════════════════════════════
def _write_setting(key: str, value: Any) -> bool:
    s = load_settings()
    s[key] = value
    return write_json_atomic(SETTINGS_FILE, s)


def set_login_start(on: bool) -> dict[str, Any]:
    """
    SPEC:
    - Turns "start the helper at login" on or off (see module docstring).
    - Output: {"ok", "on", "flag", "task", "message"} - "message" is a short
      plain-language line for the HUD / console.
    - ON with a task that can't be re-enabled (no admin): setting and file are
      fixed, and the message says to run START_HERE.bat to finish the job.
    """
    setting_ok = _write_setting("start_at_login", bool(on))
    try:
        if on:
            if AUTOSTART_FLAG_FILE.exists():
                AUTOSTART_FLAG_FILE.unlink()
        else:
            AUTOSTART_FLAG_FILE.write_text(FLAG_TEXT, encoding="utf-8")
    except Exception as exc:
        log.warning("Could not %s %s: %s", "remove" if on else "create", AUTOSTART_FLAG_FILE.name, exc)
    task_ok, task_msg = set_task_enabled(TASK_LOGIN, on)
    flag = AUTOSTART_FLAG_FILE.exists()

    if on:
        if task_ok:
            message = "Kill Mode will start at login."
        elif task_msg == "task not installed":
            message = "Setting saved, but the login task isn't installed - run START_HERE.bat."
        else:
            message = f"Setting saved, but the login task is still off ({task_msg}) - run START_HERE.bat."
    else:
        message = "Kill Mode will NOT start at login." + ("" if task_ok or task_msg == "task not installed"
                                                          else " (The task itself is still on, but the helper will quit at login.)")
    log.info("Start at login -> %s. %s", "ON" if on else "OFF", message)
    return {"ok": setting_ok and (task_ok or not on or task_msg == "task not installed"),
            "on": bool(on), "flag": flag, "task": task_state(TASK_LOGIN), "message": message}


def set_windhawk_login(on: bool) -> dict[str, Any]:
    """Enable / disable the \\KillMode\\Windhawk task. Output: {"ok", "task", "message"}."""
    ok, msg = set_task_enabled(TASK_WINDHAWK, on)
    if ok:
        message = "Windhawk will start at login." if on else "Windhawk will NOT start at login."
    elif msg == "task not installed":
        message = "Windhawk's login task isn't installed (no apps\\Windhawk yet)."
    else:
        message = f"Couldn't change Windhawk's login task ({msg})."
    return {"ok": ok, "task": task_state(TASK_WINDHAWK), "message": message}


# ══════════════════════════════════════════════════════════════════════════════
# LIVELY + WINDHAWK + EXPLORER
# ══════════════════════════════════════════════════════════════════════════════
def _lively_from_registry() -> Optional[Path]:
    """Lively's own install record (works wherever you installed it, e.g. D:)."""
    try:
        import winreg
    except Exception:
        return None
    roots = [
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for hive, path in roots:
        try:
            with winreg.OpenKey(hive, path) as base:
                for i in range(winreg.QueryInfoKey(base)[0]):
                    try:
                        with winreg.OpenKey(base, winreg.EnumKey(base, i)) as k:
                            name = str(winreg.QueryValueEx(k, "DisplayName")[0])
                            if "lively wallpaper" not in name.lower():
                                continue
                            for value in ("InstallLocation", "DisplayIcon"):
                                try:
                                    v = str(winreg.QueryValueEx(k, value)[0]).strip().strip('"')
                                except OSError:
                                    continue
                                v = v.split(",")[0]
                                cand = Path(v) if v.lower().endswith(".exe") else Path(v) / "Lively.exe"
                                if cand.name.lower() == "lively.exe" and cand.exists():
                                    return cand
                    except OSError:
                        continue
        except OSError:
            continue
    return None


def _lively_from_process() -> Optional[Path]:
    """If Lively is running, take the path straight from the process."""
    try:
        import psutil

        for p in psutil.process_iter(["name", "exe"]):
            if (p.info.get("name") or "").lower() == "lively.exe" and p.info.get("exe"):
                return Path(p.info["exe"])
    except Exception:
        pass
    return None


def lively_exe() -> Optional[Path]:
    r"""
    SPEC:
    - Finds the installer version of Lively (the Microsoft Store version has
      no command line). None if not found.
    - Order: settings "lively_path" (if you ever need to force it), the usual
      install folders, D:\Lively Wallpaper, Lively's install record in the
      registry, then a running Lively process.
    """
    if not IS_WINDOWS:
        return None
    cands: list[Path] = []
    try:
        forced = str(load_settings().get("lively_path") or "").strip()
        if forced:
            cands.append(Path(forced))
    except Exception:
        pass
    for env, sub in (("LOCALAPPDATA", r"Programs\Lively Wallpaper\Lively.exe"),
                     ("ProgramFiles", r"Lively Wallpaper\Lively.exe"),
                     ("ProgramFiles(x86)", r"Lively Wallpaper\Lively.exe")):
        base = os.environ.get(env)
        if base:
            cands.append(Path(base) / sub)
    cands.append(Path(r"D:\Lively Wallpaper\Lively.exe"))
    for c in cands:
        if c.exists():
            return c
    return _lively_from_registry() or _lively_from_process()


def close_lively_wallpapers() -> tuple[bool, str]:
    """Closes the Lively wallpaper on every screen (Lively keeps running, desktop goes plain)."""
    exe = lively_exe()
    if exe is None:
        return False, "Lively (installer version) not found"
    code, out = _run([str(exe), "closewp", "--monitor", "-1"], timeout=20)
    if code in (0, None):
        return True, "wallpapers closed"
    log.warning("Lively closewp returned %s: %s", code, out.strip()[:200])
    return True, "close sent"   # Lively's CLI doesn't always return 0 even when it worked


def _process_running(image: str) -> bool:
    if not IS_WINDOWS:
        return False
    code, out = _run(["tasklist", "/FI", f"IMAGENAME eq {image}", "/FO", "CSV", "/NH"])
    return code == 0 and image.lower() in out.lower()


def stop_windhawk_and_restart_explorer() -> tuple[bool, str]:
    """
    SPEC:
    - Stops Windhawk (if running), then restarts Explorer so Windhawk's
      changes (the invisible taskbar) are dropped and the normal taskbar
      returns. Windows restarts Explorer by itself; if it hasn't after 5 s,
      this starts it.
    - Closes open File Explorer windows (that's what restarting Explorer does).
    """
    if not IS_WINDOWS:
        return False, "not Windows"
    if not _process_running("windhawk.exe"):
        return True, "Windhawk wasn't running"
    _run(["taskkill", "/IM", "windhawk.exe", "/F", "/T"])
    time.sleep(1.0)
    _run(["taskkill", "/IM", "explorer.exe", "/F"])
    for _ in range(10):
        time.sleep(0.5)
        if _process_running("explorer.exe"):
            return True, "Windhawk stopped, Explorer restarted"
    try:
        subprocess.Popen(["explorer.exe"], creationflags=_NO_WINDOW)
    except Exception as exc:
        log.error("Could not restart Explorer: %s", exc)
        return False, "Explorer didn't restart - press Ctrl+Shift+Esc, File > Run new task > explorer"
    return True, "Windhawk stopped, Explorer started"


def emergency_stop() -> list[str]:
    """
    SPEC:
    - Turns everything off so the next login is a plain Windows desktop:
      helper autostart OFF, Windhawk autostart OFF, Lively wallpapers closed,
      Windhawk stopped + Explorer restarted.
    - Does NOT quit the helper - the caller does that afterwards.
    - Output: one plain-language line per step (also logged).
    """
    steps = []
    r = set_login_start(False)
    steps.append("Start at login: OFF - " + r["message"])
    w = set_windhawk_login(False)
    steps.append("Windhawk at login: " + w["message"])
    ok, msg = close_lively_wallpapers()
    steps.append("Lively: " + msg)
    ok, msg = stop_windhawk_and_restart_explorer()
    steps.append("Windhawk: " + msg)
    for s in steps:
        log.warning("EMERGENCY STOP: %s", s)
    return steps


def status_lines() -> list[str]:
    """Plain-language status, printed by --autostart-status."""
    blocked, why = check_autostart()
    return [
        f"Start at login : {'OFF (' + why + ')' if blocked else 'ON'}",
        f"Login task     : {task_state(TASK_LOGIN)}  ({TASK_LOGIN})",
        f"Start-now task : {task_state(TASK_NOW)}  ({TASK_NOW})",
        f"Windhawk task  : {task_state(TASK_WINDHAWK)}  ({TASK_WINDHAWK})",
        f"Admin rights   : {'yes' if is_admin() else 'no'}",
        f"Lively         : {lively_exe() or 'not found (installer version needed for the command line)'}",
    ]
