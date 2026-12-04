r"""
server.py — Kill Mode Desktop: the local HTTP API the wallpaper talks to
=========================================================================

WHAT THIS FILE DOES (plain language)
    The wallpaper is a web page, and web pages can't open programs or read
    the keyboard. So the helper runs a tiny web server that ONLY listens on
    this PC (127.0.0.1 - nothing on your network or the internet can reach
    it), and the wallpaper asks it for data and sends it commands.

ENDPOINTS
    GET  /ping                 -> {"ok": true, "version"}
    GET  /state?since=N        -> mode, listening flag, vitals, idle time, new events
    GET  /apps                 -> categories, apps (+ running flag), favourites
    GET  /windows              -> open app windows (for switching - taskbar is hidden)
    GET  /weather              -> weather, sunrise/sunset, calendar events
    POST /mode    {"mode": "passive" | "kill" | "sleep" | "cycle"}
    POST /launch  {"id": "steam"}
    POST /focus   {"hwnd": 12345}
    POST /apps/add {"category": "launchers"}   (opens a file picker)
    POST /dock {"action": add|rename|glyph|move|remove|assign|unassign, ...}
                                                (v2.8: edit the dock categories)
    POST /voice/choose {"index": 0}            (pick a "Did you mean...?" option; -1 = cancel)
    GET  /settings                             -> the SYS panel: start at login, Windhawk at
                                                  login, SHADOW replies, start mode, task states
    POST /settings {"key": "start_at_login", "value": false}
                                               keys: start_at_login, windhawk_at_login,
                                                     voice_replies, start_mode
    POST /system  {"action": "quit" | "emergency_stop" | "rescan" | "open_config" | "open_log" | "restart"}
    POST /client_log {"msg": "..."}             (wallpaper diagnostics -> helper.log, rate-limited)

SAFETY
    - Bound to 127.0.0.1 only.
    - Commands (POST) must carry the header "X-KillMode: 1". Browsers can't
      add custom headers to a cross-site request without asking first
      ("CORS preflight"), and we only say yes to the wallpaper's origin -
      so a random website you visit can't tell this server to do anything.
    - /launch only accepts app ids from your own apps.json - never a path.
    - Request bodies over 4 KB are refused.

VERSION HISTORY
    v1.0  2026-12-01  Initial build.
    v1.1  2026-12-01  POST /voice/choose (stage 4).
    v1.3  2026-12-01  GET/POST /settings and POST /system (SYS panel + emergency stop).
    v1.4  2026-12-01  FIX (a test PC: wallpaper stuck "offline", mode never changed
                      on screen): local made-up hostnames (.localhost .example .test
                      .invalid, as WebView2 virtual hosts use) count as local, and
                      the Private-Network preflight header is answered.
"""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Optional
from urllib.parse import parse_qs, urlparse

from km_config import APP_VERSION, get_logger

log = get_logger("server")

MAX_BODY = 4096


# Hostname endings that can never be a real website (reserved by the internet
# standards RFC 2606 / RFC 6761). Apps like Lively map local folders to made-up
# names like these (WebView2 "virtual host"), so they're treated as local.
LOCAL_SUFFIXES = (".localhost", ".example", ".test", ".invalid")


def origin_allowed(origin: Optional[str], extra: list[str]) -> bool:
    """
    SPEC:
    - True for: no Origin header (not a browser), "null" (a local file page),
      file://..., localhost / 127.0.0.1 / [::1] pages, any host ending in a
      reserved never-public name (.localhost .example .test .invalid - how
      Lively's WebView2 may serve the wallpaper), and anything listed in
      settings "allowed_origins".
    - False for everything else (normal websites).
    """
    if origin is None or origin == "":
        return True
    o = origin.strip().lower()
    if o == "null" or o.startswith("file://"):
        return True
    if o in {e.strip().lower() for e in extra}:
        return True
    try:
        parsed = urlparse(o)
    except Exception:
        return False
    host = (parsed.hostname or "").strip(".")
    if not host:
        return False
    if host in ("127.0.0.1", "localhost", "::1"):
        return True
    return host.endswith(LOCAL_SUFFIXES)


class Api:
    """The functions the HTTP handler calls - provided by the helper core."""

    def __init__(
        self,
        state: Callable[[int], dict[str, Any]],
        apps: Callable[[], dict[str, Any]],
        windows: Callable[[], list[dict[str, Any]]],
        weather: Callable[[], dict[str, Any]],
        set_mode: Callable[[str], dict[str, Any]],
        launch: Callable[[str], dict[str, Any]],
        focus: Callable[[int], dict[str, Any]],
        add_app: Callable[[str], dict[str, Any]],
        allowed_origins: list[str],
        voice_choose: Optional[Callable[[int], dict[str, Any]]] = None,
        settings_get: Optional[Callable[[], dict[str, Any]]] = None,
        settings_set: Optional[Callable[[str, Any], dict[str, Any]]] = None,
        system: Optional[Callable[[str], dict[str, Any]]] = None,
        dock: Optional[Callable[[dict[str, Any]], dict[str, Any]]] = None,
    ) -> None:
        self.state = state
        self.apps = apps
        self.windows = windows
        self.weather = weather
        self.set_mode = set_mode
        self.launch = launch
        self.focus = focus
        self.add_app = add_app
        self.voice_choose = voice_choose or (lambda i: {"ok": False, "message": "Voice not available."})
        self.settings_get = settings_get or (lambda: {"ok": False, "message": "Settings not available."})
        self.settings_set = settings_set or (lambda k, v: {"ok": False, "message": "Settings not available."})
        self.system = system or (lambda a: {"ok": False, "message": "Not available."})
        self.dock = dock or (lambda b: {"ok": False, "message": "Not available."})
        self.allowed_origins = allowed_origins
        self.seen_origins: set[str] = set()
        self.last_client_log = 0.0


