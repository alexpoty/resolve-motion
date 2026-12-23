"""Checklist of a video project, from the empty Resolve project to the export.

Steps the hub can see tick themselves; any step can also be ticked by hand (then it stays ticked until unticked).
A step seen done stays done while Resolve is closed. Saved in checklist.json next to the project file.
"""
from __future__ import annotations

import os
import re
import time

from . import brief, intake, naming, projects
from . import resolve_bridge as rb

# id, group, title, hint
STEPS = [
    ("brief", "Before the shoot", "Brief", "Goal, audience and the one thought. Skip it when nothing has to be written"),
    ("script", "Before the shoot", "Script", "Written by hand or by Claude"),
    ("filmed", "Before the shoot", "Shot list is filmed", "Tick the shots in Brief while filming"),
    ("folder", "Start", "Folder preset is in place", "Copy your folder preset and choose it here"),
    ("project", "Start", "Resolve project is open", "Create or open this video's project in Resolve"),
    ("bins", "Start", "Structure is created in Resolve", "Press Create structure: the bins repeat your folders"),
    ("format", "Start", "Resolution and frame rate", "Set them before the first timeline: the frame rate is locked after that"),
    ("color", "Start", "Color management", "Project Settings > Color Management: check color science and timeline space"),
    ("cache", "Start", "Resolve cache is in the project folder", "Otherwise cache files pile up in Movies"),
    ("dropped", "Footage", "Source files are dropped in", "Into the project folder or into Resolve, in any order"),
    ("sorted", "Footage", "Source files are sorted", "Press Sort files"),
    ("imported", "Footage", "Source files are in Resolve", "They are added to the matching bins after sorting"),
    ("backup", "Footage", "Source files have a second copy", "On another disk or in the cloud"),
    ("sync", "Footage", "Sound is synced", "Skip it when the camera sound is used"),
    ("selects", "Edit", "Selects", "A timeline with SELECTS in its name"),
    ("assembly", "Edit", "Assembly", "A timeline with ASSEMBLY in its name"),
    ("rough", "Edit", "Rough cut", "A timeline with ROUGH_CUT in its name"),
    ("music", "Edit", "Music is in the project", "Music Grabber puts it there"),
    ("final", "Edit", "Final cut", "A timeline with FINAL_CUT in its name"),
    ("graphics", "Finish", "Graphics and subtitles", ""),
    ("grade", "Finish", "Color grade", ""),
    ("mix", "Finish", "Sound mix and loudness", ""),
    ("review", "Finish", "Client approved it", ""),
    ("export", "Finish", "Export is in the exports folder", "07_EXPORTS"),
]
OPTIONAL = {"brief", "script", "filmed"}  # never the next step until the brief is started: many videos come with footage only
FULL_ONLY = {"assembly", "rough"}  # stages of a big project; a simple video is one timeline, ticked by hand
IDS = {s[0] for s in STEPS}
_COLOR = {"davinciYRGB": "DaVinci YRGB", "davinciYRGBColorManaged": "DaVinci YRGB Color Managed",
          "davinciYRGBColorManagedv2": "DaVinci YRGB Color Managed", "acescct": "ACEScct", "acescc": "ACEScc"}
CACHE_KEY = "perfCacheClipsLocation"
_facts = {"at": 0.0, "key": None, "data": {}}


def _file(folder: str) -> str:
    return os.path.join(folder, projects.meta_dir(folder), "checklist.json")


def cache_dir(folder: str) -> str:
    return os.path.join(folder, projects.meta_dir(folder), "cache", "resolve")


def _setting(p, key: str) -> str:
    try:
        v = p.GetSetting(key)
    except Exception:
        v = None
    return v if isinstance(v, str) else str(v) if isinstance(v, (int, float)) else ""


def _inside(path: str, folder: str) -> bool:
    return bool(path) and (intake._key(path) + os.sep).startswith(intake._key(folder) + os.sep)


def _resolve_facts(p: dict, root: str) -> dict:
    """What Resolve reports, asked at most every 15 s. {} while it is closed or another project is open."""
    key = (p["id"], root)
    if _facts["key"] == key and time.time() - _facts["at"] < 15:
        return _facts["data"]
    data = {}
    try:
        if intake._right_resolve_project(p):
            rp = rb.project()
            w, h, f = (_setting(rp, k) for k in ("timelineResolutionWidth", "timelineResolutionHeight", "timelineFrameRate"))
            data = {"name": rp.GetName(), "format": f"{w}×{h}, {f} fps" if w and h and f else "",
                    "color": _COLOR.get(_setting(rp, "colorScienceMode"), _setting(rp, "colorScienceMode")),
                    "cache": _setting(rp, CACHE_KEY), "timelines": naming.timeline_names(),
                    "bins_missing": intake.bins_missing(p, root)}
    except Exception:
        data = {}
    _facts.update(at=time.time(), key=key, data=data)
    return data


def _has_file(folders: list, exts: set) -> bool:
    for top in folders:
        for _, dirs, names in os.walk(top):
            dirs[:] = [x for x in dirs if not x.startswith(".")]
            if any(os.path.splitext(n)[1].lower() in exts and not n.startswith(".") for n in names):
                return True
    return False


