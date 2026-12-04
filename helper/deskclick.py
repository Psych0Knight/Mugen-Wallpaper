r"""
deskclick.py — Kill Mode Desktop: backup click delivery for the wallpaper
==========================================================================

WHAT THIS FILE DOES (plain language)
    Lively passes the mouse to the wallpaper. On a test PC the mouse MOVES
    keep arriving, but sometimes the CLICKS stop arriving: the icons and the
    mode switch still light up on hover but do nothing when clicked. helper.log
    showed it (2026-12-02): for long stretches every "input move" line, but no
    "input DOWN" lines at all. Lively isn't passing the clicks on.

    This file is a second route for clicks that doesn't depend on Lively:
      1. It watches the mouse with a Windows "low-level mouse hook" (the same
         kind of hook the 7+4 hotkey uses for the keyboard). It only READS
         the mouse - it never blocks or changes a click.
      2. When you left-click (press and release in about the same spot) and
         the thing under the pointer is the DESKTOP (so you are clicking the
         wallpaper, not a window), it works out which screen you clicked and
         where on it.
      3. It sends that to the wallpaper as a "desk_click" event. The
         wallpaper clicks whatever is at that spot - UNLESS Lively already
         delivered the same click, so nothing ever fires twice.

    Clicks on windows, the taskbar, the Start menu etc. are ignored.

DETAILS THAT MATTER
    - The hook callback only stores a few numbers and returns. Checking what's
      under the pointer and working out the screen happens on a worker thread
      (Windows silently removes slow hooks).
    - Injected (software) clicks are ignored.
    - The helper runs per-monitor DPI aware on this thread, so coordinates are
      real pixels; the wallpaper scales them to its own CSS pixels using the
      monitor size sent with the event.
    - Which wallpaper a click belongs to uses the same rule as the wallpaper's
      "Auto" role: a wide screen (aspect >= 1.7) is "main", otherwise "side".

VERSION HISTORY
    v1.0  2026-12-02  (project v2.5) Initial build.
"""

from __future__ import annotations

import queue
import sys
import threading
import time
from typing import Callable, Optional

from km_config import get_logger

log = get_logger("deskclick")

IS_WINDOWS = sys.platform.startswith("win")

WH_MOUSE_LL = 14
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_QUIT = 0x0012
LLMHF_INJECTED = 0x01
GA_ROOT = 2
MONITOR_DEFAULTTONEAREST = 2

# Top-level window classes that ARE the desktop (the wallpaper lives inside these).
DESKTOP_ROOT_CLASSES = {"Progman", "WorkerW"}

MAX_CLICK_SECONDS = 0.8      # press -> release longer than this is a drag/hold, not a click
MAX_CLICK_MOVE_PX = 10       # pointer moved further than this between press and release -> not a click


def role_for_size(width: int, height: int) -> str:
    """Same rule as the wallpaper's Auto role: wide screens are 'main'."""
    if height <= 0:
        return "main"
    return "main" if width / height >= 1.7 else "side"


class ClickLogic:
    """
    SPEC:
    - Pure press/release pairing, separate from Windows so the self-test can
      run it anywhere.
    - down(x, y, t) remembers a press; up(x, y, t) returns (x, y) of the PRESS
      if the pair counts as a click (released soon enough, close enough),
      else None. A release with no press returns None.
    """

    def __init__(self, max_seconds: float = MAX_CLICK_SECONDS, max_move: int = MAX_CLICK_MOVE_PX) -> None:
        self.max_seconds = max_seconds
        self.max_move = max_move
        self._down: Optional[tuple[int, int, float]] = None

    def down(self, x: int, y: int, t: float) -> None:
        self._down = (x, y, t)

    def up(self, x: int, y: int, t: float) -> Optional[tuple[int, int]]:
        d = self._down
        self._down = None
        if d is None:
            return None
        dx, dy, dt = x - d[0], y - d[1], t - d[2]
        if dt < 0 or dt > self.max_seconds:
            return None
        if abs(dx) > self.max_move or abs(dy) > self.max_move:
            return None
        return (d[0], d[1])


