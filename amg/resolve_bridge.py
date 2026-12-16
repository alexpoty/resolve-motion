"""Thin, safe wrapper around the DaVinci Resolve scripting API.

Needs Resolve (Studio) running with
Preferences > System > General > External scripting using = Local.
"""
from __future__ import annotations

import glob
import importlib.machinery
import importlib.util
import os
import struct
import sys
import tempfile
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
def render_timeline_audio(timeout: float = 600) -> str:
    """Render the timeline's audio mix to a WAV and return its path."""
    p = project()
    try:  # the Resolve project's own folder: <save>/<project>/assets/audio
        out_dir = project_paths()["audio"]
    except Exception:
        out_dir = os.path.join(WORK_DIR, "audio")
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


def render_timeline_proxy(out_dir: str, max_side: int = 960, timeout: float = 1800) -> str:
    """Render the whole timeline to a small H.264 MP4 (video + audio) for the panel's live preview."""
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
    job = p.AddRenderJob()
    if not job:
        raise ResolveError("AddRenderJob failed")
    try:
        p.StartRendering([job], False)
        t0 = time.time()
        while p.IsRenderingInProgress():
            if time.time() - t0 > timeout:
                p.StopRendering()
                raise ResolveError("Preview video render timed out")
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
    return files[0]


# ------------------------------------------------------------- media pool
def _mp_folder(name: str):
    mp = project().GetMediaPool()
    root = mp.GetRootFolder()
    parent = root
    for part in name.split("/"):
        found = next((f for f in (parent.GetSubFolderList() or []) if f.GetName() == part), None)
        parent = found or mp.AddSubFolder(parent, part)
    return parent


def import_media(paths: list, folder: str = "AMG") -> list:
    mp = project().GetMediaPool()
    mp.SetCurrentFolder(_mp_folder(folder))
    items = mp.ImportMedia(list(paths)) or []
    if not items:
        raise ResolveError(f"ImportMedia failed for {paths}")
    return items


def _is_ours(it) -> bool:
    """Clip made by this plugin (graphics, holders, images) rather than the user's footage."""
    try:
        mpi = it.GetMediaPoolItem()
        path = (mpi.GetClipProperty("File Path") or "") if mpi else ""
    except Exception:
        return False
    if not path:
        return False
    roots = [os.path.realpath(WORK_DIR), os.path.realpath(save_root())]
    rp = os.path.realpath(path)
    return any(rp.startswith(r + os.sep) for r in roots)


def free_track(t0: float, t1: float) -> int:
    """Lowest video track above all of the user's footage that is empty between t0 and t1.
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
    for i in range(footage_top + 1, n + 1):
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
    mp = project().GetMediaPool()
    f = fps()
    dur = max(1, int(round(dur_sec * f)))
    rec = sec_to_frame(t_sec)
    info = {"mediaPoolItem": mp_item, "startFrame": src_start, "endFrame": src_start + dur - 1,
            "trackIndex": track, "recordFrame": rec, "mediaType": 1}
    items = mp.AppendToTimeline([info]) or []
    if not items:
        raise ResolveError("AppendToTimeline failed (is the track locked or the range occupied?)")
    return items[0]


def _transparent_png(w: int, h: int) -> bytes:
    raw = b"".join(b"\x00" + b"\x00" * (w * 4) for _ in range(h))

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


_holder_cache = {}


def holder_item():
    """Transparent still in the media pool, used as a container for graphics."""
    w, h = resolution()
    key = (project().GetName(), w, h)
    if key in _holder_cache:
        return _holder_cache[key]
    d = os.path.join(WORK_DIR, "holders", f"{w}x{h}")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, "amg_holder_blank.png")
    if not os.path.exists(path):
        with open(path, "wb") as fh:
            fh.write(_transparent_png(w, h))
    folder = _mp_folder("AMG/holders")
    existing = next((c for c in (folder.GetClipList() or [])
                     if c.GetClipProperty("File Path") == path), None)
    item = existing or import_media([path], "AMG/holders")[0]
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
    os.makedirs(os.path.join(WORK_DIR, "settings"), exist_ok=True)
    path = os.path.join(WORK_DIR, "settings", graph.prefix + ".setting")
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


def tempdir() -> str:
    return tempfile.mkdtemp(prefix="amg_")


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
    """Folder the user picked in the plugin window (Настройки -> Куда сохранять)."""
    import json
    try:
        with open(os.path.join(WORK_DIR, "panel_settings.json"), encoding="utf-8") as fh:
            d = json.load(fh).get("save_dir") or ""
    except Exception:
        d = ""
    return os.path.expanduser(d) if d else WORK_DIR


def project_dir() -> str:
    """Output folder for this project: a per-project override (project_folder tool), else
    '<folder picked in the plugin>/<project name>'."""
    import re
    name = project().GetName()
    saved = _project_dirs().get(name)
    if saved:
        return saved
    return os.path.join(save_root(), re.sub(r"[^\w\-. ]+", "_", name).strip() or "project")


SUBDIRS = {"renders": "renders", "audio": os.path.join("assets", "audio"),
           "images": os.path.join("assets", "images"), "icons": os.path.join("assets", "icons"),
           "references": "references", "previews": "previews"}


def project_paths(create: bool = True) -> dict:
    """<save folder>/<project>/{renders, assets/images, assets/icons, references, previews}.
    Works without Resolve too (falls back to '<save folder>/_general')."""
    try:
        root = project_dir()
    except Exception:
        root = os.path.join(save_root(), "_general")
    out = {"root": root}
    for k, sub in SUBDIRS.items():
        out[k] = os.path.join(root, sub)
        if create:
            os.makedirs(out[k], exist_ok=True)
    return out
