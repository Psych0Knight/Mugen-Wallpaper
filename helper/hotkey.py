r"""
hotkey.py — Kill Mode Desktop: the Numpad 7 + Numpad 4 chord
=============================================================

WHAT THIS FILE DOES (plain language)
    Watches the keyboard for Numpad 7 and Numpad 4 being held DOWN TOGETHER.
      - Quick tap of both (released within ~350 ms)  -> "tap"   -> cycle modes
      - Holding both longer                          -> "hold"  -> push-to-talk
        (hold_start when it begins, hold_end when you let go)

    It uses a Windows "low-level keyboard hook" - the standard way a program
    can see keys no matter which window has focus, including during games.
    No extra pip package is needed; it talks to Windows directly (ctypes).

DETAILS THAT MATTER
    - NumLock on or off both work. With NumLock off those keys report Home and
      Left Arrow; we identify them by their hardware scan code (0x47 / 0x4B)
      AND the "not extended" flag, which is what separates the numpad keys
      from the separate Home / arrow-cluster keys.
    - Typing 7 then 4 normally (one after the other) never triggers anything.
      Only both held at once counts.
    - Once the chord is formed, the second key and any key-repeats are
      swallowed so a held chord doesn't type "7777777" into a game or chat.
      The first key's own press already reached the focused app (unavoidable
      - we can't know a chord is coming); its release is passed through too,
      so the app never sees a stuck key.
    - Keys sent by software (injected) are ignored.
    - The hook callback only flips a few variables and returns; the real work
      runs on a separate worker thread. Windows silently removes hooks that
      are slow, so this matters.

VERSION HISTORY
    v1.0  2026-12-01  Initial build.
"""

from __future__ import annotations

import queue
import sys
import threading
import time
from typing import Callable, Optional

from km_config import get_logger

log = get_logger("hotkey")

IS_WINDOWS = sys.platform.startswith("win")

# Hardware scan codes for the numpad 7 and 4 keys (same with NumLock on/off).
SCAN_NUMPAD7 = 0x47
SCAN_NUMPAD4 = 0x4B
CHORD_KEYS = (SCAN_NUMPAD7, SCAN_NUMPAD4)

WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_QUIT = 0x0012
LLKHF_EXTENDED = 0x01
LLKHF_INJECTED = 0x10


class ChordLogic:
    """
    SPEC:
    - Pure state machine for the 7+4 chord, separate from Windows so it can
      be unit-tested anywhere.
    - key_down(scan, is_repeat) / key_up(scan) return True when that key
      event should be SWALLOWED (not passed to the focused app).
    - Emits events through `emit(name)`: "tap", "hold_start", "hold_end".
    - A hold is detected by a timer: if the chord is still held after
      tap_max_ms, "hold_start" fires. Releasing either key ends the chord:
      "hold_end" if a hold had started, otherwise "tap".
    - Thread-safe (the timer runs on its own thread).
    """

    def __init__(self, emit: Callable[[str], None], tap_max_ms: int = 350) -> None:
        self._emit = emit
        self._tap_max_s = max(0.05, tap_max_ms / 1000.0)
        self._lock = threading.Lock()
        self._down: set[int] = set()          # chord keys physically down
        self._passed_down: set[int] = set()   # keys whose press reached the app
        self._chord_active = False
        self._hold_fired = False
        self._chord_id = 0                    # guards stale timers
        self._timer: Optional[threading.Timer] = None

    # -- events ---------------------------------------------------------------
    def key_down(self, scan: int, is_repeat: bool) -> bool:
        with self._lock:
            if is_repeat or scan in self._down:
                # Auto-repeat while held: swallow during a chord, else pass.
                return self._chord_active
            self._down.add(scan)
            other = SCAN_NUMPAD4 if scan == SCAN_NUMPAD7 else SCAN_NUMPAD7
            if other in self._down and not self._chord_active:
                # Chord formed by THIS press -> swallow it, start hold timer.
                self._chord_active = True
                self._hold_fired = False
                self._chord_id += 1
                cid = self._chord_id
                self._timer = threading.Timer(self._tap_max_s, self._on_timer, args=(cid,))
                self._timer.daemon = True
                self._timer.start()
                return True
            if self._chord_active:
                return True
            self._passed_down.add(scan)
            return False

    def key_up(self, scan: int) -> bool:
        event: Optional[str] = None
        with self._lock:
            self._down.discard(scan)
            if self._chord_active:
                # First release ends the chord.
                self._chord_active = False
                if self._timer is not None:
                    self._timer.cancel()
                    self._timer = None
                event = "hold_end" if self._hold_fired else "tap"
                self._hold_fired = False
            swallow = scan not in self._passed_down
            self._passed_down.discard(scan)
        if event:
            self._safe_emit(event)
        return swallow

    def _on_timer(self, cid: int) -> None:
        with self._lock:
            if not self._chord_active or cid != self._chord_id or self._hold_fired:
                return
            self._hold_fired = True
        self._safe_emit("hold_start")

    def _safe_emit(self, name: str) -> None:
        try:
            self._emit(name)
        except Exception as exc:
            log.error("Hotkey event handler error (%s): %s", name, exc)


