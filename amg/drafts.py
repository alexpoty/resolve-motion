"""Preview-before-render: graphics are first saved as drafts with a still frame.

The user looks at the previews in the panel, edits text or removes drafts, then presses
"Render all", which renders the real clips and places them on the timeline.
Rendered graphics stay in the list with "placed" (where the clip is), so they can be edited later and
the clip on the timeline replaced. state(): draft | rendered | changed | removed.
Store: <project>/previews/drafts.json (shared by the MCP server and the panel server).
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import uuid

from . import resolve_bridge as rb

_lock = threading.Lock()

# fields of each template the user may edit as text in the panel
EDITABLE = {
    "Caption": ["text"], "Headline": ["lead", "keyword"], "Stack": ["top", "bottom"],
    "BigWord": ["text"], "LowerThird": ["name", "role"], "Counter": ["value", "prefix", "suffix", "label"],
    "List": ["items"], "Kinetic": ["words"],
}


def _path() -> str:
    return os.path.join(rb.project_paths()["previews"], "drafts.json")


def load() -> list:
    try:
        with open(_path(), encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return []


def _save(items: list) -> None:
    tmp = _path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(items, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, _path())


def get(did: str) -> dict | None:
    return next((d for d in load() if d["id"] == did), None)


def render_key(d: dict) -> str:
    """Fingerprint of everything that changes the rendered picture."""
    from . import brand as bk
    try:
        kit = bk.load(rb.WORK_DIR, d.get("brand"))
    except KeyError:
        kit = {}
    kit = {k: v for k, v in kit.items() if k in ("fonts", "colors", "shape", "text", "motion", "layout")}
    return hashlib.sha1(json.dumps([d["template"], d["props"], round(d["t1"] - d["t0"], 2), d["engine"], kit],
                                   sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def state(d: dict) -> str:
    """draft: not on the timeline yet; rendered: up to date; changed: the clip is older than the
    graphic; removed: the user deleted the clip in Resolve."""
    if not d.get("placed"):
        return "draft"
    if d.get("removed"):
        return "removed"
    p = d["placed"]
    same = p["key"] == render_key(d) and abs(p["t0"] - d["t0"]) < 0.02
    return "rendered" if same else "changed"


def with_state(items: list | None = None) -> list:
    return [{**d, "state": state(d)} for d in (load() if items is None else items)]


def on_screen() -> list:
    """Graphics that are (or will be) visible, for the auto layout."""
    return [d for d in load() if not d.get("removed")]


def patch(did: str, **fields) -> None:
    """Set stored fields; a None value drops the field."""
    with _lock:
        items = load()
        for d in items:
            if d["id"] == did:
                for k, v in fields.items():
                    if v is None:
                        d.pop(k, None)
                    else:
                        d[k] = v
        _save(items)


def _drawn(d: dict) -> dict:
    """Props ready to draw: a transition gets the frames around its cut."""
    if d["template"] == "Cut":
        from . import cuts
        return cuts.prepare(d["props"], d["t0"], d["t1"])
    if d["template"] == "Shot":
        from . import effects
        return effects.prepare(d["props"], d["t0"], d["t1"])
    return d["props"]


def why(items: list) -> dict:
    """{id: reason}: given with the graphic, or the plan's reason for the moment it covers."""
    try:
        with open(os.path.join(rb.project_paths()["previews"], "plan.json"), encoding="utf-8") as fh:
            plan = json.load(fh).get("items", [])
    except (OSError, ValueError):
        plan = []
    out = {}
    for d in items:
        text = d["props"].get("why")
        if not text and d["template"] not in ("Subtitles", "Styled"):
            best = max(plan, key=lambda p: min(d["t1"], float(p.get("end") or 0)) - max(d["t0"], float(p.get("start") or 0)), default=None)
            if best and min(d["t1"], float(best.get("end") or 0)) - max(d["t0"], float(best.get("start") or 0)) > 0.4 * (d["t1"] - d["t0"]):
                text = best.get("why")
        if text:
            out[d["id"]] = str(text)[:200]
    return out


