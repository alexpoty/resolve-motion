"""Where and with what footage was shot: locations told apart by their look, cameras read from the files.

look()     one clip -> color print of a few frames (done once and saved)
sort()     color prints + shooting times -> which clips share a location. A proposal: the user renames, joins and moves.
camera()   Resolve's metadata, else what the camera wrote into the file, else the name of the file or its folder

No AI and nothing leaves this Mac.
"""
from __future__ import annotations

import os
import re

import numpy as np

# The 16 clip colors of the Edit page, Resolve takes no other names. In the order they are given out: neighbours look different.
COLORS = {"Orange": "#eb6e01", "Teal": "#009899", "Violet": "#d05691", "Lime": "#9fc615", "Navy": "#155f82", "Yellow": "#e2a91c", "Purple": "#9972a0", "Brown": "#996601",
          "Green": "#448f65", "Pink": "#e98cb5", "Blue": "#4376a1", "Apricot": "#ffa833", "Olive": "#5e9921", "Chocolate": "#8c5a3f", "Tan": "#b9af97", "Beige": "#c6a077"}
FRAMES = 5
SAME = 0.32         # color prints closer than this are one location
MOST = 12           # more locations than this help nobody


# ------------------------------------------------------------------ locations
def _print(im) -> np.ndarray:
    """Colors of one frame. The edges count more: a location is the background, people stand in the middle."""
    a = np.asarray(im.convert("RGB").resize((48, 32)), np.float32) / 255
    top, low = a.max(2), a.min(2)
    c = top - low
    sat = np.where(top > 0, c / np.maximum(top, 1e-6), 0)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    d = np.maximum(c, 1e-6)
    hue = np.where(top == r, ((g - b) / d) % 6, np.where(top == g, (b - r) / d + 2, (r - g) / d + 4)) / 6
    y, x = np.mgrid[0:32, 0:48]
    w = np.where((abs(x - 23.5) < 11) & (y > 8), 0.35, 1.0)
    out = np.zeros(12 * 2 + 5, np.float32)
    color = (sat > 0.16) & (top > 0.12)
    # every pixel is shared between two neighbouring hues, so a slightly different white balance changes little
    h = hue * 12
    for step in (0, 1):
        i = (np.floor(h).astype(int) + step) % 12
        part = np.where(step == 0, 1 - h % 1, h % 1)
        np.add.at(out, (i * 2 + (sat > 0.45))[color], (w * part)[color])
    v = np.clip(top * 4, 0, 4)       # what has no color: by light
    for step in (0, 1):
        i = np.minimum(np.floor(v).astype(int) + step, 4)
        part = np.where(step == 0, 1 - v % 1, v % 1)
        np.add.at(out, (24 + i)[~color], (w * part)[~color])
    return np.sqrt(out / max(out.sum(), 1e-6))


def look(media: str, duration: float) -> list:
    from . import footage
    ims = footage.grab(media, [duration * k for k in np.linspace(0.08, 0.92, FRAMES if duration > 2 else 2)], 160)
    return [[round(float(x), 4) for x in _print(im)] for im in ims]


def _apart(a: np.ndarray, b: np.ndarray) -> float:
    """0-1. Every frame against the most similar frame of the other clip."""
    d = np.sqrt(np.clip(1 - a @ b.T, 0, 1))
    return float((d.min(1).mean() + d.min(0).mean()) / 2)


def sort(clips: list) -> list:
    """clips: [{"look": [...], "at": seconds or None, "place": id of a location that is settled, or None}]
    -> a location for every clip: a settled id, or "new0", "new1" ... in order of shooting."""
    n = len(clips)
    if not n:
        return []
    prints = [np.asarray(c["look"], np.float32).reshape(-1, 29) for c in clips]
    D = np.full((n, n), 9.0)
    for i in range(n):
        for j in range(i):
            d = _apart(prints[i], prints[j]) if len(prints[i]) and len(prints[j]) else 1.0
            a, b = clips[i].get("at"), clips[j].get("at")
            if a is not None and b is not None:      # shot one after another is rarely another place
                d += -0.05 if abs(a - b) < 600 else 0.05 if abs(a - b) > 4 * 3600 else 0
            D[i, j] = D[j, i] = d
    group, size, fixed = {i: [i] for i in range(n)}, np.ones(n), [c.get("place") for c in clips]
    first: dict = {}
    for i, f in enumerate(fixed):        # what is settled stays together
        if f is not None and f in first:
            _join(D, size, group, first[f], i)
        elif f is not None:
            first[f] = i
    for i in first.values():
        for j in first.values():
            D[i, j] = 9.0
    while len(group) > 1:
        i, j = np.unravel_index(int(D.argmin()), D.shape)
        if D[i, j] >= 9 or D[i, j] > SAME and len(group) <= max(MOST, len(first)):
            break
        if fixed[j] is not None:
            i, j = j, i
        far = [k for k in first.values() if fixed[i] is not None and k != i]
        _join(D, size, group, i, j)
        for k in far:
            D[i, k] = D[k, i] = 9.0
    out, k = [None] * n, 0
    for i in sorted(group, key=lambda g: min((clips[x].get("at") or 0, x) for x in group[g])):
        name = fixed[i]
        if name is None:
            name, k = f"new{k}", k + 1
        for x in group[i]:
            out[x] = name
    return out


