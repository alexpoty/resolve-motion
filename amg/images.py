"""Find images in local folders or free stock sites and download them.

Sources:
  local     - filenames in the given folders (and AMG_IMAGE_DIRS, ':'-separated)
  openverse - openly licensed images, no API key needed (commercial-use filter on)
  pexels    - needs PEXELS_API_KEY
  unsplash  - needs UNSPLASH_ACCESS_KEY
"""
from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request

IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".heic", ".bmp", ".gif", ".psd", ".exr"}
UA = "ResolveMotion/0.1 (local DaVinci Resolve plugin)"


def _tokens(s: str) -> set:
    return {t for t in re.split(r"[^\w]+", s.lower()) if len(t) > 1}


def search_local(query: str, folders: list | None = None, limit: int = 20) -> list:
    folders = list(folders or [])
    folders += [f for f in os.environ.get("AMG_IMAGE_DIRS", "").split(os.pathsep) if f]
    q = _tokens(query)
    hits = []
    for root in folders:
        root = os.path.expanduser(root)
        for dp, _dn, fns in os.walk(root):
            for fn in fns:
                if os.path.splitext(fn)[1].lower() not in IMG_EXT:
                    continue
                path = os.path.join(dp, fn)
                words = _tokens(os.path.relpath(path, root))
                score = sum(1 for t in q if any(w.startswith(t) or t.startswith(w) for w in words if len(w) > 2))
                if score:
                    hits.append({"source": "local", "path": path, "score": score})
    hits.sort(key=lambda h: -h["score"])
    return hits[:limit]


def _get_json(url: str, headers: dict | None = None) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


def search_openverse(query: str, limit: int = 10) -> list:
    q = urllib.parse.urlencode({"q": query, "page_size": limit, "license_type": "commercial,modification"})
    data = _get_json(f"https://api.openverse.org/v1/images/?{q}")
    return [{"source": "openverse", "url": r["url"], "thumb": r.get("thumbnail"),
             "title": r.get("title"), "author": r.get("creator"),
             "license": f'{r.get("license", "")} {r.get("license_version", "")}'.strip(),
             "page": r.get("foreign_landing_url"), "width": r.get("width"), "height": r.get("height")}
            for r in data.get("results", [])]


def search_pexels(query: str, limit: int = 10) -> list:
    key = os.environ.get("PEXELS_API_KEY")
    if not key:
        return []
    q = urllib.parse.urlencode({"query": query, "per_page": limit})
    data = _get_json(f"https://api.pexels.com/v1/search?{q}", {"Authorization": key})
    return [{"source": "pexels", "url": p["src"]["large2x"], "thumb": p["src"]["medium"],
             "title": p.get("alt"), "author": p.get("photographer"), "license": "Pexels License",
             "page": p.get("url"), "width": p.get("width"), "height": p.get("height")}
            for p in data.get("photos", [])]


def search_unsplash(query: str, limit: int = 10) -> list:
    key = os.environ.get("UNSPLASH_ACCESS_KEY")
    if not key:
        return []
    q = urllib.parse.urlencode({"query": query, "per_page": limit})
    data = _get_json(f"https://api.unsplash.com/search/photos?{q}", {"Authorization": f"Client-ID {key}"})
    return [{"source": "unsplash", "url": p["urls"]["regular"], "thumb": p["urls"]["thumb"],
             "title": p.get("alt_description"), "author": p["user"]["name"], "license": "Unsplash License",
             "page": p["links"]["html"], "width": p.get("width"), "height": p.get("height"),
             "download_location": p["links"].get("download_location")}
            for p in data.get("results", [])]


def search(query: str, sources: list | None = None, folders: list | None = None, limit: int = 10) -> list:
    sources = sources or ["local", "pexels", "unsplash", "openverse"]
    out, errors = [], []
    for s in sources:
        try:
            if s == "local":
                out += search_local(query, folders, limit)
            elif s == "openverse":
                out += search_openverse(query, limit)
            elif s == "pexels":
                out += search_pexels(query, limit)
            elif s == "unsplash":
                out += search_unsplash(query, limit)
        except Exception as e:
            errors.append(f"{s}: {e}")
    if errors:
        out.append({"errors": errors})
    return out


def safe_name(s: str, n: int = 40) -> str:
    return re.sub(r"[^\w\-]+", "_", s).strip("_")[:n] or "img"


def download(url: str, dest_dir: str, name: str, meta: dict | None = None) -> str:
    os.makedirs(dest_dir, exist_ok=True)
    ext = os.path.splitext(urllib.parse.urlparse(url).path)[1].lower()
    if ext not in IMG_EXT:
        ext = ".jpg"
    base = safe_name(name)
    path = os.path.join(dest_dir, base + ext)
    i = 2
    while os.path.exists(path):
        path = os.path.join(dest_dir, f"{base}_v{i}{ext}")
        i += 1
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r, open(path, "wb") as fh:
        fh.write(r.read())
    if meta:  # keep attribution next to the file
        with open(path + ".credits.json", "w", encoding="utf-8") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=1)
        dl = meta.get("download_location")
        if dl and os.environ.get("UNSPLASH_ACCESS_KEY"):  # Unsplash API guideline
            try:
                _get_json(dl, {"Authorization": f"Client-ID {os.environ['UNSPLASH_ACCESS_KEY']}"})
            except Exception:
                pass
    return path
