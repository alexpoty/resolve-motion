"""Subtitle styles made for one client: three styles, each with three roles (hook, main, accent).

Generated locally from the client's own colors and fonts, so it costs nothing and works offline; Claude
can replace them with its own through save_subtitle_styles. Drawn by hyperframes/subs.js.
"""
from __future__ import annotations

import hashlib
import random

from . import brand as bk

ROLES = ("hook", "main", "accent")
ALLOWED = {
    "font": ("text", "display"), "layout": ("line", "split", "stack", "poster", "single"),
    "enter": ("rise", "tilt", "blur", "drop", "whip", "wipe", "ink", "cut"), "pace": ("spoken", "phrase"),
    "align": ("left", "center", "right"), "key": ("none", "color", "block", "line", "marker"),
    "plate": ("none", "surface", "light", "accent"), "keyFont": ("text", "display"), "ink": ("light", "accent"),
    "leave": ("cut", "blur"),
}
NUMBERS = {"weight": (100, 900), "size": (0.5, 2.6), "tracking": (-0.08, 0.3), "lead": (0.8, 1.5), "keyScale": (0.8, 2.0),
           "dim": (0.3, 1.0), "radius": (0.0, 1.0), "y": (0.1, 0.9), "words": (1, 7)}
FLAGS = ("caps", "italic", "keyItalic")

# one family = one idea of how this client talks; main carries the video, hook opens it, accent hits key moments
FAMILIES = {
    "Editorial": {"main": {"enter": "rise", "key": "line", "weight": 650, "words": 4},
                  "hook": {"layout": "split", "size": 1.5, "enter": "rise", "key": "color"},
                  "accent": {"font": "display", "size": 1.7, "enter": "tilt", "key": "color", "words": 2}},
    "Ink": {"main": {"enter": "ink", "pace": "phrase", "key": "color", "weight": 700, "words": 5, "dim": 0.5},
            "hook": {"layout": "stack", "font": "display", "size": 1.8, "enter": "wipe", "lead": 0.98},
            "accent": {"size": 1.35, "enter": "blur", "key": "marker", "words": 3}},
    "Block": {"main": {"enter": "cut", "plate": "surface", "key": "color", "weight": 700, "size": 0.92, "words": 4},
              "hook": {"plate": "accent", "size": 1.35, "enter": "rise", "font": "display", "key": "block"},
              "accent": {"plate": "light", "size": 1.2, "enter": "whip", "key": "block", "words": 3}},
    "Pulse": {"main": {"layout": "single", "enter": "drop", "weight": 800, "size": 1.5, "caps": True, "key": "color", "words": 3},
              "hook": {"layout": "poster", "enter": "drop", "size": 1.35, "caps": True, "font": "display", "key": "color"},
              "accent": {"layout": "single", "size": 2.0, "enter": "drop", "key": "block", "caps": True, "words": 2}},
    "Marker": {"main": {"enter": "blur", "key": "marker", "weight": 750, "words": 4},
               "hook": {"layout": "poster", "enter": "tilt", "size": 1.25, "key": "marker", "font": "display"},
               "accent": {"size": 1.45, "enter": "wipe", "key": "block", "words": 3}},
    "Quiet": {"main": {"enter": "blur", "pace": "phrase", "key": "none", "weight": 600, "size": 0.86, "tracking": 0.0, "words": 5},
              "hook": {"font": "display", "size": 1.55, "enter": "blur", "layout": "line", "key": "color"},
              "accent": {"font": "display", "size": 1.45, "enter": "rise", "key": "line", "words": 3}},
    "Drive": {"main": {"enter": "whip", "key": "block", "weight": 800, "caps": True, "size": 0.95, "words": 3},
              "hook": {"layout": "stack", "enter": "whip", "size": 1.7, "caps": True, "font": "display", "lead": 0.95, "key": "block"},
              "accent": {"layout": "split", "size": 1.5, "enter": "drop", "key": "color", "caps": True, "words": 3}},
    "Column": {"main": {"enter": "rise", "align": "left", "key": "color", "weight": 700, "words": 4},
               "hook": {"layout": "stack", "align": "left", "size": 1.75, "enter": "rise", "font": "display", "lead": 0.96},
               "accent": {"layout": "split", "align": "left", "size": 1.45, "enter": "wipe", "key": "color", "words": 3}},
}
# what fits next to each other in one video set: something calm, something strong, something special
CALM, STRONG, SPECIAL = ("Editorial", "Ink", "Quiet", "Column"), ("Pulse", "Drive", "Block"), ("Marker", "Column", "Ink", "Block", "Editorial")


