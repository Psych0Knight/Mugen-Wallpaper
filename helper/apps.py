r"""
apps.py — Kill Mode Desktop: the app launcher catalog
======================================================

WHAT THIS FILE DOES (plain language)
    Keeps the list of apps the HUD can open (config\apps.json), finds them on
    your PC, launches them, and checks they actually started.

    FINDING APPS
        On first run (and from the tray menu "Rescan apps") it asks Windows for
        every app in the Start menu (PowerShell's Get-StartApps - this covers
        normal programs AND Microsoft Store apps), then matches them against a
        list of known launchers and apps (Steam, CurseForge, Epic, BSG,
        Minecraft Launcher, Opera GX, Brave, Proton VPN, Unity Hub, Discord ...)
        and sorts them into categories. Apps you added yourself are never
        changed by a rescan.

    LAUNCHING
        Store-style apps and scanned apps open through Windows' own app list
        ("shell:AppsFolder\<id>") - the same thing that happens when you click
        them in the Start menu. Apps you add by picking an .exe open directly.

    CHECKING IT STARTED
        After a launch, it watches for the app's process for up to ~25 s.
        Result: "online" (it's running) or "failed" (it never appeared). This
        is what lets the voice say "Launching" only when it's true.

    ADDING APPS
        The "+" tile in a launcher category opens the normal Windows file
        picker on top of everything. Pick the program (.exe or a shortcut) and it's
        added to that category. To rename, remove or move apps, or add a new
        category, edit config\apps.json (tray menu -> Open config folder) and
        restart the helper.

VERSION HISTORY
    v1.0  2026-12-01  Initial build.
    v1.1  2026-12-01  Portable build: the "Add app" picker now uses the Windows
                      file dialog through pywin32 (the portable Python runtime
                      has no tkinter). When the helper runs as administrator
                      (Task Scheduler, so the hotkey works over admin games),
                      apps are launched through Explorer so THEY don't inherit
                      admin rights.
"""

from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

from km_config import APPS_FILE, get_logger, read_json, write_json_atomic

log = get_logger("apps")
IS_WINDOWS = sys.platform.startswith("win")
CREATE_NO_WINDOW = 0x08000000


def is_admin() -> bool:
    """True when this process runs with administrator rights. Never raises."""
    if not IS_WINDOWS:
        return False
    try:
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False

# Old default names -> new short names (v1.4). Only an UNCHANGED old default is
# renamed, so a name you typed yourself in apps.json is never touched.
RENAMED_DEFAULTS: dict[str, tuple[str, str]] = {
    "launchers": ("Game Launchers", "Games"),
    "design": ("Game Design", "Unity"),
}

MAX_CATEGORIES = 6

# v2.8: glyphs a category can use (the GLYPH button cycles through them).
CATEGORY_GLYPHS: list[str] = [
    "網", "戦", "隠", "創", "蔵", "声", "楽", "映", "書", "工",
    "学", "金", "絵", "遊", "速", "夢", "影", "刃", "鍵", "星",
]

DEFAULT_CATEGORIES: list[dict[str, str]] = [
    {"id": "browsers", "name": "Browsers", "glyph": "網"},
    {"id": "launchers", "name": "Games", "glyph": "戦"},
    {"id": "vpn", "name": "VPN", "glyph": "隠"},
    {"id": "design", "name": "Unity", "glyph": "創"},
    {"id": "files", "name": "Files", "glyph": "蔵"},
    {"id": "comms", "name": "Comms", "glyph": "声"},
]

