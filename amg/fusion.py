"""Build Fusion node graphs as .setting text (Lua table syntax) keyed to audio.

Every effect returns a FusionGraph: the tools to paste into a timeline clip's
Fusion composition plus the name of its output tool. resolve_bridge pastes it
with comp:Paste(bmd.readfile(...)) and wires the output into MediaOut1.

Frames in keyframes are relative to the start of the clip (0 = first frame);
the bridge adds the comp's GlobalStart offset before pasting.
"""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field

_counter = itertools.count(1)


def new_prefix() -> str:
    import os
    import time
    return f"AMG{int(time.time()) % 100000}{os.getpid() % 100}{next(_counter)}_"


# ---------------------------------------------------------------- Lua writer
class Raw(str):
    """Verbatim Lua snippet."""


def lua(v, ind: int = 0) -> str:
    pad = "\t" * ind
    if isinstance(v, Raw):
        return str(v)
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        if isinstance(v, float):
            if math.isnan(v) or math.isinf(v):
                v = 0.0
            return repr(round(v, 5))
        return str(v)
    if isinstance(v, str):
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'
    if isinstance(v, (list, tuple)):
        return "{ " + ", ".join(lua(x, ind) for x in v) + " }"
    if isinstance(v, dict):
        items = []
        for k, x in v.items():
            key = f"[{k}]" if isinstance(k, (int, float)) else k
            items.append(f"{pad}\t{key} = {lua(x, ind + 1)},")
        return "{\n" + "\n".join(items) + f"\n{pad}}}"
    raise TypeError(type(v))


def inp_value(v):
    return Raw(f"Input {{ Value = {lua(v)}, }}")


def inp_src(op: str, source: str = "Output"):
    return Raw(f'Input {{ SourceOp = "{op}", Source = "{source}", }}')


@dataclass
class Tool:
    name: str
    type: str
    inputs: dict = field(default_factory=dict)
    pos: tuple = (0, 0)
    extra: str = ""  # extra raw fields (e.g. KeyFrames for splines)

    def text(self) -> str:
        lines = [f"\t\t{self.name} = {self.type} {{"]
        if self.inputs:
            lines.append("\t\t\tInputs = {")
            for k, v in self.inputs.items():
                vv = v if isinstance(v, Raw) else inp_value(v)
                lines.append(f"\t\t\t\t{k} = {vv},")
            lines.append("\t\t\t},")
        if self.extra:
            lines.append(self.extra)
        lines.append(f"\t\t\tViewInfo = OperatorInfo {{ Pos = {{ {self.pos[0]}, {self.pos[1]} }} }},")
        lines.append("\t\t},")
        return "\n".join(lines)


@dataclass
class FusionGraph:
    prefix: str
    tools: list = field(default_factory=list)
    output: str = ""            # tool whose Output feeds MediaOut1
    input_tool: str = ""        # tool whose `input_port` should get MediaIn1 (clip effects)
    input_port: str = "Input"
    description: str = ""

    def add(self, t: Tool) -> Tool:
        self.tools.append(t)
        return t

    def n(self, base: str) -> str:
        return self.prefix + base

    def spline(self, base: str, keys: list, linear: bool = True) -> str:
        """Add a BezierSpline with keys [(frame, value), ...]; returns its name."""
        name = self.n(base)
        rows = []
        for f, v in keys:
            flags = ", Flags = { Linear = true }" if linear else ""
            rows.append(f"\t\t\t\t[{int(f)}] = {{ {lua(float(v))}{flags} }},")
        extra = "\t\t\tSplineColor = { Red = 255, Green = 128, Blue = 0 },\n" \
                "\t\t\tKeyFrames = {\n" + "\n".join(rows) + "\n\t\t\t},"
        self.tools.append(Tool(name, "BezierSpline", extra=extra))
        return name

    def offset(self, frames: int) -> "FusionGraph":
        """Shift every keyframe by `frames` (comp GlobalStart)."""
        import re
        for t in self.tools:
            for k, v in list(t.inputs.items()):
                if isinstance(v, Raw) and "__OFF__" in v:
                    t.inputs[k] = Raw(v.replace("__OFF__", str(frames)))
        if not frames:
            return self
        for t in self.tools:
            if t.type == "BezierSpline":
                t.extra = re.sub(r"\[(-?\d+)\] = \{",
                                 lambda m: f"[{int(m.group(1)) + frames}] = {{", t.extra)
        return self

    def setting_text(self) -> str:
        body = "\n".join(t.text() for t in self.tools).replace("__OFF__", "0")
        return "{\n\tTools = ordered() {\n" + body + "\n\t},\n}\n"


