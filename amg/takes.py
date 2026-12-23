"""Finding repeated takes in raw footage and choosing the best one. No Resolve, no files, no AI here:
words with times go in, script lines with scored takes come out.

  phrases()  words of one clip -> pieces of speech between pauses, full stops and restarts
  group()    phrases of all clips -> lines; the takes of a line say the same thing
  score()    how good every take of a line is, with the reasons shown to the user
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from functools import lru_cache
from statistics import median

from .titles import STOP

PAUSE = 0.7          # silence that ends a phrase
LONG_PAUSE = 0.9     # silence inside a take worth mentioning
FILLERS = set("um umm uh uhh uhm erm er hmm hm mm mmm ah э ээ эээ эм эмм ем е-е э-э мм ммм гм хм".split())
# said to the camera operator, not to the viewer
CUES = re.compile(r"^(?:(?:ok(?:ay)?|so|sorry|wait|no|oh|так|ой|нет|ні|блин|стоп|сек|сорри|извини(?:те)?|вибач(?:те)?|щас|сейчас|зараз|давай(?:те)?|"
                  r"let me|let's|i'll|я|one more|once|from the|start|try|do|it|that|this|over|again|time|top|cut|stop|take|"
                  r"ещё|еще|ще|раз|заново|сначала|спочатку|снова|секунду|секунда|минутку|дубль|начну|поехали|погнали)\s*)+$", re.I)
CUE_KEY = re.compile(r"\b(?:sorry|wait|again|one more|start over|cut|stop|take|ещё раз|еще раз|ще раз|заново|снова|сначала|спочатку|блин|стоп|сек|"
                     r"сорри|извини(?:те)?|вибач(?:те)?|секунду|секунда|минутку|дубль|поехали|погнали)\b", re.I)
_BARE = re.compile(r"[^\w%$€₴₽]+", re.U)


def text(w: dict) -> str:
    return str(w.get("text", w.get("word", ""))).strip()


def bare(t: str) -> str:
    return _BARE.sub("", t.lower().replace("ё", "е"))


def _is_filler(t: str) -> bool:
    return t.lower().strip(".,!?…- ") in FILLERS


@lru_cache(maxsize=100_000)
def same_word(a: str, b: str) -> bool:
    """Equal, or close enough to be the same word heard or inflected differently."""
    if a == b:
        return True
    if min(len(a), len(b)) < 4 or abs(len(a) - len(b)) > 3:
        return False
    return SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.8


def _weight(t: str) -> float:
    return 0.35 if t in STOP or len(t) < 3 and not t.isdigit() else 1.0


def _total(tokens) -> float:
    return sum(_weight(t) for t in tokens)


def align(a: list, b: list) -> list:
    """Longest common run of words in order: [(index in a, index in b), ...]."""
    n, m = len(a), len(b)
    best = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            v = max(best[i + 1][j], best[i][j + 1])
            if same_word(a[i], b[j]):
                v = max(v, best[i + 1][j + 1] + _weight(a[i]))
            best[i][j] = v
    out, i, j = [], 0, 0
    while i < n and j < m:
        if same_word(a[i], b[j]) and best[i][j] == best[i + 1][j + 1] + _weight(a[i]):
            out.append((i, j))
            i, j = i + 1, j + 1
        elif best[i + 1][j] >= best[i][j + 1]:
            i += 1
        else:
            j += 1
    return out


# ------------------------------------------------------------------ phrases
def _restart(tokens: list) -> int:
    """Index where the speaker starts the same phrase over ("today we'll, today we'll talk"), 0 if nowhere."""
    for i in range(min(len(tokens) - 2, 12), 1, -1):
        if len(tokens) - i >= i and all(same_word(x, y) for x, y in zip(tokens[:2], tokens[i:i + 2])) and _total(tokens[:2]) >= 0.7:
            return i
    return 0


def phrases(words: list, clip: int = 0) -> list:
    """[{clip, words}] in order. A phrase ends at a pause, a full stop or a restart."""
    out, cur = [], []

    def close():
        nonlocal cur
        while cur:
            real = [(i, bare(text(w))) for i, w in enumerate(cur) if not _is_filler(text(w)) and bare(text(w))]
            k = _restart([t for _, t in real])
            cut = real[k][0] if k else len(cur)
            if real:
                out.append({"clip": clip, "words": cur[:cut]})
            cur = cur[cut:]
    for w in words:
        if not text(w):
            continue
        if cur:
            gap = w["start"] - cur[-1]["end"]
            if gap >= PAUSE or text(cur[-1])[-1:] in ".!?…" and (gap >= 0.2 or len(cur) >= 4):
                close()
        cur.append(w)
    close()
    for i, p in enumerate(out):
        p["n"] = i
        p["tokens"] = [t for t in (bare(text(w)) for w in p["words"] if not _is_filler(text(w))) if t]
        said = " ".join(text(w).strip(".,!?…—-") for w in p["words"])
        p["cue"] = bool(len(p["words"]) <= 8 and CUE_KEY.search(said) and CUES.match(" ".join(re.sub(r"[^\w' -]+", " ", said).split())))
    return out


# ------------------------------------------------------------------ lines
def _same_line(p: dict, q: dict) -> bool:
    a, b = p["tokens"], q["tokens"]
    near = p["clip"] == q["clip"] and abs(p["n"] - q["n"]) <= 6
    wa, wb = _total(a), _total(b)
    small = min(wa, wb)
    if small < 2:  # too short to compare by meaning: only a clear repeat close by
        k = min(len(a), len(b))
        return near and abs(p["n"] - q["n"]) <= 3 and small >= 0.7 and k >= 2 and all(same_word(x, y) for x, y in zip(a[:k], b[:k]))
    pairs = align(a, b)
    if not pairs:
        return False
    got = sum(_weight(a[i]) for i, _ in pairs)
    if got < 2 or got / small < (0.6 if near else 0.7):
        return False
    if small / max(wa, wb) >= 0.6:
        return True
    starts = pairs[0][0] <= 2 and pairs[0][1] <= 2          # a take that was broken off
    ends = len(a) - pairs[-1][0] <= 3 and len(b) - pairs[-1][1] <= 3   # the second half said again
    return starts or ends


def _refrain(p: dict, q: dict, byclip: dict, alike) -> bool:
    """The same words far apart in one clip, with nothing around them repeated: said twice on purpose."""
    if p["clip"] != q["clip"] or abs(p["n"] - q["n"]) <= 6:
        return False
    row = byclip[p["clip"]]
    for d in (-1, 1):
        i, j = p["n"] + d, q["n"] + d
        if 0 <= i < len(row) and 0 <= j < len(row) and alike(row[i], row[j]):
            return False
    return True


def group(clips: list) -> list:
    """clips: phrases() of every clip. Returns lines in script order:
    [{"ref": tokens, "takes": [[phrase, ...], ...]}], each take being neighbouring phrases of one clip."""
    byclip = {c[0]["clip"]: c for c in clips if c}
    flat = [p for c in clips for p in c if not p["cue"]]
    stems = [{t[:4] for t in p["tokens"] if _weight(t) == 1} or set(p["tokens"]) for p in flat]
    memo = {}

    def alike(p, q):
        k = (id(p), id(q)) if id(p) < id(q) else (id(q), id(p))
        if k not in memo:
            memo[k] = not p["cue"] and not q["cue"] and _same_line(p, q)
        return memo[k]
    root = list(range(len(flat)))

    def find(i):
        while root[i] != i:
            root[i] = root[root[i]]
            i = root[i]
        return i
    for i in range(len(flat)):
        for j in range(i + 1, len(flat)):
            if stems[i] & stems[j] and find(i) != find(j) and alike(flat[i], flat[j]) and not _refrain(flat[i], flat[j], byclip, alike):
                root[find(j)] = find(i)
    sets: dict = {}
    for i, p in enumerate(flat):
        sets.setdefault(find(i), []).append(p)
        p["line"] = find(i)
    lines = {}
    for k, ps in sets.items():
        ref = max(ps, key=lambda p: (_total(p["tokens"]), p["clip"], p["n"]))["tokens"]
        lines[k] = {"ref": ref, "takes": _join(ps, ref)}
    return [lines[k] for k in _order(clips)]


def _join(ps: list, ref: list) -> list:
    """Whisper may put one take into two phrases: neighbours that continue each other become one take."""
    takes = []
    for p in sorted(ps, key=lambda p: (p["clip"], p["n"])):
        hit = [j for _, j in align(p["tokens"], ref)]
        span = (min(hit), max(hit)) if hit else (0, 0)
        last = takes[-1] if takes else None
        if last and last[0][-1]["clip"] == p["clip"] and last[0][-1].get("part") == p.get("part") and p["n"] == last[0][-1]["n"] + 1 and span[0] > last[1] \
                and p["words"][0]["start"] - last[0][-1]["words"][-1]["end"] < 3:
            last[0].append(p)
            last[1] = span[1]
        else:
            takes.append([[p], span[1]])
    return [t[0] for t in takes]


def _order(clips: list) -> list:
    """Lines as they follow each other in the speech. A line found only in a later clip goes next to its neighbour."""
    order: list = []
    for c in clips:
        seq = [p["line"] for p in c if not p["cue"]]
        known, prev = set(order), None
        for i, k in enumerate(seq):
            if k not in order:
                after = next((x for x in seq[i + 1:] if x in known), None)
                if prev in known:
                    order.insert(order.index(prev) + 1, k)
                    known.add(k)      # the next new line follows this one
                elif prev is None and after is not None:
                    order.insert(order.index(after), k)
                    known.add(k)
                else:
                    order.append(k)
            prev = k
    return order


# ------------------------------------------------------------------ scores
def measure(take: list, ref: list) -> dict:
    """What is said in a take and how: numbers only, without sound and picture."""
    ws = [w for p in take for w in p["words"]]
    tokens = [t for p in take for t in p["tokens"]]
    pairs = align(tokens, ref)
    whole = _total(ref) or 1
    cover = sum(_weight(ref[j]) for _, j in pairs) / whole
    # the last word is there, or the take ends in words of its own
    to_end = bool(pairs) and (pairs[-1][1] == len(ref) - 1 or len(ref) - pairs[-1][1] <= 3 and 1 < len(tokens) - pairs[-1][0] <= 4)
    if to_end and pairs[0][1] <= 2 and _total(tokens) >= 0.7 * whole:
        cover = max(cover, 0.92)  # said in other words, but from start to end
    repeats = sum(1 for a, b in zip(tokens, tokens[1:]) if a == b and len(a) > 1)
    gaps = [b["start"] - a["end"] for a, b in zip(ws, ws[1:])]
    start, end = ws[0]["start"], ws[-1]["end"]
    return {"cover": round(min(1.0, cover), 3), "to_end": to_end, "fillers": sum(_is_filler(text(w)) for w in ws), "repeats": repeats,
            "pause": round(max(gaps, default=0.0), 2), "pace": round(len(tokens) / max(0.3, end - start - sum(g for g in gaps if g > 0.3)), 2)}


def score(takes: list) -> list:
    """takes: measure() results of ONE line, optionally with loud (dB), clipped (share), sharp, pace_mid.
    Adds "score" 0-100 and "why" to each and returns them."""
    n = len(takes)
    top_sharp = max((t.get("sharp") or 0 for t in takes), default=0)
    louds = [t["loud"] for t in takes if t.get("loud") is not None]
    mid = median(louds) if louds else None
    for i, t in enumerate(takes):
        good, bad = [], []
        s = 50 * min(1.0, t["cover"] / 0.95) ** 1.5 * (1 if t["to_end"] else 0.75)
        if t["cover"] >= 0.85 and t["to_end"]:
            good.append("Complete")
        elif not t["to_end"]:
            bad.append("Broken off")
        else:
            bad.append("Words missing")
        slips = t["fillers"] + t["repeats"]
        s += 22 * max(0.0, 1 - 0.3 * slips)
        if t["fillers"]:
            bad.append(f"{t['fillers']} filler{'s' * (t['fillers'] > 1)}")
        if t["repeats"]:
            bad.append("Stumble")
        s += 8 * max(0.0, 1 - max(0.0, t["pause"] - 0.5) / 1.5)
        if t["pause"] >= LONG_PAUSE:
            bad.append(f"{t['pause']:.1f} s pause")
        if not slips and t["pause"] < LONG_PAUSE:
            good.append("Clean speech")
        off = abs(t["pace"] / t["pace_mid"] - 1) if t.get("pace_mid") else 0.0
        s += 5 * max(0.0, 1 - max(0.0, off - 0.15) / 0.5)
        if off > 0.4:
            bad.append("Rushed" if t["pace"] > t["pace_mid"] else "Slow")
        snd = 5.0
        if t.get("clipped", 0) > 0.001:
            snd = 0.0
            bad.append("Distorted sound")
        elif mid is not None and t.get("loud") is not None and t["loud"] < mid - 6:
            snd = 1.5
            bad.append("Quiet")
        s += snd
        pic = 6.0
        if top_sharp and t.get("sharp") is not None:
            r = t["sharp"] / top_sharp
            pic = 6 * min(1.0, r / 0.8)
            if r < 0.45:
                bad.append("Soft picture")
        s += pic
        s += 4 * (i + 1) / n  # people stop repeating when they like the take
        t["score"] = round(min(100.0, s))
        t["why"] = bad + good
    return takes


def best(takes: list) -> int:
    """Index of the best take; the later one when equal."""
    return max(range(len(takes)), key=lambda i: (takes[i]["score"], i))
