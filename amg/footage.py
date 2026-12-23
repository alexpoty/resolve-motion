"""What is on the screen: the preview copy of the timeline, its shots and what each shot shows.

analyze() needs no AI: cuts, brightness, colors and motion come from the picture itself. Claude then looks at
the contact sheets once and writes down what it sees (save_notes); both parts are kept with the project.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time

from . import resolve_bridge as rb

ZONES = ("top left", "top", "top right", "left", "center", "right", "bottom left", "bottom", "bottom right")


# ---------------------------------------------------------------- preview copy
def proxy_dir() -> str:
    return os.path.join(rb.project_paths()["previews"], "proxy")


def current_proxy() -> dict | None:
    """Newest preview copy of the open timeline, if any."""
    try:
        tl = rb.timeline().GetName()
    except Exception:
        tl = None
    try:
        with open(os.path.join(proxy_dir(), "proxy.json"), encoding="utf-8") as fh:
            m = json.load(fh)
        if m.get("timeline") == tl and os.path.exists(m["path"]):
            return m
    except Exception:
        pass
    return None


def make_proxy() -> dict:
    """Render a new preview copy (without Motion's graphics) and drop the old one."""
    from . import server as srv
    d = proxy_dir()
    old = current_proxy()
    path, burnt = srv.render_clean_proxy(d)
    m = {"timeline": rb.timeline().GetName(), "path": path, "made": time.strftime("%H:%M"), "graphics": burnt,
         "sig": rb.picture_signature()}
    with open(os.path.join(d, "proxy.json"), "w", encoding="utf-8") as fh:
        json.dump(m, fh)
    if old and old["path"] != path and os.path.exists(old["path"]):
        os.unlink(old["path"])
    return m


def fresh_proxy() -> dict:
    """The preview copy, rendered again only if the user has changed the edit since."""
    m = current_proxy()
    if m and m.get("sig") == rb.picture_signature():
        return m
    return make_proxy()


# ---------------------------------------------------------------- reading frames
def _ff(args: list, **kw):
    from .audio import ffmpeg_exe
    return subprocess.run([ffmpeg_exe(), "-hide_banner", *args], capture_output=True, timeout=900, **kw)


def probe(video: str) -> dict:
    err = _ff(["-i", video]).stderr.decode("utf-8", "replace")
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err)
    v = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", err)
    f = re.search(r"([\d.]+) fps", err)
    if not m or not v:
        raise rb.ResolveError("Could not read the preview video")
    made = re.search(r"creation_time\s*:\s*(\d{4}-\d\d-\d\dT[\d:]+)", err)       # when it was shot, UTC
    return {"made": made[1] if made else None, "duration": int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]), "w": int(v[1]), "h": int(v[2]), "fps": float(f[1]) if f else 30.0}


def scene_cuts(video: str, threshold: float = 0.32) -> list:
    """Cuts inside the picture itself (a clip that was exported as one file still has them)."""
    err = _ff(["-i", video, "-an", "-vf", f"scale=160:-2,select='gt(scene,{threshold})',showinfo", "-f", "null", "-"]).stderr
    return [round(float(x), 3) for x in re.findall(r"pts_time:([\d.]+)", err.decode("utf-8", "replace"))]


def _small_frames(video: str, info: dict, fps: float = 5.0):
    """Every frame at 5 fps as a small RGB array: (n, h, w, 3)."""
    import numpy as np
    w = 96 if info["w"] <= info["h"] else 160
    h = max(2, round(info["h"] * w / info["w"] / 2) * 2)
    raw = _ff(["-v", "error", "-i", video, "-an", "-vf", f"fps={fps},scale={w}:{h}", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]).stdout
    n = len(raw) // (w * h * 3)
    return np.frombuffer(raw[:n * w * h * 3], np.uint8).reshape(n, h, w, 3)