def _join(D, size, group: dict, i: int, j: int) -> None:
    """Group j becomes part of group i; distances are averages over all clips."""
    D[i] = D[:, i] = (D[i] * size[i] + D[j] * size[j]) / (size[i] + size[j])
    D[i, i] = 9.0
    D[j] = D[:, j] = 9.0
    for k in range(len(size)):
        if k not in group:
            D[i, k] = D[k, i] = 9.0
    size[i] += size[j]
    group[i] += group.pop(j)


def free_color(used) -> str:
    return next((c for c in COLORS if c not in used), "")


# ------------------------------------------------------------------ cameras
_SONY = {"ILME-FX3": "FX3", "ILME-FX30": "FX30", "ILME-FX6": "FX6", "ILCE-7SM3": "A7S3", "ILCE-7M4": "A7M4", "ILCE-7M3": "A7M3", "ILCE-7CM2": "A7C2", "ILCE-6700": "A6700"}
_NAMED = re.compile(r"(?<![a-z0-9])(fx30|fx3|fx6|fx9|a7s ?(?:iii|3)|a7 ?iv|a7m4|a7c|a6\d00|zv-?e\d+|r5c?|r6|r7|c70|c300|bmpcc(?: ?[46]k)?|pocket ?[46]k|komodo|gh[567]|s5(?:ii|m2)?|x-?t[45]|x-?h2s?|"
                    r"iphone(?: ?\d+)?(?: ?pro)?|gopro|osmo|mavic|mini ?\d|air ?\d|dji|drone)(?![a-z0-9])", re.I)
_PREFIX = [(r"^DJI[_-]?\d", "DJI"), (r"^G[XHLSP]\d{6}", "GoPro"), (r"^GOPR\d", "GoPro")]


def _tidy(make: str, model: str) -> str:
    model = re.sub(r"\s+", " ", model).strip(" \0")
    model = _SONY.get(model.upper(), re.sub(r"^(?:ILCE|ILME|DSC)-", "", re.sub(r"^(?:Canon|Sony|Panasonic|NIKON|FUJIFILM)\s+", "", model, flags=re.I)))
    return (model or make.strip())[:24]


def _tags(path: str) -> str:
    """What the camera wrote into the file: tags ffmpeg knows, else Sony's own description inside the file."""
    from . import footage
    err = footage._ff(["-i", path]).stderr.decode("utf-8", "replace")

    def tag(key):
        m = re.search(rf"^\s*(?:com\.apple\.quicktime\.|com\.android\.)?{key}\s*:\s*(\S.*)$", err, re.M | re.I)
        return m[1].strip() if m else ""
    if tag("model"):
        return _tidy(tag("make"), tag("model"))
    m = re.search(r"DJI[ _]?([\w ]{2,20})?|GoPro", tag("encoder") + " " + tag("comment") + " " + " ".join(re.findall(r"handler_name\s*:\s*(.*)", err)))
    if m:
        return m[0].strip()
    with open(path, "rb") as fh:
        size = os.fstat(fh.fileno()).st_size
        data = fh.read(1 << 20)
        fh.seek(max(len(data), size - (4 << 20)))
        data += fh.read()
    m = re.search(rb'<Device[^>]{0,200}?modelName="([^"]{2,40})"', data)
    if m:
        return _tidy("", m[1].decode("utf-8", "replace"))
    m = re.search(rb"Canon EOS [\w ]{1,16}", data[:1 << 20])
    return _tidy("Canon", m[0].decode()) if m else ""


def from_names(path: str) -> str:
    base = os.path.basename(path)
    hit = next((cam for rx, cam in _PREFIX if re.match(rx, base, re.I)), "")
    if hit:
        return hit
    folders = os.path.dirname(path).split(os.sep)[-3:]       # .../01_VIDEO/fx3/C0012.MP4
    for part in [os.path.splitext(base)[0], *reversed(folders)]:
        m = _NAMED.search(part.replace("_", " "))
        if m:
            return m[1].upper() if len(m[1]) < 5 else m[1].title().replace("Iphone", "iPhone").replace("Gopro", "GoPro")
    return ""


def from_resolve(item) -> str:
    """Clip details in Resolve, also what the user typed there."""
    def meta(k):
        try:
            v = item.GetMetadata(k)
            return v.strip() if isinstance(v, str) else ""
        except Exception:
            return ""
    model = meta("Camera Type")
    number = meta("Camera #")
    name = _tidy(meta("Camera Manufacturer"), model) if model else ""
    return " ".join(x for x in (name, number if not name or len(number) < 3 else "") if x)


def camera(path: str) -> str:
    try:
        got = _tags(path)
    except Exception:
        got = ""
    return got or from_names(path)
