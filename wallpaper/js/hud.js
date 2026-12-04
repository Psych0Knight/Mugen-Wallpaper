/* ============================================================================
 * hud.js — Kill Mode Desktop: everything made of text and panels
 * ----------------------------------------------------------------------------
 * MAIN SCREEN: mode readout (top-left), clock (top-right in Kill, bottom-right
 *   in Passive), open-windows list (left, Kill Mode - click to switch to that
 *   window, since the taskbar is hidden), toasts, LISTENING tag, mode flash.
 * SIDE SCREEN (v1.4): no panels, no grid. One huge mode glyph in the smoke,
 *   a clock with weather and the next calendar event, and floating vitals
 *   readouts that only appear when asked ("show vitals" or a click).
 * v1.0 2026-12-01
 * v1.4 2026-12-01  Telemetry wall removed (feedback: "looks like a grid").
 * ==========================================================================*/
(function () {
  "use strict";
  const KM = window.KM;
  const $ = KM.$;

  const H = (KM.hud = {
    role: "main",
    mode: "passive",
    gauges: {},
    netHist: [],
    log: [],
    toastQ: [],
    toastBusy: false,
    weather: null,
  });

  const MODE_INFO = {
    kill: { glyph: "殺", name: "KILL", flash: "KILL MODE" },
    passive: { glyph: "静", name: "PASSIVE", flash: "PASSIVE MODE" },
    sleep: { glyph: "眠", name: "SLEEP", flash: "SLEEP MODE" },
  };

  // ══════════════════════════════════════════════════════════════════════════
  // INIT
  // ══════════════════════════════════════════════════════════════════════════
  H.init = function (role) {
    H.role = role;
    H.tickClock();
    setInterval(H.tickClock, 1000);
  };

  // ══════════════════════════════════════════════════════════════════════════
  // MODE
  // ══════════════════════════════════════════════════════════════════════════
  H.setMode = function (mode, opts) {
    const info = MODE_INFO[mode] || MODE_INFO.passive;
    const prev = H.mode;
    H.mode = mode;
    if (H.role === "main") {
      $("mode-glyph").textContent = info.glyph;
      $("mode-name").textContent = info.name;
    } else {
      $("side-glyph").textContent = info.glyph;
    }
    if (opts && opts.flash && prev !== mode) H.flash(mode);
    if (opts && opts.log !== false && prev !== mode) H.addLog("MODE -> " + info.name + (opts && opts.source ? " (" + opts.source.toUpperCase() + ")" : ""));
  };

  H.flash = function (mode) {
    const info = MODE_INFO[mode] || MODE_INFO.passive;
    const f = $("mode-flash");
    $("mf-glyph").textContent = info.glyph;
    $("mf-text").textContent = info.flash;
    f.classList.remove("show");
    void f.offsetWidth;
    f.classList.add("show");
    const hud = $("hud");
    hud.classList.remove("glitch");
    void hud.offsetWidth;
    hud.classList.add("glitch");
    setTimeout(() => hud.classList.remove("glitch"), 700);
  };

  // ══════════════════════════════════════════════════════════════════════════
  // CLOCK
  // ══════════════════════════════════════════════════════════════════════════
  H.tickClock = function () {
    const d = new Date();
    const time = KM.fmtTime(d, false);
    const ampm = KM.ampm(d);
    const date = KM.fmtDate(d);
    const sc = $("sleep-clock");
    if (sc) sc.textContent = time + (ampm ? " " + ampm : "");
    if (H.role === "main") {
      $("cm-time").innerHTML = time + (ampm ? '<small>' + ampm + "</small>" : '<small>:' + KM.pad2(d.getSeconds()) + "</small>");
      $("cm-date").textContent = date;
      $("pc-time").textContent = time + (ampm ? " " + ampm : "");
      $("pc-date").textContent = date;
    } else {
      $("sc-time").innerHTML = time + "<small>" + (ampm || ":" + KM.pad2(d.getSeconds())) + "</small>";
      $("sc-date").textContent = date;
    }
  };

  // ══════════════════════════════════════════════════════════════════════════
  // STATUS (main screen readout)
  // ══════════════════════════════════════════════════════════════════════════
  function setStatus(id, cls, text) {
    const dot = $(id), label = $(id + "-t");
    if (!dot) return;
    dot.className = "dot " + cls;
    label.textContent = text;
  }

  H.setOnline = function (online) {
    document.body.classList.toggle("helper-offline", !online);
    if (H.role === "main") setStatus("st-helper", online ? "on" : "bad", online ? "ONLINE" : "OFFLINE");
    H.addLog(online ? "HELPER LINK ESTABLISHED" : "HELPER LINK LOST");
  };

  H.setState = function (s) {
    const v = s.vitals || {};
    if (H.role === "main") {
      setStatus("st-hotkey", s.hotkey ? "on" : "warn", s.hotkey ? "ARMED" : "NOT HOOKED");
      const voice = s.voice || {};
      const vs = { ready: ["on", "READY"], loading: ["warn", "LOADING"], missing: ["off", "NOT INSTALLED"],
        error: ["bad", "ERROR"], disabled: ["off", "OFF"] }[voice.status] || ["off", "OFFLINE"];
      setStatus("st-voice", vs[0], vs[1]);
      if (v.vpn_connected === true) setStatus("st-vpn", "on", "TUNNEL UP");
      else if (v.vpn_connected === false) setStatus("st-vpn", "bad", "EXPOSED");
      else setStatus("st-vpn", "off", "--");
      $("cm-sub").textContent = v.cpu_percent != null
        ? "CPU " + KM.fmtNum(v.cpu_percent, 0, "%") + "   GPU " + KM.fmtNum(v.gpu_percent, 0, "%") +
          "   " + KM.fmtNum(v.cpu_temp_c, 0, "°")
        : "";
    } else {
      H.setVitals(v);
    }
    document.body.classList.toggle("listening", !!s.listening);
  };

  // ══════════════════════════════════════════════════════════════════════════
  // EVENTS FROM THE HELPER
  // ══════════════════════════════════════════════════════════════════════════
  H.onEvent = function (e) {
    switch (e.type) {
      case "launch": {
        const name = String(e.name || "").toUpperCase();
        if (e.status === "launching") { H.toast(name, "LAUNCHING", "info"); H.addLog("LAUNCH " + name); }
        else if (e.status === "online") { H.toast(name, "ONLINE", "good"); H.addLog(name + " ONLINE"); }
        else if (e.status === "failed") { H.toast(name, "FAILED - " + (e.message || "did not start"), "bad"); H.addLog(name + " FAILED"); }
        break;
      }
      case "app_added":
        if (e.status === "failed") H.toast("ADD FAILED", e.message || "", "bad");
        else { H.toast(String(e.name || "APP").toUpperCase(), "ADDED", "good"); H.addLog("ADDED " + String(e.name || "").toUpperCase()); }
        if (KM.bridge.refreshApps) KM.bridge.refreshApps();
        break;
      case "voice":
        H.onVoice(e);
        break;
      case "notice":
        H.toast(String(e.text || "").toUpperCase(), e.detail || "", "info");
        H.addLog(String(e.text || "").toUpperCase());
        break;
      default:
        break;
    }
  };

  // ══════════════════════════════════════════════════════════════════════════
  // VOICE (stage 4)
  // ══════════════════════════════════════════════════════════════════════════
  H.onVoice = function (e) {
    const lt = $("listen-text");
    switch (e.stage) {
      case "thinking":
        if (lt) lt.textContent = "PROCESSING";
        document.body.classList.add("voice-thinking");
        setTimeout(() => document.body.classList.remove("voice-thinking"), 6000);
        break;
      case "heard":
        document.body.classList.remove("voice-thinking");
        H.hideSuggest();
        H.toast(String(e.command || "").toUpperCase(), (e.learned ? "LEARNED · " : "HEARD · ") + '"' + (e.text || "") + '"', "good");
        H.addLog("VOICE: " + String(e.command || "").toUpperCase());
        break;
      case "suggest":
        document.body.classList.remove("voice-thinking");
        H.showSuggest(e.text || "", e.options || []);
        H.addLog('VOICE UNSURE: "' + (e.text || "") + '"');
        break;
      case "unknown":
        document.body.classList.remove("voice-thinking");
        H.toast("UNCLEAR", '"' + (e.text || "") + '"', "bad");
        H.addLog('VOICE UNCLEAR: "' + (e.text || "") + '"');
        break;
      case "nothing":
        document.body.classList.remove("voice-thinking");
        H.toast("NOTHING HEARD", "Hold 7+4 while you speak", "info");
        break;
      case "cancelled":
        H.hideSuggest();
        break;
      default:
        break;
    }
    if (lt && e.stage !== "thinking") lt.textContent = "LISTENING";
  };

  H.showSuggest = function (heard, options) {
    const box = $("suggest");
    if (!box) return;
    $("sg-heard").textContent = '"' + heard + '"';
    const host = $("sg-opts");
    host.textContent = "";
    options.forEach((label, i) => {
      const b = KM.el("button", "sg-opt" + (i === 0 ? " first" : ""));
      b.append(KM.el("span", "sg-n", String(i + 1)), KM.el("span", "sg-l", String(label).toUpperCase()));
      b.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        await KM.bridge.post("/voice/choose", { index: i });
        H.hideSuggest();
      });
      host.appendChild(b);
    });
    box.classList.add("show");
    clearTimeout(H._sgTimer);
    H._sgTimer = setTimeout(H.hideSuggest, 12000);
  };

  H.hideSuggest = function () {
    const box = $("suggest");
    if (box) box.classList.remove("show");
  };

  // ══════════════════════════════════════════════════════════════════════════
  // TOASTS
  // ══════════════════════════════════════════════════════════════════════════
  H.toast = function (title, detail, kind) {
    // Replace a queued toast for the same title (e.g. LAUNCHING -> ONLINE).
    H.toastQ = H.toastQ.filter((t) => t.title !== title);
    H.toastQ.push({ title, detail, kind: kind || "info" });
    if (!H.toastBusy) nextToast();
  };

  function nextToast() {
    const t = H.toastQ.shift();
    const el = $("toast");
    if (!t) { H.toastBusy = false; el.classList.remove("show"); return; }
    H.toastBusy = true;
    el.className = "show " + t.kind;
    el.innerHTML = "";
    el.append(KM.el("b", "", t.title), KM.el("span", "", t.detail || ""));
    setTimeout(nextToast, t.kind === "bad" ? 3600 : 2200);
  }

  // ══════════════════════════════════════════════════════════════════════════
  // OPEN WINDOWS (main screen, Kill Mode)
  // ══════════════════════════════════════════════════════════════════════════
  H.setWindows = function (wins) {
    const ul = $("active-items");
    if (!ul) return;
    const sig = JSON.stringify(wins.map((w) => [w.hwnd, w.title, w.minimized]));
    if (sig === H._winSig) return;
    H._winSig = sig;
    ul.textContent = "";
    if (!wins.length) {
      ul.appendChild(KM.el("li", "empty", "NO OPEN WINDOWS"));
      return;
    }
    for (const w of wins.slice(0, 12)) {
      const li = KM.el("li", w.minimized ? "min" : "");
      const proc = KM.el("span", "w-proc", (w.process || "?").replace(/\.exe$/i, "").toUpperCase());
      const title = KM.el("span", "w-title", w.title);
      li.append(proc, title);
      li.title = w.title;
      li.addEventListener("click", async (e) => {
        e.stopPropagation();
        const r = await KM.bridge.post("/focus", { hwnd: w.hwnd });
        if (!r || !r.ok) H.toast("SWITCH FAILED", "Windows refused focus - try again", "bad");
      });
      ul.appendChild(li);
    }
  };

  // ══════════════════════════════════════════════════════════════════════════
  // SIDE SCREEN (v1.4): floating vitals, clock, weather, next event
  // ══════════════════════════════════════════════════════════════════════════
  function setText(id, text) {
    const el = $(id);
    if (el) el.textContent = text;
  }

  function fmtGb(used, total) {
    if (used == null || total == null || !total) return ["--", ""];
    return [used.toFixed(1) + " GB", "OF " + total.toFixed(0) + " GB"];
  }

  H.setVitals = function (v) {
    if (H.role !== "side") return;
    setText("sv-cpu", KM.fmtNum(v.cpu_percent, 0, "%"));
    setText("sv-ctemp", v.cpu_temp_c != null ? KM.fmtNum(v.cpu_temp_c, 0, "°") : "");
    setText("sv-gpu", KM.fmtNum(v.gpu_percent, 0, "%"));
    setText("sv-gtemp", v.gpu_temp_c != null ? KM.fmtNum(v.gpu_temp_c, 0, "°") : "");
    const [ru, rt] = fmtGb(v.ram_used_gb, v.ram_total_gb);
    setText("sv-ram", ru);
    setText("sv-ramt", rt);
    const [vu, vt] = fmtGb(v.vram_used_gb, v.vram_total_gb);
    setText("sv-vram", vu);
    setText("sv-vramt", vt);
    setText("sv-net", "↓ " + KM.fmtRate(v.net_down_bps));
    setText("sv-netup", "↑ " + KM.fmtRate(v.net_up_bps));
    const vpnRow = $("sv-vpn") && $("sv-vpn").parentElement;
    if (v.vpn_connected === true) {
      setText("sv-vpn", "TUNNEL UP");
      setText("sv-vpnsub", (v.vpn_adapter || "").toUpperCase());
      if (vpnRow) vpnRow.className = "sv-row up";
    } else if (v.vpn_connected === false) {
      setText("sv-vpn", "EXPOSED");
      setText("sv-vpnsub", "NO TUNNEL");
      if (vpnRow) vpnRow.className = "sv-row warn";
    } else {
      setText("sv-vpn", "--");
      setText("sv-vpnsub", "");
      if (vpnRow) vpnRow.className = "sv-row";
    }
    const hot = (v.cpu_percent || 0) >= 85 || (v.cpu_temp_c || 0) >= 82;
    const cpuRow = $("sv-cpu") && $("sv-cpu").parentElement;
    if (cpuRow) cpuRow.classList.toggle("warn", hot);
  };

  /** Fallback vitals from Lively when the helper is offline. */
  H.setLivelyVitals = function (d) {
    if (!d) return;
    const ramTotal = Number(d.TotalRam) / 1024;
    const ramFree = Number(d.CurrentRamAvail) / 1024;
    H.setVitals({
      cpu_percent: Number(d.CurrentCpu), gpu_percent: Number(d.CurrentGpu3D),
      ram_used_gb: isFinite(ramTotal - ramFree) ? ramTotal - ramFree : null, ram_total_gb: isFinite(ramTotal) ? ramTotal : null,
      net_down_bps: Number(d.CurrentNetDown), net_up_bps: Number(d.CurrentNetUp),
      vpn_connected: null,
    });
  };

  /** Kept for the helper's events - the side screen no longer shows a log. */
  H.addLog = function (text) {
    const d = new Date();
    H.log.unshift({ t: KM.pad2(d.getHours()) + ":" + KM.pad2(d.getMinutes()), text });
    if (H.log.length > 20) H.log.pop();
  };

  function nextEvent() {
    const evs = (H.weather && H.weather.events) || [];
    const today = new Date(); today.setHours(0, 0, 0, 0);
    let best = null;
    for (const e of evs) {
      const p = String(e.date || "").split("-").map(Number);
      let when;
      if (p.length === 3) when = new Date(p[0], p[1] - 1, p[2]);
      else if (p.length === 2) {
        when = new Date(today.getFullYear(), p[0] - 1, p[1]);
        if (when < today) when = new Date(today.getFullYear() + 1, p[0] - 1, p[1]);
      } else continue;
      const days = Math.round((when - today) / 86400000);
      if (days >= 0 && days <= 60 && (!best || days < best.days)) best = { days, title: e.title };
    }
    return best;
  }

  H.setWeather = function (w) {
    H.weather = w;
    if (H.role !== "side" || !w) return;
    const c = w.current;
    if (c) {
      setText("sc-wglyph", c.glyph || "空");
      setText("sc-weather", KM.fmtNum(c.temp_c, 0, "°") + "  " + String(c.text || "").toUpperCase() +
        "  ·  " + String(w.location || "").split(",")[0].toUpperCase());
    } else {
      setText("sc-wglyph", "空");
      setText("sc-weather", w.location_set === false ? "SET YOUR CITY: SYS → WEATHER CITY" : "NO WEATHER DATA");
    }
    const ev = nextEvent();
    setText("sc-event", ev ? (ev.days === 0 ? "TODAY" : ev.days === 1 ? "TOMORROW" : "IN " + ev.days + " DAYS") +
      "  ·  " + String(ev.title).toUpperCase() : "");
  };

  H.setTrack = function (t) {
    if (H.role !== "side") return;
    const row = $("sv-track") && $("sv-track").parentElement;
    if (!t || !t.Title) {
      setText("sv-track", "--");
      setText("sv-artist", "");
      if (row) row.classList.remove("playing");
      return;
    }
    setText("sv-track", String(t.Title));
    setText("sv-artist", String(t.Artist || t.AlbumArtist || "").toUpperCase());
    if (row) row.classList.add("playing");
  };
})();