def _shift(a, b) -> tuple:
    """How far the picture moved between two gray frames, in pixels (phase correlation)."""
    import numpy as np
    win = np.outer(np.hanning(a.shape[0]), np.hanning(a.shape[1]))
    fa, fb = np.fft.rfft2((a - a.mean()) * win), np.fft.rfft2((b - b.mean()) * win)
    r = fa.conj() * fb
    c = np.fft.irfft2(r / (np.abs(r) + 1e-6), s=a.shape)
    y, x = np.unravel_index(int(c.argmax()), c.shape)
    y, x = (y - a.shape[0] if y > a.shape[0] // 2 else y), (x - a.shape[1] if x > a.shape[1] // 2 else x)
    return (int(x), int(y)) if c.max() > 0.06 else (0, 0)


def _direction(dx: float, dy: float, w: int, h: int) -> str:
    if max(abs(dx) / w, abs(dy) / h) < 0.04:
        return "still"
    if abs(dx) / w >= abs(dy) / h:
        return "right" if dx > 0 else "left"
    return "down" if dy > 0 else "up"


def _describe(frames, fps: float) -> dict:
    """Numbers of one shot: light and detail per zone, main colors, motion."""
    import numpy as np
    from PIL import Image
    n, h, w = frames.shape[:3]
    gray = frames[..., 0] * 0.299 + frames[..., 1] * 0.587 + frames[..., 2] * 0.114
    mean = gray.mean(axis=0)
    ys, xs = [0, h // 3, 2 * h // 3, h], [0, w // 3, 2 * w // 3, w]
    light, busy = {}, {}
    for r in range(3):
        for c in range(3):
            z = mean[ys[r]:ys[r + 1], xs[c]:xs[c + 1]]
            light[ZONES[r * 3 + c]] = round(float(z.mean()) / 255, 2)
            busy[ZONES[r * 3 + c]] = round(float((np.abs(np.diff(z, axis=0)).mean() + np.abs(np.diff(z, axis=1)).mean()) / 24), 2)
    mid = Image.fromarray(frames[n // 2]).quantize(5, method=Image.Quantize.MEDIANCUT)
    pal, cnt = mid.getpalette(), sorted(mid.getcolors(), reverse=True)
    colors = ["#%02x%02x%02x" % tuple(pal[i * 3:i * 3 + 3]) for _, i in cnt[:4]]
    moves = [_shift(gray[i], gray[i + 1]) for i in range(n - 1)]

    def total(part):
        return _direction(sum(m[0] for m in part) * fps / max(1, len(part)), sum(m[1] for m in part) * fps / max(1, len(part)), w, h) if part else "still"
    change = float(np.abs(np.diff(gray, axis=0)).mean()) if n > 1 else 0.0
    return {"light": light, "detail": busy, "colors": colors, "movement": round(min(1.0, change / 20), 2),
            "moves_at_start": total(moves[:3]), "moves_at_end": total(moves[-3:])}


def _label(img, text: str):
    from PIL import ImageDraw, ImageFont
    d = ImageDraw.Draw(img)
    try:
        f = ImageFont.load_default(size=18)
    except TypeError:
        f = ImageFont.load_default()
    box = d.textbbox((6, 4), text, font=f)
    d.rectangle((0, 0, box[2] + 8, box[3] + 6), fill=(0, 0, 0))
    d.text((6, 4), text, fill=(255, 255, 255), font=f)
    return img


def grab(video: str, times: list, width: int = 270) -> list:
    """Frames of the video at the given times as PIL images."""
    import io
    from PIL import Image
    out = []
    for t in times:
        raw = _ff(["-v", "error", "-ss", f"{max(0, t):.3f}", "-i", video, "-frames:v", "1", "-vf", f"scale={width}:-2", "-f", "image2pipe",
                   "-c:v", "png", "-"]).stdout
        if raw:
            out.append(Image.open(io.BytesIO(raw)).convert("RGB"))
        elif out:
            out.append(out[-1].copy())  # past the last frame
    return out


def _sheets(video: str, shots: list, out_dir: str, per: int = 12) -> list:
    """Contact sheets: every shot as a row of start / middle / end, numbered."""
    from PIL import Image
    files = []
    for k in range(0, len(shots), per):
        cells = []
        for s in shots[k:k + per]:
            d = s["end"] - s["start"]
            ims = grab(video, [s["start"] + min(0.1, d * .2), s["start"] + d / 2, s["end"] - min(0.15, d * .2)], 150)
            if not ims:
                continue
            w, h = ims[0].size
            row = Image.new("RGB", (w * len(ims) + 4, h), "white")
            for i, im in enumerate(ims):
                row.paste(im, (i * (w + 2), 0))
            cells.append(_label(row, f"{s['n']}  {s['start']:.1f}-{s['end']:.1f}s"))
        if not cells:
            continue
        cols = 3 if len(cells) > 4 else 2
        cw, ch = cells[0].size
        sheet = Image.new("RGB", (cols * (cw + 10), -(-len(cells) // cols) * (ch + 10)), "white")
        for i, c in enumerate(cells):
            sheet.paste(c, ((i % cols) * (cw + 10), (i // cols) * (ch + 10)))
        f = os.path.join(out_dir, f"shots_{k // per + 1}.jpg")
        sheet.save(f, quality=84)
        files.append(f)
    return files


# ---------------------------------------------------------------- the saved analysis
def _file() -> str:
    return os.path.join(rb.project_paths()["previews"], "footage.json")


def load() -> dict | None:
    try:
        with open(_file(), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _save(d: dict) -> None:
    tmp = _file() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, _file())


def shots_from(cuts: list, duration: float, shortest: float = 0.2) -> list:
    """[{n, start, end}] between cuts; pieces shorter than `shortest` join their neighbour."""
    points = [0.0]
    for c in sorted(cuts):
        if c - points[-1] >= shortest and duration - c >= shortest:
            points.append(round(c, 3))
    points.append(round(duration, 3))
    return [{"n": i + 1, "start": a, "end": b} for i, (a, b) in enumerate(zip(points, points[1:]))]


def merge_cuts(edits: list, seen: list, near: float = 0.12) -> list:
    """Edit points of the timeline are exact; cuts found in the picture are added only where there is no edit."""
    return sorted(edits + [c for c in seen if all(abs(c - e) > near for e in edits)])


def analyze(refresh: bool = False) -> dict:
    rb.require_target()
    sig = rb.picture_signature()
    old = load()
    if old and old.get("sig") == sig and not refresh:
        return {**old, "saved": True}
    video = fresh_proxy()
    info = probe(video["path"])
    shots = shots_from(merge_cuts(rb.footage_cuts(), scene_cuts(video["path"])), info["duration"])
    fps = 5.0
    frames = _small_frames(video["path"], info, fps)
    for s in shots:
        a = min(len(frames) - 1, int(round(s["start"] * fps)))
        part = frames[a:max(a + 1, int(s["end"] * fps))]
        s.update(_describe(part, fps))
    # what was written about a shot stays valid while the shot itself is the same
    for s in shots:
        for o in (old or {}).get("shots", []):
            if o.get("seen") and abs(o["start"] - s["start"]) < 0.1 and abs(o["end"] - s["end"]) < 0.1 and o["colors"] == s["colors"]:
                s["seen"] = o["seen"]
    out = {"sig": sig, "timeline": rb.timeline().GetName(), "duration": round(info["duration"], 3), "shots": shots,
           "sheets": _sheets(video["path"], shots, os.path.dirname(_file()))}
    if video.get("graphics"):
        out["note"] = "Motion's own graphics are visible in these frames"
    _save(out)
    return {**out, "saved": False}


SEEN_KEYS = ("what", "topic", "mood", "face_bottom", "face_top", "subject_x", "subject_y", "subject_size", "free", "avoid")


def save_notes(notes: list) -> dict:
    d = load()
    if not d:
        raise rb.ResolveError("Call analyze_footage first")
    by_n = {s["n"]: s for s in d["shots"]}
    done = 0
    for n in notes:
        s = by_n.get(int(n.get("shot", 0)))
        if s:
            s["seen"] = {**s.get("seen", {}), **{k: v for k, v in n.items() if k in SEEN_KEYS and v is not None}}
            done += 1
    _save(d)
    return {"saved": done, "without_notes": [s["n"] for s in d["shots"] if not s.get("seen")]}


def shots_at(t0: float, t1: float) -> list:
    return [s for s in (load() or {}).get("shots", []) if s["start"] < t1 - 0.05 and s["end"] > t0 + 0.05]


def nearest_cut(t: float, reach: float = 0.6) -> tuple:
    """(cut time, shot before, shot after) next to t. Without a cut nearby the time itself is used."""
    d = load() or {}
    shots = d.get("shots", [])
    pairs = [(b["start"], a, b) for a, b in zip(shots, shots[1:])]
    if not pairs:
        try:
            pairs = [(c, None, None) for c in rb.footage_cuts()]
        except Exception:
            pairs = []
    best = min(pairs, key=lambda p: abs(p[0] - t), default=None)
    return best if best and abs(best[0] - t) <= reach else (t, None, None)
