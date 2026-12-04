/* ============================================================================
 * launcher.js — Kill Mode Desktop: ring launcher + favourites strip
 * ----------------------------------------------------------------------------
 * KILL MODE (v1.6): the app categories sit in a dock along the bottom of the
 *   screen (feedback: rings around the eye were too sci-fi). Click a category ->
 *   its apps rise in a row above it, plus a "+" tile to add a new program to
 *   that category (opens a file picker).
 *   Click an app -> the helper launches it; the tile flashes and the toast
 *   reports LAUNCHING / ONLINE / FAILED.
 *   Click the category again, the eye, or empty space -> the fan closes.
 * PASSIVE MODE: a slim strip of favourites along the bottom (from the
 *   helper's settings.json "favourites"), one click to launch.
 * A small dot on a tile means that app is running right now.
 * v1.0 2026-12-01
 * v1.6 2026-12-01  Ring -> bottom dock; fan -> row above the category.
 * v1.7 2026-12-03  (project v2.8) Categories are editable (SYS -> DOCK): 0-6
 *                  of them; apps with no category ("unsorted") stay out of the
 *                  dock. An empty dock hides itself; the DOCK tab redraws when
 *                  the list changes.
 * ==========================================================================*/
(function () {
  "use strict";
  const KM = window.KM;
  const TAU = Math.PI * 2;

  const L = (KM.launcher = {
    data: null,
    sig: "",
    openCat: null,
    hoverCat: null,
    geom: null,
    catAngles: {},
    catNodes: {},
    firing: {},
  });

  L.init = function () {
    L.ring = KM.$("ring");
    L.fan = KM.$("fan");
    L.strip = KM.$("fav-strip");
  };

  /** New data from the helper (/apps). Rebuilds only if the list changed. */
  L.setData = function (data) {
    if (!data || !data.categories) return;
    L.data = data;
    const sig = JSON.stringify([data.categories.map((c) => c.id + c.name + (c.glyph || "")),
      data.apps.map((a) => a.id + a.name + a.category), data.favourites]);
    if (sig !== L.sig) {
      L.sig = sig;
      L.buildRing();
      L.buildStrip();
      if (L.openCat && !data.categories.some((c) => c.id === L.openCat)) L.close();
      else if (L.openCat) L.buildFan(L.openCat);
      if (KM.settings && KM.settings.open && KM.settings.tab === "dock") KM.settings.renderDock();
    }
    L.updateRunning();
  };

  function appsIn(catId) {
    return (L.data ? L.data.apps : []).filter((a) => a.category === catId);
  }

  // ── geometry ──────────────────────────────────────────────────────────────
  L.layout = function (cx, cy, R) {
    L.geom = { cx, cy, R };
    if (L.openCat) L.positionFan();
  };

  /** The dock is laid out by CSS (a centred row); nothing to position. */
  L.positionRing = function () {};

  // ── ring (categories) ─────────────────────────────────────────────────────
  L.buildRing = function () {
    if (!L.ring) return;
    L.ring.textContent = "";
    L.ring.classList.toggle("empty", !L.data.categories.length);
    L.catNodes = {};
    for (const c of L.data.categories) {
      const b = KM.el("button", "cat");
      b.dataset.cat = c.id;
      const glyph = KM.el("span", "cat-glyph kanji", c.glyph || "");
      const name = KM.el("span", "cat-name", c.name.toUpperCase());
      const count = KM.el("span", "cat-count", String(appsIn(c.id).length).padStart(2, "0"));
      b.append(glyph, name, count);
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        L.toggle(c.id);
      });
      b.addEventListener("mouseenter", () => (L.hoverCat = c.id));
      b.addEventListener("mouseleave", () => { if (L.hoverCat === c.id) L.hoverCat = null; });
      L.ring.appendChild(b);
      L.catNodes[c.id] = b;
    }
    L.positionRing();
  };

  L.toggle = function (catId) {
    if (L.openCat === catId) L.close();
    else L.openFan(catId);
  };

  L.openFan = function (catId) {
    L.openCat = catId;
    for (const [id, node] of Object.entries(L.catNodes)) node.classList.toggle("open", id === catId);
    L.buildFan(catId);
  };

  L.close = function () {
    if (!L.fan) return; // side screen: no launcher
    L.openCat = null;
    for (const node of Object.values(L.catNodes)) node.classList.remove("open");
    L.fan.classList.remove("show");
    setTimeout(() => { if (!L.openCat) L.fan.textContent = ""; }, 260);
  };

  // ── fan (apps of one category) ────────────────────────────────────────────
  L.buildFan = function (catId) {
    L.fan.textContent = "";
    const apps = appsIn(catId);
    apps.forEach((app, i) => {
      const t = makeTile(app, "fan-tile");
      t.style.setProperty("--i", i);
      L.fan.appendChild(t);
    });
    const add = KM.el("button", "fan-tile add-tile");
    add.style.setProperty("--i", apps.length);
    add.innerHTML = '<span class="diamond"><span class="mono">+</span></span><span class="tile-name">ADD</span>';
    add.title = "Add a program to this category";
    add.addEventListener("click", async (e) => {
      e.stopPropagation();
      const r = await KM.bridge.post("/apps/add", { category: catId });
      if (r && r.ok) KM.hud.toast("PICK A PROGRAM", "File picker is open on top", "info");
      else KM.hud.toast("CAN'T ADD", (r && r.message) || "Helper offline", "bad");
    });
    L.fan.appendChild(add);
    // Next frame -> measure, centre, animate in.
    requestAnimationFrame(() => { L.positionFan(); L.fan.classList.add("show"); });
    L.updateRunning();
  };

  /** Centre the app row over its category, kept on screen. */
  L.positionFan = function () {
    const node = L.openCat && L.catNodes[L.openCat];
    if (!node) return;
    const r = node.getBoundingClientRect();
    const half = L.fan.offsetWidth / 2;
    const x = KM.clamp(r.left + r.width / 2, half + 16, window.innerWidth - half - 16);
    L.fan.style.left = x + "px";
  };

  // ── favourites strip (Passive) ────────────────────────────────────────────
  L.buildStrip = function () {
    if (!L.strip) return;
    L.strip.textContent = "";
    const ids = L.data.favourites || [];
    const apps = ids.map((id) => L.data.apps.find((a) => a.id === id)).filter(Boolean);
    apps.forEach((app, i) => {
      const t = makeTile(app, "fav-tile");
      t.style.setProperty("--i", i);
      L.strip.appendChild(t);
    });
  };

  function makeTile(app, cls) {
    const b = KM.el("button", cls);
    b.dataset.app = app.id;
    b.innerHTML =
      '<span class="diamond"><span class="mono"></span></span><span class="tile-name"></span><i class="run-dot"></i>';
    b.querySelector(".mono").textContent = KM.monogram(app.name);
    b.querySelector(".tile-name").textContent = app.name.toUpperCase();
    b.title = app.name;
    b.addEventListener("click", (e) => {
      e.stopPropagation();
      L.launch(app);
    });
    return b;
  }

  L.launch = async function (app) {
    fire(app.id);
    const r = await KM.bridge.post("/launch", { id: app.id });
    if (!r || !r.ok) {
      KM.hud.toast(app.name.toUpperCase(), (r && r.message) || "Helper offline", "bad");
    }
  };

  function fire(id) {
    for (const t of document.querySelectorAll('[data-app="' + id + '"]')) {
      t.classList.remove("firing");
      void t.offsetWidth; // restart the animation
      t.classList.add("firing");
    }
  }

  L.updateRunning = function () {
    if (!L.data) return;
    const running = new Set(L.data.apps.filter((a) => a.running).map((a) => a.id));
    for (const t of document.querySelectorAll("[data-app]")) {
      t.classList.toggle("running", running.has(t.dataset.app));
    }
  };

  /** v1.6: no arcs any more (the ring is gone) - kept so old callers are harmless. */
  L.drawArcs = function () {};
})();
