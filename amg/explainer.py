"""Explainer / expert-video graphics driven by a brand kit.

Templates (all return fusion.FusionGraph):
  caption_pill   text in a capsule, highlighted words in accent color
  list_items     items (pills or cards) appearing one by one, leaving together
  big_word       huge display-font hook word with blur-in and slow zoom
  lower_third    name + role
  counter        number that counts up, with label
  focus_brackets corner brackets around a region (face, detail)
  speaker_card   (clip) speaker shrinks into a rounded card over the brand background
  punch_in       (clip) smooth zoom to a point for emphasis
  focus_blur     (clip) blur + darken the footage while graphics are on top

Keyframes are relative to the start of the clip they live in. Times passed in
are timeline seconds; `t_clip` is the clip start in timeline seconds.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from . import fusion as fx
from .brand import MEASURE
from .fusion import FusionGraph, Raw, Tool, inp_src, lua


# ------------------------------------------------------------------ helpers
@dataclass
class Frame:
    w: int
    h: int
    fps: float
    t_clip: float = 0.0   # timeline seconds of clip frame 0

    def f(self, t: float) -> int:
        return int(round((t - self.t_clip) * self.fps))


def ease_out_cubic(p):
    return 1 - (1 - p) ** 3


def ease_out_expo(p):
    return 1.0 if p >= 1 else 1 - 2 ** (-10 * p)


def spring(p):
    return 1 - math.exp(-5.5 * p) * math.cos(9.5 * p) if p < 1 else 1.0


def ease_in_cubic(p):
    return p ** 3


def sample(f0: int, n: int, fn, a: float, b: float) -> list:
    n = max(1, n)
    return [(f0 + i, a + (b - a) * fn(i / n)) for i in range(n + 1)]


def pt(x, y):
    return Raw(f"Input {{ Value = {{ {x:.5f}, {y:.5f} }}, }}")


def rgb(hexcolor: str):
    return fx.hex_rgb(hexcolor)


def text_case(s: str, case: str) -> str:
    return s.upper() if case == "upper" else s.lower() if case == "lower" else s


def _bg_solid(g: FusionGraph, base: str, color: str, alpha: float = 1.0, mask: str | None = None, pos=(0, 0)):
    r, gg, b = rgb(color)
    ins = {"UseFrameFormatSettings": 1, "TopLeftRed": r * alpha, "TopLeftGreen": gg * alpha,
           "TopLeftBlue": b * alpha, "TopLeftAlpha": alpha}
    if mask:
        ins["EffectMask"] = inp_src(mask, "Mask")
    return g.add(Tool(g.n(f"{base}{len(g.tools)}"), "Background", ins, pos)).name


def _rect(g: FusionGraph, base: str, fr: Frame, cx_px, cy_px, w_px, h_px, radius=0.0, soft=0.0,
          keyed: dict | None = None, pos=(0, -1)):
    """Rounded rectangle mask in pixel coordinates (y from bottom)."""
    ins = {"Width": w_px / fr.w, "Height": h_px / fr.w, "CornerRadius": radius,
           "SoftEdge": soft, "Center": pt(cx_px / fr.w, cy_px / fr.h)}
    ins.update(keyed or {})
    return g.add(Tool(g.n(f"{base}{len(g.tools)}"), "RectangleMask", ins, pos)).name


def _merge(g: FusionGraph, bg: str, fg: str, pos, blend_spline: str | None = None) -> str:
    ins = {"Background": inp_src(bg), "Foreground": inp_src(fg)}
    if blend_spline:
        ins["Blend"] = inp_src(blend_spline, "Value")
    return g.add(Tool(g.n(f"Mrg{len(g.tools)}"), "Merge", ins, pos)).name


def _clear(g: FusionGraph) -> str:
    return _bg_solid(g, f"Clear{len(g.tools)}", "#000000", 0.0, pos=(0, 2))


def _text(g: FusionGraph, base: str, fr: Frame, kit: dict, text: str, cx_px, cy_px, em_px,
          color: str, font: dict, pos=(0, -2), justify_left=False, extra: dict | None = None) -> str:
    k = kit["calibration"]["em_per_size"]
    r, gg, b = rgb(color)
    ins = {"StyledText": text, "Font": font["family"], "Style": font["style"],
           "Size": em_px / (fr.w * k), "Center": pt(cx_px / fr.w, cy_px / fr.h),
           "Red1": r, "Green1": gg, "Blue1": b, "UseFrameFormatSettings": 1,
           "CharacterSpacing": kit["text"].get("tracking", 1.0)}
    if justify_left:
        ins["HorizontalJustificationNew"] = 0
        ins["HorizontalLeftCenterRight"] = -1
    ins.update(extra or {})
    return g.add(Tool(g.n(f"{base}{len(g.tools)}"), "TextPlus", ins, pos)).name


def animate(g: FusionGraph, src: str, fr: Frame, kit: dict, t_in: float, t_out: float,
            pivot_px=(0.0, 0.0), motion_in: str | None = None, motion_out: str | None = None,
            slide_from: str = "up", pos=(5, 0), float_px: float = 0.0) -> str:
    """Wrap `src` in in/out animation; returns output tool name."""
    m = kit["motion"]
    mi = motion_in or m["in"]
    mo = motion_out or m["out"]
    n_in, n_out = int(m["in_frames"]), int(m["out_frames"])
    a, b = fr.f(t_in), fr.f(t_out)
    b = max(b, a + n_in + 2)
    px, py = pivot_px[0] / fr.w, pivot_px[1] / fr.h

    size = [(0, 1.0)]
    dx = [(0, 0.5)]
    dy = [(0, 0.5)]
    blend = [(0, 0.0), (max(0, a - 1), 0.0)]
    if mi == "spring":
        size += sample(a, n_in, spring, 0.55, 1.0)
        blend += sample(a, 3, lambda p: p, 0.0, 1.0)
    elif mi == "smooth":
        size += sample(a, n_in, ease_out_expo, 0.88, 1.0)
        blend += sample(a, n_in, ease_out_cubic, 0.0, 1.0)
    elif mi in ("slide_up", "slide"):
        off = {"up": (0, -0.05), "down": (0, 0.05), "left": (-0.12, 0), "right": (0.12, 0)}[slide_from]
        dx += sample(a, n_in, ease_out_expo, 0.5 + off[0], 0.5)
        dy += sample(a, n_in, ease_out_expo, 0.5 + off[1], 0.5)
        blend += sample(a, max(2, n_in // 2), lambda p: p, 0.0, 1.0)
    else:  # fade
        blend += sample(a, n_in, ease_out_cubic, 0.0, 1.0)
    o0 = b - n_out
    blend += [(o0, 1.0)] + sample(o0, n_out, lambda p: p, 1.0, 0.0)[1:]
    if float_px:  # gentle idle hover between the in and out animations
        amp = float_px / fr.h
        period = 2.4 * fr.fps
        f0 = a + n_in
        for f in range(f0, o0, max(2, int(fr.fps / 6))):
            dy.append((f, 0.5 + amp * math.sin(2 * math.pi * (f - f0) / period)))
        dy.append((o0, dy[-1][1]))
    if mo == "slide_down":
        dy += [(o0, 0.5)] + sample(o0, n_out, ease_in_cubic, 0.5, 0.45)[1:]
    elif mo == "shrink":
        size += [(o0, 1.0)] + sample(o0, n_out, ease_in_cubic, 1.0, 0.8)[1:]

    ins = {"Input": inp_src(src), "Pivot": pt(px, py),
           "Size": inp_src(g.spline(f"AnSize{len(g.tools)}", fx._dedupe(size)), "Value")}
    if len(dx) > 1 or len(dy) > 1:
        path = g.n(f"AnPath{len(g.tools)}")
        sx = g.spline(f"AnX{len(g.tools)}", fx._dedupe(dx))
        sy = g.spline(f"AnY{len(g.tools)}", fx._dedupe(dy))
        g.add(Tool(path, "XYPath", {"X": inp_src(sx, "Value"), "Y": inp_src(sy, "Value")}))
        ins["Center"] = inp_src(path, "Value")
    xf = g.add(Tool(g.n(f"An{len(g.tools)}"), "Transform", ins, pos)).name
    return _merge(g, _clear(g), xf, (pos[0] + 1, pos[1]), g.spline(f"AnBlend{len(g.tools)}", fx._dedupe(blend)))


# -------------------------------------------------------------- text layout
def layout_lines(words: list, max_w_em: float, font: dict) -> list:
    """Greedy wrap of [(word, color)] into lines; widths in em."""
    lines, cur = [], []
    for w in words:
        trial = " ".join(x for x, _ in cur + [w])
        if cur and MEASURE.width_em(trial, font["family"], font["style"]) > max_w_em:
            lines.append(cur)
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(cur)
    return lines


def _runs(line: list) -> list:
    """Merge neighbouring words with the same color into runs."""
    runs = []
    for word, color in line:
        if runs and runs[-1][1] == color:
            runs[-1][0] += " " + word
        else:
            runs.append([word, color])
    return runs


def text_block(g: FusionGraph, fr: Frame, kit: dict, text: str, cx_px, cy_px, em_px,
               font: dict, color: str, highlight: list | None = None, accent: str | None = None,
               max_w_px: float | None = None, line_gap=1.15, pos_x=0):
    """Lay out (possibly multi-line, multi-color) text centered at cx,cy.
    Returns (output tool, block width px, block height px)."""
    text = text_case(text, kit["text"]["case"])
    hl = {h.lower().strip(".,!?:;«»\"") for h in (highlight or [])}
    accent = accent or kit["colors"]["accent"]
    words = [(w, accent if w.lower().strip(".,!?:;«»\"") in hl else color) for w in text.split()]
    max_w_px = max_w_px or fr.w * (1 - 2 * kit["layout"]["safe_x"])
    lines = layout_lines(words, max_w_px / em_px, font)
    space = MEASURE.width_em(" ", font["family"], font["style"]) * em_px
    lh = em_px * line_gap
    block_h = lh * len(lines)
    widths = []
    out = _clear(g)
    for li, line in enumerate(lines):
        runs = _runs(line)
        rw = [MEASURE.width_em(r[0], font["family"], font["style"]) * em_px for r in runs]
        lw = sum(rw) + space * (len(runs) - 1)
        widths.append(lw)
        y = cy_px + block_h / 2 - lh * (li + 0.5)
        x = cx_px - lw / 2
        for ri, (run, col) in enumerate(runs):
            t = _text(g, f"T{li}_{ri}", fr, kit, run, x + rw[ri] / 2, y, em_px, col, font,
                      pos=(pos_x + ri, -3 - li))
            out = _merge(g, out, t, (pos_x + ri, -2 - li))
            x += rw[ri] + space
    return out, (max(widths) if widths else 0), block_h


def _pill_under(g, fr, kit, content: str, cx, cy, w, h, fill: str, opacity: float, radius_px=None, pos_x=0,
                border_px: float | None = None, border_color: str | None = None, border_opacity: float = 1.0):
    """Rounded panel (with optional border + shadow) under `content`."""
    sh = dict(kit["shape"])
    if border_px is not None:
        sh["border_px"] = border_px
    if border_color:
        sh["border_color"] = border_color
    rad = 1.0 if radius_px is None else min(1.0, 2 * radius_px / max(1, min(w, h)))
    base = _clear(g)
    if sh.get("shadow", 0) > 0:
        m = _rect(g, "ShM", fr, cx, cy - h * 0.12, w * 1.02, h * 1.05, rad, soft=0.02)
        s = _bg_solid(g, "Sh", "#000000", sh["shadow"], m, (pos_x, 3))
        base = _merge(g, base, s, (pos_x + 1, 3))
    bpx = sh.get("border_px", 0)
    if bpx:
        outer = _rect(g, "BdM", fr, cx, cy, w + 2 * bpx, h + 2 * bpx, rad)
        # ring = outer minus inner, so a translucent fill doesn't show the border through it
        ring = _rect(g, "BdIn", fr, cx, cy, w, h, rad, keyed={
            "EffectMask": inp_src(outer, "Mask"), "PaintMode": Raw('Input { Value = FuID { "Subtract" }, }')})
        base = _merge(g, base, _bg_solid(g, "Bd", sh["border_color"], border_opacity, ring, (pos_x, 4)), (pos_x + 2, 3))
    m = _rect(g, "PillM", fr, cx, cy, w, h, rad)
    base = _merge(g, base, _bg_solid(g, "Pill", fill, opacity, m, (pos_x, 5)), (pos_x + 3, 3))
    return _merge(g, base, content, (pos_x + 4, 3))


# ---------------------------------------------------------------- templates
def caption_pill(fr: Frame, kit: dict, text: str, t_in: float, t_out: float,
                 highlight: list | None = None, y: float | None = None, x: float = 0.5,
                 style: str = "pill", fill: str | None = None, text_color: str | None = None,
                 size_px: float | None = None, motion_in: str | None = None, float_px: float = 0.0) -> FusionGraph:
    """style: pill (surface capsule) | accent (accent capsule) | glass (frosted translucent card with a
    thin light border) | plain (text + shadow)."""
    g = FusionGraph(fx.new_prefix(), description="caption pill")
    c = kit["colors"]
    em = (size_px or kit["text"]["size_px"]) * fr.w / 1080
    cx, cy = x * fr.w, (kit["layout"]["caption_y"] if y is None else y) * fr.h
    font = kit["fonts"]["sans"]
    tcol = text_color or (c["text_dark"] if style == "accent" else c["text"])
    sh = kit["shape"]
    padx, pady = sh["pad_x_px"] * fr.w / 1080, sh["pad_y_px"] * fr.w / 1080
    content, w, h = text_block(g, fr, kit, text, cx, cy, em, font, tcol, highlight,
                               max_w_px=fr.w * (1 - 2 * kit["layout"]["safe_x"]) - 2 * padx)
    if style == "plain":
        out = g.add(Tool(g.n("Shadow"), "DropShadow", {"Input": inp_src(content), "Softness": 6.0},
                         (8, 0))).name
    elif style == "glass":
        out = _pill_under(g, fr, kit, content, cx, cy, w + 2 * padx, h + 2 * pady, fill or "#FFFFFF", 0.14,
                          sh["card_radius_px"] * fr.w / 1080, border_px=2 * fr.w / 1080,
                          border_color="#FFFFFF", border_opacity=0.28)
    else:
        f = fill or (c["accent"] if style == "accent" else c["surface"])
        op = 1.0 if style == "accent" else c["surface_opacity"]
        radius = None if sh["pill_radius"] >= 1 or h > em * 1.6 else sh["card_radius_px"] * fr.w / 1080
        if h > em * 1.6:  # multi-line -> card corners instead of capsule
            radius = sh["card_radius_px"] * fr.w / 1080
        out = _pill_under(g, fr, kit, content, cx, cy, w + 2 * padx, h + 2 * pady, f, op, radius)
    g.output = animate(g, out, fr, kit, t_in, t_out, (cx, cy), motion_in, float_px=float_px)
    return g


def headline(fr: Frame, kit: dict, lead: str, keyword: str, t_in: float, t_out: float, y: float = 0.78,
             keyword_at: float | None = None, lead_size_px: float | None = None, key_scale: float = 2.2,
             lead_color: str | None = None, key_color: str | None = None, key_font: str = "display") -> FusionGraph:
    """Kinetic two-tier headline: small lead line ("Nobody cares what you"), then a huge keyword
    ("sell") in the display font and accent color snapping in under it."""
    g = FusionGraph(fx.new_prefix(), description="headline")
    c = kit["colors"]
    s = fr.w / 1080
    em1 = (lead_size_px or kit["text"]["size_px"] * 0.8) * s
    f1 = kit["fonts"]["sans"]
    f2 = kit["fonts"][key_font] if key_font in kit["fonts"] else kit["fonts"]["display"]
    em2 = em1 * key_scale
    kw = text_case(keyword, kit["text"]["case"])
    w2 = MEASURE.width_em(kw, f2["family"], f2["style"]) * em2
    em2 = min(em2, fr.w * 0.9 / max(w2 / em2, 0.1))
    cx = fr.w / 2
    cy1 = y * fr.h + em2 * 0.62
    cy2 = y * fr.h - em1 * 0.35
    br, bgc, bb = rgb(c["background"])
    light_bg = 0.299 * br + 0.587 * bgc + 0.114 * bb > 0.55
    lead_col = lead_color or (c["text_dark"] if light_bg else c["text"])
    t1, _, _ = text_block(g, fr, kit, lead, cx, cy1, em1, f1, lead_col)
    t2 = _text(g, "Key", fr, kit, kw, cx, cy2, em2, key_color or c["accent"], f2, pos=(5, -2))
    a1 = animate(g, t1, fr, kit, t_in, t_out, (cx, cy1), "slide", slide_from="up", pos=(10, 0))
    k_at = t_in + 0.35 if keyword_at is None else keyword_at
    a2 = animate(g, t2, fr, kit, k_at, t_out, (cx, cy2), "spring", pos=(10, 2))
    g.output = _merge(g, a1, a2, (14, 1))
    return g


def list_items(fr: Frame, kit: dict, items: list, t_out: float, x: float = 0.5, y_top: float = 0.7,
               gap_px: float = 22, colored: bool = True, direction: str = "right",
               size_px: float | None = None) -> FusionGraph:
    """items: [{"text", "start"}] -> stacked pills appearing one by one (slide from `direction`)."""
    g = FusionGraph(fx.new_prefix(), description="list items")
    c, sh = kit["colors"], kit["shape"]
    em = (size_px or kit["text"]["size_px"]) * fr.w / 1080
    padx, pady = sh["pad_x_px"] * fr.w / 1080, sh["pad_y_px"] * fr.w / 1080
    font = kit["fonts"]["sans"]
    out = _clear(g)
    cy = y_top * fr.h
    for i, it in enumerate(items):
        fill = c["palette"][i % len(c["palette"])] if colored else c["surface"]
        cx = x * fr.w
        content, w, h = text_block(g, fr, kit, it["text"], cx, cy, em, font, c["text"], it.get("highlight"),
                                   pos_x=i * 10)
        pill = _pill_under(g, fr, kit, content, cx, cy, w + 2 * padx, h + 2 * pady, fill,
                           1.0 if colored else c["surface_opacity"], pos_x=i * 10)
        an = animate(g, pill, fr, kit, it["start"], t_out, (cx, cy), "slide", slide_from=direction,
                     pos=(i * 10 + 6, 1))
        out = _merge(g, out, an, (i * 10 + 8, 2))
        cy -= h + 2 * pady + gap_px * fr.w / 1080
    g.output = out
    return g


def big_word(fr: Frame, kit: dict, text: str, t_in: float, t_out: float, y: float = 0.72,
             color: str | None = None, size_px: float | None = None, glow: bool = True) -> FusionGraph:
    """Huge display-font word (hook). Blur-in, slow zoom, fade out."""
    g = FusionGraph(fx.new_prefix(), description="big word")
    em = (size_px or kit["text"]["big_size_px"]) * fr.w / 1080
    font = kit["fonts"]["display"]
    w_em = MEASURE.width_em(text, font["family"], font["style"])
    em = min(em, fr.w * 0.92 / max(w_em, 0.1))      # fit width
    cx, cy = fr.w / 2, y * fr.h
    t = _text(g, "Word", fr, kit, text, cx, cy, em, color or kit["colors"]["accent"], font)
    a, b = fr.f(t_in), fr.f(t_out)
    blur = g.add(Tool(g.n("Blur"), "Blur", {
        "Input": inp_src(t),
        "XBlurSize": inp_src(g.spline("BlurSz", [(0, 25.0)] + sample(a, 12, ease_out_cubic, 25.0, 0.0)[0:]), "Value"),
    }, (1, 0))).name
    out = blur
    if glow:
        out = g.add(Tool(g.n("Glow"), "SoftGlow", {"Input": inp_src(out), "Gain": 0.6, "XGlowSize": 30.0},
                         (2, 0))).name
    zoom = g.spline("Zoom", [(0, 1.0), (a, 1.0), (b, 1.06)])
    xf = g.add(Tool(g.n("Zm"), "Transform", {"Input": inp_src(out), "Size": inp_src(zoom, "Value"),
                                             "Pivot": pt(0.5, y)}, (3, 0))).name
    g.output = animate(g, xf, fr, kit, t_in, t_out, (cx, cy), "fade")
    return g


def lower_third(fr: Frame, kit: dict, name: str, role: str, t_in: float, t_out: float,
                y: float = 0.2, x_left: float | None = None) -> FusionGraph:
    g = FusionGraph(fx.new_prefix(), description="lower third")
    c, sh = kit["colors"], kit["shape"]
    s = fr.w / 1080
    em1, em2 = kit["text"]["size_px"] * s, kit["text"]["size_px"] * 0.62 * s
    padx, pady = sh["pad_x_px"] * s, sh["pad_y_px"] * s
    xl = (kit["layout"]["safe_x"] if x_left is None else x_left) * fr.w
    f1, f2 = kit["fonts"]["sans"], kit["fonts"]["sans_regular"]
    w1 = MEASURE.width_em(name, f1["family"], f1["style"]) * em1
    w2 = MEASURE.width_em(role, f2["family"], f2["style"]) * em2
    cy1 = y * fr.h
    cy2 = cy1 - (em1 + 2 * pady) / 2 - (em2 + 2 * pady * 0.7) / 2 - 8 * s
    t1 = _text(g, "Name", fr, kit, name, xl + padx + w1 / 2, cy1, em1, c["text"], f1)
    p1 = _pill_under(g, fr, kit, t1, xl + padx + w1 / 2, cy1, w1 + 2 * padx, em1 + 2 * pady,
                     c["surface"], c["surface_opacity"])
    t2 = _text(g, "Role", fr, kit, role, xl + padx + w2 / 2, cy2, em2, c["text_dark"], f2, pos=(10, -2))
    p2 = _pill_under(g, fr, kit, t2, xl + padx + w2 / 2, cy2, w2 + 2 * padx, em2 + 1.4 * pady,
                     c["accent"], 1.0, pos_x=10)
    a1 = animate(g, p1, fr, kit, t_in, t_out, (xl, cy1), "slide", slide_from="left", pos=(20, 0))
    a2 = animate(g, p2, fr, kit, t_in + kit["motion"]["stagger_sec"], t_out, (xl, cy2), "slide",
                 slide_from="left", pos=(20, 2))
    g.output = _merge(g, a1, a2, (25, 1))
    return g


def counter(fr: Frame, kit: dict, value: float, t_in: float, t_out: float, label: str = "",
            prefix: str = "", suffix: str = "", decimals: int = 0, count_sec: float = 1.2,
            y: float = 0.62, color: str | None = None, size_px: float | None = None) -> FusionGraph:
    g = FusionGraph(fx.new_prefix(), description="counter")
    c = kit["colors"]
    s = fr.w / 1080
    em = (size_px or kit["text"]["big_size_px"] * 0.7) * s
    font = kit["fonts"]["sans"]
    cx, cy = fr.w / 2, y * fr.h
    a = fr.f(t_in)
    n = max(1, int(count_sec * fr.fps))
    fmt = f"%.{int(decimals)}f"
    pre, suf = prefix.replace('"', ""), suffix.replace('"', "")
    expr = (f':local p = math.min(1, math.max(0, (time - (__OFF__ + {a})) / {n})); '
            f'p = 1 - (1 - p) ^ 3; '
            f'local s = string.format("{fmt}", {float(value)} * p); '
            f's = s:reverse():gsub("(%d%d%d)", "%1 "):reverse():gsub("^ ", ""):gsub("^%- ", "-"); '
            f'return Text("{pre}" .. s .. "{suf}")')
    t = _text(g, "Num", fr, kit, "0", cx, cy, em, color or c["accent"], font,
              extra={"StyledText": Raw(f"Input {{ Expression = {lua(expr)}, }}")})
    out = t
    if label:
        lbl, _, _ = text_block(g, fr, kit, label, cx, cy - em * 0.85, kit["text"]["size_px"] * s,
                               kit["fonts"]["sans_regular"], c["text"], pos_x=5)
        out = _merge(g, out, lbl, (6, 0))
    g.output = animate(g, out, fr, kit, t_in, t_out, (cx, cy), "smooth")
    return g


def focus_brackets(fr: Frame, kit: dict, t_in: float, t_out: float, x: float = 0.5, y: float = 0.6,
                   w: float = 0.45, h: float = 0.3, color: str = "#FFFFFF",
                   thick_px: float = 8, arm: float = 0.22) -> FusionGraph:
    """Camera-focus corner brackets around (x, y, w, h) given in frame fractions."""
    g = FusionGraph(fx.new_prefix(), description="focus brackets")
    W, H = fr.w, fr.h
    cx, cy, bw, bh = x * W, y * H, w * W, h * H
    t = thick_px * W / 1080
    la, lb = bw * arm, bh * arm
    prev = None
    i = 0
    for sx in (-1, 1):
        for sy in (-1, 1):
            ex, ey = cx + sx * bw / 2, cy + sy * bh / 2
            for (mx, my, mw, mh) in ((ex - sx * la / 2, ey - sy * t / 2, la, t),
                                     (ex - sx * t / 2, ey - sy * lb / 2, t, lb)):
                m = _rect(g, f"Br{i}", fr, mx, my, mw, mh, 0.5,
                          keyed={"EffectMask": inp_src(prev, "Mask")} if prev else None, pos=(i, -1))
                prev = m
                i += 1
    out = _bg_solid(g, "Brk", color, 1.0, prev, (i, 0))
    g.output = animate(g, out, fr, kit, t_in, t_out, (cx, cy), "spring", "shrink")
    return g


# ------------------------------------------------------------ clip effects
def _brand_background(g: FusionGraph, fr: Frame, kit: dict, grid_px: float = 54) -> str:
    c = kit["colors"]
    base = _bg_solid(g, "Paper", c["background"], 1.0, pos=(0, 4))
    if not grid_px:
        return base
    s = fr.w / 1080
    gp, lt = grid_px * s, max(1.0, 2 * s)
    vline = _bg_solid(g, "GridV", c["grid"], 1.0, _rect(g, "GridVM", fr, 0, fr.h / 2, lt, fr.h * 2, pos=(1, 5)), (1, 4))
    hline = _bg_solid(g, "GridH", c["grid"], 1.0, _rect(g, "GridHM", fr, fr.w / 2, 0, fr.w * 2, lt, pos=(2, 5)), (2, 4))
    nv, nh = int(fr.w / gp) + 2, int(fr.h / gp) + 2
    dv = g.add(Tool(g.n("GridVD"), "Duplicate", {"Input": inp_src(vline), "Copies": nv,
                                                 "Center": pt(0.5 + gp / fr.w, 0.5)}, (1, 3))).name
    dh = g.add(Tool(g.n("GridHD"), "Duplicate", {"Input": inp_src(hline), "Copies": nh,
                                                 "Center": pt(0.5, 0.5 + gp / fr.h)}, (2, 3))).name
    return _merge(g, _merge(g, base, dv, (1, 2)), dh, (2, 2))


def speaker_card(fr: Frame, kit: dict, t_clip_end: float, scale: float | None = None,
                 x: float | None = None, y: float | None = None, radius_px: float | None = None,
                 t_in: float | None = None, t_out: float | None = None, grid: bool = True) -> FusionGraph:
    """Shrink the clip into a rounded card over the brand background.
    t_in/t_out (timeline sec) animate from/to full frame; None = card for the whole clip."""
    g = FusionGraph(fx.new_prefix(), description="speaker card")
    sc = kit["layout"]["speaker_card"]
    scale = sc["scale"] if scale is None else scale
    x = sc["x"] if x is None else x
    y = sc["y"] if y is None else y
    rad = (sc["radius_px"] if radius_px is None else radius_px) * fr.w / 1080
    W, H = fr.w, fr.h
    end = fr.f(t_clip_end)

    def keyed(full, card):
        n = 14
        keys = [(0, card if t_in is None else full)]
        if t_in is not None:
            a = fr.f(t_in)
            keys += [(a, full)] + sample(a, n, ease_out_expo, full, card)[1:]
        if t_out is not None:
            b = fr.f(t_out)
            keys += [(b - n, card)] + sample(b - n, n, ease_out_expo, card, full)[1:]
        keys.append((end, keys[-1][1]))
        return fx._dedupe(keys)

    size = g.spline("Size", keyed(1.0, scale))
    px = g.spline("PX", keyed(0.5, x))
    py = g.spline("PY", keyed(0.5, y))
    path = g.n("Path")
    g.add(Tool(path, "XYPath", {"X": inp_src(px, "Value"), "Y": inp_src(py, "Value")}))
    xf = g.add(Tool(g.n("Card"), "Transform", {"Size": inp_src(size, "Value"),
                                               "Center": inp_src(path, "Value")}, (5, 0))).name
    # mask follows the card: same keys, in mask units (width-relative)
    mw = g.spline("MW", [(f, v) for f, v in keyed(1.0, scale)])
    mh = g.spline("MH", [(f, v * H / W) for f, v in keyed(1.0, scale)])
    def radius(v):
        if v >= 1 or scale >= 1:
            return 0.0
        return min(1.0, 2 * rad / (min(W, H) * v)) * min(1.0, (1 - v) / (1 - scale))
    rr = g.spline("MR", [(f, radius(v)) for f, v in keyed(1.0, scale)])
    mpath = g.n("MPath")
    g.add(Tool(mpath, "XYPath", {"X": inp_src(px, "Value"), "Y": inp_src(py, "Value")}))
    mask = g.add(Tool(g.n("CardM"), "RectangleMask", {
        "Width": inp_src(mw, "Value"), "Height": inp_src(mh, "Value"), "CornerRadius": inp_src(rr, "Value"),
        "Center": inp_src(mpath, "Value")}, (6, -1))).name
    bg = _brand_background(g, fr, kit, 54 if grid else 0)
    if kit["shape"].get("shadow", 0) > 0:
        shm = g.add(Tool(g.n("CardShM"), "RectangleMask", {
            "Width": inp_src(mw, "Value"), "Height": inp_src(mh, "Value"), "CornerRadius": inp_src(rr, "Value"),
            "SoftEdge": 0.03, "Center": inp_src(mpath, "Value")}, (7, -1))).name
        shadow = _bg_solid(g, "CardSh", "#000000", kit["shape"]["shadow"], shm, (7, 3))
        shx = g.add(Tool(g.n("CardShX"), "Transform", {"Input": inp_src(shadow), "Center": pt(0.5, 0.49)}, (7, 2))).name
        bg = _merge(g, bg, shx, (7, 1))
    out = g.add(Tool(g.n("CardMrg"), "Merge", {"Background": inp_src(bg), "Foreground": inp_src(xf),
                                               "EffectMask": inp_src(mask, "Mask")}, (8, 0))).name
    # outside the mask Merge passes Background (brand bg) -> exactly the card look
    g.output = out
    g.input_tool = xf
    return g


def punch_in(fr: Frame, t_in: float, t_out: float, zoom: float = 1.18, x: float = 0.5, y: float = 0.62,
             ramp_frames: int = 10, t_clip_end: float | None = None) -> FusionGraph:
    """Smooth zoom towards (x, y) between t_in and t_out (timeline sec)."""
    g = FusionGraph(fx.new_prefix(), description="punch in")
    a, b = fr.f(t_in), fr.f(t_out)
    size = [(0, 1.0), (a, 1.0)] + sample(a, ramp_frames, ease_out_expo, 1.0, zoom)[1:] + \
           [(b - ramp_frames, zoom)] + sample(b - ramp_frames, ramp_frames, ease_out_expo, zoom, 1.0)[1:]
    xf = g.add(Tool(g.n("Punch"), "Transform", {
        "Size": inp_src(g.spline("Size", fx._dedupe(size)), "Value"), "Pivot": pt(x, y), "Edges": 3,
    }, (1, 0))).name
    g.output = g.input_tool = xf
    return g


def focus_blur(fr: Frame, t_in: float, t_out: float, blur: float = 18.0, darken: float = 0.55,
               ramp_frames: int = 8) -> FusionGraph:
    """Blur and darken the footage between t_in and t_out (behind cards/lists)."""
    g = FusionGraph(fx.new_prefix(), description="focus blur")
    a, b = fr.f(t_in), fr.f(t_out)

    def env(v0, v1):
        return fx._dedupe([(0, v0), (a, v0)] + sample(a, ramp_frames, ease_out_cubic, v0, v1)[1:] +
                          [(b - ramp_frames, v1)] + sample(b - ramp_frames, ramp_frames, ease_out_cubic, v1, v0)[1:])
    bl = g.add(Tool(g.n("FBlur"), "Blur", {"XBlurSize": inp_src(g.spline("BS", env(0.0, blur)), "Value")},
                    (1, 0))).name
    bc = g.add(Tool(g.n("FDark"), "BrightnessContrast", {
        "Input": inp_src(bl), "Gain": inp_src(g.spline("Gain", env(1.0, darken)), "Value")}, (2, 0))).name
    g.output = bc
    g.input_tool = bl
    return g


TEMPLATES = {
    "headline": "Two-tier kinetic headline: small lead line + huge accent keyword.",
    "caption_pill": "Capsule with text, highlighted words in accent color (dialogue captions, hook lines).",
    "list_items": "Pills/cards appearing one by one as the speaker lists things.",
    "big_word": "Huge display-font hook word.",
    "lower_third": "Name + role.",
    "counter": "Animated number (stats, prices, percentages).",
    "focus_brackets": "Camera-focus corners around a face or detail.",
    "speaker_card": "Speaker footage in a rounded card over the brand background (clip effect).",
    "punch_in": "Zoom-in emphasis on the speaker (clip effect).",
    "focus_blur": "Blur/darken footage under graphics (clip effect).",
}
