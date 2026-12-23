"""Brand kits: one JSON per client with fonts, colors, shapes and motion style.

Stored in <WORK_DIR>/brands/<name>.json. Every explainer template reads the
active kit, and any template argument can still override it.
"""
from __future__ import annotations

import copy
import json
import os
import re
import sys

DEFAULT = {
    "name": "clean_pills",
    "description": "Light grid background, dark capsules, white sans text, gold accent",
    "fonts": {
        "sans": {"family": "Helvetica Neue", "style": "Bold"},
        "sans_regular": {"family": "Helvetica Neue", "style": "Medium"},
        "display": {"family": "Didot", "style": "Bold"},   # big serif hook words
    },
    "colors": {
        "background": "#F5F5F7",
        "grid": "#E0E0E0",
        "surface": "#121214",      # pills / cards
        "surface_opacity": 0.9,
        "text": "#FFFFFF",
        "text_dark": "#111111",
        "accent": "#F5C518",       # highlighted words
        "accent2": "#3DDC84",
        "palette": ["#4E6E42", "#D35400", "#4A6A8A", "#8E44AD"],  # list pills
        "alert": "#E74C3C",
    },
    "shape": {
        "pill_radius": 1.0,        # 1 = full capsule
        "card_radius_px": 36,
        "pad_x_px": 34,
        "pad_y_px": 18,
        "border_px": 0,
        "border_color": "#F5C518",
        "shadow": 0.35,            # 0 = no shadow
    },
    "text": {
        "size_px": 64,             # caption text height (em) in px at 1080 wide
        "big_size_px": 260,
        "case": "as_is",           # as_is | upper | lower
        "tracking": 1.0,
    },
    "motion": {
        "in": "premium",           # premium | smooth | slide_up | fade | spring
        "out": "fade",             # fade | slide_down | shrink
        "in_frames": 9,
        "out_frames": 6,
        "stagger_sec": 0.12,
    },
    "layout": {
        "caption_y": 0.78,         # 0 bottom .. 1 top
        "safe_x": 0.07,
        "speaker_card": {"x": 0.5, "y": 0.5, "scale": 0.78, "radius_px": 40},
    },
    "calibration": {"em_per_size": 1.0},  # Text+ Size -> em height as a fraction of frame width
}

# Ready-made looks (from reference reels). Saved kits override presets with the same name.
PRESETS = {
    "editorial_red": {"description": "Light minimal studio, near-black text, crimson keyword",
        "fonts": {"sans": {"family": "Helvetica Neue", "style": "Bold"}, "display": {"family": "Didot", "style": "Bold"}},
        "colors": {"background": "#F4F4F4", "grid": "#E6E6E6", "surface": "#111111", "surface_opacity": 0.92,
                   "text": "#FFFFFF", "text_dark": "#111111", "accent": "#E11D2A",
                   "palette": ["#E11D2A", "#111111", "#6B6B6B"]},
        "shape": {"card_radius_px": 28, "shadow": 0.25}, "motion": {"in": "premium", "in_frames": 8}},
    "dark_neon": {"description": "Dark moody, white text, neon lime accent, glass cards",
        "fonts": {"sans": {"family": "Helvetica Neue", "style": "Bold"}, "display": {"family": "Helvetica Neue", "style": "Condensed Black"}},
        "colors": {"background": "#0A0A0A", "grid": "#161616", "surface": "#FFFFFF", "surface_opacity": 0.12,
                   "text": "#FFFFFF", "text_dark": "#0A0A0A", "accent": "#EAF832",
                   "palette": ["#EAF832", "#3DDC84", "#FFFFFF"]},
        "shape": {"card_radius_px": 26, "shadow": 0.0, "border_px": 2, "border_color": "#5A5A5A"},
        "motion": {"in": "premium", "in_frames": 9}},
    "tech_blue": {"description": "Deep navy, electric cyan glow, coral warnings",
        "fonts": {"sans": {"family": "Helvetica Neue", "style": "Medium"}, "display": {"family": "Helvetica Neue", "style": "Bold"}},
        "colors": {"background": "#0B1B3A", "grid": "#132A55", "surface": "#0F274D", "surface_opacity": 0.85,
                   "text": "#FFFFFF", "text_dark": "#081226", "accent": "#38BDF8", "alert": "#F43F5E",
                   "palette": ["#38BDF8", "#0284C7", "#F43F5E"]},
        "shape": {"card_radius_px": 24, "shadow": 0.3, "border_px": 2, "border_color": "#38BDF8"},
        "motion": {"in": "premium", "in_frames": 10}},
    "sage_creator": {"description": "Olive/sage backdrop, heavy geometric white type, cream accents",
        "fonts": {"sans": {"family": "Futura", "style": "Bold"}, "display": {"family": "Futura", "style": "Bold"}},
        "colors": {"background": "#55634E", "grid": "#5E6C57", "surface": "#F5EBE1", "surface_opacity": 1.0,
                   "text": "#2B2B2B", "text_dark": "#2B2B2B", "accent": "#FFFFFF",
                   "palette": ["#F5EBE1", "#D9C7B0", "#FFFFFF"]},
        "shape": {"card_radius_px": 22, "shadow": 0.2}, "motion": {"in": "premium", "in_frames": 8}},
}

