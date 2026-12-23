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
TEMPLATES = ["Caption", "Headline", "Stack", "Kinetic", "List", "ImageCard", "Subtitles", "TitleCard", "Transition",
             "Scene", "Cut", "Styled", "Shot"]
SCRIPTS = {"Scene": "scene.js", "Cut": "cut.js", "Styled": "subs.js", "Shot": "shot.js"}  # built on motion.js; the rest live in templates.js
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


def _js(obj) -> str:
    """JSON that is safe inside a <script> tag."""
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/").replace("<!--", "<\\!--")


def _local_files(props: dict, dest: str) -> dict:
    """Copy the pictures a scene or a cut uses next to its page.
    Scene: images {"name": path} -> "img/name.ext" (also replaced in html/css/js as {{name}}).
    Cut: a, b = lists of frame files."""
    out = {}
    if props.get("images"):
        os.makedirs(os.path.join(dest, "img"), exist_ok=True)
        rel = {}
        for name, path in props["images"].items():
            rel[name] = f"img/{name}{os.path.splitext(path)[1].lower()}"
            shutil.copyfile(path, os.path.join(dest, rel[name]))
        for k in ("html", "css", "js"):
            text = props.get(k) or ""
            for name, r in rel.items():
                text = text.replace("{{" + name + "}}", r)
            out[k] = text
        out["images"] = rel
    for side in ("a", "b"):
        if isinstance(props.get(side), list):
            os.makedirs(os.path.join(dest, side), exist_ok=True)
            out[side] = []
            for i, path in enumerate(props[side]):
                r = f"{side}/{i:03d}{os.path.splitext(path)[1].lower()}"
                shutil.copyfile(path, os.path.join(dest, r))
                out[side].append(r)
    return out


def _shutter(template: str, props: dict) -> str:
    """Attributes that make the renderer blur whatever moves fast along its real path, like a camera shutter.
    props.blur: 0 = off, 1 = film look (default), 2 = strong. Cut and Shot draw their own, from real frames."""
    blur = props.get("blur")
    blur = 1.0 if blur is None else max(0.0, min(2.0, float(blur)))
    if template in ("Cut", "Shot") or props.get("lite") or not blur:
        return ""
    return f' data-motion-blur="on" data-motion-blur-shutter="{round(270 * blur)}"'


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
    libs = []
    if template in SCRIPTS:
        script = SCRIPTS[template]
        files = ["motion.js", "fx.js", script, "base.css"]
        for plug in ("CustomEase", "DrawSVGPlugin", "MorphSVGPlugin"):
            f = os.path.join(HF_DIR, f"{plug}.min.js")
            if os.path.exists(f) and (plug == "CustomEase" or plug in str(props.get("js") or "")):
                shutil.copyfile(f, os.path.join(dest, f"{plug}.min.js"))
                libs.append(f"{plug}.min.js")
        if props.get("three"):
            files.append("three.bundle.js")
            libs.append("three.bundle.js")
        libs += ["fx.js", "motion.js"]
        props = {**props, **_local_files(props, dest)}
    else:
        script = "templates.js"
        files = [script, "base.css"]
        if props.get("fx"):
            files.append("fx.js")
            libs.append("fx.js")
    for f in files:
        shutil.copyfile(os.path.join(HF_DIR, f), os.path.join(dest, f))
    gs = os.path.join(HF_DIR, "gsap.min.js")
    if not os.path.exists(gs):
        gs = os.path.join(HF_DIR, "node_modules", "gsap", "dist", "gsap.min.js")
    shutil.copyfile(gs, os.path.join(dest, "gsap.min.js"))
    fonts = _fonts_css(kit, dest)
    P = {k: v for k, v in props.items() if v is not None}
    P.update(template=template, width=width, height=height, duration=duration_sec)
    dur = f"{duration_sec:.3f}"
    # a custom scene has no business on the network: only its own files load
    csp = ('<meta http-equiv="Content-Security-Policy" content="img-src \'self\' data: blob:; media-src \'self\' data: blob:; '
           'font-src \'self\' data:; frame-src \'none\'; connect-src \'none\'; form-action \'none\'">\n') if template == "Scene" else ""
    html = f"""<!doctype html>
<html lang="en"><head><meta charset="UTF-8" />
<meta name="viewport" content="width={width}, height={height}" />
{csp}<script src="gsap.min.js"></script>
{"".join(f'<script src="{x}"></script>' for x in libs)}
<link rel="stylesheet" href="base.css" />
<style>{fonts}
html,body{{width:{width}px;height:{height}px}}</style>
</head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{dur}" data-width="{width}" data-height="{height}"{_shutter(template, props)}>
  <div id="stage" class="clip" data-start="0" data-duration="{dur}" data-track-index="0"></div>
</div>
<script>window.P = {_js(P)}; window.K = {_js(kit)};
window.__timelines = window.__timelines || {{}};</script>
<script src="{script}"></script>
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
        cmd = [_bin(), "render", work, "--format", "mov", "--fps", fps_arg, "-o", out_path, "--quiet"]
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env)
        if (r.returncode != 0 or not os.path.exists(out_path)) and _shutter(template, props):
            # a graphic without motion blur is better than none
            r = subprocess.run([*cmd, "--page-motion-blur", "off"], capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=timeout, env=env)
        if r.returncode != 0 or not os.path.exists(out_path):
            raise RenderError((r.stderr or r.stdout)[-1500:])
        return out_path
    finally:
        shutil.rmtree(work, ignore_errors=True)


def render_stills(template: str, props: dict, kit: dict, width: int, height: int, duration_sec: float,
                  times: list, timeout: int = 240) -> list:
    """Transparent PNG frames (PIL images) at the given seconds, in one go."""
    import glob
    from PIL import Image
    work = tempfile.mkdtemp(prefix="amg_hfs_")
    snap = os.path.join(work, "_snap")
    try:
        build_project(template, props, kit, width, height, duration_sec, work)
        env = rr._env()
        if os.environ.get("AMG_BROWSER_EXECUTABLE"):
            env.setdefault("HYPERFRAMES_BROWSER_PATH", os.environ["AMG_BROWSER_EXECUTABLE"])
        at = [f"{max(0.0, min(duration_sec - 0.01, t)):.3f}" for t in times]
        r = subprocess.run([_bin(), "snapshot", work, "--at", ",".join(at), "--no-end", "-o", snap],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env)
        out = r.stdout + r.stderr
        if "SCENE ERROR" in out:
            raise RenderError("The scene's script failed: " + out.split("SCENE ERROR:", 1)[1].strip().splitlines()[0][:400])
        pngs = [p for p in sorted(glob.glob(os.path.join(snap, "**", "*.png"), recursive=True)) if "sheet" not in os.path.basename(p)]
        if r.returncode != 0 or not pngs:
            raise RenderError(out[-1500:] or "snapshot produced no image")
        ims = []
        for p in pngs:
            with Image.open(p) as im:
                ims.append(im.convert("RGBA"))
        return ims
    finally:
        shutil.rmtree(work, ignore_errors=True)


def render_still(template: str, props: dict, kit: dict, width: int, height: int, duration_sec: float,
                 at_sec: float, out_path: str, timeout: int = 180) -> str:
    """One transparent PNG frame at at_sec (for previews before the real render)."""
    render_stills(template, props, kit, width, height, duration_sec, [at_sec], timeout)[0].save(out_path)
    return out_path
