/* ============================================================================
 * eye.js — Kill Mode Desktop: the eye (main screen centrepiece) — behaviour
 * ----------------------------------------------------------------------------
 * Original design: a living eye in the dark, with an engraved three-comma
 * crest and a six-blade aperture pupil, inside rotating HUD rings.
 *
 * This file decides WHAT the eye is doing; eyegl.js paints it (WebGL). If
 * WebGL isn't available, the older flat Canvas2D eye is drawn instead.
 *
 * BEHAVIOUR
 *   - The crest is STILL. It only moves to transform: entering Kill it whirls
 *     two turns (motion-blurred) from its dormant form into its awakened
 *     form and stops dead; leaving Kill it turns back the other way.
 *   - Blinks: real eyelids, every 5-14 s (rarer and slower in Kill Mode).
 *   - Locks on: when the mouse comes near, it tracks faster, the lids narrow
 *     to a glare and the pupil snaps tight.
 *   - KILL IGNITION (entering Kill Mode):
 *       0.00 s the eye narrows to a glare, the pupil pin-points, it gathers
 *       0.38 s RELEASE: lids snap wide, pupil blows open, shockwave + flare
 *              (main.js adds shake, flash, embers) and the shutter
 *              UNFOLDS out of the pupil while spinning two turns, stops dead
 *       then veins creep in from the lids (inside the eye only)
 *   - Leaving Kill: the shutter folds back into the pupil (one turn back).
 *   - SLEEP: the lids slowly close, then the eye fades away completely -
 *     only the animated background and the time remain (CSS).
 *   - Waking from Sleep: the eye fades in and the lids slowly part.
 * 2D OVERLAY: only the shockwave and the listening glow now (v1.6: the
 * rotating HUD rings are gone; categories live in a bottom dock).
 * v1.0 2026-12-01
 * v2.0 2026-12-01  Cinematic rebuild (feedback: "death warning", hyper-real):
 *                  WebGL eye, eyelids, ignition/shutdown, heartbeat, veins,
 *                  lock-on, 60 fps.
 * v2.1 2026-12-01  Crest static except for its transformation (dormant <->
 *                  awakened). Heartbeat pulse removed - steady glow.
 * v2.7 2026-12-03  Passive idle gaze drifts: when the eye isn't following the
 *                  mouse in Passive it glides slowly and smoothly between
 *                  looks (it isn't alert). Kill keeps the sharp saccade jolts.
 * v2.6 2026-12-02  Full-socket gaze (0.60R across, 0.34R up/down): the iris
 *                  rolls into the corners and slides under the lids.
 * v2.5 2026-12-01  Wider left/right gaze (0.30R -> 0.46R), the iris tucks under
 *                  the lid corners like a real eye at full glance.
 * v2.4 2026-12-01  Tremor scales with Kill: very subtle in Passive.
 * v2.3 2026-12-01  Real-eye gaze: saccades (snaps, holds, micro-tremor), wider
 *                  range, looks around on its own when the mouse is still.
 * v2.2 2026-12-01  New ignition (no closing to a line), shutter unfolds from
 *                  the pupil, rotating rings removed, eye hidden in Sleep,
 *                  rendered at 1.5x resolution for sharpness.
 * ==========================================================================*/