def state() -> dict:
    p = projects.active()
    if not p or p.get("missing"):
        return {"steps": [], "short": None}
    d = intake._load(p["folder"])
    root = intake.media_folder(p["folder"], d)
    ok = os.path.isdir(root)
    r = _resolve_facts(p, root)
    stages = {naming.stage_of(n) for n in r.get("timelines", [])}
    tops = intake._top_folders(root) if ok else []
    loose = len(intake._dropped(root)) if ok else 0
    waiting = sum(not q.get("error") for q in d["queue"])
    failed = len(d["queue"]) - waiting
    exports = [t for t in tops if intake._plain(os.path.basename(t)) == "exports"]
    music = intake.target_for("music", root, d) if ok else ""
    in_cache = _inside(r.get("cache", ""), p["folder"]) or _inside(r.get("cache", ""), root)
    auto = {"folder": ok and intake._structured(root), "project": bool(r), "cache": in_cache, "bins": intake._structured(root) and r.get("bins_missing") == 0,
            "dropped": bool(d["batches"]) or loose > 0 or ok and _has_file([intake.target_for("video", root, d)], intake.VIDEO),
            "sorted": ok and bool(d["batches"]) and not loose, "imported": bool(d["batches"]) and not d["queue"],
            "selects": "SELECTS" in stages, "assembly": "ASSEMBLY" in stages, "rough": "ROUGH_CUT" in stages, "final": "FINAL_CUT" in stages,
            "music": _has_file([music], intake.AUDIO) if music else False, "export": _has_file(exports, intake.VIDEO)}
    b = brief.progress()
    auto.update(brief=b["brief"], script=b["scripts"] > 0, filmed=b["shots"] > 0 and b["filmed"] == b["shots"])
    needs_resolve = {"project", "cache", "bins", "selects", "assembly", "rough", "final"}
    info = {"script": f"{b['scripts']} written" if b["scripts"] else None, "filmed": f"{b['filmed']} of {b['shots']} filmed" if b["shots"] else None,
            "project": r.get("name"), "format": r.get("format"), "color": r.get("color"),
            "bins": f"{r['bins_missing']} missing" if r.get("bins_missing") else None, "sorted": f"{loose} to sort" if loose else None,
            "imported": f"{waiting} waiting for Resolve" if waiting else f"{failed} not taken by Resolve" if failed else None}
    f = _file(p["folder"])
    saved = projects._read(f, {})
    seen, hand = dict(saved.get("seen", {})), saved.get("hand", {})
    for k, v in auto.items():
        if r or k not in needs_resolve:
            seen[k] = bool(v)
    full = bool(saved.get("full"))
    if seen != saved.get("seen", {}):
        projects._write(f, {**saved, "seen": seen})
    steps = [{"id": i, "group": g, "title": t, "hint": h, "auto": i in auto, "done": bool(seen.get(i) or hand.get(i)),
              "by_hand": bool(hand.get(i)), "info": info.get(i), "optional": i in OPTIONAL and (i == "filmed" or not b["started"])} for i, g, t, h in STEPS if full or i not in FULL_ONLY]
    if not full:
        s = next(s for s in steps if s["id"] == "final")
        s.update(title="Edit is done", hint="One timeline, named the way you usually do")
    return {"steps": steps, "full": full, "done": sum(s["done"] for s in steps), "short": naming.short_name(), "stages": list(naming.STAGES)}


def tick(step: str, on: bool) -> None:
    p = intake._open_project()
    if step not in IDS:
        raise intake.IntakeError("Unknown step")
    with intake.LOCK:
        saved = projects._read(_file(p["folder"]), {})
        hand = {**saved.get("hand", {})}
        if on:
            hand[step] = time.strftime("%Y-%m-%d %H:%M")
        else:
            hand.pop(step, None)
        projects._write(_file(p["folder"]), {**saved, "hand": hand})


def set_full(on: bool) -> None:
    p = intake._open_project()
    with intake.LOCK:
        projects._write(_file(p["folder"]), {**projects._read(_file(p["folder"]), {}), "full": bool(on)})


def use_project_cache() -> dict:
    """Point the open Resolve project's cache into the hub's folder of this project. Old cache files stay."""
    p = intake._open_project()
    if not intake._right_resolve_project(p):
        raise intake.IntakeError("Another project is open in Resolve. Open this video's project there first.")
    rp, path = rb.project(), cache_dir(p["folder"])
    before = _setting(rp, CACHE_KEY)
    os.makedirs(path, exist_ok=True)
    try:
        rp.SetSetting(CACHE_KEY, path)
    except Exception:
        pass
    _facts["at"] = 0.0
    if not projects._same(_setting(rp, CACHE_KEY) or "/", path):  # trust what Resolve reports, not the call
        intake._drop_empty(path)
        raise intake.IntakeError("Resolve did not accept it from here. Set it by hand: Project Settings > Master Settings > "
                                 f"Working Folders > Cache files location: {path}")
    return {"cache": path, "before": before}
