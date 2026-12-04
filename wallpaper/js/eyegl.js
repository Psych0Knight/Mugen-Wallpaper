/* ============================================================================
 * eyegl.js — Kill Mode Desktop: the eye, rendered on the GPU (WebGL)
 * ----------------------------------------------------------------------------
 * The solid, lit, "hyper-real" eye. eye.js owns the behaviour (gaze, blinks,
 * ignition, shutdown) and calls render() every frame with the numbers; this
 * file only turns those numbers into pixels. If WebGL isn't available, eye.js
 * falls back to its older flat Canvas2D drawing.
 *
 * What one pixel goes through (fragment shader below):
 *   1. EYELIDS  - an almond opening in the dark. Lids belong to the socket
 *                 (they don't follow the gaze), close for blinks / Sleep and
 *                 tear open on Kill. Ember rim light along their edges.
 *   2. SOCKET   - heavy darkness around the eye, so it stares out of a void.
 *   3. SCLERA   - black, wet. In Kill Mode glowing red veins creep across it
 *                 and crack outward into the darkness.
 *   4. IRIS     - fully opaque. Radial fibres (3-D noise in polar space),
 *                 crypts (dark pits), a ragged collarette ring, a dark limbal
 *                 ring at the edge, depth shading toward the pupil.
 *   5. CREST    - our engraved three-comma crest, recessed into the iris and
 *                 lit as forged metal (normals from a blurred mask texture),
 *                 with molten edges that pulse with the heartbeat.
 *   6. PUPIL    - six-blade aperture: gunmetal blades, solid black opening.
 *   7. CORNEA   - wet highlights fixed to the socket, so the iris slides
 *                 under them as the eye moves (parallax = depth), fresnel rim.
 *   8. FX       - ignition flare, heartbeat, listening glow, trance dimming,
 *                 film grain.
 * Original design (see the design brief art rule).
 * v1.0 2026-12-01 (project v1.4)
 * v1.2 2026-12-01 (project v1.6) Feedback: liked the shutter form. Passive is now a
 *      soft unmarked iris; the shutter UNFOLDS out of the pupil (radial reveal
 *      with a molten leading edge) while spinning, and folds back on leaving
 *      Kill. Veins stay inside the eye (no cracks into the dark). Sharper:
 *      renders above screen resolution, extra fibre detail, dome shading.
 * v1.1 2026-12-01 (project v1.5) Feedback: the crest should be STILL and only move
 *      as a transformation. Two crest forms (Passive "dormant" / Kill
 *      "awakened" = six-blade shutter in a notched collar), cross-morphed
 *      with motion blur while it whirls between them. Heartbeat pulse removed (steady molten glow).
 * ==========================================================================*/
