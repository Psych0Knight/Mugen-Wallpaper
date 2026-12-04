/* ============================================================================
 * util.js — Kill Mode Desktop: shared helpers + Lively hooks
 * ----------------------------------------------------------------------------
 * Loaded first. Creates the global KM object every other script hangs off,
 * and defines the functions Lively calls (they must exist as globals before
 * Lively starts sending data):
 *   livelyPropertyListener(name, value)   - Customise menu settings
 *   livelyAudioListener(array128)         - system audio levels
 *   livelyCurrentTrack(json)              - now playing
 *   livelySystemInformation(json)         - CPU/GPU/RAM/net (fallback vitals)
 *   livelyWallpaperPlaybackChanged(json)  - Lively paused us (fullscreen app)
 * Data that arrives before the rest of the page is ready is just stored on
 * KM and picked up later - nothing is lost.
 * v1.0 2026-12-01
 * ==========================================================================*/
(function () {
  "use strict";

  const KM = (window.KM = window.KM || {});

  // ── Settings (Lively Customise menu) ─────────────────────────────────────
  KM.props = {
    screenRole: 0,      // 0 auto, 1 main, 2 side
    intensity: 60,
    rain: true,
    eyeTracking: true,
    kanji: true,
    clock24: true,
    idleTrance: true,
    dawnGlow: true,
    helperPort: "47474",
  };
  KM.propListeners = [];

  window.livelyPropertyListener = function (name, val) {
    KM.props[name] = val;
    for (const fn of KM.propListeners) {
      try { fn(name, val); } catch (e) { console.error("prop listener", e); }
    }
  };

  // ── Audio (128 values, roughly 0..1) ─────────────────────────────────────
  KM.audio = new Float32Array(128);
  KM.audioLevel = 0;          // smoothed overall loudness 0..1
  KM.audioAt = 0;             // last time audio arrived (ms)
  window.livelyAudioListener = function (arr) {
    if (!arr || !arr.length) return;
    const n = Math.min(128, arr.length);
    let sum = 0;
    for (let i = 0; i < n; i++) {
      const v = Math.max(0, Math.min(1.5, Number(arr[i]) || 0));
      KM.audio[i] = v;
      sum += v;
    }
    KM.audioLevel = Math.min(1, sum / n * 2.2);
    KM.audioAt = performance.now();
  };

  // ── Now playing ──────────────────────────────────────────────────────────
  KM.track = null;
  KM.trackListeners = [];
  window.livelyCurrentTrack = function (data) {
    let obj = null;
    try { obj = typeof data === "string" ? JSON.parse(data) : data; } catch (e) { obj = null; }
    KM.track = obj;
    for (const fn of KM.trackListeners) { try { fn(obj); } catch (e) { console.error(e); } }
  };

  // ── Lively's own system info (used only when the helper is offline) ──────
  KM.livelySys = null;
  window.livelySystemInformation = function (data) {
    try { KM.livelySys = typeof data === "string" ? JSON.parse(data) : data; } catch (e) { /* ignore */ }
  };

  // ── Lively pause (fullscreen app / game) ─────────────────────────────────
  KM.livelyPaused = false;
  window.livelyWallpaperPlaybackChanged = function (data) {
    try {
      const obj = typeof data === "string" ? JSON.parse(data) : data;
      KM.livelyPaused = !!(obj && obj.IsPaused);
      if (KM.onLivelyPause) KM.onLivelyPause(KM.livelyPaused);
    } catch (e) { /* ignore */ }
  };

  // ── Small helpers ────────────────────────────────────────────────────────
  KM.clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);
  KM.lerp = (a, b, t) => a + (b - a) * t;
  KM.approach = (cur, target, rate, dt) => cur + (target - cur) * (1 - Math.exp(-rate * dt));
  KM.easeOutCubic = (t) => 1 - Math.pow(1 - t, 3);
  KM.easeInOutCubic = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
  KM.pad2 = (n) => String(n).padStart(2, "0");
  KM.TAU = Math.PI * 2;

  KM.$ = (id) => document.getElementById(id);
  KM.el = function (tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.textContent = text;
    return e;
  };

  KM.fmtRate = function (bps) {
    if (bps === null || bps === undefined || isNaN(bps)) return "--";
    const b = Number(bps);
    if (b < 1024) return b.toFixed(0) + " B/s";
    if (b < 1024 * 1024) return (b / 1024).toFixed(b < 10240 ? 1 : 0) + " KB/s";
    return (b / 1048576).toFixed(b < 10485760 ? 1 : 0) + " MB/s";
  };

  KM.fmtNum = (v, digits, suffix) =>
    v === null || v === undefined || isNaN(v) ? "--" : Number(v).toFixed(digits || 0) + (suffix || "");

  KM.DAYS = ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"];
  KM.MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];

  KM.fmtTime = function (d, withSeconds) {
    const h = d.getHours(), m = d.getMinutes();
    let s;
    if (KM.props.clock24) s = KM.pad2(h) + ":" + KM.pad2(m);
    else s = ((h % 12) || 12) + ":" + KM.pad2(m);
    if (withSeconds) s += ":" + KM.pad2(d.getSeconds());
    return s;
  };
  KM.ampm = (d) => (KM.props.clock24 ? "" : d.getHours() < 12 ? "AM" : "PM");
  KM.fmtDate = (d) => KM.DAYS[d.getDay()] + " " + KM.pad2(d.getDate()) + " " + KM.MONTHS[d.getMonth()] + " " + d.getFullYear();

  /** Two-letter monogram for an app tile: "Opera GX" -> "OG", "Steam" -> "ST". */
  KM.monogram = function (name) {
    const words = String(name || "?").replace(/[^A-Za-z0-9 .]/g, " ").split(/[\s.]+/).filter(Boolean);
    const first = words[0] || "?";
    // A short all-caps word is an acronym - keep it ("BSG Launcher" -> "BSG").
    if (/^[A-Z0-9]{2,3}$/.test(first)) return first;
    if (words.length >= 2) return (first[0] + words[1][0]).toUpperCase();
    // CamelCase -> its capitals ("CurseForge" -> "CF").
    const caps = first.match(/[A-Z]/g);
    if (caps && caps.length >= 2) return (caps[0] + caps[1]).toUpperCase();
    return (first.length > 1 ? first[0] + first[1] : first[0]).toUpperCase();
  };

  /** URL query flags for browser preview (?role=main&mode=kill&demo=1). */
  KM.query = new URLSearchParams(window.location.search);
})();
