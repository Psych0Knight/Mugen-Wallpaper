r"""
system_info.py — Kill Mode Desktop: vitals, temperatures, VPN, idle time, open windows
======================================================================================

WHAT THIS FILE DOES (plain language)
    A background thread that samples the PC once a second and keeps the
    latest numbers ready for the wallpaper:
      - CPU %, RAM, network up/down speed          (psutil)
      - GPU %, GPU temperature, VRAM               (pynvml - NVIDIA only)
      - CPU temperature                            (LibreHardwareMonitor, via WMI)
      - Proton VPN connected or not                (looks for the VPN network adapter)
      - Seconds since you last touched keyboard/mouse (for the idle "trance")
      - The list of open app windows               (so the HUD can switch between them,
                                                    since the taskbar is hidden)
      - Which screens are completely COVERED by a window (v1.2): maximized,
        fullscreen or borderless - any window that fills a whole monitor. The
        wallpaper on that screen stops drawing (you can't see it), the other
        screen keeps animating. Games get the GPU back; Lively's own pause
        missed borderless GTA 5 on a test PC.

    Every source is optional. If something is missing (no NVIDIA card,
    LibreHardwareMonitor not running, a package not installed) that value is
    just reported as null and the HUD shows "--". Nothing crashes.

VERSION HISTORY
    v1.0  2026-12-01  Initial build.
    v1.1  2026-12-02  fullscreen_app / fullscreen_exe: a window covering its whole
                      monitor is in front (games, incl. borderless windowed).
    v1.2  2026-12-03  covered: checks EVERY visible window, not just the one in
                      front, per monitor. A fullscreen movie on the side screen
                      no longer pauses the main screen (it used to: "game" =
                      pause both). Minimized, cloaked (other virtual desktops),
                      click-through overlays and tool windows don't count.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from typing import Any, Optional

from km_config import get_logger

log = get_logger("system")
IS_WINDOWS = sys.platform.startswith("win")

try:
    import psutil  # type: ignore
except Exception:  # pragma: no cover
    psutil = None  # type: ignore

# Windows titles / processes that are never shown in the open-windows list.
_HIDDEN_PROCESSES = {
    "lively.exe", "livelywpf.exe", "lively.ui.winui.exe", "lively.player.webview2.exe",
    "lively.player.cefsharp.exe", "lively.player.mpv.exe", "textinputhost.exe",
    "shellexperiencehost.exe", "searchhost.exe", "startmenuexperiencehost.exe",
    "systemsettingsbroker.exe", "windhawk.exe",
    "msedgewebview2.exe", "nvidia overlay.exe", "nvcontainer.exe", "python.exe",
    "pythonw.exe", "lockapp.exe",
}
_HIDDEN_TITLES = {"program manager", "windows input experience", ""}

# Foreground windows that are never "a fullscreen app" (desktop, taskbar, shell).
_NOT_FULLSCREEN_CLASSES = {
    "Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
    "Windows.UI.Core.CoreWindow", "XamlExplorerHostIslandWindow", "TopLevelWindowForOverflowXamlIsland",
}

# Network adapter name fragments that mean "VPN tunnel is up".
_VPN_ADAPTER_HINTS = ("protonvpn", "proton vpn", "wireguard", "proton")


class SystemMonitor:
    """
    SPEC:
    - start(): launches the sampling thread (1 sample per second).
    - snapshot(): returns the latest vitals dict (a copy). Keys:
        cpu_percent, cpu_temp_c, ram_used_gb, ram_total_gb, ram_percent,
        gpu_percent, gpu_temp_c, vram_used_gb, vram_total_gb, gpu_name,
        net_down_bps, net_up_bps, vpn_connected, vpn_adapter, idle_seconds,
        covered ({'main': exe|None, 'side': exe|None} - which screens a window
        fills completely, and the process filling it),
        sources (which optional sources are working), sampled_at
      Any value that couldn't be read is None.
    - open_windows(): fresh list of visible app windows (Windows only).
    - Never raises from public methods.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._snap: dict[str, Any] = {"sampled_at": 0}
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_net: Optional[tuple[float, int, int]] = None
        self._nvml_handle = None
        self._gpu_name: Optional[str] = None
        self._wmi_ok = False
        self._wmi = None
        self._lhm_fail_logged = False
        self._temp_last_try = 0.0
        self._cpu_temp: Optional[float] = None
        self._last_covered: dict[str, Optional[str]] = {"main": None, "side": None}

    # -- lifecycle ---------------------------------------------------------------
    def start(self) -> None:
        if psutil is None:
            log.error("psutil is not installed - vitals will be empty. Run: py -3.11 -m pip install psutil")
        self._thread = threading.Thread(target=self._run, name="system-monitor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._snap)

    # -- sampling loop -------------------------------------------------------------
    def _run(self) -> None:
        if IS_WINDOWS:
            try:
                import ctypes

                ctypes.windll.user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
                ctypes.windll.user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
                ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
            except Exception:
                pass
        self._init_nvml()
        self._init_wmi()
        if psutil is not None:
            try:
                psutil.cpu_percent(interval=None)  # first call primes the counter
            except Exception:
                pass
        while not self._stop.is_set():
            started = time.monotonic()
            snap = self._sample()
            with self._lock:
                self._snap = snap
            self._stop.wait(max(0.1, 1.0 - (time.monotonic() - started)))

    def _sample(self) -> dict[str, Any]:
        s: dict[str, Any] = {
            "cpu_percent": None, "cpu_temp_c": None,
            "ram_used_gb": None, "ram_total_gb": None, "ram_percent": None,
            "gpu_percent": None, "gpu_temp_c": None, "vram_used_gb": None,
            "vram_total_gb": None, "gpu_name": self._gpu_name,
            "net_down_bps": None, "net_up_bps": None,
            "vpn_connected": None, "vpn_adapter": None,
            "idle_seconds": None,
            "covered": {"main": None, "side": None},
            "sources": {"psutil": psutil is not None, "nvml": self._nvml_handle is not None,
                        "lhm": self._wmi_ok},
            "sampled_at": time.time(),
        }
        if psutil is not None:
            try:
                s["cpu_percent"] = round(float(psutil.cpu_percent(interval=None)), 1)
            except Exception:
                pass
            try:
                vm = psutil.virtual_memory()
                s["ram_total_gb"] = round(vm.total / 1024**3, 1)
                s["ram_used_gb"] = round((vm.total - vm.available) / 1024**3, 1)
                s["ram_percent"] = round(float(vm.percent), 1)
            except Exception:
                pass
            try:
                now = time.monotonic()
                io = psutil.net_io_counters()
                if self._last_net is not None:
                    dt = max(0.001, now - self._last_net[0])
                    s["net_down_bps"] = max(0, int((io.bytes_recv - self._last_net[1]) / dt))
                    s["net_up_bps"] = max(0, int((io.bytes_sent - self._last_net[2]) / dt))
                self._last_net = (now, io.bytes_recv, io.bytes_sent)
            except Exception:
                pass
            s["vpn_connected"], s["vpn_adapter"] = self._vpn_state()
        self._sample_gpu(s)
        s["cpu_temp_c"] = self._read_cpu_temp()
        s["idle_seconds"] = self._idle_seconds()
        covered = self._covered_screens()
        s["covered"] = covered
        for role in ("main", "side"):
            now, before = covered.get(role), self._last_covered.get(role)
            if bool(now) != bool(before):
                if now:
                    log.info("%s screen covered by %s - its wallpaper stops drawing.", role.capitalize(), now)
                else:
                    log.info("%s screen visible again - its wallpaper draws again.", role.capitalize())
            self._last_covered[role] = now
        return s

    # -- fullscreen app in front (games) ------------------------------------------------
    @staticmethod
    def _covered_screens() -> dict[str, Optional[str]]:
        """
        SPEC (v1.2):
        - Walks every top-level window. A window counts if it is visible, not
          minimized, not cloaked (DWM - e.g. on another virtual desktop or a
          hidden UWP app), not click-through (WS_EX_TRANSPARENT), not a tool
          window or no-activate overlay, not the desktop/taskbar/shell, and not
          one of the helper/Lively/overlay processes.
        - If such a window's rectangle covers its whole monitor (maximized,
          fullscreen or borderless), that monitor is "covered".
        - Monitor role uses the wallpaper's Auto rule: aspect >= 1.7 = main,
          otherwise side.
        - Returns {'main': process name or '?' if covered else None, 'side': ...}.
        - Runs with per-monitor DPI awareness (sampling thread) so window and
          monitor sizes are both real pixels. Never raises.
        """
        out: dict[str, Optional[str]] = {"main": None, "side": None}
        if not IS_WINDOWS:
            return out
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            dwm = ctypes.windll.dwmapi

            class MONITORINFO(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                            ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

            user32.MonitorFromWindow.restype = wintypes.HMONITOR
            user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
            user32.GetWindowLongW.restype = ctypes.c_long
            names: dict[int, Optional[str]] = {}
            mon_cache: dict[int, tuple[str, tuple[int, int, int, int]]] = {}

            def monitor_of(hwnd: int) -> Optional[tuple[str, tuple[int, int, int, int]]]:
                mon = user32.MonitorFromWindow(hwnd, 2)
                if not mon:
                    return None
                key = int(mon)
                if key not in mon_cache:
                    info = MONITORINFO()
                    info.cbSize = ctypes.sizeof(MONITORINFO)
                    if not user32.GetMonitorInfoW(mon, ctypes.byref(info)):
                        return None
                    m = info.rcMonitor
                    w, h = m.right - m.left, m.bottom - m.top
                    role = "main" if h > 0 and w / h >= 1.7 else "side"
                    mon_cache[key] = (role, (m.left, m.top, m.right, m.bottom))
                return mon_cache[key]

            def proc_name(hwnd: int) -> Optional[str]:
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value not in names:
                    nm = None
                    if psutil is not None:
                        try:
                            nm = psutil.Process(pid.value).name()
                        except Exception:
                            nm = None
                    names[pid.value] = nm
                return names[pid.value]

            def check(hwnd: int, _l: int) -> bool:
                try:
                    if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                        return True
                    ex = int(user32.GetWindowLongW(hwnd, -20)) & 0xFFFFFFFF     # GWL_EXSTYLE
                    if ex & (0x00000020 | 0x00000080 | 0x08000000):             # TRANSPARENT | TOOLWINDOW | NOACTIVATE
                        return True
                    cloaked = wintypes.DWORD(0)
                    if dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked)) == 0 \
                            and cloaked.value:
                        return True
                    buf = ctypes.create_unicode_buffer(64)
                    user32.GetClassNameW(hwnd, buf, 64)
                    if buf.value in _NOT_FULLSCREEN_CLASSES:
                        return True
                    rect = wintypes.RECT()
                    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                        return True
                    mon = monitor_of(hwnd)
                    if mon is None:
                        return True
                    role, (ml, mt, mr, mb) = mon
                    if out.get(role):
                        return True
                    if rect.left <= ml and rect.top <= mt and rect.right >= mr and rect.bottom >= mb:
                        nm = proc_name(hwnd)
                        if nm and nm.lower() in _HIDDEN_PROCESSES:
                            return True
                        out[role] = nm or "?"
                except Exception:
                    pass
                return True

            CB = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            user32.EnumWindows(CB(lambda h, l: check(h, l)), 0)
            return out
        except Exception:
            return {"main": None, "side": None}

    # -- GPU (NVIDIA) ----------------------------------------------------------------
    def _init_nvml(self) -> None:
        try:
            import pynvml  # type: ignore

            pynvml.nvmlInit()
            self._nvml_handle = pynvml.nvmlDeviceGetHandleByIndex(0)
            name = pynvml.nvmlDeviceGetName(self._nvml_handle)
            self._gpu_name = name.decode() if isinstance(name, bytes) else str(name)
            log.info("GPU monitoring on: %s", self._gpu_name)
        except Exception as exc:
            self._nvml_handle = None
            log.warning("GPU monitoring off (pynvml / NVIDIA driver not available): %s", exc)

    def _sample_gpu(self, s: dict[str, Any]) -> None:
        if self._nvml_handle is None:
            return
        try:
            import pynvml  # type: ignore

            util = pynvml.nvmlDeviceGetUtilizationRates(self._nvml_handle)
            s["gpu_percent"] = float(util.gpu)
            s["gpu_temp_c"] = float(pynvml.nvmlDeviceGetTemperature(self._nvml_handle, pynvml.NVML_TEMPERATURE_GPU))
            mem = pynvml.nvmlDeviceGetMemoryInfo(self._nvml_handle)
            s["vram_used_gb"] = round(mem.used / 1024**3, 1)
            s["vram_total_gb"] = round(mem.total / 1024**3, 1)
        except Exception:
            pass

    # -- CPU temperature (LibreHardwareMonitor over WMI) -------------------------------
    def _init_wmi(self) -> None:
        if not IS_WINDOWS:
            return
        try:
            import pythoncom  # type: ignore
            import wmi  # type: ignore

            pythoncom.CoInitialize()  # WMI needs COM set up on THIS thread
            self._wmi = wmi.WMI(namespace=r"root\LibreHardwareMonitor")
            self._wmi_ok = True
            log.info("CPU temperature source: LibreHardwareMonitor (WMI).")
        except Exception as exc:
            self._wmi_ok = False
            log.warning(
                "CPU temperature unavailable - LibreHardwareMonitor isn't running or the "
                "'wmi' package is missing (%s). The HUD will show '--' for CPU temp.", exc
            )

    def _read_cpu_temp(self) -> Optional[float]:
        if not self._wmi_ok or self._wmi is None:
            return None
        # WMI queries take a few ms - every 3 s is plenty for a temperature.
        now = time.monotonic()
        if now - self._temp_last_try < 3.0:
            return self._cpu_temp
        self._temp_last_try = now
        try:
            sensors = self._wmi.Sensor(SensorType="Temperature")
            best: Optional[float] = None
            # Preference order: Intel package, AMD Tctl/Tdie, any "CPU" sensor.
            ranked = {"cpu package": 0, "core (tctl/tdie)": 1, "tctl": 1, "tdie": 1, "cpu": 2}
            best_rank = 99
            for sensor in sensors:
                name = str(getattr(sensor, "Name", "")).lower()
                parent = str(getattr(sensor, "Parent", "")).lower()
                if "cpu" not in parent and "cpu" not in name and "core" not in name:
                    continue
                for key, rank in ranked.items():
                    if key in name and rank < best_rank:
                        best_rank = rank
                        best = float(sensor.Value)
            self._cpu_temp = round(best, 1) if best is not None else None
            self._lhm_fail_logged = False
        except Exception as exc:
            if not self._lhm_fail_logged:
                log.warning("Reading CPU temperature failed: %s", exc)
                self._lhm_fail_logged = True
            self._cpu_temp = None
        return self._cpu_temp

    # -- VPN ---------------------------------------------------------------------------
    @staticmethod
    def _vpn_state() -> tuple[Optional[bool], Optional[str]]:
        try:
            stats = psutil.net_if_stats()  # type: ignore[union-attr]
            for name, st in stats.items():
                low = name.lower()
                if any(h in low for h in _VPN_ADAPTER_HINTS) and st.isup:
                    return True, name
            return False, None
        except Exception:
            return None, None

    # -- idle time ------------------------------------------------------------------
    @staticmethod
    def _idle_seconds() -> Optional[float]:
        if not IS_WINDOWS:
            return None
        try:
            import ctypes
            from ctypes import wintypes

            class LASTINPUTINFO(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

            info = LASTINPUTINFO()
            info.cbSize = ctypes.sizeof(LASTINPUTINFO)
            if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
                return None
            tick = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
            return round(((tick - info.dwTime) & 0xFFFFFFFF) / 1000.0, 1)
        except Exception:
            return None

    # -- open windows -----------------------------------------------------------------
    def open_windows(self, limit: int = 16) -> list[dict[str, Any]]:
        """
        SPEC:
        - Visible, top-level, real app windows (not tool windows, not cloaked
          Store-app ghosts, not Lively / the shell). Newest-first order is
          Windows' z-order (top window first).
        - Each: {"hwnd": int, "title": str, "process": "steam.exe", "minimized": bool}
        - Windows only; elsewhere returns []. Never raises.
        """
        if not IS_WINDOWS:
            return []
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            dwmapi = ctypes.windll.dwmapi
            GWL_EXSTYLE = -20
            WS_EX_TOOLWINDOW = 0x00000080
            GW_OWNER = 4
            DWMWA_CLOAKED = 14
            results: list[dict[str, Any]] = []
            own_pid = os.getpid()

            EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            user32.GetWindowLongW.restype = ctypes.c_long

            def _cb(hwnd: int, _l: int) -> bool:
                try:
                    if not user32.IsWindowVisible(hwnd):
                        return True
                    if user32.GetWindow(hwnd, GW_OWNER):
                        return True
                    if user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
                        return True
                    cloaked = ctypes.c_int(0)
                    dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
                    if cloaked.value:
                        return True
                    length = user32.GetWindowTextLengthW(hwnd)
                    buf = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buf, length + 1)
                    title = buf.value.strip()
                    if title.lower() in _HIDDEN_TITLES:
                        return True
                    pid = wintypes.DWORD()
                    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    if pid.value == own_pid:
                        return True
                    proc = ""
                    if psutil is not None:
                        try:
                            proc = psutil.Process(pid.value).name().lower()
                        except Exception:
                            proc = ""
                    if proc in _HIDDEN_PROCESSES:
                        return True
                    results.append({
                        "hwnd": int(hwnd),
                        "title": title[:80],
                        "process": proc,
                        "minimized": bool(user32.IsIconic(hwnd)),
                    })
                except Exception:
                    pass
                return len(results) < limit

            user32.EnumWindows(EnumProc(_cb), 0)
            return results
        except Exception as exc:
            log.debug("open_windows failed: %s", exc)
            return []

    @staticmethod
    def running_process_names() -> set[str]:
        """Lower-case names of every running process (for "is Steam running?")."""
        names: set[str] = set()
        if psutil is None:
            return names
        try:
            for p in psutil.process_iter(["name"]):
                n = p.info.get("name")
                if n:
                    names.add(str(n).lower())
        except Exception:
            pass
        return names


def focus_window(hwnd: int) -> bool:
    """
    SPEC:
    - Brings a window to the front (restoring it if minimized).
    - Windows blocks background programs from stealing focus; the usual
      workaround is a harmless synthetic Alt key tap first, which tells
      Windows the request follows user input.
    - Output: True if Windows accepted it. Never raises.
    """
    if not IS_WINDOWS:
        return False
    try:
        import ctypes

        user32 = ctypes.windll.user32
        SW_RESTORE = 9
        VK_MENU = 0x12
        KEYEVENTF_KEYUP = 0x0002
        if not user32.IsWindow(hwnd):
            return False
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        user32.keybd_event(VK_MENU, 0, 0, 0)
        user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
        ok = bool(user32.SetForegroundWindow(hwnd))
        user32.BringWindowToTop(hwnd)
        return ok
    except Exception as exc:
        log.warning("Could not focus window %s: %s", hwnd, exc)
        return False
