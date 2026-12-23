"""Files of a video project: autosort into its folders, and Grabber for downloaded music.

Media folder = the whole video project's folder (01_VIDEO, 02_AUDIO, ...). The Motion project may sit deep inside
it (04_GRAPHICS/TITLES/...), so it is found by looking upwards, and the user can change it for each project.

Rules that keep the user's work safe:
- only what was dropped into the media folder is sorted: loose files, and folders that are not part of the
  structure. A folder of one kind (a camera card, a music pack) moves whole, a mixed one is sorted file by file
- a file Resolve uses moves only together with its clips, relinked and checked (follow.py); one that Motion uses stays
- a file used in Resolve but kept outside the project is copied in; the original is never touched
- clips lying in Resolve's Master bin, loose or in bins dropped there, go to the matching bins
- video whose name says nothing is A-roll when somebody talks in it, else B-roll; sound is told apart the same way (speech.py)
- existing folders are used first; a missing one is made only when nothing fits
- nothing is overwritten, and every sort can be undone
State lives in files.json next to the project file (00_ADMIN/Hub or .motion). Only the panel process writes it.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
import time
import unicodedata
import wave
import zipfile

from . import follow
from . import projects
from . import speech
from . import resolve_bridge as rb

LOCK = threading.RLock()

TEMPLATE = {
    "00_ADMIN": ["Edit Notes", "Project Docs", "References", "Video Scripts"],
    "01_VIDEO": ["A_ROLL", "B_ROLL", "STILLS", "STOCK"],
    "02_AUDIO": ["DIALOGUE", "MUSIC", "SFX", "VOICEOVER"],
    "03_SELECTS": ["A_ROLL_SELECTS", "B_ROLL_SELECTS"],
    "04_GRAPHICS": ["BRAND_ASSETS", "LOGOS", "TITLES"],
    "05_VFX": [], "06_TIMELINES": ["SAVES"], "07_EXPORTS": ["MASTERS", "SOCIAL", "YOUTUBE"], "99_ARCHIVE": [],
}
_VIDEO, _AUDIO, _GFX, _DOCS = ["video", "footage", "видео"], ["audio", "sound", "звук", "аудио"], \
    ["graphics", "graphic", "gfx", "графика"], ["admin", "docs", "documents", "документы"]
# kind: (label, folder made when nothing fits, names of existing folders that fit, best first)
KINDS = {
    "video": ("Video", "01_VIDEO", _VIDEO),
    "a_roll": ("A-roll", "01_VIDEO/A_ROLL", ["a roll", "aroll", *_VIDEO]),
    "b_roll": ("B-roll", "01_VIDEO/B_ROLL", ["b roll", "broll", *_VIDEO]),
    "stock": ("Stock video", "01_VIDEO/STOCK", ["stock", "stock footage", *_VIDEO]),
    "still": ("Photo", "01_VIDEO/STILLS", ["stills", "photos", "photo", "images", "pictures", "фото", *_VIDEO]),
    "audio": ("Audio", "02_AUDIO", _AUDIO),
    "music": ("Music", "02_AUDIO/MUSIC", ["music", "songs", "soundtrack", "музыка", *_AUDIO]),
    "sfx": ("Sound effect", "02_AUDIO/SFX", ["sfx", "sound effects", "sound fx", "эффекты", *_AUDIO]),
    "voiceover": ("Voiceover", "02_AUDIO/VOICEOVER", ["voiceover", "voice over", "vo", "озвучка", *_AUDIO]),
    "dialogue": ("Dialogue", "02_AUDIO/DIALOGUE", ["dialogue", "dialog", "voice", "голос", *_AUDIO]),
    "logo": ("Logo", "04_GRAPHICS/LOGOS", ["logos", "logo", "brand assets", *_GFX]),
    "graphic": ("Graphic", "04_GRAPHICS", _GFX),
    "font": ("Font", "04_GRAPHICS/BRAND_ASSETS", ["fonts", "font", "brand assets", *_GFX]),
    "subtitles": ("Subtitles", "04_GRAPHICS/TITLES", ["subtitles", "captions", "titles", *_GFX]),
    "vfx": ("VFX", "05_VFX", ["luts", "lut", "vfx", "effects"]),
    "timeline": ("Timeline", "06_TIMELINES", ["timelines", "timeline", "project files"]),
    "script": ("Script", "00_ADMIN/Video Scripts", ["video scripts", "scripts", "script", *_DOCS]),
    "reference": ("Reference", "00_ADMIN/References", ["references", "reference", "refs", *_DOCS]),
    "doc": ("Document", "00_ADMIN/Project Docs", ["project docs", *_DOCS]),
}
CLASS = {**dict.fromkeys(("video", "a_roll", "b_roll", "stock"), "video"),
         **dict.fromkeys(("music", "sfx", "voiceover", "dialogue", "audio"), "audio"), "still": "still"}
CHOICES = {"video": ["a_roll", "b_roll", "stock", "video"], "audio": ["music", "sfx", "voiceover", "dialogue"]}  # what the user can switch in the plan
IMPORTABLE = {"video", "audio", "a_roll", "b_roll", "stock", "still", "music", "sfx", "voiceover", "dialogue", "logo"}

VIDEO = set(".mp4 .mov .mxf .m4v .mkv .avi .mts .m2ts .webm .braw .r3d .crm .insv .360".split())
AUDIO = set(".mp3 .wav .aif .aiff .m4a .flac .ogg .aac .opus .caf".split())
STILL = set(".jpg .jpeg .png .heic .heif .webp .tif .tiff .dng .arw .cr2 .cr3 .nef .raf .exr .bmp".split())
BY_EXT = {**{e: "graphic" for e in ".svg .ai .eps .psd .psb .gif .fig .sketch".split()},
          **{e: "font" for e in ".ttf .otf .woff .woff2 .ttc".split()},
          **{e: "subtitles" for e in ".srt .vtt .ass".split()},
          **{e: "vfx" for e in ".cube .3dl .aep .blend .c4d .setting .drfx".split()},
          **{e: "timeline" for e in ".drp .drt .dra .prproj .fcpxml .edl .aaf .otio".split()},
          **{e: "doc" for e in ".pdf .doc .docx .txt .md .rtf .pages .xls .xlsx .csv .numbers .ppt .pptx .key .odt".split()}}
SIDECAR = {".xmp", ".thm", ".lrf", ".xml", ".srt"}
PARTIAL = (".crdownload", ".part", ".partial", ".download", ".opdownload", ".tmp")
CARD = {"private", "m4root", "xdroot", "dcim", "bpav", "clip", "contents"}  # folders of a camera card
BUNDLE = (".app", ".fcpbundle", ".photoslibrary", ".bundle", ".dra", ".rdc", ".rtfd", ".pages", ".key", ".numbers")
SKIP_FOLDERS = {"selects", "exports", "archive", "cacheclip", "proxymedia", "node modules"}

SITES = [("Epidemic Sound", "https://www.epidemicsound.com/music/"), ("Artlist", "https://artlist.io/royalty-free-music"),
         ("Uppbeat", "https://uppbeat.io/browse/music"), ("Pixabay", "https://pixabay.com/music/"),
         ("YouTube Audio Library", "https://www.youtube.com/audiolibrary")]


class IntakeError(rb.ResolveError):
    pass


# ------------------------------------------------------------------- names
def _plain(name: str) -> str:
    """02_AUDIO -> audio, A_ROLL -> a roll"""
    s = unicodedata.normalize("NFC", name).lower()
    s = re.sub(r"^[\[(#]?\d+[\])]?[\s_.\-]+", "", s)
    return re.sub(r"[\s_\-]+", " ", s).strip()


def _key(path: str) -> str:
    """One spelling per file: Finder and Resolve disagree on accents and letter case."""
    return unicodedata.normalize("NFC", os.path.realpath(path)).casefold()


def _has(name: str, words: str) -> bool:
    return bool(re.search(rf"(?<![^\W\d_])(?:{words})(?![^\W\d_])", _plain(name)))


def _free_name(folder: str, name: str) -> str:
    stem, ext = os.path.splitext(name)
    dst, n = os.path.join(folder, name), 2
    while os.path.lexists(dst):
        dst, n = os.path.join(folder, f"{stem} {n}{ext}"), n + 1
    return dst


def _sound(path: str) -> float | None:
    """Length in seconds, None when unknown."""
    try:
        with wave.open(path) as w:
            return w.getnframes() / w.getframerate()
    except Exception:
        pass
    try:
        from .audio import ffmpeg_exe
        r = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", path], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=30)
        m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
        return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else None
    except Exception:
        return None


def kind_of(path: str, downloaded: bool = False, sure: bool = False) -> str | None:
    """What a file is, from its type, name and (for sound) length. None = not known, so it stays put.
    sure: sound that only its length would tell is "audio"."""
    name = os.path.basename(path)
    ext = os.path.splitext(name)[1].lower()
    stem = os.path.splitext(name)[0]
    if ext in VIDEO:
        if _has(stem, "a ?roll|interview|talking head"):
            return "a_roll"
        if _has(stem, "b ?roll"):
            return "b_roll"
        if _has(stem, "stock|pexels|pixabay|artgrid|envato|storyblocks|shutterstock|adobestock|istock|mixkit|videvo|coverr"):
            return "stock"
        return "video"
    if ext in AUDIO:
        if _has(stem, "sfx|whoosh|swoosh|riser|impact|click|pop|foley|sound effects?|transition|glitch|ding|ambience|ambient sound|atmos|room ?tone"):
            return "sfx"
        if not downloaded:
            if _has(stem, "voice ?over|vo|озвучка|elevenlabs"):
                return "voiceover"
            if _has(stem, "dialogu?e|interview|mic|lav|boom|zoom|tx|rec|recording|voice|голос"):
                return "dialogue"
        if sure:
            return "audio"
        sec = _sound(path)
        return "sfx" if sec is not None and sec < 12 else "music"
    if ext in STILL or ext in (".svg", ".ai", ".eps", ".psd", ".gif"):
        if _has(stem, "logo|logotype|лого|логотип"):
            return "logo"
        if _has(stem, "screenshot|screen shot|снимок экрана|знімок екрана|reference|ref"):
            return "reference"
        return "still" if ext in STILL else "graphic"
    if ext in BY_EXT:
        if BY_EXT[ext] == "doc" and _has(stem, "script|сценарий|сценарій"):
            return "script"
        return BY_EXT[ext]
    return None


# ------------------------------------------------------------------- state
def _file(folder: str) -> str:
    return os.path.join(folder, projects.meta_dir(folder), "files.json")


def _load(folder: str) -> dict:
    d = {"media": None, "folders": {}, "auto": False, "seen": [], "keep": [], "to_resolve": True, "batches": [], "queue": [], "caught": [],
         "leave": []}  # files outside the project the user doesn't want copied
    d.update(projects._read(_file(folder), {}))
    return d


def _save(folder: str, d: dict) -> None:
    projects._write(_file(folder), d)


def _open_project() -> dict:
    folder = projects.folder_of_active()
    if not folder:
        raise IntakeError("Create or open a project first")
    return projects.active()


def _tops(folder: str) -> set:
    try:
        return {_plain(n) for n in os.listdir(folder) if os.path.isdir(os.path.join(folder, n))}
    except OSError:
        return set()


def _structured(folder: str, need: int = 2) -> bool:
    have = _tops(folder)
    return sum(bool(have & set(g)) for g in (_VIDEO, _AUDIO, _GFX)) >= need


def media_folder(folder: str, d: dict) -> str:
    """The chosen folder, else the video project this Motion project sits in, else the Motion folder itself."""
    if d.get("media"):
        return d["media"]
    up = folder
    for _ in range(5):
        if _structured(up, 2 if up == folder else 3):
            return up
        parent = os.path.dirname(up)
        if parent == up:
            break
        up = parent
    return folder


def _need_media(folder: str, d: dict) -> str:
    root = media_folder(folder, d)
    if not os.path.isdir(root):
        raise IntakeError(f"Folder not found: {root}. Connect the disk or choose another folder.")
    return root


def set_media(path: str | None) -> None:
    """Change where this project's files are sorted. Nothing already on disk is moved."""
    p = _open_project()
    if path:
        path = projects._norm(path)
        if path == os.sep or projects._same(path, os.path.expanduser("~")) or not os.path.isdir(path):
            raise IntakeError("Choose the folder of this video project")
    with LOCK:
        d = _load(p["folder"])
        d.update(media=path or None, folders={}, auto=False, keep=[])
        _save(p["folder"], d)


