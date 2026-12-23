"""Motion projects: one folder on disk per video, picked by the user.

The user's folder IS the project folder (nothing extra is created around it):
  <folder>/renders, assets/{audio,images,icons}, references   - files the user may need
  <folder>/.motion/, or <folder>/00_ADMIN/Hub/ in the user's own folder structure - service files:
      project.json   name, client, look, linked Resolve project + timeline, Media Pool bin, AI session
      chat.json      conversation shown in the panel
      previews/      drafts.json, words.json, layout.json, reel_style.json, preview frames, proxy

Projects made before v0.0.10 keep working where they are: their `previews` folder stays in place.
The list of known projects lives in <WORK_DIR>/projects.json (shared by the panel and MCP server).
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import threading
import time
import uuid

from . import resolve_bridge as rb

META = ".motion"
ADMIN_RE = re.compile(r"^\d*[\s_.-]*admin$", re.I)  # "00_ADMIN" in the user's project structure
RENDER_RE = re.compile(r"^[A-Za-z]+_\d{13}(_[^/]*)?\.mov$")  # names given by render_and_place
_tlock = threading.RLock()


class ProjectError(rb.ResolveError):
    pass


# ------------------------------------------------------------------ storage
def _registry_file() -> str:
    return os.path.join(rb.WORK_DIR, "projects.json")


@contextlib.contextmanager
def _locked():
    """The panel and the MCP server are two processes writing the same small files."""
    with _tlock:
        os.makedirs(rb.WORK_DIR, exist_ok=True)
        fh = open(os.path.join(rb.WORK_DIR, ".projects.lock"), "w")
        try:
            try:
                import fcntl
                fcntl.flock(fh, fcntl.LOCK_EX)
            except (ImportError, OSError):
                pass
            yield
        finally:
            fh.close()


def _read(path: str, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _write(path: str, obj) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _registry() -> dict:
    r = _read(_registry_file(), {})
    return {"active": r.get("active"), "projects": r.get("projects") or [], "hidden": r.get("hidden") or []}


def meta_dir(folder: str) -> str:
    """Service folder of a project, relative to it. The user keeps everything about a video in its folder:
    the hub's files go to 00_ADMIN/Hub there. Projects that already have .motion keep it."""
    if not os.path.isdir(os.path.join(folder, META)):
        try:
            own = next((n for n in sorted(os.listdir(folder)) if ADMIN_RE.match(n) and os.path.isdir(os.path.join(folder, n))), None)
        except OSError:
            own = None
        if own:
            return os.path.join(own, "Hub")
    return META


def _meta_file(folder: str) -> str:
    return os.path.join(folder, meta_dir(folder), "project.json")


def _norm(path: str) -> str:
    return os.path.abspath(os.path.expanduser(path)).rstrip(os.sep) or os.sep


def video_root(folder: str) -> str:
    """The user may pick 00_ADMIN (or Hub inside it) itself: the project is the folder around it."""
    folder = _norm(folder)
    if os.path.basename(folder) == "Hub" and ADMIN_RE.match(os.path.basename(os.path.dirname(folder))):
        folder = os.path.dirname(folder)
    return os.path.dirname(folder) if ADMIN_RE.match(os.path.basename(folder)) else folder


def _same(a: str, b: str) -> bool:
    return os.path.realpath(a) == os.path.realpath(b)


# ------------------------------------------------------------------- lookup
def entry(pid: str) -> dict | None:
    return next((e for e in _registry()["projects"] if e["id"] == pid), None)


def active() -> dict | None:
    """The project opened in the panel, or None. {"id", "folder", ...project.json}"""
    reg = _registry()
    e = next((x for x in reg["projects"] if x["id"] == reg["active"]), None)
    if not e:
        return None
    meta = _read(_meta_file(e["folder"]), None)
    if meta is None:
        return {"id": e["id"], "folder": e["folder"], "name": e.get("name") or os.path.basename(e["folder"]),
                "missing": True}
    return {**meta, "folder": e["folder"]}


def folder_of_active() -> str | None:
    """Folder of the open project. Raises when it is gone (moved, or its disk is not connected), so
    files never land silently somewhere else."""
    p = active()
    if not p:
        return None
    if p.get("missing"):
        raise ProjectError(f"Project folder not found: {p['folder']}. Connect the disk, or open the "
                           "folder from its new place in Projects.")
    return p["folder"]


