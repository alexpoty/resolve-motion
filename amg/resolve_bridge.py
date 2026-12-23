"""Thin, safe wrapper around the DaVinci Resolve scripting API.

Needs Resolve (Studio) running with
Preferences > System > General > External scripting using = Local.
"""
from __future__ import annotations

import glob
import importlib.machinery
import importlib.util
import os
import re
import struct
import sys
import time
import zlib

from . import fusion as fx

_DEFAULTS = {
    "darwin": (
        "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting",
        "/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion/fusionscript.so",
    ),
    "win32": (
        os.path.expandvars(r"%PROGRAMDATA%\Blackmagic Design\DaVinci Resolve\Support\Developer\Scripting"),
        r"C:\Program Files\Blackmagic Design\DaVinci Resolve\fusionscript.dll",
    ),
    "linux": ("/opt/resolve/Developer/Scripting", "/opt/resolve/libs/Fusion/fusionscript.so"),
}

WORK_DIR = os.path.expanduser(os.environ.get("AMG_WORK_DIR", "~/Movies/ResolveMotion"
                                             if sys.platform == "darwin" else "~/ResolveMotion"))


class ResolveError(RuntimeError):
    pass


def _load_dvr():
    plat = "linux" if sys.platform.startswith("linux") else sys.platform
    api, lib = _DEFAULTS.get(plat, _DEFAULTS["linux"])
    api = os.environ.setdefault("RESOLVE_SCRIPT_API", api)
    lib = os.environ.setdefault("RESOLVE_SCRIPT_LIB", lib)
    mod_dir = os.path.join(api, "Modules")
    if mod_dir not in sys.path:
        sys.path.append(mod_dir)
    try:
        import DaVinciResolveScript as dvr  # type: ignore
        return dvr
    except ImportError:
        pass
    if not os.path.exists(lib):
        raise ResolveError(f"fusionscript not found at {lib}. Is DaVinci Resolve installed?")
    loader = importlib.machinery.ExtensionFileLoader("fusionscript", lib)
    spec = importlib.util.spec_from_file_location("fusionscript", lib, loader=loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


_resolve = None


def resolve():
    global _resolve
    if _resolve is not None:
        try:
            if _resolve.GetProductName():
                return _resolve
        except Exception:
            _resolve = None
    dvr = _load_dvr()
    r = dvr.scriptapp("Resolve")
    if r is None:
        raise ResolveError(
            "Cannot connect to Resolve. Open DaVinci Resolve and set "
            "Preferences > System > General > External scripting using = Local.")
    _resolve = r
    return r


def project():
    p = resolve().GetProjectManager().GetCurrentProject()
    if not p:
        raise ResolveError("No project open in Resolve.")
    return p


def timeline():
    t = project().GetCurrentTimeline()
    if not t:
        raise ResolveError("No timeline open. Open a timeline on the Edit page.")
    return t


def uid(obj) -> str | None:
    """Stable id of a Resolve object (survives renaming); None on versions without it."""
    try:
        return obj.GetUniqueId() or None
    except Exception:
        return None


def safe_name(name: str) -> str:
    return re.sub(r"[^\w\-. ]+", "_", name).strip() or "project"


def require_target() -> None:
    from . import projects
    projects.require_target()


def fps() -> float:
    v = timeline().GetSetting("timelineFrameRate") or project().GetSetting("timelineFrameRate")
    return float(str(v).split()[0])


def resolution():
    """Current TIMELINE size (a vertical 1080x1920 timeline can live in a 4K project)."""
    for src in (timeline, project):
        try:
            o = src()
            w, h = o.GetSetting("timelineResolutionWidth"), o.GetSetting("timelineResolutionHeight")
            if w and h:
                return int(w), int(h)
        except Exception:
            continue
    raise ResolveError("Can't read timeline resolution")


def sec_to_frame(t: float) -> int:
    return int(timeline().GetStartFrame()) + int(round(t * fps()))


# ---------------------------------------------------------------- inspection
def status() -> dict:
    r = resolve()
    out = {"product": r.GetProductName(), "version": r.GetVersionString()}
    try:
        p = project()
        out["project"] = p.GetName()
        tl = p.GetCurrentTimeline()
        out["timeline"] = tl.GetName() if tl else None
        if tl:
            out["fps"] = fps()
            out["resolution"] = resolution()
    except ResolveError as e:
        out["warning"] = str(e)
    return out


def timeline_info(max_items: int = 200) -> dict:
    tl = timeline()
    f = fps()
    start = int(tl.GetStartFrame())
    info = {"name": tl.GetName(), "fps": f, "resolution": resolution(),
            "duration_sec": round((int(tl.GetEndFrame()) - start) / f, 3), "tracks": []}
    n = 0
    for kind in ("video", "audio", "subtitle"):
        for i in range(1, int(tl.GetTrackCount(kind)) + 1):
            items = []
            for it in tl.GetItemListInTrack(kind, i) or []:
                if n >= max_items:
                    break
                n += 1
                items.append({"name": it.GetName(),
                              "start_sec": round((it.GetStart() - start) / f, 3),
                              "end_sec": round((it.GetEnd() - start) / f, 3)})
            info["tracks"].append({"type": kind, "index": i, "name": tl.GetTrackName(kind, i), "items": items})
    return info


def item_at(track: int, t: float, kind: str = "video"):
    tl = timeline()
    fr = sec_to_frame(t)
    for it in tl.GetItemListInTrack(kind, track) or []:
        if it.GetStart() <= fr < it.GetEnd():
            return it
    raise ResolveError(f"No {kind} clip on track {track} at {t:.2f}s")


def item_times(it) -> tuple[float, float]:
    start = int(timeline().GetStartFrame())
    f = fps()
    return (it.GetStart() - start) / f, (it.GetEnd() - start) / f


# --------------------------------------------------------------------- audio
def sound_signature() -> str:
    """Changes when audio clips on the timeline are added, moved, trimmed, replaced or muted with their track."""
    import hashlib
    tl = timeline()
    parts = []
    for i in range(1, int(tl.GetTrackCount("audio")) + 1):
        try:
            on = bool(tl.GetIsTrackEnabled("audio", i))
        except Exception:
            on = True
        for it in tl.GetItemListInTrack("audio", i) or []:
            try:
                off = it.GetLeftOffset()
            except Exception:
                off = None
            src = clip_path(it)  # replaced or relinked audio keeps its name and timing
            try:
                made = int(os.path.getmtime(src)) if src else None
            except OSError:
                made = None
            parts.append((i, on, it.GetName(), it.GetStart(), it.GetEnd(), off, src, made))
    return hashlib.sha1(repr(parts).encode()).hexdigest()[:16]


def render_timeline_audio(timeout: float = 600) -> str:
    """Render the timeline's audio mix to a WAV and return its path."""
    require_target()
    p = project()
    out_dir = project_paths()["audio"]
    os.makedirs(out_dir, exist_ok=True)
    name = f"mix_{int(time.time())}"
    p.SetCurrentRenderMode(1)
    # GetRenderFormats() -> {"Wave": "wav", ...}; SetCurrentRenderFormatAndCodec wants the short name ("wav").
    formats = p.GetRenderFormats() or {}
    names = [str(v) for v in formats.values()]
    cands = [n for n in names if n.lower() == "wav"] + [n for n in names if n.lower() in ("mov", "mp4")] + ["wav"]
    ok = False
    for fmt in cands:
        codecs = p.GetRenderCodecs(fmt) or {}
        order = [v for k, v in codecs.items() if "pcm" in (str(k) + str(v)).lower()] + list(codecs.values())
        if any(p.SetCurrentRenderFormatAndCodec(fmt, c) for c in order or [""]):
            ok = True
            break
    if not ok:
        return _audio_from_proxy(out_dir, name)
    p.SetRenderSettings({"SelectAllFrames": True, "ExportVideo": False, "ExportAudio": True,
                         "TargetDir": out_dir, "CustomName": name})
    job = p.AddRenderJob()
    if not job:
        raise ResolveError("AddRenderJob failed")
    try:
        p.StartRendering([job], False)
        t0 = time.time()
        while p.IsRenderingInProgress():
            if time.time() - t0 > timeout:
                p.StopRendering()
                raise ResolveError("Audio render timed out")
            time.sleep(0.5)
        st = p.GetRenderJobStatus(job) or {}
        if str(st.get("JobStatus", "")).lower() not in ("complete", "completed"):
            raise ResolveError(f"Render failed: {st}")
    finally:
        try:
            p.DeleteRenderJob(job)
        except Exception:
            pass
    files = sorted(glob.glob(os.path.join(out_dir, name + "*")))
    if not files:
        raise ResolveError("Render finished but no file found")
    if not files[0].lower().endswith(".wav"):  # rendered into a video container -> pull the audio out
        return _to_wav(files[0], os.path.join(out_dir, name + ".wav"))
    return files[0]


def _to_wav(src: str, dst: str) -> str:
    import subprocess
    import imageio_ffmpeg
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-v", "error", "-i", src, "-vn", "-ac", "1",
                    "-ar", "16000", "-c:a", "pcm_s16le", dst], check=True, timeout=600)
    return dst