def set_kind_folder(kind: str, path: str | None) -> None:
    if kind not in KINDS:
        raise IntakeError("Unknown kind of file")
    p = _open_project()
    with LOCK:
        d = _load(p["folder"])
        if path:
            if not os.path.isdir(path):
                raise IntakeError("Folder not found")
            if os.stat(path).st_dev != os.stat(_need_media(p["folder"], d)).st_dev:
                raise IntakeError("Choose a folder on the same disk as the project")
            d["folders"][kind] = projects._norm(path)
        else:
            d["folders"].pop(kind, None)
        _save(p["folder"], d)


def _disk_structure(root: str) -> dict:
    """{01_VIDEO: [A_ROLL, ...]} as it is on disk, without folders that were only dropped in."""
    return {os.path.basename(t): [os.path.basename(x) for x in _subs(t) if not projects.exists_in(x) and os.path.basename(x) != "Hub"]
            for t in _top_folders(root) if _is_structure(root, os.path.basename(t))}


def make_bins() -> dict:
    """The "Set up Resolve bins" button: bins that repeat the project's folders. The folders themselves come
    from the user's own preset, nothing is made on disk."""
    p = _open_project()
    root = _need_media(p["folder"], _load(p["folder"]))
    tree = _disk_structure(root)
    if not tree:
        raise IntakeError("This folder has no project structure yet. Copy your folder preset into it first.")
    if not _right_resolve_project(p):
        raise IntakeError("Another project is open in Resolve. Open this video's project there first.")
    n = rb.make_bins(tree, _plain)
    from . import checklist
    _bins["at"] = checklist._facts["at"] = 0.0
    return {"bins": n}


_bins = {"at": 0.0, "key": None, "missing": None}


def bins_missing(p: dict, root: str) -> int | None:
    """For the checklist, asked every few seconds: looked up in Resolve at most every 15 s. None = can't tell."""
    key = (p["id"], root)
    if _bins["key"] != key or time.time() - _bins["at"] > 15:
        try:
            tree = _disk_structure(root)
            n = rb.missing_bins(tree, _plain) if tree and _right_resolve_project(p) else None
        except Exception:
            n = None
        _bins.update(at=time.time(), key=key, missing=n)
    return _bins["missing"]


# ------------------------------------------------------------ where to put
def _is_structure(root: str, name: str) -> bool:
    """Part of the project's folder structure, not something dropped in. In a structured project a folder
    called Music at the top is dropped material: the real one is 02_AUDIO/MUSIC."""
    n = _plain(name)
    if n in SKIP_FOLDERS or n in {_plain(t) for t in TEMPLATE} or n in {*_VIDEO, *_AUDIO, *_GFX, *_DOCS}:
        return True
    return not _structured(root) and any(n in v[2] for v in KINDS.values())


def _subs(folder: str) -> list:
    try:
        return [e.path for e in sorted(os.scandir(folder), key=lambda e: e.name)
                if not e.name.startswith((".", "$")) and e.is_dir(follow_symlinks=False)]
    except OSError:
        return []


def _top_folders(root: str) -> list:
    """Folders of the media folder, without Motion's own."""
    mine = {"renders", "assets", "references"} if os.path.isdir(os.path.join(root, projects.META)) else set()
    return [f for f in _subs(root) if os.path.basename(f) not in mine and not projects.exists_in(f)]


