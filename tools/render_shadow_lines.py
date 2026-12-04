r"""
render_shadow_lines.py — Kill Mode Desktop: records SHADOW's voice lines (one-time build step)
==============================================================================================

WHAT THIS FILE DOES (plain language)
    Speaks every Kill Mode reply line in SHADOW's voice and saves each one as a
    WAV file in theme\voice\<event>\. The helper then just PLAYS those files -
    no speech engine runs while you use the desktop.

    SHADOW's sound is recreated exactly from its locked settings (kept
    here as plain numbers):
        Kokoro voice am_onyx, speed 0.91, 400 ms between sentences,
        pitch -0.5 st, low shelf +4 dB @150 Hz, mid -2 dB @2.5 kHz,
        high shelf -4 dB @8 kHz (Q 0.7), low-pass 5 kHz, reverb 0.05 / room 0.01,
        volume -2.5 dB, sentence-end pitch drop -2 st over 300 ms,
        sentence melody 0.5 st.

WHICH PYTHON RUNS IT
    It needs a separate Python 3.11 (py -3.11) with the Kokoro speech engine
    and pedalboard installed (pip install kokoro pedalboard soundfile). This
    is a ONE-TIME build step - the finished WAVs live in theme\voice\ inside
    your Kill Mode folder, so Kill Mode itself never needs Kokoro afterwards.

    EASIEST: double-click the .bat files in tools\
        AUDITION_VOICES.bat     renders the same 4 lines in 6 deep voices into
                                theme\voice_audition\ and opens it - listen, pick one
        RENDER_VOICE.bat bm_lewis   renders every line in that voice (menace sound)

    By hand:
        py -3.11 D:\KillMode\tools\render_shadow_lines.py [options]
        --voice am_onyx     Kokoro voice (am_* American, bm_* British)
        --preset menace     menace (default, v1.1) or shadow (the original SHADOW)
        --audition          the voice audition described above
        --comms             extra "radio" filter
        --only kill,failed  re-render just those events
        --takes 2           render each line N times (more variety)

    Change a line? Edit LINES below and run it again.

VERSION HISTORY
    v1.0  2026-12-01  Initial build (stage 4).
    v1.1  2026-12-01  Feedback: "robotic, monotone, weird words". Every line is
                      now a full sentence (Kokoro garbles one-word fragments
                      and "..." ), new "menace" sound (slower, lower, more
                      contour, sub-octave growl, grit, dark hall), voice
                      audition + .bat launchers, chosen voice saved to
                      theme\voice\voice.json.
"""

from __future__ import annotations

import argparse
import re
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "theme" / "voice"
SR = 24000  # Kokoro's output rate

# Event key -> lines. Keys must match what the helper asks for (voice.py VoicePlayer).
LINES: dict[str, list[str]] = {
    "kill": ["Kill mode. Engaged.", "The eye is open.", "I see everything now.", "Nothing escapes me tonight."],
    "passive": ["Standing down. For now.", "I will be watching.", "Patience. I am still here."],
    "sleep": ["Going dark.", "Sleep. I never do.", "The eye closes. For now."],
    "browsers": ["Opening your browser.", "The web is yours."],
    "launchers": ["Your games are ready.", "Loading the battlefield."],
    "vpn": ["The tunnel is up. You are hidden.", "Vanishing from their sight."],
    "files": ["Opening your files.", "The archive is open."],
    "comms": ["Comms are open.", "The channel is open. Speak."],
    "design": ["Your workshop is ready.", "Opening Unity."],
    "open": ["As you wish.", "It is done.", "Consider it done."],
    "failed": ["It refused to start.", "That failed.", "Something is blocking it."],
    "unclear": ["Say that again.", "I did not catch that.", "Speak clearly."],
    "choose": ["Choose one.", "Which one do you want?", "Confirm your choice."],
}

# Lines used by --audition (one from each mood).
AUDITION_LINES = ["Kill mode. Engaged.", "I will be watching.", "Your games are ready.", "It refused to start."]
AUDITION_VOICES = ["am_onyx", "am_fenrir", "am_michael", "bm_george", "bm_lewis", "bm_daniel"]

PRESETS: dict[str, dict] = {
    # The locked SHADOW settings (v1.0 sound).
    "shadow": {
        "voice": "am_onyx", "speed": 0.91, "pause_ms": 400,
        "pitch": -0.5, "volume": -2.5, "eq_low": 4.0, "eq_mid": -2.0, "eq_high": -4.0,
        "lowpass": 5000.0, "reverb": 0.05, "room": 0.01,
        "end_drop_st": -2.0, "end_ramp_ms": 300, "intonation_st": 0.5,
        "sub": 0.0, "grit": 0.0, "presence": 0.0, "damping": 0.5,
    },
    # v1.1 villain: slower, lower, more melody, growl underneath, dark hall.
    "menace": {
        "voice": "am_onyx", "speed": 0.84, "pause_ms": 520,
        "pitch": -2.5, "volume": -1.5, "eq_low": 4.5, "eq_mid": -1.0, "eq_high": -4.5,
        "lowpass": 7000.0, "reverb": 0.16, "room": 0.55,
        "end_drop_st": -3.5, "end_ramp_ms": 420, "intonation_st": 1.6,
        "sub": 0.2, "grit": 0.1, "presence": 2.0, "damping": 0.7,
    },
}
SHADOW = dict(PRESETS["menace"])