def known_folders() -> list:
    return [e["folder"] for e in _registry()["projects"]]


def home_of(folder: str) -> str | None:
    """Where a project keeps its graphics inside the user's own folder structure (see _graphics_home)."""
    return (_read(_meta_file(folder), None) or {}).get("home")


def update(**fields) -> dict | None:
    """Merge fields into the open project's project.json. No-op without an open project."""
    with _locked():
        p = active()
        if not p or p.get("missing"):
            return None
        folder = p.pop("folder")
        p.update(fields)
        p["updated"] = time.strftime("%Y-%m-%d %H:%M")
        _write(_meta_file(folder), p)
        return {**p, "folder": folder}


# ------------------------------------------------------------------- legacy
def _is_legacy(folder: str) -> bool:
    if os.path.exists(os.path.join(folder, "previews", "drafts.json")):
        return True
    try:
        return any(RENDER_RE.match(n) for n in os.listdir(os.path.join(folder, "renders")))
    except OSError:
        return False


def _legacy() -> list:
    """Folders made by earlier versions that are not in the list yet."""
    reg = _registry()
    known = {os.path.realpath(f) for f in [e["folder"] for e in reg["projects"]] + reg["hidden"]}
    dirs = rb._project_dirs()
    cands = [(f, n) for n, f in dirs.items()]
    for root in dict.fromkeys([rb.save_root(), rb.WORK_DIR]):
        try:
            cands += [(os.path.join(root, n), None) for n in sorted(os.listdir(root))
                      if not n.startswith((".", "_general"))]
        except OSError:
            pass
    out = []
    for folder, resolve_name in cands:
        rp = os.path.realpath(folder)
        if rp in known or not os.path.isdir(folder) or not _is_legacy(folder):
            continue
        known.add(rp)
        out.append((_norm(folder), resolve_name or os.path.basename(folder)))
    return out


# ------------------------------------------------------------------ actions
def exists_in(folder: str) -> bool:
    folder = video_root(folder)
    return os.path.exists(_meta_file(folder)) or _is_legacy(folder)


def _check_folder(folder: str) -> str:
    if not (folder or "").strip():
        raise ProjectError("Choose a folder for the project")
    folder = video_root(folder)
    if folder == os.sep or _same(folder, os.path.expanduser("~")) or _same(folder, rb.WORK_DIR):
        raise ProjectError("Choose a separate folder for this project")
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError as e:
        raise ProjectError(f"Can't use this folder: {e}")
    if not os.access(folder, os.W_OK):
        raise ProjectError("Motion can't write to this folder")
    return folder


def _register(meta: dict, folder: str, activate: bool = True) -> None:
    reg = _registry()
    reg["projects"] = [e for e in reg["projects"] if e["id"] != meta["id"] and not _same(e["folder"], folder)]
    reg["projects"].insert(0, {"id": meta["id"], "folder": folder, "name": meta["name"], "opened": time.time()})
    reg["hidden"] = [h for h in reg["hidden"] if not _same(h, folder)]
    if activate:
        reg["active"] = meta["id"]
    _write(_registry_file(), reg)


def _new_meta(name: str, client: str | None, look: str | None, **extra) -> dict:
    now = time.strftime("%Y-%m-%d %H:%M")
    return {"id": uuid.uuid4().hex[:10], "name": name, "client": client, "look": look, "created": now,
            "updated": now, "resolve_project": None, "timeline": None, "bin": None, "session_id": None, **extra}


def current_target() -> dict:
    """The Resolve project + timeline open right now, in the shape stored in project.json."""
    p, tl = rb.project(), rb.timeline()
    return {"resolve_project": {"name": p.GetName(), "uid": rb.uid(p)},
            "timeline": {"name": tl.GetName(), "uid": rb.uid(tl)}}


def _graphics_home(folder: str, name: str) -> str | None:
    """A folder with the user's own structure (04_GRAPHICS next to 01_VIDEO...): graphics go inside it, in a
    folder named after the timeline, like the bin in Resolve. None: the picked folder is used directly."""
    try:
        own = next((n for n in sorted(os.listdir(folder)) if rb.GRAPHICS_BIN.match(n) and os.path.isdir(os.path.join(folder, n))), None)
    except OSError:
        own = None
    return os.path.join(own, rb.safe_name(name)) if own else None


