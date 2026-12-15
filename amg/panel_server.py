"""Local backend for the Resolve Motion panel (window inside DaVinci Resolve).

python -m amg.panel_server [--port 47821]
Serves the panel UI and a small JSON/SSE API on 127.0.0.1 only.
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import references as refs_lib
from . import brand as bk
from . import engines
from . import resolve_bridge as rb

PORT = 47821
UI_DIR = os.path.join(os.path.dirname(__file__), "panel")
SETTINGS_FILE = os.path.join(rb.WORK_DIR, "panel_settings.json")
REFS_DIR = os.path.join(rb.WORK_DIR, "refs")
IMG_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
VID_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}

DEFAULT_SETTINGS = {"engine": "subscription", "model_subscription": "", "model_api": "claude-opus-5-5",
                    "effort": "medium", "api_key": "", "image_dirs": "",
                    "motion_engine": "hyperframes", "save_dir": ""}


def load_settings() -> dict:
    s = dict(DEFAULT_SETTINGS)
    if os.path.exists(SETTINGS_FILE):
        with open(SETTINGS_FILE, encoding="utf-8") as fh:
            s.update(json.load(fh))
    return s


def save_settings(new: dict) -> dict:
    s = load_settings()
    s.update({k: v for k, v in new.items() if k in DEFAULT_SETTINGS})
    os.makedirs(rb.WORK_DIR, exist_ok=True)
    with open(SETTINGS_FILE, "w", encoding="utf-8") as fh:
        json.dump(s, fh, ensure_ascii=False, indent=1)
    os.chmod(SETTINGS_FILE, 0o600)  # may hold an API key
    return s


def pick_folder(current: str = "") -> dict:
    """Native macOS folder chooser (the server runs on the user's Mac)."""
    import subprocess
    import sys
    if sys.platform != "darwin":
        return {"error": "Выбор папки окном работает на macOS; впиши путь вручную."}
    start = os.path.expanduser(current) if current and os.path.isdir(os.path.expanduser(current)) \
        else os.path.expanduser("~/Movies")
    script = (f'POSIX path of (choose folder with prompt "Куда сохранять графику и картинки" '
              f'default location (POSIX file "{start}"))')
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=600)
    path = r.stdout.strip().rstrip("/")
    if r.returncode != 0 or not path:
        return {"cancelled": True}
    return {"path": path}


def public_settings(s: dict) -> dict:
    out = dict(s)
    out["api_key"] = ("•••• " + s["api_key"][-4:]) if s.get("api_key") else ""
    return out


def frame_sheet(video: str, out_dir: str, n: int = 6) -> str:
    """Contact sheet of n frames (one image = far fewer tokens than n images)."""
    from .audio import ffmpeg_exe
    ff = ffmpeg_exe()
    probe = subprocess.run([ff, "-i", video], capture_output=True, text=True).stderr
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", probe)
    dur = (int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))) if m else 10.0
    fps = max(n / max(dur, 0.1), 0.05)
    cols = 3
    rows = (n + cols - 1) // cols
    out = os.path.join(out_dir, os.path.splitext(os.path.basename(video))[0] + "_frames.jpg")
    subprocess.run([ff, "-v", "error", "-y", "-i", video, "-vf",
                    f"fps={fps:.4f},scale=360:-2,tile={cols}x{rows}:padding=6:color=white",
                    "-frames:v", "1", "-q:v", "4", out], check=True)
    return out