# Known apps: matched against Start-menu names (case-insensitive regex).
# "processes" = the .exe names that mean "it's running" (used to verify launches).
SIGNATURES: list[dict[str, Any]] = [
    {"id": "opera_gx", "name": "Opera GX", "category": "browsers",
     "match": r"^opera gx", "processes": ["opera.exe"]},
    {"id": "brave", "name": "Brave", "category": "browsers",
     "match": r"^brave$", "processes": ["brave.exe"]},
    {"id": "steam", "name": "Steam", "category": "launchers",
     "match": r"^steam$", "processes": ["steam.exe"]},
    {"id": "curseforge", "name": "CurseForge", "category": "launchers",
     "match": r"^curseforge", "processes": ["curseforge.exe"]},
    {"id": "epic", "name": "Epic Games", "category": "launchers",
     "match": r"^epic games launcher$", "processes": ["epicgameslauncher.exe"]},
    {"id": "battlenet", "name": "Battle.net", "category": "launchers",
     "match": r"^battle\.net$", "processes": ["battle.net.exe"]},
    {"id": "bsg", "name": "BSG Launcher", "category": "launchers",
     "match": r"(bsg ?launcher|battlestate games launcher)", "processes": ["bsglauncher.exe"]},
    {"id": "minecraft", "name": "Minecraft", "category": "launchers",
     "match": r"^minecraft launcher$", "processes": ["minecraftlauncher.exe", "minecraft.exe"]},
    {"id": "ea", "name": "EA app", "category": "launchers",
     "match": r"^ea( app)?$", "processes": ["eadesktop.exe"]},
    {"id": "ubisoft", "name": "Ubisoft Connect", "category": "launchers",
     "match": r"^ubisoft connect$", "processes": ["upc.exe", "ubisoftconnect.exe"]},
    {"id": "riot", "name": "Riot Client", "category": "launchers",
     "match": r"^riot client$", "processes": ["riotclientservices.exe", "riotclientux.exe"]},
    {"id": "gog", "name": "GOG Galaxy", "category": "launchers",
     "match": r"^gog galaxy", "processes": ["galaxyclient.exe"]},
    {"id": "rockstar", "name": "Rockstar", "category": "launchers",
     "match": r"^rockstar games launcher$", "processes": []},
    {"id": "proton_vpn", "name": "Proton VPN", "category": "vpn",
     "match": r"^proton ?vpn$", "processes": ["protonvpn.exe", "protonvpn.client.exe"]},
    {"id": "unity_hub", "name": "Unity Hub", "category": "design",
     "match": r"^unity hub$", "processes": ["unity hub.exe"]},
    {"id": "discord", "name": "Discord", "category": "comms",
     "match": r"^discord$", "processes": ["discord.exe"]},
]

# Always present - File Explorer doesn't need scanning.
EXPLORER_APP: dict[str, Any] = {
    "id": "explorer", "name": "File Explorer", "category": "files",
    "target": "explorer.exe", "args": [], "processes": [], "source": "builtin",
}

# v1.7: the Recycle Bin lives in Files (so it can come off the desktop).
RECYCLE_APP: dict[str, Any] = {
    "id": "recycle_bin", "name": "Recycle Bin", "category": "files",
    "target": "shell:RecycleBinFolder", "args": [], "processes": [], "source": "builtin",
}