def _tree(root: str) -> list:
    """Folders of the structure, one and two levels down, upper ones first."""
    ok = [f for f in _top_folders(root) if _is_structure(root, os.path.basename(f)) and _plain(os.path.basename(f)) not in SKIP_FOLDERS]
    return ok + [x for t in ok for x in _subs(t) if not projects.exists_in(x)]


def target_for(kind: str, root: str, d: dict, tree: list | None = None) -> str:
    own = d["folders"].get(kind)
    if own and os.path.isdir(own):
        return own
    tree = _tree(root) if tree is None else tree
    for alias in KINDS[kind][2]:
        for f in tree:
            if _plain(os.path.basename(f)) == alias:
                return f
    return os.path.join(root, *KINDS[kind][1].split("/"))


# ------------------------------------------------------------- what is used
def _strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, (list, dict)):
        for x in (v.values() if isinstance(v, dict) else v):
            yield from _strings(x)


def used_by_motion() -> set:
    out = set()
    for folder in projects.known_folders():
        meta = projects._read(projects._meta_file(folder), {})
        for f in (os.path.join(projects._previews(folder, meta), "drafts.json"),
                  os.path.join(folder, "references", "references.json"),
                  os.path.join(folder, projects.meta_dir(folder), "references", "references.json")):
            out |= {_key(s) for s in _strings(projects._read(f, [])) if s.startswith("/")}
    return out


def _right_resolve_project(p: dict) -> bool:
    now = rb.project()
    return not projects._differs(p.get("resolve_project"), {"name": now.GetName(), "uid": rb.uid(now)})


def used_by_resolve(p: dict) -> tuple | None:
    """(files, image sequence beginnings) in the Media Pool; None when that can't be checked."""
    try:
        if not _right_resolve_project(p):
            return None
        files, seqs, stack = set(), [], [rb.project().GetMediaPool().GetRootFolder()]
        while stack:
            f = stack.pop()
            stack += f.GetSubFolderList() or []
            for c in f.GetClipList() or []:
                for prop in ("File Path", "Proxy Media Path"):
                    path = c.GetClipProperty(prop)
                    if not isinstance(path, str) or not path.startswith("/"):
                        continue
                    m = re.search(r"\[\d+-\d+\]", os.path.basename(path))
                    if m:  # shot_[0001-0100].png
                        seqs.append(_key(os.path.dirname(path)) + os.sep + unicodedata.normalize(
                            "NFC", os.path.basename(path)[:m.start()]).casefold())
                    files.add(_key(path))
        return files, seqs
    except Exception:
        return None


def _is_used(path: str, used: tuple | None) -> bool:
    k = _key(path)
    return bool(used) and (k in used[0] or any(k.startswith(s) and k[len(s):len(s) + 1].isdigit() for s in used[1]))


# ---------------------------------------------------------------- autosort
def _loose(root: str) -> list:
    out = []
    for e in os.scandir(root):
        if not e.name.startswith((".", "~$")) and not e.name.lower().endswith(PARTIAL) and e.name != "desktop.ini" \
                and e.is_file(follow_symlinks=False) and not projects.RENDER_RE.match(e.name):
            out.append(e.path)
    return sorted(out)


def _sig(path: str):
    """Size and time of a finished file; None while it is still being written."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    born = getattr(st, "st_birthtime", None)
    if not st.st_size or (born and 441763200 < born < 473385600):  # Finder dates a file 1984 while copying it
        return None
    return st.st_size, st.st_mtime_ns


def _dropped(root: str) -> list:
    """Loose files and dropped folders lying at the top of the media folder."""
    return _loose(root) + [f for f in _top_folders(root) if not _is_structure(root, os.path.basename(f))]


def _files_in(folder: str) -> list:
    out = []
    for base, dirs, names in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        out += [os.path.join(base, n) for n in sorted(names) if not n.startswith(".")]
    return out


def _item_sig(path: str):
    """Like _sig, for a file or everything in a folder."""
    if not os.path.isdir(path):
        return _sig(path)
    sigs = []
    for f in _files_in(path):
        s = _sig(f)
        if s is None and os.path.exists(f) and os.path.getsize(f):
            return None
        sigs.append((f, s))
    return tuple(sigs) or None


def _folder_kind(name: str) -> str | None:
    """Kind told by a dropped folder's own name: Music, B-roll, Logos."""
    n = _plain(name)
    return next((k for k, v in KINDS.items() if n in v[2] and n not in {*_VIDEO, *_AUDIO, *_GFX, *_DOCS}), None)


class _Kinds:
    """kind_of() plus what was heard in the clips. ask = files somebody still has to listen to."""
    def __init__(self, folder: str, own: dict | None = None):
        self.heard, self.own, self.ask = speech.known(folder), own or {}, []

    def __call__(self, path: str) -> str | None:
        kind = kind_of(path, sure=True)
        if kind not in ("video", "audio"):
            return kind
        heard = speech.ask(path, self.heard)
        if heard is None:
            self.ask.append(path)
        return heard if CLASS.get(heard) == kind else "b_roll" if kind == "video" else kind_of(path)

    def chosen(self, key: str, kind: str) -> str | None:
        """The user's own choice in the plan, if it fits this kind of file."""
        own = self.own.get(key)
        if own == "leave":
            return None
        return own if own in CHOICES.get(CLASS.get(kind, kind), ()) else None


def _pool(p: dict) -> dict | None:
    """All clips of this video's Resolve project, None when it isn't open."""
    try:
        return follow.scan(_key) if _right_resolve_project(p) else None
    except Exception:
        return None


def _tidy(root: str, parts) -> str | None:
    """Folder on disk that repeats a bin inside the structure (01_VIDEO > B_ROLL). None: that bin says nothing."""
    if len(parts) < 2 or not _is_structure(root, parts[0]) or _plain(parts[0]) in SKIP_FOLDERS | {"timelines", *_DOCS}:
        return None
    at = root
    for x in parts:
        at = next((f for f in _subs(at) if _plain(os.path.basename(f)) == _plain(x)), os.path.join(at, x))
    return at


def _loose_inside(root: str, d: dict) -> list:
    """Files lying right in 01_VIDEO and 02_AUDIO: they belong in the folders inside."""
    out = []
    for kind in ("video", "audio"):
        f = target_for(kind, root, d)
        if os.path.isdir(f) and len(_parts(root, f)) == 1:
            out += [x for x in _loose(f) if kind_of(x, sure=True) in CLASS]
    return out


