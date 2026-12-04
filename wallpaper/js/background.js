/* ============================================================================
 * background.js — Kill Mode Desktop: ink smoke, rain, dawn glow (WebGL)
 * ----------------------------------------------------------------------------
 * One full-screen shader draws the whole background:
 *   - drifting red ink / smoke (layered noise, gently swirled)
 *   - fine rain streaks catching red light (toggle: "Rain on glass")
 *   - the real-dawn glow rising from the bottom edge at sunrise
 *   - a faint perspective grid on the side screen
 *   - vignette + film grain
 * It renders at 60 % resolution (smoke is soft anyway) and is stretched to
 * fill the screen - a big saving on the GPU for no visible loss.
 * If WebGL isn't available, a plain CSS gradient is used instead.
 * v1.0 2026-12-01
 * v1.8 2026-12-01  FIX: smoke runs on its own clock (uPhase) - no more
 *                  "spastic clouds" after long uptime when the speed changes.
 * ==========================================================================*/
(function () {
  "use strict";
  const KM = window.KM;

  const VERT = `
attribute vec2 aPos;
varying vec2 vUv;
void main() {
  vUv = aPos * 0.5 + 0.5;
  gl_Position = vec4(aPos, 0.0, 1.0);
}`;

  const FRAG = `
precision highp float;
varying vec2 vUv;
uniform vec2  uRes;
uniform float uTime;      // seconds, wrapped (rain + grain only)
uniform float uPhase;     // smoke clock - advanced on the CPU at the current speed
uniform float uKill;      // 0 passive .. 1 kill (animated)
uniform float uDawn;      // 0..1 sunrise glow
uniform float uRain;      // 0..1
uniform float uGrid;      // 0..1 side-screen grid
uniform float uTrance;    // 0..1 idle trance
uniform float uIntensity; // 0..1
uniform float uAudio;     // 0..1 loudness
uniform float uSide;      // 0 main, 1 side
uniform vec2  uFocus;     // where the smoke gathers (eye centre on main)

// Grid line width helper (WebGL1 has no fwidth without an extension):
// how much the grid coordinate changes per screen pixel, times 1.6.
vec2 fwidthSafe(vec2 g) { return vec2(14.0 / uRes.y * 1.6); }
float hash(vec2 p) { p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  vec2 u = f * f * (3.0 - 2.0 * f);
  return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), u.x),
             mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), u.x), u.y);
}
float fbm(vec2 p) {
  float v = 0.0, a = 0.5;
  mat2 rot = mat2(0.8, -0.6, 0.6, 0.8);
  for (int i = 0; i < 5; i++) { v += a * noise(p); p = rot * p * 2.03 + 11.7; a *= 0.5; }
  return v;
}

void main() {
  vec2 uv = vUv;
  float aspect = uRes.x / uRes.y;
  vec2 p = vec2(uv.x * aspect, uv.y);
  // Turn the noise grid off-axis so no straight vertical/horizontal
  // seams can show up in the smoke.
  p = mat2(0.866, -0.5, 0.5, 0.866) * p + vec2(3.1, 1.7);

  // The smoke's own clock (v1.8 fix): it advances at the current speed each
  // frame, so speeding up / slowing down never makes the smoke jump. (It used
  // to be time x speed: after hours of uptime a tiny speed change - leaving the
  // idle trance, switching modes - sent the clouds flying for seconds.)
  float t = uPhase;

  // Domain-warped smoke: noise feeding noise gives the curling ink look.
  vec2 q = vec2(fbm(p * 1.6 + vec2(0.0, t)), fbm(p * 1.6 + vec2(5.2, -t * 0.7)));
  vec2 r = vec2(fbm(p * 2.2 + 3.0 * q + vec2(1.7, 9.2) + t * 0.6),
                fbm(p * 2.2 + 3.0 * q + vec2(8.3, 2.8) - t * 0.4));
  float smoke = fbm(p * 1.4 + 2.5 * r);

  // Smoke thickens toward the focus point (the eye) on the main screen.
  vec2 fp = mat2(0.866, -0.5, 0.5, 0.866) * vec2(uFocus.x * aspect, uFocus.y) + vec2(3.1, 1.7);
  float focus = 1.0 - smoothstep(0.0, 0.85, length(p - fp));
  float density = smoothstep(0.35, 0.95, smoke) * (0.6 + 0.45 * focus * (1.0 - 0.45 * uSide));
  density *= 0.75 + 0.35 * uKill + 0.5 * uTrance + 0.25 * uAudio * uKill;

  vec3 base   = vec3(0.031, 0.0, 0.0);              // #080000
  vec3 ink    = vec3(0.22, 0.012, 0.012);
  vec3 ember  = vec3(0.80, 0.067, 0.067);           // #cc1111
  vec3 col = base + ink * density;
  // Bright ridges where the smoke folds - only really visible in Kill Mode.
  float ridge = smoothstep(0.62, 0.78, smoke) * smoothstep(0.92, 0.70, smoke);
  col += ember * ridge * (0.05 + 0.18 * uKill + 0.1 * uTrance) * (0.6 + 0.4 * uIntensity);

  // Side-screen grid (faint, perspective toward the bottom).
  if (uGrid > 0.001) {
    vec2 g = vec2(uv.x * aspect * 14.0, uv.y * 14.0);
    vec2 gl = abs(fract(g - 0.5) - 0.5) / fwidthSafe(g);
    float line = 1.0 - min(min(gl.x, gl.y), 1.0);
    col += vec3(0.42, 0.13, 0.13) * line * 0.11 * uGrid * (0.4 + 0.6 * (1.0 - uv.y));
  }

  // Rain: thin falling streaks in many columns, each column its own speed.
  if (uRain > 0.001) {
    float cols = 220.0;
    float cx = floor(uv.x * cols);
    float h = hash(vec2(cx, 7.0));
    float spd = 0.35 + h * 0.6;
    float y = fract(uv.y * (1.2 + h) + uTime * spd + h * 10.0);
    float streak = smoothstep(0.0, 0.02, y) * smoothstep(0.12, 0.02, y);
    float xin = abs(fract(uv.x * cols) - 0.5);
    streak *= smoothstep(0.18, 0.0, xin) * step(0.55, h);
    float rainAmt = uRain * (0.5 + 0.5 * uTrance);
    col += vec3(0.55, 0.07, 0.07) * streak * 0.22 * rainAmt;
  }

  // Real dawn: a low red-orange glow along the bottom edge.
  float dawn = uDawn * pow(1.0 - uv.y, 2.6);
  col += vec3(0.85, 0.22, 0.05) * dawn * 0.55;
  col += vec3(0.5, 0.05, 0.02) * uDawn * 0.04;

  // Vignette + grain.
  vec2 vc = uv - 0.5;
  col *= 1.0 - dot(vc, vc) * (1.15 + 0.4 * uTrance);
  float grain = hash(uv * uRes + fract(uTime * 7.0) * 100.0) - 0.5;
  col += grain * (0.012 + 0.02 * uIntensity);

  gl_FragColor = vec4(max(col, 0.0), 1.0);
}`;

  const BG = (KM.background = {
    ok: false,
    scale: 0.6,
    u: {},
    values: { kill: 0, dawn: 0, rain: 1, grid: 0, trance: 0, intensity: 0.6, audio: 0, side: 0, focus: [0.5, 0.5] },
  });

  function compile(gl, type, src) {
    const s = gl.createShader(type);
    gl.shaderSource(s, src);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) {
      console.error("Shader compile error:", gl.getShaderInfoLog(s));
      return null;
    }
    return s;
  }

  BG.init = function (canvas) {
    BG.canvas = canvas;
    let gl = null;
    try {
      gl = canvas.getContext("webgl", { antialias: false, alpha: false, preserveDrawingBuffer: false, powerPreference: "low-power" });
    } catch (e) { gl = null; }
    if (!gl) {
      document.body.classList.add("no-webgl");
      return false;
    }
    const vs = compile(gl, gl.VERTEX_SHADER, VERT);
    const fs = compile(gl, gl.FRAGMENT_SHADER, FRAG);
    if (!vs || !fs) { document.body.classList.add("no-webgl"); return false; }
    const prog = gl.createProgram();
    gl.attachShader(prog, vs);
    gl.attachShader(prog, fs);
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
      console.error("Shader link error:", gl.getProgramInfoLog(prog));
      document.body.classList.add("no-webgl");
      return false;
    }
    gl.useProgram(prog);
    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]), gl.STATIC_DRAW);
    const loc = gl.getAttribLocation(prog, "aPos");
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    for (const n of ["uRes", "uTime", "uPhase", "uKill", "uDawn", "uRain", "uGrid", "uTrance", "uIntensity", "uAudio", "uSide", "uFocus"]) {
      BG.u[n] = gl.getUniformLocation(prog, n);
    }
    BG.gl = gl;
    BG.ok = true;
    BG.resize();
    return true;
  };

  BG.resize = function () {
    if (!BG.ok) return;
    const w = Math.max(2, Math.round(window.innerWidth * BG.scale));
    const h = Math.max(2, Math.round(window.innerHeight * BG.scale));
    BG.canvas.width = w;
    BG.canvas.height = h;
    BG.gl.viewport(0, 0, w, h);
  };

  BG.phase = 0;
  BG.render = function (timeSec, dt) {
    if (!BG.ok) return;
    const gl = BG.gl, u = BG.u, v = BG.values;
    const speed = KM.lerp(0.018, 0.05, v.kill) * (1 + v.trance * 0.8);
    BG.phase = (BG.phase + (dt || 0) * speed) % 5000;   // wraps after ~1-3 days of runtime
    gl.uniform2f(u.uRes, BG.canvas.width, BG.canvas.height);
    gl.uniform1f(u.uTime, timeSec % 600);
    gl.uniform1f(u.uPhase, BG.phase);
    gl.uniform1f(u.uKill, v.kill);
    gl.uniform1f(u.uDawn, v.dawn);
    gl.uniform1f(u.uRain, v.rain);
    gl.uniform1f(u.uGrid, v.grid);
    gl.uniform1f(u.uTrance, v.trance);
    gl.uniform1f(u.uIntensity, v.intensity);
    gl.uniform1f(u.uAudio, v.audio);
    gl.uniform1f(u.uSide, v.side);
    gl.uniform2f(u.uFocus, v.focus[0], v.focus[1]);
    gl.drawArrays(gl.TRIANGLES, 0, 6);
  };
})();