def _audio_from_proxy(out_dir: str, name: str) -> str:
    """Fallback when no audio-only format can be set: render the small preview video, take its audio."""
    try:
        vid = render_timeline_proxy(out_dir)
    except Exception as e:
        raise ResolveError(f"Could not render timeline audio (no usable render format): {e}")
    return _to_wav(vid, os.path.join(out_dir, name + ".wav"))


def footage_cuts() -> list:
    """Edit points of the user's own clips on the open timeline, in seconds."""
    tl = timeline()
    a = int(tl.GetStartFrame())
    out = set()
    for i in range(1, int(tl.GetTrackCount("video")) + 1):
        for it in tl.GetItemListInTrack("video", i) or []:
            if not _is_ours(it):
                out |= {int(it.GetStart()) - a, int(it.GetEnd()) - a}
    return [round(f / fps(), 4) for f in sorted(out) if f > 0]


def picture_signature() -> str:
    """Changes when the user's clips are cut, moved or replaced; Motion's own graphics don't count."""
    import hashlib
    tl = timeline()
    rows = []
    for i in range(1, int(tl.GetTrackCount("video")) + 1):
        for it in tl.GetItemListInTrack("video", i) or []:
            if not _is_ours(it):
                rows.append([i, int(it.GetStart()), int(it.GetEnd()), it.GetName(), clip_path(it)])
    return hashlib.sha1(repr([tl.GetName(), rows]).encode()).hexdigest()[:16]


