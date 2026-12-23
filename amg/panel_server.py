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
import shutil
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from . import references as refs_lib
from . import drafts
from . import brand as bk
from . import brief
from . import engines
from . import follow
from . import footage
from . import intake
from . import naming
from . import projects
from . import resolve_bridge as rb
from . import selects
from . import speech
from . import subtitle_styles as subst
from . import titles
from . import __version__

PORT = 47821
UI_DIR = os.path.join(os.path.dirname(__file__), "panel")
SETTINGS_FILE = os.path.join(rb.WORK_DIR, "panel_settings.json")
IMG_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
VID_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}

DEFAULT_SETTINGS = {"engine": "subscription", "model_subscription": "", "model_api": "claude-opus-5-5",
                    "effort": "medium", "api_key": "", "image_dirs": "",
                    "motion_engine": "hyperframes", "save_dir": "", "preview_first": True, "look": "clean", "quality": "pro",
                    "ai": "on", "downloads_dir": "", "grab_site": ""}


def load_settings() -> dict:
    s = dict(DEFAULT_SETTINGS)
    if os.path.exists(SETTINGS_FILE):
        with open(SETTINGS_FILE, encoding="utf-8") as fh:
            s.update(json.load(fh))
    return s


def save_settings(new: dict) -> dict:
    s = load_settings()
    s.update({k: v for k, v in new.items() if k in DEFAULT_SETTINGS})
    if isinstance(s.get("preview_first"), str):
        s["preview_first"] = s["preview_first"].lower() in ("1", "true", "yes", "on")
    os.makedirs(rb.WORK_DIR, exist_ok=True)
    with open(SETTINGS_FILE, "w", encoding="utf-8") as fh:
        json.dump(s, fh, ensure_ascii=False, indent=1)
    os.chmod(SETTINGS_FILE, 0o600)  # may hold an API key
    return s


def pick_folder(current: str = "", prompt: str = "Choose a folder") -> dict:
    """Native macOS folder chooser (the server runs on the user's Mac)."""
    import subprocess
    import sys
    if sys.platform != "darwin":
        return {"error": "The folder picker works on macOS only; type the path instead."}
    start = os.path.expanduser(current) if current and os.path.isdir(os.path.expanduser(current)) \
        else os.path.expanduser("~/Movies")
    script = ('on run argv\nPOSIX path of (choose folder with prompt (item 1 of argv) '
              'default location (POSIX file (item 2 of argv)))\nend run')
    r = subprocess.run(["osascript", "-e", script, prompt, start], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    path = r.stdout.strip().rstrip("/")
    if r.returncode != 0 or not path:
        return {"cancelled": True}
    return {"path": path}


def public_settings(s: dict) -> dict:
    out = dict(s)
    out["api_key"] = ("•••• " + s["api_key"][-4:]) if s.get("api_key") else ""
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
        key = (s["engine"], s["model_subscription"], s["model_api"], s["effort"], s["api_key"], s["quality"])
        if self.engine is None or key != self.engine_key:
            if s["engine"] == "api":
                self.engine = engines.ApiEngine(s["model_api"], s["effort"], s["api_key"] or None, quality=s["quality"])
            else:
                self.engine = engines.SubscriptionEngine(rb.WORK_DIR, model=s["model_subscription"] or None, quality=s["quality"])
            self.engine_key = key
            self.attach_project()
        return self.engine

    def attach_project(self):
        """Continue the open project's conversation in the engine."""
        if self.engine is None:
            return
        p = projects.active() or {}
        same = p.get("session_engine") in (None, self.engine.name)
        self.engine.restore(p.get("session_id") if same else None, "" if p.get("missing") else projects.chat_recap())

    def start(self, message: str, refs: list, shown: str | None = None) -> str:
        job = uuid.uuid4().hex[:10]
        q: queue.Queue = queue.Queue()
        self.jobs[job] = q

        self.busy = True  # before the thread starts: the project can't be switched under a request

        def work():
            with self.lock:
                try:
                    s = load_settings()
                    if s.get("image_dirs"):
                        os.environ["AMG_IMAGE_DIRS"] = s["image_dirs"]
                    eng = self.get_engine(s)
                    projects.chat_add("me", shown or message)
                    for ev in eng.run(message, refs):
                        if ev.get("type") == "text":
                            projects.chat_add("ai", ev["text"])
                        elif ev.get("type") == "error" or ev.get("error") is True and ev.get("text"):
                            projects.chat_add("error", ev.get("text", ""))
                        q.put(ev)
                    projects.update(session_id=getattr(eng, "session_id", None), session_engine=getattr(eng, "name", None))
                except Exception as e:
                    q.put({"type": "error", "text": f"{type(e).__name__}: {e}"})
                finally:
                    self.busy = False
                    q.put({"type": "end"})
        threading.Thread(target=work, daemon=True).start()
        return job


SESSION = Session()
RENDER = {"running": False, "done": 0, "total": 0, "current": None, "results": []}
PROXY = {"running": False, "path": None, "error": None, "timeline": None}
MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".woff2": "font/woff2",
        ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".svg": "image/svg+xml",
        ".mp4": "video/mp4", ".mov": "video/quicktime", ".m4v": "video/mp4"}


