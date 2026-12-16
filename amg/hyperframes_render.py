"""Second render engine: HyperFrames (HTML + GSAP) -> transparent ProRes 4444 .mov.

Each render builds a tiny project folder (index.html + gsap + our templates.js + local fonts)
and runs `hyperframes render --format mov`. Same props/kit as the Remotion templates.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile

from . import remotion_render as rr

HERE = os.path.dirname(os.path.abspath(__file__))
_DEV = os.path.normpath(os.path.join(HERE, "..", "hyperframes"))
HF_DIR = os.environ.get("AMG_HYPERFRAMES_DIR") or (
    _DEV if os.path.isfile(os.path.join(_DEV, "templates.js"))
    else os.path.expanduser("~/Movies/ResolveMotion/hyperframes"))
TEMPLATES = ["Caption", "Headline", "Stack", "Kinetic", "List", "ImageCard", "Subtitles", "TitleCard", "Transition"]
LOOKS = {
    # calm editorial look: one clean sans
    "clean": {"sans": {"family": "Inter", "style": "SemiBold"}, "display": {"family": "Inter", "style": "ExtraBold"}},
    # creator/trend look: heavy sans + italic serif accents
    "trend": {"sans": {"family": "Inter", "style": "Black"}, "display": {"family": "Instrument Serif", "style": "Italic"}},
}


def apply_look(kit: dict, look: str | None, reel: dict | None = None) -> dict:
    """Kit copy with the look's fonts (brand colors stay). look: clean | trend | reel."""
    k = json.loads(json.dumps(kit))
    if look == "reel":
        base = (reel or {}).get("base", "trend")
        th = (reel or {}).get("theme") or {}
        if not k.get("keep_fonts"):
            k.setdefault("fonts", {}).update(json.loads(json.dumps(LOOKS[base if base in LOOKS else "trend"])))
        if th.get("textFont"):
            k["fonts"]["sans"] = {"family": th["textFont"], "style": "Bold"}
        if th.get("accentFont"):
            k["fonts"]["display"] = {"family": th["accentFont"], "style": "Regular"}
        k["fonts"].pop("sans_regular", None)
        return k
    look = look if look in LOOKS else "clean"
    if k.get("keep_fonts"):  # client kit with its own fonts (from website)
        return k
    k.setdefault("fonts", {}).update(json.loads(json.dumps(LOOKS[look])))
    k["fonts"].pop("sans_regular", None)
    return k


class RenderError(RuntimeError):
    pass


def _bin() -> str:
    for c in (os.path.join(HF_DIR, "node_modules", ".bin", "hyperframes"),
              os.path.expanduser("~/Movies/ResolveMotion/node/bin/hyperframes")):
        if os.path.exists(c):
            return c
    found = shutil.which("hyperframes")
    if found:
        return found
    raise RenderError("hyperframes CLI not found. Run the installer (npm i hyperframes in the hyperframes folder).")


def _fonts_css(kit: dict, dest: str) -> str:
    """Copy downloaded Google font files next to index.html and return @font-face CSS."""
    css = []
    for f in rr.font_faces(kit):
        src = os.path.join(rr.REMOTION_DIR, "public", f["src"])
        if not os.path.exists(src):
            continue
        rel = f["src"]
        os.makedirs(os.path.dirname(os.path.join(dest, rel)), exist_ok=True)
        shutil.copyfile(src, os.path.join(dest, rel))
        rng = f";unicode-range:{f['unicodeRange']}" if f.get("unicodeRange") else ""
        css.append(f"@font-face{{font-family:\"{f['family']}\";src:url('{rel}') format('woff2');"
                   f"font-weight:{f['weight']};font-style:{f['style']};font-display:block{rng}}}")
    return "\n".join(css)


