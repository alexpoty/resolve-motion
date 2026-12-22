"""Kinetic Titles: subtitles for the whole video made on this Mac, without Claude.

Speech -> words (Whisper) -> key words and strong moments (picked here by simple rules) -> the client's
animated subtitle style. The result is an ordinary graphic of the project, so it shows up in Preview,
steps aside for other graphics and can be edited there. The user's choices live in the project:
previews/words.json (text, times and "key" of every word) and previews/titles.json (options).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
from collections import Counter

from . import brand as bk
from . import drafts
from . import projects
from . import resolve_bridge as rb
from . import subtitle_styles as subst

OPTIONS = {"hook": 3.0, "accents": "few", "style": 0, "language": "", "model": "small"}
PER_MINUTE = {"off": 0, "few": 3, "more": 6}
JOB = {"running": False, "error": None}

STOP = set("""a an the and or but if so as at by for from in into of off on out over to up with about than then this that these
those is are was were be been being am do does did have has had will would can could should may might must not no it its it's
i i'm you your you're we our they their he she his her him them me my us what which who when where why how all just very
really also there here because more most some any get got go going like know think want need make one don't can't isn't that's
и а но в во на с со к ко у о об от до по за из не ни же ли бы то это этот эта эти тот та те что чтобы как так вот все всё
вы ты мы он она они я его ее её их мне вам нам меня тебя вас нас мой моя ваш наш если или уже еще ещё очень просто когда где
быть есть был была были будет можно нужно надо только для при без там тут потому поэтому который которая которые
що це як та і й або але чи ви ти ми він вона вони його її їх мені вам нам якщо вже ще дуже просто коли де бути є був була
були буде можна треба тільки для при без там тут тому який яка які щоб""".split())
_BARE = re.compile(r"[^\w%$€£₴₽°]+", re.U)


def _file(name: str) -> str:
    return os.path.join(rb.project_paths()["previews"], name)


def _read(name: str, default):
    try:
        with open(_file(name), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _write(name: str, obj) -> None:
    path = _file(name)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False)
    os.replace(tmp, path)


def text(w: dict) -> str:
    return str(w.get("text", w.get("word", ""))).strip()


def _bare(w: dict) -> str:
    return _BARE.sub("", text(w).lower())


# ------------------------------------------------------------------ what matters in the speech
def _weights(words: list) -> list:
    """How much each word carries the meaning: numbers first, then long words the speaker comes back to."""
    n = Counter(_bare(w) for w in words)
    out = []
    for w in words:
        b = _bare(w)
        if not b or text(w).lower().strip(".,!?:;…\"'") in STOP or b in STOP:
            out.append(0.0)
        elif any(c.isdigit() for c in b):
            out.append(3.0)
        elif len(b) < 4:
            out.append(0.3)
        else:
            punch = 0.35 if text(w)[-1:] in ".!?" else 0  # speakers put the point at the end
            out.append(min(len(b), 10) / 10 + min(n[b] - 1, 3) * 0.35 + punch)
    return out


def _sentences(words: list) -> list:
    """[[i0, i1), ...]: pieces of speech between a pause or a full stop."""
    out, a = [], 0
    for i, w in enumerate(words):
        last = i + 1 == len(words)
        if last or text(w)[-1:] in ".!?…" or words[i + 1]["start"] - w["end"] > 0.6:
            out.append((a, i + 1))
            a = i + 1
    return out


def mark_keys(words: list) -> list:
    """Choose key words: the heaviest one in every four or so, never two in a row."""
    wt = _weights(words)
    out = [{**w, "key": False} for w in words]
    for a, b in _sentences(words):
        want = max(1, round((b - a) / 4.5))
        for i in sorted(range(a, b), key=lambda k: (-wt[k], k)):
            if want <= 0 or wt[i] < 0.5:
                break
            if not any(out[k]["key"] for k in (i - 1, i + 1) if 0 <= k < len(out)):
                out[i]["key"] = True
                want -= 1
    return out


def moments(words: list, level: str, hook: float) -> list:
    """The strongest short sentences for the accent style: [[start, end], ...], spread over the video."""
    if not words or not PER_MINUTE.get(level):
        return []
    wt = _weights(words)
    limit = max(1, round((words[-1]["end"] - words[0]["start"]) / 60 * PER_MINUTE[level]))
    gap = 60 / PER_MINUTE[level] * 0.4
    cand = []
    for a, b in _sentences(words):
        t0, t1 = words[a]["start"], words[b - 1]["end"]
        if not 2 <= b - a <= 9 or t0 < words[0]["start"] + hook:
            continue
        score = sum(wt[a:b]) / (b - a) ** 0.5 + (0.6 if text(words[b - 1])[-1:] in "!?" else 0)
        cand.append((score, t0, t1))
    out = []
    for _, t0, t1 in sorted(cand, key=lambda c: (-c[0], c[1])):
        if len(out) < limit and all(t0 - e >= gap or s - t1 >= gap for s, e in out):
            out.append([round(t0, 3), round(t1 + 0.01, 3)])
    return sorted(out)


# ------------------------------------------------------------------ state of the Titles screen
def options() -> dict:
    o = {**OPTIONS, **{k: v for k, v in _read("titles.json", {}).items() if k in OPTIONS}}
    o["accents"] = o["accents"] if o["accents"] in PER_MINUTE else "few"
    return o


def set_options(new: dict) -> dict:
    o = options()
    for k, v in new.items():
        if k == "hook":
            o[k] = max(0.0, min(10.0, float(v)))
        elif k == "style":
            o[k] = max(0, int(v))
        elif k in OPTIONS:
            o[k] = str(v)
    _write("titles.json", o)
    return o


def words() -> list:
    """Words of this project. Key words are chosen here the first time."""
    w = _read("words.json", [])
    if w and not any("key" in x for x in w):
        w = mark_keys(w)
        _write("words.json", w)
    return w


def set_word(i: int, key: bool | None = None, new_text: str | None = None) -> list:
    w = words()
    if not 0 <= i < len(w):
        raise ValueError("No such word")
    if key is not None:
        w[i]["key"] = bool(key)
    if new_text is not None:
        toks = str(new_text).split()
        if not toks:
            w.pop(i)
        else:  # several words typed over one share its time
            old, step = w[i], (w[i]["end"] - w[i]["start"]) / len(toks)
            w[i:i + 1] = [{"text": t, "start": round(old["start"] + k * step, 3), "end": round(old["start"] + (k + 1) * step, 3),
                           "key": bool(old.get("key"))} for k, t in enumerate(toks)]
    _write("words.json", w)
    return w


def styles(name: str | None = None) -> list:
    """The client's three styles; without a client, three made from the default look."""
    name = name or bk.active_name(rb.WORK_DIR)
    if bk.is_saved(rb.WORK_DIR, name):
        return subst.for_client(rb.WORK_DIR, name)["styles"]
    return subst.generate(bk.load(rb.WORK_DIR, name))