def make_handler(api: Api) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "KillModeHelper/" + APP_VERSION
        protocol_version = "HTTP/1.1"

        # Quiet default logging (it would print every 250 ms poll).
        def log_message(self, fmt: str, *args: Any) -> None:  # noqa: D401
            return

        # -- helpers ----------------------------------------------------------------
        def _origin(self) -> Optional[str]:
            return self.headers.get("Origin")

        def _cors(self) -> None:
            origin = self._origin()
            if origin and origin_allowed(origin, api.allowed_origins):
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
            elif origin is None:
                self.send_header("Access-Control-Allow-Origin", "*")

        def _send(self, code: int, payload: Any) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self._cors()
            self.end_headers()
            self.wfile.write(body)

        def _note_origin(self) -> None:
            o = self._origin()
            if o and o not in api.seen_origins:
                api.seen_origins.add(o)
                level = log.info if origin_allowed(o, api.allowed_origins) else log.warning
                level("First request from origin %r (%s).", o,
                      "allowed" if origin_allowed(o, api.allowed_origins) else "BLOCKED for commands")

        # -- verbs ------------------------------------------------------------------
        def do_OPTIONS(self) -> None:  # CORS preflight
            origin = self._origin()
            self._note_origin()
            if not origin_allowed(origin, api.allowed_origins):
                self.send_response(403)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(204)
            self._cors()
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-KillMode")
            # Chromium/WebView2 "Private Network Access": lets a wallpaper page
            # talk to this local helper.
            if self.headers.get("Access-Control-Request-Private-Network"):
                self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Access-Control-Max-Age", "600")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self) -> None:
            self._note_origin()
            url = urlparse(self.path)
            try:
                if url.path == "/ping":
                    self._send(200, {"ok": True, "version": APP_VERSION})
                elif url.path == "/state":
                    q = parse_qs(url.query)
                    try:
                        since = int(q.get("since", ["0"])[0])
                    except ValueError:
                        since = 0
                    self._send(200, api.state(since))
                elif url.path == "/apps":
                    self._send(200, api.apps())
                elif url.path == "/windows":
                    self._send(200, {"windows": api.windows()})
                elif url.path == "/weather":
                    self._send(200, api.weather())
                elif url.path == "/settings":
                    self._send(200, api.settings_get())
                else:
                    self._send(404, {"ok": False, "message": "Not found."})
            except Exception as exc:
                log.error("GET %s failed: %s", url.path, exc)
                self._send(500, {"ok": False, "message": "Helper error - see helper.log."})

        def do_POST(self) -> None:
            self._note_origin()
            url = urlparse(self.path)
            if not origin_allowed(self._origin(), api.allowed_origins):
                self._send(403, {"ok": False, "message": "Origin not allowed."})
                return
            if self.headers.get("X-KillMode") != "1":
                self._send(403, {"ok": False, "message": "Missing X-KillMode header."})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if length > MAX_BODY:
                self._send(413, {"ok": False, "message": "Request too large."})
                return
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8") or "{}") if length else {}
                if not isinstance(body, dict):
                    raise ValueError("body must be a JSON object")
            except Exception:
                self._send(400, {"ok": False, "message": "Bad JSON."})
                return
            try:
                if url.path == "/mode":
                    self._send(200, api.set_mode(str(body.get("mode", ""))))
                elif url.path == "/launch":
                    self._send(200, api.launch(str(body.get("id", ""))))
                elif url.path == "/focus":
                    self._send(200, api.focus(int(body.get("hwnd", 0))))
                elif url.path == "/apps/add":
                    self._send(200, api.add_app(str(body.get("category", ""))))
                elif url.path == "/voice/choose":
                    self._send(200, api.voice_choose(int(body.get("index", -1))))
                elif url.path == "/settings":
                    self._send(200, api.settings_set(str(body.get("key", "")), body.get("value")))
                elif url.path == "/system":
                    self._send(200, api.system(str(body.get("action", ""))))
                elif url.path == "/dock":
                    self._send(200, api.dock(body))
                elif url.path == "/client_log":
                    # The wallpaper reporting what it sees (input diagnostics).
                    msg = str(body.get("msg", ""))[:240].replace("\n", " ")
                    now = time.monotonic()
                    if now - api.last_client_log > 0.25:
                        api.last_client_log = now
                        log.info("Wallpaper: %s", msg)
                    self._send(200, {"ok": True})
                else:
                    self._send(404, {"ok": False, "message": "Not found."})
            except Exception as exc:
                log.error("POST %s failed: %s", url.path, exc)
                self._send(500, {"ok": False, "message": "Helper error - see helper.log."})

    return Handler


class ApiServer:
    """
    SPEC:
    - start(port) -> True if the port could be bound (127.0.0.1 only).
      False usually means another helper is already running.
    - Serves on a daemon thread; stop() shuts it down.
    """

    def __init__(self, api: Api) -> None:
        self._api = api
        self._httpd: Optional[ThreadingHTTPServer] = None
        self.port = 0

    def start(self, port: int) -> bool:
        try:
            self._httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(self._api))
            self._httpd.daemon_threads = True
        except OSError as exc:
            log.error("Could not use port %d (%s) - is the helper already running?", port, exc)
            return False
        self.port = self._httpd.server_address[1]
        threading.Thread(target=self._httpd.serve_forever, name="api-server", daemon=True).start()
        log.info("Wallpaper API listening on http://127.0.0.1:%d", self.port)
        return True

    def stop(self) -> None:
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except Exception:
                pass
