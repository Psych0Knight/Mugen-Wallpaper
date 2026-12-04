r"""
weather.py — Kill Mode Desktop: weather, sunrise/sunset and calendar events
============================================================================

WHAT THIS FILE DOES (plain language)
    Every 15 minutes it fetches the weather for your location from Open-Meteo
    (free, no account, no key) and keeps it ready for the HUD, together with
    today's sunrise and sunset (used for the "real dawn" glow) and your
    calendar events from config\events.json.

    If the internet is down it keeps showing the last weather it got (saved in
    config\weather_cache.json, so it survives a reboot), and it calculates
    sunrise/sunset itself with the standard astronomy formula, so the dawn
    effect works fully offline.

    Times are sent to the wallpaper as Unix timestamps (seconds), and the
    wallpaper turns them into your local time - so no time-zone database is
    needed on the Python side.

VERSION HISTORY
    v1.0  2026-12-01  Initial build.
    v1.1  2026-12-03  (project v3.0) No built-in location: weather stays off until
                      a city is set (SYS -> SYSTEM -> WEATHER CITY). geocode()
                      turns a typed city name into coordinates (Open-Meteo's free
                      geocoding, no key); set_location() switches live.
"""

from __future__ import annotations

import json
import math
import ssl
import threading
import time
import urllib.parse
import urllib.request
from typing import Any, Optional

from km_config import CONFIG_DIR, get_logger, load_events, read_json, write_json_atomic

log = get_logger("weather")

CACHE_FILE = CONFIG_DIR / "weather_cache.json"
API_URL = "https://api.open-meteo.com/v1/forecast"
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"


def has_location(loc: dict[str, Any]) -> bool:
    try:
        return loc.get("lat") is not None and loc.get("lon") is not None
    except Exception:
        return False


def geocode(name: str) -> Optional[dict[str, Any]]:
    """
    SPEC:
    - City name -> {"name", "lat", "lon", "timezone"} using Open-Meteo's free
      geocoding (no key). Best match only. None if nothing found / offline.
    - "name" is the display form, e.g. "Vancouver, British Columbia, Canada".
    """
    try:
        q = urllib.parse.urlencode({"name": name.strip(), "count": 1, "language": "en", "format": "json"})
        req = urllib.request.Request(f"{GEOCODE_URL}?{q}", headers={"User-Agent": "KillModeDesktop/3.0"})
        with urllib.request.urlopen(req, timeout=15, context=ssl.create_default_context()) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        r = (raw.get("results") or [None])[0]
        if not r:
            return None
        parts = [r.get("name"), r.get("admin1"), r.get("country")]
        return {
            "name": ", ".join(p for p in parts if p),
            "lat": float(r["latitude"]),
            "lon": float(r["longitude"]),
            "timezone": r.get("timezone") or "auto",
        }
    except Exception as exc:
        log.warning("City lookup failed: %s", exc)
        return None

# WMO weather codes -> (short text, kanji glyph for the HUD)
WEATHER_CODES: dict[int, tuple[str, str]] = {
    0: ("Clear", "晴"), 1: ("Mostly clear", "晴"), 2: ("Partly cloudy", "曇"), 3: ("Overcast", "曇"),
    45: ("Fog", "霧"), 48: ("Freezing fog", "霧"),
    51: ("Light drizzle", "雨"), 53: ("Drizzle", "雨"), 55: ("Heavy drizzle", "雨"),
    56: ("Freezing drizzle", "雨"), 57: ("Freezing drizzle", "雨"),
    61: ("Light rain", "雨"), 63: ("Rain", "雨"), 65: ("Heavy rain", "雨"),
    66: ("Freezing rain", "雨"), 67: ("Freezing rain", "雨"),
    71: ("Light snow", "雪"), 73: ("Snow", "雪"), 75: ("Heavy snow", "雪"), 77: ("Snow grains", "雪"),
    80: ("Showers", "雨"), 81: ("Showers", "雨"), 82: ("Heavy showers", "雨"),
    85: ("Snow showers", "雪"), 86: ("Snow showers", "雪"),
    95: ("Thunderstorm", "雷"), 96: ("Storm + hail", "雷"), 99: ("Storm + hail", "雷"),
}


def describe(code: Optional[int]) -> tuple[str, str]:
    if code is None:
        return ("Unknown", "空")
    return WEATHER_CODES.get(int(code), ("Unknown", "空"))


# ══════════════════════════════════════════════════════════════════════════════
# SUNRISE / SUNSET (offline)
# ══════════════════════════════════════════════════════════════════════════════
def sun_times(unix_time: float, lat: float, lon: float) -> tuple[Optional[float], Optional[float]]:
    """
    SPEC:
    - Standard "sunrise equation" (NOAA-style, accurate to ~1-2 minutes).
    - Input: any moment on the wanted day (Unix seconds), latitude, longitude
      (east positive, so western Canada is about -120).
    - Output: (sunrise, sunset) as Unix seconds, or (None, None) for polar
      day/night. Pure math - no internet.
    """
    try:
        j_date = unix_time / 86400.0 + 2440587.5
        n = math.ceil(j_date - 2451545.0 + 0.0008)
        j_star = n - lon / 360.0
        m = (357.5291 + 0.98560028 * j_star) % 360.0
        m_r = math.radians(m)
        c = 1.9148 * math.sin(m_r) + 0.02 * math.sin(2 * m_r) + 0.0003 * math.sin(3 * m_r)
        lam = (m + c + 180.0 + 102.9372) % 360.0
        lam_r = math.radians(lam)
        j_transit = 2451545.0 + j_star + 0.0053 * math.sin(m_r) - 0.0069 * math.sin(2 * lam_r)
        sin_d = math.sin(lam_r) * math.sin(math.radians(23.4397))
        cos_d = math.cos(math.asin(sin_d))
        phi = math.radians(lat)
        cos_w = (math.sin(math.radians(-0.833)) - math.sin(phi) * sin_d) / (math.cos(phi) * cos_d)
        if cos_w < -1.0 or cos_w > 1.0:
            return (None, None)
        w = math.degrees(math.acos(cos_w))
        rise = (j_transit - w / 360.0 - 2440587.5) * 86400.0
        sset = (j_transit + w / 360.0 - 2440587.5) * 86400.0
        return (rise, sset)
    except Exception:
        return (None, None)