def _plan(p: dict, d: dict, only: list | None = None, kinds: _Kinds | None = None, pool: dict | None = None) -> dict:
    """pool = clips that can be relinked, so files in use may move too; without it they stay."""
    kinds_of = kinds or _Kinds(p["folder"])
    root = _need_media(p["folder"], d)
    items = _dropped(root) + _loose_inside(root, d) if only is None else only
    used = pool["locked"] if pool else used_by_resolve(p) if items else (set(), [])
    motion = used_by_motion() if items else set()
    tree, moves, left = _tree(root), [], []

    def show(path):
        return os.path.relpath(path, root)

    def busy(path):
        if _is_used(path, used):
            return "used in Resolve as a proxy or an image sequence" if pool else "used in Resolve"
        if _key(path) in motion:
            return "used in Motion"
        return "still copying" if _sig(path) is None else None

    def home(path):  # the user has already put its clip in a bin: the file goes to the folder of that name
        cs = pool["clips"].get(_key(path), []) if pool else []
        return next((t for t in (_tidy(root, c["bin"]) for c in cs) if t), None)

    def put(path, kind, count=1, side=False, bins=()):
        own = None if side else kinds_of.chosen(path, kind)
        kind = own or kind
        dest = not own and home(path) or target_for(kind, root, d, tree)
        if os.path.dirname(path) == dest:
            return
        clips = follow.used_in(pool, path, _key)
        moves.append({"clips": clips, "used": sum(map(len, clips.values())), "key": path, "own": own, "choices": [] if side else CHOICES.get(CLASS.get(kind, kind), []), "path": path, "name": show(path), "kind": kind, "label": KINDS[kind][0], "side": side, "dest": dest,
                      "folder": show(dest), "new_folder": not os.path.isdir(dest), "count": count, "bins": list(bins)})

    def loose(files):
        clips = {os.path.splitext(os.path.basename(f))[0].lower(): f for f in files if os.path.splitext(f)[1].lower() in VIDEO}
        went = {}

        def owner(f):  # a camera's side file (C0001M01.XML) goes with its clip
            stem, ext = os.path.splitext(os.path.basename(f).lower())
            return (clips.get(stem) or clips.get(re.sub(r"m\d\d$", "", stem))) if ext in SIDECAR else None
        for f in sorted(files, key=lambda x: owner(x) is not None):
            main, why = owner(f), busy(f)
            if not why and main and main not in went:
                why = "belongs to a clip that stays here"
            kind = None if why else went[main] if main else kind_of(f) if home(f) else kinds_of(f)
            if kind:
                went[f] = kinds_of.chosen(f, kind) or kind
                put(f, kind, side=bool(main))
                if main and moves and moves[-1]["path"] == f:  # wherever its clip goes
                    m = next((m for m in moves if m["path"] == main), None)
                    if m:
                        moves[-1].update(dest=m["dest"], folder=m["folder"], new_folder=m["new_folder"])
            else:
                left.append({"name": show(f), "path": f, "why": why or "unknown type"})

    def folder(path):
        name = os.path.basename(path)
        if name.lower().endswith(BUNDLE):
            why = next((w for w in map(busy, _files_in(path)) if w and w != "still copying"), None)
            if name.lower().endswith((".dra", ".rdc")) and not why:
                return put(path, "timeline" if name.lower().endswith(".dra") else "video", bins=[
                    [f, []] for f in _files_in(path) if f.lower().endswith("_001.r3d")])
            return left.append({"name": show(path), "path": path, "why": why or "unknown type"})
        files = _files_in(path)
        if not files:
            return None
        if any(projects.META in ds or os.path.basename(b) == "Hub" and "project.json" in fs for b, ds, fs in os.walk(path)):
            return left.append({"name": show(path), "path": path, "why": "holds a Motion project"})
        bundled = any(x.lower().endswith(BUNDLE) for _, ds, _ in os.walk(path) for x in ds)
        card = bool({x.lower() for _, ds, _ in os.walk(path) for x in ds} & (CARD - {"clip", "contents"})) \
            and any(os.path.splitext(f)[1].lower() in VIDEO for f in files)
        media = [(f, k) for f, k in ((f, (kind_of if card or bundled else kinds_of)(f)) for f in files) if k and (not card or CLASS.get(k) == "video")
                 and os.path.splitext(f)[1].lower() not in SIDECAR]
        classes = {CLASS.get(k, k) for _, k in media}
        if len(classes) != 1 or not classes <= {"video", "audio", "still"} or bundled and not card:  # mixed: look inside
            loose([f for f in files if os.path.dirname(f) == path])
            for s in _subs(path):
                folder(s)
            return None
        why = next((w for w in map(busy, files) if w and w != "still copying"), None) \
            or ("still copying" if any(busy(f) for f, _ in media) else None)
        if why:
            return left.append({"name": show(path), "path": path, "why": why})
        cls, kinds, hint = classes.pop(), {k for _, k in media}, _folder_kind(name)
        rel = (lambda f: []) if card else lambda f: [x for x in os.path.relpath(os.path.dirname(f), path).split(os.sep) if x != "."]
        if hint and CLASS.get(hint, hint) == cls and not card:  # "Music" dropped in: its content joins MUSIC
            for e in sorted(os.listdir(path)):
                full = os.path.join(path, e)
                if not e.startswith("."):
                    inside = [f for f in files if f == full or f.startswith(full + os.sep)]
                    put(full, hint, max(1, len(inside)), bins=[[f, rel(f)[1:]] for f, _ in media if f in inside])
            return None
        kind = hint if hint and CLASS.get(hint, hint) == cls else kinds.pop() if len(kinds) == 1 else cls
        return put(path, kind, len(files), bins=[[f, rel(f)] for f, _ in media])

    loose([x for x in items if not os.path.isdir(x)])
    for x in items:
        if os.path.isdir(x):
            folder(x)
    return {"root": root, "moves": moves, "left": left, "checked": used is not None}


def _bin_for(path: str, kind: str, root: str, d: dict, tree: list) -> list:
    """Bin of a clip: the folder its file already has in the structure, else the one for its kind."""
    if _key(path).startswith(_key(root) + os.sep):
        parts = _parts(root, os.path.dirname(path))
        if len(parts) > 1 and _is_structure(root, parts[0]) and _plain(parts[0]) not in SKIP_FOLDERS | set(_DOCS):
            card = next((i for i, x in enumerate(parts) if i and x.lower() in CARD), len(parts))
            return parts[:card]
    dest = target_for(kind, root, d, tree)
    inside = _key(dest).startswith(_key(root) + os.sep)
    return _parts(root, dest) if inside else KINDS[kind][1].split("/")


def _hub_bins(rp) -> set:
    """Ids and names of bins that hold the hub's own graphics: never sorted."""
    from . import naming
    saved = (projects.active() or {}).get("bin") or {}
    return {"AMG", saved.get("uid"), saved.get("name"), *naming.timeline_names()} - {None}


def _bin_clips(folder, sub: tuple = ()) -> list:
    """[(clip, file, names of the bins below this one)], with everything inside."""
    out = [(c, c.GetClipProperty("File Path"), sub) for c in folder.GetClipList() or []]
    for b in folder.GetSubFolderList() or []:
        out += _bin_clips(b, (*sub, b.GetName()))
    return [(c, f, s) for c, f, s in out if isinstance(f, str) and f]


def _will_be(path: str, moves: list) -> str:
    """Where a file lies after the planned moves."""
    k = _key(path)
    for m in moves:
        mk = _key(m["path"])
        if k == mk:
            return os.path.join(m["dest"], os.path.basename(path))
        if k.startswith(mk + os.sep):
            return os.path.join(m["dest"], os.path.basename(m["path"]), os.path.relpath(os.path.realpath(path), os.path.realpath(m["path"])))
    return path


def _outside(p: dict, root: str, path: str) -> bool:
    """A file of this video kept somewhere else. The hub's own working files don't count."""
    k = _key(path)
    return os.path.isfile(path) and not projects.RENDER_RE.match(os.path.basename(path)) and not any(
        k.startswith(_key(x) + os.sep) for x in (root, p["folder"], rb.WORK_DIR))