def clean(style: dict) -> dict:
    """Keep only known values, so a style can't break the drawing."""
    out = {"name": str(style.get("name") or "Style")[:28]}
    if style.get("note"):
        out["note"] = str(style["note"])[:160]
    for role in ROLES:
        r = {}
        for k, v in (style.get(role) or {}).items():
            if k in ALLOWED and v in ALLOWED[k]:
                r[k] = v
            elif k in FLAGS:
                r[k] = bool(v)
            elif k in NUMBERS and isinstance(v, (int, float)) and not isinstance(v, bool):
                lo, hi = NUMBERS[k]
                r[k] = type(v)(max(lo, min(hi, v))) if k in ("weight", "words") else round(max(lo, min(hi, float(v))), 3)
        out[role] = r
    return out


def signature(styles: list) -> tuple:
    return tuple(sorted(s["name"].split(" ")[0] for s in styles))


def _taken(work_dir: str, name: str) -> set:
    """Style sets other clients already have."""
    out = set()
    for other in bk.list_brands(work_dir):
        if other != name and bk.is_saved(work_dir, other):
            st = (bk.load(work_dir, other).get("subtitles") or {}).get("styles")
            if st:
                out.add(signature(st))
    return out


def generate(kit: dict, taken: set = frozenset(), again: int = 0) -> list:
    """Three different styles from the client's name, colors and fonts. again: another take."""
    c, f = kit.get("colors", {}), kit.get("fonts", {})
    seed = f"{kit.get('name')}|{c.get('accent')}|{c.get('surface')}|{(f.get('sans') or {}).get('family')}|{again}"
    rnd = random.Random(int(hashlib.sha1(seed.encode()).hexdigest()[:12], 16))
    names = None
    for _ in range(40):
        a, b = rnd.choice(CALM), rnd.choice(STRONG)
        cand = [a, b, rnd.choice([x for x in SPECIAL if x not in (a, b)])]
        names = names or cand
        if tuple(sorted(cand)) not in taken:
            names = cand
            break
    one_font = (f.get("display") or {}).get("family") in (None, (f.get("sans") or {}).get("family"))
    out = []
    for n in names:
        st = {"name": n, **{r: dict(FAMILIES[n][r]) for r in ROLES}}
        m = st["main"]
        m["size"] = round(m.get("size", 1) * rnd.uniform(0.94, 1.08), 2)
        m["tracking"] = round(m.get("tracking", -0.02) + rnd.uniform(-0.012, 0.006), 3)
        if kit.get("text", {}).get("case") == "upper":
            m["caps"] = True
        if m.get("plate") or st["hook"].get("plate"):
            st_radius = min(0.5, float(kit.get("shape", {}).get("pill_radius", 0.4)) * 0.6)
            for r in ROLES:
                st[r]["radius"] = round(st_radius, 2)
        if n in ("Editorial", "Quiet", "Marker") and rnd.random() < 0.5:
            st["accent"]["keyFont"] = "display"
        if one_font:  # one typeface: contrast comes from weight and size
            st["hook"]["weight"] = 850
            st["accent"]["weight"] = 850
        out.append(clean(st))
    return out


def for_client(work_dir: str, name: str, again: bool = False) -> dict:
    """The client's saved styles; made and saved on first use (or once more with again=True)."""
    kit = bk.load(work_dir, name)
    cur = kit.get("subtitles") or {}
    if cur.get("styles") and not again:
        return cur
    take = int(cur.get("take", -1)) + 1
    new = {"styles": generate(kit, _taken(work_dir, name), take), "active": 0, "take": take, "by": "motion"}
    return store(work_dir, name, new)