# ══════════════════════════════════════════════════════════════════════════════
# WEATHER SERVICE
# ══════════════════════════════════════════════════════════════════════════════
class WeatherService:
    """
    SPEC:
    - start(): background thread; fetches now, then every refresh_minutes.
    - data(): dict for the HUD:
        {"location", "online" (last fetch worked), "fetched_at",
         "current": {temp_c, feels_c, humidity, wind_kmh, code, text, glyph, is_day} | None,
         "days": [{date_unix, code, text, glyph, max_c, min_c}, ...],
         "sunrise", "sunset" (today, Unix s), "sun_source": "open-meteo" | "calculated",
         "events": [{date, title}]}
    - Never raises. A failed fetch keeps the previous/cached data.
    """

    def __init__(self, location: dict[str, Any], refresh_minutes: int = 15) -> None:
        self._loc = location
        self._refresh_s = max(300, int(refresh_minutes) * 60)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        cached = read_json(CACHE_FILE, {})
        self._payload: dict[str, Any] = cached if isinstance(cached, dict) else {}
        self._online = False
        self._events = load_events()

    def start(self) -> None:
        threading.Thread(target=self._run, name="weather", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def refresh_now(self) -> None:
        self._wake.set()

    def reload_events(self) -> None:
        self._events = load_events()

    def set_location(self, loc: dict[str, Any]) -> None:
        """Switch to a new location and fetch straight away (old weather dropped)."""
        with self._lock:
            self._loc = dict(loc)
            self._payload = {}
            self._online = False
        self._wake.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            ok = self._fetch()
            # Retry sooner (2 min) after a failure, otherwise the normal interval.
            self._wake.wait(self._refresh_s if ok else 120)
            self._wake.clear()

    def _fetch(self) -> bool:
        if not has_location(self._loc):
            return True   # no city set yet - nothing to fetch (not an error)
        params = {
            "latitude": self._loc.get("lat"),
            "longitude": self._loc.get("lon"),
            "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m,is_day",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset",
            "timezone": self._loc.get("timezone", "auto"),
            "timeformat": "unixtime",
            "forecast_days": 4,
        }
        url = f"{API_URL}?{urllib.parse.urlencode(params)}"
        try:
            ctx = ssl.create_default_context()
            req = urllib.request.Request(url, headers={"User-Agent": "KillModeDesktop/1.0"})
            with urllib.request.urlopen(req, timeout=15, context=ctx) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            payload = {"raw": raw, "fetched_at": time.time()}
            with self._lock:
                self._payload = payload
                self._online = True
            write_json_atomic(CACHE_FILE, payload)
            log.info("Weather updated for %s.", self._loc.get("name"))
            return True
        except Exception as exc:
            with self._lock:
                self._online = False
            log.warning("Weather fetch failed (showing last known weather): %s", exc)
            return False

    def data(self) -> dict[str, Any]:
        with self._lock:
            payload = dict(self._payload)
            online = self._online
        raw = payload.get("raw") or {}
        current = None
        days: list[dict[str, Any]] = []
        sunrise = sunset = None
        sun_source = "calculated"
        try:
            cur = raw.get("current") or {}
            if cur:
                text, glyph = describe(cur.get("weather_code"))
                current = {
                    "temp_c": cur.get("temperature_2m"),
                    "feels_c": cur.get("apparent_temperature"),
                    "humidity": cur.get("relative_humidity_2m"),
                    "wind_kmh": cur.get("wind_speed_10m"),
                    "code": cur.get("weather_code"),
                    "text": text, "glyph": glyph,
                    "is_day": bool(cur.get("is_day", 1)),
                }
            daily = raw.get("daily") or {}
            times = daily.get("time") or []
            now = time.time()
            for i, t in enumerate(times):
                code = (daily.get("weather_code") or [None] * len(times))[i]
                text, glyph = describe(code)
                days.append({
                    "date_unix": t, "code": code, "text": text, "glyph": glyph,
                    "max_c": (daily.get("temperature_2m_max") or [None] * len(times))[i],
                    "min_c": (daily.get("temperature_2m_min") or [None] * len(times))[i],
                })
                rise = (daily.get("sunrise") or [None] * len(times))[i]
                sset = (daily.get("sunset") or [None] * len(times))[i]
                # "today" = the day whose sunset hasn't long passed
                if rise and sset and sunrise is None and now < float(sset) + 6 * 3600:
                    sunrise, sunset, sun_source = float(rise), float(sset), "open-meteo"
        except Exception as exc:
            log.debug("Weather parse issue: %s", exc)
        if sunrise is None and has_location(self._loc):
            sunrise, sunset = sun_times(time.time(), float(self._loc["lat"]), float(self._loc["lon"]))
            sun_source = "calculated"
        return {
            "location": self._loc.get("name", ""),
            "location_set": has_location(self._loc),
            "online": online,
            "fetched_at": payload.get("fetched_at"),
            "current": current,
            "days": days,
            "sunrise": sunrise,
            "sunset": sunset,
            "sun_source": sun_source,
            "events": list(self._events),
        }