class Session:
    """One chat conversation with one engine; jobs stream events to the UI."""

    def __init__(self):
        self.engine = None
        self.engine_key = None
        self.jobs: dict[str, queue.Queue] = {}
        self.lock = threading.Lock()
        self.busy = False

    def get_engine(self, s: dict):
        key = (s["engine"], s["model_subscription"], s["model_api"], s["effort"], s["api_key"])
        if self.engine is None or key != self.engine_key:
            if s["engine"] == "api":
                self.engine = engines.ApiEngine(s["model_api"], s["effort"], s["api_key"] or None)
            else:
                self.engine = engines.SubscriptionEngine(rb.WORK_DIR, model=s["model_subscription"] or None)
            self.engine_key = key
        return self.engine

    def start(self, message: str, refs: list) -> str:
        job = uuid.uuid4().hex[:10]
        q: queue.Queue = queue.Queue()
        self.jobs[job] = q

        def work():
            with self.lock:
                self.busy = True
                try:
                    s = load_settings()
                    if s.get("image_dirs"):
                        os.environ["AMG_IMAGE_DIRS"] = s["image_dirs"]
                    eng = self.get_engine(s)
                    for ev in eng.run(message, refs):
                        q.put(ev)
                except Exception as e:
                    q.put({"type": "error", "text": f"{type(e).__name__}: {e}"})
                finally:
                    self.busy = False
                    q.put({"type": "end"})
        threading.Thread(target=work, daemon=True).start()
        return job


SESSION = Session()