def _existing() -> list:
    return [d for d in drafts.load() if d["template"] in ("Styled", "Subtitles")]


def outdated() -> bool:
    """The timeline's sound changed after the speech was recognized."""
    meta = _read("words_meta.json", None)
    if not meta:
        return False
    try:
        return meta.get("timeline") != rb.timeline().GetName() or meta.get("sound") != json.loads(json.dumps(rb.sound_signature()))
    except Exception:  # Resolve is closed: nothing to compare with
        return False


def state() -> dict:
    o, w = options(), words()
    name = bk.active_name(rb.WORK_DIR)
    saved = bk.is_saved(rb.WORK_DIR, name)
    st = styles(name)
    if saved:
        o["style"] = subst.for_client(rb.WORK_DIR, name).get("active", 0)
    o["style"] = min(o["style"], len(st) - 1)
    return {"job": dict(JOB), "options": o, "words": [{"t": text(x), "s": x["start"], "e": x["end"], "k": bool(x.get("key"))} for x in w],
            "moments": moments(w, o["accents"], o["hook"]), "styles": [s["name"] for s in st], "client": name if saved else None,
            "client_key": name, "made": bool(_existing()), "outdated": bool(w) and outdated(), "kinecaps": bool(kinecaps_python())}


# ------------------------------------------------------------------ work
def listen(refresh: bool = False) -> bool:
    """Recognize the speech of the timeline in the background."""
    if JOB["running"]:
        return False
    o = options()
    JOB.update(running=True, error=None)

    def work():
        from . import server as srv
        try:
            r = srv.transcribe_words(language=o["language"] or None, model=o["model"], refresh=refresh)
            if r.get("error"):
                JOB["error"] = r["error"]
            elif r.get("speech_found") is False:
                JOB["error"] = "No speech found on the timeline"
            else:
                words()
        except Exception as e:
            JOB["error"] = str(e)
        finally:
            JOB["running"] = False
    threading.Thread(target=work, daemon=True).start()
    return True