class DeskClickWatcher:
    """
    SPEC:
    - start() installs a WH_MOUSE_LL hook on its own thread (with the message
      loop Windows requires). Returns True if installed; on non-Windows it
      logs and returns False.
    - For every click on the desktop it calls on_click(dict) on a worker
      thread with: role ('main'|'side'), x, y (pixels inside that monitor),
      w, h (monitor size in pixels).
    - stop() removes the hook and ends both threads.
    - Never blocks or alters mouse input (always CallNextHookEx).
    """

    def __init__(self, on_click: Callable[[dict], None]) -> None:
        self._on_click = on_click
        self._queue: "queue.Queue[Optional[tuple[int, int]]]" = queue.Queue()
        self._logic = ClickLogic()
        self._hook = None
        self._proc_ref = None
        self._thread_id = 0
        self._installed = threading.Event()
        self._install_ok = False

    @property
    def active(self) -> bool:
        return self._install_ok

    def start(self) -> bool:
        if not IS_WINDOWS:
            log.info("Desktop click backup needs Windows - not started.")
            return False
        threading.Thread(target=self._worker, name="deskclick-worker", daemon=True).start()
        threading.Thread(target=self._run_hook, name="deskclick-hook", daemon=True).start()
        self._installed.wait(timeout=5.0)
        if self._install_ok:
            log.info("Desktop click backup on (clicks reach the wallpaper even if Lively drops them).")
        else:
            log.error("Desktop click backup could NOT start - only Lively's own clicks will work.")
        return self._install_ok

    def stop(self) -> None:
        if IS_WINDOWS and self._thread_id:
            try:
                import ctypes

                ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            except Exception:
                pass
        self._queue.put(None)

    # -- worker: what's under the pointer, which screen --------------------------
    def _worker(self) -> None:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        try:
            # Per-monitor-aware-v2 for this thread: real pixel coordinates.
            user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
            user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
        except Exception:
            pass

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                        ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

        user32.WindowFromPoint.argtypes = [wintypes.POINT]
        user32.WindowFromPoint.restype = wintypes.HWND
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetAncestor.restype = wintypes.HWND
        user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        user32.MonitorFromPoint.restype = wintypes.HMONITOR
        user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFO)]

        def root_class(pt: wintypes.POINT) -> str:
            hwnd = user32.WindowFromPoint(pt)
            if not hwnd:
                return ""
            root = user32.GetAncestor(hwnd, GA_ROOT) or hwnd
            buf = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(root, buf, 64)
            return buf.value

        while True:
            item = self._queue.get()
            if item is None:
                return
            try:
                pt = wintypes.POINT(item[0], item[1])
                cls = root_class(pt)
                if cls not in DESKTOP_ROOT_CLASSES:
                    continue
                mon = user32.MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST)
                info = MONITORINFO()
                info.cbSize = ctypes.sizeof(MONITORINFO)
                if not mon or not user32.GetMonitorInfoW(mon, ctypes.byref(info)):
                    continue
                r = info.rcMonitor
                w, h = r.right - r.left, r.bottom - r.top
                self._on_click({
                    "role": role_for_size(w, h),
                    "x": item[0] - r.left, "y": item[1] - r.top, "w": w, "h": h,
                })
            except Exception as exc:
                log.debug("Desktop click check failed: %s", exc)

    # -- Windows hook ----------------------------------------------------------------
    def _run_hook(self) -> None:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        try:
            user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
            user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
        except Exception:
            pass

        LRESULT = ctypes.c_ssize_t

        class MSLLHOOKSTRUCT(ctypes.Structure):
            _fields_ = [
                ("pt", wintypes.POINT),
                ("mouseData", wintypes.DWORD),
                ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t),
            ]

        HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
        user32.SetWindowsHookExW.restype = wintypes.HHOOK
        user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        user32.CallNextHookEx.restype = LRESULT
        user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
        user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE
        kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]

        logic = self._logic
        q = self._queue

        def _proc(n_code: int, w_param: int, l_param: int) -> int:
            try:
                if n_code == 0 and w_param in (WM_LBUTTONDOWN, WM_LBUTTONUP):
                    ms = ctypes.cast(l_param, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                    if not (int(ms.flags) & LLMHF_INJECTED):
                        x, y, t = int(ms.pt.x), int(ms.pt.y), time.monotonic()
                        if w_param == WM_LBUTTONDOWN:
                            logic.down(x, y, t)
                        else:
                            hit = logic.up(x, y, t)
                            if hit is not None:
                                q.put(hit)
            except Exception:
                pass  # never let an error inside the hook break the mouse
            return user32.CallNextHookEx(self._hook, n_code, w_param, l_param)

        self._proc_ref = HOOKPROC(_proc)
        self._thread_id = kernel32.GetCurrentThreadId()
        self._hook = user32.SetWindowsHookExW(WH_MOUSE_LL, self._proc_ref, kernel32.GetModuleHandleW(None), 0)
        if not self._hook:
            log.error("Mouse hook failed (error %s).", ctypes.get_last_error())
            self._installed.set()
            return
        self._install_ok = True
        self._installed.set()

        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            user32.UnhookWindowsHookEx(self._hook)
            self._install_ok = False
            log.info("Desktop click backup removed.")