class Handler(BaseHTTPRequestHandler):
    server_version = "ResolveMotion/0.0.1"

    def log_message(self, *a):  # quiet
        pass

    # ---------------------------------------------------------- helpers
    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def _local_only(self) -> bool:
        if self.client_address[0] not in ("127.0.0.1", "::1"):
            self._json({"error": "local only"}, 403)
            return False
        origin = self.headers.get("Origin")
        if origin and not re.match(r"^https?://(127\.0\.0\.1|localhost)(:\d+)?$", origin):
            self._json({"error": "bad origin"}, 403)
            return False
        return True

    # ------------------------------------------------------------- GET
    def do_GET(self):
        if not self._local_only():
            return
        u = urlparse(self.path)
        if u.path in ("/", "/index.html"):
            return self._static("index.html", "text/html; charset=utf-8")
        if u.path == "/api/ping":
            return self._json({"ok": True})
        if u.path == "/api/status":
            st = {"settings": public_settings(load_settings()), "busy": SESSION.busy,
                  "claude_code": bool(engines.find_claude()), "models": engines.MODELS,
                  "brands": bk.list_brands(rb.WORK_DIR)}
            try:
                k = bk.load(rb.WORK_DIR)
                st["active_brand"] = k["name"]
                st["kit"] = {"colors": k.get("colors", {}), "fonts": k.get("fonts", {})}
            except Exception:
                st["active_brand"] = None
            try:
                st["paths"] = rb.project_paths(create=False)
            except Exception:
                st["paths"] = None
            try:
                st["resolve"] = rb.status()
            except Exception as e:
                st["resolve"] = {"error": str(e)}
            return self._json(st)
        if u.path == "/api/brand":
            name = parse_qs(u.query).get("name", [None])[0]
            try:
                return self._json({"kit": bk.load(rb.WORK_DIR, name)})
            except KeyError as e:
                return self._json({"error": str(e)}, 404)
        if u.path == "/api/refs":
            try:
                return self._json({"refs": refs_lib.list_refs()})
            except Exception as e:
                return self._json({"refs": [], "error": str(e)})
        if u.path == "/api/file":
            path = parse_qs(u.query).get("path", [""])[0]
            ext = os.path.splitext(path)[1].lower()
            if ext not in IMG_EXT or not os.path.isfile(path) or not refs_lib.allowed_file(path):
                return self._json({"error": "not allowed"}, 404)
            return self._file(path, "image/png" if ext == ".png" else "image/jpeg" if ext in (".jpg", ".jpeg")
                              else "image/webp" if ext == ".webp" else "image/gif")
        if u.path == "/api/fonts":
            return self._json({"fonts": bk.find_fonts(parse_qs(u.query).get("q", [""])[0])})
        if u.path == "/api/stream":
            return self._stream(parse_qs(u.query).get("job", [""])[0])
        self._json({"error": "not found"}, 404)

    def _static(self, name, ctype):
        return self._file(os.path.join(UI_DIR, name), ctype)

    def _file(self, path, ctype):
        with open(path, "rb") as fh:
            body = fh.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _stream(self, job):
        q = SESSION.jobs.get(job)
        if q is None:
            return self._json({"error": "no job"}, 404)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        while True:
            try:
                ev = q.get(timeout=15)
            except queue.Empty:
                ev = {"type": "ping"}
            try:
                self.wfile.write(f"data: {json.dumps(ev, ensure_ascii=False, default=str)}\n\n".encode())
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                return
            if ev.get("type") == "end":
                SESSION.jobs.pop(job, None)
                return

    # ------------------------------------------------------------ POST
    def do_POST(self):
        if not self._local_only():
            return
        u = urlparse(self.path)
        if u.path == "/api/upload":
            return self._upload(u)
        try:
            data = json.loads(self._body() or b"{}")
        except json.JSONDecodeError:
            return self._json({"error": "bad json"}, 400)
        if u.path == "/api/chat":
            if SESSION.busy:
                return self._json({"error": "Я ещё работаю над прошлым запросом"}, 409)
            msg = (data.get("message") or "").strip()
            refs, links = [], []
            for rid in data.get("refs", []):
                r = refs_lib.get(rid)
                if not r:
                    continue
                if r.get("preview"):
                    refs.append(r["preview"])
                if r.get("url"):
                    links.append(r["url"])
            if links:
                msg += "\n\nСсылки на референсы: " + ", ".join(links)
            if not msg and not refs:
                return self._json({"error": "empty"}, 400)
            return self._json({"job": SESSION.start(msg or "Разбери референсы и сделай бренд-кит.", refs)})
        if u.path == "/api/cancel":
            if SESSION.engine:
                SESSION.engine.cancel()
            return self._json({"ok": True})
        if u.path == "/api/new_chat":
            if SESSION.engine:
                SESSION.engine.reset()
            return self._json({"ok": True})
        if u.path == "/api/ref_link":
            try:
                return self._json(refs_lib.add_link(data.get("url", ""), frame_sheet))
            except Exception as e:
                return self._json({"error": str(e)}, 400)
        if u.path == "/api/ref_delete":
            return self._json({"ok": refs_lib.remove(data.get("id", ""))})
        if u.path == "/api/open_folder":
            which = data.get("which", "root")
            paths = rb.project_paths()
            if which in paths and sys.platform == "darwin":
                subprocess.Popen(["open", paths[which]])
            return self._json({"path": paths.get(which)})
        if u.path == "/api/pick_folder":
            return self._json(pick_folder(data.get("current", "")))
        if u.path == "/api/settings":
            if data.get("api_key", "").startswith("••••"):
                data.pop("api_key")
            return self._json({"settings": public_settings(save_settings(data))})
        if u.path == "/api/brand":
            try:
                kit = bk.save(rb.WORK_DIR, data["name"], data.get("settings", {}), data.get("base"))
                if data.get("activate", True):
                    bk.activate(rb.WORK_DIR, data["name"])
                return self._json({"kit": kit})
            except (KeyError, ValueError) as e:
                return self._json({"error": str(e)}, 400)
        if u.path == "/api/brand/use":
            try:
                return self._json({"kit": bk.activate(rb.WORK_DIR, data["name"])})
            except KeyError as e:
                return self._json({"error": str(e)}, 404)
        self._json({"error": "not found"}, 404)

    def _upload(self, u):
        name = os.path.basename(parse_qs(u.query).get("name", ["ref"])[0])
        name = re.sub(r"[^\w.\-]+", "_", name)[:80] or "ref"
        ext = os.path.splitext(name)[1].lower()
        if ext not in IMG_EXT | VID_EXT:
            return self._json({"error": "Нужна картинка или видео"}, 400)
        os.makedirs(REFS_DIR, exist_ok=True)
        tmp = os.path.join(REFS_DIR, f"incoming_{int(time.time() * 1000)}_{name}")
        with open(tmp, "wb") as fh:
            fh.write(self._body())
        try:
            return self._json(refs_lib.add_file(tmp, name, frame_sheet))
        except Exception as e:
            return self._json({"error": f"Не смог сохранить референс: {e}"}, 500)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=PORT)
    a = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    print(f"Resolve Motion panel on http://127.0.0.1:{a.port}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
