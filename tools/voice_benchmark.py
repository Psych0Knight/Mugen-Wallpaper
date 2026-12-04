r"""
voice_benchmark.py — Kill Mode Desktop: test YOUR voice against every command
==============================================================================

WHAT THIS FILE DOES (plain language)
    The head-to-head test from the design brief. It shows you each command
    ("open steam", "activate kill mode", ...), you press Enter and say it,
    and it records ~3 seconds. Then it runs every recording through:
      - Whisper (the engine Kill Mode uses), and
      - Vosk in strict mode (only if installed: setup\4_get_voice.bat -WithVosk)
    ...and the command matcher, and reports for each engine how many were:
      RUN       matched the right command confidently (it would just happen)
      ASK-OK    "Did you mean...?" with the right answer listed
      WRONG     confidently matched the WRONG command (the bad one)
      UNCLEAR   nothing usable
    Recordings are kept in logs\voice_samples\, so you can re-test later
    (e.g. a different model) without speaking again:  --replay

    Upload the report (logs\voice_benchmark_*.json) and I'll tune the
    thresholds / add aliases from it.

RUN
    runtime\python\python.exe tools\voice_benchmark.py            record + test
    runtime\python\python.exe tools\voice_benchmark.py --replay   test saved recordings
    add --vosk to include Vosk, --model base.en to try another Whisper model,
    --seconds 3.5 for a longer recording window.

VERSION HISTORY
    v1.0  2026-12-01  Initial build (stage 4).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "helper"))

from km_config import LOGS_DIR, RUNTIME_DIR, load_settings, setup_logging  # noqa: E402

SAMPLES = LOGS_DIR / "voice_samples"
SR = 16000


def slug(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", t.lower()).strip("_")[:40]


def build_tests(view: dict) -> list[tuple[str, str]]:
    """(phrase to say, expected command id)"""
    tests = [("Activate: Kill Mode", "mode:kill"), ("Activate: Passive Mode", "mode:passive"),
             ("Activate: Sleep Mode", "mode:sleep"), ("Show vitals", "vitals:show"), ("Hide vitals", "vitals:hide")]
    for c in view.get("categories", []):
        tests.append((f"Open {c['name']}", f"cat:{c['id']}"))
    for a in view.get("apps", []):
        tests.append((f"Open {a['name']}", f"app:{a['id']}"))
    return tests


def save_wav(path: Path, audio) -> None:
    import numpy as np

    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())


def load_wav(path: Path):
    import numpy as np

    with wave.open(str(path), "rb") as w:
        data = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
    return data.astype(np.float32) / 32768.0


def classify(matches, expected: str, accept: float, suggest: float) -> str:
    if not matches:
        return "UNCLEAR"
    top = matches[0]
    second = matches[1].score if len(matches) > 1 else 0.0
    sure = top.score >= accept and (top.score >= 95 or top.score - second >= 6)
    if sure:
        return "RUN" if top.command.id == expected else "WRONG"
    if top.score >= suggest:
        ids = [m.command.id for m in matches[:3] if m.score >= suggest * 0.85]
        return "ASK-OK" if expected in ids else "ASK-MISS"
    return "UNCLEAR"


def main() -> int:
    ap = argparse.ArgumentParser(description="Kill Mode voice head-to-head test")
    ap.add_argument("--replay", action="store_true", help="use saved recordings instead of recording")
    ap.add_argument("--vosk", action="store_true", help="also test Vosk (strict grammar)")
    ap.add_argument("--model", default="", help="Whisper model (default from settings.json)")
    ap.add_argument("--seconds", type=float, default=3.0, help="recording length per command")
    args = ap.parse_args()
    setup_logging()

    from apps import AppCatalog
    from commands import CommandMatcher
    from voice import VoiceEngine

    settings = load_settings()
    cat = AppCatalog()
    cat.load()
    view = cat.public_view(settings["favourites"])
    matcher = CommandMatcher()
    matcher.rebuild(view)
    tests = build_tests(view)

    model = args.model or settings["voice_model"]
    engine = VoiceEngine(model, settings["voice_cpu_threads"], settings["voice_input_device"],
                         on_text=lambda t, s: None, hotwords=matcher.hotwords)
    engine._load()
    if not engine.ready:
        print(f"Whisper not ready: {engine.note}")
        return 1

    vosk_rec = None
    if args.vosk:
        try:
            from vosk import KaldiRecognizer, Model, SetLogLevel  # type: ignore

            SetLogLevel(-1)
            vmodel = Model(str(RUNTIME_DIR / "models" / "vosk-model-small-en-us-0.15"))
            grammar = sorted({p for c in matcher.commands() for p in c.phrases} |
                             {"open " + p for c in matcher.commands() if c.kind in ("app", "category") for p in c.phrases})
            vosk_rec = lambda: KaldiRecognizer(vmodel, SR, json.dumps(grammar + ["[unk]"]))  # noqa: E731
        except Exception as exc:
            print(f"Vosk not available ({exc}) - run setup\\4_get_voice.bat -WithVosk. Continuing with Whisper only.")

    import numpy as np

    results = []
    print(f"\n{len(tests)} commands. Whisper model: {model}\n")
    for i, (phrase, expected) in enumerate(tests, 1):
        wav = SAMPLES / f"{i:02d}_{slug(phrase)}.wav"
        if args.replay:
            if not wav.exists():
                print(f"  (no recording for {phrase!r} - skipped)")
                continue
            audio = load_wav(wav)
        else:
            import sounddevice as sd  # type: ignore

            input(f"[{i}/{len(tests)}] Press Enter, then say:  \"{phrase}\"  ")
            audio = sd.rec(int(args.seconds * SR), samplerate=SR, channels=1, dtype="float32",
                           device=settings["voice_input_device"])
            sd.wait()
            audio = audio.reshape(-1)
            save_wav(wav, audio)
        padded = np.concatenate([np.zeros(int(0.15 * SR), dtype=np.float32), audio])
        row = {"phrase": phrase, "expected": expected, "file": wav.name}
        t0 = time.monotonic()
        heard = engine.transcribe(padded)
        m = matcher.match(heard)
        row["whisper"] = {"heard": heard, "ms": int((time.monotonic() - t0) * 1000),
                          "top": [(x.command.id, x.score) for x in m[:3]],
                          "result": classify(m, expected, settings["voice_accept_score"], settings["voice_suggest_score"])}
        if vosk_rec is not None:
            rec = vosk_rec()
            rec.AcceptWaveform((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
            vtext = json.loads(rec.FinalResult()).get("text", "").replace("[unk]", "").strip()
            vm = matcher.match(vtext)
            row["vosk"] = {"heard": vtext, "top": [(x.command.id, x.score) for x in vm[:3]],
                           "result": classify(vm, expected, settings["voice_accept_score"], settings["voice_suggest_score"])}
        results.append(row)
        line = f"    whisper: {row['whisper']['result']:8s} heard {heard!r}"
        if "vosk" in row:
            line += f"\n    vosk:    {row['vosk']['result']:8s} heard {row['vosk']['heard']!r}"
        print(line)

    def summary(engine_key: str) -> dict:
        counts: dict = {}
        for r in results:
            if engine_key in r:
                counts[r[engine_key]["result"]] = counts.get(r[engine_key]["result"], 0) + 1
        return counts

    report = {"when": time.strftime("%Y-%m-%d %H:%M:%S"), "model": model,
              "accept": settings["voice_accept_score"], "suggest": settings["voice_suggest_score"],
              "summary": {"whisper": summary("whisper"), "vosk": summary("vosk") if vosk_rec else None},
              "results": results}
    out = LOGS_DIR / f"voice_benchmark_{time.strftime('%Y%m%d_%H%M%S')}.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("\nSUMMARY")
    for k, v in report["summary"].items():
        if v:
            print(f"  {k:8s} " + "  ".join(f"{a}: {b}" for a, b in sorted(v.items())))
    print(f"\nReport: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