# Fallback install locations, used only if Get-StartApps fails.
_FALLBACK_PATHS: dict[str, list[str]] = {
    "steam": [r"%ProgramFiles(x86)%\Steam\steam.exe", r"%ProgramFiles%\Steam\steam.exe"],
    "opera_gx": [r"%LOCALAPPDATA%\Programs\Opera GX\launcher.exe"],
    "brave": [r"%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe",
              r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"],
    "unity_hub": [r"%ProgramFiles%\Unity Hub\Unity Hub.exe"],
    "epic": [r"%ProgramFiles(x86)%\Epic Games\Launcher\Portal\Binaries\Win32\EpicGamesLauncher.exe"],
}


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return s[:32] or "app"


class AppCatalog:
    """
    SPEC:
    - Owns config\\apps.json: {"categories": [...], "apps": [...]}.
      App entry: {id, name, category, appid? | target? (+args), processes, source}
        source = "scan" (found by scan), "user" (you added it), "builtin".
    - load() / save() / scan() / launch(id) / add_interactive(category).
    - launch status is published through `on_event(dict)` (wired to the
      helper state so the HUD - and later the voice - can react).
    - Thread-safe. Never raises from public methods.
    """

    def __init__(self, verify_seconds: int = 25,
                 on_event: Optional[Callable[[dict[str, Any]], None]] = None,
                 running_names: Optional[Callable[[], set[str]]] = None) -> None:
        self._lock = threading.RLock()
        self._data: dict[str, Any] = {"categories": [], "apps": []}
        self._verify_seconds = verify_seconds
        self._on_event = on_event or (lambda e: None)
        self._running_names = running_names or (lambda: set())
        self._dialog_lock = threading.Lock()
        self._scanning = False

    # ── persistence ────────────────────────────────────────────────────────────
    def load(self) -> None:
        default = {
            "_comment": (
                "Kill Mode launcher. Edit names/categories freely, then restart the helper. "
                "source: scan = found automatically (updated by rescans), user = added by you "
                "(never touched by rescans), builtin = File Explorer."
            ),
            "categories": copy.deepcopy(DEFAULT_CATEGORIES),
            "apps": [copy.deepcopy(EXPLORER_APP), copy.deepcopy(RECYCLE_APP)],
        }
        first_run = not APPS_FILE.exists()
        raw = read_json(APPS_FILE, default)
        data = self._validate(raw if isinstance(raw, dict) else default)
        with self._lock:
            self._data = data
        if self._renamed and not first_run:
            log.info("Renamed categories to the new short names: %s.", ", ".join(self._renamed))
            self.save()
        if first_run:
            log.info("First run - scanning for apps.")
            self.scan()

    def _validate(self, raw: dict[str, Any]) -> dict[str, Any]:
        self._renamed: list[str] = []
        cats = []
        seen_c: set[str] = set()
        for c in raw.get("categories", []) or []:
            try:
                cid = _slug(str(c.get("id") or c.get("name")))
                if cid in seen_c:
                    continue
                seen_c.add(cid)
                cname = str(c.get("name") or cid)
                old_new = RENAMED_DEFAULTS.get(cid)
                if old_new and cname == old_new[0]:
                    cname = old_new[1]
                    self._renamed.append(f"{old_new[0]} -> {old_new[1]}")
                cats.append({"id": cid, "name": cname[:24],
                             "glyph": str(c.get("glyph") or "")[:1]})
            except Exception:
                continue
        if len(cats) > MAX_CATEGORIES:
            for extra in cats[MAX_CATEGORIES:]:
                seen_c.discard(extra["id"])
            cats = cats[:MAX_CATEGORIES]
        # v2.8: an empty list is allowed (a clean dock) - only a file with NO
        # categories key at all gets the defaults.
        if not cats and not isinstance(raw.get("categories"), list):
            cats = copy.deepcopy(DEFAULT_CATEGORIES)
            seen_c = {c["id"] for c in cats}
        apps = []
        seen_a: set[str] = set()
        for a in raw.get("apps", []) or []:
            try:
                aid = _slug(str(a.get("id") or a.get("name")))
                if aid in seen_a:
                    continue
                cat = str(a.get("category") or "")
                if cat and cat not in seen_c:
                    # v2.8: "" = unsorted (not in the dock, still launchable by voice).
                    dest = cats[0]["id"] if cats else ""
                    log.warning("App '%s' has unknown category '%s' - moved to '%s'.", aid, cat, dest or "unsorted")
                    cat = dest
                entry = {
                    "id": aid,
                    "name": str(a.get("name") or aid)[:28],
                    "category": cat,
                    "processes": [str(p).lower() for p in (a.get("processes") or []) if str(p).strip()],
                    "source": str(a.get("source") or "user"),
                }
                if a.get("appid"):
                    entry["appid"] = str(a["appid"])
                elif a.get("target"):
                    entry["target"] = str(a["target"])
                    entry["args"] = [str(x) for x in (a.get("args") or [])]
                else:
                    log.warning("App '%s' has no appid or target - skipped.", aid)
                    continue
                seen_a.add(aid)
                apps.append(entry)
            except Exception:
                continue
        if "explorer" not in seen_a:
            apps.insert(0, copy.deepcopy(EXPLORER_APP))
        if "recycle_bin" not in seen_a:
            pos = next((i + 1 for i, a in enumerate(apps) if a["id"] == "explorer"), len(apps))
            rb = copy.deepcopy(RECYCLE_APP)
            if rb["category"] not in seen_c:
                rb["category"] = cats[0]["id"] if cats else ""
            apps.insert(pos, rb)
            self._renamed.append("added Recycle Bin")
        return {"_comment": raw.get("_comment", ""), "categories": cats, "apps": apps}

    def save(self) -> None:
        with self._lock:
            write_json_atomic(APPS_FILE, self._data)

    # ── queries ────────────────────────────────────────────────────────────────
    def get(self, app_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            for a in self._data["apps"]:
                if a["id"] == app_id:
                    return dict(a)
        return None

    def public_view(self, favourites: list[str]) -> dict[str, Any]:
        """
        SPEC: what the wallpaper needs: categories, apps (id, name, category,
        running) and favourites (existing ids only, max 6). No paths are sent.
        """
        running = self._running_names()
        with self._lock:
            apps_out = []
            for a in self._data["apps"]:
                procs = a.get("processes") or []
                apps_out.append({
                    "id": a["id"], "name": a["name"], "category": a["category"],
                    "running": bool(procs) and any(p in running for p in procs),
                })
            ids = {a["id"] for a in apps_out}
            favs = [f for f in favourites if f in ids][:6]
            return {"categories": copy.deepcopy(self._data["categories"]), "apps": apps_out,
                    "favourites": favs, "scanning": self._scanning,
                    "max_categories": MAX_CATEGORIES}

    # ── editing categories (v2.8, from the SYS -> DOCK tab) ─────────────────────
    def _cat_index(self, cat_id: str) -> int:
        for i, c in enumerate(self._data["categories"]):
            if c["id"] == cat_id:
                return i
        return -1

    def edit(self, action: str, **kw: Any) -> dict[str, Any]:
        """
        SPEC:
        - One change to the categories / app placement, saved straight away.
          Returns {"ok", "message"}; never raises.
        - add {name}: new empty category (max MAX_CATEGORIES); id from the
          name, made unique; the first unused glyph.
        - rename {id, name}: 1-14 characters.
        - glyph {id}: next glyph in CATEGORY_GLYPHS.
        - move {id, dir}: dir -1 = left, +1 = right in the dock.
        - remove {id}: deletes the category; its apps become unsorted ("") -
          kept, not in the dock, still launchable by voice, can be put back.
        - assign {app_id, category}: puts an app in a category (moves it from
          wherever it was, including unsorted).
        - unassign {app_id}: takes an app out of its category (unsorted).
        """
        try:
            with self._lock:
                cats = self._data["categories"]
                apps = self._data["apps"]
                if action == "add":
                    if len(cats) >= MAX_CATEGORIES:
                        return {"ok": False, "message": f"Already {MAX_CATEGORIES} categories - remove one first."}
                    name = str(kw.get("name") or "").strip()[:14]
                    if not name:
                        return {"ok": False, "message": "No name given."}
                    base = _slug(name)
                    cid, n = base, 2
                    while self._cat_index(cid) >= 0:
                        cid = f"{base}_{n}"
                        n += 1
                    used = {c.get("glyph") for c in cats}
                    glyph = next((g for g in CATEGORY_GLYPHS if g not in used), CATEGORY_GLYPHS[0])
                    cats.append({"id": cid, "name": name, "glyph": glyph})
                    msg = f"Added category {name}."
                elif action in ("rename", "glyph", "move", "remove"):
                    i = self._cat_index(str(kw.get("id") or ""))
                    if i < 0:
                        return {"ok": False, "message": "Unknown category."}
                    c = cats[i]
                    if action == "rename":
                        name = str(kw.get("name") or "").strip()[:14]
                        if not name:
                            return {"ok": False, "message": "No name given."}
                        old, c["name"] = c["name"], name
                        msg = f"Renamed {old} to {name}."
                    elif action == "glyph":
                        g = c.get("glyph") or ""
                        j = (CATEGORY_GLYPHS.index(g) + 1) if g in CATEGORY_GLYPHS else 0
                        c["glyph"] = CATEGORY_GLYPHS[j % len(CATEGORY_GLYPHS)]
                        msg = f"{c['name']} glyph changed."
                    elif action == "move":
                        d = -1 if int(kw.get("dir") or 0) < 0 else 1
                        j = i + d
                        if j < 0 or j >= len(cats):
                            return {"ok": True, "message": "Already at the end."}
                        cats[i], cats[j] = cats[j], cats[i]
                        msg = f"Moved {c['name']}."
                    else:
                        cats.pop(i)
                        moved = 0
                        for a in apps:
                            if a["category"] == c["id"]:
                                a["category"] = ""
                                moved += 1
                        msg = f"Removed {c['name']}" + (f" ({moved} apps now unsorted)." if moved else ".")
                elif action in ("assign", "unassign"):
                    aid = str(kw.get("app_id") or "")
                    app = next((a for a in apps if a["id"] == aid), None)
                    if app is None:
                        return {"ok": False, "message": "Unknown app."}
                    if action == "assign":
                        cat = str(kw.get("category") or "")
                        i = self._cat_index(cat)
                        if i < 0:
                            return {"ok": False, "message": "Unknown category."}
                        app["category"] = cat
                        msg = f"{app['name']} -> {cats[i]['name']}."
                    else:
                        app["category"] = ""
                        msg = f"{app['name']} taken out of the dock."
                else:
                    return {"ok": False, "message": "Unknown action."}
            self.save()
            log.info("Dock edit (%s): %s", action, msg)
            return {"ok": True, "message": msg}
        except Exception as exc:
            log.error("Dock edit %s failed: %s", action, exc)
            return {"ok": False, "message": f"Failed: {exc}"}

    # ── scanning ───────────────────────────────────────────────────────────────
    @staticmethod
    def _get_start_apps() -> Optional[list[dict[str, str]]]:
        """Runs PowerShell Get-StartApps -> [{Name, AppID}] or None on failure."""
        if not IS_WINDOWS:
            return None
        try:
            out = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                 "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress"],
                capture_output=True, text=True, timeout=30, creationflags=CREATE_NO_WINDOW,
                encoding="utf-8", errors="replace",
            )
            if out.returncode != 0 or not out.stdout.strip():
                log.warning("Get-StartApps returned nothing (code %s): %s", out.returncode, out.stderr[:200])
                return None
            parsed = json.loads(out.stdout)
            if isinstance(parsed, dict):
                parsed = [parsed]
            return [{"Name": str(p.get("Name", "")), "AppID": str(p.get("AppID", ""))} for p in parsed]
        except Exception as exc:
            log.warning("Get-StartApps failed: %s", exc)
            return None

    def scan(self) -> dict[str, Any]:
        """
        SPEC:
        - Finds known apps and adds/updates them (source "scan" only).
        - Output: {"found": [names], "added": [names], "method": "start-apps" | "fallback-paths"}
        - Saves apps.json if anything changed. Never raises.
        """
        self._scanning = True
        try:
            found: dict[str, dict[str, Any]] = {}
            start_apps = self._get_start_apps()
            method = "start-apps"
            if start_apps is not None:
                for sig in SIGNATURES:
                    rx = re.compile(sig["match"], re.IGNORECASE)
                    for sa in start_apps:
                        if sa["AppID"] and rx.search(sa["Name"].strip()):
                            found[sig["id"]] = {"appid": sa["AppID"], "sig": sig}
                            break
            else:
                method = "fallback-paths"
                for sig in SIGNATURES:
                    for raw in _FALLBACK_PATHS.get(sig["id"], []):
                        p = os.path.expandvars(raw)
                        if os.path.isfile(p):
                            found[sig["id"]] = {"target": p, "sig": sig}
                            break

            added: list[str] = []
            with self._lock:
                by_id = {a["id"]: a for a in self._data["apps"]}
                cat_ids = {c["id"] for c in self._data["categories"]}
                for aid, info in found.items():
                    sig = info["sig"]
                    existing = by_id.get(aid)
                    if existing and existing.get("source") != "scan":
                        continue  # never touch your own entries
                    entry = {
                        "id": aid, "name": existing["name"] if existing else sig["name"],
                        "category": existing["category"] if existing else (
                            sig["category"] if sig["category"] in cat_ids else ""),
                        "processes": list(sig["processes"]), "source": "scan",
                    }
                    if "appid" in info:
                        entry["appid"] = info["appid"]
                    else:
                        entry["target"] = info["target"]
                        entry["args"] = []
                    if existing:
                        existing.clear()
                        existing.update(entry)
                    else:
                        self._data["apps"].append(entry)
                        added.append(entry["name"])
            self.save()
            names = [i["sig"]["name"] for i in found.values()]
            log.info("App scan (%s): found %d known apps %s; %d new.", method, len(names), names, len(added))
            return {"found": names, "added": added, "method": method}
        except Exception as exc:
            log.error("App scan failed: %s", exc)
            return {"found": [], "added": [], "method": "error"}
        finally:
            self._scanning = False

    # ── launching ──────────────────────────────────────────────────────────────
    def launch(self, app_id: str) -> dict[str, Any]:
        """
        SPEC:
        - Starts the app, returns immediately: {"ok": bool, "status", "name", "message"}.
          status: "launching" (verification running), "online" (no way to verify,
          or already running), "error".
        - A background thread later emits the final status via on_event:
          {"type": "launch", "id", "name", "status": "online" | "failed"}.
        """
        app = self.get(app_id)
        if app is None:
            return {"ok": False, "status": "error", "name": app_id, "message": "Unknown app id."}
        name = app["name"]
        procs = app.get("processes") or []
        already = bool(procs) and any(p in self._running_names() for p in procs)
        try:
            if not IS_WINDOWS:
                raise RuntimeError("Launching needs Windows.")
            if app.get("appid"):
                subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app['appid']}"],
                                 creationflags=CREATE_NO_WINDOW)
            else:
                target = app["target"]
                args = app.get("args") or []
                if args:
                    subprocess.Popen([target, *args], cwd=str(Path(target).parent) if os.path.isabs(target) else None)
                elif is_admin() and target.lower() != "explorer.exe":
                    # Handing the file to Explorer starts it with normal
                    # (non-admin) rights, like double-clicking it would.
                    subprocess.Popen(["explorer.exe", target], creationflags=CREATE_NO_WINDOW)
                else:
                    os.startfile(target)  # type: ignore[attr-defined]
        except Exception as exc:
            log.error("Launch of %s failed: %s", name, exc)
            evt = {"type": "launch", "id": app_id, "name": name, "status": "failed", "message": str(exc)}
            self._on_event(evt)
            return {"ok": False, "status": "error", "name": name, "message": str(exc)}

        log.info("Launched %s (%s).", name, "already running - focusing" if already else "starting")
        if already or not procs:
            self._on_event({"type": "launch", "id": app_id, "name": name, "status": "online"})
            return {"ok": True, "status": "online", "name": name, "message": ""}

        self._on_event({"type": "launch", "id": app_id, "name": name, "status": "launching"})
        threading.Thread(target=self._verify, args=(app_id, name, procs),
                         name=f"verify-{app_id}", daemon=True).start()
        return {"ok": True, "status": "launching", "name": name, "message": ""}

    def _verify(self, app_id: str, name: str, procs: list[str]) -> None:
        deadline = time.monotonic() + self._verify_seconds
        while time.monotonic() < deadline:
            if any(p in self._running_names() for p in procs):
                log.info("%s is running.", name)
                self._on_event({"type": "launch", "id": app_id, "name": name, "status": "online"})
                return
            time.sleep(1.0)
        log.warning("%s did not start within %d s.", name, self._verify_seconds)
        self._on_event({"type": "launch", "id": app_id, "name": name, "status": "failed",
                        "message": "It didn't start."})

    # ── adding apps ────────────────────────────────────────────────────────────
    def add_interactive(self, category: str) -> dict[str, Any]:
        """
        SPEC:
        - Opens a Windows file picker (on top of everything) in a background
          thread; returns {"ok": True, "status": "dialog"} immediately, or
          {"ok": False, ...} if a picker is already open / category unknown.
        - When a file is chosen: adds it (source "user"), saves, emits
          {"type": "app_added", "name", "category"}. Cancel emits nothing.
        """
        with self._lock:
            if category not in {c["id"] for c in self._data["categories"]}:
                return {"ok": False, "status": "error", "message": "Unknown category."}
        if not self._dialog_lock.acquire(blocking=False):
            return {"ok": False, "status": "busy", "message": "A file picker is already open."}
        threading.Thread(target=self._dialog_thread, args=(category,), name="add-app", daemon=True).start()
        return {"ok": True, "status": "dialog", "message": ""}

    def _dialog_thread(self, category: str) -> None:
        try:
            path = _pick_program_file()
            if not path:
                return
            path = os.path.normpath(path)
            name = self._friendly_name(path)
            with self._lock:
                ids = {a["id"] for a in self._data["apps"]}
                base = _slug(name)
                aid, n = base, 2
                while aid in ids:
                    aid, n = f"{base}_{n}", n + 1
                procs = [os.path.basename(path).lower()] if path.lower().endswith(".exe") else []
                self._data["apps"].append({"id": aid, "name": name, "category": category,
                                           "target": path, "args": [], "processes": procs,
                                           "source": "user"})
            self.save()
            log.info("Added app '%s' (%s) to %s.", name, path, category)
            self._on_event({"type": "app_added", "id": aid, "name": name, "category": category})
        except Exception as exc:
            log.error("Add-app dialog failed: %s", exc)
            self._on_event({"type": "app_added", "name": "", "category": category,
                            "status": "failed", "message": str(exc)})
        finally:
            self._dialog_lock.release()

    @staticmethod
    def _friendly_name(path: str) -> str:
        """The program's own description (e.g. 'Steam') if it has one, else the file name."""
        stem = Path(path).stem
        if IS_WINDOWS and path.lower().endswith(".exe"):
            try:
                import win32api  # type: ignore

                lang, cp = win32api.GetFileVersionInfo(path, r"\VarFileInfo\Translation")[0]
                desc = win32api.GetFileVersionInfo(path, f"\\StringFileInfo\\{lang:04x}{cp:04x}\\FileDescription")
                if desc and str(desc).strip():
                    return str(desc).strip()[:28]
            except Exception:
                pass
        return stem[:28]


