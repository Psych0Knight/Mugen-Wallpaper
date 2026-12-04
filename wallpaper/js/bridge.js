/* ============================================================================
 * bridge.js — Kill Mode Desktop: talking to the helper
 * ----------------------------------------------------------------------------
 * The wallpaper asks the helper (http://127.0.0.1:<port>) for data on a
 * timer, and sends it commands (launch an app, change mode, focus a window).
 *   /state    every 300 ms (1 s while asleep) - mode, vitals, new events
 *   /apps     every 4 s                       - launcher list + running dots
 *   /windows  every 2 s, Kill Mode main screen - open windows list
 *   /weather  every 5 min                     - weather, sun times, events
 * If the helper isn't running, everything keeps animating and the HUD shows
 * "HELPER OFFLINE"; it reconnects by itself once the helper starts.
 * Commands carry the header X-KillMode: 1 (the helper refuses commands
 * without it - see server.py).
 * v1.0 2026-12-01
 * v1.3 2026-12-01  B.get() for one-off reads (the SYS settings panel).
 * ==========================================================================*/
(function () {
  "use strict";
  const KM = window.KM;

  const B = (KM.bridge = {
    online: false,
    state: null,
    apps: null,
    weather: null,
    windows: [],
    since: 0,
    firstState: true,
    on: { state: [], event: [], apps: [], weather: [], windows: [], online: [] },
    _timers: {},
    _failures: 0,
    _wantWindows: false,
  });

  B.base = () => "http://127.0.0.1:" + (parseInt(KM.props.helperPort, 10) || 47474);

  B.emit = function (kind, payload) {
    for (const fn of B.on[kind]) {
      try { fn(payload); } catch (e) { console.error("bridge listener", kind, e); }
    }
  };

  async function getJSON(path, timeoutMs) {
    const ctrl = new AbortController();
    const t = setTimeout(() => ctrl.abort(), timeoutMs || 1500);
    try {
      const r = await fetch(B.base() + path, { cache: "no-store", signal: ctrl.signal });
      if (!r.ok) throw new Error("HTTP " + r.status);
      return await r.json();
    } finally {
      clearTimeout(t);
    }
  }

  /** One-off read (e.g. /settings). Returns the JSON, or {ok:false} if offline. */
  B.get = async function (path) {
    if (KM.demo && KM.demo.active) return KM.demo.get(path);
    try {
      return await getJSON(path, 4000);
    } catch (e) {
      return { ok: false, message: "Helper offline" };
    }
  };

  /** Send a command. Returns the helper's JSON reply, or {ok:false} if offline. */
  B.post = async function (path, body) {
    if (KM.demo && KM.demo.active) return KM.demo.post(path, body);
    const ctrl = new AbortController();
    const t = setTimeout(() => ctrl.abort(), 3000);
    try {
      const r = await fetch(B.base() + path, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-KillMode": "1" },
        body: JSON.stringify(body || {}),
        signal: ctrl.signal,
      });
      return await r.json();
    } catch (e) {
      return { ok: false, message: "Helper offline" };
    } finally {
      clearTimeout(t);
    }
  };

  function setOnline(v) {
    if (v === B.online) return;
    B.online = v;
    if (!v) B.firstState = true;
    B.emit("online", v);
  }

  async function pollState() {
    let delay = 300;
    try {
      const s = await getJSON("/state?since=" + B.since, 1200);
      B._failures = 0;
      setOnline(true);
      const events = s.events || [];
      if (B.firstState) {
        // Don't replay old toasts after (re)connecting - just take the mode.
        B.firstState = false;
      } else {
        for (const e of events) B.emit("event", e);
      }
      B.since = s.seq || B.since;
      B.state = s;
      B.emit("state", s);
      if (s.mode === "sleep") delay = 1000;
    } catch (e) {
      B._failures++;
      if (B._failures >= 3) setOnline(false);
      delay = B._failures > 10 ? 3000 : 1000;
    }
    B._timers.state = setTimeout(pollState, delay);
  }

  async function pollApps() {
    try {
      if (B.online) {
        B.apps = await getJSON("/apps", 2500);
        B.emit("apps", B.apps);
      }
    } catch (e) { /* next round */ }
    B._timers.apps = setTimeout(pollApps, B.apps ? 4000 : 1500);
  }

  async function pollWindows() {
    try {
      if (B.online && B._wantWindows) {
        const w = await getJSON("/windows", 2500);
        B.windows = w.windows || [];
        B.emit("windows", B.windows);
      }
    } catch (e) { /* next round */ }
    B._timers.windows = setTimeout(pollWindows, 2000);
  }

  async function pollWeather() {
    let delay = 5 * 60 * 1000;
    try {
      if (B.online) {
        B.weather = await getJSON("/weather", 4000);
        B.emit("weather", B.weather);
      } else {
        delay = 5000;
      }
    } catch (e) {
      delay = 15000;
    }
    B._timers.weather = setTimeout(pollWeather, delay);
  }

  /** Ask for the open-windows list only when it's on screen. */
  B.wantWindows = function (v) {
    B._wantWindows = !!v;
  };

  B.refreshApps = function () {
    clearTimeout(B._timers.apps);
    pollApps();
  };

  B.start = function () {
    if (KM.demo && KM.demo.active) {
      KM.demo.startBridge(B);
      return;
    }
    pollState();
    pollApps();
    pollWindows();
    pollWeather();
    // Weather as soon as we connect, not 5 minutes later.
    B.on.online.push((v) => {
      if (v) {
        clearTimeout(B._timers.weather);
        pollWeather();
        B.refreshApps();
      }
    });
  };
})();