def create(folder: str, name: str = "", client: str | None = None, look: str | None = None) -> dict:
    folder = _check_folder(folder)
    if exists_in(folder):
        raise ProjectError("This folder already holds a Motion project. Open it instead.")
    try:
        target = current_target()
    except Exception:  # Resolve closed or no timeline: linked on first use
        target = {}
    name = (name or "").strip() or (target.get("timeline") or {}).get("name") or os.path.basename(folder)
    with _locked():
        meta = _new_meta(name, client, look, root=folder, previews=os.path.join(meta_dir(folder), "previews"),
                         home=_graphics_home(folder, (target.get("timeline") or {}).get("name") or name), **target)
        _write(_meta_file(folder), meta)
        _register(meta, folder)
    rb.project_paths()  # make the subfolders
    return active()


def open_folder(folder: str) -> dict:
    """Open the project stored in a folder (also after the folder was moved, and pre-0.0.10 ones)."""
    folder = video_root(folder)
    with _locked():
        meta = _read(_meta_file(folder), None)
        if meta is None:
            if not _is_legacy(folder):
                raise ProjectError("There is no Motion project in this folder")
            name = next((n for f, n in _legacy() if _same(f, folder)), os.path.basename(folder))
            meta = _new_meta(name, None, None, root=folder, previews="previews",
                             resolve_project={"name": name, "uid": None})
            _write(_meta_file(folder), meta)
        old = meta.get("root")
        if old and old != folder:
            e = entry(meta["id"])
            if e and not _same(e["folder"], folder) and os.path.exists(_meta_file(e["folder"])):
                meta["id"] = uuid.uuid4().hex[:10]  # copied in Finder: a project of its own
                meta["session_id"] = None
            _repoint(folder, meta, old, folder)
            meta["root"] = folder
            _write(_meta_file(folder), meta)
        _register(meta, folder)
    return active()


def open_project(pid: str) -> dict:
    e = entry(pid)
    if e:
        if not os.path.isdir(e["folder"]):
            raise ProjectError(f"Folder not found: {e['folder']}. Connect the disk, or use Open folder if you moved it.")
        return open_folder(e["folder"])
    if pid.startswith("legacy:"):
        return open_folder(pid[len("legacy:"):])
    raise ProjectError("Project not found")


def _repoint(folder: str, meta: dict, old: str, new: str) -> None:
    """Paths inside the project's json files are absolute: move them from the old root to the new."""
    def fix(v):
        if isinstance(v, str):
            return new + v[len(old):] if v == old or v.startswith(old + os.sep) else v
        if isinstance(v, list):
            return [fix(x) for x in v]
        if isinstance(v, dict):
            return {k: fix(x) for k, x in v.items()}
        return v
    prev = os.path.join(folder, meta.get("previews") or "previews")
    for f in (os.path.join(prev, "drafts.json"), os.path.join(prev, "proxy", "proxy.json"),
              os.path.join(folder, "references", "references.json"), os.path.join(folder, meta_dir(folder), "references", "references.json"),
              os.path.join(folder, meta_dir(folder), "files.json")):
        d = _read(f, None)
        if d is not None:
            _write(f, fix(d))