def save_thumb(video: str) -> None:
    """Frame for the project card."""
    from .audio import ffmpeg_exe
    out = os.path.join(rb.project_paths()["previews"], "thumb.jpg")
    subprocess.run([ffmpeg_exe(), "-v", "error", "-y", "-ss", "1", "-i", video, "-frames:v", "1",
                    "-vf", "scale=320:-2", "-q:v", "4", out], check=True, timeout=60)


POOL = threading.Lock()  # held while the Media Pool's open bin matters: background imports, building a timeline


def resolve_busy() -> bool:
    return bool(SESSION.busy or RENDER["running"] or PROXY["running"] or titles.JOB["running"] or selects.busy() or follow.WORK["running"])


def installed_version() -> str:
    """The version on disk: differs from the running one after an update."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "__init__.py"), encoding="utf-8") as fh:
            return re.search(r'__version__ = "([^"]+)"', fh.read())[1]
    except (OSError, TypeError):
        return __version__


def outdated() -> bool:
    """An update was installed while this process kept running, and nothing is being worked on."""
    return installed_version() != __version__ and not resolve_busy() and not brief.busy() and not speech.JOB["running"]


def restart() -> None:
    time.sleep(0.4)  # let the answer reach the window
    os.execv(sys.executable, [sys.executable, "-m", "amg.panel_server", *sys.argv[1:]])


RESTART_PAGE = b"""<!doctype html><meta charset="utf-8"><title>Resolve Motion</title>
<body style="background:#141414;color:#f5f5f5;font:15px system-ui;display:grid;place-items:center;height:100vh;margin:0">Starting the new version...
<script>setTimeout(function t(){fetch("/api/ping").then(()=>location.reload()).catch(()=>setTimeout(t,500))},1500)</script>"""


def switch_project(change):
    """Run a function that changes which project is open, then load that project's client, look and chat."""
    if resolve_busy() or brief.busy():
        raise projects.ProjectError("Motion is still working on the current project. Wait for it to finish or stop it.")
    p = change()
    p = projects.active()
    if p and not p.get("missing"):
        if p.get("client") is None:  # new or older project: starts with what is selected now
            projects.update(client=bk.active_name(rb.WORK_DIR))
        else:
            try:
                bk.activate(rb.WORK_DIR, p["client"])
            except KeyError:
                bk.activate(rb.WORK_DIR, bk.DEFAULT["name"])
                projects.update(client=bk.DEFAULT["name"])
        if p.get("look"):
            save_settings({"look": p["look"]})
        else:
            projects.update(look=load_settings()["look"])
        try:
            from . import server as srv
            if projects.target_state()["ok"]:
                srv.restore_muted()
        except Exception:
            pass
    PROXY.update(path=None, error=None, timeline=None)
    RENDER.update(results=[], done=0, total=0)
    SESSION.attach_project()
    return projects.active()


def start_proxy():
    if PROXY["running"]:
        return False

    PROXY.update(running=True, error=None)

    def work():
        try:
            m = footage.make_proxy()
            try:
                save_thumb(m["path"])
            except Exception:
                pass
            PROXY.update(path=m["path"], timeline=m["timeline"])
        except Exception as e:
            PROXY["error"] = str(e)
        finally:
            PROXY["running"] = False
    threading.Thread(target=work, daemon=True).start()
    return True


SAMPLE = "This is how your story starts. The main part stays clear and easy to follow. Now remember this!".split()


