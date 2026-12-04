/* ============================================================================
 * settings.js — Kill Mode Desktop: the SYS panel (settings + failsafe)
 * ----------------------------------------------------------------------------
 * Once Windhawk hides the taskbar, the tray icon can't be reached - so the
 * helper's settings live here too. Main screen, bottom-left: the "設 SYS"
 * button (or say "open settings").
 *
 *   START AT LOGIN     on/off  - off = Kill Mode won't start when you sign in
 *   WINDHAWK AT LOGIN  on/off  - the \KillMode\Windhawk task
 *   TASKBAR            hidden/shown - the Windows taskbar locked away (v1.9)
 *   VOICE              on/off  - push-to-talk commands AND SHADOW's replies (v1.7)
 *   WEATHER CITY       type your city (v3.0) - weather + real sunrise glow
 *   START MODE         passive / kill / sleep (click to cycle)
 *   RESCAN APPS · CONFIG · LOG · LIVELY (opens Lively's window - no tray needed)
 *   RESTART HELPER     - restarts it (after unzipping an update)
 *   QUIT HELPER        - stops the helper (start again: start_helper.bat)
 *   EMERGENCY STOP     - autostart off for everything, wallpaper closed,
 *                        normal taskbar back, helper quits
 * QUIT and EMERGENCY STOP need a second click within 4 s (no accidents).
 *
 * v2.8 - three tabs:
 *   SYSTEM   everything above
 *   DOCK     edit the app dock: 0-6 categories. Per category: GLYPH (click to
 *            cycle the kanji), RENAME (a small Windows name box opens - Lively
 *            doesn't pass typing to the wallpaper), move left/right, remove
 *            (click twice). Its apps show as chips: x takes one out of the dock
 *            (kept as "unsorted"), + APP lists every other app to drop in, or
 *            BROWSE to pick a program file. + NEW CATEGORY asks for a name.
 *   WIDGETS  show/hide each on-screen piece (both screens), MODE LOCK
 *            (off / Passive 24/7 / Kill 24/7) and AFK SLEEP time.
 * The SYS button itself can't be hidden (it's the way back in).
 * Talks to the helper: GET /settings, POST /settings, POST /system.
 * v1.0 2026-12-01 (project v1.3)
 * v1.1 2026-12-03 (project v2.8) DOCK + WIDGETS tabs
 * ==========================================================================*/