def markers() -> list:
    """Timeline markers: [{at_sec, color, name, note}]."""
    f = fps()
    return [{"at_sec": round(float(k) / f, 3), "color": v.get("color", ""), "name": v.get("name", ""), "note": v.get("note", "")}
            for k, v in sorted((timeline().GetMarkers() or {}).items(), key=lambda x: float(x[0]))]


def _codec(p, wanted: tuple) -> None:
    """Pick the first render format and codec Resolve accepts. wanted: ((format, words in the codec name), ...)."""
    formats = [str(v) for v in (p.GetRenderFormats() or {}).values()]
    for fmt, words in wanted:
        real = next((f for f in formats if f.lower() == fmt), fmt)
        codecs = p.GetRenderCodecs(real) or {}
        for k, v in codecs.items():
            name = (str(k) + str(v)).lower().replace(" ", "").replace(".", "")
            if any(w in name for w in words) and p.SetCurrentRenderFormatAndCodec(real, v):
                return
    raise ResolveError("Resolve offers no usable video format for this render")


def render_range(t0: float, t1: float, out_dir: str, timeout: float = 900, from_zero: bool = False) -> str:
    """Render a short piece of the timeline at full size without sound (frames for a transition).
    from_zero: count MarkIn/MarkOut from 0 instead of the timeline's start timecode."""
    require_target()
    p, tl = project(), timeline()
    os.makedirs(out_dir, exist_ok=True)
    name = f"range_{int(time.time() * 1000)}"
    w, h = resolution()
    p.SetCurrentRenderMode(1)
    _codec(p, (("mov", ("prores422hq", "prores422", "prores")), ("mov", ("dnxhr", "dnxhd")), ("mp4", ("h264", "264")),
               ("mov", ("h264", "264"))))
    start = 0 if from_zero else int(tl.GetStartFrame())
    a, b = start + int(round(t0 * fps())), start + int(round(t1 * fps())) - 1
    p.SetRenderSettings({"SelectAllFrames": False, "MarkIn": a, "MarkOut": b, "ExportVideo": True, "ExportAudio": False,
                         "FormatWidth": w, "FormatHeight": h, "TargetDir": out_dir, "CustomName": name})
    try:
        return _run_job(p, out_dir, name, timeout)
    finally:  # the Deliver page goes back to "entire timeline"
        p.SetRenderSettings({"SelectAllFrames": True})