(function () {
  "use strict";
  const KM = window.KM;
  const TAU = Math.PI * 2;

  const VERT = `
attribute vec2 aPos;
void main() { gl_Position = vec4(aPos, 0.0, 1.0); }`;

  const FRAG = `
precision highp float;
uniform vec2  uRes;
uniform float uTime;
uniform vec2  uCenter;   // eyeball centre (gaze applied), device px, GL coords
uniform vec2  uBase;     // socket centre (no gaze), device px
uniform float uR;        // iris radius, device px
uniform float uKill;     // 0..1
uniform float uOpen;     // aperture 0..1
uniform float uLid;      // 0 shut .. ~1.1 wide
uniform float uRot;      // crest rotation (radians)
uniform float uApRot;    // aperture rotation
uniform float uPulse;    // heartbeat 0..1
uniform float uListen;   // 0..1
uniform float uTrance;   // 0..1
uniform float uIgnite;   // 0..1 flare
uniform float uVeins;    // 0..1 how far the veins have crept
uniform float uHover;    // 0..1 mouse locked on
uniform sampler2D uCrest;  // dormant form: R = shape (sharp), G = shape (soft), B = engraved lines
uniform sampler2D uCrestB; // awakened form, same channels
uniform float uMorph;      // 0 dormant .. 1 awakened (radial unfold from the pupil)
uniform float uBlur;       // motion-blur spread (radians) while the crest whirls

const float TAU = 6.28318530718;
const vec3 EMBER = vec3(1.0, 0.13, 0.09);

float hash13(vec3 p3) {
  p3 = fract(p3 * 0.1031);
  p3 += dot(p3, p3.zyx + 31.32);
  return fract((p3.x + p3.y) * p3.z);
}
float noise3(vec3 p) {
  vec3 i = floor(p), f = fract(p);
  vec3 u = f * f * (3.0 - 2.0 * f);
  float n000 = hash13(i), n100 = hash13(i + vec3(1,0,0));
  float n010 = hash13(i + vec3(0,1,0)), n110 = hash13(i + vec3(1,1,0));
  float n001 = hash13(i + vec3(0,0,1)), n101 = hash13(i + vec3(1,0,1));
  float n011 = hash13(i + vec3(0,1,1)), n111 = hash13(i + vec3(1,1,1));
  return mix(mix(mix(n000, n100, u.x), mix(n010, n110, u.x), u.y),
             mix(mix(n001, n101, u.x), mix(n011, n111, u.x), u.y), u.z);
}
float fbm3(vec3 p) {
  float v = 0.0, a = 0.5;
  for (int i = 0; i < 4; i++) { v += a * noise3(p); p = p * 2.07 + 17.3; a *= 0.5; }
  return v;
}
mat2 rot2(float a) { float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }

// Hexagon distance (Inigo Quilez), r = inradius.
float sdHex(vec2 p, float r) {
  const vec3 k = vec3(-0.866025404, 0.5, 0.577350269);
  p = abs(p);
  p -= 2.0 * min(dot(k.xy, p), 0.0) * k.xy;
  p -= vec2(clamp(p.x, -k.z * r, k.z * r), r);
  return length(p) * sign(p.y);
}
float sdRoundBox(vec2 p, vec2 b, float r) {
  vec2 q = abs(p) - b + r;
  return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}

// Branching vein lines: iso-lines of warped noise in polar space.
float veins(vec2 p, float t) {
  float rr = length(p);
  vec2 d = p / max(rr, 1e-4);
  float w = noise3(vec3(d * 4.0, rr * 1.3 - t * 0.02));
  float n = noise3(vec3(d * 10.0 + w * 2.2, rr * 2.4));
  float n2 = noise3(vec3(d * 23.0 + w * 3.0, rr * 4.0 + 5.0));
  float l1 = 1.0 - smoothstep(0.0, 0.045, abs(n - 0.5));
  float l2 = 1.0 - smoothstep(0.0, 0.03, abs(n2 - 0.5));
  return max(l1, l2 * 0.55);
}

float revealR() { return mix(0.2, 1.08, uMorph); }
vec4 crestTex(vec2 q) {
  // Iris space -> texture: the texture covers [-1,1]; canvas y runs down.
  vec2 uv = vec2(q.x * 0.5 + 0.5, 0.5 - q.y * 0.5);
  // The awakened shutter unfolds outward from the pupil as uMorph rises.
  float rr = length(q) / 0.7;
  float show = smoothstep(revealR() + 0.05, revealR() - 0.05, rr);
  return mix(texture2D(uCrest, uv), texture2D(uCrestB, uv), show);
}
// The crest smeared along its spin (only while it whirls between forms).
vec4 crestBlur(vec2 q) {
  if (uBlur < 0.002) return crestTex(q);
  vec4 acc = vec4(0.0);
  for (int i = 0; i < 5; i++) {
    float f = float(i) / 4.0 - 0.5;
    acc += crestTex(rot2(f * uBlur) * q);
  }
  return acc / 5.0;
}

void main() {
  vec2 px = gl_FragCoord.xy;
  vec2 qb = (px - uBase) / uR;            // socket space
  float rb = length(qb * vec2(0.78, 1.0));
  if (rb > 3.4) { gl_FragColor = vec4(0.0); return; }

  vec2 q = (px - uCenter) / uR;           // eyeball space
  float r = length(q);
  float a = atan(q.y, q.x);
  float t = uTime;
  float aa = 1.4 / uR;                    // ~1.4 px of anti-aliasing

  // ── 1. EYELIDS ────────────────────────────────────────────────────────────
  float lidH = max(uLid, 0.0) * 1.2;
  float xx = qb.x / 1.62;
  float shape = sqrt(max(0.0, 1.0 - xx * xx));
  float upper = lidH * shape;
  float lower = -lidH * shape * 0.84;
  float inside = min(upper - qb.y, qb.y - lower);   // >0 = inside the opening
  // Past the almond's tips, "outside" is the true distance to the tip (stops a
  // light band running across the whole screen at eye level).
  float tipD = abs(qb.x) - 1.62;
  if (tipD > 0.0) inside = -length(vec2(tipD, qb.y));
  float opening = smoothstep(-aa, aa, inside) * step(0.0005, uLid);

  // ── 2. SOCKET (darkness + lids) ───────────────────────────────────────────
  float lidTex = fbm3(vec3(qb * 3.0, t * 0.03));
  vec3 lidCol = vec3(0.016, 0.0, 0.0) + vec3(0.05, 0.004, 0.004) * lidTex;
  float socketA = smoothstep(3.3, 1.0, rb) * (0.82 + 0.14 * uKill - 0.25 * uTrance);
  // Ember rim light on the lid edges (just outside the opening).
  float outside = max(-inside, 0.0);
  float rim = exp(-outside * 34.0) * (1.0 - opening) * step(0.0005, uLid) * step(abs(xx), 1.0);
  vec3 rimCol = EMBER * rim * (0.35 + 0.45 * uKill + 0.35 * uPulse + 0.8 * uIgnite) * (1.0 - 0.5 * uTrance);
  // A wider, softer bloom from the eye bleeding through the lashline.
  float bloom = exp(-outside * 6.0) * (1.0 - opening) * smoothstep(0.0, 0.25, uLid);
  rimCol += EMBER * bloom * (0.06 + 0.14 * uKill + 0.25 * uIgnite);


  // ── 3-7. THE EYEBALL ──────────────────────────────────────────────────────
  vec3 eye = vec3(0.0);
  if (opening > 0.0) {
    // SCLERA: black, wet, veined in Kill Mode.
    vec3 sclera = vec3(0.028, 0.0, 0.0) + vec3(0.03, 0.002, 0.002) * fbm3(vec3(q * 2.5, 1.0));
    float vFront = 1.75 - 0.72 * uVeins;                       // creeps inward from the lids
    float vMask = smoothstep(vFront - 0.12, vFront + 0.12, r) * smoothstep(0.98, 1.06, r);
    sclera += EMBER * veins(q * 1.15, t) * vMask * uVeins * 0.55;

    // IRIS
    vec2 dir = q / max(r, 1e-4);
    float f1 = noise3(vec3(dir * 34.0, r * 3.0 + t * 0.015));
    float f2 = noise3(vec3(dir * 88.0, r * 7.0));
    float f3 = noise3(vec3(dir * 9.0, r * 1.5 - t * 0.01));
    float f4 = noise3(vec3(dir * 170.0, r * 12.0));
    float fib = f1 * 0.5 + f2 * 0.27 + f3 * 0.13 + f4 * 0.1;
    float cr = noise3(vec3(dir * 6.5, r * 4.5 + 3.1));
    float crypt = smoothstep(0.66, 0.8, cr) * smoothstep(0.58, 0.66, r) * smoothstep(0.93, 0.8, r);
    float collR = 0.47 + 0.035 * sin(a * 21.0 + f3 * 6.0) + 0.015 * sin(a * 47.0);
    float coll = exp(-pow((r - collR) / 0.022, 2.0));

    // Hot inner band (so the dark crest stands out), deep red outer field.
    vec3 iris = mix(vec3(0.12, 0.0, 0.0), vec3(0.98, 0.16, 0.05), smoothstep(0.24, 0.42, r));
    iris = mix(iris, vec3(0.74, 0.045, 0.02), smoothstep(0.5, 0.7, r));
    iris *= 0.5 + 0.8 * fib;
    iris = mix(iris, iris * 0.6, crypt);
    iris += vec3(1.0, 0.4, 0.12) * coll * 0.18;
    iris *= 1.0 - smoothstep(0.8, 1.0, r) * 0.92;              // limbal ring
    iris *= mix(0.3, 1.0, smoothstep(0.24, 0.36, r));           // depth toward the pupil
    iris *= 0.82 + 0.3 * dot(dir, normalize(vec2(-0.55, 0.65))) * smoothstep(0.3, 0.9, r);  // dome lit from top-left
    iris += vec3(1.0, 0.45, 0.3) * pow(f4, 6.0) * 0.12 * smoothstep(0.4, 0.8, r);           // wet glints in the fibres
    iris *= (0.9 + 0.32 * uKill + 0.12 * uPulse + 0.35 * uListen) * (1.0 - 0.35 * uTrance);
    iris += EMBER * uIgnite * 0.6 * smoothstep(1.0, 0.3, r);

    // CREST: engraved, forged metal.
    vec2 qc = rot2(-uRot) * q;
    vec4 ct = crestBlur(qc);
    float e = 1.5 / 512.0;
    float sx = crestTex(qc + vec2(e * 2.0, 0.0)).g - crestTex(qc - vec2(e * 2.0, 0.0)).g;
    float sy = crestTex(qc + vec2(0.0, e * 2.0)).g - crestTex(qc - vec2(0.0, e * 2.0)).g;
    vec2 grad = rot2(uRot) * vec2(sx, sy);
    vec3 N = normalize(vec3(grad * 7.0, 1.0));                  // recessed: walls face inward
    vec3 L = normalize(vec3(-0.55, 0.65, 0.6));
    vec3 L2 = normalize(vec3(0.3, -0.8, 0.45));                 // red rim light from below
    float diff = max(dot(N, L), 0.0);
    float spec = pow(max(dot(reflect(-L, N), vec3(0.0, 0.0, 1.0)), 0.0), 36.0);
    float diff2 = max(dot(N, L2), 0.0);
    vec3 metal = vec3(0.15, 0.014, 0.012) * (0.3 + 0.9 * diff) + vec3(0.95, 0.3, 0.22) * spec * 0.6
               + EMBER * diff2 * 0.1;
    metal *= 1.0 - 0.35 * uTrance;
    float wall = clamp(length(vec2(sx, sy)) * 9.0, 0.0, 1.0);   // the groove walls
    float molten = wall * (0.55 + 0.7 * uPulse + 0.5 * uKill + 1.5 * uIgnite + 0.4 * uListen);
    vec3 crestCol = mix(iris * 0.3, metal, ct.r);
    crestCol += mix(EMBER, vec3(1.0, 0.55, 0.3), 0.25) * molten * 0.7;
    crestCol += EMBER * ct.b * (0.25 + 0.4 * uPulse + 0.3 * uKill);  // engraved lines glow
    iris = mix(iris, crestCol, max(ct.r, wall * 0.6));
    // The molten front of the unfolding shutter.
    float front = exp(-pow((r / 0.7 - revealR()) / 0.035, 2.0)) * step(0.01, uMorph) * step(uMorph, 0.99);
    iris += mix(EMBER, vec3(1.0, 0.6, 0.35), 0.4) * front * 1.4;

    // PUPIL: six-blade aperture.
    float pr = 0.27;
    float p = pr * (0.1 + 0.8 * clamp(uOpen, 0.0, 1.0));
    vec2 qa = rot2(uApRot) * q;
    float dh = sdHex(qa, p * 0.866);
    vec3 pupil = iris;
    if (r < pr + 0.03) {
      float ra = length(qa);
      float aa2 = atan(qa.y, qa.x);
      float seam = fract(aa2 / TAU * 6.0 + ra / pr * 0.42);
      float seamLine = smoothstep(0.035, 0.0, min(seam, 1.0 - seam));
      float brushed = noise3(vec3(dir * 60.0, ra * 2.0));
      vec3 blade = vec3(0.045, 0.01, 0.01) * (0.7 + 0.5 * brushed);
      blade += vec3(0.5, 0.12, 0.1) * pow(max(dot(normalize(vec3(qa * 0.6, 1.0)), L), 0.0), 18.0) * 0.25;
      blade += EMBER * seamLine * 0.22;
      float ring = smoothstep(0.012, 0.0, abs(r - pr));
      vec3 housing = mix(pupil, vec3(0.0), smoothstep(pr + 0.03, pr, r));
      pupil = mix(housing, blade, smoothstep(pr + aa, pr - aa, r));
      pupil += EMBER * ring * 0.35;
      // The opening: solid black, with a faint red core when listening.
      float hole = smoothstep(aa, -aa, dh);
      vec3 core = EMBER * exp(-length(qa) / max(p, 0.01) * 3.0) * (0.06 + 0.5 * uListen);
      pupil = mix(pupil, core, hole);
    }
    iris = pupil;

    // Iris vs sclera
    vec3 ball = mix(iris, sclera, smoothstep(0.985, 1.015, r));

    // CORNEA: wet highlights fixed to the socket (parallax), fresnel rim.
    float box = sdRoundBox(rot2(0.5) * (qb - vec2(-0.38, 0.40)), vec2(0.16, 0.07), 0.07);
    float hl = smoothstep(0.09, -0.05, box) * (0.16 + 0.03 * sin(t * 0.7));
    float dot1 = exp(-dot(qb - vec2(0.34, -0.3), qb - vec2(0.34, -0.3)) * 380.0) * 0.32;
    float dot2 = exp(-dot(qb - vec2(-0.12, 0.62), qb - vec2(-0.12, 0.62)) * 900.0) * 0.3;
    float env = fbm3(vec3(qb * 1.8, t * 0.05)) * smoothstep(0.55, 1.05, length(qb));
    vec3 wet = vec3(1.0, 0.86, 0.82) * (hl + dot1 + dot2) + vec3(0.6, 0.06, 0.04) * env * 0.18;
    ball += wet * (1.0 - 0.6 * uTrance) * (1.0 - 0.3 * uHover);

    // Ambient occlusion where the lids meet the eyeball.
    float ao = smoothstep(0.0, 0.32, inside);
    ball *= mix(0.12, 1.0, ao);
    eye = ball;
  }

  // ── COMPOSE (premultiplied alpha) ─────────────────────────────────────────
  vec3 dark = lidCol * socketA;
  vec3 col = mix(dark, eye, opening) + rimCol;
  float alpha = max(mix(socketA, 1.0, opening), clamp(max(max(rimCol.r, rimCol.g), rimCol.b), 0.0, 1.0));

  // Film grain on the eye itself.
  float g = hash13(vec3(px, floor(t * 24.0))) - 0.5;
  col += g * 0.03 * alpha;

  gl_FragColor = vec4(max(col, 0.0), alpha);
}`;

  const G = (KM.eyegl = { ok: false, u: {} });

  function compile(gl, type, src) {
    const s = gl.createShader(type);
    gl.shaderSource(s, src);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) {
      console.error("Eye shader compile error:", gl.getShaderInfoLog(s));
      return null;
    }
    return s;
  }

  /**
   * SPEC:
   * - Draws the crest into a 512x512 texture: R = the shape (sharp edge),
   *   G = the same shape blurred (used as a height map for the bevel),
   *   B = the thin engraved lines inside it. The texture spans iris space
   *   [-1, 1]; the crest's outer radius is 0.7 of the iris.
   */
  function buildCrestTexture(gl, form) {
    const N = 512, half = N / 2;
    // dormant:  soft and unmarked (v1.6; the three-comma crest is kept in
    //           commas() for the flat fallback / future use).
    // awakened: the mechanism arms - six curved shutter blades radiating from
    //           the pupil, inside a notched engraved collar. Echoes the
    //           aperture pupil; original design (see brief art rule).
    const awakened = form === "awakened";
    const Rc = 0.7 * half;
    const d = Rc * 0.62, h = Rc * 0.3, Ro = d + h, sweep = 1.3;

    const commas = (ctx, lines) => {
      for (let i = 0; i < 3; i++) {
        ctx.save();
        ctx.rotate((i * TAU) / 3);
        const a0 = -Math.PI / 2, tipA = a0 + sweep, ctrlA = a0 + sweep * 0.5;
        if (!lines) {
          ctx.beginPath();
          ctx.moveTo(0, -Ro);
          ctx.arc(0, 0, Ro, a0, tipA, false);
          ctx.quadraticCurveTo(Math.cos(ctrlA) * Rc * 0.52, Math.sin(ctrlA) * Rc * 0.52, 0, -(d - h));
          ctx.closePath();
          ctx.fill();
          ctx.beginPath();
          ctx.arc(0, -d, h, 0, TAU);
          ctx.fill();
        } else {
          ctx.beginPath();
          ctx.arc(0, 0, Ro - h * 0.38, a0 + 0.42, tipA - 0.22);
          ctx.stroke();
          ctx.beginPath();
          ctx.arc(0, -d, h * 0.55, 0, TAU);
          ctx.stroke();
        }
        ctx.restore();
      }
    };

    const shutter = (ctx, lines) => {
      const ri = Rc * 0.4, ro = Rc * 0.86, w = 0.78, twist = 0.62;
      for (let i = 0; i < 6; i++) {
        const th = (i * TAU) / 6;
        const p = (r, a) => [Math.cos(a) * r, Math.sin(a) * r];
        if (!lines) {
          ctx.beginPath();
          ctx.moveTo(...p(ri, th));
          ctx.arc(0, 0, ri, th, th + w, false);
          const c1 = p((ri + ro) * 0.55, th + w + twist * 0.35);
          ctx.quadraticCurveTo(c1[0], c1[1], ...p(ro, th + w + twist));
          ctx.arc(0, 0, ro, th + w + twist, th + twist + 0.08, true);
          const c2 = p((ri + ro) * 0.5, th + twist * 0.3);
          ctx.quadraticCurveTo(c2[0], c2[1], ...p(ri, th));
          ctx.closePath();
          ctx.fill();
        } else {
          const a = th + w * 0.5;
          ctx.beginPath();
          ctx.moveTo(...p(ri * 1.12, a));
          const c = p((ri + ro) * 0.55, a + twist * 0.45);
          ctx.quadraticCurveTo(c[0], c[1], ...p(ro * 0.94, a + twist * 0.95));
          ctx.stroke();
        }
      }
      // Notched collar
      const c0 = Rc * 0.93, c1r = Rc * 1.0;
      if (!lines) {
        ctx.beginPath();
        ctx.arc(0, 0, c1r, 0, TAU);
        ctx.arc(0, 0, c0, 0, TAU, true);
        ctx.fill("evenodd");
        ctx.save();
        ctx.globalCompositeOperation = "destination-out";
        for (let i = 0; i < 12; i++) {
          ctx.save();
          ctx.rotate((i * TAU) / 12);
          ctx.fillRect(-Rc * 0.018, -c1r - 2, Rc * 0.036, c1r - c0 + 4);
          ctx.restore();
        }
        ctx.restore();
      } else {
        ctx.beginPath();
        ctx.arc(0, 0, (c0 + c1r) / 2, 0, TAU);
        ctx.stroke();
      }
    };

    // Dormant (Passive): soft and unmarked - just a faint engraved ring.
    const soft = (ctx, lines) => {
      if (!lines) return;
      ctx.beginPath();
      ctx.arc(0, 0, Rc * 0.9, 0, TAU);
      ctx.stroke();
    };

    const paths = (ctx, lines) => {
      ctx.save();
      ctx.translate(half, half);
      if (awakened) shutter(ctx, lines);
      else soft(ctx, lines);
      ctx.restore();
    };

    const mk = () => {
      const c = document.createElement("canvas");
      c.width = c.height = N;
      return [c, c.getContext("2d")];
    };
    const [cs, xs] = mk();
    xs.fillStyle = "#fff";
    paths(xs, false);
    const [cb, xb] = mk();
    xb.filter = "blur(7px)";
    xb.drawImage(cs, 0, 0);
    const [cl, xl] = mk();
    xl.strokeStyle = "#fff";
    xl.lineWidth = 2.2;
    paths(xl, true);

    const ds = xs.getImageData(0, 0, N, N).data;
    const db = xb.getImageData(0, 0, N, N).data;
    const dl = xl.getImageData(0, 0, N, N).data;
    const out = new Uint8Array(N * N * 4);
    for (let i = 0; i < N * N; i++) {
      out[i * 4] = ds[i * 4 + 3];
      out[i * 4 + 1] = db[i * 4 + 3];
      out[i * 4 + 2] = dl[i * 4 + 3];
      out[i * 4 + 3] = 255;
    }
    const tex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, N, N, 0, gl.RGBA, gl.UNSIGNED_BYTE, out);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    return tex;
  }

  /** Sets up WebGL on the canvas. Returns false (and eye.js uses its 2D fallback) on any failure. */
  G.init = function (canvas) {
    G.canvas = canvas;
    let gl = null;
    try {
      gl = canvas.getContext("webgl", { antialias: false, alpha: true, premultipliedAlpha: true,
        preserveDrawingBuffer: false, powerPreference: "high-performance" });
    } catch (e) { gl = null; }
    if (!gl) return false;
    const vs = compile(gl, gl.VERTEX_SHADER, VERT);
    const fs = compile(gl, gl.FRAGMENT_SHADER, FRAG);
    if (!vs || !fs) return false;
    const prog = gl.createProgram();
    gl.attachShader(prog, vs);
    gl.attachShader(prog, fs);
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
      console.error("Eye shader link error:", gl.getProgramInfoLog(prog));
      return false;
    }
    gl.useProgram(prog);
    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]), gl.STATIC_DRAW);
    const loc = gl.getAttribLocation(prog, "aPos");
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    for (const n of ["uRes", "uTime", "uCenter", "uBase", "uR", "uKill", "uOpen", "uLid", "uRot", "uApRot",
      "uPulse", "uListen", "uTrance", "uIgnite", "uVeins", "uHover", "uCrest", "uCrestB", "uMorph", "uBlur"]) {
      G.u[n] = gl.getUniformLocation(prog, n);
    }
    try {
      gl.activeTexture(gl.TEXTURE0);
      G.tex = buildCrestTexture(gl, "dormant");
      gl.activeTexture(gl.TEXTURE1);
      G.texB = buildCrestTexture(gl, "awakened");
    } catch (e) {
      console.error("Crest texture failed:", e);
      return false;
    }
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, G.tex);
    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_2D, G.texB);
    gl.uniform1i(G.u.uCrest, 0);
    gl.uniform1i(G.u.uCrestB, 1);
    gl.clearColor(0, 0, 0, 0);
    G.gl = gl;
    G.ok = true;
    return true;
  };

  /** Matches the canvas to the screen (device pixels, capped at 2x). */
  G.resize = function (w, h, dpr) {
    if (!G.ok) return;
    G.dpr = dpr;
    G.canvas.width = Math.round(w * dpr);
    G.canvas.height = Math.round(h * dpr);
    G.canvas.style.width = w + "px";
    G.canvas.style.height = h + "px";
    G.gl.viewport(0, 0, G.canvas.width, G.canvas.height);
  };

  /**
   * SPEC:
   * - p = { t, cx, cy (eyeball centre, CSS px), bx, by (socket centre),
   *         R, kill, open, lid, rot, apRot, pulse, listen, trance, ignite,
   *         veins, hover, morph (0 dormant..1 awakened), blur (spin smear) }.
   * - Converts CSS px (y down) to device px (GL, y up) and draws one frame.
   */
  G.render = function (p) {
    if (!G.ok) return;
    const gl = G.gl, u = G.u, d = G.dpr, H = G.canvas.height;
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.uniform2f(u.uRes, G.canvas.width, H);
    gl.uniform1f(u.uTime, p.t);
    gl.uniform2f(u.uCenter, p.cx * d, H - p.cy * d);
    gl.uniform2f(u.uBase, p.bx * d, H - p.by * d);
    gl.uniform1f(u.uR, p.R * d);
    gl.uniform1f(u.uKill, p.kill);
    gl.uniform1f(u.uOpen, p.open);
    gl.uniform1f(u.uLid, p.lid);
    gl.uniform1f(u.uRot, p.rot);
    gl.uniform1f(u.uApRot, p.apRot);
    gl.uniform1f(u.uPulse, p.pulse);
    gl.uniform1f(u.uListen, p.listen);
    gl.uniform1f(u.uTrance, p.trance);
    gl.uniform1f(u.uIgnite, p.ignite);
    gl.uniform1f(u.uVeins, p.veins);
    gl.uniform1f(u.uHover, p.hover);
    gl.uniform1f(u.uMorph, p.morph || 0);
    gl.uniform1f(u.uBlur, p.blur || 0);
    gl.drawArrays(gl.TRIANGLES, 0, 6);
  };

  G.clear = function () {
    if (G.ok) G.gl.clear(G.gl.COLOR_BUFFER_BIT);
  };
})();
