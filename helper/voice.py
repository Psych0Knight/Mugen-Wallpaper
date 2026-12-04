r"""
voice.py — Kill Mode Desktop: push-to-talk listening + SHADOW's spoken replies
===============================================================================

WHAT THIS FILE DOES (plain language)
    LISTENING (VoiceEngine)
      - While you HOLD Numpad 7+4, the microphone records. Let go and the
        recording goes to Whisper (faster-whisper, running on the CPU), which
        writes down what you said. The mic is never open otherwise - that alone
        removes the biggest cause of Whisper "hearing" things that weren't said.
      - Whisper gets a hint list of the command words ("hotwords"), and the
        same anti-hallucination settings that fixed the phantom "Thank you"s
        (kept here as plain settings): every clip independent, no random
        sampling, low-confidence segments thrown out, known phantom phrases on
        short clips dropped.
      - The text then goes to commands.py, which picks the closest command.
    SPEAKING (VoicePlayer)
      - SHADOW's replies are pre-made WAV files in theme\voice\<event>\*.wav
        (made once by tools\render_shadow_lines.py). Playing them uses Windows'
        own sound player - instant, no speech engine running.
      - Picks a random line each time, never the same one twice in a row.
      - If the folder is empty (lines not rendered yet), it just stays quiet.

    PORTABLE: the Whisper model lives in runtime\models\ inside the KillMode
    folder (setup\4_get_voice downloads it there). Nothing goes to C:.

VERSION HISTORY
    v1.0  2026-12-01  Initial build (stage 4).
"""

from __future__ import annotations

import os
import random
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

from km_config import RUNTIME_DIR, THEME_DIR, get_logger

log = get_logger("voice")
IS_WINDOWS = sys.platform.startswith("win")

SAMPLE_RATE = 16000
MAX_SECONDS = 12.0
MIN_SECONDS = 0.35
MODELS_DIR = RUNTIME_DIR / "models"
VOICE_LINES_DIR = THEME_DIR / "voice"

# Whisper's well-known phantom outputs (YouTube outros etc.).
HALLUCINATION_PATTERNS = ("♪", "♫", "[music]", "[silence]", "[blank_audio]", "[sound]", "[noise]",
                          "subtitles by", "transcribed by", "www.", ".com")
SHORT_CLIP_PHANTOMS = {
    "thank you", "thank you very much", "thanks", "thanks for watching", "thank you for watching",
    "bye", "goodbye", "see you", "hello", "hi", "yeah", "okay", "ok", "you", "uh", "um", "mm",
    "subscribe", "please subscribe",
}