def store(work_dir: str, name: str, subs: dict) -> dict:
    if not bk.is_saved(work_dir, name):
        raise ValueError("Choose or save a client first: subtitle styles belong to a client")
    subs = {**subs, "styles": [clean(s) for s in subs["styles"]]}
    subs["active"] = max(0, min(len(subs["styles"]) - 1, int(subs.get("active", 0))))
    bk.save(work_dir, name, {"subtitles": subs})
    return subs


def active_style(work_dir: str, name: str | None = None) -> dict | None:
    name = name or bk.active_name(work_dir)
    if not bk.is_saved(work_dir, name):
        return None
    subs = for_client(work_dir, name)
    return subs["styles"][subs.get("active", 0)] if subs.get("styles") else None


def pick(work_dir: str, wanted: str | None) -> dict | None:
    """A style of the active client by name (case-insensitive); None = its active style."""
    name = bk.active_name(work_dir)
    if not wanted:
        return active_style(work_dir, name)
    if bk.is_saved(work_dir, name):
        for s in for_client(work_dir, name)["styles"]:
            if s["name"].lower() == wanted.lower():
                return s
    fam = next((n for n in FAMILIES if n.lower() == wanted.lower()), None)
    return clean({"name": fam, **FAMILIES[fam]}) if fam else None


def phrases(words: list, style: dict, t0: float, hook_end: float, accents: list, keys: set) -> list:
    """Cut speech into phrases. A word is a key word when it has "key" or its text is in keys. accents: [[start, end], ...] moments that use the accent role.
    words: [{word|text, start, end}] in timeline seconds; the result is relative to t0."""
    def role(w):
        if w["start"] < hook_end:
            return "hook"
        return "accent" if any(a <= (w["start"] + w["end"]) / 2 < b for a, b in accents) else "main"

    def text(w):
        return str(w.get("word", w.get("text", ""))).strip()

    limit = {r: int({**{"words": 4}, **style.get("main", {}), **({"words": 6} if r == "hook" else {}), **style.get(r, {})}["words"]) for r in ROLES}
    # 1. natural pieces: a pause, the end of a sentence, a comma
    pieces, cur = [], []
    for w in words:
        if not text(w):
            continue
        if cur and (w["start"] - cur[-1]["end"] > 0.6 or text(cur[-1])[-1:] in ".!?…"
                    or (text(cur[-1])[-1:] in ",;:" and len(cur) >= 2)):
            pieces.append(cur)
            cur = []
        cur.append(w)
    if cur:
        pieces.append(cur)
    # a role changes inside a sentence only if both parts keep at least two words; else the longer part decides
    parts = []
    for p in pieces:
        runs = []
        for w in p:
            if runs and runs[-1][0] == role(w):
                runs[-1][1].append(w)
            else:
                runs.append((role(w), [w]))
        if any(len(r[1]) < 2 for r in runs):
            runs = [(max(runs, key=lambda r: len(r[1]))[0], p)]
        parts += runs
    # 2. a long piece is cut evenly, so no word is left alone on the screen
    groups = []
    for r, p in parts:
        n = -(-len(p) // limit[r])
        k, extra = divmod(len(p), n)
        i = 0
        for j in range(n):
            step = k + (1 if j < extra else 0)
            groups.append((r, p[i:i + step]))
            i += step
    out = []
    for i, (kind, g) in enumerate(groups):
        nxt = groups[i + 1][1][0]["start"] if i + 1 < len(groups) else g[-1]["end"] + 0.4
        end = min(nxt, g[-1]["end"] + 0.6)
        out.append({"start": round(g[0]["start"] - t0, 3), "end": round(max(end, g[0]["start"] + 0.2) - t0, 3), "role": kind,
                    "words": [{"t": text(w).rstrip(",.;:"), "start": round(w["start"] - t0, 3), "end": round(w["end"] - t0, 3),
                               **({"key": True} if w.get("key") or text(w).lower().strip(".,!?:;…\"'") in keys else {})} for w in g]})
    return out