def _flow(frames: list, times: list, full: bool) -> list:
    """Does it arrive and leave smoothly, and does the picture ever freeze? frames: first, every 0.3 s, last."""
    import numpy as np
    small = [np.asarray(f.convert("RGBA").resize((108, 192)), float) for f in frames]
    solid = [s[..., 3].mean() / 255 for s in small]
    peak, out = max(solid), []
    if peak < 0.01:
        return out
    if solid[0] > 0.35 * peak:
        out.append("It pops in: the first frame is already there. Let it arrive (unless a hard cut is intended)")
    if solid[-1] > 0.35 * peak:
        out.append("It blinks out: the last frame is still there. Let it leave (unless a hard cut is intended)")
    if full:
        run = 0.0
        for i in range(2, len(small) - 1):  # between the first and the last still
            move = np.abs(small[i][..., :3] - small[i - 1][..., :3]).mean()
            run = run + times[i] - times[i - 1] if move < 0.35 else 0.0
            if run >= 0.55:
                out.append(f"The picture stands still around {times[i]:.1f} s of the scene: overlap the movements")
                break
    return out


def review(d: dict, kit: dict) -> dict:
    """Six moments of a graphic over the real footage in one image, with automatic findings."""
    from PIL import Image
    from . import footage, layout
    from . import hyperframes_render as hfr
    if d["engine"] != "hyperframes":
        raise rb.ResolveError("The review works for HyperFrames graphics")
    dur = d["t1"] - d["t0"]
    times = [min(0.12, dur * .1), min(0.35, dur * .25), min(0.9, dur * .45), dur * .6, dur * .85, dur - 0.08]
    last = dur - 1 / (d.get("fps") or 30)
    flow = [0.0, *[round(0.3 * k, 2) for k in range(1, 40) if 0.3 * k < last - 0.1], last] if d["template"] == "Scene" and not d["props"].get("effect") else []
    every = sorted(set(times + flow))
    shots = dict(zip(every, hfr.render_stills(d["template"], _drawn(d), kit, d["size"][0], d["size"][1], dur, every)))
    frames = [shots[t] for t in times]
    video = footage.current_proxy()
    back = footage.grab(video["path"], [d["t0"] + t for t in times], 270) if video else []
    paths, found = rb.project_paths(), []
    w, h = 270, round(270 * d["size"][1] / d["size"][0])
    sheet = Image.new("RGB", (len(frames) * (w + 6), h), "white")
    for i, fg in enumerate(frames):
        small = fg.resize((w, h))
        bg = (back[i].resize((w, h)) if i < len(back) else Image.new("RGB", (w, h), "#4a5054")).convert("RGBA")
        sheet.paste(footage._label(Image.alpha_composite(bg, small).convert("RGB"), f"{d['t0'] + times[i]:.2f}s"), (i * (w + 6), 0))
    # a scrim or a shadow is not an object: only solid parts count
    a = frames[3].getchannel("A").resize((w, h)).point(lambda v: 255 if v > 190 else 0)
    part = lambda box: sum(1 for v in a.crop(box).tobytes() if v) / max(1, (box[2] - box[0]) * (box[3] - box[1]))  # noqa: E731
    full = d["template"] in ("Cut", "Shot", "TitleCard", "Transition") or d["props"].get("covers") == "full"
    if part((0, 0, w, h)) < 0.002 and not d["props"].get("effect"):
        found.append("Nothing is visible in the middle of the graphic")
    if not full and not d["props"].get("effect"):
        fb, ft = layout.face_zone(paths, d["t0"], d["t1"])
        if part((int(w * .28), int(h * (1 - ft)), int(w * .72), int(h * (1 - fb)))) > 0.04:
            found.append(f"It covers the face zone (y {fb:.2f}-{ft:.2f})")
        edge = max(part((0, 0, 4, h)), part((w - 4, 0, w, h)))
        if edge > 0.01 and part((0, 0, w, h)) < 0.5:
            found.append("Something touches the left or right edge of the frame")
        if part((0, int(h * .9), w, h)) > 0.02 and h > w:
            found.append("Something sits in the bottom 10%, where the platform's buttons are")
    out = os.path.join(paths["previews"], f"review_{d['id']}.jpg")
    if flow:
        found += _flow([shots[t] for t in flow], flow, d["props"].get("covers") == "full")
    sheet.save(out, quality=88)
    return {"image": out, "findings": found, "seconds": [round(d["t0"] + t, 2) for t in times]}


