"""Transitions made of the video's own frames: takes the pictures on both sides of a cut.

A draft uses the small preview copy of the timeline; the final render asks Resolve for the same second at full
size with the user's grading, so the transition joins the footage without a visible seam.
"""
from __future__ import annotations

import glob
import hashlib
import os
import shutil

from . import footage
from . import resolve_bridge as rb

STYLES = ("whip", "zoom", "push", "shape", "slats", "match", "roll", "light", "focus")
LENGTH = {"whip": 0.7, "zoom": 0.85, "push": 0.8, "shape": 0.9, "slats": 0.95, "match": 0.8, "roll": 0.75, "light": 1.1, "focus": 0.95}


def cut_at(props: dict, t0: float, t1: float) -> float:
    """Where the cut sits inside the clip, 0..1. A block dragged away from its cut works around its middle."""
    k = (props.get("cut", (t0 + t1) / 2) - t0) / max(0.01, t1 - t0)
    return round(k, 4) if 0.15 <= k <= 0.85 else 0.5


def extract(video: str, start: float, n: int, fps: float, dest: str) -> list:
    """n frames from `start` as PNG. Colors are converted as HD video, or reds and skin would shift."""
    os.makedirs(dest, exist_ok=True)
    footage._ff(["-v", "error", "-y", "-ss", f"{max(0, start - 0.4 / fps):.4f}", "-i", video, "-an", "-vf",
                 f"fps={fps:.5f}:start_time=0,scale=in_color_matrix=bt709:in_range=auto:out_range=pc:flags=bicubic,format=rgb24",
                 "-frames:v", str(n), "-compression_level", "1", os.path.join(dest, "%03d.png")])
    return sorted(glob.glob(os.path.join(dest, "*.png")))


def _same_moment(frames: list, t0: float, fps: float) -> bool:
    """The frames Resolve rendered show the same picture as the preview copy at that time."""
    import numpy as np
    from PIL import Image
    p = footage.current_proxy()
    if not p:
        return True
    i = len(frames) // 4
    ref = footage.grab(p["path"], [t0 + i / fps], 64)
    if not ref:
        return True
    a = np.asarray(ref[0].convert("L").resize((32, 32)), float)
    with Image.open(frames[i]) as im:
        b = np.asarray(im.convert("L").resize((32, 32)), float)
    if min(a.std(), b.std()) < 4:  # a flat picture: only its brightness can be compared
        return abs(a.mean() - b.mean()) < 40
    return float(np.corrcoef(a.ravel(), b.ravel())[0, 1]) > 0.6


def split_at(frames: list, m: int) -> int:
    """The frame where the picture really changes, looked for next to the expected one: a render may start a
    frame early or late, and one wrong frame shows as a flash in the middle of the transition."""
    import numpy as np
    from PIL import Image
    lo, hi = max(0, m - 5), min(len(frames), m + 5)
    small = []
    for f in frames[lo:hi]:
        with Image.open(f) as im:
            small.append(np.asarray(im.convert("L").resize((48, 48)), float))
    jump = {lo + i + 1: float(np.abs(b - a).mean()) for i, (a, b) in enumerate(zip(small, small[1:]))}
    near = {i: v for i, v in jump.items() if abs(i - m) <= 2 and 0 < i < len(frames)}
    if not near:
        return m
    best = max(near, key=near.get)
    calm = sorted(v for i, v in jump.items() if i != best)
    return best if near[best] > 4 and near[best] > 3 * calm[len(calm) // 2] else m


def plates(t0: float, t1: float, final: bool = False) -> list:
    """The video's own frames between t0 and t1: from the preview copy, or (final) rendered by Resolve."""
    fps = rb.fps() or 30.0
    n = max(4, int(round((t1 - t0) * fps)))
    base = os.path.join(rb.project_paths()["previews"], "plates")
    if final:
        dest = os.path.join(base, "final")
        shutil.rmtree(dest, ignore_errors=True)
        from . import server as srv
        with srv.graphics_hidden() as hidden:
            if not hidden:
                raise rb.ResolveError("Motion's graphics could not be hidden for a moment, so they would be baked into the picture")
            for from_zero in (False, True):  # Resolve versions differ in how they count MarkIn
                video = rb.render_range(t0, t0 + n / fps, dest, from_zero=from_zero)
                frames = extract(video, 0.0, n, fps, os.path.join(dest, f"f{int(from_zero)}"))
                os.unlink(video)
                if len(frames) >= n - 1 and _same_moment(frames, t0, fps):
                    break
            else:
                raise rb.ResolveError("Resolve rendered another piece of the timeline for this moment. "
                                      "Press Refresh video in Preview and try again")
    else:
        p = footage.current_proxy()
        if not p:
            raise rb.ResolveError("This needs the timeline video: press Refresh video in Preview")
        key = hashlib.sha1(f"{p['path']}|{os.path.getmtime(p['path'])}|{t0:.3f}|{n}".encode()).hexdigest()[:12]
        dest = os.path.join(base, key)
        frames = sorted(glob.glob(os.path.join(dest, "*.png")))
        if len(frames) < 4:
            frames = extract(p["path"], t0, n, fps, dest)
    if len(frames) < 4:
        raise rb.ResolveError("Could not read the video's frames at this moment")
    return frames


def prepare(props: dict, t0: float, t1: float, final: bool = False) -> dict:
    """Props with the frame lists a (before the cut) and b (after it)."""
    k = cut_at(props, t0, t1)
    frames = plates(t0, t1, final)
    m = max(1, min(len(frames) - 1, int(round(len(frames) * k))))
    m = split_at(frames, m)
    return {**props, "a": frames[:m], "b": frames[m:], "cutAt": round(m / len(frames), 4)}


def clean_plates(keep: int = 24) -> None:
    """Old preview frames are only a cache."""
    base = os.path.join(rb.project_paths()["previews"], "plates")
    dirs = sorted(glob.glob(os.path.join(base, "*")), key=os.path.getmtime, reverse=True)
    for d in dirs[keep:]:
        shutil.rmtree(d, ignore_errors=True)