# ------------------------------------------------------------ curve helpers
def decimate(values: list, start: int = 0, tol: float = 0.01, lo: float = 0.0, hi: float = 1.0):
    """Turn a per-frame curve into sparse (frame, mapped value) keys.

    Keeps local extrema and points where linear interpolation would be off by
    more than `tol` (in 0..1 units) -> far fewer keys, same look.
    """
    n = len(values)
    if n == 0:
        return []
    keys = [0]
    anchor = 0
    for i in range(1, n - 1):
        a, b, c = values[i - 1], values[i], values[i + 1]
        extremum = (b - a) * (c - b) < 0
        # max deviation of straight line anchor->i+1 at points in between
        dev = 0.0
        if not extremum:
            va, vc = values[anchor], values[i + 1]
            span = i + 1 - anchor
            for j in range(anchor + 1, i + 1):
                lin = va + (vc - va) * (j - anchor) / span
                dev = max(dev, abs(values[j] - lin))
        if extremum or dev > tol:
            keys.append(i)
            anchor = i
    if n > 1:
        keys.append(n - 1)
    return [(start + k, lo + (hi - lo) * values[k]) for k in keys]


def slice_curve(curve: list, fps: float, t0: float, t1: float):
    a = max(0, int(round(t0 * fps)))
    b = min(len(curve), int(round(t1 * fps)))
    return curve[a:b]


def shape_curve(vals: list, gamma: float = 1.0, gate: float = 0.0) -> list:
    out = []
    for v in vals:
        v = 0.0 if v < gate else (v - gate) / (1 - gate) if gate < 1 else 0.0
        out.append(v ** gamma)
    return out


def hex_rgb(color: str):
    c = color.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    return tuple(int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))


# ------------------------------------------------------------------ effects
# All graphic effects render over transparency (alpha), so they composite over
# the tracks below when placed on a higher video track.

def _bg(g: FusionGraph, base: str, color, alpha=1.0, pos=(0, 0), mask: str | None = None):
    r, gg, b = color
    ins = {"UseFrameFormatSettings": 1, "TopLeftRed": r, "TopLeftGreen": gg,
           "TopLeftBlue": b, "TopLeftAlpha": alpha}
    if mask:
        ins["EffectMask"] = inp_src(mask, "Mask")
    return g.add(Tool(g.n(base), "Background", ins, pos))


def _clear(g: FusionGraph, pos=(0, 1)) -> str:
    return _bg(g, "Clear", (0, 0, 0), 0.0, pos).name


def _fade_merge(g: FusionGraph, base: str, fg: str, blend_spline: str | None, pos) -> str:
    ins = {"Background": inp_src(base), "Foreground": inp_src(fg)}
    if blend_spline:
        ins["Blend"] = inp_src(blend_spline, "Value")
    return g.add(Tool(g.n(f"Mrg{len(g.tools)}"), "Merge", ins, pos)).name


def pulse_shape(curve: list, fps: float, t0: float, t1: float, color="#ffffff",
                shape="circle", size=0.25, intensity=0.6, center=(0.5, 0.5),
                glow=True, gamma=1.5) -> FusionGraph:
    """Shape that scales (and brightens) with an audio curve, e.g. bass."""
    g = FusionGraph(new_prefix(), description=f"pulse {shape}")
    vals = shape_curve(slice_curve(curve, fps, t0, t1), gamma)
    mask_type = "EllipseMask" if shape == "circle" else "RectangleMask"
    mask = g.add(Tool(g.n("Mask"), mask_type, {
        "Width": size, "Height": size * 16 / 9 if shape == "circle" else size,
        "SoftEdge": 0.02, "Center": Raw(f"Input {{ Value = {{ {center[0]}, {center[1]} }}, }}"),
        **({"CornerRadius": 0.2} if shape != "circle" else {}),
    }, (0, -2)))
    bg = _bg(g, "Shape", hex_rgb(color), 1.0, (0, 0), mask.name)
    sz = g.spline("XfSize", decimate(vals, 0, 0.015, 1.0, 1.0 + intensity))
    xf = g.add(Tool(g.n("Xf"), "Transform", {
        "Input": inp_src(bg.name), "Size": inp_src(sz, "Value"),
        "Center": Raw(f"Input {{ Value = {{ {center[0]}, {center[1]} }}, }}"),
        "Pivot": Raw(f"Input {{ Value = {{ {center[0]}, {center[1]} }}, }}"),
    }, (1, 0)))
    out = xf.name
    if glow:
        gl = g.add(Tool(g.n("Glow"), "SoftGlow", {
            "Input": inp_src(out),
            "Gain": inp_src(g.spline("GlowGain", decimate(vals, 0, 0.02, 0.5, 2.5)), "Value"),
            "XGlowSize": 20.0,
        }, (2, 0)))
        out = gl.name
    g.output = out
    return g


