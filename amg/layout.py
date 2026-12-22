"""Automatic vertical placement of graphics (9:16 talking-head friendly).

y is the CENTER of a graphic, 0 = bottom .. 1 = top (same as the templates).
The face band per project is stored in previews/layout.json (set_face_zone tool); graphics avoid it,
avoid platform UI (bottom ~20%, top ~10%) and avoid other graphics shown at the same time.
"""
from __future__ import annotations

import json
import os

SAFE_BOTTOM, SAFE_TOP = 0.22, 0.90
DEFAULT_FACE = (0.52, 0.82)  # (bottom, top) of the face/head in y units
UPPER_FIRST = {"Headline", "BigWord", "ImageCard", "Counter"}


def _file(paths: dict) -> str:
    return os.path.join(paths["previews"], "layout.json")


def face_zone(paths: dict, t0: float | None = None, t1: float | None = None) -> tuple[float, float]:
    """(bottom, top) of the head. With times: over the shots on screen then, from the notes about them."""
    if t0 is not None:
        try:
            with open(os.path.join(paths["previews"], "footage.json"), encoding="utf-8") as fh:
                seen = [s["seen"] for s in json.load(fh)["shots"] if s.get("seen") and s["start"] < t1 - 0.05 and s["end"] > t0 + 0.05]
            faces = [(float(x["face_bottom"]), float(x["face_top"])) for x in seen if "face_bottom" in x and "face_top" in x]
            if faces:
                return min(min(f) for f in faces), max(max(f) for f in faces)
        except (OSError, ValueError, KeyError):
            pass
    try:
        with open(_file(paths), encoding="utf-8") as fh:
            d = json.load(fh)
        return float(d["face_bottom"]), float(d["face_top"])
    except Exception:
        return DEFAULT_FACE


def set_face_zone(paths: dict, bottom: float, top: float) -> dict:
    bottom, top = sorted((max(0.0, min(1.0, bottom)), max(0.0, min(1.0, top))))
    with open(_file(paths), "w", encoding="utf-8") as fh:
        json.dump({"face_bottom": bottom, "face_top": top}, fh)
    return {"face_bottom": bottom, "face_top": top}


def height(template: str, props: dict, aspect: float) -> float:
    """Rough height of a graphic as a fraction of the frame height. aspect = W / H."""
    k = aspect / (9 / 16) if aspect < 1 else 16 / 9  # 1.0 for 9:16 (text px scale with the short side)
    if template == "Caption":
        n = len(str(props.get("text", "")).split())
        return (0.075 if n <= 5 else 0.12) * k
    if template == "Headline":
        return 0.17 * k
    if template == "Stack":
        return 0.13 * k
    if template == "Kinetic":
        return 0.11 * k
    if template == "BigWord":
        return 0.13 * k
    if template == "List":
        return (0.02 + 0.068 * len(props.get("items") or [1])) * k
    if template == "ImageCard":
        w = float(props.get("w") or 0.62)
        return min(0.6, w * aspect * 0.75 + 0.04)
    if template == "TitleCard":
        return 1.0  # full screen
    if template == "LowerThird":
        return 0.08 * k
    return 0.1 * k


def auto_y(template: str, props: dict, t0: float, t1: float, others: list, paths: dict, aspect: float) -> float:
    """Pick y for a new graphic. others: drafts [{template, props, t0, t1}] already planned."""
    fb, ft = face_zone(paths, t0, t1)
    h = height(template, props, aspect)
    busy = []
    for d in others:
        if d.get("t0", 0) < t1 and d.get("t1", 0) > t0 and d["props"].get("zone"):  # a custom scene says which band it uses
            busy.append(tuple(d["props"]["zone"]))
        elif d.get("t0", 0) < t1 and d.get("t1", 0) > t0 and d["props"].get("y") is not None:
            oh = height(d["template"], d["props"], aspect)
            busy.append((d["props"]["y"] - oh / 2, d["props"]["y"] + oh / 2))

    def free(y):
        lo, hi = y - h / 2, y + h / 2
        return lo >= SAFE_BOTTOM and hi <= SAFE_TOP and all(hi + 0.015 <= a or lo - 0.015 >= b for a, b in busy)

    def scan(start, step, stop):
        y = start
        while (step < 0 and y >= stop) or (step > 0 and y <= stop):
            if free(y):
                return round(y, 3)
            y += step
        return None

    lower = lambda: scan(fb - 0.02 - h / 2, -0.01, SAFE_BOTTOM + h / 2)   # just under the face, going down
    upper = lambda: scan(ft + 0.01 + h / 2, 0.01, SAFE_TOP - h / 2)        # just above the head, going up
    order = (upper, lower) if template in UPPER_FIRST else (lower, upper)
    for f in order:
        y = f()
        if y is not None:
            return y
    # nothing free: under the face anyway (stacking in time is the AI's job)
    return round(max(SAFE_BOTTOM + h / 2, min(fb - 0.02 - h / 2, SAFE_TOP - h / 2)), 3)
