"""MCP server: lets Claude drive DaVinci Resolve to build audio-driven motion graphics.

Run:  python -m amg.server        (stdio, for Claude Desktop / Claude Code)
"""
from __future__ import annotations

import contextlib
import json
import os
import threading
import time
import traceback

try:  # mcp >= 2
    from mcp.server.mcpserver import MCPServer as _Server, Image
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server, Image  # type: ignore

from . import audio as au
from . import brand as bk
from . import explainer as ex
from . import remotion_render as rr
from . import hyperframes_render as hfr
from . import layout
from . import cuts
from . import footage
from . import subtitle_styles as subst
from . import drafts
from . import effects as fxs
from . import fusion as fx
from . import images as im
from . import projects
from . import resolve_bridge as rb

INSTRUCTIONS = """Motion graphics for expert / explainer talking-head videos in DaVinci Resolve
(Studio, running locally). All times are timeline seconds.

Typical flow:
1. resolve_status, timeline_info. brand_show (or brand_use / brand_save for the client:
   fonts from list_fonts, colors, radii, motion style).
2. transcribe_words (path=None renders the timeline mix) -> read the speech, decide where
   graphics help: hook word, key phrases, lists, numbers, names, CTA.
3. Optionally preview_graphic to check a design before rendering (one cheap still).
4. Place graphics with the eg_* tools. Text/cards/images are rendered with Remotion into
   transparent ProRes 4444 clips on their own new tracks (a few seconds of render each);
   eg_speaker_card / eg_punch_in / eg_focus_blur are Fusion effects inside the speaker clip.
5. preview_frame at a few moments to check the real timeline and fix what looks off.
5. find_images + place_image for visuals tied to spoken keywords.
Style rules: one idea per graphic, 1-6 words per caption, highlight 1-2 key words, keep
graphics inside safe margins, don't cover the speaker's face, leave breathing room between
graphics. Audio-reactive tools (analyze_audio, add_pulse_shape...) exist but are secondary.
Downloaded stock images keep a .credits.json with author/license next to them."""

mcp = _Server("resolve-motion", instructions=INSTRUCTIONS)
_lock = threading.Lock()
_state: dict = {"analysis": None, "file": None}


def _state_file() -> str:
    """The last audio analysis belongs to the project, so one video never reuses another's speech."""
    return os.path.join(rb.project_paths()["previews"], "last_analysis.json")