def tail_bend(audio, drop_st: float, ramp_ms: int):
    """Pitch-bend the last ramp_ms down by drop_st ."""
    import numpy as np

    n = int(SR * ramp_ms / 1000)
    if drop_st == 0 or n < 32 or n >= audio.size:
        return audio
    head, tail = audio[:-n], audio[-n:]
    prog = np.arange(n) / max(1, n - 1)
    mult = np.power(2.0, prog * drop_st / 12.0)
    pos = np.clip(np.cumsum(mult) - mult[0], 0, n - 1)
    lo = np.floor(pos).astype(int)
    hi = np.clip(lo + 1, 0, n - 1)
    fr = (pos - lo).astype(np.float32)
    bent = tail[lo] * (1 - fr) + tail[hi] * fr
    mix = np.linspace(0, 1, n, dtype=np.float32)
    return np.concatenate([head, tail * (1 - mix) + bent * mix]).astype(np.float32)


def contour(audio, range_st: float):
    """Start slightly high, settle lower , same length."""
    import numpy as np

    n = audio.size
    if range_st <= 0.05 or n < int(SR * 0.6):
        return audio
    prog = np.linspace(0, 1, n)
    st = np.where(prog < 0.15, prog / 0.15 * range_st / 2, range_st / 2 - (prog - 0.15) / 0.85 * range_st)
    mult = np.power(2.0, st / 12.0)
    mult *= (n - 1) / max(float(np.sum(mult[1:])), 1e-9)
    pos = np.clip(np.concatenate(([0.0], np.cumsum(mult[1:]))), 0, n - 1)
    lo = np.floor(pos).astype(int)
    hi = np.clip(lo + 1, 0, n - 1)
    fr = (pos - lo).astype(np.float32)
    return (audio[lo] * (1 - fr) + audio[hi] * fr).astype(np.float32)


def make_boards(comms: bool):
    """
    SPEC:
    - Returns (main, sub, grit, space) pedalboards for the current SHADOW preset.
      main  = pitch + EQ on the voice itself
      sub   = the same voice an octave down, low-passed (a growl underneath)
      grit  = a distorted copy, high-passed (a little rasp)
      space = presence, compression, dark hall reverb, volume (+ radio filter)
    """
    from pedalboard import (Compressor, Distortion, Gain, HighShelfFilter, HighpassFilter,  # type: ignore
                            LowpassFilter, LowShelfFilter, PeakFilter, Pedalboard, PitchShift, Reverb)

    s = SHADOW
    main = Pedalboard([
        PitchShift(semitones=s["pitch"]),
        LowpassFilter(cutoff_frequency_hz=s["lowpass"]),
        LowShelfFilter(cutoff_frequency_hz=140.0, gain_db=s["eq_low"], q=0.7),
        PeakFilter(cutoff_frequency_hz=2500.0, gain_db=s["eq_mid"], q=0.7),
        HighShelfFilter(cutoff_frequency_hz=7500.0, gain_db=s["eq_high"], q=0.7),
    ])
    sub = Pedalboard([PitchShift(semitones=s["pitch"] - 12.0), LowpassFilter(cutoff_frequency_hz=900.0)])
    grit = Pedalboard([PitchShift(semitones=s["pitch"]), Distortion(drive_db=16.0),
                       HighpassFilter(cutoff_frequency_hz=250.0), LowpassFilter(cutoff_frequency_hz=5000.0)])
    space = [
        PeakFilter(cutoff_frequency_hz=1800.0, gain_db=s["presence"], q=0.9),
        Compressor(threshold_db=-22.0, ratio=3.0, attack_ms=5.0, release_ms=140.0),
        Reverb(room_size=s["room"], damping=s["damping"], wet_level=s["reverb"], dry_level=1.0, width=0.8),
        Gain(gain_db=s["volume"]),
    ]
    if comms:
        space += [HighpassFilter(cutoff_frequency_hz=280.0), LowpassFilter(cutoff_frequency_hz=3600.0),
                  Distortion(drive_db=6.0), Compressor(threshold_db=-18, ratio=3.0), Gain(gain_db=-3.0)]
    return main, sub, grit, Pedalboard(space)


