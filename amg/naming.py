"""One short scheme for timeline names: <project>[_<PART>]_<STAGE>[_<EXTRA>][_V2],
for example Patella_A_ROLL_SELECTS, Patella_A_ROLL_SELECTS_FX3, Patella_ROUGH_CUT."""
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


def short_name() -> str:
    """The project's short name: typed by the user, else made from the name of the video project's folder."""
    p = projects.active()
    if not p or p.get("missing"):
        return shorten(rb.project().GetName())
    if p.get("short"):
        return p["short"]
    from . import intake
    root = intake.media_folder(p["folder"], intake._load(p["folder"]))
    own = shorten(p["name"])
    generic = own == "Project" or re.fullmatch(r"(?i)timeline[ _]?\d*", p["name"].strip())
    return shorten(os.path.basename(root)) if generic and intake._structured(root) else own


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


def timeline_name(stage: str, part: str = "", extra: str = "") -> str:
    """A free name for a new timeline."""
    if stage not in STAGES:
        raise ValueError(f"stage must be one of {', '.join(STAGES)}")
    part, extra = (re.sub(r"[^\w]+", "_", x or "").strip("_").upper() for x in (part, extra))
    base = "_".join(x for x in (short_name(), part, stage, extra) if x)
    taken, name, n = {x.casefold() for x in timeline_names()}, base, 2
    while name.casefold() in taken:
        name, n = f"{base}_V{n}", n + 1
    return name
