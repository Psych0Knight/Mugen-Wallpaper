r"""
taskbar.py — Kill Mode Desktop: keep the Windows taskbar locked away
====================================================================

WHAT THIS FILE DOES (plain language)
    Feedback: "I don't just want to hide the taskbar, I want to prevent it from
    coming up." Auto-hide still slides the taskbar up when the mouse touches
    the bottom edge. This goes further:

      1. Turns taskbar auto-hide on (so apps get the full screen - a hidden
         but "normal" taskbar would still reserve its strip at the bottom).
      2. Hides the taskbar windows themselves - the main one and the one on
         every other monitor (Windows class names "Shell_TrayWnd" and
         "Shell_SecondaryTrayWnd").
      3. A watchdog checks ~7 times a second and hides them again if Windows
         brings them back (Explorer restarts, Win key, notifications).

    Everything is put back when the helper stops (Quit, Restart, Emergency
    stop, SYS -> TASKBAR -> SHOWN): taskbar visible again, auto-hide back to
    how it was. If the helper ever crashes, STOP_KILLMODE.bat brings the
    taskbar back too.

    Still works with the taskbar gone: the Win key (Start menu), Alt+Tab,
    Win+E, Win+N, Win+A, and Kill Mode's own SYS panel + ACTIVE list.

VERSION HISTORY
    v1.0  2026-12-02  Initial build (project v1.9).
"""

from __future__ import annotations

import sys
import threading
from typing import Optional

from km_config import get_logger

log = get_logger("taskbar")

IS_WINDOWS = sys.platform.startswith("win")
MAIN_CLASS = "Shell_TrayWnd"
SECONDARY_CLASS = "Shell_SecondaryTrayWnd"

ABM_GETSTATE = 0x4
ABM_SETSTATE = 0xA
ABS_AUTOHIDE = 0x1
ABS_ALWAYSONTOP = 0x2
SW_HIDE = 0
SW_SHOWNA = 8


if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    class RECT(ctypes.Structure):
        _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                    ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

    class APPBARDATA(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uCallbackMessage", wintypes.UINT),
                    ("uEdge", wintypes.UINT), ("rc", RECT), ("lParam", wintypes.LPARAM)]

    _user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    _shell32 = ctypes.windll.shell32  # type: ignore[attr-defined]
    _user32.FindWindowW.restype = wintypes.HWND
    _user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    _user32.FindWindowExW.restype = wintypes.HWND
    _user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    _user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _shell32.SHAppBarMessage.restype = ctypes.c_size_t
    _shell32.SHAppBarMessage.argtypes = [wintypes.DWORD, ctypes.POINTER(APPBARDATA)]


def taskbar_windows() -> list:
    """All taskbar windows (main + one per extra monitor). Empty off Windows."""
    if not IS_WINDOWS:
        return []
    found = []
    main = _user32.FindWindowW(MAIN_CLASS, None)
    if main:
        found.append(main)
    h = None
    for _ in range(16):
        h = _user32.FindWindowExW(None, h, SECONDARY_CLASS, None)
        if not h:
            break
        found.append(h)
    return found


def _appbar(msg: int, state: Optional[int] = None) -> int:
    abd = APPBARDATA()
    abd.cbSize = ctypes.sizeof(APPBARDATA)
    abd.hWnd = _user32.FindWindowW(MAIN_CLASS, None)
    if state is not None:
        abd.lParam = state
    return int(_shell32.SHAppBarMessage(msg, ctypes.byref(abd)))


class TaskbarLock:
    """
    SPEC:
    - enable(): auto-hide on (remembering the old setting), hide all taskbar
      windows, start the watchdog. Safe to call twice.
    - disable(): stop the watchdog, show the taskbars, restore auto-hide.
      Safe to call twice / when never enabled.
    - enabled: True while locked.
    """

    def __init__(self) -> None:
        self.enabled = False
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._old_state: Optional[int] = None
        self._lock = threading.Lock()

    def enable(self) -> bool:
        if not IS_WINDOWS:
            return False
        with self._lock:
            if self.enabled:
                return True
            try:
                self._old_state = _appbar(ABM_GETSTATE)
                if not (self._old_state & ABS_AUTOHIDE):
                    _appbar(ABM_SETSTATE, ABS_AUTOHIDE)
            except Exception as exc:
                log.warning("Couldn't switch taskbar auto-hide on: %s", exc)
            self._hide_all()
            self._stop.clear()
            self._thread = threading.Thread(target=self._watch, name="taskbar-lock", daemon=True)
            self._thread.start()
            self.enabled = True
            log.info("Taskbar locked away (hidden on every screen).")
            return True

    def disable(self) -> None:
        if not IS_WINDOWS:
            return
        with self._lock:
            if not self.enabled:
                return
            self._stop.set()
            if self._thread:
                self._thread.join(timeout=1.0)
            for h in taskbar_windows():
                try:
                    _user32.ShowWindow(h, SW_SHOWNA)
                except Exception:
                    pass
            try:
                if self._old_state is not None and not (self._old_state & ABS_AUTOHIDE):
                    _appbar(ABM_SETSTATE, self._old_state)
            except Exception as exc:
                log.warning("Couldn't restore taskbar auto-hide: %s", exc)
            self.enabled = False
            log.info("Taskbar shown again.")

    def _hide_all(self) -> int:
        n = 0
        for h in taskbar_windows():
            try:
                if _user32.IsWindowVisible(h):
                    _user32.ShowWindow(h, SW_HIDE)
                    n += 1
            except Exception:
                pass
        return n

    def _watch(self) -> None:
        while not self._stop.wait(0.15):
            try:
                self._hide_all()
            except Exception as exc:
                log.debug("Taskbar watchdog: %s", exc)