def _run_job(p, out_dir: str, name: str, timeout: float) -> str:
    job = p.AddRenderJob()
    if not job:
        raise ResolveError("AddRenderJob failed")
    try:
        p.StartRendering([job], False)
        t0 = time.time()
        while p.IsRenderingInProgress():
            if time.time() - t0 > timeout:
                p.StopRendering()
                raise ResolveError("Resolve render timed out")
            time.sleep(0.25)
        st = p.GetRenderJobStatus(job) or {}
        if str(st.get("JobStatus", "")).lower() not in ("complete", "completed"):
            raise ResolveError(f"Render failed: {st}")
    finally:
        try:
            p.DeleteRenderJob(job)
        except Exception:
            pass
    files = sorted(glob.glob(os.path.join(out_dir, name + "*")))
    if not files:
        raise ResolveError("Render finished but no file found")
    return files[0]


def render_timeline_proxy(out_dir: str, max_side: int = 960, timeout: float = 1800) -> str:
    """Render the whole timeline to a small H.264 MP4 (video + audio) for the panel's live preview."""
    require_target()
    p = project()
    tl = timeline()
    os.makedirs(out_dir, exist_ok=True)
    name = f"proxy_{int(time.time())}"
    w, h = resolution()
    k = max_side / max(w, h)
    pw, ph = max(2, int(w * k) // 2 * 2), max(2, int(h * k) // 2 * 2)
    p.SetCurrentRenderMode(1)
    formats = p.GetRenderFormats() or {}
    fmt = next((v for k2, v in formats.items() if str(v).lower() == "mp4"), None) \
        or next((v for k2, v in formats.items() if str(v).lower() == "mov"), None) or "mov"
    codecs = p.GetRenderCodecs(fmt) or {}
    order = [v for k2, v in codecs.items() if "264" in (str(k2) + str(v))] + list(codecs.values())
    if not any(p.SetCurrentRenderFormatAndCodec(fmt, c) for c in order or [""]):
        raise ResolveError(f"Could not set render format {fmt}")
    p.SetRenderSettings({"SelectAllFrames": True, "ExportVideo": True, "ExportAudio": True,
                         "FormatWidth": pw, "FormatHeight": ph, "TargetDir": out_dir, "CustomName": name})
    return _run_job(p, out_dir, name, timeout)


# ------------------------------------------------------------- media pool
def _find_bin(root, bin_id: str):
    for f in root.GetSubFolderList() or []:
        if uid(f) == bin_id:
            return f
        hit = _find_bin(f, bin_id)
        if hit:
            return hit
    return None


GRAPHICS_BIN = re.compile(r"^\d*[\s_.-]*graphics$", re.I)  # "04_GRAPHICS" in the user's project structure


def graphics_bin(root):
    """The project's own graphics bin, at the top or one level down. None: the project has no such structure."""
    top = root.GetSubFolderList() or []
    for f in [*top, *(s for t in top for s in t.GetSubFolderList() or [])]:
        if GRAPHICS_BIN.match(f.GetName() or ""):
            return f
    return None


def media_bin():
    """Media Pool bin for everything Motion imports: named after the timeline, inside the project's graphics
    bin (04_GRAPHICS) if there is one. An existing bin with that name is reused, and an open Motion project remembers its bin if the timeline or bin is renamed."""
    from . import projects
    mp = project().GetMediaPool()
    root = mp.GetRootFolder()
    saved = (projects.active() or {}).get("bin") or {}
    found = _find_bin(root, saved["uid"]) if saved.get("uid") else None
    name = saved.get("name") or timeline().GetName()
    if not found:
        home = graphics_bin(root) or root
        found = next((f for f in (home.GetSubFolderList() or []) if f.GetName() == name), None)
    if not found:
        found = mp.AddSubFolder(home, name)
    if not found:
        raise ResolveError(f"Could not create the Media Pool bin \"{name}\"")
    now = {"name": found.GetName(), "uid": uid(found)}
    if now != saved:
        projects.update(bin=now)
    return found


def _child_bin(folder, name: str, plain):
    return next((x for x in (folder.GetSubFolderList() or []) if plain(x.GetName()) == plain(name)), None)


def mirror_bin(parts: list, plain):
    """Bin for a file kept in <video project>/<parts>: the user's bins mirror the folders on disk, so
    02_AUDIO/MUSIC goes to the bin of that name, made when only its parent is there. plain() makes names
    comparable. Without mirrored bins: the timeline's bin, or the top of the Media Pool."""
    from . import projects
    mp = project().GetMediaPool()
    root = mp.GetRootFolder()
    if parts:
        for start in [root, *(root.GetSubFolderList() or [])]:
            hit = _child_bin(start, parts[0], plain)
            if hit:
                for name in parts[1:]:
                    hit = _child_bin(hit, name, plain) or mp.AddSubFolder(hit, name) or hit
                return hit
    return media_bin() if projects.target_state()["ok"] and project().GetCurrentTimeline() else root


def make_bins(template: dict, plain) -> int:
    """Make the bins {top: [inside, ...]} that are not in the Media Pool yet. Returns how many were made."""
    mp = project().GetMediaPool()
    root, made = mp.GetRootFolder(), 0
    try:
        before = mp.GetCurrentFolder()
    except Exception:
        before = None

    def ensure(parent, name):
        nonlocal made
        hit = _child_bin(parent, name, plain)
        if not hit:
            hit = mp.AddSubFolder(parent, name)
            if not hit:
                raise ResolveError(f"Could not create the Media Pool bin \"{name}\"")
            made += 1
        return hit
    try:
        for top, subs in template.items():
            t = ensure(root, top)
            for s in subs:
                ensure(t, s)
    finally:
        if before:
            mp.SetCurrentFolder(before)
    return made


def missing_bins(template: dict, plain) -> int:
    root, n = project().GetMediaPool().GetRootFolder(), 0
    for top, subs in template.items():
        t = _child_bin(root, top, plain)
        n += (not t) + sum(not (t and _child_bin(t, s, plain)) for s in subs)
    return n


def move_clips(clips: list, folder) -> list:
    """Move clips to another bin; timelines keep using them. Returns those that really arrived."""
    project().GetMediaPool().MoveClips(clips, folder)
    there = {uid(c) for c in folder.GetClipList() or []}
    return [c for c in clips if uid(c) in there]


def relink(clips: list, path: str) -> bool:
    """Point clips at a file of the same name in another folder. True only when Resolve itself reports the new path."""
    from .follow import wait_for

    def there():
        return all(os.path.exists(f) and os.path.samefile(f, path) for f in (c.GetClipProperty("File Path") or "" for c in clips))
    project().GetMediaPool().RelinkClips(clips, os.path.dirname(path))
    return wait_for(there)


def drop_empty_bin(name: str) -> None:
    """Remove a bin of the Master bin once nothing is left in it, bins inside included. Anything still there keeps it."""
    mp = project().GetMediaPool()

    def empty(f):
        return not (f.GetClipList() or []) and all(empty(x) for x in f.GetSubFolderList() or [])
    for b in mp.GetRootFolder().GetSubFolderList() or []:
        if b.GetName() == name and empty(b):
            try:
                if uid(mp.GetCurrentFolder()) == uid(b):
                    mp.SetCurrentFolder(mp.GetRootFolder())
                mp.DeleteFolders([b])
            except Exception:
                pass    # an empty bin does no harm


def import_media(paths: list, folder=None) -> list:
    """Import files into a bin (default: the timeline's), leaving the bin the user has open as it was."""
    mp = project().GetMediaPool()
    try:
        before = mp.GetCurrentFolder()
    except Exception:
        before = None
    mp.SetCurrentFolder(folder or media_bin())
    try:
        items = mp.ImportMedia(list(paths)) or []
    finally:
        if before:
            mp.SetCurrentFolder(before)
    if not items:
        raise ResolveError(f"ImportMedia failed for {paths}")
    return items


def clip_path(it) -> str:
    """File behind a timeline item ('' for titles, generators, compound clips)."""
    try:
        mpi = it.GetMediaPoolItem()
        return (mpi.GetClipProperty("File Path") or "") if mpi else ""
    except Exception:
        return ""


def _is_ours(it) -> bool:
    """Clip made by this plugin (graphics, holders, images) rather than the user's footage.
    The user's footage may sit in the very same folder, so only the plugin's own subfolders count."""
    from . import projects
    path = clip_path(it)
    if not path:
        return False
    rp = os.path.realpath(path)
    parts = os.path.basename(rp), os.path.basename(os.path.dirname(rp))
    if projects.RENDER_RE.match(parts[0]) and (parts[1] == "renders" or GRAPHICS_BIN.match(
            os.path.basename(os.path.dirname(os.path.dirname(rp))))):
        return True
    if rp.startswith(os.path.realpath(WORK_DIR) + os.sep):
        return True
    try:
        old = [os.path.join(save_root(), n) for n in os.listdir(save_root())]
    except OSError:
        old = []
    for folder in [*projects.known_folders(), *_project_dirs().values(), *old]:
        base = os.path.realpath(folder)
        home = projects.home_of(folder)
        own = [os.path.join(home, "images"), os.path.join(home, "icons")] if home else []
        if any(rp.startswith(os.path.join(base, sub) + os.sep)
               for sub in (os.path.join("assets", "images"), os.path.join("assets", "icons"), projects.meta_dir(folder), *own)):
            return True
    return False


def free_track(t0: float, t1: float, above: int = 0) -> int:
    """Lowest video track above all of the user's footage (and above track `above`) that is empty between t0 and t1.
    Adds a new track on top only when every such track is busy (up to 100 tracks)."""
    tl = timeline()
    n = int(tl.GetTrackCount("video"))
    start = int(tl.GetStartFrame())
    a, b = sec_to_frame(t0), sec_to_frame(t1)
    busy, footage_top = {}, 0
    for i in range(1, n + 1):
        spans = []
        for it in tl.GetItemListInTrack("video", i) or []:
            s_, e_ = int(it.GetStart()), int(it.GetEnd())
            spans.append((s_, e_))
            if not _is_ours(it):
                footage_top = i
        busy[i] = spans
    for i in range(max(footage_top, above) + 1, n + 1):
        try:
            if tl.GetIsTrackLocked("video", i) or not tl.GetIsTrackEnabled("video", i):
                continue
        except Exception:
            pass
        if all(e_ <= a or s_ >= b for s_, e_ in busy[i]):
            return i
    if n >= 100:
        raise ResolveError("No free video track (100 tracks used)")
    tl.AddTrack("video")
    return n + 1


def track_is_free(track: int, t0: float, t1: float) -> bool:
    tl = timeline()
    if track < 1 or track > int(tl.GetTrackCount("video")):
        return False
    a, b = sec_to_frame(t0), sec_to_frame(t1)
    return all(int(it.GetEnd()) <= a or int(it.GetStart()) >= b for it in tl.GetItemListInTrack("video", track) or [])


def find_item(item_id: str | None, path: str | None):
    """(track, item) of a clip placed earlier: by its id, else by its file. (None, None) when it is gone."""
    tl = timeline()
    by_file = (None, None)
    for i in range(1, int(tl.GetTrackCount("video")) + 1):
        for it in tl.GetItemListInTrack("video", i) or []:
            if item_id and uid(it) == item_id:
                return i, it
            if path and by_file[1] is None and clip_path(it) == path:
                by_file = (i, it)
    return by_file


def delete_item(it) -> None:
    if not timeline().DeleteClips([it], False):
        raise ResolveError("Resolve could not delete the clip (is its track locked?)")


def ensure_track(index: int | None, kind: str = "video", t0: float | None = None, t1: float | None = None) -> int:
    """index None -> lowest free track for [t0, t1] (or a new track on top if no times given)."""
    tl = timeline()
    n = int(tl.GetTrackCount(kind))
    if index is None:
        if kind == "video" and t0 is not None and t1 is not None:
            return free_track(t0, t1)
        tl.AddTrack(kind)
        return n + 1
    while n < index:
        tl.AddTrack(kind)
        n += 1
    return index


def place_clip(mp_item, t_sec: float, dur_sec: float, track: int, src_start: int = 0):
    require_target()
    mp = project().GetMediaPool()
    f = fps()
    dur = max(1, int(round(dur_sec * f)))
    rec = sec_to_frame(t_sec)
    # Resolve versions count endFrame differently (last frame used, or first one not used): the placed clip tells
    for extra in (_end_extra[0], 1):
        info = {"mediaPoolItem": mp_item, "startFrame": src_start, "endFrame": src_start + dur - 1 + extra,
                "trackIndex": track, "recordFrame": rec, "mediaType": 1}
        items = mp.AppendToTimeline([info]) or []
        if not items:
            raise ResolveError("AppendToTimeline failed (is the track locked or the range occupied?)")
        if extra or int(items[0].GetEnd()) - int(items[0].GetStart()) != dur - 1 or not timeline().DeleteClips([items[0]], False):
            break
        _end_extra[0] = 1
    return items[0]


_end_extra = [0]


def _transparent_png(w: int, h: int) -> bytes:
    raw = b"".join(b"\x00" + b"\x00" * (w * 4) for _ in range(h))

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


_holder_cache = {}


def cache_dir(sub: str) -> str:
    """Small working files belong to the video's project folder too; without a project, to the general one."""
    from . import projects
    root = projects.folder_of_active()
    d = os.path.join(root, projects.meta_dir(root), "cache", sub) if root else os.path.join(WORK_DIR, sub)
    os.makedirs(d, exist_ok=True)
    return d


def holder_item():
    """Transparent still in the media pool, used as a container for graphics."""
    w, h = resolution()
    require_target()
    key = (uid(project()) or project().GetName(), uid(timeline()) or timeline().GetName(), w, h)
    if key in _holder_cache:
        return _holder_cache[key]
    path = os.path.join(cache_dir(os.path.join("holders", f"{w}x{h}")), "amg_holder_blank.png")
    if not os.path.exists(path):
        with open(path, "wb") as fh:
            fh.write(_transparent_png(w, h))
    existing = next((c for c in (media_bin().GetClipList() or [])
                     if c.GetClipProperty("File Path") == path), None)
    item = existing or import_media([path])[0]
    _holder_cache[key] = item
    return item


# ------------------------------------------------------------------ fusion
def _comp_of(item, create: bool = True):
    n = int(item.GetFusionCompCount() or 0)
    if n:
        return item.GetFusionCompByIndex(n)
    if not create:
        return None
    comp = item.AddFusionComp()
    if not comp:
        raise ResolveError("Could not create Fusion comp on clip")
    return comp


def apply_graph(item, graph: "fx.FusionGraph") -> dict:
    """Paste graph into the clip's Fusion comp and wire it to MediaOut1.

    Overlay graphs (no input_tool) replace what reaches MediaOut1.
    Clip graphs (input_tool set) are inserted between the current last node and MediaOut1.
    """
    comp = _comp_of(item)
    attrs = comp.GetAttrs() or {}
    graph.offset(int(attrs.get("COMPN_GlobalStart", 0) or 0))
    path = os.path.join(cache_dir("settings"), graph.prefix + ".setting")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(graph.setting_text())
    lua_path = path.replace("\\", "/")
    script = f"""
local s = bmd.readfile([[{lua_path}]])
comp:Lock()
comp:Paste(s)
local mo = comp:FindTool("MediaOut1")
local out = comp:FindTool("{graph.output}")
"""
    if graph.input_tool:
        script += f"""
local inT = comp:FindTool("{graph.input_tool}")
local prev = mo.Input:GetConnectedOutput()
if prev then inT:ConnectInput("{graph.input_port}", prev:GetTool())
else inT:ConnectInput("{graph.input_port}", comp:FindTool("MediaIn1")) end
"""
    script += """
if mo and out then mo:ConnectInput("Input", out) end
comp:Unlock()
"""
    comp.Execute(script)
    ok = comp.FindTool(graph.output) is not None
    if not ok:
        raise ResolveError(f"Fusion paste failed, setting saved at {path}")
    return {"ok": True, "setting_file": path, "nodes": len(graph.tools), "effect": graph.description}


def add_graphic(graph: "fx.FusionGraph", t0: float, t1: float, track: int | None = None) -> dict:
    """Put a graphic on its own track from t0 to t1 (timeline seconds)."""
    track = ensure_track(track, t0=t0, t1=t1)
    it = place_clip(holder_item(), t0, t1 - t0, track)
    try:
        res = apply_graph(it, graph)
    except Exception:
        try:  # never leave an empty placeholder clip behind
            timeline().DeleteClips([it], False)
        except Exception:
            pass
        raise
    s, e = item_times(it)
    res.update({"track": track, "start_sec": round(s, 3), "end_sec": round(e, 3)})
    if abs(e - t1) > 2 / fps():
        res["warning"] = f"clip ended at {e:.2f}s instead of {t1:.2f}s (still image length limit?)"
    return res


def _timecode(frame: int) -> str:
    f = fps()
    nominal = int(round(f))
    s, fr_ = divmod(frame, nominal)
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}:{fr_:02d}"


