r"""
commands.py — Kill Mode Desktop: turning what Whisper heard into a command
===========================================================================

WHAT THIS FILE DOES (plain language)
    Whisper writes down what it thinks you said. With accents (and with game
    and app names Whisper has never seen) that text is often *close* but not
    exact: "open stem", "pro tone vpn", "activate kill mood". This file
    compares the text against every command Kill Mode knows and picks the
    closest one, scoring both:
      - spelling  (how similar the letters/words are), and
      - sound     (a "metaphone" code - how the words SOUND, so "stem" and
                   "steam", or "tone" and "ton", come out nearly the same).

    The best score decides what happens:
      82+      -> run it
      55..81   -> "Did you mean...?" with the top 3 on the HUD
      below 55 -> nothing (SHADOW says "Unclear.")
    (Both numbers are in settings.json: voice_accept_score / voice_suggest_score.)

    LEARNING: when you pick an answer from "Did you mean...?", the exact
    text Whisper heard is remembered for that command (config\
    voice_corrections.json). Next time the same mishearing runs straight
    away. Over a few weeks it adapts to how YOU say things.

THE COMMANDS
    "Activate: Kill Mode" / "Activate: Passive Mode" / "Activate: Sleep Mode"
        (also just "kill mode", "passive mode", "sleep mode")
    "Open <app>"       every app in apps.json (new apps become commands automatically;
                       add "voice_aliases": ["..."] to an app for extra names)
    "Open <category>"  e.g. "open game launchers"
    "Show vitals" / "Hide vitals"
    "Open settings" / "Close settings"   (the SYS panel - autostart, emergency stop)

VERSION HISTORY
    v1.0  2026-12-01  Initial build (stage 4).
    v1.1  2026-12-01  "Open settings" / "Close settings" (kind "panel").
    v1.2  2026-12-01  Short category names (Games, Unity); the old names still
                      work by voice.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from typing import Any, Optional

from km_config import CONFIG_DIR, get_logger, read_json, write_json_atomic

log = get_logger("commands")

CORRECTIONS_FILE = CONFIG_DIR / "voice_corrections.json"

try:
    from rapidfuzz import fuzz  # type: ignore
except Exception:  # pragma: no cover - fallback keeps things working without rapidfuzz
    fuzz = None  # type: ignore

try:
    import jellyfish  # type: ignore
except Exception:  # pragma: no cover
    jellyfish = None  # type: ignore

# Words people put in front of commands that don't change the meaning.
_LEADING_FILLER = (
    "hey shadow", "ok shadow", "okay shadow", "shadow", "please", "can you", "could you",
    "um", "uh", "hey",
)
_VERBS = ("open up", "open", "launch", "start up", "start", "run", "load", "bring up", "show me", "go to")


@dataclass
class Command:
    """One thing Kill Mode can do by voice."""
    id: str                      # unique, e.g. "mode:kill", "app:steam", "cat:launchers", "vitals:show"
    kind: str                    # "mode" | "app" | "category" | "vitals" | "panel"
    target: str                  # mode name / app id / category id / "show"|"hide"
    label: str                   # what the HUD shows, e.g. "Open Steam"
    phrases: list[str] = field(default_factory=list)   # normalised phrases to match against
    category: str = ""           # for apps: their category (picks SHADOW's line)


@dataclass
class Match:
    command: Command
    score: float
    phrase: str


# ══════════════════════════════════════════════════════════════════════════════
# TEXT HELPERS
# ══════════════════════════════════════════════════════════════════════════════
def normalise(text: str) -> str:
    """lower-case, punctuation -> spaces, single spaces, filler removed."""
    t = re.sub(r"[^a-z0-9 ]+", " ", str(text or "").lower())
    t = re.sub(r"\s+", " ", t).strip()
    changed = True
    while changed and t:
        changed = False
        for f in _LEADING_FILLER:
            if t == f:
                return ""
            if t.startswith(f + " "):
                t = t[len(f) + 1:]
                changed = True
    return t


def strip_verb(text: str) -> str:
    for v in _VERBS:
        if text.startswith(v + " "):
            return text[len(v) + 1:]
    return text


def sound_code(text: str) -> str:
    """Metaphone code per word ('open steam' -> 'OPN STM'). Falls back to the text."""
    if jellyfish is None:
        return text
    try:
        return " ".join(jellyfish.metaphone(w) for w in text.split() if w)
    except Exception:
        return text


def _ratio(a: str, b: str) -> float:
    if fuzz is not None:
        return float(fuzz.ratio(a, b))
    # Minimal fallback: shared-character similarity (rapidfuzz is in requirements).
    import difflib

    return difflib.SequenceMatcher(None, a, b).ratio() * 100.0


def _token_set(a: str, b: str) -> float:
    if fuzz is not None:
        return float(fuzz.token_set_ratio(a, b))
    return _ratio(" ".join(sorted(set(a.split()))), " ".join(sorted(set(b.split()))))


def score(heard: str, phrase: str) -> float:
    """
    SPEC:
    - 0..100 similarity between what was heard and one command phrase.
    - Spelling: average of plain ratio and token-set ratio (word order /
      extra words matter less).
    - Sound: ratio of the metaphone codes, slightly discounted (it is
      generous by design).
    - The better of the two wins - so either good spelling OR good sound is
      enough, which is what makes accents work.
    """
    if not heard or not phrase:
        return 0.0
    spelling = 0.5 * _ratio(heard, phrase) + 0.5 * _token_set(heard, phrase)
    sound = _ratio(sound_code(heard), sound_code(phrase)) * 0.93
    return max(spelling, sound)


# ══════════════════════════════════════════════════════════════════════════════
# MATCHER
# ══════════════════════════════════════════════════════════════════════════════
# Extra spoken names per default category id (old names, natural variants).
CATEGORY_EXTRA_PHRASES: dict[str, list[str]] = {
    "launchers": ["game launchers", "game launcher", "launchers", "games"],
    "design": ["game design", "design", "unity"],
    "browsers": ["browser", "browsers"],
    "comms": ["comms", "chat"],
}


class CommandMatcher:
    """
    SPEC:
    - rebuild(apps_view) builds the command list from the helper's /apps data
      (categories + apps) plus the fixed mode/vitals commands. Call it when
      the app list changes (cheap).
    - match(text) -> list[Match] best-first (max 5). Learned corrections
      come first with score 100.
    - learn(text, command_id) remembers a correction (saved to disk).
    - hotwords() -> a short string of the command vocabulary for Whisper.
    - Thread-safe. Never raises from public methods.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._commands: list[Command] = []
        raw = read_json(CORRECTIONS_FILE, {"_comment": "Learned voice corrections: what Whisper heard -> command id.",
                                           "corrections": {}})
        self._corrections: dict[str, str] = dict((raw or {}).get("corrections", {}) or {})
        self.rebuild({"categories": [], "apps": []})

    # -- building ---------------------------------------------------------------
    def rebuild(self, apps_view: dict[str, Any]) -> None:
        cmds: list[Command] = []
        for mode in ("kill", "passive", "sleep"):
            cmds.append(Command(
                id=f"mode:{mode}", kind="mode", target=mode, label=f"Activate: {mode.title()} Mode",
                phrases=[f"activate {mode} mode", f"{mode} mode", f"activate {mode}"],
            ))
        cmds.append(Command(id="vitals:show", kind="vitals", target="show", label="Show vitals",
                            phrases=["show vitals", "vitals", "show the vitals", "show stats"]))
        cmds.append(Command(id="vitals:hide", kind="vitals", target="hide", label="Hide vitals",
                            phrases=["hide vitals", "hide the vitals", "close vitals", "hide stats"]))
        cmds.append(Command(id="panel:show", kind="panel", target="show", label="Open settings",
                            phrases=["open settings", "settings", "show settings", "open system settings"]))
        cmds.append(Command(id="panel:hide", kind="panel", target="hide", label="Close settings",
                            phrases=["close settings", "hide settings", "exit settings"]))
        for cat in apps_view.get("categories", []) or []:
            name = normalise(cat.get("name", ""))
            if not name:
                continue
            phrases = [name]
            if name.endswith("s"):
                phrases.append(name[:-1])
            # The old long names still work by voice (v1.2).
            phrases += [p for p in CATEGORY_EXTRA_PHRASES.get(cat["id"], []) if p not in phrases]
            cmds.append(Command(id=f"cat:{cat['id']}", kind="category", target=cat["id"],
                                label=f"Open {cat.get('name')}", phrases=phrases))
        for app in apps_view.get("apps", []) or []:
            name = normalise(app.get("name", ""))
            if not name:
                continue
            phrases = {name, name.replace(" ", "")}
            for alias in app.get("voice_aliases", []) or []:
                a = normalise(alias)
                if a:
                    phrases.add(a)
            # "Opera GX" -> also "opera"; "Proton VPN" -> also "proton"
            first = name.split()[0]
            if len(name.split()) > 1 and len(first) >= 4:
                phrases.add(first)
            cmds.append(Command(id=f"app:{app['id']}", kind="app", target=app["id"],
                                label=f"Open {app.get('name')}", phrases=sorted(phrases),
                                category=str(app.get("category", ""))))
        with self._lock:
            self._commands = cmds

    def commands(self) -> list[Command]:
        with self._lock:
            return list(self._commands)

    def get(self, command_id: str) -> Optional[Command]:
        with self._lock:
            for c in self._commands:
                if c.id == command_id:
                    return c
        return None

    def hotwords(self) -> str:
        """Command vocabulary for Whisper's `hotwords` hint (kept short)."""
        words: list[str] = ["activate", "kill", "passive", "sleep", "mode", "open", "vitals", "settings"]
        for c in self.commands():
            if c.kind in ("app", "category"):
                for w in c.phrases[0].split():
                    if w not in words and len(w) > 2:
                        words.append(w)
        return " ".join(words)[:400]

    # -- matching ---------------------------------------------------------------
    def match(self, text: str, limit: int = 5) -> list[Match]:
        heard = normalise(text)
        if not heard:
            return []
        out: list[Match] = []
        learned_id = self._corrections.get(heard)
        if learned_id:
            c = self.get(learned_id)
            if c:
                out.append(Match(c, 100.0, "(learned)"))
        bare = strip_verb(heard)
        best: dict[str, Match] = {m.command.id: m for m in out}
        for c in self.commands():
            if c.id in best:
                continue
            top, top_p = 0.0, ""
            for p in c.phrases:
                # Mode/vitals/panel phrases include their own verb; apps/categories
                # are matched with the "open/launch" part removed.
                candidate = heard if c.kind in ("mode", "vitals", "panel") else bare
                s = score(candidate, p)
                if s > top:
                    top, top_p = s, p
            best[c.id] = Match(c, round(top, 1), top_p)
        ranked = sorted(best.values(), key=lambda m: m.score, reverse=True)
        # Keep learned answer first even if a raw score ties it.
        if out:
            ranked = out + [m for m in ranked if m.command.id != out[0].command.id]
        return ranked[:limit]

    def learn(self, text: str, command_id: str) -> None:
        heard = normalise(text)
        if not heard or not self.get(command_id):
            return
        with self._lock:
            self._corrections[heard] = command_id
            data = {"_comment": "Learned voice corrections: what Whisper heard -> command id. "
                                "Delete a line to forget it.",
                    "corrections": dict(self._corrections)}
        write_json_atomic(CORRECTIONS_FILE, data)
        log.info("Learned: '%s' -> %s", heard, command_id)