def render_line(pipe, boards, text: str):
    import numpy as np

    main, sub, grit, space = boards
    s = SHADOW
    sentences = [x for x in re.split(r"(?<=[.!?])\s+", text.strip()) if x]
    parts = []
    for i, sent in enumerate(sentences):
        chunks = [np.asarray(a.cpu().numpy() if hasattr(a, "cpu") else a, dtype=np.float32).reshape(-1)
                  for _, _, a in pipe(sent, voice=s["voice"], speed=s["speed"])]
        if not chunks:
            continue
        audio = np.concatenate(chunks)
        audio = contour(audio, s["intonation_st"])
        audio = tail_bend(audio, s["end_drop_st"], s["end_ramp_ms"])
        voice = main(audio, SR)
        n = voice.shape[-1]
        if s["sub"] > 0:
            voice = voice + sub(audio, SR)[..., :n] * s["sub"]
        if s["grit"] > 0:
            voice = voice + grit(audio, SR)[..., :n] * s["grit"]
        parts.append(voice.reshape(-1))
        if i < len(sentences) - 1:
            parts.append(np.zeros(int(SR * s["pause_ms"] / 1000), dtype=np.float32))
    if not parts:
        return None
    out = np.concatenate(parts)
    pad = np.zeros(int(SR * 0.05), dtype=np.float32)
    tail = np.zeros(int(SR * 0.6), dtype=np.float32)        # room for the hall to ring out
    out = space(np.concatenate([pad, out, tail]), SR).reshape(-1)
    peak = float(np.max(np.abs(out))) or 1.0
    out = out * (0.95 / peak)                                # consistent loudness
    return out


def write_wav(path: Path, audio) -> None:
    import numpy as np

    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


_PIPES: dict = {}


def get_pipe(voice: str):
    """Kokoro pipeline for the voice's accent (a = American, b = British), cached."""
    from kokoro import KPipeline  # type: ignore

    lang = "b" if voice.startswith("b") else "a"
    if lang not in _PIPES:
        try:
            _PIPES[lang] = KPipeline(lang_code=lang, repo_id="hexgrad/Kokoro-82M", device="cpu")
        except TypeError:
            _PIPES[lang] = KPipeline(lang_code=lang)
    return _PIPES[lang]


def audition(boards_comms: bool) -> int:
    out = ROOT / "theme" / "voice_audition"
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.wav"):
        old.unlink()
    for v in AUDITION_VOICES:
        SHADOW["voice"] = v
        try:
            pipe = get_pipe(v)
        except Exception as exc:
            print(f"  ! {v}: {exc}")
            continue
        boards = make_boards(boards_comms)
        for n, text in enumerate(AUDITION_LINES, 1):
            audio = render_line(pipe, boards, text)
            if audio is not None:
                write_wav(out / f"{v}_{n}.wav", audio)
        print(f"  {v}: done")
    (out / "README.txt").write_text(
        "Each voice says the same 4 lines with the 'menace' sound.\r\n"
        "Pick the one you like, then run:  tools\\RENDER_VOICE.bat <voice>   (e.g. RENDER_VOICE.bat bm_lewis)\r\n",
        encoding="utf-8")
    print(f"Audition ready in {out}")
    try:
        import os
        os.startfile(str(out))  # type: ignore[attr-defined]
    except Exception:
        pass
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Render SHADOW's Kill Mode lines")
    ap.add_argument("--voice", default="", help="Kokoro voice, e.g. am_onyx, am_fenrir, bm_lewis")
    ap.add_argument("--preset", default="menace", choices=sorted(PRESETS), help="sound preset")
    ap.add_argument("--audition", action="store_true", help="render 4 lines in 6 voices to compare")
    ap.add_argument("--comms", action="store_true", help="add the radio/comms filter")
    ap.add_argument("--only", default="", help="comma list of events to render (default all)")
    ap.add_argument("--takes", type=int, default=1, help="renders per line (variety)")
    args = ap.parse_args()

    try:
        import kokoro  # type: ignore  # noqa: F401
        import pedalboard  # type: ignore  # noqa: F401
    except Exception as exc:
        print(f"This needs Kokoro + pedalboard (a Python 3.11 with Kokoro + pedalboard has both): {exc}")
        print(r"Run it as:  py -3.11 D:\KillMode\tools\render_shadow_lines.py")
        return 1

    SHADOW.clear()
    SHADOW.update(PRESETS[args.preset])
    if args.audition:
        return audition(args.comms)
    if args.voice:
        SHADOW["voice"] = args.voice.strip()

    pipe = get_pipe(SHADOW["voice"])
    boards = make_boards(args.comms)
    only = {x.strip() for x in args.only.split(",") if x.strip()}
    total = 0
    for key, lines in LINES.items():
        if only and key not in only:
            continue
        folder = OUT_DIR / key
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("*.wav"):
            old.unlink()
        n = 0
        for text in lines:
            for take in range(max(1, args.takes)):
                audio = render_line(pipe, boards, text)
                if audio is None:
                    print(f"  ! nothing rendered for {key}: {text!r}")
                    continue
                n += 1
                write_wav(folder / f"{n:02d}.wav", audio)
        total += n
        print(f"  {key:10s} {n} file(s)")
    import json
    (OUT_DIR / "voice.json").write_text(json.dumps({"voice": SHADOW["voice"], "preset": args.preset,
                                                    "comms": args.comms}, indent=2), encoding="utf-8")
    print(f"Done: {total} lines in {OUT_DIR} ({SHADOW['voice']}, {args.preset}). "
          "The helper picks them up on the next reply - no restart needed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
