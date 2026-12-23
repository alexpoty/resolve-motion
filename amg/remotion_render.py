"""Render Remotion templates to transparent ProRes 4444 clips (or PNG stills).

The Remotion project lives in <package>/../remotion (dev checkout) or AMG_REMOTION_DIR.
Fonts: system fonts are used as installed; Google Fonts are downloaded once into
<remotion>/public/fonts and passed to the template as local font faces.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
_DEV_DIR = os.path.normpath(os.path.join(HERE, "..", "remotion"))
REMOTION_DIR = os.environ.get("AMG_REMOTION_DIR") or (
    _DEV_DIR if os.path.isdir(os.path.join(_DEV_DIR, "src"))
    else os.path.expanduser("~/Movies/ResolveMotion/remotion"))
UA_WOFF2 = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

TEMPLATES = ["Caption", "Headline", "List", "Counter", "LowerThird", "BigWord", "Brackets", "ImageCard", "Backdrop", "Stack", "Kinetic"]


class RenderError(RuntimeError):
    pass


def _node_bin(name: str) -> str:
    cands = [os.path.join(REMOTION_DIR, "node_modules", ".bin", name)]
    home_node = os.path.expanduser("~/Movies/ResolveMotion/node/bin")
    for d in (home_node, "/opt/homebrew/bin", "/usr/local/bin"):
        cands.append(os.path.join(d, name))
    found = shutil.which(name)
    if found:
        cands.append(found)
    for c in cands:
        if os.path.exists(c):
            return c
    raise RenderError(f"{name} not found. Run the installer (it sets up Node.js and Remotion).")


def _env() -> dict:
    env = dict(os.environ)
    extra = [os.path.expanduser("~/Movies/ResolveMotion/node/bin"), "/opt/homebrew/bin", "/usr/local/bin"]
    env["PATH"] = os.pathsep.join(extra + [env.get("PATH", "")])
    return env


# --------------------------------------------------------------- fonts
def _system_has(family: str) -> bool:
    try:
        from .brand import font_index
        return any(f.lower() == family.lower() for f, _ in font_index())
    except Exception:
        return False


def ensure_google_font(family: str) -> list:
    """Download a Google font family (woff2) into public/fonts. Returns font-face dicts."""
    safe = re.sub(r"[^\w]+", "_", family)
    d = os.path.join(REMOTION_DIR, "public", "fonts", safe)
    meta = os.path.join(d, "faces2.json")  # 2: with real weights
    if os.path.exists(meta):
        with open(meta, encoding="utf-8") as fh:
            return json.load(fh)
    q = urllib.parse.quote(family)
    css, best = None, 0
    # Google answers a range the family doesn't have with an error, or with weight 400 alone. Keep looking for real
    # weights: with only 400 every heading comes out thin.
    for v in (":ital,wght@0,100..900;1,100..900", ":ital,wght@0,200..800;1,200..800", ":ital,wght@0,300..800;1,300..800",
              ":ital,wght@0,400..700;1,400..700", ":ital,wght@0,400..900;1,400..900", ":wght@100..900", ":wght@200..900",
              ":wght@200..800", ":wght@300..900", ":wght@400..900", ":wght@300..800", ":wght@400..800", ":wght@300..700",
              ":wght@400..700", ":ital,wght@0,400;0,500;0,700;0,900;1,400;1,700", ":ital,wght@0,400;0,700;1,400;1,700",
              ":wght@400;500;600;700;800", ":wght@400;700;900", ":wght@400;700", ":ital@0;1", ""):
        try:
            req = urllib.request.Request(f"https://fonts.googleapis.com/css2?family={q}{v}&display=block",
                                         headers={"User-Agent": UA_WOFF2})
            with urllib.request.urlopen(req, timeout=20) as r:
                text = r.read().decode()
        except urllib.error.HTTPError:
            continue
        except Exception:
            if css:
                break
            return []
        found = set(re.findall(r"font-weight:\s*([\d ]+);", text))
        score = 100 if any(" " in w.strip() for w in found) else len(found)
        if score > best:
            css, best = text, score
        if score >= 100 or score >= 3:
            break
    if not css:
        return []
    os.makedirs(d, exist_ok=True)
    faces = []
    for block in re.findall(r"@font-face\s*{([^}]*)}", css):
        url = re.search(r"url\((https://[^)]+)\)", block)
        if not url:
            continue
        rng = re.search(r"unicode-range:\s*([^;]+);", block)
        if rng and not re.search(r"U\+0000|U\+0400|U\+0100", rng.group(1)):
            continue  # keep latin, latin-ext, cyrillic subsets only
        weight = re.search(r"font-weight:\s*([\d ]+);", block).group(1).strip()
        style = re.search(r"font-style:\s*(\w+);", block).group(1)
        fn = hashlib.sha1(url.group(1).encode()).hexdigest()[:16] + ".woff2"
        path = os.path.join(d, fn)
        if not os.path.exists(path):
            urllib.request.urlretrieve(url.group(1), path)
        faces.append({"family": family, "src": f"fonts/{safe}/{fn}", "weight": weight, "style": style,
                      "unicodeRange": rng.group(1).strip() if rng else None})
    with open(meta, "w", encoding="utf-8") as fh:
        json.dump(faces, fh)
    return faces


def font_faces(kit: dict) -> list:
    faces = []
    fams = {kit["fonts"][k]["family"] for k in ("sans", "sans_regular", "display") if k in kit["fonts"]}
    for fam in sorted(fams):
        if not _system_has(fam):
            faces += ensure_google_font(fam)
    return faces


# ---------------------------------------------------------------- assets
def stage_asset(path: str) -> str:
    """Copy a local image into public/cache and return its staticFile path."""
    ext = os.path.splitext(path)[1].lower() or ".jpg"
    h = hashlib.sha1((os.path.abspath(path) + str(os.path.getmtime(path))).encode()).hexdigest()[:16]
    rel = f"cache/{h}{ext}"
    dst = os.path.join(REMOTION_DIR, "public", rel)
    if not os.path.exists(dst):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        for old in os.scandir(os.path.dirname(dst)):  # copies are made again when needed (srcPath), so none stay for long
            if old.is_file() and time.time() - old.stat().st_mtime > 2 * 86400:
                os.unlink(old.path)
        shutil.copyfile(path, dst)
    return rel


# ---------------------------------------------------------------- render
def _props(template: str, props: dict, kit: dict, width: int, height: int, fps: float, duration_sec: float) -> str:
    if template not in TEMPLATES:
        raise RenderError(f"Unknown template {template}. Available: {TEMPLATES}")
    full = {"kit": kit, "width": int(width), "height": int(height), "fps": float(fps),
            "durationInFrames": max(1, int(round(duration_sec * fps))), "fontFaces": font_faces(kit), **props}
    fd, path = tempfile.mkstemp(prefix="amg_props_", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(full, fh, ensure_ascii=False)
    return path


def _run(args: list, timeout: int) -> None:
    browser = os.environ.get("AMG_BROWSER_EXECUTABLE")
    if browser:
        args = args + [f"--browser-executable={browser}"]
    r = subprocess.run(args, cwd=REMOTION_DIR, env=_env(), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if r.returncode != 0:
        raise RenderError((r.stderr or r.stdout)[-1500:])


def render_clip(template: str, props: dict, kit: dict, width: int, height: int, fps: float,
                duration_sec: float, out_path: str, timeout: int = 900) -> str:
    """Render a transparent ProRes 4444 .mov."""
    pf = _props(template, props, kit, width, height, fps, duration_sec)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    try:
        _run([_node_bin("remotion"), "render", "src/index.ts", template, out_path, f"--props={pf}",
              "--codec=prores", "--prores-profile=4444", "--pixel-format=yuva444p10le",
              "--image-format=png", "--log=error"], timeout)
    finally:
        os.unlink(pf)
    if not os.path.exists(out_path):
        raise RenderError("Render finished but no file was written")
    return out_path


def render_still(template: str, props: dict, kit: dict, width: int, height: int, fps: float,
                 duration_sec: float, at_sec: float, out_path: str, timeout: int = 180) -> str:
    pf = _props(template, props, kit, width, height, fps, duration_sec)
    try:
        _run([_node_bin("remotion"), "still", "src/index.ts", template, out_path, f"--props={pf}",
              f"--frame={max(0, int(round(at_sec * fps)))}", "--image-format=png", "--log=error"], timeout)
    finally:
        os.unlink(pf)
    return out_path