def _plan_clips(p: dict, d: dict, kinds: _Kinds | None = None, pool: dict | None = None, moves: list | tuple = ()) -> dict:
    """Clips lying in the Master bin, loose or in bins dropped there, and the bins they belong to. A dropped bin of
    one kind keeps its name inside the right bin, a mixed one is sorted clip by clip. Clips lying loose in 01_VIDEO and
    02_AUDIO are taken too: they belong in the bins inside. moves = files that move first: their clips follow the file.
    A clip whose file is outside the project also gets "copy": the file's size. Timelines, titles and graphics
    made by the hub are left alone. resolve = name of the Resolve project, None when it can't be checked."""
    root, kinds = _need_media(p["folder"], d), kinds or _Kinds(p["folder"])
    out = {"root": root, "resolve": None, "clips": [], "left": []}
    try:
        if not _right_resolve_project(p):
            return out
        rp = rb.project()
        master, skip = rp.GetMediaPool().GetRootFolder(), _hub_bins(rp)
        subs = master.GetSubFolderList() or []
        bins = {_plain(b.GetName()) for b in subs}
        groups = [(None, [(c, f, ()) for c, f in ((c, c.GetClipProperty("File Path")) for c in master.GetClipList() or [])
                          if isinstance(f, str) and f])]
        groups += [(b, _bin_clips(b)) for b in subs
                   if not {b.GetName(), rb.uid(b)} & skip and not _is_structure(root, b.GetName())]
        tree = _tree(root)
        tops = {_plain(x[0]) for x in (_parts(root, target_for(k, root, d, tree)) for k in ("video", "audio")) if len(x) == 1}
        groups += [(b, [(c, f, ()) for c, f in ((c, c.GetClipProperty("File Path")) for c in b.GetClipList() or []) if isinstance(f, str) and f])
                   for b in subs if _plain(b.GetName()) in tops]
        out["resolve"] = rp.GetName()
    except Exception:
        return out

    def put(c, path, kind, key, source, inside=(), group=None):
        now = _will_be(path, moves)
        moving = now != path
        own = None if moving else kinds.chosen(key, kind)
        if own:
            dest = target_for(own, root, d, tree)
            parts = _parts(root, dest) if _key(dest).startswith(_key(root) + os.sep) else KINDS[own][1].split("/")
        else:
            parts = _bin_for(now, kind, root, d, tree)
        if _plain(parts[0]) not in bins:
            out["left"].append({"name": c.GetName(), "path": path, "why": f"no bin {parts[0]} in Resolve, press Create structure"})
            return
        if not own and parts != _bin_for("", kind, root, d, tree):
            inside = ()     # the file already has its own folder on disk: the bin repeats that
        kind = own or kind
        parts = [*parts, *inside]
        copy = os.path.getsize(path) if pool and _outside(p, root, path) else None
        leave = copy is not None and kinds.own.get(key, "leave" if path in d["leave"] else "") == "leave"
        seen.add(rb.uid(c))
        if (copy is None or leave) and [_plain(x) for x in parts] == [_plain(x) for x in source]:
            return      # lies there already
        out["clips"].append({"id": rb.uid(c), "key": key, "name": c.GetName(), "kind": kind, "own": own, "group": group, "bin": parts, "from": list(source),
                             "folder": "/".join(parts), "choices": [] if moving else CHOICES.get(CLASS.get(kind, kind), []) + (["leave"] if copy is not None else []),
                             "path": path, "moving": moving, "copy": None if leave else copy, "outside": copy is not None, "leave": leave, "clip": c})

    seen = set()
    for b, clips in groups:
        if any(projects.RENDER_RE.match(os.path.basename(f)) for _, f, _ in clips):
            if b and _plain(b.GetName()) not in tops:
                continue
            clips = [x for x in clips if not projects.RENDER_RE.match(os.path.basename(x[1]))]
        home = bool(b) and _plain(b.GetName()) in tops
        if home:
            clips = [x for x in clips if not projects.RENDER_RE.match(os.path.basename(x[1]))]
        found, top = [(c, f, sub, kinds(f)) for c, f, sub in clips], [b.GetName()] if b else []
        out["left"] += [{"name": c.GetName(), "path": f, "why": "unknown type"} for c, f, _, k in found if not k]
        found = [x for x in found if x[3]]
        classes = {CLASS.get(k) for *_, k in found}
        if b and not home and len(classes) == 1 and None not in classes:
            cls, hint = classes.pop(), _folder_kind(top[0])
            named = hint and CLASS.get(hint) == cls
            for c, f, sub, kind in found:
                put(c, f, hint if named else kind, f"bin:{rb.uid(b)}", (*top, *sub), sub if named else (*top, *sub), top[0])
        else:
            for c, f, sub, kind in found:
                put(c, f, kind, f"clip:{rb.uid(c)}", (*top, *sub))
    hub = _hub_bins(rp)
    for cs in pool["clips"].values() if pool else ():  # sorted long ago, but the file is still outside the project
        for x in cs:
            if x["id"] in seen or not x["bin"] or set(x["bin"]) & hub or not _outside(p, root, x["path"]) or not _tidy(root, x["bin"]):
                continue
            key = f"clip:{x['id']}"
            leave = kinds.own.get(key, "leave" if x["path"] in d["leave"] else "") == "leave"
            out["clips"].append({"id": x["id"], "key": key, "name": x["name"], "kind": "", "own": None, "group": None, "bin": list(x["bin"]), "from": list(x["bin"]),
                                 "folder": "/".join(x["bin"]), "choices": ["leave"], "path": x["path"], "moving": False,
                                 "copy": None if leave else os.path.getsize(x["path"]), "outside": True, "leave": leave, "clip": x["clip"]})
    return out


def _sort_clips(pl: dict, batch: dict) -> list:
    """Move planned clips to their bins and note them for Undo. Returns what went wrong."""
    groups, errors = {}, []
    for m in pl["clips"]:
        if [_plain(x) for x in m["bin"]] == [_plain(x) for x in m["from"]]:
            continue  # only its file was copied
        groups.setdefault(tuple(m["bin"]), []).append(m)
    for parts, ms in groups.items():
        try:
            folder = rb.mirror_bin(list(parts), _plain)
            there = {rb.uid(c) for c in rb.move_clips([m["clip"] for m in ms], folder)}
        except Exception as e:
            errors.append(f"{'/'.join(parts)}: {e}")
            continue
        batch["clips"] += [{"id": m["id"], "bin": rb.uid(folder), "from": m["from"]} for m in ms if m["id"] in there]
        errors += [f"{m['name']}: Resolve did not move it" for m in ms if m["id"] not in there]
    for top in {c["from"][0] for c in batch["clips"] if c["from"]}:
        if not _is_structure(pl["root"], top):
            rb.drop_empty_bin(top)
    return errors


def _unsort_clips(batch: dict) -> int:
    """Back to where they lay; a clip the user has moved elsewhere since then stays there."""
    mp, n, groups = rb.project().GetMediaPool(), 0, {}
    master = mp.GetRootFolder()
    for c in batch.get("clips", []):
        groups.setdefault((c["bin"], tuple(c.get("from", ()))), set()).add(c["id"])
    for (b, parts), ids in groups.items():
        folder = rb._find_bin(master, b)
        clips = [c for c in (folder.GetClipList() or [] if folder else []) if rb.uid(c) in ids]
        if clips:
            home = master
            for name in parts:
                home = next((x for x in home.GetSubFolderList() or [] if x.GetName() == name), None) or mp.AddSubFolder(home, name) or home
            n += len(rb.move_clips(clips, home))
    return n


def plan(own: dict | None = None) -> dict:
    """What a sort would do. Moves nothing. own = {key: kind} the user has switched in the list.
    listening = clips somebody still has to listen to; that starts here, in the background."""
    p = _open_project()
    with LOCK:
        d, kinds, clips = _load(p["folder"]), _Kinds(p["folder"], own), _pool(p)
        disk = _plan(p, d, kinds=kinds, pool=clips)
        pool = _plan_clips(p, d, kinds, clips, disk["moves"])
        out = {**disk, "moves": [{k: v for k, v in m.items() if k != "clips"} for m in disk["moves"]], "resolve": pool["resolve"],
               "clips": [{k: v for k, v in m.items() if k != "clip"} for m in pool["clips"]],
               "clips_left": pool["left"], "listening": len(set(kinds.ask)), "copying": sum({m["path"]: m["copy"] or 0 for m in pool["clips"]}.values())}
    speech.listen(p["folder"], list(dict.fromkeys(kinds.ask)))
    return out


def _mkdirs(path: str) -> list:
    made, x = [], path
    while not os.path.isdir(x):
        made.append(x)
        x = os.path.dirname(x)
    os.makedirs(path, exist_ok=True)
    return made


def _move(src: str, folder: str) -> str:
    """Move without ever overwriting. To another disk: copy, check, then remove the original."""
    dst = _free_name(folder, os.path.basename(src))
    if os.stat(src).st_dev == os.stat(folder).st_dev:
        os.rename(src, dst)
        return dst
    tmp = os.path.join(folder, f".{os.path.basename(dst)}.copying")
    try:
        shutil.copyfile(src, tmp)
        try:
            shutil.copystat(src, tmp)
        except OSError:
            pass
        if os.path.getsize(tmp) != os.path.getsize(src):
            raise OSError(f"The copy of {os.path.basename(src)} is incomplete")
        os.rename(tmp, dst)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    os.remove(src)
    return dst


