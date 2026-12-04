/* ============================================================================
 * input.js — Kill Mode Desktop: mouse input safety net + diagnostics
 * ----------------------------------------------------------------------------
 * Lively passes the mouse to the wallpaper by forwarding Windows mouse
 * messages. On a test PC (v1.7) hover worked but clicks stopped doing
 * anything. This file:
 *
 *   1. CLICK FALLBACK - if a button gets a press + release but the browser
 *      never turns that into a "click" (it can happen with forwarded input,
 *      e.g. a tiny move between press and release), it clicks the button
 *      itself. Each press triggers at most one click.
 *
 *   2. DIAGNOSTICS - reports what input actually arrives to helper.log
 *      ("Wallpaper: input ..."), at most a few lines a minute:
 *        - the first mouse move, then one every 60 s
 *        - every press / release / click, with where it landed
 *      So the log shows straight away whether clicks reach the wallpaper.
 *
 *   3. BACKUP CLICKS (v1.1, project v2.5) - helper.log proved Lively sometimes
 *      stops passing clicks on while mouse moves still arrive. The helper now
 *      watches left-clicks on the desktop itself and sends them here as
 *      "desk_click" events (screen role + position). deskClick() clicks
 *      whatever is at that spot - unless Lively already delivered that click
 *      (a real click near the same spot in the last 1.5 s), so nothing fires
 *      twice. Old events replayed after a reload are ignored.
 * v1.0 2026-12-01 (project v1.8)
 * v1.1 2026-12-02 (project v2.5) backup clicks from the helper
 * ==========================================================================*/
(function () {
  "use strict";
  const KM = window.KM;

  const I = (KM.input = {
    lastMoveLog: 0, downTarget: null, downAt: 0, clicked: false, counts: {},
    lastClickAt: -1e9, lastClickX: -1, lastClickY: -1, synth: false,
  });

  function noteClick(x, y) {
    I.lastClickAt = performance.now();
    I.lastClickX = x;
    I.lastClickY = y;
  }

  function describe(el) {
    if (!el || !el.tagName) return "?";
    const b = el.closest ? el.closest("button, li, [data-app], [data-mode], [data-cat]") : null;
    const t = b || el;
    let s = t.tagName.toLowerCase();
    if (t.id) s += "#" + t.id;
    if (t.dataset && (t.dataset.app || t.dataset.mode || t.dataset.cat || t.dataset.act)) {
      s += "[" + (t.dataset.app || t.dataset.mode || t.dataset.cat || t.dataset.act) + "]";
    } else if (t.className && typeof t.className === "string") {
      s += "." + t.className.split(/\s+/).slice(0, 2).join(".");
    }
    return s;
  }

  function report(msg) {
    if (KM.demo && KM.demo.active) return;
    if (!KM.bridge || !KM.bridge.online) return;
    KM.bridge.post("/client_log", { msg: "input " + msg }).catch(() => {});
  }

  function count(kind) {
    I.counts[kind] = (I.counts[kind] || 0) + 1;
  }

  I.init = function (role) {
    I.role = role;

    window.addEventListener("mousemove", (e) => {
      count("move");
      const now = performance.now();
      if (now - I.lastMoveLog > 60000) {
        I.lastMoveLog = now;
        report(`move (${role}) at ${e.clientX},${e.clientY} over ${describe(e.target)}; ` +
          `so far: ${JSON.stringify(I.counts)}`);
      }
    }, { capture: true, passive: true });

    window.addEventListener("mousedown", (e) => {
      if (I.synth) return;
      count("down");
      I.downTarget = e.target;
      I.downAt = performance.now();
      I.clicked = false;
      report(`DOWN (${role}) button ${e.button} at ${e.clientX},${e.clientY} on ${describe(e.target)}`);
    }, { capture: true });

    window.addEventListener("click", (e) => {
      if (I.synth) return;
      count("click");
      I.clicked = true;
      noteClick(e.clientX, e.clientY);
      report(`CLICK (${role}) at ${e.clientX},${e.clientY} on ${describe(e.target)}`);
    }, { capture: true });

    window.addEventListener("mouseup", (e) => {
      if (I.synth) return;
      count("up");
      const down = I.downTarget;
      I.downTarget = null;
      if (!down || performance.now() - I.downAt > 1200) return;
      // Give the browser a moment to make its own click; if it doesn't, make one.
      const btn = down.closest ? down.closest("button") : null;
      setTimeout(() => {
        if (I.clicked || !btn || !document.contains(btn)) return;
        report(`no click after press - clicking ${describe(btn)} for you`);
        I.clicked = true;
        const r = btn.getBoundingClientRect();
        noteClick(r.left + r.width / 2, r.top + r.height / 2);
        btn.click();
      }, 120);
    }, { capture: true });
  };

  // SPEC: deskClick(e) - a backup click from the helper.
  // - e = {role, x, y, w, h, at}: monitor role, position in monitor pixels,
  //   monitor size in pixels, and the helper's timestamp (seconds).
  // - Ignored if it's for the other screen, older than 2 s (replayed after a
  //   reload), or Lively already delivered a click within 1.5 s and 40 px.
  // - Otherwise fires mousedown, mouseup and click at that spot, on whatever
  //   element is there, exactly like a real click.
  I.deskClick = function (e) {
    if (!e || e.role !== I.role || !(e.w > 0) || !(e.h > 0)) return;
    if (typeof e.at === "number" && Date.now() / 1000 - e.at > 2) return;
    const x = (e.x * window.innerWidth) / e.w;
    const y = (e.y * window.innerHeight) / e.h;
    if (performance.now() - I.lastClickAt < 1500 &&
        Math.abs(x - I.lastClickX) < 40 && Math.abs(y - I.lastClickY) < 40) return;
    const el = document.elementFromPoint(x, y);
    if (!el) return;
    const opts = { bubbles: true, cancelable: true, view: window, clientX: x, clientY: y, button: 0 };
    I.synth = true;
    try {
      el.dispatchEvent(new MouseEvent("mousedown", opts));
      el.dispatchEvent(new MouseEvent("mouseup", opts));
      el.dispatchEvent(new MouseEvent("click", opts));
    } finally {
      I.synth = false;
    }
    noteClick(x, y);
    count("backup");
    report(`backup click (${I.role}) at ${Math.round(x)},${Math.round(y)} on ${describe(el)} (Lively didn't pass it on)`);
  };
})();