def duplicate(pid: str, folder: str, name: str = "") -> dict:
    """Copy drafts, transcript, references and images into another folder. Renders and the chat stay with
    the original; the copy links to a timeline when it is first used."""
    e = entry(pid)
    if not e:
        if not pid.startswith("legacy:"):
            raise ProjectError("Project not found")
        src = pid[len("legacy:"):]
    else:
        src = e["folder"]
    meta = _read(_meta_file(src), None) or {"name": os.path.basename(src), "previews": "previews"}
    if not os.path.isdir(src):
        raise ProjectError(f"Folder not found: {src}")
    folder = _check_folder(folder)
    if exists_in(folder):
        raise ProjectError("This folder already holds a Motion project. Choose another one.")
    if os.path.realpath(folder).startswith(os.path.realpath(src) + os.sep):
        raise ProjectError("Choose a folder outside the original project")
    with _locked():
        new = _new_meta((name or "").strip() or f"{meta['name']} copy", meta.get("client"), meta.get("look"),
                        root=folder, previews=os.path.join(meta_dir(folder), "previews"),
                        home=meta.get("home"))
        src_prev = os.path.join(src, meta.get("previews") or "previews")
        dst_prev = os.path.join(folder, new["previews"])
        if os.path.isdir(src_prev):
            shutil.copytree(src_prev, dst_prev, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("proxy", "live", "frame_*", "words_meta.json"))
        home = meta.get("home")
        for sub in (os.path.join(home, "images"), os.path.join(home, "icons")) if home else ("assets", "references"):
            if os.path.isdir(os.path.join(src, sub)):
                shutil.copytree(os.path.join(src, sub), os.path.join(folder, sub), dirs_exist_ok=True)
        old_meta, new_meta = os.path.join(src, meta_dir(src)), os.path.join(folder, meta_dir(folder))
        if os.path.isdir(os.path.join(old_meta, "references")):
            shutil.copytree(os.path.join(old_meta, "references"), os.path.join(new_meta, "references"), dirs_exist_ok=True)
        _repoint(folder, new, old_meta, new_meta)
        # previews first: with the pre-0.0.10 layout they sit in another subfolder
        _repoint(folder, new, src_prev, dst_prev)
        _repoint(folder, new, src, folder)
        dfile = os.path.join(dst_prev, "drafts.json")
        ds = _read(dfile, None)
        if ds:
            for d in ds:
                d.pop("placed", None)
                d.pop("removed", None)
            _write(dfile, ds)
        files = _read(os.path.join(old_meta, "files.json"), {})
        if files:  # same media folder; what was sorted and caught belongs to the original
            _write(os.path.join(new_meta, "files.json"), {k: files[k] for k in ("media", "folders", "to_resolve") if k in files})
        _write(_meta_file(folder), new)
        _register(new, folder)
    rb.project_paths()
    return active()


def remove(pid: str) -> bool:
    """Take a project off the list. Nothing on disk is touched."""
    with _locked():
        reg = _registry()
        folder = pid[len("legacy:"):] if pid.startswith("legacy:") else (entry(pid) or {}).get("folder")
        if not folder:
            return False
        reg["projects"] = [e for e in reg["projects"] if e["id"] != pid]
        reg["hidden"].append(folder)
        if reg["active"] == pid:
            reg["active"] = None
        _write(_registry_file(), reg)
    return True


def rename_client(old: str, new: str | None) -> None:
    """A client card was renamed (or deleted: new=None): follow it in every reachable project."""
    with _locked():
        for folder in known_folders():
            m = _read(_meta_file(folder), None)
            if m and m.get("client") == old:
                m["client"] = new
                _write(_meta_file(folder), m)


def _previews(folder: str, meta: dict) -> str:
    return os.path.join(folder, meta.get("previews") or "previews")


def thumb(pid: str) -> str | None:
    """Picture for the project card: a frame of the video, else the newest graphic preview."""
    folder = pid[len("legacy:"):] if pid.startswith("legacy:") else (entry(pid) or {}).get("folder")
    if not folder or (pid.startswith("legacy:") and not any(_same(f, folder) for f, _ in _legacy())):
        return None
    prev = _previews(folder, _read(_meta_file(folder), {}))
    if os.path.exists(os.path.join(prev, "thumb.jpg")):
        return os.path.join(prev, "thumb.jpg")
    try:
        pics = [os.path.join(prev, n) for n in os.listdir(prev) if re.match(r"draft_\w+\.jpg$|frame_\d+\.png$", n)]
    except OSError:
        return None
    return max(pics, key=os.path.getmtime) if pics else None


def listing() -> list:
    reg = _registry()
    out = []
    for e in reg["projects"]:
        m = _read(_meta_file(e["folder"]), None)
        c = {"id": e["id"], "folder": e["folder"], "name": (m or e).get("name") or os.path.basename(e["folder"]),
             "active": e["id"] == reg["active"], "missing": m is None}
        if m:
            c.update(client=m.get("client"), updated=m.get("updated"),
                     timeline=(m.get("timeline") or {}).get("name"), graphics=len(_read(
                         os.path.join(_previews(e["folder"], m), "drafts.json"), [])))
        out.append(c)
    for folder, name in _legacy():
        t = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(folder)))
        out.append({"id": "legacy:" + folder, "folder": folder, "name": name, "active": False, "missing": False,
                    "legacy": True, "updated": t,
                    "graphics": len(_read(os.path.join(folder, "previews", "drafts.json"), []))})
    for c in out:
        c["thumb"] = bool(thumb(c["id"]))
    return out