def _sort(p: dict, d: dict, pl: dict, pool: dict | None = None) -> dict:
    batch = {"at": time.strftime("%Y-%m-%d %H:%M"), "moves": [], "made": [], "clips": [], "copies": []}
    errors, new, stuck = [], {}, []
    d["batches"] = d["batches"][-19:] + [batch]
    if pool:
        outside = {m["path"] for m in pool["clips"] if m["outside"]}
        d["leave"] = [x for x in d["leave"] if x not in outside] + sorted({m["path"] for m in pool["clips"] if m["leave"]})
        errors += _copy_in(p, d, pool, batch)
    for i, m in enumerate(pl["moves"]):
        follow.WORK["text"] = f"Moving {i + 1} of {len(pl['moves'])}: {m['name']}"
        try:
            batch["made"] += _mkdirs(m["dest"])
            dst = follow.move(m["path"], m["dest"], m["clips"], _move)
        except (OSError, rb.ResolveError) as e:
            errors.append(f"{m['name']}: {getattr(e, 'strerror', None) or e}")
            stuck.append(_key(m["path"]))
            continue
        for rel, cs in m["clips"].items():
            new[cs[0]["path"]] = os.path.join(dst, rel) if rel else dst
        batch["moves"].append({"from": m["path"], "to": dst})
        if d["to_resolve"] and m["kind"] in IMPORTABLE and not m["side"]:
            parts = _parts(pl["root"], m["dest"])
            if os.path.isdir(dst):
                for f, sub in m["bins"]:
                    _enqueue(d, os.path.join(dst, os.path.relpath(f, m["path"])), parts + [os.path.basename(dst)] + sub)
            else:
                _enqueue(d, dst, parts)
        _save(p["folder"], d)  # after every file, so Undo works even if this stops halfway
    for m in pl["moves"]:  # folders that were sorted file by file are empty now
        x = os.path.dirname(m["path"])
        while x.startswith(pl["root"] + os.sep) and _drop_empty(x):
            x = os.path.dirname(x)
    if new:
        from . import selects
        selects.moved(new)
    if pool:
        follow.WORK["text"] = "Sorting the clips in Resolve"
        pool["clips"] = [c for c in pool["clips"] if not any(_key(c["path"]) == k or _key(c["path"]).startswith(k + os.sep) for k in stuck)]
        errors += _sort_clips(pool, batch)
    if not batch["moves"] and not batch["clips"] and not batch["copies"]:
        d["batches"].pop()
    _save(p["folder"], d)
    return {"moved": len(batch["moves"]), "clips": len(batch["clips"]), "copied": len(batch["copies"]), "errors": errors, "left": pl["left"]}


def _copy_in(p: dict, d: dict, pool: dict, batch: dict) -> list:
    """Copy files kept outside the project into it and point Resolve at the copies."""
    root, files, errors = pool["root"], {}, []
    for m in pool["clips"]:
        if m["copy"] is not None:
            files.setdefault(m["path"], []).append(m)
    need = sum(ms[0]["copy"] for ms in files.values())
    if need and shutil.disk_usage(root).free < need * 1.02 + 50e6:
        return ["Not enough free space on the project's disk to copy the files from outside"]
    for i, (path, ms) in enumerate(files.items()):
        follow.WORK["text"] = f"Copying {i + 1} of {len(files)} into the project: {os.path.basename(path)}"
        dest = _tidy(root, ms[0]["bin"]) or os.path.join(root, *ms[0]["bin"])
        try:
            batch["made"] += _mkdirs(dest)
            dst, made = follow.copy_in(path, dest, ms)
        except (OSError, rb.ResolveError) as e:
            errors.append(f"{os.path.basename(path)}: {getattr(e, 'strerror', None) or e}")
            continue
        batch["copies"].append({"from": path, "to": dst, "ids": [m["id"] for m in ms], "made": made, "stamp": follow.stamp(dst)})
        _save(p["folder"], d)
    return errors


def _drop_empty(folder: str) -> bool:
    try:
        if os.listdir(folder) == [".DS_Store"]:
            os.remove(os.path.join(folder, ".DS_Store"))
        os.rmdir(folder)  # refuses when something is inside
        return True
    except OSError:
        return False


def skip_listening() -> None:
    p = _open_project()
    with LOCK:
        d, kinds = _load(p["folder"]), _Kinds(p["folder"])
        clips = _pool(p)
        pl = _plan(p, d, kinds=kinds, pool=clips)
        _plan_clips(p, d, kinds, clips, pl["moves"])
        speech.skip(kinds.ask)


def sort_now(confirm: bool = False, resolve: str | None = None, own: dict | None = None) -> dict:
    """resolve: the Resolve project the user saw in the plan; clips of any other one are not touched."""
    p = _open_project()
    with LOCK:
        speech.stop()
        d, kinds, clips = _load(p["folder"]), _Kinds(p["folder"], own), _pool(p)
        pl = _plan(p, d, kinds=kinds, pool=clips)
        if not pl["checked"] and not confirm:
            return {**pl, "need_confirm": True}
        pool = _plan_clips(p, d, kinds, clips, pl["moves"])
        if resolve and pool["resolve"] != resolve:
            raise IntakeError(f"The Resolve project “{resolve}” is no longer open. Press Sort files again.")
        follow.WORK.update(running=True, text="Sorting")
        try:
            return _sort(p, d, pl, pool)
        finally:
            follow.WORK.update(running=False, text="")


def undo() -> dict:
    """Put the last sort back, clips following their files. What Motion has started to use stays where it is."""
    p = _open_project()
    with LOCK:
        d = _load(p["folder"])
        if not d["batches"]:
            raise IntakeError("Nothing to undo")
        pool, motion = _pool(p), used_by_motion()
        if pool is None:
            raise IntakeError("Open this video's project in Resolve first: Motion has to check which files are already used there")
        b, back, stay, rest, new = d["batches"][-1], 0, [], [], {}
        for m in reversed(b["moves"]):
            name = os.path.basename(m["to"])
            if not os.path.exists(m["to"]):
                continue
            if any(_is_used(f, pool["locked"]) or _key(f) in motion for f in (_files_in(m["to"]) if os.path.isdir(m["to"]) else [m["to"]])):
                stay.append(name)
                continue
            if os.path.lexists(m["from"]):
                rest.append(m)
                continue
            try:
                os.makedirs(os.path.dirname(m["from"]), exist_ok=True)
                clips = follow.used_in(pool, m["to"], _key)
                follow.move(m["to"], os.path.dirname(m["from"]), clips, lambda a, _, to=m["from"]: os.rename(a, to) or to)
                new.update({cs[0]["path"]: os.path.join(m["from"], rel) if rel else m["from"] for rel, cs in clips.items()})
            except (OSError, rb.ResolveError):
                rest.append(m)
                continue
            back += 1
            top = os.path.relpath(m["from"], _need_media(p["folder"], d)).split(os.sep)[0]
            d["keep"] = [*{*d["keep"], top}]  # autosort won't take it again
            d["queue"] = [q for q in d["queue"] if q["path"] != m["to"] and not q["path"].startswith(m["to"] + os.sep)]
        copies = [c for c in b.get("copies", []) if not follow.drop_copy(c, pool, _key)]
        uncopied = len(b.get("copies", [])) - len(copies)
        b["copies"] = []
        if new:
            from . import selects
            selects.moved(new)
        clips = _unsort_clips(b)
        b["clips"] = []
        for f in sorted(b["made"], key=len, reverse=True):
            _drop_empty(f)
        if rest:
            b["moves"] = rest[::-1]
        else:
            d["batches"].pop()
        _save(p["folder"], d)
        return {"back": back, "clips": clips, "copies": uncopied, "kept": [os.path.basename(c["to"]) for c in copies], "in_use": stay, "failed": [os.path.basename(m["to"]) for m in rest]}


