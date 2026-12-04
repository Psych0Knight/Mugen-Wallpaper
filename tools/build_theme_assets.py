r"""
build_theme_assets.py — Kill Mode Desktop: makes the cursor set and the sounds
==============================================================================

WHAT THIS FILE DOES (plain language)
    Draws the red/black mouse cursors and synthesises the sci-fi UI sounds
    from scratch - no downloads, no copyrighted files. Output:
        theme\cursors\*.cur          Windows cursors (32, 48 and 64 px in each file)
        theme\sounds\windows\*.wav   Windows system sounds (beep, error, device...)
        theme\sounds\gx\*.wav        Opera GX browser + keyboard sounds
    The finished files are already in the theme pack - you only need this if
    you want to tweak a cursor shape or a sound and rebuild them.

RUN
    runtime\python\python.exe tools\build_theme_assets.py

NEEDS
    Pillow (already in requirements.txt). Sounds use only the standard library.

VERSION HISTORY
    v1.0  2026-12-01  Initial build.
"""

from __future__ import annotations

import math
import random
import struct
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
CURSOR_DIR = ROOT / "theme" / "cursors"
SOUND_DIR = ROOT / "theme" / "sounds"

RED = (163, 0, 0, 255)       # v2.1 blood red (was 204,17,17)
EMBER = (192, 0, 0, 255)     # v2.1 (was 255,34,34)
VOID = (8, 8, 8, 255)
BONE = (232, 216, 208, 255)
SIZES = (32, 48, 64)
SS = 8  # supersampling factor for smooth edges