class HotkeyListener:
    """
    SPEC:
    - Installs the Windows low-level keyboard hook on its own thread (with the
      message loop Windows requires) and feeds ChordLogic.
    - Callbacks on_tap / on_hold_start / on_hold_end run on a separate worker
      thread, never inside the hook.
    - start() returns True if the hook was installed. On non-Windows systems
      (testing) it logs and returns False - nothing else breaks.
    - stop() removes the hook and ends both threads.
    """

    def __init__(
        self,
        on_tap: Callable[[], None],
        on_hold_start: Callable[[], None],
        on_hold_end: Callable[[], None],
        tap_max_ms: int = 350,
    ) -> None:
        self._handlers = {"tap": on_tap, "hold_start": on_hold_start, "hold_end": on_hold_end}
        self._events: "queue.Queue[Optional[str]]" = queue.Queue()
        self._logic = ChordLogic(self._events.put, tap_max_ms)
        self._hook_thread: Optional[threading.Thread] = None
        self._worker: Optional[threading.Thread] = None
        self._thread_id = 0
        self._installed = threading.Event()
        self._install_ok = False
        self._proc_ref = None  # keep the ctypes callback alive (else it gets garbage-collected)
        self._hook = None

    @property
    def active(self) -> bool:
        return self._install_ok

    def start(self) -> bool:
        if not IS_WINDOWS:
            log.warning("Hotkey hook needs Windows - running without the 7+4 hotkey.")
            return False
        self._worker = threading.Thread(target=self._dispatch, name="hotkey-worker", daemon=True)
        self._worker.start()
        self._hook_thread = threading.Thread(target=self._run_hook, name="hotkey-hook", daemon=True)
        self._hook_thread.start()
        self._installed.wait(timeout=5.0)
        if self._install_ok:
            log.info("Hotkey ready: Numpad 7 + Numpad 4 (tap = cycle modes, hold = push-to-talk).")
        else:
            log.error("Hotkey hook could NOT be installed - the 7+4 hotkey will not work.")
        return self._install_ok

    def stop(self) -> None:
        if IS_WINDOWS and self._thread_id:
            try:
                import ctypes

                ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            except Exception:
                pass
        self._events.put(None)

    # -- worker -----------------------------------------------------------------
    def _dispatch(self) -> None:
        while True:
            name = self._events.get()
            if name is None:
                return
            handler = self._handlers.get(name)
            if handler is None:
                continue
            try:
                handler()
            except Exception as exc:
                log.error("Hotkey handler '%s' failed: %s", name, exc)

    # -- Windows hook -----------------------------------------------------------
    def _run_hook(self) -> None:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        LRESULT = ctypes.c_ssize_t

        class KBDLLHOOKSTRUCT(ctypes.Structure):
            _fields_ = [
                ("vkCode", wintypes.DWORD),
                ("scanCode", wintypes.DWORD),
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

        def _proc(n_code: int, w_param: int, l_param: int) -> int:
            try:
                if n_code == 0:
                    kb = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                    flags = int(kb.flags)
                    scan = int(kb.scanCode)
                    if (
                        scan in CHORD_KEYS
                        and not (flags & LLKHF_EXTENDED)
                        and not (flags & LLKHF_INJECTED)
                    ):
                        if w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
                            if logic.key_down(scan, is_repeat=False):
                                return 1
                        elif w_param in (WM_KEYUP, WM_SYSKEYUP):
                            if logic.key_up(scan):
                                return 1
            except Exception:
                pass  # never let an error inside the hook break the keyboard
            return user32.CallNextHookEx(self._hook, n_code, w_param, l_param)

        self._proc_ref = HOOKPROC(_proc)
        self._thread_id = kernel32.GetCurrentThreadId()
        self._hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc_ref, kernel32.GetModuleHandleW(None), 0)
        if not self._hook:
            log.error("SetWindowsHookExW failed (error %s).", ctypes.get_last_error())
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
            log.info("Hotkey hook removed.")


# Note on key repeats: Windows sends repeated WM_KEYDOWN while a key is held.
# ChordLogic treats a press of a key that is already down as a repeat, so the
# hook doesn't need to work out repeats itself (is_repeat=False is passed and
# the "scan in self._down" check catches them).

if __name__ == "__main__":  # quick manual test: py -3.11 hotkey.py
    from km_config import setup_logging

    setup_logging(verbose=True)
    listener = HotkeyListener(
        on_tap=lambda: print("TAP  -> would cycle mode"),
        on_hold_start=lambda: print("HOLD -> push-to-talk started"),
        on_hold_end=lambda: print("HOLD -> push-to-talk ended"),
    )
    if listener.start():
        print("Press Numpad 7 + Numpad 4 together. Ctrl+C to quit.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            listener.stop()