def set_auto(on: bool) -> None:
    """Automatic sorting takes only files that arrive from now on; what lies there already waits for Sort."""
    p = _open_project()
    with LOCK:
        d = _load(p["folder"])
        root = _need_media(p["folder"], d)
        d.update(auto=bool(on), seen=[os.path.basename(f) for f in _dropped(root)] if on else [], keep=[])
        _save(p["folder"], d)


def set_to_resolve(on: bool) -> None:
    p = _open_project()
    with LOCK:
        d = _load(p["folder"])
        d["to_resolve"] = bool(on)
        _save(p["folder"], d)


_sizes: dict = {}
AUTO_NOTE = {"text": ""}


def auto_tick() -> int:
    p = projects.active()
    AUTO_NOTE["text"] = ""
    if not p or p.get("missing"):
        return 0
    with LOCK:
        d = _load(p["folder"])
        root = media_folder(p["folder"], d)
        if not d["auto"] or not os.path.isdir(root):
            return 0
        loose = _dropped(root)
        names = {os.path.basename(f) for f in loose}
        if set(d["seen"]) - names:  # taken away: the same name later is a new file
            d["seen"] = [n for n in d["seen"] if n in names]
            _save(p["folder"], d)
        ready = []
        for f in loose:
            if os.path.basename(f) in d["seen"] or os.path.basename(f) in d["keep"]:
                continue
            s = _item_sig(f)
            if s and _sizes.get(f) == s:
                ready.append(f)
            _sizes[f] = s
        if not ready:
            return 0
        kinds = _Kinds(p["folder"])
        pl = _plan(p, d, ready, kinds)
        if pl["checked"] and kinds.ask:
            AUTO_NOTE["text"] = f"Listening to {len(set(kinds.ask))} new clip(s) before sorting them"
            speech.listen(p["folder"], list(dict.fromkeys(kinds.ask)))
            return 0
        if not pl["checked"]:
            AUTO_NOTE["text"] = f"{len(ready)} new file(s) wait until this video's project is open in Resolve"
            return 0
        n = _sort(p, d, pl)["moved"]
        stay = {os.path.relpath(x["path"], root).split(os.sep)[0] for x in pl["left"] if x["why"] != "still copying"}
        if stay:
            d["seen"] += sorted(stay)
            _save(p["folder"], d)
        for f in ready:
            _sizes.pop(f, None)
        return n


# ----------------------------------------------------------- into Resolve
def _parts(root: str, folder: str) -> list:
    return [x for x in os.path.relpath(folder, root).split(os.sep) if x not in (".", "..")]


def _enqueue(d: dict, path: str, parts: list) -> None:
    d["queue"].append({"path": path, "bin": parts, "tries": 0})


_next_import = [0.0]


def import_tick(now: float | None = None) -> int:
    """Import waiting files into the bins that mirror their folders on disk."""
    now = time.time() if now is None else now
    p = projects.active()
    if not p or p.get("missing") or now < _next_import[0]:
        return 0
    with LOCK:
        d = _load(p["folder"])
        d["queue"] = [q for q in d["queue"] if q.get("error") or os.path.exists(q["path"])]
        wait = [q for q in d["queue"] if not q.get("error")]
        if not wait:
            return 0
        _next_import[0] = now + 10  # until everything went well
        used = used_by_resolve(p)
        if used is None:
            return 0
        groups, why = {}, {}
        for q in wait:
            if not _is_used(q["path"], used):
                groups.setdefault(tuple(q["bin"]), []).append(q["path"])
        for parts, paths in groups.items():
            try:
                rb.import_media(paths, rb.mirror_bin(list(parts), _plain))
            except Exception as e:
                why.update(dict.fromkeys(paths, str(e)[:200]))
        used = used_by_resolve(p) if groups else used  # trust what is really in the Media Pool
        if used is None:
            return 0
        done = {q["path"] for q in wait if _is_used(q["path"], used)}
        d["queue"] = [q for q in d["queue"] if q["path"] not in done]
        for c in d["caught"]:
            c["in_resolve"] = c["in_resolve"] or c["path"] in done
        for q in d["queue"]:
            if not q.get("error"):
                q["tries"] += 1
                if q["tries"] >= 5:
                    q["error"] = why.get(q["path"]) or "Resolve can't read this file"
        if len(done) == len(wait):
            _next_import[0] = 0.0
        _save(p["folder"], d)
        return len(done)


def retry_import() -> None:
    p = _open_project()
    with LOCK:
        d = _load(p["folder"])
        for q in d["queue"]:
            q.pop("error", None)
            q["tries"] = 0
        _save(p["folder"], d)
        _next_import[0] = 0


# ---------------------------------------------------------------- Grabber
IDLE_OFF = 2 * 3600  # the server outlives Resolve's window: never keep watching Downloads for days
GRAB = {"on": False, "dir": "", "all": False, "old": {}, "sizes": {}, "last": 0.0, "error": None}


def _id(st) -> tuple:
    return st.st_ino, st.st_size, st.st_mtime_ns


def _snapshot(folder: str) -> dict:
    out = {}
    for e in os.scandir(folder):
        if not e.name.lower().endswith(PARTIAL):  # a download already running still counts as new
            out[e.name] = _id(e.stat(follow_symlinks=False))
    return out


def grab_start(folder: str = "", everything: bool = False) -> None:
    _open_project()
    folder = os.path.expanduser(folder or "~/Downloads")
    try:
        old = _snapshot(folder)
    except PermissionError:
        raise IntakeError("macOS blocks Downloads for Resolve. Allow it in System Settings > Privacy & Security > "
                          "Files and Folders > DaVinci Resolve, then turn Grabber on again.")
    except OSError:
        raise IntakeError(f"Folder not found: {folder}")
    with LOCK:
        GRAB.update(on=True, dir=folder, all=bool(everything), old=old, sizes={}, last=time.time(), error=None)


def grab_stop() -> None:
    with LOCK:
        GRAB.update(on=False, old={}, sizes={}, error=None)


def open_site(url: str) -> str:
    """Open a music site in the user's own browser, where they are signed in."""
    import sys
    url = (url or "").strip()
    if url and "://" not in url:
        url = "https://" + url
    if not re.match(r"^https?://[^\s/]+\.[^\s/]+", url):
        raise IntakeError("Enter a site address, for example artlist.io")
    if sys.platform == "darwin":
        subprocess.Popen(["open", url])
    return url


def _wanted(name: str) -> bool:
    ext = os.path.splitext(name)[1].lower()
    return ext in AUDIO or GRAB["all"] and ext in VIDEO | STILL


def _music_pack(names: list) -> list:
    """Sound files of a zip or folder that is mostly sound (a track with stems), else nothing."""
    files = [n for n in names if not os.path.basename(n).startswith(".") and "__MACOSX" not in n and not n.endswith("/")]
    sound = [n for n in files if os.path.splitext(n)[1].lower() in AUDIO]
    return sound if sound and len(sound) * 2 >= len(files) else []


def _keep_file(p: dict, d: dict, root: str, src: str, take) -> None:
    kind = kind_of(src, downloaded=True)
    dest = target_for(kind, root, d)
    _mkdirs(dest)
    dst = take(src, dest)
    d["caught"] = d["caught"][-49:] + [{"path": dst, "name": os.path.basename(dst), "kind": KINDS[kind][0],
                                        "folder": os.path.relpath(dest, root), "at": time.strftime("%H:%M"), "in_resolve": False}]
    _enqueue(d, dst, _parts(root, dest))
    _save(p["folder"], d)


def _copy(src: str, folder: str) -> str:
    dst = _free_name(folder, os.path.basename(src))
    shutil.copyfile(src, dst)
    return dst


