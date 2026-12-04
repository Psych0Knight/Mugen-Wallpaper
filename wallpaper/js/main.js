/* ============================================================================
 * main.js — Kill Mode Desktop: puts it all together
 * ----------------------------------------------------------------------------
 * - Decides this screen's ROLE: main (eye + launcher) or side (HUD wall).
 *   Lively setting "Screen role": Auto picks main for wide screens (16:9)
 *   and side for taller ones (16:10, like the 1680x1050 Dell).
 * - Applies the MODE from the helper:
 *     passive -> calm eye, favourites strip
 *     kill    -> eye awakens, ring launcher, HUD panels deploy, 60 fps
 *                (the side screen deploys ~0.5 s later = left-to-right sweep)
 *     sleep   -> fades to near-black, then STOPS drawing (≈ zero GPU)
 * - Idle trance, real-dawn glow, Lively settings, Lively pause.
 * - One animation loop for everything; it stops completely in Sleep and
 *   while Lively has paused the wallpaper (fullscreen game/app).
 * v1.0 2026-12-01
 * v1.3 2026-12-01  SYS settings panel: init, voice open/close, click-away.
 * v1.4 2026-12-01  Cinematic rebuild: 60 fps in every mode (30 only in idle
 *                  trance), WebGL eye, embers/ash (fx.js), Kill ignition
 *                  (shake + flash + ember burst, the Dell follows half
 *                  a second later), side screen: click toggles vitals.
 * v2.0 2026-12-02  TASKBAR lock/auto-hide button beside the mode switch.
 * v1.8 2026-12-01  input.js: click safety net + input diagnostics to helper.log.
 * v1.6 2026-12-01  Sleep keeps the background animating (30 fps) with only
 *                  the time showing; clicking the time wakes to Passive.
 * v1.5 2026-12-01  Clickable mode switch (bottom-left, next to SYS) - works
 *                  locally even when the helper link is down.
 * ==========================================================================*/