def style_page(name: str, i: int) -> str:
    """Small looping page that shows one subtitle style of a client."""
    import hashlib
    from . import hyperframes_render as hfr
    kit = bk.load(rb.WORK_DIR, name)
    style = titles.styles(name)[i]
    ver = [os.path.getmtime(os.path.join(hfr.HF_DIR, x)) for x in ("motion.js", "subs.js")]
    key = hashlib.sha1(json.dumps([style, load_settings()["look"], kit.get("keep_fonts"), kit.get("fonts"), kit.get("colors"), kit.get("text"), ver], sort_keys=True).encode()).hexdigest()[:12]
    base = os.path.join(rb.WORK_DIR, "cache", "substyles")
    dest = os.path.join(base, key)
    if not os.path.exists(os.path.join(dest, "index.html")):
        for old in sorted((os.path.join(base, x) for x in os.listdir(base)), key=os.path.getmtime)[:-60] if os.path.isdir(base) else []:
            shutil.rmtree(old, ignore_errors=True)
        words = [{"word": w, "start": 0.1 + k * 0.3, "end": 0.36 + k * 0.3} for k, w in enumerate(SAMPLE)]
        chunks = subst.phrases(words, style, 0.0, 1.8, [[4.6, 9]], {"story", "clear", "remember"})
        hfr.build_project("Styled", {"chunks": chunks, "style": style, "y": 0.5, "look": load_settings()["look"]}, kit, 1080, 900, 6.4, dest)
    return dest


def _kit_for(name):
    return bk.load(rb.WORK_DIR, name)


def start_render_all():
    if RENDER["running"]:
        return False
    from . import server as srv

    def prog(i, n, d):
        RENDER.update(done=i, total=n, current=(d or {}).get("template"))

    RENDER.update(running=True, done=0, total=0, current=None, results=[])

    def work():
        try:
            RENDER["results"] = srv.render_all_graphics(prog)
        except Exception as e:
            RENDER["results"] = [{"error": str(e)}]
        finally:
            RENDER["running"] = False
    threading.Thread(target=work, daemon=True).start()
    return True


# answers while no project is open
NEEDS_PROJECT = {"/api/proxy": {"proxy": None, "running": False, "error": None, "size": [1080, 1920], "fps": 30.0},
                 "/api/drafts": {"drafts": [], "render": {}, "editable": {}}, "/api/refs": {"refs": []},
                 "/api/titles": {"project": False}, "/api/selects": {"project": False}, "/api/brief": {"project": False}, "/api/media": {"error": "no project"}, "/api/file": {"error": "no project"}}
NO_PROJECT_POST = ("/api/titles", "/api/selects", "/api/brief", "/api/upload", "/api/chat", "/api/ref_", "/api/draft", "/api/proxy_render")