def _still_time(dur: float) -> float:
    """A moment where the graphic is fully in (after the entrance, before the exit)."""
    return max(0.0, min(dur - 0.5, max(1.2, dur * 0.6)))


def make_preview(d: dict, kit: dict) -> str:
    """Graphic frame composited over the real timeline frame (or the brand background)."""
    from PIL import Image
    from . import hyperframes_render as hfr
    from . import remotion_render as rr
    w, h = d["size"]
    dur = d["t1"] - d["t0"]
    at = dur / 2 if d["template"] in ("Cut", "Transition") else _still_time(dur)
    if d["template"] == "Shot" or d["props"].get("effect"):
        from . import effects
        at = effects.peak(d["props"], dur)
    prev = rb.project_paths()["previews"]
    raw = os.path.join(prev, f"draft_{d['id']}_fg.png")
    if d["engine"] == "hyperframes":
        hfr.render_still(d["template"], _drawn(d), kit, w, h, dur, at, raw)
    else:
        rr.render_still(d["template"], d["props"], kit, w, h, d["fps"], dur, at, raw)
    fg = Image.open(raw).convert("RGBA")
    bg = None
    try:
        bg = Image.open(rb.export_frame(d["t0"] + at)).convert("RGBA").resize(fg.size)
    except Exception:
        bg = Image.new("RGBA", fg.size, kit["colors"].get("background", "#202024"))
    comp = Image.alpha_composite(bg, fg).convert("RGB")
    comp.thumbnail((540, 960))
    stamp = int(time.time())
    out = os.path.join(prev, f"draft_{d['id']}_{stamp}.jpg")
    comp.save(out, quality=86)
    small = fg.copy()
    small.thumbnail((540, 960))
    fg_out = os.path.join(prev, f"draft_{d['id']}_{stamp}_fg.png")  # transparent, for the live player
    small.save(fg_out)
    os.unlink(raw)
    old_fg = d.get("overlay")
    if old_fg and os.path.exists(old_fg):
        os.unlink(old_fg)
    d["overlay"] = fg_out
    old = d.get("preview")
    if old and old != out and os.path.exists(old):
        os.unlink(old)
    return out


def add(template: str, props: dict, t0: float, t1: float, track, brand, engine: str, kit: dict,
        preview: bool = True) -> dict:
    d = {"id": uuid.uuid4().hex[:8], "template": template, "props": props, "t0": round(t0, 3), "t1": round(t1, 3),
         "track": track, "brand": brand, "engine": engine, "size": list(rb.resolution()), "fps": rb.fps(),
         "created": time.strftime("%H:%M:%S"), "status": "draft"}
    try:
        d["preview"] = make_preview(d, kit) if preview else None
    except Exception as e:
        d["preview"], d["preview_error"] = None, str(e)[-300:]
    with _lock:
        items = load()
        items.append(d)
        items.sort(key=lambda x: x["t0"])
        _save(items)
    return d


def set_look(look: str, reel: dict | None = None) -> int:
    """Switch every draft to a look (clean | trend). Templates HyperFrames has move to HyperFrames."""
    from . import hyperframes_render as hfr
    n = 0
    with _lock:
        items = load()
        for d in items:
            if d["template"] in hfr.TEMPLATES and d["template"] not in ("Cut", "Shot"):  # they have no text style
                d["engine"] = "hyperframes"
                d["props"]["look"] = look
                if reel is not None:
                    d["props"]["reel"] = reel
                d["rev"] = d.get("rev", 0) + 1
                d["stale"] = True
                n += 1
        _save(items)
    return n