# --------------------------------------------------------- link to a timeline
def _differs(saved: dict | None, now: dict) -> bool:
    if not saved:
        return False
    if saved.get("uid") and now.get("uid"):
        return saved["uid"] != now["uid"]
    return rb.safe_name(saved.get("name") or "") != rb.safe_name(now.get("name") or "")


def target_state() -> dict:
    """{"ok": bool, "reason"?: project|timeline|closed, "project", "timeline"} for the open project."""
    p = active()
    if not p or p.get("missing"):
        return {"ok": True}
    want = {"project": (p.get("resolve_project") or {}).get("name"), "timeline": (p.get("timeline") or {}).get("name")}
    try:
        now = current_target()
    except Exception as e:
        return {"ok": False, "reason": "closed", "error": str(e), **want}
    if _differs(p.get("resolve_project"), now["resolve_project"]):
        return {"ok": False, "reason": "project", **want}
    if _differs(p.get("timeline"), now["timeline"]):
        return {"ok": False, "reason": "timeline", **want}
    return {"ok": True, **want}


def require_target() -> None:
    """Stop before touching a timeline that belongs to another video. Links the project on first use."""
    p = active()
    if not p or p.get("missing"):
        return
    st = target_state()
    if st["ok"]:
        if not p.get("timeline") or not (p.get("resolve_project") or {}).get("uid"):
            link_current()
        return
    if st["reason"] == "closed":
        raise ProjectError(st["error"])
    what = f"timeline \"{st['timeline']}\"" if st["reason"] == "timeline" else f"Resolve project \"{st['project']}\""
    raise ProjectError(f"The Motion project \"{p['name']}\" belongs to {what}, but another one is open in Resolve. "
                       "Open the right one, open another Motion project, or press \"Use this timeline\" in the panel.")


def link_current() -> dict | None:
    now = current_target()
    p = active() or {}
    fields = dict(now)
    if _differs(p.get("timeline"), now["timeline"]) or _differs(p.get("resolve_project"), now["resolve_project"]):
        fields["bin"] = None
    return update(**fields)


def switch_to_timeline() -> bool:
    """Bring up the project's own timeline (same Resolve project)."""
    p = active() or {}
    want = p.get("timeline")
    if not want:
        return False
    proj = rb.project()
    for i in range(1, int(proj.GetTimelineCount() or 0) + 1):
        tl = proj.GetTimelineByIndex(i)
        if tl and not _differs(want, {"name": tl.GetName(), "uid": rb.uid(tl)}):
            return bool(proj.SetCurrentTimeline(tl))
    raise ProjectError(f"Timeline \"{want['name']}\" is not in the open Resolve project")


# --------------------------------------------------------------------- chat
def _chat_file() -> str | None:
    folder = folder_of_active()
    return os.path.join(folder, meta_dir(folder), "chat.json") if folder else None


def chat() -> list:
    f = _chat_file()
    return _read(f, []) if f else []


def chat_add(role: str, text: str) -> None:
    f = _chat_file()
    if not f or not (text or "").strip():
        return
    with _locked():
        log = _read(f, [])
        log.append({"role": role, "text": text, "at": time.strftime("%Y-%m-%d %H:%M")})
        _write(f, log[-400:])


def chat_new() -> None:
    """Start over; the previous conversation is kept next to it with a date."""
    f = _chat_file()
    if f and os.path.exists(f):
        os.replace(f, f[:-5] + time.strftime("_%Y%m%d-%H%M%S.json"))
    update(session_id=None)


def chat_recap(limit: int = 6000) -> str:
    """Tail of the saved conversation, for an engine that lost its own memory of it."""
    lines, size = [], 0
    for m in reversed([m for m in chat() if m["role"] in ("me", "ai")]):
        s = ("User: " if m["role"] == "me" else "You: ") + m["text"][:1500]
        if size + len(s) > limit:
            break
        lines.append(s)
        size += len(s)
    return "\n".join(reversed(lines))