class Handler(BaseHTTPRequestHandler):
    server_version = f"ResolveMotion/{__version__}"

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
            if outdated():
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(RESTART_PAGE)))
                self.end_headers()
                self.wfile.write(RESTART_PAGE)
                threading.Thread(target=restart, daemon=True).start()
                return
            return self._page()
        m = re.fullmatch(r"/(tools|fonts)/([\w-][\w.-]*\.(?:js|woff2))", u.path)
        if m:
            f = os.path.join(UI_DIR, m[1], m[2])
            if not os.path.isfile(f):
                return self._json({"error": "not found"}, 404)
            return self._file(f, "font/woff2" if f.endswith(".woff2") else "text/javascript; charset=utf-8")
        if u.path == "/api/ping":
            return self._json({"ok": True})
        if u.path == "/api/status":
            st = {"settings": public_settings(load_settings()), "busy": SESSION.busy,
                  "claude_code": bool(engines.find_claude()), "models": engines.MODELS,
                  "brands": bk.list_brands(rb.WORK_DIR),
                  "saved_brands": [n for n in bk.list_brands(rb.WORK_DIR) if bk.is_saved(rb.WORK_DIR, n)]}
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
            p = projects.active()
            st["project"] = {k: p.get(k) for k in ("id", "name", "folder", "client", "missing")} if p else None
            st["target"] = projects.target_state()
            return self._json(st)
        if u.path == "/api/projects":
            sug = {}
            try:
                sug = {"name": rb.timeline().GetName(), "resolve_project": rb.project().GetName()}
            except Exception:
                pass
            return self._json({"projects": projects.listing(), "suggested": sug,
                               "clients": [n for n in bk.list_brands(rb.WORK_DIR) if bk.is_saved(rb.WORK_DIR, n)]})
        if u.path == "/api/project_thumb":
            f = projects.thumb(parse_qs(u.query).get("id", [""])[0])
            if not f:
                return self._json({"error": "no picture"}, 404)
            return self._file(f, MIME[os.path.splitext(f)[1].lower()])
        if u.path == "/api/chat_log":
            try:
                return self._json({"chat": projects.chat()})
            except projects.ProjectError as e:
                return self._json({"chat": [], "error": str(e)})
        if not projects.active() and (u.path in NEEDS_PROJECT or u.path.startswith("/live/")):
            return self._json(NEEDS_PROJECT.get(u.path, {"error": "no project"}))  # nothing is created on disk
        if u.path == "/api/brand":
            name = parse_qs(u.query).get("name", [None])[0]
            try:
                return self._json({"kit": bk.load(rb.WORK_DIR, name)})
            except KeyError as e:
                return self._json({"error": str(e)}, 404)
        if u.path == "/api/proxy":
            m = None
            try:  # follow clips moved or deleted in Resolve since the last look
                from . import server as srv
                if not RENDER["running"] and not PROXY["running"] and projects.target_state()["ok"]:
                    srv.sync_placed()
            except Exception:
                pass
            try:
                m = footage.current_proxy()
            except Exception:
                pass
            try:
                w, h = rb.resolution()
                fps = rb.fps()
            except Exception:
                w, h, fps = 1080, 1920, 30.0
            return self._json({"proxy": m, "running": PROXY["running"], "error": PROXY["error"],
                               "size": [w, h], "fps": fps})
        if u.path == "/api/media":
            path = parse_qs(u.query).get("path", [""])[0]
            if not os.path.isfile(path) or not refs_lib.allowed_file(path):
                return self._json({"error": "not allowed"}, 404)
            return self._ranged(path, MIME.get(os.path.splitext(path)[1].lower(), "application/octet-stream"))
        if u.path.startswith("/live/"):
            parts = u.path.split("/")  # /live/<id>/<file...>
            did, rel = parts[2], "/".join(parts[3:]) or "index.html"
            d = drafts.get(did)
            if not d:
                return self._json({"error": "no draft"}, 404)
            base = os.path.realpath(drafts.live_dir(d, _kit_for(d["brand"])))
            f = os.path.realpath(os.path.join(base, rel))
            if not f.startswith(base + os.sep) or not os.path.isfile(f):
                return self._json({"error": "not found"}, 404)
            return self._file(f, MIME.get(os.path.splitext(f)[1].lower(), "application/octet-stream"))
        if u.path == "/api/titles":
            return self._json(titles.state())
        if u.path == "/api/brief":
            try:
                return self._json({**brief.state(), "claude": load_settings()["ai"] != "off"})
            except rb.ResolveError as e:
                return self._json({"error": str(e)}, 400)
        if u.path == "/api/files":
            s = load_settings()
            return self._json({**intake.state(), "downloads": s["downloads_dir"] or "~/Downloads", "site": s["grab_site"]})
        if u.path == "/api/selects":
            return self._json({**selects.state(), "claude": load_settings()["ai"] != "off"})
        if u.path in ("/api/selects_thumb", "/api/selects_clip"):
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                if u.path.endswith("thumb"):
                    return self._file(selects.thumb(int(q["clip"]), float(q["t"])), "image/jpeg")
                return self._ranged(selects.preview(int(q["clip"]), float(q["start"]), float(q["end"])), "video/mp4")
            except (KeyError, ValueError, OSError, rb.ResolveError, subprocess.SubprocessError) as e:
                return self._json({"error": str(e)}, 404)
        if u.path == "/api/drafts":
            try:
                items = drafts.with_state()
            except Exception as e:
                items = []
            return self._json({"drafts": items, "render": RENDER, "editable": drafts.EDITABLE, "why": drafts.why(items), "blur": 1})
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
        if u.path.startswith("/substyle/"):  # /substyle/<client>/<n>/<file...>
            parts = [unquote(x) for x in u.path.split("/")]
            try:
                base = os.path.realpath(style_page(parts[2], int(parts[3])))
            except (KeyError, IndexError, ValueError):
                return self._json({"error": "no style"}, 404)
            f = os.path.realpath(os.path.join(base, "/".join(parts[4:]) or "index.html"))
            if not f.startswith(base + os.sep) or not os.path.isfile(f):
                return self._json({"error": "not found"}, 404)
            return self._file(f, MIME.get(os.path.splitext(f)[1].lower(), "application/octet-stream"))
        if u.path == "/api/fonts":
            return self._json({"fonts": bk.find_fonts(parse_qs(u.query).get("q", [""])[0])})
        if u.path == "/api/stream":
            return self._stream(parse_qs(u.query).get("job", [""])[0])
        self._json({"error": "not found"}, 404)

    def _page(self):
        """The hub window, with a script tag for every tool found in panel/tools."""
        with open(os.path.join(UI_DIR, "index.html"), encoding="utf-8") as fh:
            page = fh.read()
        folder = os.path.join(UI_DIR, "tools")
        names = sorted(n for n in os.listdir(folder) if n.endswith(".js")) if os.path.isdir(folder) else []
        body = page.replace("<!--tools-->", "\n".join(f'<script src="/tools/{n}"></script>' for n in names)).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _static(self, name, ctype):
        return self._file(os.path.join(UI_DIR, name), ctype)

    def _ranged(self, path, ctype):
        """Serve a file with HTTP Range support (needed for seeking in <video>)."""
        size = os.path.getsize(path)
        rng = self.headers.get("Range")
        start, end = 0, size - 1
        m = re.match(r"bytes=(\d*)-(\d*)", rng or "")
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                start = int(m.group(1))
                end = int(m.group(2)) if m.group(2) else size - 1
            else:
                start = max(0, size - int(m.group(2)))
            end = min(end, size - 1)
        length = end - start + 1
        self.send_response(206 if m and rng else 200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if m and rng:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        with open(path, "rb") as fh:
            fh.seek(start)
            left = length
            try:
                while left > 0:
                    chunk = fh.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass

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
        if u.path.startswith(NO_PROJECT_POST):
            try:
                if not projects.folder_of_active():
                    raise projects.ProjectError("Create or open a project first")
            except projects.ProjectError as e:
                self._body()
                return self._json({"error": str(e)}, 400)
        if u.path == "/api/upload":
            return self._upload(u)
        if u.path == "/api/brief_file":
            raw = self._body()
            try:
                if brief.busy():
                    raise rb.ResolveError("Claude is still writing. Wait for it to finish or stop it.")
                q = parse_qs(u.query)
                if q.get("folder", [brief._folder()])[0] != brief._folder():
                    raise rb.ResolveError("Another project is open now")
                name = brief.add_document(q.get("name", [""])[0], raw)
                return self._json({**brief.state(), "claude": load_settings()["ai"] != "off", "file": name})
            except (rb.ResolveError, OSError) as e:
                return self._json({"error": str(e)}, 400)
        try:
            data = json.loads(self._body() or b"{}")
        except json.JSONDecodeError:
            return self._json({"error": "bad json"}, 400)
        if u.path == "/api/chat":
            if load_settings()["ai"] == "off":
                return self._json({"error": "Local mode is on: Claude is switched off. Turn it on at the top to send requests."}, 409)
            if SESSION.busy:
                return self._json({"error": "Still working on the previous request"}, 409)
            msg = shown = (data.get("message") or "").strip()
            d = drafts.get(data["about"]) if data.get("about") else None
            if d:  # a button on one graphic in Preview
                msg += (f"\n\n[This is about graphic {d['id']}: {d['template']}, {d['t0']}-{d['t1']} s. Change that graphic itself "
                        "(update_draft, or delete_draft and make it again when it needs another kind of tool); leave the others alone.]")
            names = []
            refs, links, imgs = [], [], []
            for rid in data.get("refs", []):
                r = refs_lib.get(rid)
                if not r:
                    continue
                if r.get("kind") == "image" and r.get("file") and os.path.exists(r["file"]):
                    try:  # dropped photos also go to the project's assets/images, ready to place
                        d = rb.project_paths()["images"]
                        nm = r.get("name") or os.path.basename(r["file"])
                        dst, n = os.path.join(d, nm), 1
                        while os.path.exists(dst) and os.path.getsize(dst) != os.path.getsize(r["file"]):
                            stem, ext = os.path.splitext(nm)  # same name, different photo: keep both
                            dst, n = os.path.join(d, f"{stem}_{n}{ext}"), n + 1
                        if not os.path.exists(dst):
                            shutil.copy2(r["file"], dst)
                        imgs.append(dst)
                    except Exception:
                        pass
                if r.get("preview"):
                    refs.append(r["preview"])
                if r.get("url"):
                    links.append(r["url"])
                names.append(r.get("name") or r.get("url") or "reference")
            if links:
                msg += "\n\nReference links: " + ", ".join(links)
            if imgs:
                msg += ("\n\nImages the user attached, copied to the project's assets/images: " + ", ".join(imgs) +
                        "\nIf they answer your 'Images needed' list (or are clearly photos to show, not style references), "
                        "place them with eg_image_card(source=<path>) at the moments they were meant for, replacing "
                        "any placeholder/icon draft there (delete_draft). Say what went where.")
            if not msg and not refs:
                return self._json({"error": "empty"}, 400)
            return self._json({"job": SESSION.start(msg or "Study the attached references and build a brand kit.", refs,
                                                    shown + (f"\n📎 {', '.join(names)}" if names else ""))})
        if u.path == "/api/cancel":
            if SESSION.engine:
                SESSION.engine.cancel()
            return self._json({"ok": True})
        if u.path == "/api/new_chat":
            if SESSION.engine:
                SESSION.engine.reset()
            projects.chat_new()
            return self._json({"ok": True})
        if u.path == "/api/draft_update":
            try:
                return self._json(drafts.update(data["id"], data.get("props"), data.get("t0"), data.get("t1"),
                                                kit_for=_kit_for, preview=bool(data.get("preview", True))))
            except KeyError:
                return self._json({"error": "Draft not found"}, 404)
        if u.path == "/api/draft_delete":
            from . import server as srv
            try:
                return self._json({"ok": srv.remove_graphic(data.get("id", ""))})
            except rb.ResolveError as e:
                return self._json({"error": str(e)}, 400)
        if u.path == "/api/draft_restore":  # its clip was deleted in Resolve: make it a draft again
            drafts.patch(data.get("id", ""), placed=None, removed=None)
            return self._json({"ok": True})
        if u.path.startswith("/api/project_"):
            return self._project(u.path[len("/api/project_"):], data)
        if u.path.startswith("/api/files_"):
            return self._json(*intake.handle(u.path[len("/api/files_"):], data, load_settings(), save_settings,
                                             SESSION.busy or RENDER["running"] or selects.busy() or follow.WORK["running"]))
        if u.path.startswith("/api/brief_"):
            s = load_settings()
            r, code = brief.handle(u.path[len("/api/brief_"):], data, s)
            return self._json({**r, "claude": s["ai"] != "off"}, code)
        if u.path.startswith("/api/titles"):
            return self._titles(u.path[len("/api/titles"):].strip("_"), data)
        if u.path.startswith("/api/selects_"):
            return self._selects(u.path[len("/api/selects_"):], data)
        if u.path == "/api/drafts_look":
            look = data.get("look") if data.get("look") in ("clean", "trend", "reel") else "clean"
            save_settings({"look": look})
            projects.update(look=look)
            reel = None
            if look == "reel":
                try:
                    with open(os.path.join(rb.project_paths()["previews"], "reel_style.json"), encoding="utf-8") as fh:
                        spec = json.load(fh)
                    reel = bk.reel_for_kit(rb.WORK_DIR, spec)
                except Exception:
                    return self._json({"error": "No reel style copied for this project yet"}, 400)
            return self._json({"look": look, "changed": drafts.set_look(look, reel)})
        if u.path == "/api/drafts_clear":
            return self._json({"removed": drafts.clear()})
        if u.path == "/api/proxy_render":
            return self._json({"started": start_proxy()})
        if u.path == "/api/drafts_render":
            return self._json({"started": start_render_all()})
        if u.path == "/api/ref_link":
            try:
                return self._json(refs_lib.add_link(data.get("url", ""), refs_lib.frame_sheet))
            except Exception as e:
                return self._json({"error": str(e)}, 400)
        if u.path == "/api/ref_delete":
            return self._json({"ok": refs_lib.remove(data.get("id", ""))})
        if u.path == "/api/open_folder":
            which = data.get("which", "root")
            try:
                paths = {"save": rb.save_root()} if which == "save" else rb.project_paths(create=False)
            except rb.ResolveError as e:
                return self._json({"error": str(e)}, 400)
            if which in paths and sys.platform == "darwin":
                subprocess.Popen(["open", paths[which]])
            return self._json({"path": paths.get(which)})
        if u.path == "/api/pick_folder":
            return self._json(pick_folder(data.get("current", ""), data.get("prompt") or "Choose a folder"))
        if u.path == "/api/settings":
            if data.get("api_key", "").startswith("••••"):
                data.pop("api_key")
            if data.get("look"):
                projects.update(look=data["look"])
            return self._json({"settings": public_settings(save_settings(data))})
        if u.path == "/api/brand_from_links":
            from . import brand_links as bl
            try:
                site = bl.from_website(data["site"]) if data.get("site") else None
                ig = bl.from_instagram(data["instagram"]) if data.get("instagram") else None
                settings, notes = bl.build_settings(site, ig)
                notes += (site or {}).get("notes", []) + (ig or {}).get("notes", [])
                settings["sources"] = {"site": data.get("site", ""), "instagram": data.get("instagram", "")}
                kit = bk.save(rb.WORK_DIR, data["name"], settings, data.get("base"))
                bk.activate(rb.WORK_DIR, data["name"])
                projects.update(client=data["name"])
                return self._json({"kit": kit, "notes": notes})
            except (KeyError, ValueError) as e:
                return self._json({"error": str(e)}, 400)
            except Exception as e:
                return self._json({"error": f"Couldn't read the brand: {e}"[:300]}, 500)
        if u.path == "/api/brand":
            try:
                kit = bk.save(rb.WORK_DIR, data["name"], data.get("settings", {}), data.get("base"))
                if data.get("activate", True):
                    bk.activate(rb.WORK_DIR, data["name"])
                    projects.update(client=data["name"])
                return self._json({"kit": kit})
            except (KeyError, ValueError) as e:
                return self._json({"error": str(e)}, 400)
        if u.path == "/api/subtitle_styles":  # {name} = show, again = another set, active = choose one
            try:
                name = data["name"]
                if not bk.is_saved(rb.WORK_DIR, name):
                    return self._json({"styles": []})
                subs = subst.for_client(rb.WORK_DIR, name, bool(data.get("again")))
                if data.get("active") is not None:
                    subs = subst.store(rb.WORK_DIR, name, {**subs, "active": int(data["active"])})
                return self._json(subs)
            except (KeyError, ValueError) as e:
                return self._json({"error": str(e)}, 400)
        if u.path == "/api/brand_delete":
            ok = bk.delete(rb.WORK_DIR, data.get("name", ""))
            if ok:
                projects.rename_client(data["name"], bk.DEFAULT["name"])
            return self._json({"ok": ok})
        if u.path == "/api/brand_rename":
            try:
                kit = bk.rename(rb.WORK_DIR, data["old"], data["new"])
                projects.rename_client(data["old"], kit["name"])
                return self._json({"kit": kit})
            except (KeyError, ValueError) as e:
                return self._json({"error": str(e)}, 400)
        if u.path == "/api/brand/use":
            try:
                kit = bk.activate(rb.WORK_DIR, data["name"])
                projects.update(client=data["name"])
                return self._json({"kit": kit})
            except KeyError as e:
                return self._json({"error": str(e)}, 404)
        self._json({"error": "not found"}, 404)

    def _titles(self, what, data):
        """Kinetic Titles: everything here runs on this Mac, without Claude."""
        try:
            if what == "options":
                name = bk.active_name(rb.WORK_DIR)
                if "style" in data and bk.is_saved(rb.WORK_DIR, name):  # the client's active style, used everywhere
                    subst.store(rb.WORK_DIR, name, {**subst.for_client(rb.WORK_DIR, name), "active": int(data["style"])})
                titles.set_options(data)
            elif what == "word":
                titles.set_word(int(data["i"]), data.get("key"), data.get("text"))
            elif what == "listen":
                titles.set_options({k: data[k] for k in ("language", "model") if k in data})
                titles.listen(bool(data.get("refresh")))
            elif what == "make":
                if SESSION.busy or RENDER["running"]:
                    return self._json({"error": "Motion is still working. Wait for it to finish."}, 409)
                return self._json({"draft": titles.make()})
            elif what == "kinecaps":
                return self._json(titles.open_kinecaps())
            else:
                return self._json({"error": "not found"}, 404)
            return self._json(titles.state())
        except (KeyError, ValueError, TypeError, rb.ResolveError, OSError) as e:
            return self._json({"error": str(e)}, 400)

    def _selects(self, what, data):
        """Selects: all local except "meaning", which asks Claude once."""
        try:
            if what in ("find", "meaning", "topics", "tune", "places", "build", "stage") and (SESSION.busy or RENDER["running"] or PROXY["running"]):
                return self._json({"error": "Motion is still working. Wait for it to finish."}, 409)
            if what not in ("stop", "options", "targets") and selects.busy():
                return self._json({"error": "Selects is still working. Wait for it to finish or stop it."}, 409)
            if what == "find":
                selects.set_options({k: data[k] for k in ("mode", "language", "model") if k in data})
                selects.start(data.get("source", "project"), data.get("folder", ""), data.get("layout", "none"), data.get("groups"))
            elif what == "plan":
                return self._json(selects.plan(data.get("source", "project"), data.get("folder", "")))
            elif what == "stop":
                selects.stop()
            elif what == "options":
                selects.set_options(data)
            elif what == "line":
                if "to" in data:
                    selects.move_line(int(data["id"]), int(data["to"]))
                else:
                    selects.set_line(int(data["id"]), data.get("on"), data.get("take"))
            elif what == "piece":
                selects.set_piece(int(data["clip"]), float(data["start"]), float(data["end"]), bool(data["on"]))
            elif what == "place":
                if "clips" in data:
                    selects.move_clips([int(x) for x in data["clips"]], data.get("name"), data.get("cam"))
                else:
                    selects.set_place(int(data["id"]), data.get("name"), data.get("color"))
            elif what == "name":
                naming.set_short_name(str(data["short"]))
            elif what == "stage":
                with POOL:
                    r = selects.next_stage(data.get("stage", ""), str(data.get("short") or ""))
                return self._json(r)
            elif what == "local":
                selects.choose_locally()
            elif what in ("meaning", "tune", "topics", "places"):
                s = load_settings()
                if s["ai"] == "off":
                    return self._json({"error": "Claude is switched off. The local choice keeps working."}, 409)
                if what == "places":
                    selects.name_places(s)
                    return self._json({**selects.state(), "claude": True})
                if what == "topics":
                    selects.find_topics(s)
                    return self._json({**selects.state(), "claude": True})
                if what == "tune":
                    selects.tune(str(data["text"]), s)
                    return self._json({**selects.state(), "claude": True})
                selects.set_options({k: data[k] for k in ("brief", "seconds") if k in data})
                selects.choose_by_meaning(s)
            elif what == "build":
                with POOL:
                    r = selects.build(data.get("what", ""), data.get("by", ""), bool(data.get("split")), data.get("into"))
                return self._json(r)
            elif what == "targets":
                return self._json(selects.targets())
            else:
                return self._json({"error": "not found"}, 404)
            return self._json({**selects.state(), "claude": load_settings()["ai"] != "off"})
        except (KeyError, ValueError, TypeError, rb.ResolveError, OSError) as e:
            return self._json({"error": str(e)}, 400)

    def _project(self, what, data):
        try:
            if what == "create":
                folder = data.get("folder", "")
                if folder and projects.exists_in(folder):
                    return self._json({"exists": True, "folder": folder})
                p = switch_project(lambda: projects.create(folder, data.get("name", ""),
                                                           data.get("client") or naming.suggest(folder)["card"]))
            elif what == "open":
                p = switch_project(lambda: projects.open_folder(data["folder"]) if data.get("folder")
                                   else projects.open_project(data.get("id", "")))
            elif what == "duplicate":
                p = switch_project(lambda: projects.duplicate(data.get("id", ""), data.get("folder", ""), data.get("name", "")))
            elif what == "remove":
                cur = projects.active()
                if cur and cur["id"] == data.get("id"):
                    switch_project(lambda: projects.remove(data["id"]))
                else:
                    projects.remove(data.get("id", ""))
                p = projects.active()
            elif what == "link":
                p = projects.link_current()
            elif what == "switch":
                projects.switch_to_timeline()
                p = projects.active()
            else:
                return self._json({"error": "not found"}, 404)
            return self._json({"project": p})
        except rb.ResolveError as e:
            return self._json({"error": str(e)}, 400)
        except OSError as e:
            return self._json({"error": f"Could not save the project: {e}"}, 400)

    def _upload(self, u):
        name = os.path.basename(parse_qs(u.query).get("name", ["ref"])[0])
        name = re.sub(r"[^\w.\-]+", "_", name)[:80] or "ref"
        ext = os.path.splitext(name)[1].lower()
        if ext not in IMG_EXT | VID_EXT:
            return self._json({"error": "Please drop an image or a video"}, 400)
        tmp = os.path.join(rb.project_paths()["references"], f"incoming_{int(time.time() * 1000)}_{name}")
        with open(tmp, "wb") as fh:
            fh.write(self._body())
        try:
            return self._json(refs_lib.add_file(tmp, name, refs_lib.frame_sheet))
        except Exception as e:
            return self._json({"error": f"Could not save the reference: {e}"}, 500)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=PORT)
    a = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    intake.watch(resolve_busy, POOL)
    print(f"Resolve Motion panel on http://127.0.0.1:{a.port}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
