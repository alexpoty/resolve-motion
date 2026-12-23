"""Moving and copying files that Resolve already uses, so that its clips follow and never go offline.

A move: the file is renamed on its own disk (instant, nothing is rewritten), Resolve's clips are relinked to the new
folder, and Resolve's own answer is read back. If a clip did not follow, the file goes back to where it was.
A copy: written, read again and compared with the original before Resolve is pointed at it. The original is never touched.
Relinking keeps the Media Pool clip itself, so timelines, trims, grades and markers stay attached to it. It finds the
file by name, so a file in use is never renamed.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import time

from . import resolve_bridge as rb

WORK = {"running": False, "text": ""}     # shown in the panel while files are being moved


class FollowError(rb.ResolveError):
    pass


def scan(key) -> dict:
    """Every clip of the open Resolve project by its file. key() = one spelling per file.
    locked: files used as proxies, and beginnings of image sequences, which can't be relinked one by one."""
    out = {"name": rb.project().GetName(), "clips": {}, "locked": (set(), [])}

    def walk(folder, parts):
        for c in folder.GetClipList() or []:
            path, proxy = c.GetClipProperty("File Path"), c.GetClipProperty("Proxy Media Path")
            if isinstance(path, str) and path.startswith("/"):
                m = re.search(r"\[\d+-\d+\]", os.path.basename(path))
                if m:
                    out["locked"][1].append(key(os.path.join(os.path.dirname(path), os.path.basename(path)[:m.start()] + "x"))[:-1])
                else:
                    out["clips"].setdefault(key(path), []).append({"clip": c, "id": rb.uid(c), "name": c.GetName(), "path": path, "bin": parts})
            if isinstance(proxy, str) and proxy.startswith("/") and proxy != path:
                out["locked"][0].add(key(proxy))
        for b in folder.GetSubFolderList() or []:
            walk(b, (*parts, b.GetName()))
    walk(rb.project().GetMediaPool().GetRootFolder(), ())
    return out


def used_in(pool: dict | None, path: str, key) -> dict:
    """{file relative to path ("" = path itself): [clips]} of a file or everything in a folder."""
    if not pool:
        return {}
    k = key(path)
    if k in pool["clips"]:
        return {"": pool["clips"][k]}
    if not os.path.isdir(path):
        return {}
    real = os.path.realpath(path)
    return {os.path.relpath(os.path.realpath(cs[0]["path"]), real): cs for f, cs in pool["clips"].items() if f.startswith(k + os.sep)}


def _relink(used: dict, base: str) -> list:
    """Point clips at the files now lying in base. Returns names of clips that did not follow."""
    lost = []
    for rel, cs in used.items():
        new = os.path.join(base, rel) if rel else base
        if not rb.relink([c["clip"] for c in cs], new):
            lost += [c["name"] for c in cs]
    return lost


def move(src: str, folder: str, used: dict, mover) -> str:
    """mover(src, folder) -> new path, without overwriting. Clips follow, or the file goes back."""
    name = os.path.basename(src)
    if used and "" in used and os.path.lexists(os.path.join(folder, name)):
        raise FollowError(f"another file called {name} is already in {os.path.basename(folder)}")
    dst = mover(src, folder)
    lost = _relink(used, dst)
    if lost:
        os.rename(dst, src)
        still = _relink(used, src)
        raise FollowError("Resolve did not follow the file, so it was put back" + (
            f". Check these clips in Resolve: {', '.join(still)}" if still else ""))
    return dst


def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for part in iter(lambda: fh.read(1 << 22), b""):
            h.update(part)
    return h.hexdigest()


def copy_in(src: str, folder: str, clips: list) -> tuple:
    """Copy a file into the project and point its clips at the copy. Returns (copy, made): made is False when the
    same file was there already."""
    name, dst = os.path.basename(src), os.path.join(folder, os.path.basename(src))
    made = not os.path.lexists(dst)
    if made:
        tmp = os.path.join(folder, f".{name}.copying")
        try:
            h = hashlib.sha256()
            with open(src, "rb") as a, open(tmp, "wb") as b:
                for part in iter(lambda: a.read(1 << 22), b""):
                    h.update(part)
                    b.write(part)
                b.flush()
                os.fsync(b.fileno())
            if _sha(tmp) != h.hexdigest():
                raise FollowError("the copy differs from the original")
            try:
                shutil.copystat(src, tmp)
            except OSError:
                pass
            os.rename(tmp, dst)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    elif os.path.getsize(dst) != os.path.getsize(src) or _sha(dst) != _sha(src):
        raise FollowError(f"another file called {name} is already in {os.path.basename(folder)}")
    lost = _relink({"": clips}, dst)
    if lost:
        still = _relink({"": clips}, src)
        if made and not still:
            os.remove(dst)
        raise FollowError("Resolve did not switch to the copy" + (f". Check these clips in Resolve: {', '.join(still)}" if still else ""))
    return dst, made


def drop_copy(c: dict, pool: dict, key) -> bool:
    """Undo of copy_in: clips go back to the original; the copy is removed only if it is ours, unchanged and unused."""
    if not os.path.exists(c["from"]) or not os.path.exists(c["to"]):
        return False
    here = pool["clips"].get(key(c["to"]), [])
    back = [x for x in here if x["id"] in c["ids"]]
    if back and _relink({"": back}, c["from"]):
        _relink({"": back}, c["to"])
        return False
    st = os.stat(c["to"])
    if c["made"] and len(back) == len(here) and key(c["to"]) not in pool["locked"][0] and [st.st_size, int(st.st_mtime)] == c["stamp"]:
        os.remove(c["to"])
    return True


def stamp(path: str) -> list:
    st = os.stat(path)
    return [st.st_size, int(st.st_mtime)]


def wait_for(check, sec: float = 3.0) -> bool:
    end = time.time() + sec
    while not check():
        if time.time() > end:
            return False
        time.sleep(0.1)
    return True