def build_project(template: str, props: dict, kit: dict, width: int, height: int,
                  duration_sec: float, dest: str) -> str:
    if template not in TEMPLATES:
        raise RenderError(f"Unknown HyperFrames template {template}. Available: {TEMPLATES}")
    os.makedirs(dest, exist_ok=True)
    kit = apply_look(kit, props.get("look"), props.get("reel"))
    src = props.get("src")
    if src and not str(src).startswith(("http://", "https://", "data:")):
        full = src if os.path.isabs(src) else os.path.join(rr.REMOTION_DIR, "public", src)
        if os.path.exists(full):
            name = "img" + os.path.splitext(full)[1].lower()
            shutil.copyfile(full, os.path.join(dest, name))
            props = {**props, "src": name}
    for f in ("templates.js", "base.css"):
        shutil.copyfile(os.path.join(HF_DIR, f), os.path.join(dest, f))
    gs = os.path.join(HF_DIR, "gsap.min.js")
    if not os.path.exists(gs):
        gs = os.path.join(HF_DIR, "node_modules", "gsap", "dist", "gsap.min.js")
    shutil.copyfile(gs, os.path.join(dest, "gsap.min.js"))
    fonts = _fonts_css(kit, dest)
    P = {k: v for k, v in props.items() if v is not None}
    P.update(template=template, width=width, height=height, duration=duration_sec)
    dur = f"{duration_sec:.3f}"
    html = f"""<!doctype html>
<html lang="en"><head><meta charset="UTF-8" />
<meta name="viewport" content="width={width}, height={height}" />
<script src="gsap.min.js"></script>
<link rel="stylesheet" href="base.css" />
<style>{fonts}
html,body{{width:{width}px;height:{height}px}}</style>
</head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{dur}" data-width="{width}" data-height="{height}">
  <div id="stage" class="clip" data-start="0" data-duration="{dur}" data-track-index="0"></div>
</div>
<script>window.P = {json.dumps(P, ensure_ascii=False)}; window.K = {json.dumps(kit, ensure_ascii=False)};
window.__timelines = window.__timelines || {{}};</script>
<script src="templates.js"></script>
</body></html>"""
    with open(os.path.join(dest, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(html)
    return dest


def render_clip(template: str, props: dict, kit: dict, width: int, height: int, fps: float,
                duration_sec: float, out_path: str, timeout: int = 600) -> str:
    work = tempfile.mkdtemp(prefix="amg_hf_")
    try:
        build_project(template, props, kit, width, height, duration_sec, work)
        env = rr._env()
        if os.environ.get("AMG_BROWSER_EXECUTABLE"):
            env.setdefault("HYPERFRAMES_BROWSER_PATH", os.environ["AMG_BROWSER_EXECUTABLE"])
        fps_arg = "30000/1001" if abs(fps - 29.97) < 0.01 else "24000/1001" if abs(fps - 23.976) < 0.01 \
            else "60000/1001" if abs(fps - 59.94) < 0.01 else str(int(round(fps)))
        r = subprocess.run([_bin(), "render", work, "--format", "mov", "--fps", fps_arg, "-o", out_path, "--quiet"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env)
        if r.returncode != 0 or not os.path.exists(out_path):
            raise RenderError((r.stderr or r.stdout)[-1500:])
        return out_path
    finally:
        shutil.rmtree(work, ignore_errors=True)


def render_still(template: str, props: dict, kit: dict, width: int, height: int, duration_sec: float,
                 at_sec: float, out_path: str, timeout: int = 180) -> str:
    """One transparent PNG frame at at_sec (for previews before the real render)."""
    import glob
    work = tempfile.mkdtemp(prefix="amg_hfs_")
    snap = os.path.join(work, "_snap")
    try:
        build_project(template, props, kit, width, height, duration_sec, work)
        env = rr._env()
        if os.environ.get("AMG_BROWSER_EXECUTABLE"):
            env.setdefault("HYPERFRAMES_BROWSER_PATH", os.environ["AMG_BROWSER_EXECUTABLE"])
        r = subprocess.run([_bin(), "snapshot", work, "--at", f"{max(0.0, at_sec):.3f}", "--no-end", "-o", snap],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env)
        pngs = sorted(glob.glob(os.path.join(snap, "**", "*.png"), recursive=True))
        if r.returncode != 0 or not pngs:
            raise RenderError((r.stderr or r.stdout)[-1500:] or "snapshot produced no image")
        shutil.copyfile(pngs[0], out_path)
        return out_path
    finally:
        shutil.rmtree(work, ignore_errors=True)
