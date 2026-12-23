"""Does somebody talk in a clip? Tells A-roll from B-roll when the file's name doesn't.

Listens to at most 30 seconds from the start, middle and end of a file, in a background thread, on this Mac.
Answers are kept with the project by size, date and name, so they survive the file being moved by a sort.
"""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
import threading

from . import projects

PART = 10.0      # seconds taken from each of the three places
QUIET = -45      # dB; below this there is nothing to listen to
JOB = {"running": False, "done": 0, "total": 0, "name": "", "error": None}
_stop = threading.Event()
_lock = threading.RLock()
_unknown: set = set()   # could not be heard this time (offline, camera RAW): not saved, asked again after a restart


def _file(folder: str) -> str:
    return os.path.join(folder, projects.meta_dir(folder), "speech.json")


def _key(path: str) -> str | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return f"{os.path.basename(path)}|{st.st_size}|{int(st.st_mtime)}"


def known(folder: str) -> dict:
    return projects._read(_file(folder), {})


def ask(path: str, answers: dict) -> str | None:
    """a_roll or b_roll (also the guess when it can't be heard), None when nobody has listened yet."""
    k = _key(path)
    return "b_roll" if k is None or k in _unknown else answers.get(k)


def _sample(path: str) -> str | None:
    """Short wav with the three places; None when the clip has no sound worth hearing."""
    import numpy as np
    from .audio import ffmpeg_exe
    r = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", path], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=60)
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
    if not m or "Video:" not in r.stderr:
        raise ValueError("This file can't be read")
    if "Audio:" not in r.stderr:
        return None
    dur = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
    spots = [(0, dur)] if dur <= 3 * PART else [(dur * 0.1, PART), (dur * 0.5, PART), (dur * 0.85 - PART, PART)]
    pcm = b""
    for at, sec in spots:
        pcm += subprocess.run([ffmpeg_exe(), "-v", "error", "-ss", f"{max(0, at):.2f}", "-i", path, "-t", f"{sec:.2f}", "-vn", "-ac", "1",
                               "-ar", "16000", "-f", "s16le", "-"], capture_output=True, check=True, timeout=120).stdout
    y = np.frombuffer(pcm[:len(pcm) // 2 * 2], np.int16).astype(np.float32) / 32768
    n = len(y) // 1600
    if not n or 20 * np.log10(np.sqrt((y[:n * 1600].reshape(n, 1600) ** 2).mean(1)).max() + 1e-6) < QUIET:
        return None
    import wave
    fd, out = tempfile.mkstemp(suffix=".wav", prefix="amg_")
    os.close(fd)
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(pcm[:len(pcm) // 2 * 2])
    return out


def hear(path: str) -> str:
    from . import transcribe
    from .selects import _is_speech
    wav = _sample(path)
    if not wav:
        return "b_roll"
    try:
        return "a_roll" if _is_speech(transcribe.words(wav), 3 * PART) else "b_roll"
    finally:
        os.remove(wav)


def listen(folder: str, paths: list) -> None:
    """Start listening to these files, unless it is running already."""
    with _lock:
        if JOB["running"] or not paths:
            return
        JOB.update(running=True, done=0, total=len(paths), name="", error=None)
        _stop.clear()

    def run():
        try:
            for i, p in enumerate(paths):
                if _stop.is_set():
                    return
                JOB.update(done=i, name=os.path.basename(p))
                k = _key(p)
                try:
                    kind = hear(p)
                except RuntimeError as e:   # speech support is missing: no use trying the others
                    JOB["error"] = str(e)
                    _unknown.update(x for x in map(_key, paths) if x)
                    return
                except Exception:
                    _unknown.add(k)
                    continue
                if k:
                    projects._write(_file(folder), {**known(folder), k: kind})
        finally:
            JOB["running"] = False
    threading.Thread(target=run, daemon=True, name="speech").start()


def stop() -> None:
    _stop.set()


def skip(paths: list) -> None:
    """The user doesn't want to wait: these clips count as B-roll."""
    stop()
    _unknown.update(k for k in map(_key, paths) if k)