def beat_flash(beats: list, fps: float, t0: float, t1: float, color="#ffffff",
               strength=0.6, decay_frames=6, every=1) -> FusionGraph:
    """Full-frame flash on beats (use every=4 for downbeats only)."""
    g = FusionGraph(new_prefix(), description="beat flash")
    keys = [(0, 0.0)]
    for b in beats[::every]:
        if not (t0 <= b < t1):
            continue
        f = int(round((b - t0) * fps))
        if f > 0:
            keys.append((f - 1, 0.0))
        keys.append((f, strength))
        keys.append((f + decay_frames, 0.0))
    keys = _dedupe(keys)
    bg = _bg(g, "Flash", hex_rgb(color), 1.0)
    g.output = _fade_merge(g, _clear(g), bg.name, g.spline("Blend", keys), (1, 0))
    return g


def eq_bars(spectrum: list, fps: float, t0: float, t1: float, color="#ffffff",
            bars=16, height=0.35, y=0.08, width=0.8, gap=0.25, mirror=False) -> FusionGraph:
    """Spectrum EQ bars along the bottom of the frame."""
    g = FusionGraph(new_prefix(), description="eq bars")
    a = max(0, int(round(t0 * fps)))
    b = min(len(spectrum), int(round(t1 * fps)))
    frames = spectrum[a:b]
    nb = min(bars, len(frames[0]) if frames else bars)
    bw = width / nb
    prev = None
    for i in range(nb):
        col = [row[i] for row in frames] if frames else [0.0]
        cx = 0.5 - width / 2 + bw * (i + 0.5)
        hkey = g.spline(f"H{i}", decimate(col, 0, 0.03, 0.005, height))
        m = g.add(Tool(g.n(f"Bar{i}"), "RectangleMask", {
            "Width": bw * (1 - gap), "Height": inp_src(hkey, "Value"),
            "CornerRadius": 0.3, "SoftEdge": 0.0,
            "Center": Raw(f"Input {{ Value = {{ {cx:.4f}, {0.5 if mirror else y} }}, }}"),
            **({"EffectMask": inp_src(prev, "Mask")} if prev else {}),
        }, (i, -2)))
        prev = m.name
    bg = _bg(g, "Bars", hex_rgb(color), 1.0, (nb, 0), prev)
    g.output = bg.name
    return g


def text_pops(words: list, fps: float, t0: float, color="#ffffff", accent="#ffd400",
              font="Arial", style="Black", size=0.12, center=(0.5, 0.25),
              pop=0.35, accent_words: list | None = None) -> FusionGraph:
    """Each word pops in at its time (scale overshoot) and stays until its end.

    words: [{"text": str, "start": sec, "end": sec}], times relative to timeline.
    """
    g = FusionGraph(new_prefix(), description="text pops")
    accent_words = {w.lower() for w in (accent_words or [])}
    prev = _clear(g, (0, 1))
    for i, w in enumerate(words):
        s = int(round((w["start"] - t0) * fps))
        e = max(s + 2, int(round((w["end"] - t0) * fps)))
        txt_color = hex_rgb(accent if w["text"].strip(".,!?").lower() in accent_words else color)
        blend = g.spline(f"W{i}Blend", _dedupe([(0, 0.0), (max(0, s - 1), 0.0), (s, 1.0), (e, 1.0), (e + 1, 0.0)]))
        scale = g.spline(f"W{i}Size", _dedupe([(0, 0.0), (max(0, s - 1), 0.0), (s, size * 0.4),
                                                (s + 3, size * (1 + pop)), (s + 6, size)]), linear=False)
        t = g.add(Tool(g.n(f"W{i}"), "TextPlus", {
            "StyledText": w["text"], "Font": font, "Style": style,
            "Size": inp_src(scale, "Value"),
            "Center": Raw(f"Input {{ Value = {{ {center[0]}, {center[1]} }}, }}"),
            "Red1": txt_color[0], "Green1": txt_color[1], "Blue1": txt_color[2],
            "UseFrameFormatSettings": 1,
        }, (i, -1)))
        prev = _fade_merge(g, prev, t.name, blend, (i, 0))
    g.output = prev
    return g