# ══════════════════════════════════════════════════════════════════════════════
# CURSOR FILE WRITER
# ══════════════════════════════════════════════════════════════════════════════
def _dib(img: Image.Image) -> bytes:
    """32-bit BGRA bitmap + 1-bit AND mask, the classic cursor image format."""
    w, h = img.size
    px = img.load()
    header = struct.pack("<IiiHHIIiiII", 40, w, h * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    rows = bytearray()
    for y in range(h - 1, -1, -1):  # bottom-up
        for x in range(w):
            r, g, b, a = px[x, y]
            rows += bytes((b, g, r, a))
    stride = ((w + 31) // 32) * 4
    mask = bytearray()
    for y in range(h - 1, -1, -1):
        row = bytearray(stride)
        for x in range(w):
            if px[x, y][3] == 0:
                row[x // 8] |= 0x80 >> (x % 8)
        mask += row
    return header + bytes(rows) + bytes(mask)


def cur_bytes(images: list[tuple[Image.Image, tuple[int, int]]]) -> bytes:
    """images: [(RGBA image, (hotspot_x, hotspot_y)), ...] -> .cur file bytes."""
    datas = [_dib(img) for img, _ in images]
    out = bytearray(struct.pack("<HHH", 0, 2, len(images)))
    offset = 6 + 16 * len(images)
    for (img, (hx, hy)), data in zip(images, datas):
        w, h = img.size
        out += struct.pack("<BBBBHHII", w % 256, h % 256, 0, 0, hx, hy, len(data), offset)
        offset += len(data)
    for d in datas:
        out += d
    return bytes(out)


def write_cur(path: Path, images: list[tuple[Image.Image, tuple[int, int]]]) -> None:
    path.write_bytes(cur_bytes(images))


def write_ani(path: Path, frames: list[list[tuple[Image.Image, tuple[int, int]]]], jiffies: int) -> None:
    """
    SPEC: animated cursor (.ani = RIFF 'ACON').
    - frames: one list of (image, hotspot) per frame (all sizes in each frame).
    - jiffies: time per frame in 1/60 s.
    - Layout: 'anih' header (36 bytes, flag AF_ICON = frames are .cur data),
      'rate' omitted (same speed every frame), LIST 'fram' of 'icon' chunks.
    """
    def chunk(tag: bytes, data: bytes) -> bytes:
        pad = b"\0" if len(data) % 2 else b""
        return tag + struct.pack("<I", len(data)) + data + pad

    n = len(frames)
    anih = struct.pack("<9I", 36, n, n, 0, 0, 0, 0, jiffies, 0x1)
    icons = b"".join(chunk(b"icon", cur_bytes(f)) for f in frames)
    fram = b"LIST" + struct.pack("<I", 4 + len(icons)) + b"fram" + icons
    body = b"ACON" + chunk(b"anih", anih) + fram
    path.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)


# ══════════════════════════════════════════════════════════════════════════════
# CURSOR DRAWING (designed on a 32-unit grid, drawn 8x larger, then shrunk)
# ══════════════════════════════════════════════════════════════════════════════
class Pen:
    def __init__(self, size: int) -> None:
        self.size = size
        self.k = size * SS / 32.0
        self.img = Image.new("RGBA", (size * SS, size * SS), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img)

    def p(self, pts):
        return [(x * self.k, y * self.k) for x, y in pts]

    def poly(self, pts, fill=VOID, outline=RED, width=1.3):
        pts = self.p(pts)
        self.d.polygon(pts, fill=fill)
        self.d.line(pts + [pts[0]], fill=outline, width=max(1, int(width * self.k)), joint="curve")

    def line(self, pts, color=RED, width=1.5):
        self.d.line(self.p(pts), fill=color, width=max(1, int(width * self.k)), joint="curve")

    def circle(self, cx, cy, r, fill=None, outline=RED, width=1.5):
        k = self.k
        self.d.ellipse((cx * k - r * k, cy * k - r * k, cx * k + r * k, cy * k + r * k),
                       fill=fill, outline=outline, width=max(1, int(width * k)))

    def arc(self, cx, cy, r, a0, a1, color=RED, width=2.0):
        k = self.k
        self.d.arc((cx * k - r * k, cy * k - r * k, cx * k + r * k, cy * k + r * k), a0, a1,
                   fill=color, width=max(1, int(width * k)))

    def done(self, glow: bool = True) -> Image.Image:
        img = self.img.resize((self.size, self.size), Image.LANCZOS)
        if not glow:
            return img
        # Soft red glow under the shape so it stays visible on black.
        alpha = img.split()[3].filter(ImageFilter.GaussianBlur(self.size / 22))
        glow_layer = Image.new("RGBA", img.size, (255, 34, 34, 0))
        glow_layer.putalpha(alpha.point(lambda a: int(a * 0.45)))
        base = Image.alpha_composite(glow_layer, img)
        return base


ARROW = [(2, 2), (2, 24), (8, 18.5), (12, 27.5), (15.5, 26), (11.6, 17.2), (19.5, 17.2)]


def draw_arrow(pen: Pen, accent: bool = True) -> None:
    pen.poly(ARROW, fill=VOID, outline=RED, width=1.4)
    if accent:
        pen.line([(4.2, 6.5), (4.2, 18.5)], color=(115, 15, 15, 255), width=1.0)
        pen.circle(2.6, 2.6, 0.9, fill=EMBER, outline=EMBER, width=0.5)


def cur_arrow(size):
    p = Pen(size); draw_arrow(p); return p.done(), (2, 2)


def cur_link(size):
    p = Pen(size); draw_arrow(p)
    p.poly([(23, 17), (29, 23), (23, 29), (17, 23)], fill=(30, 30, 30, 255), outline=EMBER, width=1.2)
    p.circle(23, 23, 1.3, fill=EMBER, outline=EMBER, width=0.5)
    return p.done(), (2, 2)


def cur_ibeam(size):
    p = Pen(size)
    p.line([(16, 5), (16, 27)], color=EMBER, width=1.6)
    p.line([(12, 4.5), (15, 5.5), (17, 5.5), (20, 4.5)], color=RED, width=1.4)
    p.line([(12, 27.5), (15, 26.5), (17, 26.5), (20, 27.5)], color=RED, width=1.4)
    return p.done(), (16, 16)


def cur_cross(size):
    p = Pen(size)
    for seg in ([(16, 2), (16, 12)], [(16, 20), (16, 30)], [(2, 16), (12, 16)], [(20, 16), (30, 16)]):
        p.line(seg, color=EMBER, width=1.4)
    p.circle(16, 16, 6.5, outline=RED, width=1.0)
    p.circle(16, 16, 1.2, fill=EMBER, outline=EMBER, width=0.5)
    return p.done(), (16, 16)


def cur_busy(size, spin: float = 0.0):
    """Busy: the eye's ring with three inner blades. spin = blade rotation in degrees."""
    p = Pen(size)
    p.circle(16, 16, 12, outline=(106, 32, 32, 255), width=1.0)
    for a in (0, 120, 240):
        p.arc(16, 16, 10, a + spin, a + spin + 70, color=EMBER, width=2.6)
    p.circle(16, 16, 3, fill=VOID, outline=RED, width=1.2)
    return p.done(), (16, 16)


def cur_working(size, spin: float = 0.0):
    """Working in background: arrow + the three small spinning blades."""
    p = Pen(size); draw_arrow(p)
    for a in (0, 120, 240):
        p.arc(24, 24, 5.5, a + spin, a + spin + 70, color=EMBER, width=2.0)
    return p.done(), (2, 2)


def cur_no(size):
    p = Pen(size)
    p.circle(16, 16, 11, fill=(20, 0, 0, 220), outline=EMBER, width=2.4)
    p.line([(8.5, 23.5), (23.5, 8.5)], color=EMBER, width=2.4)
    return p.done(), (16, 16)


def cur_help(size):
    p = Pen(size); draw_arrow(p)
    p.arc(24, 18, 4, 180, 400, color=EMBER, width=1.8)
    p.line([(24.5, 22), (24, 25)], color=EMBER, width=1.8)
    p.circle(24, 28.5, 1.1, fill=EMBER, outline=EMBER, width=0.5)
    return p.done(), (2, 2)


def _double(p: Pen, a, b, head=4.5):
    """Double-headed arrow from a to b with a dark core and red outline."""
    (x0, y0), (x1, y1) = a, b
    dx, dy = x1 - x0, y1 - y0
    L = math.hypot(dx, dy)
    ux, uy = dx / L, dy / L
    nx, ny = -uy, ux
    w, hw = 1.6, head
    def tri(tx, ty, sx):
        bx, by = tx - ux * sx * head * 1.4, ty - uy * sx * head * 1.4
        return [(tx, ty), (bx + nx * hw, by + ny * hw), (bx - nx * hw, by - ny * hw)]
    shaft = [(x0 + ux * head + nx * w, y0 + uy * head + ny * w), (x1 - ux * head + nx * w, y1 - uy * head + ny * w),
             (x1 - ux * head - nx * w, y1 - uy * head - ny * w), (x0 + ux * head - nx * w, y0 + uy * head - ny * w)]
    p.poly(shaft, fill=VOID, outline=RED, width=1.0)
    p.poly(tri(x1, y1, 1), fill=VOID, outline=EMBER, width=1.2)
    p.poly(tri(x0, y0, -1), fill=VOID, outline=EMBER, width=1.2)


def cur_ns(size):
    p = Pen(size); _double(p, (16, 3), (16, 29)); return p.done(), (16, 16)


def cur_we(size):
    p = Pen(size); _double(p, (3, 16), (29, 16)); return p.done(), (16, 16)


def cur_nwse(size):
    p = Pen(size); _double(p, (5, 5), (27, 27)); return p.done(), (16, 16)


def cur_nesw(size):
    p = Pen(size); _double(p, (27, 5), (5, 27)); return p.done(), (16, 16)


def cur_move(size):
    p = Pen(size); _double(p, (16, 3), (16, 29), head=4); _double(p, (3, 16), (29, 16), head=4)
    p.circle(16, 16, 2, fill=EMBER, outline=EMBER, width=0.5)
    return p.done(), (16, 16)


def cur_up(size):
    p = Pen(size)
    p.poly([(16, 2), (24, 12), (19, 12), (19, 29), (13, 29), (13, 12), (8, 12)], fill=VOID, outline=RED, width=1.3)
    p.circle(16, 4.5, 1.0, fill=EMBER, outline=EMBER, width=0.5)
    return p.done(), (16, 2)


def cur_pen(size):
    p = Pen(size)
    p.poly([(3, 29), (5, 22), (23, 4), (28, 9), (10, 27)], fill=VOID, outline=RED, width=1.2)
    p.line([(3, 29), (6.5, 25.5)], color=EMBER, width=1.6)
    return p.done(), (3, 29)


# Windows cursor role -> (file name, drawing function)
CURSORS = {
    "Arrow": ("km_arrow.cur", cur_arrow),
    "Hand": ("km_link.cur", cur_link),
    "IBeam": ("km_text.cur", cur_ibeam),
    "Crosshair": ("km_precision.cur", cur_cross),
    "Wait": ("km_busy.cur", cur_busy),
    "AppStarting": ("km_working.cur", cur_working),
    "No": ("km_unavailable.cur", cur_no),
    "Help": ("km_help.cur", cur_help),
    "SizeNS": ("km_size_ns.cur", cur_ns),
    "SizeWE": ("km_size_we.cur", cur_we),
    "SizeNWSE": ("km_size_nwse.cur", cur_nwse),
    "SizeNESW": ("km_size_nesw.cur", cur_nesw),
    "SizeAll": ("km_move.cur", cur_move),
    "UpArrow": ("km_alternate.cur", cur_up),
    "NWPen": ("km_handwriting.cur", cur_pen),
    "Pin": ("km_location.cur", cur_link),
    "Person": ("km_person.cur", cur_link),
}


# v2.7: animated versions (feedback: "make it go in circles, just the three inner
# lines"). The blades turn; everything else stays still. The pattern repeats
# every 120 degrees, so 12 frames x 50 ms = one full blade cycle in 0.6 s.
ANIMATED = {
    "Wait": ("km_busy.ani", cur_busy),
    "AppStarting": ("km_working.ani", cur_working),
}
ANI_FRAMES = 12
ANI_JIFFIES = 3   # 3/60 s = 50 ms per frame


def build_cursors() -> None:
    CURSOR_DIR.mkdir(parents=True, exist_ok=True)
    for role, (fname, fn) in ANIMATED.items():
        frames = []
        for i in range(ANI_FRAMES):
            spin = 120.0 * i / ANI_FRAMES
            imgs = []
            for s in SIZES:
                img, (hx, hy) = fn(s, spin)
                scale = s / 32.0
                imgs.append((img, (int(round(hx * scale)), int(round(hy * scale)))))
            frames.append(imgs)
        write_ani(CURSOR_DIR / fname, frames, ANI_JIFFIES)
    for role, (fname, fn) in CURSORS.items():
        imgs = []
        for s in SIZES:
            img, (hx, hy) = fn(s)
            scale = s / 32.0
            imgs.append((img, (int(round(hx * scale)), int(round(hy * scale)))))
        write_cur(CURSOR_DIR / fname, imgs)
    # Preview sheet (for checking by eye)
    sheet = Image.new("RGBA", (len(CURSORS) * 72, 80), VOID)
    for i, (role, (fname, fn)) in enumerate(CURSORS.items()):
        img, _ = fn(64)
        sheet.alpha_composite(img, (i * 72 + 4, 8))
    sheet.save(CURSOR_DIR / "_preview.png")
    print(f"Cursors: {len(CURSORS)} files in {CURSOR_DIR}")


# ══════════════════════════════════════════════════════════════════════════════
# SOUND SYNTHESIS (standard library only)
# ══════════════════════════════════════════════════════════════════════════════
RATE = 44100


def _env(i: int, n: int, attack: float, release: float) -> float:
    t = i / RATE
    dur = n / RATE
    a = min(1.0, t / attack) if attack > 0 else 1.0
    r = min(1.0, (dur - t) / release) if release > 0 else 1.0
    return max(0.0, a * r)


def tone(f0: float, f1: float, dur: float, vol: float = 0.5, shape: str = "sine",
         attack: float = 0.004, release: float = 0.05, vibrato: float = 0.0) -> list[float]:
    n = int(dur * RATE)
    out = []
    phase = 0.0
    for i in range(n):
        t = i / max(1, n - 1)
        f = f0 * (f1 / f0) ** t if f0 > 0 and f1 > 0 else f0
        if vibrato:
            f *= 1 + vibrato * math.sin(2 * math.pi * 7 * i / RATE)
        phase += 2 * math.pi * f / RATE
        if shape == "sine":
            v = math.sin(phase)
        elif shape == "soft-square":
            v = math.tanh(3.0 * math.sin(phase)) * 0.8
        elif shape == "tri":
            v = 2 / math.pi * math.asin(math.sin(phase))
        else:
            v = math.sin(phase)
        out.append(v * vol * _env(i, n, attack, release))
    return out


def noise(dur: float, vol: float = 0.3, attack: float = 0.001, release: float = 0.03, lp: float = 0.3) -> list[float]:
    n = int(dur * RATE)
    rnd = random.Random(7)
    out, y = [], 0.0
    for i in range(n):
        y += lp * (rnd.uniform(-1, 1) - y)  # one-pole low-pass
        out.append(y * vol * _env(i, n, attack, release))
    return out


def silence(dur: float) -> list[float]:
    return [0.0] * int(dur * RATE)


def mix(*parts: tuple[float, list[float]]) -> list[float]:
    """mix((start_seconds, samples), ...)"""
    end = max(int(s * RATE) + len(x) for s, x in parts)
    out = [0.0] * end
    for s, x in parts:
        o = int(s * RATE)
        for i, v in enumerate(x):
            out[o + i] += v
    return out


def echo(x: list[float], delay: float = 0.11, fb: float = 0.35, taps: int = 4) -> list[float]:
    d = int(delay * RATE)
    out = x + [0.0] * d * taps
    for t in range(1, taps + 1):
        g = fb ** t
        for i, v in enumerate(x):
            out[i + d * t] += v * g
    return out


def lowpass(x: list[float], a: float) -> list[float]:
    y, out = 0.0, []
    for v in x:
        y += a * (v - y)
        out.append(y)
    return out


# v2.3 volume trims (feedback: Windows sounds "a little quieter", Opera GX "half or 2/3 of
# its current volume"). Windows -7 dB, Opera GX -5 dB. Change these and rerun to adjust.
WINDOWS_GAIN = 0.45
GX_GAIN = 0.56
GX_KEY_GAIN = 0.5      # v2.4: the GX typing sounds get an extra halving on top of GX_GAIN

# Windows keeps its system sounds open, so a new version can't overwrite the old file
# ("user-mapped section open"). When the Windows sounds change, bump this tag: the files are
# written as km_<name>_<tag>.wav and setup\3_apply_theme picks the highest-named version.
WINDOWS_SOUND_SET = ""


def write_wav(path: Path, x: list[float], peak: float = 0.7) -> None:
    m = max(1e-9, max(abs(v) for v in x))
    group = path.parent.name
    trim = WINDOWS_GAIN if group == "windows" else GX_GAIN if group == "gx" else 1.0
    if group == "gx" and path.name.startswith("key_"):
        trim *= GX_KEY_GAIN
    if group == "windows" and WINDOWS_SOUND_SET:
        path = path.with_name(f"{path.stem}_{WINDOWS_SOUND_SET}{path.suffix}")
    g = peak * trim / m
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, v * g)) * 32767)) for v in x))