def _safe(fn):
    """Serialize Resolve access and turn exceptions into readable errors."""
    import functools

    @functools.wraps(fn)
    def wrap(*a, **k):
        with _lock:
            _RENDERER.value = k.get("renderer", "auto")
            try:
                return fn(*a, **k)
            except rb.ResolveError as e:
                return {"error": str(e)}
            except Exception as e:
                return {"error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:]}
    return wrap


def _analysis() -> au.Analysis:
    f = _state_file()
    a = _state["analysis"] if _state["file"] == f else None
    if a is None and os.path.exists(f):
        with open(f, encoding="utf-8") as fh:
            a = au.Analysis.from_json(fh.read())
        _state.update(analysis=a, file=f)
    if a is None:
        raise rb.ResolveError("No audio analysis yet. Call analyze_audio first.")
    return a


def _shift(a: au.Analysis, offset: float) -> au.Analysis:
    """Move a file analysis so its times are timeline seconds."""
    if not offset:
        return a
    pad = int(round(offset * a.fps))
    sh = lambda xs: [round(x + offset, 3) for x in xs]  # noqa: E731
    a.beats, a.downbeats, a.onsets, a.bass_hits = map(sh, (a.beats, a.downbeats, a.onsets, a.bass_hits))
    a.silences = [[s + offset, e + offset] for s, e in a.silences]
    a.sections = sh(a.sections)
    a.curves = {k: [0.0] * pad + v for k, v in a.curves.items()}
    if a.spectrum:
        a.spectrum = [[0.0] * len(a.spectrum[0])] * pad + a.spectrum
    a.duration += offset
    return a


def _range(start_sec, end_sec):
    a = _analysis()
    t0 = 0.0 if start_sec is None else float(start_sec)
    t1 = a.duration if end_sec is None else float(end_sec)
    if t1 <= t0:
        raise rb.ResolveError("end_sec must be after start_sec")
    return a, t0, t1


# --------------------------------------------------------------------- tools
@mcp.tool()
@_safe
def resolve_status() -> dict:
    """Check the connection to DaVinci Resolve: version, open project, timeline, fps, resolution.
    motion_project: the project open in the panel; if "matches" is false, tell the user before doing anything."""
    st = rb.status()
    p = projects.active()
    if p:
        t = projects.target_state()
        st["motion_project"] = {"name": p["name"], "folder": p["folder"], "matches": t["ok"],
                                **{k: v for k, v in t.items() if k in ("reason", "timeline", "project")}}
    return st


@mcp.tool()
@_safe
def timeline_info() -> dict:
    """List tracks and clips of the current timeline (times in seconds from timeline start)."""
    return rb.timeline_info()


@mcp.tool()
@_safe
def analyze_audio(path: str | None = None, timeline_offset_sec: float = 0.0) -> dict:
    """Analyze audio: tempo, beats, downbeats, bass hits, onsets, pauses, sections and per-frame
    curves (rms, sub, bass, lowmid, mid, high, air, onset, beat) plus a 16-band spectrum.

    path=None renders the current timeline's audio mix (exact timeline timing).
    path=<file> analyzes that file; timeline_offset_sec says where it starts on the timeline.
    The result is kept and used by every add_* tool."""
    f = rb.fps()
    src = path or rb.render_timeline_audio()
    a = _shift(au.analyze(src, f), 0.0 if path is None else timeline_offset_sec)
    _state.update(analysis=a, file=_state_file())
    with open(_state["file"], "w", encoding="utf-8") as fh:
        fh.write(a.to_json())
    return {"audio_file": src, **a.summary()}


@mcp.tool()
@_safe
def get_audio_events(kind: str = "beats", start_sec: float | None = None,
                     end_sec: float | None = None) -> dict:
    """Return event times from the last analysis. kind: beats, downbeats, bass_hits, onsets,
    silences, sections. Or a curve name (bass, mid, high, rms...) to get its peaks above 0.8."""
    a, t0, t1 = _range(start_sec, end_sec)
    if kind in ("beats", "downbeats", "bass_hits", "onsets", "sections"):
        ev = [t for t in getattr(a, kind) if t0 <= t < t1]
    elif kind == "silences":
        ev = [s for s in a.silences if s[1] > t0 and s[0] < t1]
    elif kind in a.curves:
        c = a.curves[kind]
        ev = [round(i / a.fps, 3) for i in range(1, len(c) - 1)
              if c[i] > 0.8 and c[i] >= c[i - 1] and c[i] > c[i + 1] and t0 <= i / a.fps < t1]
    else:
        raise rb.ResolveError(f"Unknown kind {kind}")
    return {"kind": kind, "count": len(ev), "times": ev[:500]}


@mcp.tool()
@_safe
def add_pulse_shape(band: str = "bass", start_sec: float | None = None, end_sec: float | None = None,
                    shape: str = "circle", color: str = "#ffffff", size: float = 0.25,
                    intensity: float = 0.6, center_x: float = 0.5, center_y: float = 0.5,
                    glow: bool = True, track: int | None = None) -> dict:
    """Add a circle/square that pulses (scale + glow) with an audio curve (band: bass, sub, mid,
    high, rms, onset, beat). Placed as a Fusion clip on a new track (or `track`)."""
    a, t0, t1 = _range(start_sec, end_sec)
    g = fx.pulse_shape(a.curves[band], a.fps, t0, t1, color, shape, size, intensity,
                       (center_x, center_y), glow)
    return rb.add_graphic(g, t0, t1, track)


@mcp.tool()
@_safe
def add_beat_flash(start_sec: float | None = None, end_sec: float | None = None,
                   color: str = "#ffffff", strength: float = 0.5, decay_frames: int = 6,
                   events: str = "downbeats", track: int | None = None) -> dict:
    """Full-frame flash on beats. events: beats, downbeats or bass_hits."""
    a, t0, t1 = _range(start_sec, end_sec)
    g = fx.beat_flash(getattr(a, events), a.fps, t0, t1, color, strength, decay_frames)
    return rb.add_graphic(g, t0, t1, track)


@mcp.tool()
@_safe
def add_eq_bars(start_sec: float | None = None, end_sec: float | None = None, color: str = "#ffffff",
                bars: int = 16, height: float = 0.3, y: float = 0.08, width: float = 0.8,
                track: int | None = None) -> dict:
    """Spectrum equalizer bars (rounded rectangles) that move with the music."""
    a, t0, t1 = _range(start_sec, end_sec)
    g = fx.eq_bars(a.spectrum, a.fps, t0, t1, color, bars, height, y, width)
    return rb.add_graphic(g, t0, t1, track)


@mcp.tool()
@_safe
def add_clip_zoom_shake(clip_track: int = 1, at_sec: float = 0.0, band: str = "bass",
                        zoom: float = 0.06, shake: float = 0.008, events: str = "downbeats") -> dict:
    """Make an existing video clip react to audio: zoom pumps with `band`, camera shake on
    `events` (beats, downbeats, bass_hits or none). The clip is the one on video track
    `clip_track` under `at_sec`."""
    a = _analysis()
    it = rb.item_at(clip_track, at_sec)
    t0, t1 = rb.item_times(it)
    ev = [] if events == "none" else getattr(a, events)
    g = fx.clip_zoom_shake(a.curves[band], ev, a.fps, t0, t1, zoom, shake)
    res = rb.apply_graph(it, g)
    res.update({"clip": it.GetName(), "start_sec": round(t0, 3), "end_sec": round(t1, 3)})
    return res


@mcp.tool()
@_safe
def transcribe_words(path: str | None = None, language: str | None = None, model: str = "small",
                     refresh: bool = False) -> dict:
    """Speech to words with timestamps (Whisper). path=None transcribes the timeline mix; the result is
    saved with the project and returned at once next time while the timeline's sound is unchanged
    (refresh=True forces a new run). Times are timeline seconds when the timeline mix is used.
    language like 'ru', 'uk', 'en' or None for auto."""
    from . import transcribe
    prev = rb.project_paths()["previews"]
    sig = None
    if path:
        src = path
    else:
        rb.require_target()
        sig = {"timeline": rb.timeline().GetName(), "sound": rb.sound_signature(), "language": language, "model": model}
        if not refresh:
            try:
                with open(os.path.join(prev, "words_meta.json"), encoding="utf-8") as fh:
                    fresh = json.load(fh) == sig
                with open(os.path.join(prev, "words.json"), encoding="utf-8") as fh:
                    w = json.load(fh)
                if fresh and len(w) >= 3:
                    return {"count": len(w), "words": w, "saved": True}
            except (OSError, ValueError):
                pass
        src = rb.render_timeline_audio()
    w = transcribe.words(src, language, model)
    res = {"count": len(w), "words": w}
    if not path:  # timeline times: keep them for eg_subtitles
        try:
            with open(os.path.join(prev, "words.json"), "w", encoding="utf-8") as fh:
                json.dump(w, fh, ensure_ascii=False)
            with open(os.path.join(prev, "words_meta.json"), "w", encoding="utf-8") as fh:
                json.dump(sig, fh, ensure_ascii=False)
        except Exception:
            pass
    if len(w) < 3:
        res["speech_found"] = False
        res["note"] = ("No real speech on the timeline (empty/silent audio or noise). Tell the user this "
                       "plainly and ask what text to use; do NOT invent spoken words or a 'hook' as if it "
                       "was said.")
    return res


@mcp.tool()
@_safe
def add_text_pops(words: list[dict], color: str = "#ffffff", accent_color: str = "#ffd400",
                  accent_words: list[str] | None = None, font: str = "Arial", style: str = "Black",
                  size: float = 0.12, center_x: float = 0.5, center_y: float = 0.5,
                  track: int | None = None) -> dict:
    """Words or short phrases that pop in at their times: words=[{"text","start","end"}] in timeline
    seconds (e.g. key words from transcribe_words, or beat-synced captions you write).
    accent_words are colored with accent_color. Keep it to a few dozen items per call."""
    if not words:
        raise rb.ResolveError("words is empty")
    t0 = min(w["start"] for w in words)
    t1 = max(w["end"] for w in words) + 0.1
    g = fx.text_pops(words, rb.fps(), t0, color, accent_color, font, style, size,
                     (center_x, center_y), accent_words=accent_words)
    return rb.add_graphic(g, t0, t1, track)


@mcp.tool()
@_safe
def find_images(query: str, sources: list[str] | None = None, folders: list[str] | None = None,
                limit: int = 8) -> dict:
    """Search images. sources: local (folders + AMG_IMAGE_DIRS), pexels, unsplash (need API keys
    in env), openverse (free, no key). Returns paths/urls with author and license."""
    return {"results": im.search(query, sources, folders, limit)}


@mcp.tool()
@_safe
def place_image(source: str, at_sec: float, duration_sec: float = 2.0, animation: str = "pop",
                track: int | None = None, keyword: str = "", credits: dict | None = None) -> dict:
    """Put an image on the timeline at `at_sec` with animation (pop, kenburns, slide_up, fade).
    source: local path or http(s) URL (downloaded into the project's images/<keyword> folder).
    The file is imported into the Media Pool bin named after the timeline."""
    kw = im.safe_name(keyword or "misc")
    if source.startswith(("http://", "https://")):
        dest = os.path.join(rb.project_paths()["images"], kw)
        path = im.download(source, dest, keyword or "image", credits)
    else:
        path = os.path.expanduser(source)
        if not os.path.exists(path):
            raise rb.ResolveError(f"File not found: {path}")
    rb.require_target()
    item = rb.import_media([path])[0]
    track = rb.ensure_track(track, t0=at_sec, t1=at_sec + duration_sec)
    it = rb.place_clip(item, at_sec, duration_sec, track)
    g = fx.image_anim(int(round(duration_sec * rb.fps())), animation)
    res = rb.apply_graph(it, g)
    s, e = rb.item_times(it)
    res.update({"file": path, "track": track, "start_sec": round(s, 3), "end_sec": round(e, 3)})
    return res



# ------------------------------------------------------------ brand kits
@mcp.tool()
@_safe
def brand_show(name: str | None = None) -> dict:
    """Show a brand kit (default: the active one) and the list of kits, including ready presets:
    clean_pills, editorial_red, dark_neon, tech_blue, sage_creator (use as `base` in brand_save)."""
    return {"kit": bk.load(rb.WORK_DIR, name), "available": bk.list_brands(rb.WORK_DIR)}


@mcp.tool()
@_safe
def brand_save(name: str, settings: dict, base: str | None = None, activate: bool = True) -> dict:
    """Create/update a client brand kit. `settings` is a partial kit merged over `base` (or the
    existing kit / default), e.g. {"colors": {"accent": "#FF5A1F", "surface": "#0B1F3A"},
    "fonts": {"sans": {"family": "Montserrat", "style": "ExtraBold"}},
    "shape": {"pill_radius": 0.4, "shadow": 0.2}, "motion": {"in": "slide_up"},
    "text": {"case": "upper", "size_px": 70}}. Sections: fonts, colors, shape, text, motion, layout."""
    kit = bk.save(rb.WORK_DIR, name, settings, base)
    if activate:
        bk.activate(rb.WORK_DIR, name)
        projects.update(client=name)
    return {"saved": name, "active": activate, "kit": kit}


@mcp.tool()
@_safe
def brand_use(name: str) -> dict:
    """Make a saved brand kit active for all following graphics."""
    kit = bk.activate(rb.WORK_DIR, name)
    projects.update(client=name)
    return {"active": name, "kit": kit}


@mcp.tool()
@_safe
def list_fonts(query: str = "") -> dict:
    """Installed font families and styles (use these exact names in brand kits)."""
    return {"fonts": bk.find_fonts(query)}


def _kit(brand: str | None):
    return bk.load(rb.WORK_DIR, brand)


def _overlay(build, t0: float, t1: float, track: int | None):
    w, h = rb.resolution()
    fr = ex.Frame(w, h, rb.fps(), t_clip=t0)
    return rb.add_graphic(build(fr), t0, t1, track)


def _clip_effect(clip_track: int, at_sec: float, build):
    it = rb.item_at(clip_track, at_sec)
    t0, t1 = rb.item_times(it)
    w, h = rb.resolution()
    fr = ex.Frame(w, h, rb.fps(), t_clip=t0)
    res = rb.apply_graph(it, build(fr, t0, t1))
    res.update({"clip": it.GetName(), "clip_start_sec": round(t0, 3), "clip_end_sec": round(t1, 3)})
    return res


def default_engine() -> str:
    return _panel_setting("motion_engine", "hyperframes")


def _pick_engine(template: str, renderer: str) -> str:
    eng = default_engine() if renderer in ("auto", "", None) else renderer
    if eng == "hyperframes" and template not in hfr.TEMPLATES:
        eng = "remotion"  # template exists only in Remotion
    return eng


_RENDERER = threading.local()


def _set_panel_setting(key: str, value) -> None:
    p = os.path.join(rb.WORK_DIR, "panel_settings.json")
    try:
        with open(p, encoding="utf-8") as fh:
            st = json.load(fh)
    except Exception:
        st = {}
    st[key] = value
    if key == "look":
        projects.update(look=value)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(st, fh, ensure_ascii=False, indent=1)
    try:
        os.chmod(p, 0o600)
    except Exception:
        pass


def _panel_setting(key: str, default):
    try:
        with open(os.path.join(rb.WORK_DIR, "panel_settings.json"), encoding="utf-8") as fh:
            return json.load(fh).get(key, default)
    except Exception:
        return default


def _render_file(template: str, props: dict, t0: float, t1: float, brand: str | None, engine: str) -> str:
    kit = _kit(brand)
    w, h = rb.resolution()
    out = os.path.join(rb.project_paths()["renders"], f"{template}_{int(time.time() * 1000)}.mov")
    if template in ("Cut", "Shot"):
        props = (cuts if template == "Cut" else fxs).prepare(props, t0, t1, final=True)
    src = props.get("srcPath")
    if src and os.path.exists(src):  # the shared image cache may have been cleaned since the draft was made
        props = {**props, "src": src if engine == "hyperframes" else rr.stage_asset(src)}
    (hfr if engine == "hyperframes" else rr).render_clip(template, props, kit, w, h, rb.fps(), t1 - t0, out)
    return out


def _import_graphic(path: str):
    item = rb.import_media([path])[0]
    try:
        item.SetClipProperty("Alpha mode", "Straight")
    except Exception:
        pass
    return item


def render_and_place(template: str, props: dict, t0: float, t1: float, track: int | None, brand: str | None,
                     engine: str) -> dict:
    """Final render of a template to ProRes 4444 (alpha) and placement on the timeline."""
    rb.require_target()
    out = _render_file(template, props, t0, t1, brand, engine)
    track = rb.ensure_track(track, t0=t0, t1=t1)
    it = rb.place_clip(_import_graphic(out), t0, t1 - t0, track)
    s, e = rb.item_times(it)
    return {"ok": True, "renderer": engine, "template": template, "file": out, "track": track,
            "item": rb.uid(it), "start_sec": round(s, 3), "end_sec": round(e, 3)}


def _placed_here(d: dict) -> bool:
    """The clip was put on the timeline that is open now (not on the original of a relinked project)."""
    p = d.get("placed") or {}
    now = {"name": rb.timeline().GetName(), "uid": rb.uid(rb.timeline())}
    return bool(p) and not projects._differs(p.get("timeline"), now)


def render_draft(d: dict) -> dict:
    """Render a graphic from the list and remember its clip. A clip rendered earlier is replaced on the
    same track, wherever the user has moved it since."""
    rb.require_target()
    sync_placed(only=d["id"])
    d = drafts.get(d["id"]) or d
    old_track, old = rb.find_item(d["placed"].get("item"), d["placed"]["file"]) if _placed_here(d) else (None, None)
    t0, t1, key = d["t0"], d["t1"], drafts.render_key(d)
    if old is None:
        res = render_and_place(d["template"], d["props"], t0, t1, d["track"], d["brand"], d["engine"])
    else:
        out = _render_file(d["template"], d["props"], t0, t1, d["brand"], d["engine"])
        new = _import_graphic(out)
        # the user may have edited the timeline while the render was running
        old_track, old = rb.find_item(d["placed"].get("item"), d["placed"]["file"])
        back = None
        if old is not None:
            s, e = rb.item_times(old)
            back = (old.GetMediaPoolItem(), s, e - s, old_track)
            rb.delete_item(old)
        try:
            track = old_track if old_track and rb.track_is_free(old_track, t0, t1) else rb.free_track(t0, t1)
            it = rb.place_clip(new, t0, t1 - t0, track)
        except Exception:
            if back:
                rb.place_clip(*back)
            raise
        s, e = rb.item_times(it)
        res = {"ok": True, "renderer": d["engine"], "template": d["template"], "file": out, "track": track,
               "item": rb.uid(it), "start_sec": round(s, 3), "end_sec": round(e, 3), "replaced": back is not None}
    tl = rb.timeline()
    drafts.patch(d["id"], removed=None, placed={
        "file": res["file"], "item": res["item"], "track": res["track"], "t0": t0, "t1": t1, "key": key,
        "start": res["start_sec"], "end": res["end_sec"], "at": time.time(),
        "timeline": {"name": tl.GetName(), "uid": rb.uid(tl)}})
    if covers_frame(d):
        res["lifted"] = _lift_over(res["track"], t0, t1, d["id"])
    return res


def covers_frame(d: dict) -> bool:
    """Graphics that fill the whole picture: they belong under subtitles and other text."""
    return d["template"] in ("Cut", "Shot", "TitleCard") or d["template"] == "Scene" and d["props"].get("covers") == "full"


def _lift_over(track: int, t0: float, t1: float, but: str) -> int:
    """Motion's own clips lying under a full-frame clip would vanish behind it: put them on a track above."""
    n = 0
    for d in drafts.load():
        if d["id"] == but or not d.get("placed") or d.get("removed") or covers_frame(d) or not _placed_here(d) \
                or d["placed"]["end"] <= t0 or d["placed"]["start"] >= t1:
            continue
        at, it = rb.find_item(d["placed"].get("item"), d["placed"]["file"])
        if it is None or at >= track:
            continue
        s, e = rb.item_times(it)
        media, new_track = it.GetMediaPoolItem(), rb.free_track(s, e, above=track)
        rb.delete_item(it)
        try:
            new = rb.place_clip(media, s, e - s, new_track)
        except Exception:
            new, new_track = rb.place_clip(media, s, e - s, at), at
        drafts.patch(d["id"], placed={**d["placed"], "item": rb.uid(new), "track": new_track})
        n += new_track != at
    return n


def sync_placed(only: str | None = None) -> None:
    """Follow what the user did with rendered clips in Resolve: moved or trimmed -> update the times,
    deleted -> mark as removed."""
    slack = 1.5 / rb.fps()
    for d in drafts.load():
        if (only and d["id"] != only) or not d.get("placed") or not _placed_here(d):
            continue
        p = d["placed"]
        track, it = rb.find_item(p.get("item"), p["file"])
        if it is None:
            if not d.get("removed"):
                drafts.patch(d["id"], removed=True)
            continue
        s, e = (round(x, 3) for x in rb.item_times(it))
        fields = {"removed": None} if d.get("removed") else {}
        moved = abs(s - p["start"]) > slack or abs(e - p["end"]) > slack
        if moved:
            fields["placed"] = {**p, "start": s, "end": e, "track": track, "t0": s, "t1": e}
            if abs(d["t0"] - p["t0"]) < 0.02 and abs(d["t1"] - p["t1"]) < 0.02:  # not re-timed in the panel too
                fields.update(t0=s, t1=e)
                same = p["key"] == drafts.render_key(d)
                if same:  # trimming in Resolve is not a reason to render again
                    fields["placed"]["key"] = drafts.render_key({**d, "t0": s, "t1": e})
        if fields:
            drafts.patch(d["id"], **fields)


def render_all_graphics(progress=None) -> list:
    rb.require_target()
    sync_placed()  # clips the user deleted in Resolve are not brought back by "Render all"
    return drafts.render_all(render_draft, progress)


def _muted_file() -> str:
    return os.path.join(rb.project_paths()["previews"], "muted.json")


def restore_muted() -> None:
    """Switch the graphics clips back on after a preview render (also one that was interrupted)."""
    f = _muted_file()
    if not os.path.exists(f):
        return
    with open(f, encoding="utf-8") as fh:
        m = json.load(fh)
    if not projects._differs(m["timeline"], {"name": rb.timeline().GetName(), "uid": rb.uid(rb.timeline())}):
        for x in m["clips"]:
            _, it = rb.find_item(x["item"], x["file"])
            if it is not None:
                it.SetClipEnabled(True)
        os.unlink(f)


@contextlib.contextmanager
def graphics_hidden():
    """Switch Motion's clips off while Resolve renders the footage. Yields False when it can't be done
    (all or nothing: never only a part of them)."""
    rb.require_target()
    restore_muted()
    sync_placed()
    clips = []
    for d in drafts.load():
        if d.get("placed") and not d.get("removed") and _placed_here(d):
            _, it = rb.find_item(d["placed"].get("item"), d["placed"]["file"])
            try:
                if it is not None and it.GetClipEnabled():
                    clips.append((d["placed"], it))
            except Exception:  # Resolve without this call
                yield False
                return
    if not clips:
        yield True
        return
    tl = rb.timeline()
    with open(_muted_file(), "w", encoding="utf-8") as fh:
        json.dump({"timeline": {"name": tl.GetName(), "uid": rb.uid(tl)},
                   "clips": [{"item": p.get("item"), "file": p["file"]} for p, _ in clips]}, fh, ensure_ascii=False)
    try:
        hidden = all([bool(it.SetClipEnabled(False)) for _, it in clips])
        if not hidden:
            restore_muted()
        yield hidden
    finally:
        restore_muted()


def render_clean_proxy(out_dir: str) -> tuple[str, bool]:
    """Preview video without our own graphics (the player draws them live on top).
    Returns (path, True when the graphics could not be hidden and are burnt in)."""
    with graphics_hidden() as hidden:
        return rb.render_timeline_proxy(out_dir), not hidden


def remove_graphic(did: str) -> bool:
    """Delete a graphic; if it was rendered, its clip leaves the timeline too (the file stays in renders)."""
    d = drafts.get(did)
    if d and d.get("placed") and not d.get("removed"):
        rb.require_target()
        if _placed_here(d):
            _, it = rb.find_item(d["placed"].get("item"), d["placed"]["file"])
            if it is not None:
                rb.delete_item(it)
    return drafts.remove(did)


TEXT_TEMPLATES = {"TitleCard", "Caption", "Headline", "Stack", "Kinetic", "List", "BigWord", "ImageCard", "LowerThird", "Counter"}


def _reel_file() -> str:
    return os.path.join(rb.project_paths()["previews"], "reel_style.json")


def _reel_spec() -> dict | None:
    try:
        with open(_reel_file(), encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def _client_selected() -> bool:
    name = bk.load(rb.WORK_DIR).get("name")
    return name not in (bk.DEFAULT["name"], *bk.PRESETS)


def _with_look(props: dict) -> dict:
    """look: explicit prop > this project's copied reel style > panel setting (clean | trend)."""
    look = props.get("look")
    spec = _reel_spec()
    if not look:
        look = _panel_setting("look", "clean")
    if look == "reel" and not spec:
        look = "clean"
    out = {**props, "look": look}
    if look == "reel" and spec:
        out["reel"] = bk.reel_for_kit(rb.WORK_DIR, spec)  # client card decides colors + fonts
    return out


@mcp.tool()
@_safe
def copy_reel_style(theme: dict, base: str = "trend", reference_id: str | None = None, notes: str = "") -> dict:
    """Copy the look of a reference reel for THIS video (stored with the project, not as a client).
    Study the reel's frame sheet (and reference_frames for its animations) first. base: clean | trend
    (closest preset). theme keys (all optional): textFont (Google font family), textWeight (100-900),
    caps (bool), tracking (em, e.g. -0.02), plainColor (text without box), box (none|card|pill),
    boxColor, boxOpacity (0-1), boxTextColor, radius (px), border (px), borderColor, shadow (0-1),
    glow (0-1), highlight (box|underline|color), accentFont (font for highlighted words, e.g.
    'Instrument Serif'), accentItalic, accent (hex), onAccent, enter (rise|pop|blur|slide|scale|
    typewriter|fade), speed (1 = normal, 1.5 = snappier), stagger (sec between words), image
    (sticker|card|round|none), imageTilt (deg), stickerTilt (deg), sizeScale (text size, 1 = normal),
    outro (fade|blur|cut), align (center|left). If the user picked a client, the client's colors and
    fonts win automatically; with no client the reel's colors and fonts are used."""
    spec = {"base": "trend" if base == "trend" else "clean", "theme": theme or {}, "reference_id": reference_id,
            "notes": notes, "active": True}
    with open(_reel_file(), "w", encoding="utf-8") as fh:
        json.dump(spec, fh, ensure_ascii=False, indent=1)
    _set_panel_setting("look", "reel")
    n = drafts.set_look("reel", reel=bk.reel_for_kit(rb.WORK_DIR, spec))
    return {"ok": True, "saved": _reel_file(), "drafts_updated": n,
            "client_colors_fonts": _client_selected()}


@mcp.tool()
@_safe
def reference_frames(reference_id: str, start_sec: float, end_sec: float, n: int = 8) -> dict:
    """Zoom into a reference video: a contact sheet of n frames between start_sec and end_sec
    (to study how text/images animate in, how fast, where they sit). Returns the image path."""
    from . import references as refs_lib
    from .audio import ffmpeg_exe
    import subprocess
    r = refs_lib.get(reference_id)
    if not r or not r.get("file"):
        raise rb.ResolveError("Reference not found or not a video")
    n = max(2, min(16, int(n)))
    dur = max(0.1, end_sec - start_sec)
    out = os.path.join(os.path.dirname(r["file"]), f"{reference_id}_{start_sec:.1f}-{end_sec:.1f}.jpg")
    cols = 4
    subprocess.run([ffmpeg_exe(), "-v", "error", "-y", "-ss", f"{start_sec:.3f}", "-t", f"{dur:.3f}", "-i", r["file"],
                    "-vf", f"fps={n / dur:.4f},scale=300:-2,tile={cols}x{(n + cols - 1) // cols}:padding=4:color=white",
                    "-frames:v", "1", "-q:v", "4", out], check=True, timeout=120)
    return {"image": out, "frames": n, "every_sec": round(dur / n, 3)}


def _subtitle_place(y: float | None, t0: float, t1: float) -> tuple:
    """Height of the subtitles (under the face) and the times when another graphic needs that spot."""
    w_, h_ = rb.resolution()
    paths = rb.project_paths()
    if y is None:
        fb, _ = layout.face_zone(paths, t0, t1)
        y = round(max(layout.SAFE_BOTTOM + 0.05, min(0.36, fb - 0.09)), 3)
    band = (y - 0.05, y + 0.05)
    hide = []
    for d in drafts.on_screen():
        if d["t1"] <= t0 or d["t0"] >= t1 or d["template"] in ("Cut", "Shot", "Transition", "Subtitles", "Styled") or d["props"].get("effect"):
            continue
        if d["template"] == "Scene":
            lo, hi = d["props"].get("zone") or (0.0, 1.0)
            if d["props"].get("covers") == "full":
                lo, hi = (0.0, 1.0) if not d["props"].get("keep_subtitles") else (2.0, 2.0)
        elif d["template"] in TEXT_TEMPLATES and d["props"].get("y") is not None:
            hh = layout.height(d["template"], d["props"], w_ / h_)
            lo, hi = d["props"]["y"] - hh / 2, d["props"]["y"] + hh / 2
        else:
            continue
        if lo < band[1] and hi > band[0]:
            hide.append([round(d["t0"] - t0, 3), round(d["t1"] - t0, 3)])
    return y, hide


@mcp.tool()
@_safe
def eg_subtitles(start_sec: float | None = None, end_sec: float | None = None, words: list[dict] | None = None,
                 max_words: int = 3, y: float | None = None, highlight: list[str] | None = None,
                 style: str | None = None, hook_sec: float = 3.0, accents: list[list[float]] | None = None,
                 boxed: bool | None = None, renderer: str = "auto", brand: str | None = None,
                 track: int | None = None) -> dict:
    """Subtitles for the whole video (or a range) in the current look (copied reel style when there
    is one), laid out WITH the other graphics: they sit under the face and step aside while another
    graphic covers their spot. Call it LAST, after the other graphics. words: timeline-time words
    (default: the last transcribe_words of the timeline). highlight: the key words (one per phrase at most,
    as spoken). With a client selected, the client's own subtitle style is used (style: its name; default the
    one marked active). It has three roles: hook for the first hook_sec seconds (0 = none), main, and accent
    for the few strongest moments: accents=[[start_sec, end_sec], ...], 2-5 per minute, whole phrases."""
    if words is None:
        try:
            with open(os.path.join(rb.project_paths()["previews"], "words.json"), encoding="utf-8") as fh:
                words = json.load(fh)
        except Exception:
            raise rb.ResolveError("Run transcribe_words on the timeline first (or pass words).")
    ws = [w for w in words if (start_sec is None or w["end"] > start_sec) and (end_sec is None or w["start"] < end_sec)]
    if not ws:
        raise rb.ResolveError("No words in that range")
    t0 = start_sec if start_sec is not None else max(0.0, ws[0]["start"] - 0.05)
    t1 = end_sec if end_sec is not None else ws[-1]["end"] + 0.3
    look = _panel_setting("look", "clean")
    made = subst.pick(rb.WORK_DIR, style) if style or look != "reel" else None
    if style and not made:
        raise rb.ResolveError(f"No subtitle style called {style}. See subtitle_styles.")
    if made and default_engine() == "hyperframes" and renderer in ("auto", "hyperframes"):
        first = ws[0]["start"]
        rel = subst.phrases(ws, made, t0, first + hook_sec if hook_sec and first < 1.5 else -1.0, accents or [],
                            {h.lower().strip(".,!?:;") for h in (highlight or [])})
        y, hide = _subtitle_place(y, t0, t1)
        return _remotion_overlay("Styled", {"chunks": rel, "style": made, "y": y, "hide": hide}, t0, t1, track, brand, "hyperframes")
    chunks, cur = [], []
    for w in ws:
        cur.append(w)
        txt = str(w.get("word", w.get("text", ""))).strip()
        if len(cur) >= max_words or txt.endswith((".", "?", "!", ",", ":")):
            chunks.append(cur); cur = []
    if cur:
        chunks.append(cur)
    hl = {h.lower() for h in (highlight or [])}
    rel = []
    for i, c in enumerate(chunks):
        text = " ".join(str(w.get("word", w.get("text", ""))).strip() for w in c)
        a = c[0]["start"] - t0
        b = (chunks[i + 1][0]["start"] - t0) if i + 1 < len(chunks) else c[-1]["end"] - t0 + 0.25
        b = min(b, c[-1]["end"] - t0 + 0.6)
        rel.append({"text": text, "start": round(a, 3), "end": round(max(a + 0.2, b), 3),
                    "highlight": [w for w in text.split() if w.lower().strip(".,!?:") in hl]})
    y, hide = _subtitle_place(y, t0, t1)
    props = {"chunks": rel, "y": y, "hide": hide}
    if boxed is not None:
        props["boxed"] = boxed
    return _remotion_overlay("Subtitles", props, t0, t1, track, brand, renderer)


def _auto_place(template: str, props: dict, t0: float, t1: float) -> dict:
    """y (and image width) chosen automatically: under/over the face, clear of other graphics."""
    try:
        w, h = rb.resolution()
        others = drafts.on_screen()
        paths = rb.project_paths()
    except Exception:
        return props
    aspect = w / h
    if template == "ImageCard" and props.get("w") is None:
        fb, ft = layout.face_zone(paths, t0, t1)
        room = max(layout.SAFE_TOP - ft, fb - layout.SAFE_BOTTOM) - 0.04
        for cand in (0.62, 0.52, 0.44, 0.36, 0.3):
            if layout.height(template, {"w": cand}, aspect) <= room:
                break
        props = {**props, "w": cand}
    return {**props, "y": layout.auto_y(template, props, t0, t1, others, paths, aspect)}


@mcp.tool()
@_safe
def set_face_zone(face_bottom: float, face_top: float) -> dict:
    """Tell the auto-layout where the speaker's head is in this video (y: 0 bottom .. 1 top), e.g.
    face_bottom=0.5, face_top=0.8. Look at one preview_frame first. Graphics without an explicit y
    are then placed under or above the head, never on it, and never over each other."""
    return layout.set_face_zone(rb.project_paths(), face_bottom, face_top)


def _remotion_overlay(template: str, props: dict, t0: float, t1: float, track: int | None, brand: str | None,
                      renderer: str | None = None):
    """Make a graphic. In preview mode (panel setting, default on) it becomes a DRAFT with a still
    preview that the user approves in the panel; otherwise it is rendered and placed right away."""
    eng = _pick_engine(template, renderer or getattr(_RENDERER, "value", "auto"))
    if props.get("y") is None and template not in ("Cut", "Scene", "Shot"):
        props = _auto_place(template, props, t0, t1)
    if eng == "hyperframes":
        props = _with_look(props)
    if _panel_setting("preview_first", True) and not getattr(_RENDERER, "final", False):
        d = drafts.add(template, props, t0, t1, track, brand, eng, _kit(brand))
        return {"ok": True, "draft": d["id"], "template": template, "start_sec": d["t0"], "end_sec": d["t1"],
                "preview": d.get("preview"), "preview_error": d.get("preview_error"),
                "note": "Saved as a draft with a preview. The user reviews drafts in the panel and presses "
                        "Render all (or asks you to call render_drafts)."}
    rb.require_target()
    d = drafts.add(template, props, t0, t1, track, brand, eng, _kit(brand), preview=False)
    try:
        return {**render_draft(d), "draft": d["id"]}
    except Exception:
        drafts.remove(d["id"])
        raise


@mcp.tool()
@_safe
def list_drafts() -> dict:
    """All graphics of this project: id, template, times, text props, preview image path and state:
    draft (waiting for approval) | rendered (on the timeline) | changed (edited after rendering, render
    again to replace the clip) | removed (the user deleted the clip in Resolve)."""
    try:
        if projects.target_state()["ok"]:
            sync_placed()
    except rb.ResolveError:
        pass
    return {"drafts": drafts.with_state()}


@mcp.tool()
@_safe
def update_draft(draft_id: str, props: dict | None = None, start_sec: float | None = None,
                 end_sec: float | None = None) -> dict:
    """Change a graphic (props merged in, e.g. {"text": "..."}; or new times) and refresh its preview.
    Works for rendered ones too: render_drafts then replaces the clip on the timeline."""
    return drafts.update(draft_id, props, start_sec, end_sec, kit_for=_kit)


@mcp.tool()
@_safe
def delete_draft(draft_id: str) -> dict:
    """Remove a graphic. If it is already rendered, its clip is removed from the timeline as well."""
    return {"ok": remove_graphic(draft_id)}


@mcp.tool()
@_safe
def render_drafts() -> dict:
    """Render ALL new and changed graphics and place them on the timeline (changed ones replace their old
    clips). Only when the user approved."""
    return {"results": render_all_graphics()}


# ------------------------------------------------------- look first, then design
@mcp.tool()
@_safe
def analyze_footage(refresh: bool = False) -> dict:
    """Watch the video: shots between cuts with their light (0 dark .. 1 bright) and detail per screen zone,
    main colors, how the picture moves at the start and end of each shot, plus contact sheets (open them with
    Read: every row is one shot, start / middle / end). Free of AI cost and saved with the project; it is
    returned at once while the edit is unchanged. After looking, write what you saw with save_shot_notes."""
    return footage.analyze(refresh)


@mcp.tool()
@_safe
def save_shot_notes(notes: list[dict]) -> dict:
    """Write down what the shots show, once per video: [{"shot": 1, "what": "speaker at a desk, medium shot",
    "topic": "...", "mood": "calm", "face_bottom": 0.5, "face_top": 0.78 (y: 0 bottom .. 1 top, leave out when
    there is no face), "subject_x": 0.5, "subject_y": 0.6, "subject_size": 0.3 (part of the frame height),
    "free": "bottom left", "avoid": "hands show the exercise"}]. Auto layout then keeps every graphic off the face of
    the shot it is on, and transitions aim at the subjects."""
    return footage.save_notes(notes)


@mcp.tool()
@_safe
def timeline_markers() -> dict:
    """Markers the user put on the timeline: the usual way to say "a transition here" or leave a note."""
    return {"markers": rb.markers()}


CRAFT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "craft")


@mcp.tool()
@_safe
def craft_guide(topic: str = "index") -> dict:
    """The studio's motion design handbook. Read "motion" before animating, "scenes" before eg_scene (it has the
    full toolkit reference and worked examples), "backgrounds", "3d", "transitions", "effects", "subtitles", "review"."""
    names = sorted(f[:-3] for f in os.listdir(CRAFT_DIR) if f.endswith(".md"))
    if topic not in names:
        return {"topics": names}
    with open(os.path.join(CRAFT_DIR, topic + ".md"), encoding="utf-8") as fh:
        return {"topic": topic, "text": fh.read()}


@mcp.tool()
@_safe
def plan_graphics(items: list[dict], idea: str = "", examples: list[dict] | None = None) -> dict:
    """Save the plan BEFORE making graphics; the user sees the reasons in Preview. idea: one sentence, the visual
    idea that ties this video together. items, in order: [{"start": 3.2, "end": 6.0, "say": "what is said",
    "show": "what appears", "background": "none|full|scrim", "three_d": false, "why": "one short reason"}].
    Moments where nothing should appear are part of the plan too: {"show": "nothing", "why": "personal story"}.
    examples: what you took from found references: [{"url": "...", "took": "technique only"}]."""
    plan = {"idea": idea, "items": items, "examples": examples or [], "made": time.strftime("%Y-%m-%d %H:%M")}
    with open(os.path.join(rb.project_paths()["previews"], "plan.json"), "w", encoding="utf-8") as fh:
        json.dump(plan, fh, ensure_ascii=False, indent=1)
    warn = []
    shown = [i for i in items if str(i.get("show", "")).lower() != "nothing"]
    full = [i for i in shown if i.get("background") == "full"]
    minutes = max(0.5, (max((i.get("end", 0) for i in items), default=0)) / 60)
    if sum(bool(i.get("three_d")) for i in shown) > 2 * minutes:
        warn.append("More than two 3D moments per minute: keep the strongest ones")
    if len(shown) > 4 and len(full) > len(shown) / 2:
        warn.append("More than half of the graphics hide the speaker with a full background")
    return {"ok": True, "graphics": len(shown), "warnings": warn}


@mcp.tool()
@_safe
def add_reference(url: str) -> dict:
    """Load a video, reel or page you found as a reference: returns a contact sheet to look at (open it with Read).
    Take techniques from it (timing, how things enter, composition), never its artwork, texts or brand."""
    from . import references as refs_lib
    r = refs_lib.add_link(url, refs_lib.frame_sheet)
    return {k: r.get(k) for k in ("id", "name", "kind", "preview", "note")}


@mcp.tool()
@_safe
def review_graphic(draft_id: str) -> dict:
    """Check your own work: the graphic over the real footage at 6 moments (entrance, landed, middle, exit) as one
    image, plus automatic findings (covers the face, touches the edge, empty, nearly invisible). Open the image with
    Read, and fix what a strict art director would send back."""
    d = drafts.get(draft_id)
    if not d:
        raise rb.ResolveError("No such graphic")
    return drafts.review(d, _kit(d["brand"]))


@mcp.tool()
@_safe
def subtitle_styles(again: bool = False) -> dict:
    """The active client's three subtitle styles (made from the client's colors and fonts on first use). Every
    style has the roles hook, main and accent. again=True makes a new local set."""
    name = bk.active_name(rb.WORK_DIR)
    if not bk.is_saved(rb.WORK_DIR, name):
        raise rb.ResolveError("Subtitle styles belong to a client: the user picks or adds one in Clients")
    return {"client": name, **subst.for_client(rb.WORK_DIR, name, again), "allowed": {
        **{k: list(v) for k, v in subst.ALLOWED.items()}, **{k: list(v) for k, v in subst.NUMBERS.items()},
        **{k: "true/false" for k in subst.FLAGS}}}


@mcp.tool()
@_safe
def save_subtitle_styles(styles: list[dict], active: int = 0) -> dict:
    """Replace the active client's subtitle styles with ones you designed for this client (1-6, three is usual, clearly different
    from each other): [{"name": "Clinic calm", "note": "for whom / when", "hook": {...}, "main": {...}, "accent": {...}}].
    Keys and values: see subtitle_styles().allowed. Saved with the client; using them later needs no AI."""
    if not 1 <= len(styles) <= 6:
        raise rb.ResolveError("Give 1 to 6 styles")
    name = bk.active_name(rb.WORK_DIR)
    old = bk.load(rb.WORK_DIR, name).get("subtitles") or {}
    return {"client": name, **subst.store(rb.WORK_DIR, name, {"styles": styles, "active": active,
                                                              "take": old.get("take", 0), "by": "claude"})}


# ------------------------------------------------------- explainer graphics
@mcp.tool()
@_safe
def eg_scene(start_sec: float, end_sec: float, html: str, js: str, css: str = "", covers: str = "overlay",
             zone: list[float] | None = None, three: bool = False, images: dict[str, str] | None = None,
             title: str = "", why: str = "", keep_subtitles: bool = False, brand: str | None = None,
             track: int | None = None) -> dict:
    """A scene designed for exactly this moment: your own HTML/CSS/SVG/canvas/3D driven by the motion toolkit M.
    Read craft_guide("scenes") first. covers: "overlay" (transparent, footage stays visible; set
    zone=[bottom, top] in 0..1, the band it uses) or "full" (its own background, call M.ground()).
    three=True loads three.js for M.three(). images: {"cup": path or URL from find_images}, used as {{cup}} in html/css/js.
    title: 2-4 words the user sees in the list. why: one sentence, why this moment needs it."""
    if covers not in ("overlay", "full"):
        raise rb.ResolveError('covers is "overlay" or "full"')
    if covers == "overlay" and not zone:
        raise rb.ResolveError("Say which band the overlay uses: zone=[bottom, top], 0 bottom .. 1 top")
    local = {}
    for name, path in (images or {}).items():
        if not name.isidentifier():
            raise rb.ResolveError(f"Image name {name!r}: letters and digits only")
        if path.startswith(("http://", "https://")):
            path = im.download(path, os.path.join(rb.project_paths()["images"], "scenes"), name)
        local[name] = os.path.expanduser(path)
        if not os.path.isfile(local[name]):
            raise rb.ResolveError(f"File not found: {path}")
    return _remotion_overlay("Scene", {
        "html": html, "css": css, "js": js, "covers": covers, "zone": sorted(zone) if zone else None, "three": bool(three),
        "images": local, "title": title, "why": why,
        "keep_subtitles": keep_subtitles}, start_sec, end_sec, track, brand, "hyperframes")


@mcp.tool()
@_safe
def eg_cut(at_sec: float, style: str = "whip", duration: float | None = None, direction: str | None = None,
           focus_a: list[float] | None = None, focus_b: list[float] | None = None, size_a: float | None = None,
           size_b: float | None = None, shape: str = "round", color: str | None = None, why: str = "",
           brand: str | None = None, track: int | None = None) -> dict:
    """Transition made of the footage itself on both sides of a cut (snaps to the nearest cut within 0.6 s).
    Only where the user asked for transitions; read craft_guide("transitions") to choose. style: whip (camera whips,
    energy) | zoom (dive into a detail) | push (next shot slides over) | shape (brand shape opens the next shot) |
    slats | match (subject of A becomes subject of B; needs similar framing) | roll | light (warm light leak) |
    focus (soft, for a change of place or time). focus_a / focus_b: [x, y from the top] of the subject, 0..1.
    size_a / size_b: subject height in the frame (match). Left out, they come from the shot notes."""
    if style not in cuts.STYLES:
        raise rb.ResolveError(f"style: {', '.join(cuts.STYLES)}")
    if footage.load() is None:
        footage.analyze()
    footage.fresh_proxy()
    cut, a, b = footage.nearest_cut(at_sec)
    note = None if a else "No cut here: the transition runs inside one shot"
    d = max(0.3, min(1.2, duration or cuts.LENGTH[style]))
    if a:  # never longer than the shots around it
        d = min(d, 1.6 * min(a["end"] - a["start"], b["end"] - b["start"]))

    def focus(shot):
        seen = (shot or {}).get("seen") or {}
        return [seen["subject_x"], round(1 - seen["subject_y"], 3)] if "subject_x" in seen and "subject_y" in seen else None

    if not direction:  # carry on the movement the shot already has
        moves = (a or {}).get("moves_at_end", "still")
        direction = moves if moves != "still" else ("up" if style == "push" else "left")
    f = rb.fps()
    half = max(3, round(d * f / 2))
    t0 = max(0.0, (round(cut * f) - half) / f)
    props = {"style": style, "cut": round(cut, 4), "direction": direction, "shape": shape, "color": color, "why": why,
             "focusA": focus_a or focus(a), "focusB": focus_b or focus(b),
             "sizeA": size_a or ((a or {}).get("seen") or {}).get("subject_size"),
             "sizeB": size_b or ((b or {}).get("seen") or {}).get("subject_size")}
    cuts.clean_plates()
    res = _remotion_overlay("Cut", props, t0, t0 + 2 * half / f, track, brand, "hyperframes")
    return {**res, "cut_sec": round(cut, 3), **({"note_cut": note} if note else {})}


@mcp.tool()
@_safe
def eg_effect(start_sec: float, effects: list[dict], end_sec: float | None = None, why: str = "",
              track: int | None = None) -> dict:
    """An effect on the footage or over it. Read craft_guide("effects") first. effects: one, or a few that hit
    together: [{"kind": "push", "at": 0, "dur": 0.9, "strength": 1, "x": 0.5, "y": 0.4}, {"kind": "rgb"}]; at counts from
    start_sec. On the picture itself (made of the video's own frames, up to 4 s): push (fast zoom with motion blur), shake,
    rgb, glitch, focus (out of focus and back), wave, bw, leak (warm light), trail, smear (long shutter), freeze. Over the picture, any length:
    flash, burst, ring, lines, dust, grain, vignette, bars; for the film ones give end_sec.
    For a graphic use add_effects. Only where the moment asks for it; say why in one sentence."""
    fx = fxs.clean(effects, "footage")
    if not fx:
        raise rb.ResolveError("Give at least one effect")
    f = rb.fps()
    need = fxs.length(fx)
    if end_sec is None and need is None:
        raise rb.ResolveError("This effect lasts as long as you say: give end_sec")
    d = end_sec - start_sec if end_sec is not None else need + (0.1 if fxs.needs_picture(fx) else 0.05)
    t0 = max(0.0, round(start_sec * f) / f)
    t1 = t0 + max(4, round(d * f)) / f
    fx = fxs.clean(fx, "footage", t1 - t0)
    if not fxs.needs_picture(fx):
        return _remotion_overlay("Scene", {"html": "", "css": "", "js": "", "covers": "overlay", "effect": True, "fx": fx,
                                           "title": " + ".join(e["kind"] for e in fx).capitalize(), "why": why},
                                 t0, t1, track, None, "hyperframes")
    if t1 - t0 > fxs.MAX_FOOTAGE + 0.01:
        raise rb.ResolveError(f"An effect on the footage lasts up to {fxs.MAX_FOOTAGE:.0f} s; use a shorter moment")
    other = next((x for x in drafts.on_screen() if x["template"] in ("Cut", "Shot") and x["t0"] < t1 - 0.01 and x["t1"] > t0 + 0.01), None)
    if other:
        raise rb.ResolveError(f"There is already a {'transition' if other['template'] == 'Cut' else 'footage effect'} at "
                              f"{other['t0']:.2f}-{other['t1']:.2f} s ({other['id']}). Change that one: add_effects")
    footage.fresh_proxy()
    cuts.clean_plates()
    return _remotion_overlay("Shot", {"fx": fx, "why": why}, t0, t1, track, None, "hyperframes")


@mcp.tool()
@_safe
def add_effects(draft_id: str, effects: list[dict] | None = None, motion_blur: float | None = None) -> dict:
    """Effects on a graphic you made (scene, template, subtitles, transition, footage effect). effects replaces its list;
    [] takes them away: [{"kind": "shine", "target": ".t", "at": 0.9}, {"kind": "shake", "at": 1.2, "strength": 0.6}].
    Seconds count from the start of the graphic. target: a CSS selector inside it (none = the whole graphic).
    Kinds: shake, punch, rgb, glitch, focus, wave, bw, glow, shine, flash, leak, burst, ring, lines, dust, grain, vignette.
    motion_blur: 0 off, 1 like a film camera (default, always on), 2 strong. Read craft_guide("effects")."""
    d = drafts.get(draft_id)
    if not d:
        raise rb.ResolveError("No such graphic")
    if d["engine"] != "hyperframes":
        raise rb.ResolveError("Effects work on HyperFrames graphics")
    props = {}
    if effects is not None:
        props["fx"] = fxs.clean(effects, "footage" if d["template"] == "Shot" else "graphic", d["t1"] - d["t0"])
        if d["template"] == "Shot" and not props["fx"]:
            raise rb.ResolveError("A footage effect without effects is empty: use delete_draft")
    if motion_blur is not None:
        props["blur"] = max(0.0, min(2.0, float(motion_blur)))
    r = drafts.update(draft_id, props, kit_for=_kit)
    return {"draft": r["id"], "effects": r["props"].get("fx", []), "motion_blur": r["props"].get("blur", 1), "preview": r.get("preview"),
            "preview_error": r.get("preview_error")}


@mcp.tool()
@_safe
def eg_caption(text: str, start_sec: float, end_sec: float, highlight: list[str] | None = None,
               style: str = "pill", y: float | None = None, x: float = 0.5, size_px: float | None = None,
               fill: str | None = None, text_color: str | None = None, motion_in: str | None = None,
               float_px: float = 0.0, highlight_style: str = "color", icon: str | None = None,
               renderer: str = "auto", brand: str | None = None, track: int | None = None) -> dict:
    """Caption/key phrase, words revealing one by one. style: pill | accent | glass | outline | plain.
    highlight: words drawn in the accent color; highlight_style: color | marker | underline.
    float_px > 0 adds a gentle idle hover (6-10 for floating cards). icon: optional emoji before text.
    y: 0 bottom .. 1 top (default from brand). size_px: text height at 1080 wide."""
    if renderer in ("auto", "remotion", "hyperframes"):
        return _remotion_overlay("Caption", {
            "text": text, "highlight": highlight or [], "highlightStyle": highlight_style, "style": style,
            "fill": fill, "textColor": text_color, "y": y, "x": x, "sizePx": size_px, "floatPx": float_px,
            "icon": icon}, start_sec, end_sec, track, brand)
    k = _kit(brand)
    return _overlay(lambda fr: ex.caption_pill(fr, k, text, start_sec, end_sec, highlight, y, x, style,
                                               fill, text_color, size_px, motion_in, float_px),
                    start_sec, end_sec, track)


@mcp.tool()
@_safe
def eg_headline(lead: str, keyword: str, start_sec: float, end_sec: float, keyword_sec: float | None = None,
                y: float | None = None, key_scale: float = 6.0, key_color: str | None = None,
                key_font: str = "display", italic_key: bool = False, renderer: str = "auto",
                brand: str | None = None, track: int | None = None) -> dict:
    """Kinetic headline above the speaker: small lead line ("Nobody cares what you") then a huge
    keyword ("sell") in the display font + accent color at keyword_sec (timeline sec, when it is
    spoken). key_font: display | sans."""
    if renderer in ("auto", "remotion", "hyperframes"):
        return _remotion_overlay("Headline", {
            "lead": lead, "keyword": keyword, "y": y, "keyScale": key_scale, "keyColor": key_color,
            "keyFont": key_font, "italicKey": italic_key,
            "keywordSec": None if keyword_sec is None else max(0.0, keyword_sec - start_sec)},
            start_sec, end_sec, track, brand)
    k = _kit(brand)
    return _overlay(lambda fr: ex.headline(fr, k, lead, keyword, start_sec, end_sec, 0.78 if y is None else y, keyword_sec,
                                           key_scale=min(key_scale, 2.5), key_color=key_color, key_font=key_font),
                    start_sec, end_sec, track)


@mcp.tool()
@_safe
def eg_title_card(title: str, start_sec: float, end_sec: float, highlight: list[str] | None = None,
                  kicker: str = "", number: str | None = None, sub: str = "", bg: str | None = None,
                  ink: str | None = None, transition: str = "wipe", scale: float = 1.0,
                  brand: str | None = None, track: int | None = None) -> dict:
    """ONLY when the reference reel has full-screen cards or the user asks for them; never by default.
    FULL-SCREEN title card that covers the video (reel-style interstitial, e.g. a cream card
    "3 nerves you can mobilize" or a section card "2 · Radial nerve"). Use for section breaks or the
    hook/CTA when the reference reel has such cards; keep them short (1-2.5 s). highlight: words in the
    accent color. number: section badge. bg/ink: card and text colors (default: the reel theme's
    cardBg/cardInk, else cream #F3EDE3 + dark ink). transition: wipe | fade. HyperFrames only."""
    return _remotion_overlay("TitleCard", {
        "title": title, "highlight": highlight or [], "kicker": kicker, "number": number, "sub": sub,
        "bg": bg, "ink": ink, "transition": transition if transition in ("wipe", "fade") else "wipe",
        "scale": scale, "y": 0.5}, start_sec, end_sec, track, brand, "hyperframes")


@mcp.tool()
@_safe
def eg_transition(at_sec: float, style: str = "wipe", duration: float = 0.5, color: str | None = None,
                  direction: str = "left", track: int | None = None) -> dict:
    """ONLY when the reference reel uses such transitions or the user asks; never by default.
    Graphic transition centered on a cut or section change at at_sec (timeline sec), copied from the
    reference reel: wipe (color panel sweeps across) | flash (white flash) | circle | bars | blur.
    color: default accent (flash: white). direction (wipe): left | right | up | down. 0.3-0.7 s.
    It covers the frame for a moment, so the cut underneath is hidden. HyperFrames only."""
    d = max(0.2, min(1.5, float(duration)))
    return _remotion_overlay("Transition", {
        "style": style if style in ("wipe", "flash", "circle", "bars", "blur") else "wipe",
        "color": color, "direction": direction, "y": 0.5}, max(0.0, at_sec - d / 2), at_sec + d / 2,
        track, None, "hyperframes")


@mcp.tool()
@_safe
def eg_list(items: list[dict], end_sec: float, x: float = 0.5, y_top: float | None = None, colored: bool = True,
            direction: str = "right", size_px: float | None = None, numbered: bool = False,
            renderer: str = "auto", brand: str | None = None, track: int | None = None) -> dict:
    """List that builds up as the speaker names things: items=[{"text": "Late payments",
    "start": 3.0, "highlight": [..]}]. colored=True uses the brand palette per item, False uses
    the surface color. direction: right | left | up | down (where items slide from)."""
    t0 = min(i["start"] for i in items)
    if renderer in ("auto", "remotion", "hyperframes"):
        rel = [{**i, "start": round(i["start"] - t0 + 0.05, 3)} for i in items]
        return _remotion_overlay("List", {"items": rel, "y": y_top, "x": x, "colored": colored,
                                          "from": direction if direction in ("left", "right", "up") else "right",
                                          "numbered": numbered, "sizePx": size_px}, t0, end_sec, track, brand,
                                 renderer)
    k = _kit(brand)
    return _overlay(lambda fr: ex.list_items(fr, k, items, end_sec, x, 0.4 if y_top is None else y_top, colored=colored,
                                             direction=direction, size_px=size_px), t0, end_sec, track)


@mcp.tool()
@_safe
def eg_big_word(text: str, start_sec: float, end_sec: float, y: float | None = None, color: str | None = None,
                size_px: float | None = None, glow: bool = True, outline: bool = False,
                renderer: str = "auto", brand: str | None = None, track: int | None = None) -> dict:
    """Huge display-font hook word (e.g. "Denied") with blur-in and slow zoom. outline=True draws
    it as a hollow stroke."""
    if renderer in ("auto", "remotion", "hyperframes"):
        return _remotion_overlay("BigWord", {"text": text, "y": y, "color": color, "sizePx": size_px,
                                             "outline": outline}, start_sec, end_sec, track, brand)
    k = _kit(brand)
    return _overlay(lambda fr: ex.big_word(fr, k, text, start_sec, end_sec, 0.72 if y is None else y, color, size_px, glow),
                    start_sec, end_sec, track)


@mcp.tool()
@_safe
def project_folder(path: str | None = None) -> dict:
    """Where this project's rendered graphics and downloaded images are saved: the folder of the Motion
    project open in the panel. path (only when no Motion project is open): use another folder."""
    if path:
        if projects.active():
            raise rb.ResolveError("The files belong to the open Motion project. To use another folder, the user "
                                  "creates or opens a project there (Projects tab).")
        rb.set_project_dir(path)
    return {"project": rb.project().GetName(), **rb.project_paths()}


@mcp.tool()
@_safe
def eg_stack(top: str, bottom: str, start_sec: float, end_sec: float, y: float | None = None,
             pill_color: str | None = None, renderer: str = "auto", brand: str | None = None,
             track: int | None = None) -> dict:
    """Two-tier label: caps line on top + outlined glowing accent pill below
    (e.g. "STRONGER PRESENCE" / "GREATER TRUST"). Remotion only."""
    return _remotion_overlay("Stack", {"top": top, "bottom": bottom, "y": y, "pillColor": pill_color},
                             start_sec, end_sec, track, brand)


@mcp.tool()
@_safe
def eg_kinetic(words: list[dict], start_sec: float, end_sec: float, y: float | None = None,
               size_px: float | None = None, renderer: str = "auto", brand: str | None = None,
               track: int | None = None) -> dict:
    """Fast one-word-at-a-time kinetic captions for CTA / high-energy parts.
    words: [{"text": "Just", "start": 12.30, "end": 12.55, "accent": false}, ...] with times in
    TIMELINE seconds (from transcribe_words); they are shifted to the clip start automatically."""
    rel = [{"text": w["text"], "start": max(0.0, float(w["start"]) - start_sec),
            **({"end": float(w["end"]) - start_sec} if w.get("end") is not None else {}),
            "accent": bool(w.get("accent", False))} for w in words]
    return _remotion_overlay("Kinetic", {"words": rel, "y": y, "sizePx": size_px}, start_sec, end_sec, track, brand)


@mcp.tool()
@_safe
def eg_lower_third(name: str, role: str, start_sec: float, end_sec: float, y: float = 0.2,
                   renderer: str = "auto", brand: str | None = None, track: int | None = None) -> dict:
    """Name + role plate wiping in from the left with an accent bar."""
    if renderer in ("auto", "remotion", "hyperframes"):
        return _remotion_overlay("LowerThird", {"name": name, "role": role, "y": y}, start_sec, end_sec, track, brand)
    k = _kit(brand)
    return _overlay(lambda fr: ex.lower_third(fr, k, name, role, start_sec, end_sec, y), start_sec, end_sec, track)


@mcp.tool()
@_safe
def eg_counter(value: float, start_sec: float, end_sec: float, label: str = "", prefix: str = "",
               suffix: str = "", decimals: int = 0, count_sec: float = 1.2, y: float = 0.62,
               color: str | None = None, style: str = "plain", renderer: str = "auto",
               brand: str | None = None, track: int | None = None) -> dict:
    """Number counting up from 0 (e.g. prefix="$", value=12500, suffix="+", label="clients").
    style: plain | glass | pill."""
    if renderer in ("auto", "remotion", "hyperframes"):
        return _remotion_overlay("Counter", {"value": value, "prefix": prefix, "suffix": suffix,
                                             "decimals": decimals, "label": label, "countSec": count_sec,
                                             "y": y, "color": color, "style": style}, start_sec, end_sec, track, brand)
    k = _kit(brand)
    return _overlay(lambda fr: ex.counter(fr, k, value, start_sec, end_sec, label, prefix, suffix,
                                          decimals, count_sec, y, color), start_sec, end_sec, track)


@mcp.tool()
@_safe
def eg_focus_brackets(start_sec: float, end_sec: float, x: float = 0.5, y: float = 0.62, w: float = 0.45,
                      h: float = 0.28, color: str = "#FFFFFF", renderer: str = "auto",
                      brand: str | None = None, track: int | None = None) -> dict:
    """Camera-focus corner brackets around a region (x, y = center, w, h in frame fractions)."""
    if renderer in ("auto", "remotion", "hyperframes"):
        return _remotion_overlay("Brackets", {"x": x, "y": y, "w": w, "h": h, "color": color},
                                 start_sec, end_sec, track, brand)
    k = _kit(brand)
    return _overlay(lambda fr: ex.focus_brackets(fr, k, start_sec, end_sec, x, y, w, h, color),
                    start_sec, end_sec, track)


@mcp.tool()
@_safe
def eg_image_card(source: str, start_sec: float, end_sec: float, x: float = 0.5, y: float | None = None,
                  w: float | None = None, frame: str = "card", tilt: float = 0.0, caption: str | None = None,
                  float_px: float = 0.0, keyword: str = "", credits: dict | None = None,
                  renderer: str = "auto", brand: str | None = None, track: int | None = None) -> dict:
    """Image as a designed element: rounded card with shadow, polaroid, or phone frame, springing in,
    slow Ken Burns zoom, gentle float. source: local path or URL (downloaded to the project folder).
    frame: card | polaroid | phone | none. tilt in degrees."""
    kw = im.safe_name(keyword or "misc")
    if source.startswith(("http://", "https://")):
        path = im.download(source, os.path.join(rb.project_paths()["images"], kw), keyword or "image", credits)
    else:
        path = os.path.expanduser(source)
        if not os.path.exists(path):
            raise rb.ResolveError(f"File not found: {path}")
    # HyperFrames reads the project's own picture; only Remotion needs a copy in its public folder
    src = os.path.abspath(path) if _pick_engine("ImageCard", renderer) == "hyperframes" else rr.stage_asset(path)
    res = _remotion_overlay("ImageCard", {"src": src, "x": x, "y": y, "w": w, "frame": frame, "tilt": tilt,
                                          "caption": caption, "floatPx": float_px, "srcPath": path}, start_sec, end_sec, track, brand,
                             renderer)
    res["image"] = path
    return res


@mcp.tool()
@_safe
def eg_backdrop(start_sec: float, end_sec: float, grid: bool = True, glow: bool = False,
                brand: str | None = None, track: int | None = None) -> dict:
    """Full-frame brand background clip (paper color + grid / accent glow). Put it on a track BELOW a
    speaker shrunk with eg_speaker_card(grid=False), or use it for full-screen title moments."""
    return _remotion_overlay("Backdrop", {"grid": grid, "glow": glow}, start_sec, end_sec, track, brand)


@mcp.tool()
@_safe
def preview_graphic(template: str, props: dict, at_sec: float = 1.0, duration_sec: float = 3.0,
                    brand: str | None = None, width: int = 540):
    """Render ONE still frame of a Remotion template without touching the timeline (cheap design
    check). template: Caption | Headline | List | Counter | LowerThird | BigWord | Brackets |
    ImageCard | Backdrop. props as in the eg_* tools (camelCase, times relative to the graphic)."""
    kit = _kit(brand)
    try:
        w, h = rb.resolution()
        f = rb.fps()
    except Exception:
        w, h, f = 1080, 1920, 30.0
    out = os.path.join(rb.project_paths()["previews"], f"{template}_{int(time.time() * 1000)}.png")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    rr.render_still(template, props, kit, w, h, f, duration_sec, at_sec, out)
    try:
        from PIL import Image as PILImage
        bgc = kit["colors"]["background"]
        fg = PILImage.open(out).convert("RGBA")
        base = PILImage.new("RGBA", fg.size, bgc)  # show it over the brand background
        comp = PILImage.alpha_composite(base, fg).convert("RGB")
        comp.thumbnail((width, width * 2))
        small = out[:-4] + "_small.jpg"
        comp.save(small, quality=85)
        out = small
    except Exception:
        pass
    return Image(path=out)


@mcp.tool()
@_safe
def eg_speaker_card(clip_track: int = 1, at_sec: float = 0.0, scale: float | None = None,
                    x: float | None = None, y: float | None = None, radius_px: float | None = None,
                    start_sec: float | None = None, end_sec: float | None = None, grid: bool = True,
                    brand: str | None = None) -> dict:
    """Put the speaker clip (video track `clip_track`, the clip under `at_sec`) into a rounded card
    over the brand background (paper color + grid). start_sec/end_sec animate from/back to full
    frame; omit them to keep the card for the whole clip."""
    k = _kit(brand)
    return _clip_effect(clip_track, at_sec, lambda fr, t0, t1: ex.speaker_card(
        fr, k, t1, scale, x, y, radius_px, start_sec, end_sec, grid))


@mcp.tool()
@_safe
def eg_punch_in(start_sec: float, end_sec: float, clip_track: int = 1, zoom: float = 1.18,
                x: float = 0.5, y: float = 0.62) -> dict:
    """Smooth push-in on the speaker clip between start_sec and end_sec toward (x, y)."""
    return _clip_effect(clip_track, start_sec, lambda fr, t0, t1: ex.punch_in(fr, start_sec, end_sec, zoom, x, y))


@mcp.tool()
@_safe
def eg_focus_blur(start_sec: float, end_sec: float, clip_track: int = 1, blur: float = 18.0,
                  darken: float = 0.55) -> dict:
    """Blur and darken the speaker clip while cards/lists are on screen."""
    return _clip_effect(clip_track, start_sec, lambda fr, t0, t1: ex.focus_blur(fr, start_sec, end_sec, blur, darken))


@mcp.tool()
@_safe
def preview_frame(at_sec: float, width: int = 540):
    """Render the timeline frame at `at_sec` and return it as an image, to check graphics visually."""
    path = rb.export_frame(at_sec)
    try:
        from PIL import Image as PILImage
        im_ = PILImage.open(path).convert("RGB")
        im_.thumbnail((width, width * 2))
        small = path.rsplit(".", 1)[0] + "_small.jpg"
        im_.save(small, quality=85)
        path = small
    except Exception:
        pass
    return Image(path=path)

@mcp.tool()
@_safe
def run_resolve_python(code: str) -> dict:
    """Escape hatch for anything the other tools don't cover. Runs Python with `resolve`,
    `project`, `timeline`, `fx` (fusion helpers) and `rb` (bridge) in scope.
    Assign to `result` to return a value. Explain to the user what you're about to change."""
    env = {"resolve": rb.resolve(), "project": rb.project(), "timeline": rb.timeline(),
           "fx": fx, "rb": rb, "result": None}
    exec(compile(code, "<claude>", "exec"), env)
    r = env.get("result")
    try:
        json.dumps(r)
    except TypeError:
        r = repr(r)
    return {"result": r}


def main():
    mcp.run()


if __name__ == "__main__":
    main()