_SAFE = re.compile(r"^[\w\- ]{1,60}$")


def _dir(work_dir: str) -> str:
    d = os.path.join(work_dir, "brands")
    os.makedirs(d, exist_ok=True)
    return d


def deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


CLIENT_KEYS = ("accent", "onAccent", "textFont", "accentFont")


def is_client(work_dir: str) -> bool:
    """A real client card is active (not the default / a built-in style)."""
    return active_name(work_dir) not in (DEFAULT["name"], *PRESETS)


def reel_for_kit(work_dir: str, spec: dict) -> dict:
    """Reel spec for drafts: with a client active, the client's colors + fonts win over the reel's."""
    theme = dict(spec.get("theme") or {})
    if is_client(work_dir):
        for k in CLIENT_KEYS:
            theme.pop(k, None)
    return {"base": spec.get("base", "trend"), "theme": theme}


def list_brands(work_dir: str) -> list:
    d = _dir(work_dir)
    names = sorted(f[:-5] for f in os.listdir(d) if f.endswith(".json") and not f.startswith("_"))
    return sorted(set(names) | {DEFAULT["name"]} | set(PRESETS))


def load(work_dir: str, name: str | None = None) -> dict:
    d = _dir(work_dir)
    if name is None:
        p = os.path.join(d, "_active.txt")
        name = open(p, encoding="utf-8").read().strip() if os.path.exists(p) else DEFAULT["name"]
    path = os.path.join(d, f"{name}.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return deep_merge(DEFAULT, json.load(fh))
    if name == DEFAULT["name"]:
        return copy.deepcopy(DEFAULT)
    if name in PRESETS:
        return deep_merge(DEFAULT, {**PRESETS[name], "name": name})
    raise KeyError(f"Brand kit '{name}' not found. Available: {list_brands(work_dir)}")


def save(work_dir: str, name: str, settings: dict, base: str | None = None) -> dict:
    if not _SAFE.match(name):
        raise ValueError("Brand name: letters, digits, space, - and _ only")
    start = load(work_dir, base) if base else (load(work_dir, name) if name in list_brands(work_dir) else DEFAULT)
    if base and base != name:
        start.pop("subtitles", None)  # subtitle styles are made for one client only
    kit = deep_merge(start, settings)
    kit["name"] = name
    with open(os.path.join(_dir(work_dir), f"{name}.json"), "w", encoding="utf-8") as fh:
        json.dump(kit, fh, ensure_ascii=False, indent=2)
    return kit


def is_saved(work_dir: str, name: str) -> bool:
    return os.path.exists(os.path.join(_dir(work_dir), f"{name}.json"))


def active_name(work_dir: str) -> str:
    p = os.path.join(_dir(work_dir), "_active.txt")
    return open(p, encoding="utf-8").read().strip() if os.path.exists(p) else DEFAULT["name"]


def delete(work_dir: str, name: str) -> bool:
    """Remove a saved client. Built-in looks can't be removed (a saved override of one is)."""
    path = os.path.join(_dir(work_dir), f"{name}.json")
    if not os.path.exists(path):
        return False
    os.remove(path)
    set_niche(work_dir, name, None)
    if active_name(work_dir) == name:
        with open(os.path.join(_dir(work_dir), "_active.txt"), "w", encoding="utf-8") as fh:
            fh.write(DEFAULT["name"])
    return True


def rename(work_dir: str, old: str, new: str) -> dict:
    if not _SAFE.match(new):
        raise ValueError("Client name: letters, digits, space, - and _ only")
    if new.lower() in {b.lower() for b in list_brands(work_dir)} and new.lower() != old.lower():
        raise ValueError(f"A client called '{new}' already exists")
    kit = load(work_dir, old)
    kit["name"] = new
    was_active = active_name(work_dir) == old
    old_path = os.path.join(_dir(work_dir), f"{old}.json")
    new_path = os.path.join(_dir(work_dir), f"{new}.json")
    tmp = new_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(kit, fh, ensure_ascii=False, indent=2)
    if os.path.exists(old_path) and new != old:  # remove first: on macOS "anna" and "Anna" are the same file
        os.remove(old_path)
    os.replace(tmp, new_path)
    known = niche(work_dir, old)
    if known and new != old:
        set_niche(work_dir, new, known)
        set_niche(work_dir, old, None)
    if was_active:
        activate(work_dir, new)
    return kit


# What is known about a client's niche (Brief). Apart from the kit: the kit is part of every preview's cache key.
def _niches(work_dir: str) -> dict:
    try:
        with open(os.path.join(_dir(work_dir), "_niche.json"), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def niche(work_dir: str, name: str) -> dict:
    return dict(_niches(work_dir).get(name) or {})


def set_niche(work_dir: str, name: str, new: dict | None) -> None:
    d = _niches(work_dir)
    if new:
        d[name] = new
    elif d.pop(name, None) is None:
        return
    path = os.path.join(_dir(work_dir), "_niche.json")
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=2)
    os.replace(path + ".tmp", path)


def activate(work_dir: str, name: str) -> dict:
    kit = load(work_dir, name)
    with open(os.path.join(_dir(work_dir), "_active.txt"), "w", encoding="utf-8") as fh:
        fh.write(name)
    return kit


# ------------------------------------------------------------------ fonts
FONT_DIRS = {
    "darwin": ["/System/Library/Fonts", "/System/Library/Fonts/Supplemental", "/Library/Fonts",
               os.path.expanduser("~/Library/Fonts")],
    "win32": [os.path.expandvars(r"%WINDIR%\Fonts"),
              os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Windows\Fonts")],
}.get(sys.platform, ["/usr/share/fonts", os.path.expanduser("~/.fonts"),
                     os.path.expanduser("~/.local/share/fonts")])

_font_index: dict | None = None


def font_index() -> dict:
    """{(family, style): path} for installed fonts (needs Pillow for names)."""
    global _font_index
    if _font_index is not None:
        return _font_index
    idx = {}
    try:
        from PIL import ImageFont
    except ImportError:
        ImageFont = None
    for d in FONT_DIRS:
        for dp, _dn, fns in os.walk(d):
            for fn in fns:
                if not fn.lower().endswith((".ttf", ".otf", ".ttc")):
                    continue
                p = os.path.join(dp, fn)
                if ImageFont is None:
                    idx[(os.path.splitext(fn)[0], "Regular")] = (p, 0)
                    continue
                for i in range(8 if fn.lower().endswith(".ttc") else 1):
                    try:
                        f = ImageFont.truetype(p, 20, index=i)
                    except Exception:
                        break
                    fam, sty = f.getname()
                    idx.setdefault((fam, sty), (p, i))
    _font_index = idx
    return idx


def find_fonts(query: str = "", limit: int = 60) -> list:
    q = query.lower()
    fams = {}
    for fam, sty in font_index():
        if q in fam.lower():
            fams.setdefault(fam, []).append(sty)
    return [{"family": f, "styles": sorted(s)} for f, s in sorted(fams.items())][:limit]


class TextMeasure:
    """Width of a string in em units for a font; falls back to an estimate."""

    def __init__(self):
        self._cache = {}

    def _font(self, family: str, style: str):
        key = (family, style)
        if key in self._cache:
            return self._cache[key]
        f = None
        try:
            from PIL import ImageFont
            idx = font_index()
            hit = idx.get(key) or next((v for (fa, st), v in idx.items()
                                        if fa.lower() == family.lower() and st.lower() == style.lower()), None) \
                or next((v for (fa, _), v in idx.items() if fa.lower() == family.lower()), None)
            if hit:
                f = ImageFont.truetype(hit[0], 200, index=hit[1])
        except Exception:
            f = None
        self._cache[key] = f
        return f

    def width_em(self, text: str, family: str, style: str) -> float:
        f = self._font(family, style)
        if f is not None:
            return f.getlength(text) / 200.0
        bold = any(w in style.lower() for w in ("bold", "black", "heavy"))
        return sum(0.28 if c == " " else (0.62 if bold else 0.56) * (1.15 if c.isupper() else 1.0)
                   for c in text)


MEASURE = TextMeasure()