(function () {
  "use strict";
  const KM = window.KM;
  const $ = KM.$;

  const P = (KM.settings = {
    open: false,
    view: null,
    busy: false,
    armed: "",        // action waiting for its confirm click
    armTimer: 0,
    tab: "sys",
    dockPick: null,   // category whose "+ APP" list is open
  });

  // v2.8: on-screen pieces that can be hidden (keys match settings "widgets").
  const WIDGETS = [
    ["readout", "STATUS (TOP LEFT)"],
    ["clock", "CLOCK"],
    ["active", "ACTIVE WINDOWS (KILL)"],
    ["dock", "APP DOCK (KILL)"],
    ["favourites", "FAVOURITES (PASSIVE)"],
    ["modes", "MODE + TASKBAR BUTTONS"],
    ["side_glyph", "SIDE SCREEN KANJI"],
    ["side_clock", "SIDE CLOCK + WEATHER"],
    ["particles", "EMBERS + ASH"],
    ["scanlines", "SCANLINES"],
  ];
  const LOCKS = ["", "passive", "kill"];
  const AFK = [0, 300, 600, 900, 1800, 3600];

  const MODES = ["passive", "kill", "sleep"];

  const TASK_TEXT = {
    enabled: "",
    disabled: "WINDOWS TASK IS OFF - RUN START_HERE.BAT",
    missing: "LOGIN TASK NOT INSTALLED - RUN START_HERE.BAT",
    unknown: "",
  };

  // ── open / close ──────────────────────────────────────────────────────────
  P.init = function () {
    const btn = $("sys-btn");
    const box = $("settings");
    if (!btn || !box) return;           // side screen
    btn.addEventListener("click", (e) => { e.stopPropagation(); P.toggle(); });
    $("sys-close").addEventListener("click", (e) => { e.stopPropagation(); P.hide(); });
    box.addEventListener("click", (e) => e.stopPropagation());

    for (const row of box.querySelectorAll(".st-row")) {
      const key = row.dataset.key;
      row.querySelector(".st-v").addEventListener("click", () => onRow(key));
    }
    for (const b of box.querySelectorAll("[data-act]")) {
      b.addEventListener("click", () => onAction(b.dataset.act, b));
    }
    for (const b of box.querySelectorAll(".st-tabs [data-tab]")) {
      b.addEventListener("click", () => setTab(b.dataset.tab));
    }
    $("st-dock").addEventListener("click", onDockClick);
    $("st-widgets").addEventListener("click", onWidgetClick);
  };

  function setTab(tab) {
    P.tab = tab;
    disarm();
    for (const b of document.querySelectorAll("#settings .st-tabs [data-tab]")) b.classList.toggle("on", b.dataset.tab === tab);
    for (const p of document.querySelectorAll("#settings .st-pane")) p.classList.toggle("on", p.dataset.pane === tab);
    if (tab === "dock") P.renderDock();
    if (tab === "widgets") renderWidgets();
    setMsg("", "");
  }

  P.toggle = function () {
    if (P.open) P.hide();
    else P.show();
  };

  P.show = async function () {
    const box = $("settings");
    if (!box) return;
    P.open = true;
    box.classList.add("show");
    document.body.classList.add("sys-open");
    setMsg("READING SETTINGS...", "");
    await P.refresh(true);
  };

  P.hide = function () {
    const box = $("settings");
    P.open = false;
    disarm();
    if (box) box.classList.remove("show");
    document.body.classList.remove("sys-open");
  };

  P.refresh = async function (clearMsg) {
    const v = await KM.bridge.get("/settings");
    if (!v || !v.ok) {
      render(null);
      setMsg("HELPER OFFLINE - NOTHING TO CHANGE. RUN start_helper.bat OR STOP_KILLMODE.bat", "bad");
      return;
    }
    render(v);
    if (clearMsg) setMsg("", "");
  };

  // ── drawing ───────────────────────────────────────────────────────────────
  function setRow(key, valueText, on, sub, enabled) {
    const row = document.querySelector('.st-row[data-key="' + key + '"]');
    if (!row) return;
    const v = row.querySelector(".st-v");
    v.textContent = valueText;
    v.classList.toggle("on", !!on);
    v.disabled = enabled === false;
    row.classList.toggle("disabled", enabled === false);
    row.querySelector(".st-sub").textContent = sub || "";
  }

  function render(v) {
    P.view = v;
    const box = $("settings");
    if (!box) return;
    box.classList.toggle("offline", !v);
    if (!v) {
      for (const key of ["start_at_login", "windhawk_at_login", "hide_taskbar", "voice", "weather_city", "start_mode"]) {
        setRow(key, "--", false, "", false);
      }
      $("st-foot").textContent = "";
      return;
    }

    let loginSub = "";
    if (!v.start_at_login && v.start_at_login_why) loginSub = "OFF: " + v.start_at_login_why.toUpperCase();
    else if (v.start_at_login) loginSub = TASK_TEXT[v.login_task] || "";
    setRow("start_at_login", v.start_at_login ? "ON" : "OFF", v.start_at_login, loginSub, true);

    const wh = v.windhawk_task;
    if (wh === "enabled" || wh === "disabled") {
      setRow("windhawk_at_login", wh === "enabled" ? "ON" : "OFF", wh === "enabled", "", true);
    } else if (wh === "missing") {
      setRow("windhawk_at_login", "N/A", false, "NOT SET UP YET (apps\\Windhawk)", false);
    } else {
      setRow("windhawk_at_login", "?", false, "CAN'T READ THE TASK (NO ADMIN RIGHTS)", true);
    }

    setRow("hide_taskbar", v.hide_taskbar ? "HIDDEN" : "SHOWN", v.hide_taskbar,
      v.hide_taskbar ? "WIN KEY = START MENU · ALT+TAB · ACTIVE LIST" : "", true);
    setRow("voice", v.voice ? "ON" : "OFF", v.voice,
      "COMMANDS (HOLD 7+4) + SHADOW'S REPLIES" + (v.voice_lines ? "" : " · NO VOICE LINES YET"), true);

    const city = String(v.weather_city || "");
    setRow("weather_city", city ? "CHANGE" : "SET", !!city,
      city ? city.toUpperCase() : "NOT SET - NO WEATHER OR SUNRISE GLOW UNTIL YOU PICK A CITY", true);
    setRow("start_mode", String(v.start_mode || "passive").toUpperCase(), true, "MODE AFTER THE HELPER STARTS", true);

    renderWidgets();
    if (P.tab === "dock") P.renderDock();
    $("st-foot").textContent =
      "v" + (v.version || "?") +
      "  ·  ADMIN " + (v.admin ? "YES" : "NO") +
      "  ·  LIVELY CLI " + (v.lively ? "FOUND" : "NOT FOUND");
  }

  function setMsg(text, kind) {
    const m = $("st-msg");
    if (!m) return;
    m.textContent = text || "";
    m.className = "st-msg" + (kind ? " " + kind : "");
  }

  // ── actions ───────────────────────────────────────────────────────────────
  async function onRow(key) {
    const v = P.view;
    if (!v || P.busy) return;
    let value;
    if (key === "start_at_login") value = !v.start_at_login;
    else if (key === "windhawk_at_login") value = v.windhawk_task !== "enabled";
    else if (key === "voice") value = !v.voice;
    else if (key === "hide_taskbar") value = !v.hide_taskbar;
    else if (key === "start_mode") value = MODES[(MODES.indexOf(v.start_mode) + 1) % MODES.length];
    else if (key === "weather_city") value = true;
    else return;

    P.busy = true;
    setMsg("SAVING...", "");
    const r = await KM.bridge.post("/settings", { key, value });
    P.busy = false;
    if (r && r.version) render(r);
    setMsg(String((r && r.message) || (r && r.ok ? "SAVED" : "FAILED")).toUpperCase(), r && r.ok ? "good" : "bad");
  }

  function disarm() {
    clearTimeout(P.armTimer);
    P.armed = "";
    for (const b of document.querySelectorAll("#settings [data-act]")) {
      b.classList.remove("armed");
      if (b.dataset.label) b.textContent = b.dataset.label;
    }
  }

  async function onAction(act, btn) {
    if (P.busy) return;
    const needsConfirm = act === "quit" || act === "emergency_stop" || act === "restart";
    if (needsConfirm && P.armed !== act) {
      disarm();
      P.armed = act;
      btn.dataset.label = btn.textContent;
      btn.textContent = "CONFIRM?";
      btn.classList.add("armed");
      setMsg(act === "emergency_stop"
        ? "TURNS OFF AUTOSTART (KILL MODE + WINDHAWK), CLOSES THE WALLPAPER, BRINGS THE TASKBAR BACK, QUITS THE HELPER. UNDO: START_HERE.BAT"
        : act === "restart" ? "RESTARTS THE HELPER (PICKS UP UPDATED FILES). BACK IN A FEW SECONDS."
        : "STOPS THE HELPER. THE WALLPAPER STAYS. START IT AGAIN: start_helper.bat", "bad");
      P.armTimer = setTimeout(() => { disarm(); setMsg("", ""); }, 4000);
      return;
    }
    disarm();
    P.busy = true;
    const r = await KM.bridge.post("/system", { action: act });
    P.busy = false;
    setMsg(String((r && r.message) || (r && r.ok ? "DONE" : "FAILED")).toUpperCase(), r && r.ok ? "good" : "bad");
    if (act === "rescan") setMsg("RESCANNING - THE RESULT SHOWS HERE IN A FEW SECONDS...", "good");
  }

  // ── DOCK tab (v2.8) ──────────────────────────────────────────────────────
  function esc(t) {
    return String(t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  }

  P.renderDock = function () {
    const box = $("st-dock");
    if (!box) return;
    const d = KM.launcher && KM.launcher.data;
    if (!d) { box.innerHTML = '<div class="dk-empty">NO APP LIST YET - IS THE HELPER RUNNING?</div>'; return; }
    const max = d.max_categories || 6;
    const cats = d.categories || [];
    const catName = {};
    for (const c of cats) catName[c.id] = c.name;
    let h = '<div class="dk-head">CATEGORIES <b>' + cats.length + "/" + max + "</b></div>";
    if (!cats.length) h += '<div class="dk-empty">NO CATEGORIES - THE DOCK IS HIDDEN. ADD ONE BELOW.</div>';
    cats.forEach((c, i) => {
      const apps = d.apps.filter((a) => a.category === c.id);
      const armed = P.armed === "rm:" + c.id;
      h += '<div class="dk-cat" data-id="' + esc(c.id) + '">' +
        '<div class="dk-line">' +
          '<button class="dk-glyph kanji" data-dk="glyph" title="Change the kanji">' + esc(c.glyph || "?") + "</button>" +
          '<span class="dk-name">' + esc(c.name.toUpperCase()) + "</span>" +
          '<button data-dk="rename">RENAME</button>' +
          '<button data-dk="move" data-dir="-1"' + (i === 0 ? " disabled" : "") + ' title="Move left">◀</button>' +
          '<button data-dk="move" data-dir="1"' + (i === cats.length - 1 ? " disabled" : "") + ' title="Move right">▶</button>' +
          '<button data-dk="remove" class="dk-x' + (armed ? " armed" : "") + '" title="Remove (click twice)">' + (armed ? "SURE?" : "✕") + "</button>" +
        "</div>" +
        '<div class="dk-apps">' +
          apps.map((a) => '<span class="dk-chip">' + esc(a.name.toUpperCase()) +
            '<button data-dk="unassign" data-app="' + esc(a.id) + '" title="Take out of the dock">✕</button></span>').join("") +
          '<button class="dk-plus' + (P.dockPick === c.id ? " on" : "") + '" data-dk="pick">+ APP</button>' +
        "</div>";
      if (P.dockPick === c.id) {
        const others = d.apps.filter((a) => a.category !== c.id);
        h += '<div class="dk-pick">' +
          '<button class="dk-chip dk-browse" data-dk="browse">BROWSE FOR A PROGRAM...</button>' +
          others.map((a) => '<button class="dk-chip" data-dk="assign" data-app="' + esc(a.id) + '">' +
            esc(a.name.toUpperCase()) + "<em>" + esc(a.category ? (catName[a.category] || "?").toUpperCase() : "UNSORTED") + "</em></button>").join("") +
          "</div>";
      }
      h += "</div>";
    });
    h += '<button class="dk-new" data-dk="add"' + (cats.length >= max ? " disabled" : "") + ">+ NEW CATEGORY</button>";
    box.innerHTML = h;
  };

  async function dockPost(body) {
    if (P.busy) return;
    P.busy = true;
    setMsg("SAVING...", "");
    const r = await KM.bridge.post("/dock", body);
    P.busy = false;
    setMsg(String((r && r.message) || (r && r.ok ? "DONE" : "HELPER OFFLINE")).toUpperCase(), r && r.ok ? "good" : "bad");
    if (r && r.ok && !r.pending && KM.bridge.refreshApps) KM.bridge.refreshApps();
  }

  function onDockClick(e) {
    const b = e.target.closest("[data-dk]");
    if (!b || b.disabled) return;
    e.stopPropagation();
    const what = b.dataset.dk;
    const catEl = b.closest(".dk-cat");
    const id = catEl ? catEl.dataset.id : "";
    if (what === "pick") { P.dockPick = P.dockPick === id ? null : id; P.renderDock(); return; }
    if (what === "remove" && P.armed !== "rm:" + id) {
      disarm();
      P.armed = "rm:" + id;
      setMsg("CLICK AGAIN TO REMOVE. ITS APPS ARE KEPT (UNSORTED) AND CAN BE PUT BACK.", "bad");
      P.armTimer = setTimeout(() => { disarm(); P.renderDock(); setMsg("", ""); }, 4000);
      P.renderDock();
      return;
    }
    disarm();
    if (what === "browse") {
      P.dockPick = null;
      KM.bridge.post("/apps/add", { category: id }).then((r) => {
        setMsg(r && r.ok ? "PICK A PROGRAM IN THE FILE BOX THAT OPENED" : String((r && r.message) || "HELPER OFFLINE").toUpperCase(), r && r.ok ? "good" : "bad");
      });
      P.renderDock();
      return;
    }
    if (what === "assign") { P.dockPick = null; dockPost({ action: "assign", app_id: b.dataset.app, category: id }); return; }
    if (what === "unassign") { dockPost({ action: "unassign", app_id: b.dataset.app }); return; }
    if (what === "move") { dockPost({ action: "move", id, dir: Number(b.dataset.dir) }); return; }
    if (what === "glyph" || what === "rename" || what === "remove") { dockPost({ action: what, id }); return; }
    if (what === "add") { dockPost({ action: "add" }); }
  }

  // ── WIDGETS tab (v2.8) ───────────────────────────────────────────────────
  function renderWidgets() {
    const box = $("st-widgets");
    if (!box) return;
    const v = P.view;
    if (!v || !v.widgets) { box.innerHTML = '<div class="dk-empty">HELPER OFFLINE</div>'; return; }
    const lock = v.mode_lock || "";
    const afk = Number(v.afk_sleep_seconds) || 0;
    let h = '<div class="st-row"><span class="st-l">MODE LOCK</span><button class="st-v' + (lock ? " on" : "") +
      '" data-w="lock">' + (lock ? lock.toUpperCase() : "OFF") + '</button><div class="st-sub">' +
      (lock ? "STAYS " + lock.toUpperCase() + " 24/7 - HOTKEY, BUTTONS AND AFK SLEEP CAN'T CHANGE IT" : "") + "</div></div>";
    h += '<div class="st-row"><span class="st-l">AFK SLEEP</span><button class="st-v' + (afk ? " on" : "") +
      '" data-w="afk">' + (afk ? Math.round(afk / 60) + " MIN" : "OFF") + '</button><div class="st-sub">' +
      (afk ? "NO KEYBOARD/MOUSE FOR THAT LONG = SLEEP, NEXT INPUT = BACK" : "") + "</div></div>";
    h += '<div class="wg-head">SHOW ON SCREEN</div><div class="wg-grid">';
    for (const [key, label] of WIDGETS) {
      const on = v.widgets[key] !== false;
      h += '<button class="wg' + (on ? " on" : "") + '" data-w="' + key + '"><i></i>' + label + "</button>";
    }
    h += "</div>";
    box.innerHTML = h;
  }

  async function onWidgetClick(e) {
    const b = e.target.closest("[data-w]");
    const v = P.view;
    if (!b || !v || P.busy) return;
    e.stopPropagation();
    const w = b.dataset.w;
    let key, value;
    if (w === "lock") { key = "mode_lock"; value = LOCKS[(LOCKS.indexOf(v.mode_lock || "") + 1) % LOCKS.length]; }
    else if (w === "afk") {
      const cur = Number(v.afk_sleep_seconds) || 0;
      const i = AFK.indexOf(cur);
      key = "afk_sleep_seconds"; value = AFK[(i + 1) % AFK.length];
    } else { key = "widget"; value = { name: w, on: v.widgets[w] === false }; }
    P.busy = true;
    setMsg("SAVING...", "");
    const r = await KM.bridge.post("/settings", { key, value });
    P.busy = false;
    if (r && r.version) render(r);
    setMsg(String((r && r.message) || (r && r.ok ? "SAVED" : "FAILED")).toUpperCase(), r && r.ok ? "good" : "bad");
  }

  // Voice "open settings" / "close settings", and close when going to Sleep.
  P.onEvent = function (e) {
    if (e.type === "settings") {
      if (e.show) P.show();
      else P.hide();
    } else if (e.type === "mode" && e.mode === "sleep" && P.open) {
      P.hide();
    } else if (e.type === "sys") {
      // v3.0: a background SYS job finished (rescan, weather city).
      if (P.open) { setMsg(String(e.message || "").toUpperCase(), e.ok ? "good" : "bad"); P.refresh(false); }
      if (KM.bridge.refreshApps) KM.bridge.refreshApps();
    } else if (e.type === "dock") {
      // A dock change finished (maybe after the name box) - show it, reload the apps.
      if (P.open) setMsg(String(e.message || "").toUpperCase(), e.ok ? "good" : "bad");
      if (KM.bridge.refreshApps) KM.bridge.refreshApps();
    }
  };
})();
