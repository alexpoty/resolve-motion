"""Rating footage by its picture: focus, exposure, movement and shake. Plain arithmetic on small gray
frames, so the same clip always gets the same result; no AI and nothing leaves this Mac.

  measure()  one clip -> numbers for every sample (slow part, done once and saved)
  rate()     numbers + the user's weights -> score of every sample
  select()   scores + the user's limits -> the best pieces (instant, runs again on every slider move)
"""
from __future__ import annotations

import subprocess
import sys

import numpy as np

FPS = 10.0      # samples per second: enough to see hand shake
SIDE = 640      # long side of the frames focus is judged on
OPTIONS = {"focus": 50, "exposure": 50, "motion": 50, "steady": 50,   # what matters more, 0-100
           "length": 4.0, "per_clip": 2, "strict": 45, "camera": "any"}
CAMERA = ("any", "static", "moving")


# ------------------------------------------------------------------ one frame
def focus_of(g: np.ndarray) -> float:
    """0-1. Fine detail against coarse detail in the sharpest parts of the frame, so a sharp subject on a
    soft background counts as sharp and a low-contrast (log) picture is not punished."""
    g = g.astype(np.float32)
    fine = np.abs(4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:])
    h, w = g.shape[0] // 4 * 4, g.shape[1] // 4 * 4
    s = g[:h, :w].reshape(h // 4, 4, w // 4, 4).mean((1, 3))
    coarse = np.abs(4 * s[1:-1, 1:-1] - s[:-2, 1:-1] - s[2:, 1:-1] - s[1:-1, :-2] - s[1:-1, 2:])
    n = 8

    def tiles(a):
        th, tw = a.shape[0] // n, a.shape[1] // n
        return a[:th * n, :tw * n].reshape(n, th, n, tw).mean((1, 3)).ravel()
    f, c = tiles(fine), tiles(coarse)
    top = np.argsort(c)[-n * n // 5:]     # tiles with real edges in them
    top = top[c[top] > 2.0]
    if not len(top):
        return 0.0
    f = np.maximum(0, f - float(np.clip(np.percentile(f, 10), 1.5, 3.0)))   # sensor noise and compression are not detail
    r = np.sort(f[top] / (c[top] + 3))[-max(1, len(top) // 3):].mean()
    return float(np.clip((r - 0.10) / 0.28, 0, 1))


def exposure_of(g: np.ndarray) -> tuple:
    """(score 0-1, mean light 0-1, share burnt out, share crushed to black)."""
    mean = float(g.mean()) / 255
    hi, lo = float((g >= 251).mean()), float((g <= 4).mean())
    s = 1.0 - min(0.8, max(0.0, hi - 0.01) * 5) - min(0.5, max(0.0, lo - 0.08) * 1.6)
    s -= min(0.8, max(0.0, 0.22 - mean) * 5) + min(0.6, max(0.0, mean - 0.75) * 4)
    return max(0.0, s), mean, hi, lo


class _Mover:
    """Movement between two small frames by phase correlation: whole picture, four quarters, the rest."""

    def __init__(self, h: int, w: int):
        self.win = np.outer(np.hanning(h), np.hanning(w)).astype(np.float32)
        self.q = [(slice(a, a + h // 2), slice(b, b + w // 2)) for a in (0, h - h // 2) for b in (0, w - w // 2)]
        self.qwin = np.outer(np.hanning(h // 2), np.hanning(w // 2)).astype(np.float32)
        self.w = w

    @staticmethod
    def _shift(a, b, win):
        fa, fb = np.fft.rfft2((a - a.mean()) * win), np.fft.rfft2((b - b.mean()) * win)
        r = fa.conj() * fb
        c = np.fft.irfft2(r / (np.abs(r) + 1e-3 * np.abs(r).max() + 1e-9), s=a.shape)
        h, w = c.shape
        y, x = np.unravel_index(int(c.argmax()), c.shape)

        def sub(m, z, p):
            d = m - 2 * z + p
            return 0.0 if abs(d) < 1e-9 else float(np.clip((m - p) / (2 * d), -0.5, 0.5))
        dy = y + sub(c[y - 1, x], c[y, x], c[(y + 1) % h, x])
        dx = x + sub(c[y, x - 1], c[y, x], c[y, (x + 1) % w])
        return (dx - w if dx > w / 2 else dx), (dy - h if dy > h / 2 else dy), float(c[y, x])

    def __call__(self, a, b) -> tuple:
        """(dx, dy, zoom) per sample as a share of the frame width, trust, other movement 0-1."""
        dx, dy, trust = self._shift(a, b, self.win)
        qs = [self._shift(a[q], b[q], self.qwin) for q in self.q]
        ok = all(x[2] > 0.08 and abs(x[0] - dx) < self.w * 0.06 for x in qs)
        zoom = ((qs[1][0] + qs[3][0] - qs[0][0] - qs[2][0]) / 2 + (qs[2][1] + qs[3][1] - qs[0][1] - qs[1][1]) / 2) / 2 if ok else 0.0
        ix, iy = int(round(dx)), int(round(dy))
        h, w = a.shape
        if abs(ix) < w // 2 and abs(iy) < h // 2:  # what is left after the camera's own movement
            pa = a[max(0, -iy):h - max(0, iy), max(0, -ix):w - max(0, ix)]
            pb = b[max(0, iy):h - max(0, -iy), max(0, ix):w - max(0, -ix)]
        else:
            pa, pb = a, b
        rest = np.abs(pa - pb)
        return dx / w, dy / w, zoom / w, trust, float((rest > 14).mean())


# ------------------------------------------------------------------ one clip
def _frames(video: str, w: int, h: int):
    """Gray frames of the clip, FPS a second. The Mac's video chip decodes when it can."""
    from .audio import ffmpeg_exe
    ways = [["-hwaccel", "videotoolbox"], []] if sys.platform == "darwin" else [[]]
    for hw in ways:
        p = subprocess.Popen([ffmpeg_exe(), "-v", "error", *hw, "-i", video, "-an", "-sn", "-dn", "-vf", f"fps={FPS:g},scale={w}:{h}:flags=area,format=gray",
                              "-f", "rawvideo", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        got = 0
        try:
            while True:
                raw = p.stdout.read(w * h)
                if len(raw) < w * h:
                    break
                got += 1
                yield np.frombuffer(raw, np.uint8).reshape(h, w)
        finally:
            p.stdout.close()
            if p.poll() is None:
                p.kill()
            p.wait()
        if got:
            return


def measure(video: str, info: dict, stop=lambda: False) -> dict:
    """info: footage.probe(). Lists with one number per sample."""
    k = SIDE / max(info["w"], info["h"])
    w, h = max(32, round(info["w"] * k / 4) * 4), max(32, round(info["h"] * k / 4) * 4)
    keys = ("focus", "light", "mean", "burnt", "black", "dx", "dy", "zoom", "trust", "life", "jump")
    out = {x: [] for x in keys}
    prev = mover = None
    for g in _frames(video, w, h):
        if stop():
            raise InterruptedError
        small = g.reshape(h // 4, 4, w // 4, 4).mean((1, 3), dtype=np.float32)
        e = exposure_of(g)
        mover = mover or _Mover(*small.shape)
        if prev is None:
            m, jump = (0.0, 0.0, 0.0, 1.0, 0.0), 0.0
        else:
            m = mover(prev, small)
            ha, hb = (np.histogram(x, 24, (0, 256))[0] / x.size for x in (prev, small))
            jump = float(np.abs(ha - hb).sum() / 2) if m[3] < 0.12 else 0.0
        for key, v in zip(keys, (focus_of(g), *e, *m, jump)):
            out[key].append(round(float(v), 5))
        prev = small
    out["fps"] = FPS
    return out


def _smooth(x: np.ndarray, n: int) -> np.ndarray:
    n = max(1, min(n, len(x)))
    if n == 1 or not len(x):
        return x
    pad = np.pad(x, (n // 2, n - 1 - n // 2), mode="edge")
    return np.convolve(pad, np.ones(n) / n, "valid")


def rate(m: dict, opt: dict | None = None) -> dict:
    """Score 0-1 of every sample and its faults."""
    o = {**OPTIONS, **(opt or {})}
    a = {k: np.asarray(v, float) for k, v in m.items() if isinstance(v, list)}
    n = len(a["focus"])
    if not n:
        return {"score": np.zeros(0)}
    f = m["fps"]
    seen = a["trust"] > 0.05
    dx, dy, zoom = (np.where(seen, a[k], 0.0) for k in ("dx", "dy", "zoom"))
    win = int(0.8 * f) | 1
    sx, sy, sz = _smooth(dx, win), _smooth(dy, win), _smooth(zoom, win)
    shake = np.sqrt(_smooth((dx - sx) ** 2 + (dy - sy) ** 2, win)) * 100          # % of the width per sample
    speed = np.hypot(sx, sy) * f                                                   # frame widths per second
    lost = _smooth((~seen & (a["life"] > 0.35)).astype(float), 3) > 0.5   # too fast to follow
    steady = np.clip(1.15 - shake / 0.9, 0, 1) * np.where(speed > 0.9, 0.4, 1)
    steady = np.where(lost, np.minimum(steady, 0.4), steady)
    moving = np.clip(speed / 0.12, 0, 1)
    life = np.clip(0.25 + 0.55 * np.sqrt(np.clip(_smooth(a["life"], win) / 0.12, 0, 1)) + 0.35 * np.maximum(moving, np.clip(np.abs(sz) * f / 0.03, 0, 1)), 0, 1)
    focus = _smooth(a["focus"], 3)
    parts = {"focus": focus, "exposure": _smooth(a["light"], 3), "motion": life, "steady": steady}
    ws = {k: (o[k] / 50) ** 1.5 for k in parts}
    total = sum(ws.values())
    if total <= 0:
        ws, total = {k: 1.0 for k in parts}, 4.0
    score = sum(parts[k] * ws[k] for k in parts) / total
    # a fault cannot be bought back by the other numbers, unless the user said it does not matter
    faults = {"Soft focus": (focus < 0.22) & (o["focus"] > 0), "Too dark": (a["mean"] < 0.07) & (o["exposure"] > 0),
              "Overexposed": (a["burnt"] > 0.18) & (o["exposure"] > 0), "Shaky": (shake > 0.95) & (o["steady"] > 0),
              "Whip pan": ((speed > 1.4) | lost) & (o["steady"] > 0)}
    for bad in faults.values():
        score = np.where(bad, score * 0.45, score)
    return {"score": score, "parts": parts, "faults": faults, "speed": speed, "sx": sx * f, "sy": sy * f, "sz": sz * f, "shake": shake,
            "cuts": [int(i) for i in np.flatnonzero(a["jump"] > 0.35)]}


def camera(r: dict, i: int, j: int) -> str:
    """What the camera does between two samples, in the words an editor uses."""
    x, y, z = (float(np.mean(r[k][i:j])) for k in ("sx", "sy", "sz"))
    if abs(z) > 0.012 and abs(z) > 0.35 * max(abs(x), abs(y)):
        return "Push in" if z > 0 else "Pull out"
    if max(abs(x), abs(y)) > 0.025:   # the picture runs against the camera
        return ("Pan left" if x > 0 else "Pan right") if abs(x) >= abs(y) else ("Tilt up" if y > 0 else "Tilt down")
    return "Handheld" if float(np.mean(r["shake"][i:j])) > 0.12 or float(np.mean(r["speed"][i:j])) > 0.025 else "Static"


def _why(r: dict, i: int, j: int) -> list:
    p = {k: float(v[i:j].mean()) for k, v in r["parts"].items()}
    bad = [k for k, v in r["faults"].items() if v[i:j].mean() > 0.25]
    good = [t for k, t, lim in (("focus", "Sharp", .6), ("exposure", "Good light", .85), ("steady", "Steady", .85), ("motion", "Lively", .7)) if p[k] >= lim]
    return bad + good


def select(m: dict, opt: dict | None = None, ranges: list | None = None, rated: dict | None = None) -> list:
    """Best pieces of one clip in order of time: [{start, end, score, why, camera}], times in seconds."""
    o = {**OPTIONS, **(opt or {})}
    r = rated or rate(m, o)
    s, f = r["score"], m["fps"]
    n = len(s)
    want = max(3, int(round(o["length"] * f)))
    least = max(3, int(want * 0.6))
    edges = sorted({0, n, *r.get("cuts", [])})
    spans = [(a, b) for a, b in zip(edges, edges[1:])]
    if ranges:
        spans = [(max(a, int(x * f)), min(b, int(y * f))) for a, b in spans for x, y in ranges]
    spans = [(a, b) for a, b in spans if b - a >= least]
    sums = np.concatenate([[0], np.cumsum(s)])

    def mean(i, j):
        return (sums[j] - sums[i]) / (j - i)

    def fits(i, j):
        c = camera(r, i, j)
        return o["camera"] == "any" or (c in ("Static", "Handheld")) == (o["camera"] == "static")
    out = []
    while len(out) < int(o["per_clip"]):
        cand = []
        for a, b in spans:
            for size in {min(want, b - a), min((want + least) // 2, b - a), least}:
                for i in range(a, b - size + 1, 2):
                    # an even piece beats one with a bad second in it
                    v = 0.65 * mean(i, i + size) + 0.35 * float(np.percentile(s[i:i + size], 5))
                    cand.append((v - 0.12 * (1 - size / want), i, i + size))
        cand.sort(key=lambda c: -c[0])
        hit = next(((v, i, j) for v, i, j in cand if fits(i, j)), None)
        if not hit or hit[0] * 100 < o["strict"]:
            break
        v, i, j = hit
        a, b = next((a, b) for a, b in spans if a <= i and j <= b)
        while j - i < want * 1.5:      # keep going while the shot stays as good
            left, right = (s[i - 1] if i > a else -1), (s[j] if j < b else -1)
            if max(left, right) < mean(i, j) - 0.02:
                break
            i, j = (i - 1, j) if left > right else (i, j + 1)
        out.append({"start": round(i / f, 2), "end": round(j / f, 2), "score": int(round(100 * v)), "why": _why(r, i, j), "camera": camera(r, i, j)})
        gap = int(f)  # two pieces from the same second look like a jump cut
        spans = [p for a2, b2 in spans for p in ((a2, min(b2, i - gap)), (max(a2, j + gap), b2)) if p[1] - p[0] >= least]
    return sorted(out, key=lambda p: p["start"])


def verdict(r: dict) -> dict:
    """Why a clip has no good piece: its score and its main fault."""
    s = r["score"]
    if not len(s):
        return {"score": 0, "why": "Too short"}
    share = {k: float(np.mean(v)) for k, v in r["faults"].items()}
    worst = max(share, key=share.get)
    return {"score": int(round(100 * float(s.mean()))), "why": worst if share[worst] > 0.25 else "Below your bar"}


def curve(r: dict, fps: float, points: int = 160) -> list:
    """Score over time for the clip's strip in the window, 0-100."""
    s = r["score"]
    if not len(s):
        return []
    k = np.linspace(0, len(s), min(points, len(s)) + 1).astype(int)
    return [int(round(100 * s[a:b].mean())) for a, b in zip(k, k[1:])]
