"""One short scheme for timeline names: <project>[_<PART>]_<STAGE>[_<EXTRA>][_V2],
for example WorldGym_A_ROLL_SELECTS, WorldGym_A_ROLL_SELECTS_FX3 (project), Patella_ROUGH_CUT (video in it).
A simple video keeps the one timeline the user names by hand."""
from __future__ import annotations

import os
import re

from . import projects
from . import resolve_bridge as rb

STAGES = ("MAIN", "RAW", "SELECTS", "ASSEMBLY", "ROUGH_CUT", "FINAL_CUT")
_DATE = r"\d{1,4}[.\-/]\d{1,2}[.\-/]\d{1,4}|(?<!\d)(?:19|20)\d\d(?!\d)"


def shorten(name: str) -> str:
    """[46]_BrandonHibbs_EliteHP_2026 -> BrandonHibbs, 08-01-2027-Patella tendon rehab -> Patella"""
    s = re.sub(_DATE, " ", re.sub(r"^\s*[\[(#]\s*\d+\s*[\])]?", " ", name))
    words = [w for w in re.split(r"[\s_\-]+", re.sub(r"[^\w\s\-]", " ", s)) if w]
    out = words[:1]
    for w in words[1:]:  # "Reel 3", "Dr Smith"
        if not (w.isdigit() or len("_".join(out)) < 4):
            break
        out.append(w)
    return "_".join(out)[:40] or "Project"


def parse_folder(name: str) -> dict | None:
    """The user's project folders: [49]_BrandonHibbs_WorldGym_2026 -> client BrandonHibbs, topic WorldGym."""
    m = re.fullmatch(r"\s*(?:[\[(#]\s*\d+\s*[\])]?|\d+(?=_))[\s_]*(.+)", name)
    if not m:
        return None
    words = [w for w in re.split(r"[\s_]+", m[1]) if w]
    if len(words) > 1 and re.fullmatch(r"[A-Za-z]*(?:19|20)\d\d", words[-1]):  # 2026, Jan2026
        words.pop()
    return {"client": words[0], "topic": "_".join(words[1:])} if len(words) > 1 else None


def _root_name(p: dict) -> str:
    from . import intake
    return os.path.basename(intake.media_folder(p["folder"], intake._load(p["folder"])))


def short_name() -> str:
    """The project's short name: typed by the user, else the topic in its folder's name, else from the project's name."""
    p = projects.active()
    if not p or p.get("missing"):
        return shorten(rb.project().GetName())
    if p.get("short"):
        return p["short"]
    info = parse_folder(_root_name(p))
    return re.sub(r"[^\w]+", "_", info["topic"])[:40] if info else shorten(p["name"])


def suggest(path: str) -> dict:
    """For the new project form, from the picked folder's name: client, short project name, and the saved
    client card of that name."""
    from . import brand as bk
    info = parse_folder(os.path.basename(projects.video_root(path))) or {}
    def flat(x):
        return re.sub(r"[\W_]+", "", x).casefold()
    card = next((n for n in bk.list_brands(rb.WORK_DIR) if bk.is_saved(rb.WORK_DIR, n) and flat(n) == flat(info["client"])), None) if info else None
    return {"client": info.get("client"), "short": info.get("topic"), "card": card}


def set_short_name(name: str) -> str:
    """Empty: back to the automatic one. Timelines that exist keep their names."""
    projects.update(short=re.sub(r"[^\w]+", "_", name or "").strip("_")[:40] or None)
    return short_name()


def _tokens(name: str) -> str:
    return "_" + re.sub(r"[^A-Z0-9]+", "_", name.upper()).strip("_") + "_"


def stage_of(name: str) -> str | None:
    """Stage told by a timeline's name, also when it was named by hand ("Patel final cut")."""
    t = _tokens(name)
    return next((s for s in ("FINAL_CUT", "ROUGH_CUT", "ASSEMBLY", "SELECTS", "RAW", "MAIN") if f"_{s}_" in t), None)


def timeline_names() -> list:
    p = rb.project()
    tls = [p.GetTimelineByIndex(i) for i in range(1, int(p.GetTimelineCount() or 0) + 1)]
    return [t.GetName() for t in tls if t]


def video_name(timeline: str) -> str:
    """Short name of one video of the project, told by its timeline: "08-01-2027-Patella tendon rehab" and
    Patella_ROUGH_CUT_V2 -> Patella. Timelines that hold the project's footage (RAW, SELECTS) -> the project's name."""
    if stage_of(timeline) in ("RAW", "SELECTS"):
        return short_name()
    own = re.sub(r"(?i)[\s_-]+(?:main|assembly|rough[\s_-]?cut|final[\s_-]?cut)(?:[\s_-]*v?\d+)?$", "", timeline)
    return short_name() if re.fullmatch(r"(?i)timeline[ _]?\d*", own.strip()) else shorten(own)


def timeline_name(stage: str, part: str = "", extra: str = "", short: str = "") -> str:
    """A free name for a new timeline. short: instead of the project's name, for one video of several."""
    if stage not in STAGES:
        raise ValueError(f"stage must be one of {', '.join(STAGES)}")
    part, extra = (re.sub(r"[^\w]+", "_", x or "").strip("_").upper() for x in (part, extra))
    base = "_".join(x for x in (re.sub(r"[^\w]+", "_", short).strip("_")[:40] or short_name(), part, stage, extra) if x)
    taken, name, n = {x.casefold() for x in timeline_names()}, base, 2
    while name.casefold() in taken:
        name, n = f"{base}_V{n}", n + 1
    return name