def export_frame(t_sec: float) -> str:
    """Move the playhead to t_sec and export that frame as PNG."""
    require_target()
    r = resolve()
    p = project()
    tl = timeline()
    page = r.GetCurrentPage()
    if page not in ("edit", "cut", "color", "fairlight", "deliver"):
        r.OpenPage("edit")
    if not tl.SetCurrentTimecode(_timecode(sec_to_frame(t_sec))):
        raise ResolveError("Could not move playhead")
    d = project_paths()["previews"]
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, f"frame_{int(time.time() * 1000)}.png")
    ok = p.ExportCurrentFrameAsStill(path)
    if not ok:  # some versions need the Color page
        r.OpenPage("color")
        tl.SetCurrentTimecode(_timecode(sec_to_frame(t_sec)))
        ok = p.ExportCurrentFrameAsStill(path)
        if page:
            r.OpenPage(page)
    if not ok or not os.path.exists(path):
        raise ResolveError("ExportCurrentFrameAsStill failed")
    return path


# ------------------------------------------------ per-project output folder
_DIRS_FILE = os.path.join(WORK_DIR, "project_dirs.json")


def _project_dirs() -> dict:
    try:
        import json
        with open(_DIRS_FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def set_project_dir(path: str, name: str | None = None) -> str:
    """Remember where this Resolve project's generated graphics and images go."""
    import json
    path = os.path.abspath(os.path.expanduser(path))
    os.makedirs(path, exist_ok=True)
    d = _project_dirs()
    d[name or project().GetName()] = path
    os.makedirs(WORK_DIR, exist_ok=True)
    with open(_DIRS_FILE, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)
    return path


def save_root() -> str:
    """Default folder from the plugin settings: where the picker for new projects starts, and where files
    go when no Motion project is open."""
    import json
    try:
        with open(os.path.join(WORK_DIR, "panel_settings.json"), encoding="utf-8") as fh:
            d = json.load(fh).get("save_dir") or ""
    except Exception:
        d = ""
    return os.path.expanduser(d) if d else WORK_DIR


def project_dir() -> str:
    """Output folder: the open Motion project's folder. With no project open (tools used outside the
    panel): the project_folder override, else '<default folder>/<Resolve project name>'."""
    from . import projects
    folder = projects.folder_of_active()
    if folder:
        return folder
    name = project().GetName()
    return _project_dirs().get(name) or os.path.join(save_root(), safe_name(name))


SUBDIRS = {"renders": "renders", "audio": os.path.join("assets", "audio"),
           "images": os.path.join("assets", "images"), "icons": os.path.join("assets", "icons"),
           "references": "references", "previews": "previews"}


def project_paths(create: bool = True) -> dict:
    """{renders, assets/audio, assets/images, assets/icons, references, previews} inside the project folder.
    Works without Resolve too."""
    from . import projects
    p = projects.active()
    if p:
        root = projects.folder_of_active()
    else:
        try:
            root = project_dir()
        except Exception:
            root = os.path.join(save_root(), "_general")
    subs = {**SUBDIRS, "previews": p.get("previews") or "previews"} if p else SUBDIRS
    if p and p.get("home"):  # the user's own structure: only graphics and pictures are visible, the rest is ours
        subs.update(renders=p["home"], images=os.path.join(p["home"], "images"), icons=os.path.join(p["home"], "icons"),
                    audio=os.path.join(projects.meta_dir(root), "audio"),
                    references=os.path.join(projects.meta_dir(root), "references"))
    out = {"root": root}
    for k, sub in subs.items():
        out[k] = os.path.join(root, sub)
        if create:
            os.makedirs(out[k], exist_ok=True)
    return out
