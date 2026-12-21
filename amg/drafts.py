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
    at = _still_time(dur)
    prev = rb.project_paths()["previews"]
    raw = os.path.join(prev, f"draft_{d['id']}_fg.png")
    if d["engine"] == "hyperframes":
        hfr.render_still(d["template"], d["props"], kit, w, h, dur, at, raw)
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
            if d["template"] in hfr.TEMPLATES:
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
    items = [d for d in load() if state(d) in ("draft", "changed")]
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
    tpl = os.path.join(hfr.HF_DIR, "templates.js")
    ver = os.path.getmtime(tpl) if os.path.exists(tpl) else 0
    key = hashlib.sha1(json.dumps([d["template"], d["props"], d["t1"] - d["t0"], d["size"], kit, ver],
                                  sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]
    dest = os.path.join(rb.project_paths()["previews"], "live", f"{d['id']}_{key}")
    if not os.path.exists(os.path.join(dest, "index.html")):
        hfr.build_project(d["template"], d["props"], kit, d["size"][0], d["size"][1], d["t1"] - d["t0"], dest)
    return dest