(function () {
  "use strict";
  const KM = window.KM;
  const $ = KM.$;
  const body = document.body;

  const S = (KM.main = {
    role: "main",
    mode: "passive",
    modeKnown: false,
    running: false,
    raf: 0,
    lastFrame: 0,
    lastT: 0,
    trance: false,
    dawn: 0,
    sleepTimer: 0,
    sideDeployTimer: 0,
  });

  // ── role ────────────────────────────────────────────────────────────────
  function pickRole() {
    const q = KM.query.get("role");
    if (q === "main" || q === "side") return q;
    const r = Number(KM.props.screenRole) || 0;
    if (r === 1) return "main";
    if (r === 2) return "side";
    return window.innerWidth / window.innerHeight >= 1.7 ? "main" : "side";
  }

  function applyRole() {
    const role = pickRole();
    S.role = role;
    body.classList.toggle("role-main", role === "main");
    body.classList.toggle("role-side", role === "side");
    KM.background.values.side = role === "side" ? 1 : 0;
    KM.background.values.focus = role === "main" ? [0.5, 0.5] : [0.75, 0.35];
  }

  // ── settings from Lively ───────────────────────────────────────────────
  function applyProps() {
    const p = KM.props;
    const inten = KM.clamp((Number(p.intensity) || 0) / 100, 0, 1);
    KM.background.values.intensity = inten;
    body.style.setProperty("--intensity", inten.toFixed(2));
    KM.background.values.rain = p.rain ? 1 : 0;
    body.classList.toggle("no-kanji", !p.kanji);
    if (KM.hud) KM.hud.tickClock();
  }

  KM.propListeners.push((name) => {
    if (name === "screenRole") {
      // Role decides the whole layout - simplest and safest is a reload.
      const before = S.role;
      if (pickRole() !== before) window.location.reload();
      return;
    }
    if (name === "helperPort") return; // read fresh on every request
    applyProps();
  });

  // ── mode ───────────────────────────────────────────────────────────────
  function setMode(mode, source) {
    if (!["passive", "kill", "sleep"].includes(mode)) return;
    const first = !S.modeKnown;
    const prev = S.mode;
    S.modeKnown = true;
    if (!first && prev === mode) return;
    S.mode = mode;

    body.classList.remove("mode-passive", "mode-kill", "mode-sleep");
    body.classList.add("mode-" + mode);
    KM.hud.setMode(mode, { flash: !first && mode !== "sleep", source });

    if (S.eye) S.eye.setMode(mode, { quiet: first });
    // Cinema moment on entering Kill (main now, the Dell ~0.5 s later).
    clearTimeout(S.igniteTimer);
    if (mode === "kill" && !first && source !== "boot") {
      if (S.role === "main") KM.fx.ignite(S.eye);
      else S.igniteTimer = setTimeout(() => KM.fx.ignite(null), 520);
    }
    if (mode !== "kill" && KM.launcher) KM.launcher.close();
    KM.bridge.wantWindows(S.role === "main" && mode === "kill");

    // Side screen deploys slightly after the main screen (left -> right sweep).
    clearTimeout(S.sideDeployTimer);
    if (S.role === "side") {
      if (mode === "kill") {
        body.classList.remove("deployed");
        S.sideDeployTimer = setTimeout(() => body.classList.add("deployed"), first ? 0 : 520);
      } else {
        body.classList.remove("deployed");
      }
    } else {
      body.classList.toggle("deployed", mode === "kill");
    }

    // Sleep (v1.6): the background keeps moving (30 fps), everything else fades.
    body.classList.toggle("sleeping", mode === "sleep");
    startLoop();
  }

  /**
   * Clickable mode switch (main screen). Asks the helper first so both
   * screens and SHADOW follow; if the helper can't be reached, switches this
   * screen on its own so the looks can still be tested.
   */
  async function clickMode(mode) {
    const r = await KM.bridge.post("/mode", { mode });
    if (r && r.locked) {
      KM.hud.toast("MODE LOCKED", "SYS -> WIDGETS -> MODE LOCK to unlock", "bad");
      return;
    }
    if (!r || !r.ok) {
      setMode(mode, "click");
      KM.hud.toast("LOCAL ONLY", "Helper link down - only this screen switched", "bad");
    }
  }
  S.setMode = setMode;

  // v2.8: SYS -> WIDGETS. Each hidden piece gets a body class "w-off-<name>"
  // (CSS hides it). "particles" also stops the ember/ash work entirely.
  let widgetSig = "";
  function applyWidgets(w, lock) {
    const sig = JSON.stringify([w || {}, lock || ""]);
    if (sig === widgetSig) return;
    widgetSig = sig;
    const ws = w || {};
    for (const cls of Array.from(body.classList)) if (cls.startsWith("w-off-")) body.classList.remove(cls);
    for (const [k, on] of Object.entries(ws)) if (on === false) body.classList.add("w-off-" + k);
    KM.particlesOff = ws.particles === false;
    body.classList.toggle("mode-locked", !!lock);
    for (const b of document.querySelectorAll("#mode-switch [data-mode]")) {
      b.classList.toggle("locked-out", !!lock && b.dataset.mode !== lock);
    }
  }

  // ── trance + dawn ──────────────────────────────────────────────────────
  function updateTrance(state) {
    let on = false;
    if (KM.demo && KM.demo.active) on = KM.demo.trance;
    else if (state && state.vitals && state.vitals.idle_seconds != null) {
      // v2.7: 0 = trance off (the helper's AFK sleep replaced it).
      const lim = Number(state.idle_trance_seconds) || 0;
      on = lim > 0 && state.vitals.idle_seconds >= lim;
    }
    on = on && !!KM.props.idleTrance && S.mode !== "sleep";
    if (on === S.trance) return;
    const leaving = S.trance && !on;
    S.trance = on;
    body.classList.toggle("trance", on);
    if (S.eye) S.eye.setTrance(on);
    if (leaving) {
      const hud = $("hud");
      hud.classList.remove("glitch");
      void hud.offsetWidth;
      hud.classList.add("glitch");
      setTimeout(() => hud.classList.remove("glitch"), 700);
    }
  }

  /** 0..1 glow: ramps up 45 min before sunrise, fades 35 min after; a softer echo at sunset. */
  function computeDawn() {
    if (!KM.props.dawnGlow) return 0;
    if (KM.demo && KM.demo.active && KM.demo.forceDawn) return 1;
    const w = KM.bridge.weather;
    if (!w || !w.sunrise) return 0;
    const now = Date.now() / 1000;
    let best = 0;
    for (const off of [-86400, 0, 86400]) {
      const sr = w.sunrise + off;
      const dt = now - sr;
      let v = 0;
      if (dt >= -2700 && dt <= 0) v = 1 + dt / 2700;
      else if (dt > 0 && dt <= 2100) v = 1 - dt / 2100;
      best = Math.max(best, KM.easeInOutCubic(KM.clamp(v, 0, 1)));
      if (w.sunset) {
        const ds = now - (w.sunset + off);
        if (ds >= -1800 && ds <= 1500) best = Math.max(best, 0.45 * (1 - Math.abs(ds) / 1800));
      }
    }
    return best;
  }

  // ── loop ───────────────────────────────────────────────────────────────
  function startLoop() {
    if (S.running || KM.livelyPaused || KM.gamePaused) return;
    S.running = true;
    S.lastT = performance.now() / 1000;
    S.raf = requestAnimationFrame(frame);
  }

  function stopLoop() {
    S.running = false;
    cancelAnimationFrame(S.raf);
  }

  KM.onLivelyPause = function (paused) {
    if (paused) stopLoop();
    else startLoop();
  };

  let killEase = 0, audioEase = 0, tranceEase = 0, gridEase = 0;

  function frame(nowMs) {
    if (!S.running) return;
    S.raf = requestAnimationFrame(frame);
    // 60 fps; idle trance and Sleep drop to 30 to save power.
    const fpsCap = S.trance || S.mode === "sleep" ? 30 : 60;
    if (nowMs - S.lastFrame < 1000 / fpsCap - 2) return;
    S.lastFrame = nowMs;

    const t = nowMs / 1000;
    const dt = Math.min(0.1, Math.max(0.001, t - S.lastT));
    S.lastT = t;

    const bg = KM.background.values;
    killEase = KM.approach(killEase, S.mode === "kill" ? 1 : 0, 2.2, dt);
    tranceEase = KM.approach(tranceEase, S.trance ? 1 : 0, 0.7, dt);
    const fresh = performance.now() - KM.audioAt < 500;
    audioEase = KM.approach(audioEase, fresh ? KM.audioLevel : 0, 6, dt);
    gridEase = 0;   // v1.4: no grid anywhere
    bg.kill = killEase;
    bg.trance = tranceEase;
    bg.audio = audioEase;
    bg.grid = gridEase;
    bg.dawn = KM.approach(bg.dawn, S.dawn, 0.5, dt);
    KM.background.render(t, dt);

    if (S.eye) {
      S.eye.update(dt, t);
      S.eye.draw(t);
    }
    if (!KM.particlesOff) {
      KM.fx.update(dt, t, killEase, S.mode === "sleep", tranceEase);
      KM.fx.draw(t);
    }
  }

  /** Dell vitals readouts: show for 20 s (or hide). */
  function peek(show) {
    clearTimeout(S.peekTimer);
    body.classList.toggle("peek", show);
    if (show) S.peekTimer = setTimeout(() => body.classList.remove("peek"), 20000);
  }

  // ── wiring ─────────────────────────────────────────────────────────────
  function layout() {
    KM.background.resize();
    KM.fx.resize();
    if (S.eye) {
      S.eye.resize();
      KM.launcher.layout(S.eye.cx, S.eye.cy, S.eye.R);
    }
  }

  function boot() {
    applyRole();
    applyProps();
    KM.background.init($("bg"));
    KM.fx.init($("fx"), S.role);
    KM.input.init(S.role);
    KM.hud.init(S.role);

    if (S.role === "main") {
      S.eye = new KM.Eye($("eye"), $("eyegl"));
      KM.launcher.init();
      KM.launcher.layout(S.eye.cx, S.eye.cy, S.eye.R);
      window.addEventListener("mousemove", (e) => S.eye.setMouse(e.clientX, e.clientY, performance.now()));
      window.addEventListener("click", (e) => {
        if (KM.launcher.openCat) KM.launcher.close();
        if (KM.settings.open) KM.settings.hide();
      });
      KM.settings.init();
      // TASKBAR button: locks the Windows taskbar away / back to auto-hide.
      const tb = $("tb-btn");
      const showTb = (on) => {
        if (!tb) return;
        tb.classList.toggle("on", !!on);
        tb.title = on ? "Taskbar LOCKED away - click for auto-hide" : "Taskbar on auto-hide - click to lock it away";
      };
      S.tbLocked = false;
      KM.bridge.on.online.push(async (on) => {
        if (!on) return;
        const v = await KM.bridge.get("/settings");
        if (v && v.ok) { S.tbLocked = !!v.hide_taskbar; showTb(S.tbLocked); }
      });
      if (tb) tb.addEventListener("click", async (e) => {
        e.stopPropagation();
        const r = await KM.bridge.post("/settings", { key: "hide_taskbar", value: !S.tbLocked });
        if (r && r.ok) {
          S.tbLocked = !!r.hide_taskbar;
          showTb(S.tbLocked);
          KM.hud.toast(S.tbLocked ? "TASKBAR LOCKED" : "TASKBAR AUTO-HIDE", r.message || "", "good");
        } else {
          KM.hud.toast("TASKBAR", (r && r.message) || "Helper link down", "bad");
        }
      });
      const sc = $("sleep-clock");
      if (sc) sc.addEventListener("click", (e) => { e.stopPropagation(); clickMode("passive"); });
      for (const b of document.querySelectorAll("#mode-switch [data-mode]")) {
        b.addEventListener("click", (e) => { e.stopPropagation(); clickMode(b.dataset.mode); });
      }
    } else {
      // Dell: click anywhere to show / hide the vitals readouts.
      window.addEventListener("click", () => peek(!body.classList.contains("peek")));
    }

    const B = KM.bridge;
    B.on.online.push((v) => KM.hud.setOnline(v));
    B.on.state.push((s) => {
      // v2.7: stop drawing completely while THIS screen is fully covered by a
      // window (maximized, fullscreen or borderless). Each screen decides for
      // itself: a movie fullscreen on the side screen no longer pauses the
      // main one. The helper checks every window once a second.
      applyWidgets(s.widgets, s.mode_lock);
      const v = s.vitals || {};
      const pause = !!(v.covered && v.covered[S.role]);
      if (pause !== !!KM.gamePaused) {
        KM.gamePaused = pause;
        if (pause) stopLoop();
        else startLoop();
      }
      setMode(s.mode, "helper");
      KM.hud.setState(s);
      if (S.eye) {
        S.eye.setCpu((s.vitals || {}).cpu_percent);
        S.eye.setListening(!!s.listening);
      }
      updateTrance(s);
    });
    B.on.event.push((e) => {
      // v2.5: backup click from the helper (Lively dropped the real one).
      if (e.type === "desk_click") { if (KM.input && KM.input.deskClick) KM.input.deskClick(e); return; }
      if (e.type === "mode") setMode(e.mode, e.source);
      // Voice: "open game launchers" -> Kill Mode + that category's fan.
      if (e.type === "open_category" && S.role === "main") {
        setTimeout(() => KM.launcher.openFan(e.id), 900);
      }
      // Voice: "show vitals" / "hide vitals" -> Dell vitals readouts for 20 s.
      if (e.type === "vitals" && S.role === "side") peek(!!e.show);
      if (S.role === "main") KM.settings.onEvent(e);
      KM.hud.onEvent(e);
    });
    B.on.apps.push((a) => { if (S.role === "main") KM.launcher.setData(a); });
    B.on.windows.push((w) => KM.hud.setWindows(w));
    B.on.weather.push((w) => { KM.hud.setWeather(w); S.dawn = computeDawn(); });
    KM.trackListeners.push((t) => KM.hud.setTrack(t));
    if (KM.track) KM.hud.setTrack(KM.track);

    // Helper offline: still show Lively's own vitals on the side screen.
    setInterval(() => {
      if (!B.online && S.role === "side" && KM.livelySys) KM.hud.setLivelyVitals(KM.livelySys);
      if (!B.online) updateTrance(null);
    }, 1000);
    setInterval(() => { S.dawn = computeDawn(); }, 30000);

    window.addEventListener("resize", layout);

    // Start in the mode from the URL (demo) or Passive until the helper says otherwise.
    const qm = KM.query.get("mode");
    setMode(["passive", "kill", "sleep"].includes(qm) ? qm : "passive", "boot");
    S.modeKnown = false; // the helper's first answer counts as "initial" (no flash)
    B.start();
    S.dawn = computeDawn();
    startLoop();
    setTimeout(() => body.classList.remove("booting"), 60);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