(function () {
  "use strict";
  const KM = window.KM;
  const TAU = Math.PI * 2;

  // Kill ignition (v1.6): the eye narrows and gathers, then RELEASES - no
  // closing, no line. RELEASE lines up with the CSS shake/flash (0.38 s).
  const IGN = { RELEASE: 0.38, WIDE_END: 0.7, SETTLE: 1.4, FLARE: 0.42 };

  class Eye {
    constructor(canvas, glCanvas) {
      this.canvas = canvas;
      this.ctx = canvas.getContext("2d");
      this.gl = !!(glCanvas && KM.eyegl && KM.eyegl.init(glCanvas));
      if (!this.gl && glCanvas) glCanvas.style.display = "none";
      document.body.classList.toggle("eye-gl", this.gl);

      this.kill = 0;
      this.killTarget = 0;
      this.open = 0.5;          // aperture 0 closed .. 1 wide
      this.lid = 0;             // eyelids 0 shut .. ~1.1 wide (starts shut, opens on boot)
      this.sleeping = false;
      this.igniteAt = -100;
      this.blinkAt = -100;
      this.nextBlink = 9;
      this.fix = null;          // where the eye is currently fixated
      this.nextLook = 0;
      this.crestRot = 0;
      this.apRot = 0;
      this.ringRot = 0;
      this.morph = 0;           // crest form: 0 dormant .. 1 awakened
      this.blur = 0;
      this.trans = null;        // running crest transformation
      this.veins = 0;
      this.ignite = 0;
      this.gaze = { x: 0, y: 0 };
      this.mouse = { x: 0, y: 0, t: -1e9 };
      this.cpu = 0;
      this.cpuTarget = 0;
      this.listening = 0;
      this.listenTarget = 0;
      this.trance = 0;
      this.tranceTarget = 0;
      this.hover = 0;
      this.dpr = 1;
      this.resize();
    }

    // ── geometry ────────────────────────────────────────────────────────────
    resize() {
      const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
      const w = window.innerWidth, h = window.innerHeight;
      this.dpr = dpr;
      this.w = w;
      this.h = h;
      this.canvas.width = Math.round(w * dpr);
      this.canvas.height = Math.round(h * dpr);
      this.canvas.style.width = w + "px";
      this.canvas.style.height = h + "px";
      this.cx = w / 2;
      this.cy = h / 2;
      this.R = Math.min(w, h) * 0.18;
      // Render the eye above screen resolution (1.5x on a normal monitor) - sharper detail.
      if (this.gl) KM.eyegl.resize(w, h, Math.min(Math.max((window.devicePixelRatio || 1) * 1.5, 1.5), 2.25));
      else this.buildIris();
    }

    // ── inputs ──────────────────────────────────────────────────────────────
    setMouse(x, y, now) {
      this.mouse.x = x;
      this.mouse.y = y;
      this.mouse.t = now;
    }

    /** Mode changes trigger the ignition / shutdown sequences. */
    setMode(mode, opts) {
      const now = performance.now() / 1000;
      const wasKill = this.killTarget > 0.5;
      this.killTarget = mode === "kill" ? 1 : 0;
      this.sleeping = mode === "sleep";
      const quiet = !!(opts && opts.quiet);
      if (mode === "kill" && !wasKill) {
        if (quiet) { this.morph = 1; this.trans = null; }
        else {
          this.igniteAt = now;
          // Unfold the shutter while whirling two turns, from the release.
          this.startTransform(now + IGN.RELEASE, 1.15, TAU * 2, 1);
        }
      } else if (mode !== "kill" && wasKill) {
        if (quiet) { this.morph = 0; this.trans = null; }
        else if (mode === "sleep") this.startTransform(now, 1.1, 0, 0);   // settles as the lids close
        else this.startTransform(now, 0.9, -TAU, 0);                     // folds back, one turn
      }
    }

    /** Crest transformation: spin by `turn` radians and morph to `toForm` over `dur` s. */
    startTransform(at, dur, turn, toForm) {
      this.trans = { at, dur, rot0: this.crestRot, turn, m0: this.morph, m1: toForm, lastRot: this.crestRot };
    }

    /** True for ~1.3 s after Kill Mode starts (main.js times its effects off this). */
    igniting(t) {
      const s = t - this.igniteAt;
      return s >= 0 && s < IGN.SETTLE;
    }

    setCpu(pct) { this.cpuTarget = KM.clamp((pct || 0) / 100, 0, 1); }
    setListening(on) { this.listenTarget = on ? 1 : 0; }
    setTrance(on) { this.tranceTarget = on ? 1 : 0; }
    hitIris(x, y) {
      const dx = x - (this.cx + this.gaze.x), dy = y - (this.cy + this.gaze.y);
      return dx * dx + dy * dy < this.R * this.R;
    }

    // ── per-frame update ────────────────────────────────────────────────────
    update(dt, t) {
      this.kill = KM.approach(this.kill, this.killTarget, 2.6, dt);
      this.cpu = KM.approach(this.cpu, this.cpuTarget, 1.5, dt);
      this.listening = KM.approach(this.listening, this.listenTarget, 8, dt);
      this.trance = KM.approach(this.trance, this.tranceTarget, 0.8, dt);

      const R = this.R;
      const since = t - this.igniteAt;
      const igniting = since >= 0 && since < IGN.SETTLE;

      // Crest: still, except while transforming.
      let spinning = 0;
      const tr = this.trans;
      if (tr && t >= tr.at) {
        const p = KM.clamp((t - tr.at) / tr.dur, 0, 1);
        const e = KM.easeInOutCubic(p);
        // Stops dead with a tiny recoil.
        const recoil = p > 0.85 && p < 1 ? Math.sin(((p - 0.85) / 0.15) * Math.PI) * 0.035 * Math.sign(tr.turn) : 0;
        const rot = tr.rot0 + tr.turn * e + recoil;
        spinning = Math.abs(rot - tr.lastRot) / Math.max(dt, 1e-3);
        tr.lastRot = rot;
        this.crestRot = rot;
        this.apRot = -rot * 0.35;
        this.morph = KM.lerp(tr.m0, tr.m1, KM.easeInOutCubic(KM.clamp((p - 0.25) / 0.55, 0, 1)));
        if (p >= 1) this.trans = null;
      }
      this.blur = KM.clamp(spinning * 0.03, 0, 0.9);
      this.ringRot += dt * (0.035 + 0.05 * this.kill + Math.min(spinning, 20) * 0.01);

      // ── Gaze (v2.3): a real eye. It doesn't glide - it JUMPS (saccades) to
      // a fixation, holds, and tremors slightly. Following the mouse it snaps
      // after it in hard little jumps; left alone it looks around the room.
      const RX = R * 0.6, RY = R * 0.34;                 // how far the iris can look (v2.6: full socket)
      const mouseFresh = KM.props.eyeTracking && t - this.mouse.t / 1000 < 3 && this.mouse.t > 0;
      let near = 0;
      if (!this.fix) { this.fix = { x: 0, y: 0 }; this.nextLook = t + 1; }
      if (mouseFresh) {
        const dx = this.mouse.x - this.cx, dy = this.mouse.y - this.cy;
        const d = Math.hypot(dx, dy) || 1;
        // Strong pull even for small moves (pow < 1), clamped to the eye's range.
        const pull = Math.pow(Math.min(1, d / (Math.max(this.w, this.h) * 0.38)), 0.55);
        const tx = (dx / d) * pull * RX, ty = (dy / d) * pull * RY;
        near = KM.clamp(1 - (d - R * 1.1) / (R * 1.4), 0, 1);
        // Re-fixate when the target has moved far enough from where it's looking.
        if (Math.hypot(tx - this.fix.x, ty - this.fix.y) > R * 0.035) { this.fix.x = tx; this.fix.y = ty; }
        this.nextLook = t + 1.2;
      } else if (t >= this.nextLook) {
        const alert = this.kill > 0.5;
        const ang = Math.random() * TAU;
        if (alert) {
          // Kill: glance somewhere new (mostly near centre, sometimes far), now and then a double-take.
          const far = Math.random() < 0.3;
          const rad = far ? 0.75 + Math.random() * 0.25 : Math.random() * 0.55;
          this.fix.x = Math.cos(ang) * rad * RX;
          this.fix.y = Math.sin(ang) * rad * RY;
          this.nextLook = t + (Math.random() < 0.15 ? 0.25 : 0.7 + Math.random() * 2.4);
        } else {
          // Passive (v2.7): a lazy wander - gentle looks, long holds, no double-takes.
          const rad = 0.15 + Math.random() * 0.6;
          this.fix.x = Math.cos(ang) * rad * RX;
          this.fix.y = Math.sin(ang) * rad * RY;
          this.nextLook = t + 2.8 + Math.random() * 4.0;
        }
      }
      // Saccade: very fast approach (a jump of ~40-60 ms), then a tiny tremor.
      // v2.7: in Passive with no mouse to follow, a slow smooth glide instead
      // (spring, ~1.5 s to settle). Kill and mouse-following stay snappy.
      // Tremor: barely there in Passive, violent focus in Kill.
      const tremor = R * (0.0007 + 0.0035 * this.kill);
      const fxT = this.fix.x + Math.sin(t * 37.0) * tremor + Math.sin(t * 23.0 + 1.3) * tremor;
      const fyT = this.fix.y + Math.cos(t * 31.0) * tremor;
      if (!this.gv) this.gv = { x: 0, y: 0 };
      if (!mouseFresh && this.kill < 0.5) {
        // Smooth glide: a critically damped spring eases in AND out (no jolt).
        const w = 2.4, k = w * w, c = 2 * w;
        this.gv.x += (k * (fxT - this.gaze.x) - c * this.gv.x) * dt;
        this.gv.y += (k * (fyT - this.gaze.y) - c * this.gv.y) * dt;
        this.gaze.x += this.gv.x * dt;
        this.gaze.y += this.gv.y * dt;
      } else {
        this.gv.x = 0; this.gv.y = 0;
        this.gaze.x = KM.approach(this.gaze.x, fxT, 34, dt);
        this.gaze.y = KM.approach(this.gaze.y, fyT, 34, dt);
      }
      this.hover = KM.approach(this.hover, near, near > this.hover ? 9 : 2.5, dt);

      // ── Eyelids ──
      let lidBase = KM.lerp(0.8, 1.0, this.kill);
      lidBase = KM.lerp(lidBase, Math.min(lidBase, 0.72), this.hover);   // glare when locked on
      lidBase = KM.lerp(lidBase, 0.52, this.trance);                    // heavy-lidded trance
      lidBase = KM.lerp(lidBase, 1.06, this.listening);                 // wide when listening
      let lidT = lidBase, lidRate = 3;

      if (this.sleeping) {
        lidT = 0; lidRate = 2.0;                                        // slow shutdown
      } else if (igniting) {
        if (since < IGN.RELEASE) { lidT = 0.6; lidRate = 9; }           // narrow, gather
        else if (since < IGN.WIDE_END) { lidT = 1.14; lidRate = 22; }   // snap wide
        else { lidT = lidBase; lidRate = 4; }
      } else {
        // Blinks
        if (t >= this.nextBlink && this.lid > 0.3) {
          this.blinkAt = t;
          const k = this.kill > 0.5;
          this.nextBlink = t + (k ? 8 + Math.random() * 8 : 5 + Math.random() * 9);
        }
        const b = t - this.blinkAt;
        const slow = this.kill > 0.5 ? 1.5 : 1;                         // Kill: slow, deliberate
        if (b >= 0 && b < 0.07 * slow) { lidT = 0; lidRate = 45 / slow; }
        else if (b >= 0.07 * slow && b < 0.13 * slow) { lidT = 0; lidRate = 45; }
        else if (b >= 0.13 * slow && b < 0.45 * slow) { lidRate = 13 / slow; }
        else if (this.lid < lidBase - 0.3) { lidRate = 0.9; }           // waking from Sleep: slow
      }
      this.lid = KM.approach(this.lid, lidT, lidRate, dt);

      // ── Aperture (pupil) ──
      let openT = KM.lerp(0.5, 0.74, this.kill);
      openT = KM.lerp(openT, 0.17, this.hover);                         // locks on: pin-point
      if (this.trance > 0.5) openT = 0.34;
      if (this.listening > 0.1) openT = KM.lerp(openT, 0.9 + Math.sin(t * 9) * 0.05, this.listening);
      let openRate = 5;
      if (igniting) {
        if (since < IGN.RELEASE) { openT = 0.05; openRate = 18; }               // pin-point
        else if (since < IGN.WIDE_END + 0.2) { openT = 1.0; openRate = 26; }    // blows wide
        else openRate = 3;
      }
      this.open = KM.approach(this.open, openT, openRate, dt);

      // ── Flare, veins, heartbeat ──
      this.ignite = since >= IGN.RELEASE && since < 2.2 ? Math.exp(-Math.max(0, since - IGN.FLARE) * 3.2) : 0;
      this.veins = KM.approach(this.veins, this.killTarget > 0.5 && !this.sleeping ? 1 : 0,
        this.killTarget > 0.5 ? 0.32 : 1.6, dt);
      // Steady molten glow (no heartbeat), a little hotter while listening.
      this.pulse = (0.35 + 0.25 * this.listening) * (1 - 0.6 * this.trance);

      // (v1.6: audio ring removed with the other rings.)
    }

    // ── drawing ─────────────────────────────────────────────────────────────
    draw(t) {
      const ctx = this.ctx, R = this.R, cx = this.cx, cy = this.cy, k = this.kill;
      ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
      ctx.clearRect(0, 0, this.w, this.h);
      // Asleep with the lids shut: nothing to draw (saves the GPU).
      if (this.sleeping && this.lid < 0.004) {
        if (!this._blank) { if (this.gl) KM.eyegl.clear(); this._blank = true; }
        return;
      }
      this._blank = false;
      const s = R / 180;
      const ex = cx + this.gaze.x, ey = cy + this.gaze.y;

      // The eye itself (GPU) - or the flat fallback.
      if (this.gl) {
        KM.eyegl.render({
          t, cx: ex, cy: ey, bx: cx, by: cy, R,
          kill: k, open: this.open, lid: this.lid, rot: this.crestRot, apRot: this.apRot,
          pulse: this.pulse || 0, listen: this.listening, trance: this.trance,
          ignite: this.ignite, veins: this.veins, hover: this.hover,
          morph: this.morph, blur: this.blur,
        });
      } else {
        this.drawFlatEye(ctx, ex, ey, R, s, k, t);
      }

      // Shockwave on the release (a burst, not a HUD ring).
      const since = t - this.igniteAt;
      for (const [delay, width, reach] of [[IGN.FLARE - 0.04, 0.06, 3.4], [IGN.FLARE + 0.1, 0.025, 2.4]]) {
        const e = (since - delay) / 1.2;
        if (e < 0 || e > 1) continue;
        const rr = R * (1.1 + reach * KM.easeOutCubic(e));
        ctx.save();
        ctx.globalCompositeOperation = "lighter";
        ctx.strokeStyle = `rgba(255,60,40,${Math.pow(1 - e, 1.8) * 0.85})`;
        ctx.lineWidth = Math.max(1, R * width * (1 - e));
        ctx.beginPath();
        ctx.ellipse(cx, cy, rr * 1.25, rr, 0, 0, TAU);
        ctx.stroke();
        ctx.restore();
      }

      // Listening: a soft red glow behind the lids, breathing quickly.
      if (this.listening > 0.02) {
        ctx.save();
        ctx.globalCompositeOperation = "lighter";
        const a = 0.22 * this.listening * (0.75 + 0.25 * Math.sin(t * 8));
        const g = ctx.createRadialGradient(ex, ey, R * 0.9, ex, ey, R * 2.1);
        g.addColorStop(0, `rgba(255,34,34,${a})`);
        g.addColorStop(1, "rgba(255,34,34,0)");
        ctx.fillStyle = g;
        ctx.fillRect(cx - R * 2.2, cy - R * 2.2, R * 4.4, R * 4.4);
        ctx.restore();
      }
    }

    // ══════════════════════════════════════════════════════════════════════
    // FLAT FALLBACK (no WebGL) - the original 2D eye, made opaque
    // ══════════════════════════════════════════════════════════════════════
    buildIris() {
      const R = this.R;
      const size = Math.ceil(R * 2.1 * this.dpr);
      const c = document.createElement("canvas");
      c.width = c.height = size;
      const g = c.getContext("2d");
      g.scale(this.dpr, this.dpr);
      const o = R * 1.05;
      const grad = g.createRadialGradient(o, o, 0, o, o, R);
      grad.addColorStop(0.0, "#160000");
      grad.addColorStop(0.26, "#300202");
      grad.addColorStop(0.5, "#8e0b0b");
      grad.addColorStop(0.72, "#cc1111");
      grad.addColorStop(0.88, "#7a0909");
      grad.addColorStop(0.97, "#2a0101");
      grad.addColorStop(1.0, "#0a0000");
      g.fillStyle = grad;
      g.beginPath();
      g.arc(o, o, R, 0, TAU);
      g.fill();
      let seed = 1337;
      const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
      for (let i = 0; i < 520; i++) {
        const a = rnd() * TAU;
        const r0 = R * (0.3 + rnd() * 0.18), r1 = R * (0.7 + rnd() * 0.27);
        const bend = (rnd() - 0.5) * 0.18, bright = rnd();
        g.strokeStyle = bright > 0.85 ? `rgba(255,120,90,${0.08 + rnd() * 0.1})`
          : `rgba(${bright > 0.5 ? 255 : 30},${bright > 0.5 ? 40 : 0},${bright > 0.5 ? 30 : 0},${0.05 + rnd() * 0.12})`;
        g.lineWidth = 0.5 + rnd() * 1.1;
        g.beginPath();
        g.moveTo(o + Math.cos(a) * r0, o + Math.sin(a) * r0);
        const am = a + bend, rm = (r0 + r1) / 2;
        g.quadraticCurveTo(o + Math.cos(am) * rm, o + Math.sin(am) * rm, o + Math.cos(a) * r1, o + Math.sin(a) * r1);
        g.stroke();
      }
      g.strokeStyle = "rgba(6,0,0,0.9)";
      g.lineWidth = R * 0.06;
      g.beginPath();
      g.arc(o, o, R * 0.975, 0, TAU);
      g.stroke();
      this.iris = c;
      this.irisOffset = o;
    }

    drawFlatEye(ctx, ex, ey, R, s, k, t) {
      if (!this.iris) this.buildIris();
      ctx.save();
      ctx.translate(ex, ey);
      ctx.save();
      ctx.rotate(t * 0.012);
      ctx.drawImage(this.iris, -this.irisOffset, -this.irisOffset, this.iris.width / this.dpr, this.iris.height / this.dpr);
      ctx.restore();
      this.drawCrest(ctx, R * 0.61, this.crestRot, k);
      this.drawAperture(ctx, R * 0.31, this.open, this.apRot, t);
      ctx.restore();
      // Lids as two dark shapes (simple version of the GPU eyelids).
      const open = KM.clamp(this.lid, 0, 1.2) * R * 1.2;
      ctx.fillStyle = "#050000";
      ctx.beginPath();
      ctx.rect(this.cx - R * 1.8, this.cy - R * 1.8, R * 3.6, R * 1.8 - open);
      ctx.rect(this.cx - R * 1.8, this.cy + open * 0.84, R * 3.6, R * 1.8);
      ctx.fill();
    }

    drawCrest(ctx, Rc, rot, k) {
      const d = Rc * 0.62, h = Rc * 0.3, Ro = d + h, sweep = 1.3;
      ctx.save();
      ctx.rotate(rot);
      for (let i = 0; i < 3; i++) {
        ctx.save();
        ctx.rotate((i * TAU) / 3);
        const a0 = -Math.PI / 2, tipA = a0 + sweep, ctrlA = a0 + sweep * 0.5;
        const path = new Path2D();
        path.moveTo(0, -Ro);
        path.arc(0, 0, Ro, a0, tipA, false);
        path.quadraticCurveTo(Math.cos(ctrlA) * Rc * 0.52, Math.sin(ctrlA) * Rc * 0.52, 0, -(d - h));
        path.closePath();
        const head = new Path2D();
        head.arc(0, -d, h, 0, TAU);
        ctx.strokeStyle = `rgba(255,50,40,${0.5 + 0.35 * k})`;
        ctx.lineWidth = 2.4;
        ctx.stroke(path);
        ctx.stroke(head);
        const fill = ctx.createLinearGradient(0, -Ro, 0, -(d - h));
        fill.addColorStop(0, "#2a0404");
        fill.addColorStop(1, "#0c0000");
        ctx.fillStyle = fill;
        ctx.fill(path);
        ctx.fill(head);
        ctx.restore();
      }
      ctx.restore();
    }

    drawAperture(ctx, pr, open, rot) {
      const p = pr * (0.1 + 0.8 * KM.clamp(open, 0, 1));
      const verts = [];
      for (let i = 0; i < 6; i++) {
        const a = rot + (i * TAU) / 6;
        verts.push([Math.cos(a) * p, Math.sin(a) * p]);
      }
      const blades = new Path2D();
      blades.arc(0, 0, pr, 0, TAU);
      blades.moveTo(verts[0][0], verts[0][1]);
      for (let i = 1; i < 6; i++) blades.lineTo(verts[i][0], verts[i][1]);
      blades.closePath();
      ctx.fillStyle = "#0d0202";
      ctx.fill(blades, "evenodd");
      ctx.fillStyle = "#000";
      ctx.beginPath();
      ctx.moveTo(verts[0][0], verts[0][1]);
      for (let i = 1; i < 6; i++) ctx.lineTo(verts[i][0], verts[i][1]);
      ctx.closePath();
      ctx.fill();
    }
  }

  KM.Eye = Eye;
})();