def build_sounds() -> None:
    W = SOUND_DIR / "windows"
    G = SOUND_DIR / "gx"
    # ── Windows system sounds ──
    write_wav(W / "km_default.wav", echo(mix((0, tone(880, 620, 0.09, 0.6, "tri")),
                                             (0.07, tone(620, 610, 0.12, 0.45, "tri"))), 0.09, 0.3, 3), 0.55)
    write_wav(W / "km_notify.wav", echo(mix((0, tone(660, 660, 0.07, 0.5)), (0.08, tone(880, 880, 0.07, 0.5)),
                                            (0.16, tone(1320, 1300, 0.16, 0.45))), 0.12, 0.35, 4), 0.5)
    write_wav(W / "km_asterisk.wav", echo(mix((0, tone(990, 1320, 0.12, 0.5)), (0.1, tone(1320, 1310, 0.18, 0.35))), 0.1, 0.3, 3), 0.5)
    write_wav(W / "km_exclamation.wav", mix((0, tone(220, 210, 0.12, 0.7, "soft-square", release=0.04)),
                                            (0.17, tone(220, 205, 0.16, 0.7, "soft-square", release=0.08)),
                                            (0, noise(0.05, 0.25))), 0.7)
    write_wav(W / "km_critical.wav", lowpass(mix((0, tone(420, 70, 0.55, 0.8, "soft-square", release=0.2)),
                                                 (0, noise(0.35, 0.4, release=0.25, lp=0.15))), 0.35), 0.75)
    write_wav(W / "km_device_in.wav", echo(mix((0, tone(300, 1200, 0.16, 0.5, "tri")), (0.15, tone(1200, 1190, 0.08, 0.35))), 0.08, 0.3, 3), 0.5)
    write_wav(W / "km_device_out.wav", echo(mix((0, tone(1200, 300, 0.18, 0.5, "tri")),), 0.08, 0.3, 3), 0.5)
    write_wav(W / "km_device_fail.wav", mix((0, tone(300, 120, 0.25, 0.6, "soft-square")), (0.27, tone(120, 110, 0.12, 0.5, "soft-square"))), 0.6)
    write_wav(W / "km_uac.wav", echo(mix((0, tone(160, 160, 0.22, 0.7, "soft-square", vibrato=0.02)),
                                         (0.3, tone(190, 190, 0.3, 0.6, "soft-square", vibrato=0.02))), 0.14, 0.3, 3), 0.65)
    write_wav(W / "km_reminder.wav", echo(mix((0, tone(1046, 1046, 0.09, 0.45)), (0.12, tone(1046, 1046, 0.09, 0.45)),
                                              (0.24, tone(784, 780, 0.2, 0.4))), 0.12, 0.3, 3), 0.5)
    # ── Opera GX browser sounds (v2.1: quiet, low, muffled) ──
    # Feedback: v1 was far too loud and too bright. These sit about 15 dB lower (peaks around
    # -22 dBFS, keys around -26 dBFS), are pitched low and run through a low-pass, so they
    # read as soft "thocks" under music instead of beeps. No hover sound at all.
    def soft(x: list[float], a: float = 0.18) -> list[float]:
        return lowpass(lowpass(x, a), a)
    for old in G.glob("*.wav"):
        old.unlink()
    write_wav(G / "click.wav", soft(mix((0, noise(0.01, 0.5, lp=0.3)), (0, tone(520, 420, 0.03, 0.4, "tri", release=0.02)))), 0.08)
    write_wav(G / "important_click.wav", soft(mix((0, noise(0.012, 0.4, lp=0.25)), (0, tone(300, 180, 0.08, 0.5, "tri", release=0.05)))), 0.1)
    write_wav(G / "tab_insert.wav", soft(tone(200, 380, 0.08, 0.5, release=0.04)), 0.09)
    write_wav(G / "tab_close.wav", soft(tone(380, 170, 0.09, 0.5, release=0.05)), 0.09)
    write_wav(G / "tab_slash.wav", soft(noise(0.1, 0.5, attack=0.02, release=0.06, lp=0.2), 0.12), 0.08)
    write_wav(G / "switch_on.wav", soft(mix((0, tone(330, 440, 0.05, 0.5, release=0.03)), (0.05, tone(440, 440, 0.04, 0.3, release=0.03)))), 0.08)
    write_wav(G / "switch_off.wav", soft(tone(440, 260, 0.07, 0.5, release=0.04)), 0.08)
    write_wav(G / "toggle.wav", soft(mix((0, noise(0.008, 0.4, lp=0.3)), (0, tone(480, 440, 0.025, 0.3, "tri", release=0.015)))), 0.07)
    write_wav(G / "level_up.wav", soft(echo(mix((0, tone(196, 196, 0.1, 0.4, release=0.05)), (0.1, tone(262, 262, 0.1, 0.4, release=0.05)),
                                                (0.2, tone(392, 390, 0.26, 0.4, release=0.15))), 0.12, 0.25, 3)), 0.1)
    for i, (lp, f) in enumerate(((0.22, 340), (0.2, 320), (0.24, 360)), start=1):
        write_wav(G / f"key_{i}.wav", soft(mix((0, noise(0.012, 0.6, lp=lp)), (0, tone(f, f * 0.9, 0.015, 0.25, release=0.01)))), 0.05)
    write_wav(G / "key_enter.wav", soft(mix((0, noise(0.018, 0.6, lp=0.2)), (0, tone(240, 200, 0.04, 0.35, "tri", release=0.03)))), 0.06)
    write_wav(G / "key_space.wav", soft(mix((0, noise(0.02, 0.6, lp=0.15)), (0, tone(200, 180, 0.03, 0.3, release=0.02)))), 0.055)
    write_wav(G / "key_backspace.wav", soft(mix((0, noise(0.014, 0.6, lp=0.22)), (0, tone(360, 260, 0.03, 0.25, release=0.02)))), 0.05)
    # Copy straight into the GX mod so the mod folder is always in step with the generator.
    mod = Path(__file__).resolve().parent.parent / "theme" / "operagx" / "KillModeGX"
    if mod.exists():
        for sub in ("sound", "keyboard"):
            for old in (mod / sub).glob("*.wav"):
                old.unlink()
        for f in G.glob("*.wav"):
            dest = mod / ("keyboard" if f.name.startswith("key_") else "sound") / f.name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(f.read_bytes())
    print(f"Sounds: {len(list(W.glob('*.wav')))} Windows + {len(list(G.glob('*.wav')))} Opera GX in {SOUND_DIR}")


if __name__ == "__main__":
    build_cursors()
    build_sounds()
