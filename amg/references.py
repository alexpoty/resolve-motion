"""Reference library of a project: uploaded files and pasted links.

Everything lives in <project>/references/ with an index references.json:
  [{"id", "name", "kind": image|video|site|link, "url"?, "file"?, "preview", "added"}]
"preview" is the image Claude looks at (the picture itself, a frame sheet for videos,
a screenshot for sites).
"""
from __future__ import annotations

import glob
import json
import os
import re
import shutil
import subprocess
import time
import uuid

from . import resolve_bridge as rb

VIDEO_HOSTS = ("instagram.com", "tiktok.com", "youtube.com", "youtu.be", "vimeo.com", "x.com",
               "twitter.com", "facebook.com", "fb.watch", "pinterest.", "dribbble.com", "behance.net")
VID_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}


def frame_sheet(video: str, out_dir: str, n: int = 12) -> str:
    """Contact sheet of n frames (one image = far fewer tokens than n images)."""
    from .audio import ffmpeg_exe
    ff = ffmpeg_exe()
    probe = subprocess.run([ff, "-i", video], capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", probe)
    dur = (int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))) if m else 10.0
    fps = max(n / max(dur, 0.1), 0.05)
    cols = 4 if n > 9 else 3
    rows = (n + cols - 1) // cols
    out = os.path.join(out_dir, os.path.splitext(os.path.basename(video))[0] + "_frames.jpg")
    subprocess.run([ff, "-v", "error", "-y", "-i", video, "-vf",
                    f"fps={fps:.4f},scale=360:-2,tile={cols}x{rows}:padding=6:color=white",
                    "-frames:v", "1", "-q:v", "4", out], check=True)
    return out


def _dir() -> str:
    return rb.project_paths()["references"]


def _index_path() -> str:
    return os.path.join(_dir(), "references.json")


def list_refs() -> list:
    try:
        with open(_index_path(), encoding="utf-8") as fh:
            items = json.load(fh)
    except Exception:
        return []
    return [r for r in items if os.path.exists(r.get("preview") or "")] + \
        [r for r in items if r.get("kind") == "link" and not r.get("preview")]


def _save(items: list) -> None:
    with open(_index_path(), "w", encoding="utf-8") as fh:
        json.dump(items, fh, ensure_ascii=False, indent=1)


def _add(entry: dict) -> dict:
    items = list_refs()
    entry = {"id": uuid.uuid4().hex[:8], "added": time.strftime("%Y-%m-%d %H:%M"), **entry}
    items.insert(0, entry)
    _save(items)
    return entry


def remove(ref_id: str) -> bool:
    items = list_refs()
    keep = [r for r in items if r["id"] != ref_id]
    _save(keep)
    return len(keep) != len(items)


def get(ref_id: str) -> dict | None:
    return next((r for r in list_refs() if r["id"] == ref_id), None)


def allowed_file(path: str) -> bool:
    """Only files inside this project's folder or the plugin folder may be served/attached."""
    p = os.path.realpath(path)
    roots = [os.path.realpath(rb.project_paths(create=False)["root"]), os.path.realpath(rb.WORK_DIR),
             os.path.realpath(rb.save_root())]
    return any(p == r or p.startswith(r + os.sep) for r in roots)


# ------------------------------------------------------------------ files
def add_file(src_path: str, name: str, frame_sheet) -> dict:
    ext = os.path.splitext(name)[1].lower()
    dest = os.path.join(_dir(), f"{int(time.time() * 1000) % 10**8}_{name}")
    shutil.move(src_path, dest)
    if ext in VID_EXT:
        return _add({"name": name, "kind": "video", "file": dest, "preview": frame_sheet(dest, _dir())})
    return _add({"name": name, "kind": "image", "file": dest, "preview": dest})


# ------------------------------------------------------------------ links
def _browser() -> str | None:
    # headless shells first (made for this, no profile/first-run issues), then installed browsers
    cands = [os.environ.get("AMG_BROWSER_EXECUTABLE")]
    cands += sorted(glob.glob(os.path.expanduser("~/.cache/hyperframes/**/chrome-headless-shell"), recursive=True))
    cands += sorted(glob.glob(os.path.expanduser("~/Library/Caches/remotion/**/chrome-headless-shell"), recursive=True))
    cands += sorted(glob.glob(os.path.expanduser("~/.cache/hyperframes/**/Google Chrome for Testing"), recursive=True))
    cands += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
              "/Applications/Chromium.app/Contents/MacOS/Chromium",
              "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
    return next((c for c in cands if c and os.path.isfile(c) and os.access(c, os.X_OK)), None)


def _screenshot(url: str, out: str) -> bool:
    b = _browser()
    if not b:
        return False
    import tempfile
    prof = tempfile.mkdtemp(prefix="amg_chrome_")  # own profile: never touches the user's Chrome
    try:
        r = subprocess.run([b, "--headless=new", "--hide-scrollbars", "--disable-gpu", "--window-size=1280,2000",
                            "--no-first-run", "--no-default-browser-check", "--disable-extensions",
                            f"--user-data-dir={prof}", f"--screenshot={out}", "--timeout=8000", url],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=40)
    except Exception:  # hung or crashed browser: go on without a screenshot
        return False
    finally:
        import shutil
        shutil.rmtree(prof, ignore_errors=True)
    return r.returncode == 0 and os.path.exists(out) and os.path.getsize(out) > 2000


def _download_video(url: str, base: str) -> str | None:
    try:
        import yt_dlp  # optional dependency
    except ImportError:
        return None
    opts = {"outtmpl": base + ".%(ext)s", "format": "mp4/bestvideo[height<=1080]+bestaudio/best",
            "quiet": True, "no_warnings": True, "noplaylist": True, "max_filesize": 300 * 1024 * 1024}
    path = None
    # plain first; then with the user's browser login (Instagram often needs it)
    for cookies in (None, ("chrome",), ("safari",), ("firefox",)):
        o = dict(opts, **({"cookiesfrombrowser": cookies} if cookies else {}))
        try:
            with yt_dlp.YoutubeDL(o) as y:
                info = y.extract_info(url, download=True)
                path = y.prepare_filename(info)
            break
        except Exception:
            continue
    if path is None and not glob.glob(base + ".*"):
        return None
    if not os.path.exists(path):
        hits = glob.glob(base + ".*")
        path = hits[0] if hits else None
    return path


def add_link(url: str, frame_sheet) -> dict:
    url = url.strip()
    if not re.match(r"^https?://", url):
        raise ValueError("Paste a link starting with http:// or https://")
    host = re.sub(r"^https?://(www\.)?", "", url).split("/")[0].lower()
    stamp = int(time.time() * 1000) % 10**8
    safe_host = re.sub(r"[^\w.-]+", "_", host)[:40]
    base = os.path.join(_dir(), f"{stamp}_{safe_host}")
    if any(h in host for h in VIDEO_HOSTS) or os.path.splitext(url.split("?")[0])[1].lower() in VID_EXT:
        vid = _download_video(url, base)
        if vid:
            return _add({"name": host, "kind": "video", "url": url, "file": vid,
                         "preview": frame_sheet(vid, _dir())})
    shot = base + ".png"
    if _screenshot(url, shot):
        return _add({"name": host, "kind": "site", "url": url, "preview": shot})
    # nothing could be fetched: keep the link itself so it isn't lost
    return _add({"name": host, "kind": "link", "url": url, "preview": None,
                 "note": "Couldn't open this link (private account or no access). "
                         "Take a screenshot or download the video and drop the file here."})
