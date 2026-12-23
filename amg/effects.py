"""Effects the AI can add: to a graphic (hyperframes/fx.js) or to the footage itself (hyperframes/shot.js).

An effect on the footage is a short clip made of the video's own frames, like a transition, so the user's cut and
grading stay as they are and the effect can be deleted like any other graphic.
"""
from __future__ import annotations

import re

from . import resolve_bridge as rb

# kind: (seconds it lasts by default, what it needs: "picture" = the pixels under it, "layer" = drawn over anything)
KINDS = {
    "shake": (0.5, "picture"), "punch": (0.7, "picture"), "push": (0.9, "picture"), "rgb": (0.4, "picture"),
    "glitch": (0.45, "picture"), "focus": (0.7, "picture"), "wave": (0.9, "picture"), "bw": (1.2, "picture"),
    "trail": (1.0, "picture"), "smear": (1.0, "picture"), "freeze": (0.8, "picture"),
    "glow": (0.9, "graphic"), "shine": (0.8, "graphic"),
    "flash": (0.35, "layer"), "leak": (1.6, "picture"), "burst": (0.9, "layer"), "ring": (0.8, "layer"), "lines": (0.5, "layer"),
    "dust": (None, "layer"), "grain": (None, "layer"), "vignette": (None, "layer"), "bars": (None, "layer"),
}
FOOTAGE_ONLY = {"push", "trail", "smear", "freeze"}  # they need several frames of the video
NUMBERS = {"at": (0, 3600), "dur": (0.1, 3600), "strength": (0.1, 2), "x": (0, 1), "y": (0, 1), "angle": (-360, 360),
           "speed": (1, 30), "count": (4, 160), "seed": (0, 9999)}
WORDS = {"to": ("sharp", "blur", "both"), "from": ("left", "right")}
MAX_FOOTAGE = 4.0


def clean(effects: list, where: str, length: float | None = None) -> list:
    """Checked copy of an effect list. where: "graphic" | "footage"."""
    if not isinstance(effects, list) or not all(isinstance(e, dict) for e in effects):
        raise rb.ResolveError('effects is a list like [{"kind": "shake", "at": 0.4, "strength": 1}]')
    out = []
    for e in effects:
        kind = e.get("kind")
        if kind not in KINDS:
            raise rb.ResolveError(f"No effect called {kind!r}. There are: {', '.join(KINDS)}")
        if where == "graphic" and kind in FOOTAGE_ONLY:
            raise rb.ResolveError(f"{kind} works on footage: use eg_effect" + (". For a graphic take punch" if kind == "push" else ""))
        if where == "footage" and KINDS[kind][1] == "graphic":
            raise rb.ResolveError(f"{kind} works on a graphic: use add_effects")
        kind = "push" if where == "footage" and kind == "punch" else kind
        c = {"kind": kind}
        for k, (lo, hi) in NUMBERS.items():
            if e.get(k) is not None:
                try:
                    c[k] = max(lo, min(hi, float(e[k])))
                except (TypeError, ValueError):
                    raise rb.ResolveError(f"{kind}: {k} is a number") from None
        for k, allowed in WORDS.items():
            if e.get(k) is not None:
                if e[k] not in allowed:
                    raise rb.ResolveError(f"{kind}: {k} is one of {', '.join(allowed)}")
                c[k] = e[k]
        if e.get("color") is not None:
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(e["color"])):
                raise rb.ResolveError(f"{kind}: color is #RRGGBB")
            c["color"] = e["color"]
        if e.get("target") is not None:
            if where == "footage":
                raise rb.ResolveError(f"{kind}: footage has no targets, use x and y (0..1, y from the top)")
            c["target"] = str(e["target"])[:120]
        for k in ("hold", "stay"):
            if e.get(k):
                c[k] = True
        if kind == "shine" and "target" not in c:
            raise rb.ResolveError("shine needs a target: the CSS selector of the headline or object")
        if kind == "focus" and where == "footage":
            c.setdefault("to", "both")
            if c["to"] == "both":
                c.setdefault("dur", 1.1)
        if length is not None and c.get("at", 0) > length - 0.1:
            raise rb.ResolveError(f"{kind}: at={c['at']} is after the end; seconds count from the start of the graphic")
        out.append(c)
    return out


def needs_picture(effects: list) -> bool:
    return any(KINDS[e["kind"]][1] == "picture" for e in effects)


def length(effects: list) -> float | None:
    """How long the list lasts; None when a film effect (grain, dust...) runs as long as it is told to."""
    ends = [e.get("at", 0) + d if (d := e.get("dur") or KINDS[e["kind"]][0]) else None for e in effects]
    return None if any(e is None for e in ends) else max(ends, default=0.0)


def peak(props: dict, dur: float) -> float:
    """The moment that shows the effect best, for the preview picture."""
    e = (props.get("fx") or [{}])[0]
    d = e.get("dur") or KINDS.get(e.get("kind"), (None,))[0]
    return dur / 2 if not d else max(0.0, min(dur - 0.04, e.get("at", 0) + d * (0.5 if e.get("kind") in ("leak", "lines", "freeze", "trail", "smear", "bw", "glitch") or e.get("to") == "both" else 0.18)))


def camera_flow(frames: list) -> list:
    """How far the whole picture moves from each frame to the next, in parts of its width and height (phase
    correlation). A long shutter fills the way between two frames with it, or the blur would show steps."""
    import numpy as np
    from PIL import Image
    small = []
    for f in frames:
        with Image.open(f) as im:
            a = np.asarray(im.convert("L").resize((128, 192)), float)
        small.append(np.fft.fft2((a - a.mean()) * np.outer(np.hanning(192), np.hanning(128))))
    out = []
    for a, b in zip(small, small[1:]):
        r = b * np.conj(a)
        c = np.fft.ifft2(r / (np.abs(r) + 1e-6)).real
        y, x = np.unravel_index(int(c.argmax()), c.shape)
        near = [(j, i) for j in (y - 1, y, y + 1) for i in (x - 1, x, x + 1)]  # between the pixels of the small picture
        w = np.array([max(0.0, c[j % 192, i % 128]) for j, i in near])
        sure = c.max() > 0.08 and w.sum() > 0
        fy, fx = (np.average([j for j, _ in near], weights=w), np.average([i for _, i in near], weights=w)) if sure else (0.0, 0.0)
        fy, fx = (fy - 192 if fy > 96 else fy) / 192, (fx - 128 if fx > 64 else fx) / 128
        out.append([round(float(fx), 5), round(float(fy), 5)] if abs(fx) < 0.3 and abs(fy) < 0.3 else [0.0, 0.0])
    return [*out, out[-1] if out else [0.0, 0.0]]


def prepare(props: dict, t0: float, t1: float, final: bool = False) -> dict:
    from . import cuts
    frames = cuts.plates(t0, t1, final)
    more = {"flow": camera_flow(frames)} if any(e["kind"] == "smear" for e in props.get("fx", [])) else {}
    return {**props, "a": frames, **more}