def ask_text(title: str, prompt: str, default: str = "") -> Optional[str]:
    """
    SPEC (v2.8):
    - Shows a small Windows "type a name" box and returns what was typed
      (stripped), or None if cancelled / empty / not on Windows.
    - Uses PowerShell's built-in InputBox, so it works even though Lively
      doesn't pass keyboard typing to the wallpaper.
    - Blocks until the box is closed - call it from a worker thread.
    """
    if not sys.platform.startswith("win"):
        return None
    def q(t: str) -> str:
        return "'" + t.replace("'", "''") + "'"
    script = (
        "[void][Reflection.Assembly]::LoadWithPartialName('Microsoft.VisualBasic');"
        f"[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
        f"[Microsoft.VisualBasic.Interaction]::InputBox({q(prompt)},{q(title)},{q(default)})"
    )
    try:
        out = subprocess.run(
            ["powershell.exe", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True, timeout=600, creationflags=0x08000000,
        )
        text = out.stdout.decode("utf-8", errors="replace").strip()
        return text or None
    except Exception as exc:
        log.error("Name box failed: %s", exc)
        return None


def _pick_program_file() -> Optional[str]:
    """
    SPEC:
    - Shows the standard Windows "Open" dialog (pywin32, no tkinter needed)
      filtered to programs and shortcuts. Returns the chosen path, or None if
      cancelled.
    - The helper runs in the background, and Windows doesn't let background
      programs pop windows in front of you. So a tiny invisible topmost
      window is created first, given focus with the Alt-key trick, and used
      as the dialog's owner - that puts the dialog on top.
    """
    if not IS_WINDOWS:
        raise RuntimeError("The file picker needs Windows.")
    import ctypes

    import win32con  # type: ignore
    import win32gui  # type: ignore

    owner = 0
    try:
        owner = win32gui.CreateWindowEx(
            win32con.WS_EX_TOPMOST | win32con.WS_EX_TOOLWINDOW, "STATIC", "Kill Mode",
            win32con.WS_POPUP, 0, 0, 1, 1, 0, 0, 0, None,
        )
        user32 = ctypes.windll.user32
        user32.keybd_event(0x12, 0, 0, 0)        # Alt down
        user32.keybd_event(0x12, 0, 0x0002, 0)   # Alt up
        win32gui.ShowWindow(owner, win32con.SW_SHOW)
        try:
            win32gui.SetForegroundWindow(owner)
        except Exception:
            pass
        try:
            path, _filter, _flags = win32gui.GetOpenFileNameW(
                hwndOwner=owner,
                Title="Kill Mode - choose a program to add",
                Filter="Programs and shortcuts\0*.exe;*.lnk;*.url\0All files\0*.*\0",
                Flags=win32con.OFN_EXPLORER | win32con.OFN_FILEMUSTEXIST | win32con.OFN_NODEREFERENCELINKS,
            )
            return path or None
        except win32gui.error:  # type: ignore[attr-defined]
            return None  # cancelled
    finally:
        if owner:
            try:
                win32gui.DestroyWindow(owner)
            except Exception:
                pass