def clip_zoom_shake(curve: list, beats: list, fps: float, t0: float, t1: float,
                    zoom=0.08, shake=0.01, shake_decay=5, gamma=1.5, seed=7) -> FusionGraph:
    """Applied INSIDE a video clip: zoom pumps with `curve`, camera shake on beats."""
    import random
    rnd = random.Random(seed)
    g = FusionGraph(new_prefix(), description="zoom + shake")
    vals = shape_curve(slice_curve(curve, fps, t0, t1), gamma)
    size = g.spline("Size", decimate(vals, 0, 0.015, 1.0, 1.0 + zoom))
    xs, ys = [(0, 0.5)], [(0, 0.5)]
    if shake > 0:
        for b in beats:
            if not (t0 <= b < t1):
                continue
            f = int(round((b - t0) * fps))
            for k in range(shake_decay):
                amp = shake * (1 - k / shake_decay)
                xs.append((f + k, 0.5 + rnd.uniform(-amp, amp)))
                ys.append((f + k, 0.5 + rnd.uniform(-amp, amp)))
            xs.append((f + shake_decay, 0.5))
            ys.append((f + shake_decay, 0.5))
    path = g.n("Path")
    sx = g.spline("PathX", _dedupe(xs))
    sy = g.spline("PathY", _dedupe(ys))
    g.add(Tool(path, "XYPath", {"X": inp_src(sx, "Value"), "Y": inp_src(sy, "Value")}))
    xf = g.add(Tool(g.n("Xf"), "Transform", {
        "Size": inp_src(size, "Value"), "Center": inp_src(path, "Value"),
        "Edges": 3,  # mirror edges so no black borders
    }, (1, 0)))
    g.output = xf.name
    g.input_tool = xf.name
    return g


def image_anim(duration_frames: int, kind="pop", strength=1.0) -> FusionGraph:
    """Animation for a placed image/clip: pop | kenburns | slide_up | fade."""
    g = FusionGraph(new_prefix(), description=f"image {kind}")
    d = max(2, duration_frames)
    ins = {}
    if kind == "pop":
        ins["Size"] = inp_src(g.spline("Size", [(0, 0.0), (5, 1.0 + 0.12 * strength), (9, 1.0),
                                                (d - 6, 1.0), (d - 1, 0.0)], linear=False), "Value")
    elif kind == "kenburns":
        ins["Size"] = inp_src(g.spline("Size", [(0, 1.0), (d - 1, 1.0 + 0.15 * strength)], linear=False), "Value")
    elif kind == "slide_up":
        p = g.n("Path")
        sy = g.spline("PathY", [(0, -0.6), (8, 0.53), (11, 0.5), (d - 8, 0.5), (d - 1, 1.6)], linear=False)
        g.add(Tool(p, "XYPath", {"X": 0.5, "Y": inp_src(sy, "Value")}))
        ins["Center"] = inp_src(p, "Value")
    xf = g.add(Tool(g.n("Xf"), "Transform", ins, (1, 0)))
    blend = g.spline("Blend", [(0, 0.0), (4, 1.0), (d - 5, 1.0), (d - 1, 0.0)])
    g.output = _fade_merge(g, _clear(g, (1, 1)), xf.name, blend, (2, 0))
    g.input_tool = xf.name
    return g


def _dedupe(keys):
    out = {}
    for f, v in sorted(keys, key=lambda k: k[0]):
        out[int(f)] = v
    return sorted(out.items())


EFFECTS = {
    "pulse_shape": "Shape (circle/square) that pulses with a band. Graphic on its own track.",
    "beat_flash": "Full-frame flash on beats/downbeats. Graphic on its own track.",
    "eq_bars": "Spectrum bars. Graphic on its own track.",
    "text_pops": "Words popping in at their times. Graphic on its own track.",
    "clip_zoom_shake": "Zoom pump + camera shake applied inside an existing video clip.",
}