def update(did: str, props: dict | None = None, t0: float | None = None, t1: float | None = None, kit_for=None,
           preview: bool = True) -> dict:
    with _lock:
        items = load()
        d = next((x for x in items if x["id"] == did), None)
        if not d:
            raise KeyError(did)
        if props:
            d["props"].update(props)
        if t0 is not None:
            d["t0"] = round(float(t0), 3)
        if t1 is not None:
            d["t1"] = round(float(t1), 3)
        if d["t1"] <= d["t0"]:
            d["t1"] = d["t0"] + 1.0
    d["rev"] = d.get("rev", 0) + 1
    if preview:
        try:
            d["preview"] = make_preview(d, kit_for(d["brand"]))
            d.pop("preview_error", None)
            d.pop("stale", None)
        except Exception as e:
            d["preview_error"] = str(e)[-300:]
    elif props:
        d["stale"] = True
    with _lock:
        items = [d if x["id"] == did else x for x in load()]
        _save(items)
    return d


def remove(did: str) -> bool:
    with _lock:
        items = load()
        keep = [x for x in items if x["id"] != did]
        for x in items:
            if x["id"] == did:
                for k in ("preview", "overlay"):
                    if x.get(k) and os.path.exists(x[k]):
                        os.unlink(x[k])
        _save(keep)
    return len(keep) != len(items)


def clear() -> int:
    """Remove the drafts that never made it to the timeline; rendered graphics stay."""
    items = [d for d in load() if not d.get("placed")]
    if items:  # keep a dated copy (texts, times, props) so a cleared list can be brought back
        try:
            with open(_path()[:-5] + time.strftime("_cleared_%Y%m%d-%H%M%S.json"), "w", encoding="utf-8") as fh:
                json.dump(items, fh, ensure_ascii=False, indent=1)
        except OSError:
            pass
    for d in items:
        remove(d["id"])
    return len(items)


def render_all(render_fn, progress=None) -> list:
    """render_fn(draft) -> result dict. Renders new and changed graphics one by one; they stay in the list."""
    results = []
    from . import server as srv
    items = [d for d in load() if state(d) in ("draft", "changed")]
    items.sort(key=lambda d: not srv.covers_frame(d))  # full-frame clips first, so text lands on a track above them
    for i, d in enumerate(items):
        if progress:
            progress(i, len(items), d)
        try:
            results.append({"id": d["id"], **render_fn(d)})
        except Exception as e:
            results.append({"id": d["id"], "error": str(e)[-400:]})
    if progress:
        progress(len(items), len(items), None)
    return results


def live_dir(d: dict, kit: dict) -> str:
    """Build (or reuse) the HyperFrames page of a draft for live playback in the panel."""
    from . import hyperframes_render as hfr
    files = ["templates.js", "motion.js", "fx.js", hfr.SCRIPTS.get(d["template"], "templates.js")]
    ver = [os.path.getmtime(f) for f in (os.path.join(hfr.HF_DIR, x) for x in files) if os.path.exists(f)]
    extra = None
    if d["template"] in ("Cut", "Shot"):  # follows the block when it is dragged, and a refreshed video
        from . import footage
        extra = [d["t0"], (footage.current_proxy() or {}).get("path")]
    key = hashlib.sha1(json.dumps([d["template"], d["props"], d["t1"] - d["t0"], d["size"], kit, ver, extra],
                                  sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]
    dest = os.path.join(rb.project_paths()["previews"], "live", f"{d['id']}_{key}")
    if not os.path.exists(os.path.join(dest, "index.html")):
        props = {**_drawn(d), "lite": True}  # the live player: no shutter, fewer samples
        hfr.build_project(d["template"], props, kit, d["size"][0], d["size"][1], d["t1"] - d["t0"], dest)
    return dest