# ══════════════════════════════════════════════════════════════════════════════
# LISTENING
# ══════════════════════════════════════════════════════════════════════════════
class VoiceEngine:
    """
    SPEC:
    - load_async(): loads faster-whisper in the background. status:
      "loading" -> "ready" | "missing" (packages/model not installed - run
      setup\\4_get_voice) | "error".
    - start_capture() / stop_capture(): open the mic while 7+4 is held.
      stop_capture() hands the audio to a worker thread and returns at once.
    - on_text(text, seconds) is called with what was heard ("" if nothing
      usable). Never raises from public methods.
    """

    def __init__(self, model_name: str, cpu_threads: int, input_device: Any,
                 on_text: Callable[[str, float], None], hotwords: Callable[[], str]) -> None:
        self.model_name = model_name
        self.cpu_threads = max(1, int(cpu_threads or 4))
        self.input_device = input_device
        self.on_text = on_text
        self.hotwords = hotwords
        self.status = "off"
        self.note = ""
        self._model = None
        self._stream = None
        self._chunks: list[Any] = []
        self._lock = threading.Lock()
        self._capturing = False
        self._busy = threading.Lock()

    @property
    def ready(self) -> bool:
        return self.status == "ready"

    # -- model ------------------------------------------------------------------
    def model_path(self) -> Path:
        return MODELS_DIR / f"faster-whisper-{self.model_name}"

    def load_async(self) -> None:
        self.status = "loading"
        threading.Thread(target=self._load, name="voice-load", daemon=True).start()

    def _load(self) -> None:
        try:
            import numpy  # noqa: F401
            import sounddevice  # noqa: F401
            from faster_whisper import WhisperModel  # type: ignore
        except Exception as exc:
            self.status = "missing"
            self.note = "Voice packages not installed - run setup\\4_get_voice.bat"
            log.warning("Voice off: %s (%s)", self.note, exc)
            return
        path = self.model_path()
        if not (path / "model.bin").exists():
            self.status = "missing"
            self.note = f"Whisper model not found in {path} - run setup\\4_get_voice.bat"
            log.warning("Voice off: %s", self.note)
            return
        try:
            started = time.monotonic()
            self._model = WhisperModel(str(path), device="cpu", compute_type="int8",
                                       cpu_threads=self.cpu_threads)
            self.status = "ready"
            self.note = ""
            log.info("Whisper %s ready on CPU (%d threads) in %.1f s.", self.model_name,
                     self.cpu_threads, time.monotonic() - started)
        except Exception as exc:
            self.status = "error"
            self.note = f"Whisper failed to load: {exc}"
            log.error(self.note)

    # -- capture ----------------------------------------------------------------
    def start_capture(self) -> bool:
        if not self.ready:
            return False
        with self._lock:
            if self._capturing:
                return True
            try:
                import sounddevice as sd  # type: ignore

                self._chunks = []

                def _cb(indata, frames, t, status):  # runs on the audio thread
                    if len(self._chunks) * 1024 < SAMPLE_RATE * MAX_SECONDS:
                        self._chunks.append(indata.copy())

                self._stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                                              blocksize=1024, device=self.input_device, callback=_cb)
                self._stream.start()
                self._capturing = True
                return True
            except Exception as exc:
                log.error("Microphone could not open: %s", exc)
                self._stream = None
                return False

    def stop_capture(self) -> None:
        with self._lock:
            if not self._capturing:
                return
            self._capturing = False
            stream, self._stream = self._stream, None
            chunks, self._chunks = self._chunks, []
        try:
            if stream is not None:
                stream.stop()
                stream.close()
        except Exception:
            pass
        threading.Thread(target=self._process, args=(chunks,), name="voice-stt", daemon=True).start()

    def _process(self, chunks: list[Any]) -> None:
        import numpy as np

        if not chunks:
            self.on_text("", 0.0)
            return
        audio = np.concatenate(chunks).reshape(-1).astype(np.float32)
        seconds = len(audio) / SAMPLE_RATE
        if seconds < MIN_SECONDS:
            self.on_text("", seconds)
            return
        # Lead-in padding so the first word isn't clipped by the VAD.
        audio = np.concatenate([np.zeros(int(0.15 * SAMPLE_RATE), dtype=np.float32), audio])
        with self._busy:
            text = self.transcribe(audio)
        self.on_text(text, seconds)

    def transcribe(self, audio: Any) -> str:
        """
        SPEC:
        - Whisper with proven anti-hallucination settings + hotwords.
        - Returns cleaned text or "" (filtered / nothing heard / error).
        """
        if self._model is None:
            return ""
        seconds = len(audio) / SAMPLE_RATE
        try:
            kwargs = dict(
                language="en", beam_size=5, vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 500},
                condition_on_previous_text=False, temperature=0.0,
                log_prob_threshold=-1.0, compression_ratio_threshold=2.4,
                no_speech_threshold=0.6, without_timestamps=True,
            )
            hw = self.hotwords()
            try:
                segments, info = self._model.transcribe(audio, hotwords=hw or None, **kwargs)
            except TypeError:
                # Older faster-whisper without the hotwords option.
                segments, info = self._model.transcribe(audio, **kwargs)
            kept = []
            for seg in segments:
                if getattr(seg, "avg_logprob", 0.0) < -1.0:
                    continue
                if getattr(seg, "no_speech_prob", 0.0) > 0.7:
                    continue
                kept.append(seg.text)
            text = " ".join(kept).strip()
        except Exception as exc:
            log.error("Transcription failed: %s", exc)
            return ""
        low = text.lower()
        if not text:
            return ""
        if any(p in low for p in HALLUCINATION_PATTERNS):
            log.info("Dropped phantom output: %r", text)
            return ""
        if seconds < 2.2 and low.strip(" .,!?") in SHORT_CLIP_PHANTOMS:
            log.info("Dropped short-clip phantom: %r", text)
            return ""
        log.info("Heard (%.1f s): %r", seconds, text)
        return text


# ══════════════════════════════════════════════════════════════════════════════
# SPEAKING
# ══════════════════════════════════════════════════════════════════════════════
class VoicePlayer:
    """
    SPEC:
    - say(key) plays a random WAV from theme\\voice\\<key>\\ (never the same
      file twice in a row for that key), asynchronously.
    - Keys: kill passive sleep browsers launchers vpn files comms design open
            failed unclear choose
      (an app's category key falls back to "open" if that folder is empty).
    - Silent if disabled, not on Windows, or no files. Never raises.
    """

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled
        self._last: dict[str, str] = {}
        self._cache: dict[str, list[Path]] = {}
        self._last_play = 0.0

    def available(self) -> bool:
        return VOICE_LINES_DIR.exists() and any(VOICE_LINES_DIR.rglob("*.wav"))

    def _files(self, key: str) -> list[Path]:
        # Found files are remembered; an empty folder is checked again next
        # time, so freshly rendered lines work without restarting the helper.
        if self._cache.get(key):
            return self._cache[key]
        folder = VOICE_LINES_DIR / key
        files = sorted(folder.glob("*.wav")) if folder.exists() else []
        if files:
            self._cache[key] = files
        return files

    def say(self, key: str, fallback: str = "") -> bool:
        if not self.enabled or not IS_WINDOWS:
            return False
        files = self._files(key) or (self._files(fallback) if fallback else [])
        if not files:
            return False
        choices = [f for f in files if str(f) != self._last.get(key)] or files
        pick = random.choice(choices)
        self._last[key] = str(pick)
        try:
            import winsound

            winsound.PlaySound(str(pick), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            self._last_play = time.monotonic()
            return True
        except Exception as exc:
            log.warning("Could not play %s: %s", pick, exc)
            return False
