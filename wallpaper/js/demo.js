/* ============================================================================
 * demo.js — Kill Mode Desktop: preview without the helper
 * ----------------------------------------------------------------------------
 * Open the wallpaper in a normal browser with ?demo=1 to see it working with
 * made-up data (no helper needed). Handy for checking the look:
 *   index.html?demo=1&role=main&mode=kill
 *   index.html?demo=1&role=side&mode=kill
 * Keys in demo: 1 = Passive, 2 = Kill, 3 = Sleep, L = listening on/off,
 *               T = idle trance on/off, D = dawn glow on/off,
 *               V = show a voice "Did you mean...?" (also &suggest=1),
 *               S = SYS settings panel open/close (also &sys=1).
 * Add &clean=1 to hide the HUD (eye and smoke only - used for still images).
 * Inside Lively this file does nothing (no ?demo=1 in the address).
 * v1.0 2026-12-01
 * v1.3 2026-12-01  Fake /settings + /system for the SYS panel.
 * v1.4 2026-12-03  (project v2.8) Fake widgets / mode lock / AFK and /dock edits.
 * ==========================================================================*/
(function () {
  "use strict";
  const KM = window.KM;
  const q = KM.query;

  const D = (KM.demo = { active: q.get("demo") === "1" });
  if (!D.active) return;

  let seq = 1;
  const events = [];
  const state = {
    ok: true, version: "demo",
    mode: ["passive", "kill", "sleep"].includes(q.get("mode")) ? q.get("mode") : "passive",
    listening: q.get("listen") === "1",
    voice: { available: false },
    hotkey: true,
    idle_trance_seconds: 300,
    vitals: {},
  };
  D.trance = q.get("trance") === "1";
  // ?clean=1 - no HUD, no launcher: just the eye/smoke (used to render the
  // still images in theme\images: desktop fallback, lock screen, GX wallpaper).
  D.clean = q.get("clean") === "1";
  if (D.clean) document.documentElement.classList.add("clean");
  D.forceDawn = q.get("dawn") === "1";
  if (q.get("suggest") === "1") {
    setTimeout(() => push({ type: "voice", stage: "suggest", text: "open this cord",
      options: ["Open Discord", "Open Comms", "Activate: Passive Mode"] }), 1200);
  }
  if (q.get("sys") === "1") {
    setTimeout(() => push({ type: "settings", show: true }), 1200);
  }

  const apps = {
    categories: [
      { id: "browsers", name: "Browsers", glyph: "網" },
      { id: "launchers", name: "Games", glyph: "戦" },
      { id: "vpn", name: "VPN", glyph: "隠" },
      { id: "design", name: "Unity", glyph: "創" },
      { id: "files", name: "Files", glyph: "蔵" },
      { id: "comms", name: "Comms", glyph: "声" },
    ],
    apps: [
      { id: "opera_gx", name: "Opera GX", category: "browsers", running: true },
      { id: "brave", name: "Brave", category: "browsers", running: false },
      { id: "steam", name: "Steam", category: "launchers", running: true },
      { id: "curseforge", name: "CurseForge", category: "launchers", running: false },
      { id: "epic", name: "Epic Games", category: "launchers", running: false },
      { id: "bsg", name: "BSG Launcher", category: "launchers", running: false },
      { id: "minecraft", name: "Minecraft", category: "launchers", running: false },
      { id: "proton_vpn", name: "Proton VPN", category: "vpn", running: true },
      { id: "unity_hub", name: "Unity Hub", category: "design", running: false },
      { id: "explorer", name: "File Explorer", category: "files", running: false },
      { id: "recycle_bin", name: "Recycle Bin", category: "files", running: false },
      { id: "discord", name: "Discord", category: "comms", running: true },
    ],
    favourites: ["opera_gx", "explorer", "steam", "discord", "brave"],
  };

  const now = Date.now() / 1000;
  const dayStart = new Date(); dayStart.setHours(0, 0, 0, 0);
  const ds = dayStart.getTime() / 1000;
  const weather = {
    location: "Your City", location_set: true, online: true, fetched_at: now,
    current: { temp_c: -4.2, feels_c: -9, humidity: 81, wind_kmh: 14, code: 71, text: "Light snow", glyph: "雪", is_day: true },
    days: [
      { date_unix: ds, code: 71, text: "Light snow", glyph: "雪", max_c: -1, min_c: -7 },
      { date_unix: ds + 86400, code: 3, text: "Overcast", glyph: "曇", max_c: 0, min_c: -6 },
      { date_unix: ds + 172800, code: 0, text: "Clear", glyph: "晴", max_c: 2, min_c: -9 },
      { date_unix: ds + 259200, code: 61, text: "Light rain", glyph: "雨", max_c: 4, min_c: -1 },
    ],
    sunrise: ds + 7.7 * 3600, sunset: ds + 16.35 * 3600, sun_source: "demo",
    events: [{ date: "12-25", title: "Christmas" }, { date: "01-01", title: "New Year" },
      { date: new Date(Date.now() + 3 * 86400000).toISOString().slice(5, 10), title: "Wipe day" }],
  };
  const windows = [
    { hwnd: 1, title: "Opera GX - New tab", process: "opera.exe", minimized: false },
    { hwnd: 2, title: "Steam", process: "steam.exe", minimized: false },
    { hwnd: 3, title: "Discord | #general", process: "discord.exe", minimized: true },
    { hwnd: 4, title: "Proton VPN", process: "protonvpn.exe", minimized: true },
    { hwnd: 5, title: "Visual Studio Code", process: "code.exe", minimized: false },
  ];

  function push(e) { e.seq = ++seq; events.push(e); }

  function tickVitals(t) {
    state.vitals = {
      cpu_percent: 22 + 18 * Math.sin(t * 0.4) + 6 * Math.sin(t * 1.7),
      gpu_percent: 35 + 25 * Math.sin(t * 0.25 + 1),
      cpu_temp_c: 54 + 8 * Math.sin(t * 0.2),
      gpu_temp_c: 61 + 6 * Math.sin(t * 0.15 + 2),
      ram_used_gb: 14.2 + Math.sin(t * 0.1), ram_total_gb: 31.9,
      vram_used_gb: 3.1 + 0.4 * Math.sin(t * 0.3), vram_total_gb: 8.0,
      net_down_bps: Math.max(0, 900000 + 800000 * Math.sin(t * 0.9) + 300000 * Math.sin(t * 3.1)),
      net_up_bps: Math.max(0, 90000 + 60000 * Math.sin(t * 1.3)),
      vpn_connected: true, vpn_adapter: "ProtonVPN",
      idle_seconds: D.trance ? 9999 : 3,
      sources: { psutil: true, nvml: true, lhm: true },
    };
  }

  D.startBridge = function (B) {
    B.online = true;
    B.emit("online", true);
    if (!D.clean) {
      B.apps = apps;
      B.emit("apps", apps);
    }
    B.weather = weather;
    B.emit("weather", weather);
    B.windows = windows;
    B.emit("windows", windows);
    let lastSeq = seq;
    setInterval(() => {
      tickVitals(performance.now() / 1000);
      state.seq = seq;
      for (const e of events.filter((x) => x.seq > lastSeq)) B.emit("event", e);
      lastSeq = seq;
      B.state = state;
      B.emit("state", state);
    }, 300);
    // Fake audio so the rings move.
    setInterval(() => {
      const t = performance.now() / 1000;
      const arr = [];
      for (let i = 0; i < 128; i++) arr.push(Math.max(0, 0.35 * Math.sin(t * 6 + i * 0.3) * Math.exp(-i / 50) + 0.25 * Math.random() * Math.exp(-i / 70)));
      window.livelyAudioListener(arr);
    }, 50);
    window.livelyCurrentTrack(JSON.stringify({ Title: "Signal Lost", Artist: "Unknown Artist", AlbumTitle: "Night Ops" }));
  };

  const sys = {
    ok: true, version: "demo", start_at_login: true, start_at_login_why: "", login_task: "enabled",
    windhawk_task: "enabled", voice_replies: false, voice: false, hide_taskbar: false, voice_lines: true, start_mode: "passive",
    admin: true, lively: true,
    widgets: { readout: true, clock: true, active: true, dock: true, favourites: true, modes: true,
      side_glyph: true, side_clock: true, particles: true, scanlines: true },
    mode_lock: "", afk_sleep_seconds: 600,
  };

  D.get = async function (path) {
    if (path === "/settings") return Object.assign({}, sys);
    return { ok: false };
  };

  D.post = async function (path, body) {
    if (path === "/settings") {
      const k = body.key;
      if (k === "start_at_login") sys.start_at_login = !!body.value;
      else if (k === "windhawk_at_login") sys.windhawk_task = body.value ? "enabled" : "disabled";
      else if (k === "voice") sys.voice = !!body.value;
      else if (k === "hide_taskbar") sys.hide_taskbar = !!body.value;
      else if (k === "start_mode") sys.start_mode = body.value;
      else if (k === "widget") sys.widgets[body.value.name] = !!body.value.on;
      else if (k === "mode_lock") sys.mode_lock = body.value;
      else if (k === "afk_sleep_seconds") sys.afk_sleep_seconds = body.value;
      state.widgets = Object.assign({}, sys.widgets);
      state.mode_lock = sys.mode_lock;
      const msg = {
        start_at_login: sys.start_at_login ? "Kill Mode will start at login." : "Kill Mode will NOT start at login.",
        windhawk_at_login: sys.windhawk_task === "enabled" ? "Windhawk will start at login." : "Windhawk will NOT start at login.",
        hide_taskbar: sys.hide_taskbar ? "Taskbar locked away." : "Taskbar is back.",
        voice: sys.voice ? "Voice is ON (commands + SHADOW)." : "Voice is OFF (commands + SHADOW).",
        start_mode: "Starts in " + sys.start_mode + " mode.",
      }[k];
      return Object.assign({}, sys, { message: msg || "Saved." });
    }
    if (path === "/system") {
      return { ok: true, message: "(demo) " + body.action + " - nothing happens in the preview." };
    }
    if (path === "/mode") {
      const order = { passive: "kill", kill: "sleep", sleep: "passive" };
      const m = body.mode === "cycle" ? order[state.mode] : body.mode;
      state.mode = m;
      push({ type: "mode", mode: m, source: "hud" });
      return { ok: true, mode: m };
    }
    if (path === "/launch") {
      const app = apps.apps.find((a) => a.id === body.id);
      push({ type: "launch", id: body.id, name: app ? app.name : body.id, status: "launching" });
      setTimeout(() => push({ type: "launch", id: body.id, name: app ? app.name : body.id, status: "online" }), 1500);
      return { ok: true, status: "launching" };
    }
    if (path === "/apps/add") return { ok: true, status: "dialog" };
    if (path === "/dock") {
      const cats = apps.categories;
      const i = cats.findIndex((c) => c.id === body.id);
      const a = body.action;
      if (a === "add" && cats.length < 6) cats.push({ id: "new" + cats.length, name: "New", glyph: "星" });
      else if (a === "remove" && i >= 0) { apps.apps.forEach((x) => { if (x.category === body.id) x.category = ""; }); cats.splice(i, 1); }
      else if (a === "move" && i >= 0) { const j = i + body.dir; if (j >= 0 && j < cats.length) [cats[i], cats[j]] = [cats[j], cats[i]]; }
      else if (a === "glyph" && i >= 0) cats[i].glyph = "夢";
      else if (a === "rename" && i >= 0) cats[i].name = cats[i].name + "!";
      else if (a === "assign") { const x = apps.apps.find((q) => q.id === body.app_id); if (x) x.category = body.category; }
      else if (a === "unassign") { const x = apps.apps.find((q) => q.id === body.app_id); if (x) x.category = ""; }
      apps.categories = cats.slice();
      apps.apps = apps.apps.map((x) => Object.assign({}, x));
      KM.bridge.emit("apps", apps);
      return { ok: true, message: "(demo) " + a };
    }
    return { ok: true };
  };

  window.addEventListener("keydown", (e) => {
    const k = e.key.toLowerCase();
    if (k === "1" || k === "2" || k === "3") {
      const m = { 1: "passive", 2: "kill", 3: "sleep" }[k];
      state.mode = m;
      push({ type: "mode", mode: m, source: "demo" });
    } else if (k === "l") {
      state.listening = !state.listening;
    } else if (k === "t") {
      D.trance = !D.trance;
    } else if (k === "d") {
      D.forceDawn = !D.forceDawn;
    } else if (k === "s") {
      push({ type: "settings", show: !(KM.settings && KM.settings.open) });
    } else if (k === "v") {
      push({ type: "voice", stage: "suggest", text: "open this cord", options: ["Open Discord", "Open Comms", "Activate: Passive Mode"] });
    }
  });
})();