def grab_tick(now: float | None = None) -> int:
    """Look for finished downloads and move them into the open project."""
    now = time.time() if now is None else now
    with LOCK:
        if not GRAB["on"]:
            return 0
        if now - GRAB["last"] > IDLE_OFF:
            grab_stop()
            return 0
        try:
            entries = {e.name: e for e in os.scandir(GRAB["dir"])}
        except OSError as e:
            GRAB["error"] = f"Can't read {GRAB['dir']}: {e.strerror or e}"
            return 0
        known, ready = set(GRAB["old"].values()), []
        GRAB["old"] = {n: i for n, i in GRAB["old"].items() if n in entries}
        for name, e in entries.items():
            if name in GRAB["old"] or name.startswith(".") or name.lower().endswith(PARTIAL) \
                    or any(name + x in entries for x in PARTIAL) or e.is_symlink():
                continue
            try:
                st = e.stat(follow_symlinks=False)
                if e.is_dir():
                    inside = [os.path.join(b, f) for b, _, fs in os.walk(e.path) for f in fs]
                    pack = _music_pack(inside)
                    sig = tuple(sorted((f, _sig(f)) for f in pack)) if pack else None
                    if sig and any(s is None for _, s in sig):
                        sig = None
                elif _id(st) in known:  # an old file that was renamed
                    GRAB["old"][name] = _id(st)
                    continue
                else:
                    sig = _sig(e.path) if _wanted(name) or name.lower().endswith(".zip") else None
            except OSError:
                continue
            if sig and GRAB["sizes"].get(name) == sig:
                ready.append(e)
            GRAB["sizes"][name] = sig
        if not ready:
            return 0
        n = 0
        try:
            p = _open_project()
            d = _load(p["folder"])
            root = _need_media(p["folder"], d)
        except rb.ResolveError as e:
            GRAB["error"] = f"{len(ready)} download(s) wait: {e}"
            return 0
        GRAB["error"] = None
        for e in ready:
            try:
                if e.is_dir():
                    for f in _music_pack([os.path.join(b, f) for b, _, fs in os.walk(e.path) for f in fs]):
                        _keep_file(p, d, root, f, _copy)
                        n += 1
                elif e.name.lower().endswith(".zip"):
                    n += _unpack(p, d, root, e.path)
                else:
                    _keep_file(p, d, root, e.path, _move)
                    n += 1
            except (OSError, zipfile.BadZipFile, RuntimeError) as err:
                GRAB["error"] = f"{e.name}: {getattr(err, 'strerror', None) or err}"
            GRAB["sizes"].pop(e.name, None)
            if os.path.lexists(e.path):  # packs stay in Downloads; a failed file isn't retried forever
                GRAB["old"][e.name] = _id(os.lstat(e.path))
        if n:
            GRAB["last"] = now
        return n


def _unpack(p: dict, d: dict, root: str, path: str) -> int:
    import tempfile
    n = 0
    with zipfile.ZipFile(path) as z, tempfile.TemporaryDirectory(prefix="amg_") as tmp:
        for i, name in enumerate(_music_pack(z.namelist())):
            sub = os.path.join(tmp, str(i))
            os.mkdir(sub)
            f = os.path.join(sub, os.path.basename(name.replace("\\", "/")))  # never the path stored in the zip
            with z.open(name) as a, open(f, "wb") as b:
                shutil.copyfileobj(a, b)
            _keep_file(p, d, root, f, _copy)
            n += 1
    return n


# ------------------------------------------------------------------ panel
def state() -> dict:
    p = projects.active()
    grab = {"on": GRAB["on"], "dir": GRAB["dir"], "all": GRAB["all"], "error": GRAB["error"],
            "sites": [{"name": n, "url": u} for n, u in SITES]}
    if not p or p.get("missing"):
        return {"project": None, "grab": grab}
    d = _load(p["folder"])
    root = media_folder(p["folder"], d)
    ok = os.path.isdir(root)
    tree = _tree(root) if ok else []
    try:
        loose = len(_dropped(root)) if ok else 0
    except OSError as e:
        return {"project": p["name"], "media": root, "found": False, "error": e.strerror, "grab": grab}
    from . import checklist
    return {"checklist": checklist.state(), "project": p["name"], "media": root, "found": ok, "chosen": bool(d["media"]), "structured": _structured(root),
            "bins_missing": bins_missing(p, root) if ok else None, "sorted": bool(d["batches"]),
            "loose": loose, "auto": d["auto"], "auto_note": AUTO_NOTE["text"], "to_resolve": d["to_resolve"],
            "folders": [{"kind": k, "label": v[0], "folder": os.path.relpath(target_for(k, root, d, tree), root),
                         "own": k in d["folders"]} for k, v in KINDS.items()] if ok else [],
            "undo": len(d["batches"][-1]["moves"]) + len(d["batches"][-1].get("clips", [])) + len(d["batches"][-1].get("copies", [])) if d["batches"] else 0,
            "waiting": sum(not q.get("error") for q in d["queue"]),
            "failed": [{"name": os.path.basename(q["path"]), "why": q["error"]} for q in d["queue"] if q.get("error")],
            "caught": d["caught"][::-1][:20], "listen": dict(speech.JOB), "work": follow.WORK["text"], "grab": grab}


def handle(what: str, data: dict, settings: dict, save_settings, busy: bool) -> tuple:
    """POST /api/files_<what>: (answer, http code)."""
    if what in ("plan", "sort", "undo") and busy:
        return {"error": "Motion is still working. Wait for it to finish."}, 409
    from . import checklist, naming
    out = {}
    try:
        if what == "plan":
            out = plan(data.get("kinds"))
        elif what == "sort":
            out = sort_now(bool(data.get("confirm")), data.get("resolve"), data.get("kinds"))
        elif what == "listen_stop":
            speech.stop()
        elif what == "listen_skip":
            skip_listening()
        elif what == "undo":
            out = undo()
        elif what == "bins":
            out = make_bins()
        elif what == "check":  # {id, on}
            checklist.tick(data.get("id", ""), bool(data.get("on")))
        elif what == "cache":
            out = checklist.use_project_cache()
        elif what == "suggest":  # {path}: client and short name for the new project form
            out = naming.suggest(data.get("path") or "")
        elif what == "size":  # {full}: a big project with assembly and rough cut, or a simple video
            checklist.set_full(bool(data.get("full")))
        elif what == "short":  # {name}: short project name for timelines
            _open_project()
            out = {"short": naming.set_short_name(data.get("name", ""))}
        elif what == "folder":  # {path} = change, {} = found automatically
            set_media(data.get("path"))
        elif what == "kind_folder":
            set_kind_folder(data.get("kind", ""), data.get("path"))
        elif what == "auto":
            set_auto(bool(data.get("on")))
        elif what == "to_resolve":
            set_to_resolve(bool(data.get("on")))
        elif what == "retry":
            retry_import()
        elif what == "grab":  # {on, all?, url?}: a site opens only once Grabber is really watching
            if not data.get("on"):
                grab_stop()
            else:
                everything = bool(data.get("all", GRAB["all"]))
                if not GRAB["on"] or everything != GRAB["all"]:
                    grab_start(settings["downloads_dir"], everything)
                if data.get("url"):
                    save_settings({"grab_site": open_site(data["url"])})
        elif what == "downloads":
            if GRAB["on"]:
                grab_start(data.get("path") or "", GRAB["all"])
            save_settings({"downloads_dir": data.get("path") or ""})
        else:
            return {"error": "not found"}, 404
    except rb.ResolveError as e:
        return {"error": str(e)}, 400
    except OSError as e:
        return {"error": f"Could not change the files: {e}"}, 400
    return out or {"ok": True}, 200


def watch(busy, pool) -> None:
    """Background loop of the panel server. busy(): the hub is talking to Resolve right now.
    pool: lock shared with everything that builds timelines, so imports never change the bin under it."""
    def loop():
        while True:
            time.sleep(2)
            for step in (grab_tick, auto_tick, import_tick):
                try:
                    if step is grab_tick:
                        step()
                        continue
                    with pool:
                        if not busy():
                            step()
                except Exception as e:  # a broken disk or file must not stop the loop
                    print(f"intake: {step.__name__}: {type(e).__name__}: {e}", flush=True)
    threading.Thread(target=loop, daemon=True, name="intake").start()