def make() -> dict:
    """Subtitles for the whole video in the chosen style. Subtitles made earlier are replaced."""
    from . import server as srv
    o, ws = options(), words()
    if not ws:
        raise rb.ResolveError("Listen to the speech first")
    st = styles()
    if bk.is_saved(rb.WORK_DIR, bk.active_name(rb.WORK_DIR)):
        i = subst.for_client(rb.WORK_DIR, bk.active_name(rb.WORK_DIR)).get("active", 0)
    else:
        i = o["style"]
    style = st[min(i, len(st) - 1)]
    t0, t1 = max(0.0, ws[0]["start"] - 0.05), ws[-1]["end"] + 0.3
    first = ws[0]["start"]
    chunks = subst.phrases(ws, style, t0, first + o["hook"] if o["hook"] and first < 1.5 else -1.0,
                           moments(ws, o["accents"], o["hook"]), set())
    y, hide = srv._subtitle_place(None, t0, t1)
    props = srv._with_look({"chunks": chunks, "style": style, "y": y, "hide": hide})
    old = _existing()
    keep = next((d for d in old if d["template"] == "Styled"), None)
    for d in old:
        if d is not keep:
            srv.remove_graphic(d["id"])
    if keep:  # same graphic: when it is on the timeline already, the next render replaces its clip
        return drafts.update(keep["id"], props, t0, t1, kit_for=srv._kit)
    return drafts.add("Styled", props, t0, t1, None, None, "hyperframes", srv._kit(None))


# ------------------------------------------------------------------ KineCaps
def kinecaps_python() -> str | None:
    home = os.environ.get("AMG_KINECAPS_DIR") or os.path.join(os.path.expanduser("~"), "Movies", "KineCaps")
    py = os.path.join(home, ".venv", "bin", "python")
    return py if os.path.exists(py) else None


def handoff() -> str:
    """Everything KineCaps needs to continue with this project: words, sizes, folder, client's look."""
    p = projects.active()
    kit = bk.load(rb.WORK_DIR)
    f, c = kit.get("fonts", {}), kit.get("colors", {})
    from . import footage
    try:
        proxy = (footage.current_proxy() or {}).get("path")
    except Exception:
        proxy = None
    try:
        w, h = rb.resolution()
        fps = rb.fps()
    except Exception:  # Resolve is closed
        w, h, fps = 1080, 1920, 30.0
    no_client = not bk.is_saved(rb.WORK_DIR, bk.active_name(rb.WORK_DIR))
    data = {"version": 1, "project": p["name"], "folder": p["folder"], "canvas": [w, h, fps], "media": proxy,
            "words": [{"text": text(x), "start": x["start"], "end": x["end"], "accent": bool(x.get("key"))} for x in words()],
            "client": None if no_client else {
                "name": kit["name"], "text_font": f.get("sans"), "accent_font": f.get("display"),
                "text": c.get("text"), "accent": c.get("accent"), "upper": kit.get("text", {}).get("case") == "upper"}}
    _write("kinecaps.json", data)
    return _file("kinecaps.json")


def open_kinecaps() -> dict:
    py = kinecaps_python()
    if not py:
        raise rb.ResolveError("KineCaps is not installed in Movies/KineCaps")
    home = os.path.dirname(os.path.dirname(os.path.dirname(py)))
    env = {k: v for k, v in os.environ.items() if not re.match(r"^(ELECTRON_|DYLD_|PYTHON|QT_|VIRTUAL_ENV)", k)}
    with open(os.path.join(home, "app.log"), "w", encoding="utf-8") as log:
        p = subprocess.Popen([py, "-m", "kinecaps.app", "--hub", handoff()], cwd=home, env=env, start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=log, stderr=log)
    try:
        code = p.wait(timeout=3)  # a running KineCaps takes the project over and this copy ends with 0
    except subprocess.TimeoutExpired:
        return {"ok": True}
    if code:
        with open(os.path.join(home, "app.log"), encoding="utf-8", errors="replace") as fh:
            tail = " ".join(fh.read().strip().split("\n")[-2:])
        raise rb.ResolveError(f"KineCaps did not start: {tail[-300:]}")
    return {"ok": True}
