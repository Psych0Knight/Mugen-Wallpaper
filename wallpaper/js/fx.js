/* ============================================================================
 * fx.js — Kill Mode Desktop: cinematic effects (both screens)
 * ----------------------------------------------------------------------------
 * PARTICLES (one full-screen canvas, drawn every frame):
 *   - Embers: glowing sparks that rise, sway and flicker out. Few in Passive,
 *     many in Kill Mode, a burst blasted out of the eye on Kill ignition.
 *   - Ash: dark flakes drifting down and turning slowly.
 * MOMENTS (CSS classes on <body>, timed here):
 *   ignite()   - Kill Mode: the screen shakes, a red
 *                flash, a short colour-split (chromatic aberration), ember burst.
 *   shutdown() - Sleep: embers fade and die out.
 * Cheap: ~60-250 sprites drawn from one pre-rendered glow image.
 * v1.0 2026-12-01 (project v1.4)
 * ==========================================================================*/
(function () {
  "use strict";
  const KM = window.KM;
  const TAU = Math.PI * 2;

  const F = (KM.fx = {
    ok: false,
    embers: [],
    ash: [],
    kill: 0,
    dying: 0,        // 0 normal .. 1 everything faded (Sleep)
    role: "main",
  });

  function glowSprite(size) {
    const c = document.createElement("canvas");
    c.width = c.height = size;
    const g = c.getContext("2d");
    const r = size / 2;
    const grad = g.createRadialGradient(r, r, 0, r, r, r);
    grad.addColorStop(0, "rgba(255,235,200,1)");
    grad.addColorStop(0.12, "rgba(255,150,90,0.95)");
    grad.addColorStop(0.35, "rgba(255,40,20,0.45)");
    grad.addColorStop(1, "rgba(255,20,10,0)");
    g.fillStyle = grad;
    g.fillRect(0, 0, size, size);
    return c;
  }

  F.init = function (canvas, role) {
    F.canvas = canvas;
    F.ctx = canvas.getContext("2d");
    F.role = role;
    F.sprite = glowSprite(64);
    F.resize();
    for (let i = 0; i < 40; i++) F.ash.push(newAsh(true));
    for (let i = 0; i < 30; i++) F.embers.push(newEmber(true));
    F.ok = true;
  };

  F.resize = function () {
    if (!F.canvas) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    F.dpr = dpr;
    F.w = window.innerWidth;
    F.h = window.innerHeight;
    F.canvas.width = Math.round(F.w * dpr);
    F.canvas.height = Math.round(F.h * dpr);
    F.canvas.style.width = F.w + "px";
    F.canvas.style.height = F.h + "px";
  };

  function newEmber(anywhere, x, y, vx, vy) {
    const w = F.w || 1920, h = F.h || 1080;
    return {
      x: x != null ? x : Math.random() * w,
      y: y != null ? y : anywhere ? Math.random() * h : h + 10 + Math.random() * 60,
      vx: vx != null ? vx : (Math.random() - 0.5) * 12,
      vy: vy != null ? vy : -(18 + Math.random() * 45),
      size: 2 + Math.random() * 5,
      life: 0,
      max: 4 + Math.random() * 7,
      flick: Math.random() * TAU,
      sway: 0.6 + Math.random() * 1.6,
      burst: x != null,
    };
  }

  function newAsh(anywhere) {
    const w = F.w || 1920, h = F.h || 1080;
    return {
      x: Math.random() * w,
      y: anywhere ? Math.random() * h : -20,
      vx: 4 + Math.random() * 10,
      vy: 8 + Math.random() * 16,
      size: 1.5 + Math.random() * 3.5,
      rot: Math.random() * TAU,
      spin: (Math.random() - 0.5) * 2,
      shade: 18 + Math.random() * 30 | 0,
      sway: Math.random() * TAU,
    };
  }

  /** Blast embers outward from the eye (Kill ignition). */
  F.burst = function (cx, cy, R) {
    for (let i = 0; i < 170; i++) {
      const a = Math.random() * TAU;
      const sp = 120 + Math.random() * 520;
      const e = newEmber(false, cx + Math.cos(a) * R * 0.9, cy + Math.sin(a) * R * 0.6,
        Math.cos(a) * sp, Math.sin(a) * sp * 0.7 - 60);
      e.max = 1.2 + Math.random() * 2.4;
      e.size = 2 + Math.random() * 6;
      F.embers.push(e);
    }
  };

  /** Kill Mode ignition: shake, flash, colour split, embers (main screen). */
  F.ignite = function (eye) {
    const b = document.body;
    b.classList.remove("ignite");
    void b.offsetWidth;
    b.classList.add("ignite");
    clearTimeout(F._igTimer);
    F._igTimer = setTimeout(() => b.classList.remove("ignite"), 2600);
    // The burst lands when the eye tears open (~0.4 s in).
    clearTimeout(F._burstTimer);
    if (eye) F._burstTimer = setTimeout(() => F.burst(eye.cx, eye.cy, eye.R), 400);
    else F._burstTimer = setTimeout(() => F.burst(F.w * 0.5, F.h * 1.02, F.h * 0.3), 400);
  };

  F.update = function (dt, t, kill, sleeping, trance) {
    if (!F.ok) return;
    F.kill = kill;
    F.dying = KM.approach(F.dying, sleeping ? 1 : 0, sleeping ? 1.6 : 3, dt);
    const intensity = KM.clamp(Number(KM.props.intensity) / 100 || 0.6, 0, 1);

    // Keep the population near its target (embers rise from the bottom).
    const target = Math.round((18 + 90 * kill + 25 * trance) * (0.6 + 0.8 * intensity) * (1 - F.dying));
    let ambient = 0;
    for (const e of F.embers) if (!e.burst) ambient++;
    if (ambient < target && Math.random() < 0.6) F.embers.push(newEmber(false));

    const W = F.w, H = F.h;
    for (let i = F.embers.length - 1; i >= 0; i--) {
      const e = F.embers[i];
      e.life += dt;
      e.vx += Math.sin(t * e.sway + e.flick) * 18 * dt;
      e.vy -= 6 * dt;                         // heat keeps it rising
      if (e.burst) { e.vx *= 1 - 1.6 * dt; e.vy *= 1 - 1.2 * dt; e.vy -= 30 * dt; }
      e.x += e.vx * dt;
      e.y += e.vy * dt;
      if (e.life > e.max || e.y < -40 || e.x < -60 || e.x > W + 60) F.embers.splice(i, 1);
    }
    if (F.embers.length > 420) F.embers.splice(0, F.embers.length - 420);

    for (const a of F.ash) {
      a.sway += dt * 0.7;
      a.x += (a.vx + Math.sin(a.sway) * 12) * dt;
      a.y += a.vy * dt;
      a.rot += a.spin * dt;
      if (a.y > H + 20 || a.x > W + 20) Object.assign(a, newAsh(false), { x: Math.random() * W * 0.9 - W * 0.1 });
    }
  };

  F.draw = function (t) {
    if (!F.ok) return;
    const g = F.ctx;
    g.setTransform(F.dpr, 0, 0, F.dpr, 0, 0);
    g.clearRect(0, 0, F.w, F.h);
    const alive = 1 - F.dying;
    if (alive < 0.01) return;

    // Ash (normal blending, dark flakes)
    g.globalCompositeOperation = "source-over";
    for (const a of F.ash) {
      g.save();
      g.translate(a.x, a.y);
      g.rotate(a.rot);
      g.scale(1, 0.45 + 0.4 * Math.abs(Math.sin(a.rot * 1.3)));
      g.fillStyle = `rgba(${a.shade + 14},${a.shade},${a.shade},${0.55 * alive})`;
      g.beginPath();
      g.ellipse(0, 0, a.size, a.size * 0.7, 0, 0, TAU);
      g.fill();
      g.restore();
    }

    // Embers (additive glow)
    g.globalCompositeOperation = "lighter";
    for (const e of F.embers) {
      const lifeF = e.life / e.max;
      const fadeIn = Math.min(1, e.life * 4);
      const fadeOut = 1 - lifeF * lifeF;
      const flick = 0.65 + 0.35 * Math.sin(t * 13 + e.flick * 7);
      const a = KM.clamp(fadeIn * fadeOut * flick * alive, 0, 1);
      if (a < 0.02) continue;
      const sz = e.size * (e.burst ? 1.6 : 1) * (0.6 + 0.4 * fadeOut);
      g.globalAlpha = a;
      g.drawImage(F.sprite, e.x - sz * 2, e.y - sz * 2, sz * 4, sz * 4);
    }
    g.globalAlpha = 1;
    g.globalCompositeOperation = "source-over";
  };
})();
