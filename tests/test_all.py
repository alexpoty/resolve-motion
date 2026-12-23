"""Offline tests: audio analysis, Fusion .setting syntax (parsed by a real Lua), and the
MCP tools against a fake Resolve. Run: python -m pytest tests  (needs numpy, lupa)."""
import os, sys, json, time, wave, tempfile, urllib.parse, urllib.error
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["AMG_WORK_DIR"] = tempfile.mkdtemp()

from amg import audio as au, fusion as fx

SR = 22050

def make_track(path, dur=12.0, bpm=120):
    t = np.arange(int(SR * dur)) / SR
    y = np.zeros_like(t)
    for k in np.arange(0.5, dur - 0.5, 60 / bpm):
        i = int(k * SR); n = int(0.2 * SR); tt = np.arange(n) / SR
        y[i:i + n] += 0.8 * np.sin(2 * np.pi * (50 + 90 * np.exp(-tt * 30)) * tt) * np.exp(-tt * 18)
    y += 0.05 * np.sin(2 * np.pi * 3000 * t) * (t > 6)
    pcm = (np.clip(y, -1, 1) * 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
    return path

def lua_parse(text):
    from lupa import LuaRuntime
    L = LuaRuntime()
    L.execute("""
      local function ctor(kind) return function(t) t.__kind = kind; return t end end
      setmetatable(_G, {__index = function(_, k) return ctor(k) end})
      function ordered() return function(t) return t end end
    """)
    tbl = L.eval("(function() return " + text + " end)()")
    return tbl

def _wipe():
    """Empty graphics list, rendered ones included."""
    from amg import drafts
    for d in drafts.load(): drafts.remove(d["id"])


def _final_mode():
    from amg import server as srv
    orig = srv._panel_setting
    srv._panel_setting = lambda k, d: False if k == "preview_first" else orig(k, d)
    return orig


def test_audio_beats():
    p = make_track(os.path.join(tempfile.mkdtemp(), "t.wav"))
    a = au.analyze(p, 25.0)
    assert 115 < a.tempo < 125, a.tempo
    d = np.diff(a.beats)
    assert abs(np.median(d) - 0.5) < 0.03
    assert len(a.curves["bass"]) == 300
    assert len(a.spectrum) == 300 and len(a.spectrum[0]) == 16
    assert max(a.curves["high"][200:]) > max(a.curves["high"][:100])

def _check_graph(g):
    txt = g.setting_text()
    import re as _re
    defs = _re.findall(r"^\t\t(\w+) = \w+ \{", txt, _re.M)
    assert len(defs) == len(set(defs)), "duplicate tool names"
    tbl = lua_parse(txt)
    names = list(tbl["Tools"].keys())
    assert g.output in names
    # every SourceOp must point at a tool inside the graph
    import re
    for op in re.findall(r'SourceOp = "([^"]+)"', txt):
        assert op in names, op
    return tbl

def test_effects_parse():
    a = au.analyze_signal(np.random.randn(SR * 6).astype(np.float32) * 0.1, SR, 25.0)
    beats = [0.5, 1.0, 1.5, 2.0]
    gs = [
        fx.pulse_shape(a.curves["bass"], 25, 0, 6),
        fx.beat_flash(beats, 25, 0, 6),
        fx.eq_bars(a.spectrum, 25, 0, 6),
        fx.text_pops([{"text": "Привет", "start": 0.5, "end": 1.2}, {"text": 'say "hi"', "start": 1.2, "end": 2}],
                     25, 0, accent_words=["привет"]),
        fx.clip_zoom_shake(a.curves["bass"], beats, 25, 0, 6),
        fx.image_anim(50, "pop"), fx.image_anim(50, "slide_up"), fx.image_anim(50, "kenburns"),
    ]
    for g in gs:
        _check_graph(g)
    # offset shifts keyframes
    g = fx.beat_flash(beats, 25, 0, 6).offset(100)
    tbl = _check_graph(g)
    spl = [v for k, v in tbl["Tools"].items() if v["__kind"] == "BezierSpline"][0]
    assert min(spl["KeyFrames"].keys()) == 100

def test_decimate():
    v = list(np.linspace(0, 1, 100))
    k = fx.decimate(v, 0, 0.01)
    assert len(k) == 2 and k[-1] == (99, 1.0)

# ------------------------------------------------------------ fake Resolve
class FakeComp:
    def __init__(self): self.tools = {"MediaIn1", "MediaOut1"}; self.scripts = []
    def GetAttrs(self): return {"COMPN_GlobalStart": 0}
    def Execute(self, s):
        self.scripts.append(s)
        import re
        path = re.search(r"bmd.readfile\(\[\[(.+?)\]\]\)", s).group(1)
        tbl = lua_parse(open(path, encoding="utf-8").read())
        self.tools |= set(tbl["Tools"].keys())
    def FindTool(self, n): return object() if n in self.tools else None

class FakeItem:
    def __init__(self, name, start, end, mp=None):
        self.name, self.s, self.e, self.comps, self.mp, self.on = name, start, end, [], mp, True
        self.uid = f"it{id(self)}"
    def GetUniqueId(self): return self.uid
    def GetMediaPoolItem(self): return self.mp
    def GetClipEnabled(self): return self.on
    def SetClipEnabled(self, v): self.on = v; return True
    def GetName(self): return self.name
    def GetStart(self): return self.s
    def GetEnd(self): return self.e
    def GetFusionCompCount(self): return len(self.comps)
    def GetFusionCompByIndex(self, i): return self.comps[i - 1]
    def AddFusionComp(self): self.comps.append(FakeComp()); return self.comps[-1]

class FakeMPItem:
    def __init__(self, p): self.p = p
    def GetUniqueId(self): return f"mp{id(self)}"
    def GetClipProperty(self, k): return self.p
    def GetName(self): return os.path.basename(self.p)

class FakeFolder:
    def __init__(self, n): self.n, self.subs, self.clips = n, [], []
    def GetUniqueId(self): return f"bin{id(self)}"
    def GetName(self): return self.n
    def GetSubFolderList(self): return self.subs
    def GetClipList(self): return self.clips

class FakeTL:
    def __init__(self): self.tracks = {"video": [[FakeItem("shot.mov", 86400, 86400 + 250)]], "audio": [[]], "subtitle": []}
    name = "TL"
    def GetName(self): return self.name
    def GetUniqueId(self): return f"tl{id(self)}"
    def DeleteClips(self, its, ripple=False):
        for t in self.tracks["video"]: t[:] = [x for x in t if x not in its]
        return True
    def GetSetting(self, k): return "25"
    def GetStartFrame(self): return 86400
    def GetEndFrame(self): return 86400 + 300
    def GetTrackCount(self, k): return len(self.tracks[k])
    def GetTrackName(self, k, i): return f"{k}{i}"
    def GetItemListInTrack(self, k, i): return self.tracks[k][i - 1]
    def AddTrack(self, k): self.tracks[k].append([]); return True

class FakeMP:
    exclusive = False
    def __init__(self, tl): self.tl, self.root, self.cur = tl, FakeFolder("Master"), None
    def GetRootFolder(self): return self.root
    def AddSubFolder(self, parent, n): f = FakeFolder(n); parent.subs.append(f); return f
    def DeleteFolders(self, fs): self.root.subs = [x for x in self.root.subs if x not in fs]; return True
    def RelinkClips(self, clips, folder):  # like Resolve: by file name, only when the file is there
        for c in clips:
            f = os.path.join(folder, os.path.basename(c.p))
            if os.path.exists(f) and not getattr(c, "stuck", False): c.p = f
        return True
    def MoveClips(self, clips, to):
        def drop(f):
            f.clips = [c for c in f.clips if c not in clips]
            for x in f.subs: drop(x)
        drop(self.root); to.clips += clips; return True
    def SetCurrentFolder(self, f): self.cur = f; return True
    def GetCurrentFolder(self): return self.cur or self.root
    def ImportMedia(self, paths):
        items = [FakeMPItem(p) for p in paths]; self.cur.clips += items; return items
    def AppendToTimeline(self, infos):
        out = []
        for i in infos:
            it = FakeItem(i["mediaPoolItem"].GetName(), i["recordFrame"], i["recordFrame"] + i["endFrame"] - i["startFrame"] + (0 if self.exclusive else 1),
                          i["mediaPoolItem"])
            self.tl.tracks["video"][i["trackIndex"] - 1].append(it); out.append(it)
        return out

class FakeProject:
    def __init__(self): self.tl = FakeTL(); self.mp = FakeMP(self.tl); self.tls = [self.tl]
    name = "Proj"
    def GetName(self): return self.name
    def GetUniqueId(self): return f"pr{id(self)}"
    def GetTimelineCount(self): return len(self.tls)
    def GetTimelineByIndex(self, i): return self.tls[i - 1]
    def SetCurrentTimeline(self, t): self.tl = self.mp.tl = t; return True
    def GetCurrentTimeline(self): return self.tl
    def GetMediaPool(self): return self.mp
    def GetSetting(self, k): return {"timelineResolutionWidth": "1920", "timelineResolutionHeight": "1080", **self.__dict__.get("settings", {})}.get(k, "25")
    def SetSetting(self, k, v): self.__dict__.setdefault("settings", {})[k] = v; return True

class FakeResolve:
    def __init__(self): self.p = FakeProject()
    def GetProductName(self): return "DaVinci Resolve Studio"
    def GetVersionString(self): return "20.3"
    def GetProjectManager(self): return self
    def GetCurrentProject(self): return self.p

def test_server_flow():
    from amg import resolve_bridge as rb, server as srv
    fake = FakeResolve()
    rb._resolve = fake
    wav = make_track(os.path.join(tempfile.mkdtemp(), "song.wav"))
    r = srv.analyze_audio(path=wav, timeline_offset_sec=1.0)
    assert "error" not in r, r
    assert r["first_beats"][0] >= 1.0
    for res in [srv.add_pulse_shape(start_sec=1, end_sec=5),
                srv.add_beat_flash(events="beats"),
                srv.add_eq_bars(start_sec=2, end_sec=8),
                srv.add_text_pops([{"text": "БАС", "start": 2, "end": 3}]),
                srv.add_clip_zoom_shake(clip_track=1, at_sec=2)]:
        assert "error" not in res, res
    st = srv.resolve_status(); assert st["fps"] == 25.0
    info = srv.timeline_info(); assert len([t for t in info["tracks"] if t["type"] == "video"]) == 5
    img = os.path.join(tempfile.mkdtemp(), "sunset beach.png"); open(img, "wb").write(rb._transparent_png(4, 4))
    found = srv.find_images("beach", sources=["local"], folders=[os.path.dirname(img)])
    assert found["results"][0]["path"] == img
    res = srv.place_image(img, at_sec=3, duration_sec=2, animation="pop", keyword="beach")
    assert "error" not in res and res["start_sec"] == 3.0, res
    ev = srv.get_audio_events("downbeats", 0, 6); assert ev["count"] >= 1

def test_exec_scripts_are_valid_lua():
    from lupa import LuaRuntime
    from amg import resolve_bridge as rb, server as srv
    rb._resolve = FakeResolve()
    wav = make_track(os.path.join(tempfile.mkdtemp(), "s.wav"))
    srv.analyze_audio(path=wav)
    srv.add_clip_zoom_shake(clip_track=1, at_sec=1)
    srv.add_beat_flash()
    L = LuaRuntime()
    comps = [c for t in rb.timeline().tracks["video"] for it in t for c in it.comps]
    for c in comps:
        for s in c.scripts:
            ok = L.eval("function(s) local f, e = load(s); return e end")(s)
            assert ok is None, ok

def test_tools_registered():
    import asyncio
    from amg import server as srv
    tools = asyncio.run(srv.mcp.list_tools())
    names = {t.name for t in tools}
    assert {"analyze_audio", "add_pulse_shape", "place_image", "find_images"} <= names

def test_explainer_templates_parse():
    from amg import explainer as ex, brand
    kit = brand.load(os.environ["AMG_WORK_DIR"])
    fr = ex.Frame(1080, 1920, 30.0, t_clip=2.0)
    gs = [
        ex.caption_pill(fr, kit, "Don't wait until it's too late. Let's rebuild your credit together today",
                        3, 6, highlight=["too", "late."]),
        ex.caption_pill(fr, kit, "Привет", 2, 4, style="accent"),
        ex.caption_pill(fr, kit, "plain", 2, 4, style="plain"),
        ex.list_items(fr, kit, [{"text": "Late payments", "start": 3}, {"text": "Collections", "start": 3.8},
                                {"text": "Bankruptcy", "start": 4.2}], 6),
        ex.big_word(fr, kit, "Denied", 2, 4),
        ex.lower_third(fr, kit, "Oleksandr", "Video editor", 2, 5),
        ex.counter(fr, kit, 12500, 2, 5, label="подписчиков", suffix="+"),
        ex.focus_brackets(fr, kit, 2, 3),
        ex.headline(fr, kit, "Nobody cares what you", "sell", 2, 5),
        ex.caption_pill(fr, brand.load(os.environ["AMG_WORK_DIR"], "dark_neon"), "glass card", 2, 5, style="glass", float_px=8),
        ex.speaker_card(fr, kit, 10, t_in=3, t_out=8),
        ex.speaker_card(fr, kit, 10),
        ex.punch_in(fr, 3, 5),
        ex.focus_blur(fr, 3, 5),
    ]
    for g in gs:
        _check_graph(g)
    g = ex.counter(fr, kit, 100, 2, 5).offset(500)
    assert "__OFF__" not in g.setting_text() and "500 +" in g.setting_text()
    assert "__OFF__" not in ex.counter(fr, kit, 100, 2, 5).setting_text()

def test_counter_expression_runs_in_lua():
    from lupa import LuaRuntime
    from amg import explainer as ex, brand
    kit = brand.load(os.environ["AMG_WORK_DIR"])
    g = ex.counter(ex.Frame(1080, 1920, 30.0), kit, 12500.5, 0, 5, decimals=0, prefix="$")
    tbl = lua_parse(g.setting_text())
    num = [v for k, v in tbl["Tools"].items() if "_Num" in k][0]
    expr = num["Inputs"]["StyledText"]["Expression"]
    L = LuaRuntime()
    f = L.eval("function(src, t) local fn = load('local time = ...; ' .. src:sub(2)); "
               "Text = function(s) return s end; return fn(t) end")
    assert f(expr, 100) == "$12 500" or f(expr, 100) == "$12 501", f(expr, 100)
    assert f(expr, 0) == "$0"

def test_brand_save_and_activate():
    from amg import brand
    d = os.environ["AMG_WORK_DIR"]
    brand.save(d, "client a", {"colors": {"accent": "#ff0000"}, "fonts": {"sans": {"family": "Inter", "style": "Bold"}}})
    k = brand.activate(d, "client a")
    assert k["colors"]["accent"] == "#ff0000" and k["colors"]["surface"] == "#121214"
    assert brand.load(d)["fonts"]["sans"]["family"] == "Inter"
    assert "client a" in brand.list_brands(d)

def test_server_explainer_flow():
    from amg import resolve_bridge as rb, server as srv
    rb._resolve = FakeResolve()
    calls = [
        srv.brand_save("client b", {"colors": {"accent": "#00ff88"}}),
        srv.brand_show(),
        srv.eg_caption("Don't wait until it's too late", 1, 3, highlight=["late"], renderer="fusion"),
        srv.eg_list([{"text": "Car", "start": 1}, {"text": "Home", "start": 1.5}], 4, renderer="fusion"),
        srv.eg_big_word("Denied", 0, 2, renderer="fusion"),
        srv.eg_lower_third("Олександр", "Монтажёр", 2, 5, renderer="fusion"),
        srv.eg_counter(12500, 3, 6, prefix="$", renderer="fusion"),
        srv.eg_focus_brackets(1, 2, renderer="fusion"),
        srv.eg_headline("Nobody cares what you", "sell", 1, 4, keyword_sec=2, renderer="fusion"),
        srv.brand_save("neon client", {"colors": {"accent": "#ff00ff"}}, base="dark_neon"),
        srv.eg_caption("glass", 1, 3, style="glass", float_px=8, renderer="fusion"),
        srv.eg_speaker_card(1, 0.5, start_sec=1, end_sec=7),
        srv.eg_punch_in(2, 4),
        srv.eg_focus_blur(2, 4),
        srv.list_fonts("x"),
    ]
    for c in calls:
        assert "error" not in c, c
    assert calls[1]["kit"]["colors"]["accent"] == "#00ff88"
    # clip effects chained into the same comp of the speaker clip
    clip = rb.timeline().tracks["video"][0][0]
    assert len(clip.comps) == 1 and len(clip.comps[0].scripts) == 3

def test_stream_json_parser():
    from amg import engines
    class E: session_id = None
    e = E()
    lines = [
        json.dumps({"type": "system", "subtype": "init", "session_id": "s1"}),
        json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "Ок"},
                    {"type": "tool_use", "name": "mcp__resolve-motion__eg_caption", "input": {"text": "x"}}]}}),
        json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "is_error": False}]}}),
        "garbage",
        json.dumps({"type": "result", "session_id": "s2", "total_cost_usd": 0.01, "is_error": False}),
    ]
    evs = list(engines.parse_stream_json(lines, e))
    assert [x["type"] for x in evs] == ["text", "tool", "tool_result", "done"]
    assert evs[1]["name"] == "eg_caption" and e.session_id == "s2"

def test_subscription_command(tmp_path=None):
    from amg import engines
    d = tempfile.mkdtemp()
    eng = engines.SubscriptionEngine(d, python="/usr/bin/python3", model="sonnet")
    engines.find_claude = lambda: "/usr/local/bin/claude"
    eng.session_id = "abc"
    cmd = eng.command("сделай", ["/x/a.png"])
    assert cmd[0] == "/usr/local/bin/claude" and "--resume" in cmd and "abc" in cmd and "sonnet" in cmd
    assert "/x/a.png" in cmd[2]
    cfg = json.load(open(eng.mcp_config))
    assert cfg["mcpServers"]["resolve-motion"]["args"] == ["-m", "amg.server"]

def test_api_engine_tools_and_loop():
    from amg import engines, resolve_bridge as rb
    rb._resolve = FakeResolve()
    tools, funcs = engines.ApiEngine._load_tools()
    names = [t["name"] for t in tools]
    assert names == sorted(names) and "eg_caption" in names
    # fake client: first a tool call, then a final answer
    class B:
        def __init__(self, **k): self.__dict__.update(k)
    class Resp:
        def __init__(self, content, stop):
            self.content, self.stop_reason = content, stop
            self.usage = B(input_tokens=100, output_tokens=20, cache_read_input_tokens=50, cache_creation_input_tokens=0)
    seq = [Resp([B(type="text", text="ставлю"), B(type="tool_use", id="t1", name="brand_show", input={})], "tool_use"),
           Resp([B(type="text", text="готово")], "end_turn")]
    calls = []
    class Msgs:
        def create(self, **kw): calls.append(kw); return seq[len(calls) - 1]
    eng = engines.ApiEngine.__new__(engines.ApiEngine)
    eng.client = B(beta=B(messages=Msgs())); eng.model = "claude-opus-5-5"; eng.effort = "medium"
    eng.messages = []; eng._cancel = False; eng.tools, eng.funcs = tools, funcs
    evs = list(eng.run("привет", []))
    assert [e["type"] for e in evs] == ["text", "tool", "tool_result", "text", "done"]
    assert evs[2]["error"] is False and evs[-1]["cost_usd"] > 0
    assert calls[0]["fallbacks"] == "default" and calls[0]["cache_control"] == {"type": "ephemeral"}
    assert eng.messages[2]["content"][0]["type"] == "tool_result" and eng.messages[2]["role"] == "user"

def test_panel_server_endpoints():
    import threading, urllib.request, subprocess
    from http.server import ThreadingHTTPServer
    from amg import panel_server as ps, resolve_bridge as rb
    rb._resolve = FakeResolve()
    class FakeEngine:
        def run(self, msg, refs):
            yield {"type": "text", "text": "эхо: " + msg + " " + str(len(refs))}
            yield {"type": "done"}
        def reset(self): pass
        def cancel(self): pass
    ps.SESSION.get_engine = lambda s: FakeEngine()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), ps.Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    def req(path, data=None, raw=False):
        body = data if raw else (json.dumps(data).encode() if data is not None else None)
        r = urllib.request.urlopen(urllib.request.Request(base + path, data=body, method="POST" if body is not None else "GET"))
        return r.read().decode()
    assert "Resolve Motion" in req("/")
    # every tool file is loaded by the page; only files of these two folders are served
    for n in os.listdir(os.path.join(os.path.dirname(ps.__file__), "panel", "tools")):
        assert not n.endswith(".js") or (f'<script src="/tools/{n}"></script>' in req("/") and "Hub.tool(" in req(f"/tools/{n}"))
    assert urllib.request.urlopen(base + "/fonts/InstrumentSans-400.woff2").headers["Content-Type"] == "font/woff2"
    for bad in ("/tools/nope.js", "/tools/..%2Findex.html", "/fonts/../index.html"):
        try:
            urllib.request.urlopen(base + bad); assert False, bad
        except urllib.error.HTTPError as e:
            assert e.code == 404
    # nothing works, and nothing is written, before a project is open
    assert json.loads(req("/api/drafts"))["drafts"] == []
    try:
        req("/api/chat", {"message": "x"}); assert False
    except urllib.error.HTTPError as e:
        assert "project" in e.read().decode()
    mine = tempfile.mkdtemp()
    pr = json.loads(req("/api/project_create", {"folder": mine, "name": "Panel"}))["project"]
    assert pr["name"] == "Panel" and pr["folder"] == mine
    assert json.loads(req("/api/project_create", {"folder": mine}))["exists"]
    st = json.loads(req("/api/status")); assert st["resolve"]["fps"] == 25.0
    # image upload
    png = rb._transparent_png(8, 8)
    up = json.loads(req("/api/upload?name=ref.png", png, raw=True)); assert os.path.exists(up["preview"])
    assert os.sep + "references" + os.sep in up["preview"]
    # video upload -> frame sheet
    vid = os.path.join(tempfile.mkdtemp(), "clip.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x568:rate=10", "-t", "3", vid], check=True)
    upv = json.loads(req("/api/upload?name=clip.mp4", open(vid, "rb").read(), raw=True))
    assert upv["kind"] == "video" and upv["preview"].endswith("_frames.jpg") and os.path.exists(upv["preview"])
    lib = json.loads(req("/api/refs"))["refs"]; assert {r["id"] for r in lib} >= {up["id"], upv["id"]}
    assert urllib.request.urlopen(base + "/api/file?path=" + urllib.parse.quote(up["preview"])).status == 200
    try:
        urllib.request.urlopen(base + "/api/file?path=/etc/hosts"); assert False
    except urllib.error.HTTPError:
        pass
    # settings hide key
    s = json.loads(req("/api/settings", {"engine": "api", "api_key": "sk-ant-secret1234"}))
    assert s["settings"]["api_key"].endswith("1234") and "secret" not in s["settings"]["api_key"]
    # brand save
    b = json.loads(req("/api/brand", {"name": "panel test", "settings": {"colors": {"accent": "#123456"}}}))
    assert b["kit"]["colors"]["accent"] == "#123456"
    # chat + SSE; refs outside REFS_DIR are dropped
    job = json.loads(req("/api/chat", {"message": "тест", "refs": [up["id"], "/etc/passwd"]}))["job"]
    stream = urllib.request.urlopen(base + "/api/stream?job=" + job).read().decode()
    assert "эхо: тест" in stream and "Images the user attached" in stream and '"end"' in stream
    log = json.loads(req("/api/chat_log"))["chat"]
    assert log[0]["role"] == "me" and log[0]["text"].startswith("тест\n📎") and log[1]["text"].startswith("эхо")
    assert json.loads(req("/api/status"))["project"]["name"] == "Panel"
    assert [p["active"] for p in json.loads(req("/api/projects"))["projects"] if p["id"] == pr["id"]] == [True]
    json.loads(req("/api/project_remove", {"id": pr["id"]}))
    assert json.loads(req("/api/status"))["project"] is None and os.path.exists(os.path.join(mine, "references"))
    del ps.SESSION.get_engine
    srv.shutdown()


def test_remotion_tools_place_clips(monkeypatch=None):
    """eg_* tools render via Remotion (mocked here) and place the .mov on a new track."""
    from amg import resolve_bridge as rb, server as srv, remotion_render as rr
    rb._resolve = FakeResolve(); _final_mode()
    seen = []
    def fake_render(template, props, kit, w, h, fps, dur, out, timeout=900):
        seen.append((template, props, dur)); os.makedirs(os.path.dirname(out), exist_ok=True)
        open(out, "wb").write(b"mov"); return out
    orig = rr.render_clip
    rr.render_clip = fake_render
    try:
        r1 = srv.eg_headline("Nobody cares what you", "sell", 2, 5, keyword_sec=2.6, renderer="remotion")
        r2 = srv.eg_list([{"text": "A", "start": 3}, {"text": "B", "start": 3.5}], 6, renderer="remotion")
        img = os.path.join(tempfile.mkdtemp(), "pic.png"); open(img, "wb").write(rb._transparent_png(4, 4))
        r3 = srv.eg_image_card(img, 1, 3, frame="polaroid", renderer="remotion")
        r4 = srv.eg_caption("hi there", 1, 2, highlight=["hi"], highlight_style="marker", renderer="remotion")
    finally:
        rr.render_clip = orig
    for r in (r1, r2, r3, r4):
        assert "error" not in r and r["renderer"] == "remotion", r
    assert seen[0][0] == "Headline" and abs(seen[0][1]["keywordSec"] - 0.6) < 1e-6 and abs(seen[0][2] - 3) < 1e-6
    assert seen[1][1]["items"][0]["start"] == 0.05 and seen[1][1]["items"][1]["start"] == 0.55
    assert seen[2][1]["src"].startswith("cache/")
    assert r1["start_sec"] == 2.0 and abs(r1["end_sec"] - 5.0) < 0.05


def test_remotion_real_still():
    """Real Remotion render of one frame (skipped when node/remotion/browser are missing)."""
    import shutil
    from amg import remotion_render as rr, brand
    if not os.path.exists(os.path.join(rr.REMOTION_DIR, "node_modules", ".bin", "remotion")):
        return
    br = "/opt/pw-browsers/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell"
    if os.path.exists(br):
        os.environ["AMG_BROWSER_EXECUTABLE"] = br
    kit = brand.load(os.environ["AMG_WORK_DIR"], "editorial_red")
    out = os.path.join(tempfile.mkdtemp(), "c.png")
    rr.render_still("Caption", {"text": "Проверка шрифта", "highlight": ["шрифта"]}, kit, 540, 960, 30, 2.0, 1.0, out)
    from PIL import Image
    a = np.array(Image.open(out).convert("RGBA"))
    assert a.shape == (960, 540, 4)
    assert a[..., 3].max() == 255 and a[0, 0, 3] == 0   # opaque pill, transparent corners


def test_hyperframes_engine():
    """auto -> HyperFrames for its templates, Remotion for the rest; real HF render if CLI exists."""
    from amg import resolve_bridge as rb, server as srv, remotion_render as rr, hyperframes_render as hfr
    rb._resolve = FakeResolve(); _final_mode()
    seen = []
    def fake(engine):
        def f(template, props, kit, w, h, fps, dur, out, timeout=900):
            seen.append((engine, template)); os.makedirs(os.path.dirname(out), exist_ok=True)
            open(out, "wb").write(b"mov"); return out
        return f
    o1, o2 = rr.render_clip, hfr.render_clip
    rr.render_clip, hfr.render_clip = fake("remotion"), fake("hyperframes")
    try:
        a = srv.eg_caption("hi there", 1, 2)
        b = srv.eg_stack("top", "bottom", 1, 3)
        c = srv.eg_counter(100, 1, 3)
        d = srv.eg_kinetic([{"text": "go", "start": 5.2}], 5, 6)
    finally:
        rr.render_clip, hfr.render_clip = o1, o2
    assert [x["renderer"] for x in (a, b, c, d)] == ["hyperframes", "hyperframes", "remotion", "hyperframes"], (a, b, c, d)
    kit = __import__("amg.brand", fromlist=["x"]).DEFAULT
    dest = hfr.build_project("Caption", {"text": "Hello world", "highlight": ["world"]}, kit, 540, 960, 1.0,
                             tempfile.mkdtemp())
    html = open(os.path.join(dest, "index.html"), encoding="utf-8").read()
    assert 'data-composition-id="main"' in html and "window.P" in html
    try:
        hfr._bin()
    except hfr.RenderError:
        return
    if not os.environ.get("AMG_BROWSER_EXECUTABLE") and not os.path.exists(os.path.expanduser("~/.cache/hyperframes")):
        return
    out = os.path.join(tempfile.mkdtemp(), "c.mov")
    hfr.render_clip("Stack", {"top": "A b", "bottom": "C d"}, kit, 540, 960, 30, 1.0, out)
    assert os.path.getsize(out) > 1000


def test_drafts_preview_flow():
    """Preview mode: eg_* makes a draft (with still), update/delete, render_drafts places clips."""
    from amg import resolve_bridge as rb, server as srv, drafts, hyperframes_render as hfr, remotion_render as rr
    rb._resolve = FakeResolve()
    orig = srv._panel_setting
    srv._panel_setting = lambda k, d: True if k == "preview_first" else ("hyperframes" if k == "motion_engine" else d)
    stills, clips = [], []
    def fake_still(template, props, kit, w, h, *a):
        out = a[-1]; stills.append((template, dict(props)))
        from PIL import Image; Image.new("RGBA", (w, h), (0, 0, 0, 0)).save(out); return out
    def fake_clip(template, props, kit, w, h, fps, dur, out, timeout=900):
        clips.append(template); os.makedirs(os.path.dirname(out), exist_ok=True); open(out, "wb").write(b"m"); return out
    o = (hfr.render_still, hfr.render_clip, rr.render_still, rr.render_clip)
    hfr.render_still, hfr.render_clip, rr.render_still, rr.render_clip = fake_still, fake_clip, fake_still, fake_clip
    try:
        _wipe()
        a = srv.eg_caption("hello world", 1, 3)
        b = srv.eg_stack("top", "bottom", 4, 6)
        assert a.get("draft") and b.get("draft") and not clips, (a, b)
        ds = srv.list_drafts()["drafts"]; assert [d["template"] for d in ds] == ["Caption", "Stack"]
        assert all(d["preview"] and os.path.exists(d["preview"]) for d in ds)
        u = srv.update_draft(a["draft"], {"text": "changed"}); assert u["props"]["text"] == "changed"
        assert stills[-1][1]["text"] == "changed"
        srv.delete_draft(b["draft"])
        r = srv.render_drafts()["results"]
        assert len(r) == 1 and r[0]["ok"] and clips == ["Caption"]
        assert [d["state"] for d in drafts.with_state()] == ["rendered"] and drafts.clear() == 0
    finally:
        hfr.render_still, hfr.render_clip, rr.render_still, rr.render_clip = o
        srv._panel_setting = orig


def test_reel_layout_subtitles():
    """Auto y avoids the face and other graphics; copy_reel_style switches drafts; subtitles hide under graphics."""
    from amg import resolve_bridge as rb, server as srv, drafts, hyperframes_render as hfr, remotion_render as rr
    rb._resolve = FakeResolve()
    orig = (srv._panel_setting, srv._set_panel_setting)
    st = {"preview_first": True, "motion_engine": "hyperframes", "look": "clean"}
    srv._panel_setting = lambda k, d: st.get(k, d)
    srv._set_panel_setting = lambda k, v: st.__setitem__(k, v)
    def fake_still(template, props, kit, w, h, *a):
        out = a[-1]
        from PIL import Image; Image.new("RGBA", (w, h), (0, 0, 0, 0)).save(out); return out
    o = (hfr.render_still, rr.render_still)
    hfr.render_still = rr.render_still = fake_still
    try:
        _wipe()
        srv.set_face_zone(0.75, 0.95)
        a = srv.eg_caption("hello world", 1, 3)
        b = srv.eg_stack("top", "bottom", 2, 4)
        ds = {d["id"]: d for d in drafts.load()}
        ya, yb = ds[a["draft"]]["props"]["y"], ds[b["draft"]]["props"]["y"]
        assert ya < 0.75 and abs(ya - yb) > 0.15, (ya, yb)
        r = srv.copy_reel_style({"textFont": "Montserrat", "box": "pill", "accent": "#00FF88"}, base="clean")
        assert r["ok"] and st["look"] == "reel"
        assert all(d["props"]["look"] == "reel" and d["props"]["reel"]["theme"]["box"] == "pill" for d in drafts.load())
        import json as _j
        with open(os.path.join(rb.project_paths()["previews"], "words.json"), "w") as fh:
            _j.dump([{"word": w, "start": i * 0.5, "end": i * 0.5 + 0.4} for i, w in enumerate("one two three four five six seven".split())], fh)
        sub = srv.eg_subtitles()
        d = next(x for x in drafts.load() if x["template"] == "Subtitles")
        assert len(d["props"]["chunks"]) >= 2 and d["props"]["look"] == "reel"
        assert d["props"]["hide"], d["props"]
        k = hfr.apply_look({"fonts": {"sans": {"family": "X"}}}, "reel", {"base": "clean", "theme": {"textFont": "Montserrat"}})
        assert k["fonts"]["sans"]["family"] == "Montserrat"
    finally:
        hfr.render_still, rr.render_still = o
        srv._panel_setting, srv._set_panel_setting = orig
        _wipe()


# ----------------------------------------------------------------- projects
def _fakes():
    """Fake renderers writing small files; returns (rendered templates, restore function)."""
    from amg import hyperframes_render as hfr, remotion_render as rr, server as srv
    done = []
    def still(template, props, kit, w, h, *a):
        from PIL import Image; Image.new("RGBA", (w, h), (0, 0, 0, 0)).save(a[-1]); return a[-1]
    def clip(template, props, kit, w, h, fps, dur, out, timeout=900):
        done.append(props.get("text")); open(out, "wb").write(b"m"); return out
    old = (hfr.render_still, hfr.render_clip, rr.render_still, rr.render_clip, srv._panel_setting)
    hfr.render_still = rr.render_still = still
    hfr.render_clip = rr.render_clip = clip
    srv._panel_setting = lambda k, d: d
    def restore():
        hfr.render_still, hfr.render_clip, rr.render_still, rr.render_clip, srv._panel_setting = old
        from amg import projects
        cur = projects.active()
        if cur: projects.remove(cur["id"])
    return done, restore


def test_project_folder_is_used_directly():
    from amg import projects, resolve_bridge as rb, server as srv
    rb._resolve = FakeResolve(); rb._resolve.p.name = "#46_ JohnSmith_FitLab_2026"
    _, restore = _fakes()
    try:
        d = os.path.join(tempfile.mkdtemp(), "14-01-2027"); os.makedirs(d)
        p = projects.create(d)
        assert p["name"] == "TL" and rb.project_paths()["root"] == d
        a = srv.eg_caption("hi", 1, 2); r = srv.render_drafts()["results"][0]
        assert a["draft"] and os.path.dirname(r["file"]) == os.path.join(d, "renders"), r
        assert sorted(os.listdir(d)) == [".motion", "assets", "references", "renders"]
        for bad in ("", "/", "~", rb.WORK_DIR, d):
            try:
                projects.create(bad); assert False, bad
            except projects.ProjectError:
                pass
        # the folder disappears (disk unplugged): an error, not files somewhere else
        os.rename(d, d + "_moved")
        assert "not found" in srv.project_folder()["error"] and not os.path.exists(d)
        # opened from its new place: same project, paths follow
        q = projects.open_folder(d + "_moved")
        assert q["id"] == p["id"] and len(projects.known_folders()) == len(set(projects.known_folders()))
        ds = srv.list_drafts()["drafts"]
        assert ds[0]["preview"].startswith(d + "_moved") and os.path.exists(ds[0]["preview"])
    finally:
        restore()


def test_own_folder_structure_is_respected():
    from amg import projects, resolve_bridge as rb, server as srv
    rb._resolve = FakeResolve(); _, restore = _fakes()
    try:
        d = os.path.join(tempfile.mkdtemp(), "client"); mine = ["00_ADMIN", "01_VIDEO", "04_GRAPHICS"]
        for n in mine: os.makedirs(os.path.join(d, n))
        projects.create(d); srv.eg_caption("hi", 1, 2); r = srv.render_drafts()["results"][0]
        assert os.path.dirname(r["file"]) == os.path.join(d, "04_GRAPHICS", "TL"), r
        assert sorted(os.listdir(d)) == mine and os.path.exists(os.path.join(d, "00_ADMIN", "Hub", "project.json")) and sorted(os.listdir(os.path.dirname(r["file"])))[1:] == ["icons", "images"]
        it = lambda *a: type("I", (), {"GetMediaPoolItem": lambda s: FakeMPItem(os.path.join(d, *a))})()
        assert rb._is_ours(it("04_GRAPHICS", "TL", os.path.basename(r["file"]))) and rb._is_ours(it("04_GRAPHICS", "TL", "images", "a.png"))
        assert not rb._is_ours(it("04_GRAPHICS", "TITLES", "logo.mov")) and not rb._is_ours(it("01_VIDEO", "A001.mov"))
    finally:
        restore()


def test_bin_named_after_timeline():
    from amg import projects, resolve_bridge as rb
    rb._resolve = FakeResolve(); mp = rb.project().GetMediaPool(); tl = rb.timeline()
    _, restore = _fakes()
    try:
        projects.create(tempfile.mkdtemp())
        tl.name = "Reel 1/2"
        mine = mp.AddSubFolder(mp.root, "My footage"); mp.SetCurrentFolder(mine)
        rb.import_media(["/a.mov"])
        assert [f.n for f in mp.root.subs] == ["My footage", "Reel 1/2"] and mp.cur is mine
        tl.name = "Reel final"  # renamed timeline: same bin
        rb.import_media(["/b.mov"])
        assert len(mp.root.subs) == 2 and len(mp.root.subs[1].clips) == 2
        projects.remove(projects.active()["id"])
        existing = mp.AddSubFolder(mp.root, "Reel final")
        rb.import_media(["/c.mov"])
        assert [c.p for c in existing.clips] == ["/c.mov"]
        mp.root.subs.clear(); video = mp.AddSubFolder(mp.root, "01_VIDEO"); mp.AddSubFolder(video, "A_ROLL")
        g = mp.AddSubFolder(mp.root, "04_GRAPHICS"); mp.AddSubFolder(g, "TITLES")  # the user's own structure
        rb.import_media(["/d.mov"]); rb.import_media(["/e.mov"])
        assert [f.n for f in mp.root.subs] == ["01_VIDEO", "04_GRAPHICS"] and [f.n for f in g.subs] == ["TITLES", "Reel final"]
        assert len(g.subs[1].clips) == 2
    finally:
        restore()


def test_rendered_graphic_is_replaced_in_place():
    from amg import projects, resolve_bridge as rb, server as srv, drafts
    rb._resolve = FakeResolve(); tl = rb.timeline()
    done, restore = _fakes()
    video = lambda: [(i, x) for i, t in enumerate(tl.tracks["video"], 1) for x in t if x.name != "shot.mov"]
    try:
        projects.create(tempfile.mkdtemp())
        did = srv.eg_caption("one", 1, 2)["draft"]
        srv.render_drafts(); (track, clip), = video()
        assert srv.render_drafts()["results"] == []
        clip.s += 50; clip.e += 50  # moved by 2 s in Resolve: followed, no re-render
        d, = srv.list_drafts()["drafts"]; assert (d["state"], d["t0"], d["t1"]) == ("rendered", 3.0, 4.0)
        srv.update_draft(did, {"text": "two"})
        assert srv.list_drafts()["drafts"][0]["state"] == "changed"
        r, = srv.render_drafts()["results"]
        (track2, new), = video()
        assert r["replaced"] and done == ["one", "two"] and track2 == track and new is not clip and new.s == clip.s
        # a failed placement puts the old clip back
        srv.update_draft(did, {"text": "three"})
        orig, calls = rb.place_clip, []
        def flaky(*a, **k):
            calls.append(a)
            if len(calls) == 1: raise rb.ResolveError("locked")
            return orig(*a, **k)
        rb.place_clip = flaky
        try:
            assert "locked" in srv.render_drafts()["results"][0]["error"]
        finally:
            rb.place_clip = orig
        (_, back), = video(); assert back.name == new.name and back.s == new.s
        assert srv.list_drafts()["drafts"][0]["state"] == "changed"
        # deleted in Resolve: stays in the list, not brought back by Render all
        tl.DeleteClips([back]); assert srv.list_drafts()["drafts"][0]["state"] == "removed"
        assert srv.render_drafts()["results"] == [] and not video()
        drafts.patch(did, placed=None, removed=None)
        srv.render_drafts(); assert len(video()) == 1
        srv.delete_draft(did); assert not video() and not drafts.load()
    finally:
        restore()


def test_wrong_timeline_is_never_touched():
    from amg import projects, resolve_bridge as rb, server as srv
    rb._resolve = FakeResolve(); p = rb.project(); first = p.tl
    done, restore = _fakes()
    try:
        projects.create(tempfile.mkdtemp())
        srv.eg_caption("one", 1, 2); srv.render_drafts()
        other = FakeTL(); other.name = "Other"; p.tls.append(other); p.SetCurrentTimeline(other)
        srv.update_draft(srv.list_drafts()["drafts"][0]["id"], {"text": "two"})
        assert "belongs to timeline" in srv.render_drafts()["error"] and len(other.tracks["video"]) == 1
        assert srv.resolve_status()["motion_project"]["matches"] is False
        assert projects.switch_to_timeline() and p.tl is first and projects.target_state()["ok"]
        p.SetCurrentTimeline(other); projects.link_current()  # "Use this timeline"
        srv.render_drafts()
        assert len(other.tracks["video"]) == 2 and len(first.tracks["video"]) == 2  # original clip untouched
        first.name = "Renamed"; other.name = "Renamed too"; assert projects.target_state()["ok"]
    finally:
        restore()


def test_footage_in_project_folder_is_not_ours():
    from amg import projects, resolve_bridge as rb
    rb._resolve = FakeResolve(); tl = rb.timeline()
    _, restore = _fakes()
    try:
        d = tempfile.mkdtemp(); projects.create(d)
        it = lambda *p: FakeItem("x", 86400, 86500, FakeMPItem(os.path.join(d, *p)))
        assert not rb._is_ours(it("camera", "A001.mov")) and not rb._is_ours(it("renders", "final_v2.mov"))
        assert rb._is_ours(it("renders", "Caption_1766350000000.mov")) and rb._is_ours(it("assets", "images", "a.png"))
        tl.tracks["video"].append([it("camera", "A001.mov")])
        assert rb.free_track(0, 1) == 3
    finally:
        restore()


def test_legacy_and_duplicate():
    from amg import projects, resolve_bridge as rb, server as srv, drafts
    rb._resolve = FakeResolve()
    _, restore = _fakes()
    try:
        a = srv.eg_caption("old", 1, 2)  # no project open: the pre-0.0.10 folder layout
        old = rb.project_paths()["root"]; assert os.path.basename(old) == "Proj"
        n = len(drafts.load())
        leg = next(p for p in projects.listing() if p.get("legacy") and p["folder"] == old)
        assert leg["graphics"] == n and leg["thumb"] and leg["name"] == "Proj"
        p = projects.open_project(leg["id"])
        assert p["previews"] == "previews" and len(drafts.load()) == n and projects.target_state()["ok"]
        srv.render_drafts()
        dst = tempfile.mkdtemp()
        q = projects.duplicate(p["id"], dst, "Copy")
        ds = drafts.with_state()
        assert q["name"] == "Copy" and len(ds) == n and {d["state"] for d in ds} == {"draft"}
        mine = next(d for d in ds if d["id"] == a["draft"])
        assert mine["preview"].startswith(os.path.join(dst, ".motion", "previews")) and os.path.exists(mine["preview"])
        assert os.listdir(os.path.join(dst, "renders")) == []
        projects.remove(p["id"]); assert os.path.exists(old)
        assert all(x["folder"] != old for x in projects.listing())
    finally:
        restore()


def test_chat_is_restored_with_project():
    from amg import engines, panel_server as ps, projects, resolve_bridge as rb
    rb._resolve = FakeResolve()
    _, restore = _fakes()
    try:
        a = projects.create(tempfile.mkdtemp(), "A")
        eng = engines.SubscriptionEngine(tempfile.mkdtemp()); ps.SESSION.engine = eng
        projects.chat_add("me", "make a hook"); projects.chat_add("ai", "done"); projects.update(session_id="s1", session_engine="subscription")
        ps.switch_project(lambda: projects.create(tempfile.mkdtemp(), "B")); assert eng.session_id is None and projects.chat() == []
        ps.switch_project(lambda: projects.open_project(a["id"])); assert eng.session_id == "s1"
        # Claude Code no longer has the conversation: one silent retry with the saved chat
        fake = os.path.join(tempfile.mkdtemp(), "claude")
        with open(fake, "w") as fh:
            fh.write(f"""#!{sys.executable}
import json, sys
if "--resume" in sys.argv:
    sys.stderr.write("No conversation found with session ID: s1"); sys.exit(1)
print(json.dumps({{"type": "system", "session_id": "s2"}}))
print(json.dumps({{"type": "assistant", "message": {{"content": [{{"type": "text", "text": sys.argv[2]}}]}}}}))
print(json.dumps({{"type": "result", "session_id": "s2"}}))
""")
        os.chmod(fake, 0o755)
        orig, engines.find_claude = engines.find_claude, lambda: fake
        try:
            evs = list(eng.run("again", []))
        finally:
            engines.find_claude = orig
        assert [e["type"] for e in evs] == ["text", "done"] and "make a hook" in evs[0]["text"] and eng.session_id == "s2"
        ps.SESSION.busy = True
        try:
            ps.switch_project(lambda: projects.open_project(a["id"])); assert False
        except projects.ProjectError:
            pass
        finally:
            ps.SESSION.busy = False
        projects.chat_new(); assert projects.chat() == [] and projects.active()["session_id"] is None
    finally:
        ps.SESSION.engine = None
        restore()


def test_preview_video_hides_own_graphics():
    from amg import projects, resolve_bridge as rb, server as srv
    rb._resolve = FakeResolve(); tl = rb.timeline()
    _, restore = _fakes(); orig = rb.render_timeline_proxy
    try:
        projects.create(tempfile.mkdtemp())
        srv.eg_caption("one", 1, 2); srv.render_drafts(); clip = tl.tracks["video"][-1][0]
        seen = []
        rb.render_timeline_proxy = lambda d: seen.append(clip.on) or "/x.mp4"
        assert srv.render_clean_proxy("/tmp") == ("/x.mp4", False) and seen == [False] and clip.on
        srv.eg_caption("two", 3, 4); srv.render_drafts()  # only one of two clips can be hidden: none is
        second = next(x for t in tl.tracks["video"] for x in t if x.s == 86400 + 75)
        second.SetClipEnabled = lambda v: False
        assert srv.render_clean_proxy("/tmp") == ("/x.mp4", True) and seen[-1] is True and clip.on
        def boom(d): raise rb.ResolveError("render failed")
        rb.render_timeline_proxy = boom
        try:
            srv.render_clean_proxy("/tmp"); assert False
        except rb.ResolveError:
            assert clip.on
    finally:
        rb.render_timeline_proxy = orig
        restore()


def test_saved_transcript_is_reused():
    from amg import projects, resolve_bridge as rb, server as srv, transcribe
    rb._resolve = FakeResolve(); tl = rb.timeline()
    _, restore = _fakes(); orig = (transcribe.words, rb.render_timeline_audio); runs = []
    transcribe.words = lambda *a: runs.append(1) or [{"word": w, "start": i, "end": i + .5} for i, w in enumerate("a b c d".split())]
    rb.render_timeline_audio = lambda: "/x.wav"
    try:
        projects.create(tempfile.mkdtemp())
        tl.tracks["audio"][0].append(FakeItem("voice", 86400, 86600))
        assert not srv.transcribe_words().get("saved") and srv.transcribe_words()["saved"] and len(runs) == 1
        tl.tracks["audio"][0][0].e -= 25  # cut changed
        assert not srv.transcribe_words().get("saved") and len(runs) == 2
        tl.tracks["audio"][0][0].mp = FakeMPItem("/other_take.wav")  # same name and timing, another recording
        assert not srv.transcribe_words().get("saved") and len(runs) == 3
        projects.create(tempfile.mkdtemp()); srv.transcribe_words(); assert len(runs) == 4  # other project
    finally:
        transcribe.words, rb.render_timeline_audio = orig
        restore()


# ------------------------------------------------------------------ footage, transitions, scenes, subtitles
def _video(path, w=270, h=480, fps=25):
    """Three flat shots of 2 s: dark, bright, dark; a small box moves right in the first one."""
    import subprocess
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
                          "-c:v", "libx264", "-pix_fmt", "yuv420p", path], stdin=subprocess.PIPE)
    rng = np.random.default_rng(1)
    tex = rng.integers(0, 60, (h, w * 2, 3), np.uint8)
    for i in range(150):
        shot = i // 50
        f = np.full((h, w, 3), (20, 215, 40)[shot], np.uint8)
        if shot == 0:
            f = tex[:, w - i * 2:2 * w - i * 2] + 10
        p.stdin.write(f.astype(np.uint8).tobytes())
    p.stdin.close(); p.wait()
    return path


def _footage_project():
    """Fake timeline with three shots and a preview copy that really shows them."""
    from amg import projects, resolve_bridge as rb
    rb._resolve = FakeResolve(); tl = rb._resolve.p.tl
    tl.tracks["video"] = [[FakeItem("a", 86400, 86450), FakeItem("b", 86450, 86500), FakeItem("c", 86500, 86550)]]
    made = []
    def proxy(d, *a, **k):
        os.makedirs(d, exist_ok=True); made.append(d); return _video(os.path.join(d, f"proxy_{len(made)}.mp4"))
    projects.create(tempfile.mkdtemp())
    return rb, tl, made, proxy


def test_footage_analysis_is_saved_and_keeps_notes(monkeypatch=None):
    from amg import footage, layout, resolve_bridge as rb0, server as srv
    _, restore = _fakes(); old = rb0.render_timeline_proxy
    rb, tl, made, rb0.render_timeline_proxy = _footage_project()
    try:
        r = srv.analyze_footage(); assert "error" not in r, r
        assert [(s["start"], s["end"]) for s in r["shots"]] == [(0.0, 2.0), (2.0, 4.0), (4.0, 6.0)]
        assert r["shots"][0]["light"]["center"] < 0.3 < 0.7 < r["shots"][1]["light"]["center"]
        assert r["shots"][0]["moves_at_end"] == "right" and r["shots"][1]["moves_at_end"] == "still", r["shots"][0]
        assert os.path.exists(r["sheets"][0])
        assert srv.save_shot_notes([{"shot": 2, "face_bottom": .3, "face_top": .5, "subject_x": .4, "subject_y": .4, "junk": 1}])["without_notes"] == [1, 3]
        assert srv.analyze_footage()["saved"] and len(made) == 1  # same edit: nothing is rendered again
        paths = rb.project_paths()
        assert layout.face_zone(paths, 2.5, 3) == (.3, .5) and layout.face_zone(paths, 0, 1) == layout.DEFAULT_FACE
        tl.tracks["video"][0][2].e += 5  # the user re-edits the third shot
        r = srv.analyze_footage(); assert not r["saved"] and len(made) == 2
        assert r["shots"][1]["seen"]["subject_x"] == .4 and "junk" not in r["shots"][1]["seen"]
        assert footage.merge_cuts([2.0], [2.05, 3.3]) == [2.0, 3.3]
        assert [s["end"] for s in footage.shots_from([0.1, 2.0, 2.1, 5.95], 6.0)] == [2.0, 6.0]
    finally:
        rb0.render_timeline_proxy = old; restore()


def test_cut_uses_real_frames_and_stays_under_text():
    from amg import cuts, drafts, footage, hyperframes_render as hfr, resolve_bridge as rb0, server as srv
    done, restore = _fakes(); old = rb0.render_timeline_proxy, rb0.render_range
    rb, tl, made, rb0.render_timeline_proxy = _footage_project()
    seen, muted = [], []
    def clip(template, props, kit, w, h, fps, dur, out, timeout=900):
        seen.append((template, props)); open(out, "wb").write(b"m"); return out
    def rng(t0, t1, d, from_zero=False, **k):
        if not from_zero:  # a Resolve that counts from zero: the first try shows another moment
            t0, t1 = t0 + 1.5, t1 + 1.5
        muted.append([it.on for t in tl.tracks["video"][1:] for it in t])
        import subprocess; os.makedirs(d, exist_ok=True); f = os.path.join(d, "r.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(t0), "-i", footage.current_proxy()["path"], "-t", str(t1 - t0), f], check=True); return f
    hfr.render_clip, rb0.render_range = clip, rng
    try:
        srv.analyze_footage()
        srv.save_shot_notes([{"shot": 1, "subject_x": .3, "subject_y": .7}])
        cap = srv.eg_caption("words over the cut", 1, 5)["draft"]; srv.render_drafts()
        assert drafts.get(cap)["placed"]["track"] == 2
        r = srv.eg_cut(2.4, "whip"); assert r.get("cut_sec") == 2.0 and not r.get("preview_error"), r
        d = drafts.get(r["draft"]); assert d["props"]["focusA"] == [.3, .3] and d["props"]["direction"] == "right"
        assert abs((d["t0"] + d["t1"]) / 2 - 2) < 0.03
        p = cuts.prepare(d["props"], d["t0"], d["t1"])
        from PIL import Image
        assert max(Image.open(p["a"][-1]).convert("L").getextrema()) < 120 < min(Image.open(p["b"][0]).convert("L").getextrema())  # split exactly at the cut
        page = drafts.live_dir(d, srv._kit(None)); assert os.path.exists(os.path.join(page, "a", "000.png"))
        res = srv.render_drafts()["results"][0]; assert "error" not in res, res
        assert seen[-1][0] == "Cut" and len(seen[-1][1]["a"]) == len(p["a"]) and muted == [[False], [False]]  # own graphics were off meanwhile
        assert all(it.on for t in tl.tracks["video"] for it in t)
        c, t = drafts.get(r["draft"])["placed"], drafts.get(cap)["placed"]
        assert res["lifted"] == 1 and t["track"] > c["track"], (c, t)  # the text is still on top
        assert all(d["state"] == "rendered" for d in srv.list_drafts()["drafts"])
        assert "style" in srv.eg_cut(2, "nope")["error"]
        far = cuts.cut_at({"cut": 2.0}, 4.0, 4.5); assert far == 0.5
    finally:
        rb0.render_timeline_proxy, rb0.render_range = old; restore()


def test_transition_finds_the_real_cut_frame():
    from amg import cuts
    from PIL import Image
    d = tempfile.mkdtemp(); fs = []
    for i in range(20):  # the shot changes after 9 frames, one earlier than expected
        a = np.full((60, 40, 3), 60 if i < 9 else 190, np.uint8); a[i:i + 5] = 120
        fs.append(os.path.join(d, f"{i:03d}.png")); Image.fromarray(a).save(fs[-1])
    assert cuts.split_at(fs, 10) == 9 and cuts.split_at(fs[:8], 4) == 4  # no cut inside: stays where asked


def test_review_reports_jerks_and_freezes():
    from amg import drafts
    from PIL import Image
    def fr(a, v): return Image.new("RGBA", (54, 96), (v, v, v, a))
    t = [0, .3, .6, .9, 1.2, 1.5]
    good = drafts._flow([fr(0, 0)] + [fr(255, 40 + 9 * i) for i in range(4)] + [fr(0, 0)], t, True)
    bad = drafts._flow([fr(255, 90)] * 6, t, True)
    assert good == [] and len(bad) == 3 and "pops in" in bad[0] and "blinks out" in bad[1] and "stands still" in bad[2]


def test_scene_page_is_closed_and_complete():
    from amg import brand, drafts, hyperframes_render as hfr, projects, resolve_bridge as rb, server as srv
    rb._resolve = FakeResolve(); _, restore = _fakes(); projects.create(tempfile.mkdtemp())
    try:
        assert "zone" in srv.eg_scene(1, 2, "<b>x</b>", "")["error"]
        img = os.path.join(tempfile.mkdtemp(), "cup.png"); open(img, "wb").write(rb._transparent_png(4, 4))
        srv.plan_graphics([{"start": 1, "end": 4, "show": "x", "why": "from the plan"}])
        r = srv.eg_scene(1, 4, '<img src="{{cup}}"></script>', "M.reveal('b')", covers="full", images={"cup": img}, three=True)
        assert "error" not in r and not r.get("preview_error"), r
        d = drafts.get(r["draft"]); assert srv.covers_frame(d) and drafts.why([d])[d["id"]] == "from the plan"
        page = drafts.live_dir(d, brand.load(rb.WORK_DIR)); html = open(os.path.join(page, "index.html")).read()
        assert "img/cup.png" in html and "{{cup}}" not in html and html.count("</script>") == html.count("<script")
        assert "connect-src 'none'" in html and os.path.exists(os.path.join(page, "three.bundle.js")) and os.path.exists(os.path.join(page, "img", "cup.png"))
        words = [{"word": w, "start": i * .5, "end": i * .5 + .4} for i, w in enumerate("one two three four five six seven eight nine ten".split())]
        s = srv.eg_subtitles(words=words, style="Ink", highlight=["two"]); d = drafts.get(s["draft"])
        assert d["template"] == "Styled" and d["props"]["hide"] == [[1.0, 4.0]], d["props"]["hide"]
        assert srv.craft_guide("scenes")["text"] and set(srv.craft_guide()["topics"]) >= {"motion", "3d", "transitions"}
    finally:
        restore()


def test_subtitle_styles_per_client():
    from amg import brand as bk, subtitle_styles as S
    wd = tempfile.mkdtemp(); sets = []
    for i in range(6):
        bk.save(wd, f"Client {i}", {"colors": {"accent": f"#{i}{i}88ff"}})
        subs = S.for_client(wd, f"Client {i}"); sets.append(S.signature(subs["styles"]))
        assert len({s["name"] for s in subs["styles"]}) == 3 and S.for_client(wd, f"Client {i}") == bk.load(wd, f"Client {i}")["subtitles"]
    assert len(set(sets)) == 6  # no two clients look the same
    assert S.for_client(wd, "Client 0", again=True)["take"] == 1
    bk.save(wd, "New", {}, base="Client 0"); assert "subtitles" not in bk.load(wd, "New")
    s = S.clean({"name": "X", "main": {"size": 99, "enter": "explode", "key": "block", "weight": 700, "evil": "<script>"}})
    assert s["main"] == {"size": 2.6, "key": "block", "weight": 700}
    words = [{"word": w, "start": i * .4, "end": i * .4 + .35} for i, w in enumerate("Why is it so? Most people blame the beans but it is the grind today".split())]
    ch = S.phrases(words, S.clean({"name": "I", **S.FAMILIES["Editorial"]}), 0, 1.5, [], {"grind"})
    assert ch[0]["role"] == "hook" and len(ch[0]["words"]) == 4 and all(len(c["words"]) >= 2 for c in ch)
    assert sum(len(c["words"]) for c in ch) == len(words) and all(a["end"] <= b["start"] + .001 for a, b in zip(ch, ch[1:]))


TALK = ("Why is your coffee so bitter? Most people blame the beans, but it is the grind. Now look inside the cup. "
        "Water needs 25 seconds to do its job! Too coarse and it runs through. Grind finer and the coffee tastes sweeter.").split()


def test_titles_are_made_without_claude():
    from amg import brand as bk, drafts, projects, resolve_bridge as rb, server as srv, titles, transcribe
    from amg import panel_server as ps
    rb._resolve = FakeResolve(); tl = rb.timeline()
    _, restore = _fakes(); orig = (transcribe.words, rb.render_timeline_audio)
    transcribe.words = lambda *a: [{"text": w, "start": i * .4, "end": i * .4 + .35} for i, w in enumerate(TALK)]
    rb.render_timeline_audio = lambda: "/x.wav"
    try:
        bk.activate(rb.WORK_DIR, bk.DEFAULT["name"])  # an earlier test may leave its client selected
        projects.create(tempfile.mkdtemp())
        tl.tracks["audio"][0].append(FakeItem("voice", 86400, 86600))
        assert titles.state()["words"] == [] and titles.listen()
        for _ in range(100):
            if not titles.JOB["running"]:
                break
            time.sleep(.05)
        st = titles.state()
        assert not st["job"]["error"] and not st["outdated"] and st["client"] is None and len(st["styles"]) == 3
        keys = [w["t"] for w in st["words"] if w["k"]]
        assert "25" in keys and "is" not in keys and "the" not in keys and len(TALK) / 8 < len(keys) < len(TALK) / 3
        assert not any(a["k"] and b["k"] for a, b in zip(st["words"], st["words"][1:]))
        assert st["moments"] and all(a >= 3 for a, _ in st["moments"])
        titles.set_word(0, True); titles.set_word(1, new_text="was it"); w = titles.words()
        assert w[0]["key"] and [x["text"] for x in w[:4]] == ["Why", "was", "it", "your"] and w[2]["end"] == .75
        d = titles.make()
        assert d["template"] == "Styled" and {c["role"] for c in d["props"]["chunks"]} == {"hook", "main", "accent"}
        assert d["props"]["chunks"][0]["words"][0].get("key")
        titles.set_options({"accents": "off", "hook": 0, "style": 1})
        d2 = titles.make()  # replaced, not added on top
        assert d2["id"] == d["id"] and len(drafts.load()) == 1 and {c["role"] for c in d2["props"]["chunks"]} == {"main"}
        assert d2["props"]["style"]["name"] == titles.styles()[1]["name"] != d["props"]["style"]["name"]
        tl.tracks["audio"][0][0].e -= 25
        assert titles.state()["outdated"]
        data = json.load(open(titles.handoff(), encoding="utf-8"))
        assert data["folder"] == projects.active()["folder"] and data["client"] is None and data["words"][0]["accent"]
        ps.save_settings({"ai": "off"}); assert ps.load_settings()["ai"] == "off"
    finally:
        ps.save_settings({"ai": "on"})
        transcribe.words, rb.render_timeline_audio = orig
        restore()


def test_pro_mode_opens_the_web_and_fast_does_not():
    from amg import engines
    old = engines.find_claude; engines.find_claude = lambda: "/bin/claude"
    try:
        pro = engines.SubscriptionEngine(tempfile.mkdtemp(), quality="pro").command("hi", [])
        fast = engines.SubscriptionEngine(tempfile.mkdtemp(), quality="fast").command("hi", [])
        assert "WebSearch" in pro and "WebSearch" not in fast
        assert "MODE: PRO" in pro[-1] and "Never put the client's name" in pro[-1] and "MODE: FAST" in fast[-1]
    finally:
        engines.find_claude = old


# ------------------------------------------------------------ selects
def _said(*parts):
    """Words with times: numbers are pauses in seconds."""
    out, t = [], 0.5
    for x in parts:
        if isinstance(x, (int, float)):
            t += x; continue
        for w in x.split():
            out.append({"text": w, "start": round(t, 2), "end": round(t + .28, 2)}); t += .32
    return out

RAW_A = ("Today we will talk about", 1.2, "Today we will talk about lower back", 1, "sorry, one more time", 1,
         "Today we will talk about lower back pain and why it happens.", 1.5, "Um most people uh think it is the spine.", 1,
         "Most people think it is the spine.", 1, "But the real reason is weak muscles.", 1, "Call me today for a free consultation.", 1,
         "Do three simple exercises every morning.", 1, "Do three simple exercises every", 1, "Drink more water during the day.", 1,
         "Sleep on your side with a pillow.", 1, "Avoid heavy lifting for a week.", 1, "See a doctor if it still hurts.", 1,
         "Walk ten minutes after lunch.", 1, "Call me today for a free consultation.")
RAW_B = ("But the real reason is weak muscles.", 1, "Stretch your hips twice a day.", 1, "Do three simple exercises every morning.")


def _lines(*clips):
    from amg import takes as tk
    out = []
    for g in tk.group([tk.phrases(_said(*c), i) for i, c in enumerate(clips)]):
        ms = tk.score([tk.measure(t, g["ref"]) for t in g["takes"]])
        said = [" ".join(w["text"] for p in t for w in p["words"]) for t in g["takes"]]
        out.append((said, tk.best(ms), ms))
    return out


def test_takes_are_grouped_and_the_best_is_chosen():
    L = _lines(RAW_A, RAW_B)
    assert [len(s) for s, _, _ in L] == [3, 2, 2, 1, 1, 3, 1, 1, 1, 1, 1, 1]
    assert L[0][0][L[0][1]].endswith("why it happens.") and L[1][0][L[1][1]].startswith("Most")
    assert L[3][0] == ["Stretch your hips twice a day."]          # found only in clip B: goes after its neighbour
    assert not any("sorry" in t for s, _, _ in L for t in s)      # said to the crew
    three = L[5]; assert three[0][1].endswith("every") and "Broken off" in three[2][1]["why"] and three[1] != 1
    assert sum("consultation" in s[0] for s, _, _ in L) == 2      # said twice on purpose, far apart
    ru = _lines(("Сегодня мы сегодня мы поговорим о болях в спине.", 1, "так, ещё раз", 1, "Сегодня мы поговорим про боли в спине.", 1,
                 "Главная причина это слабые мышцы. Их нужно укреплять каждый день.", 1.2, "Главная причина это слабые мышцы, их нужно укреплять каждый день."))
    assert [len(s) for s, _, _ in ru] == [3, 2] and ru[0][1] == 2 and "Broken off" in ru[0][2][0]["why"]


def _clip(path, secs=14, sound=True):
    """0-4 s sharp and still, 4-8 s pan, 8-11 s shaky, 11-14 s out of focus."""
    import subprocess
    from PIL import Image, ImageDraw, ImageFilter
    rng = np.random.default_rng(5)
    im = Image.new("L", (1500, 700), 120); d = ImageDraw.Draw(im)
    for _ in range(500):
        x, y, s = rng.integers(0, 1500), rng.integers(0, 700), rng.integers(8, 70)
        d.rectangle([x, y, x + s, y + s * 2 // 3], fill=int(rng.integers(20, 235)))
    soft = im.filter(ImageFilter.GaussianBlur(7))
    snd = ["-f", "lavfi", "-i", f"sine=300:d={secs}"] if sound else []
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", "640x360", "-r", "25", "-i", "-", *snd,
                          "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", path], stdin=subprocess.PIPE)
    for k in range(secs * 25):
        t = k / 25; x, y = 300 + (min(t, 8) - 4) * 50 * (t > 4), 150
        if 8 <= t < 11: x, y = x + rng.normal() * 14, y + rng.normal() * 14
        p.stdin.write((soft if t >= 11 else im).crop((int(x), int(y), int(x) + 640, int(y) + 360)).tobytes())
    p.stdin.close(); assert p.wait() == 0
    return path


def test_picture_scores_and_sliders():
    from amg import footage, picture as pc
    f = _clip(os.path.join(tempfile.mkdtemp(), "b.mp4"), sound=False)
    m = pc.measure(f, footage.probe(f)); r = pc.rate(m)
    mean = lambda a, b: r["score"][a * 10:b * 10].mean()
    assert min(mean(0, 4), mean(5, 8)) > .7 and max(mean(8, 11), mean(11, 14)) < .45
    assert r["faults"]["Shaky"][85:105].mean() > .8 and r["faults"]["Soft focus"][115:135].mean() > .8
    assert pc.camera(r, 5, 35) == "Static" and pc.camera(r, 45, 75) == "Pan right"
    ps = pc.select(m, {"length": 3, "per_clip": 5})
    assert ps and all(p["end"] <= 8.4 for p in ps) and all(a["end"] < b["start"] for a, b in zip(ps, ps[1:]))
    assert len(pc.select(m, {"length": 3, "per_clip": 1})) == 1 and pc.select(m, {"strict": 95}) == []
    assert {p["camera"] for p in pc.select(m, {"length": 2, "per_clip": 5, "camera": "moving"})} == {"Pan right"}
    loose = pc.select(m, {"length": 2, "per_clip": 9, "focus": 0, "steady": 0, "strict": 20})
    assert max(p["end"] for p in loose) > 9                       # faults the user doesn't mind stop counting
    assert all(2 <= p["start"] and p["end"] <= 5 for p in pc.select(m, {"length": 2}, ranges=[[2, 5]]))


class SelItem(FakeMPItem):
    def GetUniqueId(self): return "u" + self.p
    def GetClipProperty(self, k): return {"File Path": self.p, "FPS": "25"}.get(k, "")


def _selects_project(monkey):
    """Fake Resolve that can make timelines, with two speech clips and one B-roll clip in the open bin."""
    from amg import projects, resolve_bridge as rb, transcribe
    d = tempfile.mkdtemp(); files = [_clip(os.path.join(d, n), secs, snd) for n, secs, snd in (("C10.mp4", 60, True), ("C2.mp4", 20, True), ("B1.mp4", 14, False))]
    rb._resolve = r = FakeResolve(); p, mp = r.p, r.p.mp
    mp.root.clips = [SelItem(f) for f in files]
    class NewTL(FakeTL):
        def __init__(self, n): super().__init__(); self.name, self.tracks, self.sets, self.marks = n, {"video": [[]], "audio": [[]], "subtitle": []}, {}, []
        def SetSetting(self, k, v): self.sets[k] = v; return True
        def GetEndFrame(self): return max([x.e for t in self.tracks["video"] for x in t], default=86400)
        def AddMarker(self, *a): self.marks.append(a); return True
    mp.CreateEmptyTimeline = lambda n: (p.tls.append(NewTL(n)), p.tls[-1])[1]
    mp.DeleteTimelines = lambda ts: [p.tls.remove(t) for t in ts]
    def append(infos):
        mp.infos = getattr(mp, "infos", []) + infos
        for i in infos:
            row = p.tl.tracks["video"][(i.get("trackIndex", 1) if isinstance(i, dict) else 1) - 1]
            if not isinstance(i, dict): i = {"mediaPoolItem": i, "startFrame": 0, "endFrame": 250}     # a whole clip
            a = i.get("recordFrame", row[-1].e if row else 86400)
            row.append(FakeItem("x", a, a + i["endFrame"] - i["startFrame"], i["mediaPoolItem"]))
            row[-1].GetLeftOffset = lambda x=i["startFrame"]: x
            assert not any(x.s < row[-1].e and row[-1].s < x.e for x in row[:-1]), "pieces overlap"
        return row[-len(infos):]
    mp.AppendToTimeline = append
    calls = []
    def words(path, *a, **k):
        calls.append(path); assert k["verbatim"]
        return _said(*{"C2.mp4": RAW_B, "C10.mp4": RAW_A}[os.path.basename(path)])
    monkey(transcribe, "words", words)
    projects.create(tempfile.mkdtemp(), "Back pain")
    return p, mp, calls


def _run_selects(s):
    for _ in range(600):
        if not s.busy(): break
        time.sleep(.05)
    assert not s.JOB["error"], s.JOB["error"]


def test_selects_from_bin_to_new_timeline():
    from amg import engines, selects as s, transcribe, panel_server as ps
    saved = []
    def monkey(o, k, v): saved.append((o, k, getattr(o, k))); setattr(o, k, v)
    try:
        p, mp, calls = _selects_project(monkey); old = p.tl; before = len(old.tracks["video"][0]); s.set_options({"above": False, "bins": False})
        assert s.start("bin"); _run_selects(s); st = s.state()
        assert [(c["name"], c["kind"]) for c in st["clips"]] == [("B1.mp4", "broll"), ("C2.mp4", "speech"), ("C10.mp4", "speech")]
        assert st["broll"][0]["picks"] and st["broll"][0]["curve"] and len(st["lines"]) == 12 and st["seconds"]["speech"] > 10
        n = len(calls); s.start("bin"); _run_selects(s); assert len(calls) == n          # measured once
        # the user's own choices
        ln = next(x for x in s.load()["lines"] if len(x["takes"]) == 3); other = next(t["id"] for t in ln["takes"] if t["id"] != ln["pick"])
        s.set_line(ln["id"], pick=other); s.set_line(st["lines"][1]["id"], on=False)
        pk = st["broll"][0]["picks"][0]; s.set_piece(st["broll"][0]["clip"], pk["start"], pk["end"], False)
        s.set_options({"length": pk["end"] - pk["start"] - .4}); assert not s.state()["broll"][0]["picks"][0]["on"]
        s.set_piece(st["broll"][0]["clip"], pk["start"], pk["end"], True)
        # Claude chooses by meaning: text goes out, unknown ids are ignored
        ids = [x["id"] for x in s.load()["lines"]]; asked = []
        def ask(q, settings, stop=None):
            asked.append(q); L = s.load()["lines"]
            return "Sure:\n" + json.dumps({"cut": [{"line": ids[4], "take": 9999, "why": "Strong hook"}, {"line": 777, "take": 1}, {"line": ids[0], "take": L[0]["takes"][0]["id"], "why": "Topic"}],
                                           "dropped": [{"line": ids[2], "why": "Repeats the hook"}], "summary": "Back pain."})
        monkey(engines, "ask", ask)
        s.set_options({"brief": "hook first", "seconds": 30}); s.choose_by_meaning({}); _run_selects(s); d = s.load()
        assert "hook first" in asked[0] and "30 seconds" in asked[0] and "/" not in asked[0].split("<transcript>")[1].split("</transcript>")[0]
        on = [x for x in d["lines"] if x["on"]]
        assert [x["id"] for x in on] == [ids[4], ids[0]] and on[1]["pick"] == on[1]["takes"][0]["id"] and d["ai"]["summary"] == "Back pain."
        assert len(d["lines"]) == 12 and next(x for x in d["lines"] if x["id"] == ids[2])["why"] == "Repeats the hook"
        monkey(engines, "ask", lambda *a: "no json"); s.choose_by_meaning({})
        while s.busy(): time.sleep(.02)
        assert "could not be read" in s.JOB["error"] and s.load()["lines"] == d["lines"]
        s.JOB["error"] = None
        # new timelines, the open one untouched
        r = s.build("speech"); tl = p.tls[-1]
        assert r["timeline"] == "Back_A_ROLL_SELECTS" and r["clips"] == 2 and p.tl is tl and tl.sets["useCustomSettings"] == "1"
        t = next(t for t in on[0]["takes"] if t["id"] == on[0]["pick"]); i = mp.infos[0]
        assert abs(i["startFrame"] / 25 - t["start"]) < .05 and abs(i["endFrame"] / 25 - t["end"]) < .05
        assert s.build("speech")["timeline"] == "Back_A_ROLL_SELECTS_V2" and s.build("broll")["timeline"] == "Back_B_ROLL_SELECTS"
        assert len(old.tracks["video"][0]) == before
        s.choose_locally(); assert sum(x["on"] for x in s.load()["lines"]) == 12 and s.load()["ai"] is None
        good = mp.AppendToTimeline; mp.AppendToTimeline = lambda infos: []; have = len(p.tls); p.tl = old   # a refusal leaves nothing behind
        try: s.build("speech"); assert False
        except Exception as e: assert "did not accept" in str(e)
        assert len(p.tls) == have and p.tl is old; mp.AppendToTimeline = good
        # his project structure: results go to 03_SELECTS, raw footage is found in the bins inside
        def add(parent, n): f = FakeFolder(n); parent.subs.append(f); return f
        sel = add(mp.root, "03_SELECTS"); a, b = add(sel, "A_ROLL_SELECTS"), add(sel, "B_ROLL_SELECTS"); vid = add(mp.root, "01_VIDEO")
        add(vid, "A_ROLL").clips = mp.root.clips[:2]; br = add(vid, "B_ROLL"); day = add(br, "day 2"); day.clips = mp.root.clips[2:]
        a.clips = [SelItem("/old/select.mp4")]; add(add(mp.root, "04_GRAPHICS"), "TITLES").clips = [SelItem("/g/t.mov")]; mp.root.clips = []
        got = s.collect("bin"); assert [(c["name"], c["broll"]) for c in got] == [("B1.mp4", True), ("C2.mp4", False), ("C10.mp4", False)]
        mk = mp.CreateEmptyTimeline; where = []; mp.CreateEmptyTimeline = lambda n: (where.append(mp.GetCurrentFolder().GetName()), mk(n))[1]
        assert s.build("speech")["bin"] == "A_ROLL_SELECTS" and s.build("broll")["bin"] == "B_ROLL_SELECTS"
        assert where == ["A_ROLL_SELECTS", "B_ROLL_SELECTS"] and mp.GetCurrentFolder() is mp.root
        # first step: the footage laid out as it is, by source or as one long timeline
        add(mp.root, "06_TIMELINES"); assert s.plan("project")["groups"] == [{"name": "A_ROLL", "clips": 2}, {"name": "B_ROLL", "clips": 1}]
        s.start("project", layout="each"); _run_selects(s); st = s.state()
        assert [(r["name"], r["clips"]) for r in st["raw"]] == [("Back_A_ROLL_RAW", 2), ("Back_B_ROLL_RAW", 1)] and where[-2:] == ["06_TIMELINES"] * 2
        assert p.tl.GetName() == "Back_A_ROLL_RAW" and [c["group"] for c in st["clips"]] == ["B_ROLL", "A_ROLL", "A_ROLL"]
        s.start("project", layout="one", groups=["B_ROLL"]); _run_selects(s); assert s.state()["raw"] == [{"name": "Back_RAW", "clips": 1}] and len(s.state()["clips"]) == 1
        s.start("project"); _run_selects(s); assert len(p.tls[-1].tracks["video"][0]) == 1 and s.state()["raw"]     # no new timelines unless asked
        assert s.build("speech", "source", True)["timelines"] == ["Back_A_ROLL_SELECTS_V4"]
        r = s.build("all"); assert r["timelines"] == ["Back_A_ROLL_SELECTS_V5", "Back_B_ROLL_SELECTS_V3"] and p.tl.GetName() == r["timeline"]
        from amg import projects as pj, naming as nm
        pj.update(name="08-01-2027-Patella tendon rehab"); assert nm.timeline_name("RAW", "fx3") == "Patella_FX3_RAW" and s.state()["short"] == "Patella"
        nm.set_short_name(" Knee / rehab "); assert nm.timeline_name("ROUGH_CUT") == "Knee_rehab_ROUGH_CUT"; nm.set_short_name(""); assert nm.short_name() == "Patella"
        was = p.tl; was.DuplicateTimeline = lambda n: mp.CreateEmptyTimeline(n); r = s.next_stage("ASSEMBLY")
        nm.set_short_name("CityGym"); assert [nm.video_name(x) for x in ("08-01-2027-Patella tendon rehab", "Patella_ROUGH_CUT_V2", "CityGym_A_ROLL_SELECTS", "Timeline 1")] == ["Patella", "Patella", "CityGym", "CityGym"]
        assert nm.timeline_name("SELECTS", "B_ROLL") == "CityGym_B_ROLL_SELECTS" and nm.timeline_name("FINAL_CUT", short="Knee pain") == "Knee_pain_FINAL_CUT"; nm.set_short_name("")
        assert r == {"timeline": "Patella_ASSEMBLY", "from": was.GetName()} and p.tl.GetName() == "Patella_ASSEMBLY" and where[-1] == "06_TIMELINES" and was in p.tls
        monkey(engines, "ask", lambda q, *a: '{"set": {"camera": "static", "steady": 90, "mode": "speech"}, "cannot": "close-ups"}')
        s.tune("only steady close-ups", {}); _run_selects(s); o = s.load()["options"]
        assert (o["camera"], o["steady"], o["mode"]) == ("static", 90, "auto") and "close-ups" in s.JOB["note"]
        one = [{"name": n, "group": "x"} for n in ("C1.mp4", "DJI_2.mp4")]; s._group(one); assert [c["group"] for c in one] == ["C", "DJI"]
        # onto a timeline the user made: at the end, nothing moved, no repeats, a marker before the batch
        mine = mp.CreateEmptyTimeline("My cut"); mine.tracks["video"][0].append(FakeItem("own.mov", 86400, 86500)); have = list(mine.tracks["video"][0])
        tg = s.targets(); assert "My cut" in [t["name"] for t in tg["timelines"]] and tg["new"]["broll"] == "Patella_B_ROLL_SELECTS" and set(tg["last"]) == {"speech", "broll"}
        to = {"speech": mine.GetUniqueId()}; n = len(p.tls); r = s.build("speech", "none", into=to); row = mine.tracks["video"][0]
        assert r["timeline"] == "My cut" and len(p.tls) == n and row[:1] == have and row[1].s == 86500 and len(row) == 1 + r["clips"] and all(x.e == y.s for x, y in zip(row, row[1:]))
        assert [(m[0], m[1], m[2][:6]) for m in mine.marks if m[1] == "Blue"] == [(100, "Blue", "A_ROLL")] and s.targets()["last"]["speech"] == mine.GetUniqueId()
        again = s.build("speech", "none", into=to); assert again["clips"] == 0 and again["skipped"] == r["clips"] and len(row) == 1 + r["clips"]
        # groups: by shooting day and by topic, as sections or as timelines of their own
        with s._lock:
            d = s.load(); cl = [c for c in d["clips"] if c["kind"] == "speech"]; cl[0].update(shot="2026-12-02T10:00:00"); cl[1].update(shot="2026-12-04T01:30:00")
            next(c for c in d["clips"] if c["kind"] == "broll").update(shot="2026-12-02T11:00:00"); d["days"] = s._number_days({"2026-12-03": 1}, d["clips"]); s.save(d)
        assert d["days"] == {"2026-12-03": 1, "2026-12-02": 2}      # 1:30 at night is still the day before; numbers never change
        r = s.build("speech", "day", True); assert r["timelines"] == ["Patella_DAY02_A_ROLL_SELECTS", "Patella_DAY01_A_ROLL_SELECTS"]
        r = s.build("speech", "day"); assert r["sections"] == ["DAY02", "DAY01"] and [m[2] for m in p.tl.marks if m[1] == "Blue"] == ["DAY02 02.12.2026", "DAY01 03.12.2026"]
        L = [x["id"] for x in s.load()["lines"]]
        monkey(engines, "ask", lambda q, *a: json.dumps({"topics": [{"name": "Knee exercises", "lines": L[:6]}, {"name": "Pain", "lines": L[6:]}]}))
        s.find_topics({}); _run_selects(s); st = s.state(); assert st["topics"] == ["Knee exercises", "Pain"] and st["options"]["group"] == "topic"
        assert s.build("speech", "", True)["timelines"] == ["Patella_KNEE_EXERCISES_SELECTS", "Patella_PAIN_SELECTS"]
        assert s.build("broll", "", True)["timelines"][0] in ("Patella_KNEE_EXERCISES_B_ROLL_SELECTS", "Patella_PAIN_B_ROLL_SELECTS")
        s.set_options({"group": "auto"}); assert s.state()["groups"]["auto"] == "none"; monkey(s, "MUCH", {**s.MUCH, "clips": 2}); assert s.state()["groups"]["auto"] == "day"
        c = next(c for c in s.load()["clips"] if c["kind"] == "speech")
        assert open(s.thumb(c["id"], 1), "rb").read(2) == b"\xff\xd8" and os.path.getsize(s.preview(c["id"], 1, 3)) > 1000
        try: s.thumb(99, 1); assert False
        except ValueError: pass
    finally:
        for o, k, v in reversed(saved): setattr(o, k, v)


def test_selects_lie_above_the_rest_with_locations_cameras_and_bins():
    from amg import engines, places as pl, selects as s
    saved = []
    def monkey(o, k, v): saved.append((o, k, getattr(o, k))); setattr(o, k, v)
    red, green = ([[1.0] + [0.0] * 28], [[0.0] * 8 + [1.0] + [0.0] * 20])
    try:
        p, mp, _ = _selects_project(monkey); root = mp.root
        class Group:
            def __init__(self, n): self.n = n
            def GetName(self): return self.n
        p.groups = []; p.GetColorGroupsList = lambda: p.groups; p.AddColorGroup = lambda n: (p.groups.append(Group(n)), p.groups[-1])[1]
        FakeItem.SetClipColor = lambda self, c: (setattr(self, "color", c if c in pl.COLORS else ""), True)[1]
        FakeItem.GetClipColor = lambda self: getattr(self, "color", ""); FakeItem.AssignToColorGroup = lambda self, g: (setattr(self, "group", g.n), g in p.groups)[1]
        add_bin = mp.AddSubFolder
        def add(parent, n): f = add_bin(parent, n); mp.SetCurrentFolder(f); return f       # like Resolve, which opens a new bin
        mp.AddSubFolder = add
        sel = add(root, "03_SELECTS"); a, b = add(sel, "A_ROLL_SELECTS"), add(sel, "B_ROLL_SELECTS"); mp.SetCurrentFolder(root)
        # one camera, one place: no groups, no colors, shot sizes straight in B_ROLL_SELECTS
        monkey(pl, "look", lambda media, dur: red); s.start("bin"); _run_selects(s); st = s.state()
        assert [x["name"] for x in st["places"]] == ["Location 1"] and st["color_groups"] == []
        r = s.build("all"); clips = {c["name"]: c for c in s.load()["clips"]}
        assert r["colors"] == 0 and r["color_groups"] == [] == p.groups and [f.n for f in b.subs] == ["WIDE", "MEDIUM", "CLOSE_UP", "DETAIL"] and not a.subs and not any(f.clips for f in b.subs)
        assert mp.GetCurrentFolder() is root and r["bins"] == ["WIDE", "MEDIUM", "CLOSE_UP", "DETAIL"] and s.build("broll")["bins"] == []
        # every clip lies there in full, once: chosen pieces on track 2, the rest under them
        tl = next(t for t in p.tls if t.name == "Back_A_ROLL_SELECTS"); low, top = tl.tracks["video"]
        assert len(top) == r["clips"] - sum(x["on"] for c in st["broll"] for x in c["picks"]) == sum(x["on"] for x in st["lines"])
        row = sorted(low + top, key=lambda x: x.s); assert row[0].s == 86400 and all(x.e == y.s for x, y in zip(row, row[1:]))
        for f, secs in (("C2.mp4", 20), ("C10.mp4", 60)):
            mine = [x for x in row if x.mp.p.endswith("/" + f)]; at = 0
            for x in mine: assert x.GetLeftOffset() == at; at += x.e - x.s
            assert at == secs * 25
        picks = {(t["clip"], int(t["start"] * 25 + 1e-6)) for l in st["lines"] for t in l["takes"] if t["id"] == l["pick"]}
        assert {x.GetLeftOffset() for x in top} == {q for _, q in picks}
        # a clip with nothing chosen is not thrown away either
        for l in st["lines"]:
            if clips["C2.mp4"]["id"] in [t["clip"] for t in l["takes"] if t["id"] == l["pick"]]: s.set_line(l["id"], on=False)
        s.build("speech"); assert [x.e - x.s for x in p.tl.tracks["video"][0] if x.mp.p.endswith("C2.mp4")] == [500]
        # onto a timeline of the user: after the end, a clip that is there does not come again
        mine = mp.CreateEmptyTimeline("My cut"); own = FakeItem("own.mov", 86400, 86500); mine.tracks["video"][0].append(own); to = {"speech": mine.GetUniqueId()}
        r = s.build("speech", into=to); assert r["clips"] and mine.tracks["video"][0][0] is own and (own.s, own.e) == (86400, 86500) and len(mine.tracks["video"]) == len(mine.tracks["audio"]) == 2
        n = sum(map(len, mine.tracks["video"])); again = s.build("speech", into=to); assert again["clips"] == 0 and again["skipped"] == r["clips"] and sum(map(len, mine.tracks["video"])) == n
        # two places and two cameras
        for f in os.listdir(s._dir()):
            if f.endswith(".json") and json.load(open(os.path.join(s._dir(), f))) == red: os.unlink(os.path.join(s._dir(), f))
        monkey(pl, "look", lambda media, dur: green if "B1" in media else red); monkey(pl, "camera", lambda path: "FX3")
        with s._lock: d = s.load(); d["seen"].clear(); d["places"].clear(); s.save(d)
        for f in os.listdir(s._dir()):
            if f.endswith(".json") and json.load(open(os.path.join(s._dir(), f))) == "": os.unlink(os.path.join(s._dir(), f))
        s.start("bin"); _run_selects(s); st = s.state(); P = st["places"]
        assert len(P) == 2 and P[0]["color"] != P[1]["color"] and {c["cam"] for c in st["clips"]} == {"FX3"} and st["color_groups"] == ["Location 1", "Location 2"]
        ids = {c["name"]: c["id"] for c in st["clips"]}; where = {c["name"]: c["place"] for c in st["clips"]}
        assert where["C2.mp4"] == where["C10.mp4"] != where["B1.mp4"]
        s.set_place(where["B1.mp4"], "Gym", "Navy"); s.set_place(where["C2.mp4"], "Office"); s.move_clips([ids["C2.mp4"]], cam="iPhone")
        assert set(s.state()["color_groups"]) == {"FX3 Gym", "iPhone Office", "FX3 Office"}
        try: s.set_place(where["B1.mp4"], color="Red"); assert False
        except ValueError: pass
        s.set_options({"shots": "Wide, Wide ,, Detail / macro"}); mp.SetCurrentFolder(root); r = s.build("all")
        assert set(r["color_groups"]) == {"FX3 Gym", "iPhone Office", "FX3 Office"} == {g.n for g in p.groups} and "warning" not in r
        gym = next(f for f in b.subs if f.n == "GYM"); assert [f.n for f in gym.subs] == ["WIDE", "DETAIL_MACRO"] and not gym.clips and not a.subs
        tl = next(t for t in reversed(p.tls) if "B_ROLL" in t.name); its = tl.tracks["video"][0] + tl.tracks["video"][1]
        assert its and {x.color for x in its} == {"Navy"} and {x.group for x in its} == {"FX3 Gym"}
        assert {x.group for x in p.tl.tracks["video"][0]} == {"iPhone Office", "FX3 Office"}; n = len(p.groups); s.build("all"); assert len(p.groups) == n
        # his choices live through a new search; joining two names makes one place
        s.start("bin"); _run_selects(s); assert {x["name"] for x in s.state()["places"]} == {"Office", "Gym"}
        assert next(c["cam"] for c in s.state()["clips"] if c["name"] == "C2.mp4") == "iPhone"
        asked = []
        monkey(engines, "ask", lambda q, st, stop=None, images=None: (asked.append(images), json.dumps({"places": [{"name": "Studio", "clips": [1, 2]}, {"name": "Street", "clips": [3, 99]}]}))[1])
        s.name_places({}); _run_selects(s); assert {x["name"] for x in s.state()["places"]} == {"Studio", "Street"} and os.path.getsize(asked[0][0]) > 1000
        one, two = s.state()["places"]; s.set_place(two["id"], one["name"].lower()); assert len(s.state()["places"]) == 1
        # Resolve without the calls: the timeline is made all the same, and it says so
        s.move_clips([ids["B1.mp4"]], place="Roof"); p.AddColorGroup = lambda n: None; p.groups.clear(); r = s.build("broll"); assert r["clips"] and "Color page groups" in r["warning"]
        # by location
        assert s.state()["groups"]["places"] == 2 and s.build("broll", "place", True)["timelines"][0].startswith("Back_ROOF_B_ROLL_SELECTS")
    finally:
        for k in ("SetClipColor", "GetClipColor", "AssignToColorGroup"):
            if k in FakeItem.__dict__: delattr(FakeItem, k)
        for o, k, v in reversed(saved):
            setattr(o, k, v)


def test_places_and_cameras():
    from amg import places as pl
    from PIL import Image
    rng = np.random.default_rng(2)
    def room(base, k):       # frames of one room: same colors, other framing and light
        return [pl._print(Image.fromarray(np.clip((np.array(base) + rng.normal(0, 14, (18, 32, 3))) * rng.uniform(.85, 1.1), 0, 255).astype(np.uint8))).tolist() for _ in range(k)]
    gym, yard = (170, 60, 40), (60, 140, 60)
    C = [{"look": room(b, 3), "at": None, "place": None} for b in (gym, yard, gym, yard, gym)]
    assert pl.sort(C) == ["new0", "new1", "new0", "new1", "new0"]
    C[1]["place"] = 7; assert pl.sort(C) == ["new0", 7, "new0", 7, "new0"]
    C[2]["place"] = 9; assert pl.sort(C) == [9, 7, 9, 7, 9]                      # what is settled is never joined
    C[0]["place"] = 7; assert pl.sort(C)[:3] == [7, 7, 9]                       # and the user's word beats the colors
    assert pl.sort([]) == [] and len(set(pl.sort([{"look": []}, {"look": []}]))) == 2
    assert len(pl.COLORS) == 16 and pl.free_color(set(pl.COLORS)) == ""
    n = pl.from_names; assert [n("/v/01_VIDEO/fx3/C0012.MP4"), n("/v/B_ROLL/DJI_0003.MP4"), n("/v/GX010022.MP4"), n("/v/A_ROLL/C1.mp4"), n("/v/iphone 15/IMG_1.MOV")] == ["FX3", "DJI", "GoPro", "", "iPhone 15"]
    f = _clip(os.path.join(tempfile.mkdtemp(), "C1.MP4"), 3, False); assert pl.camera(f) == ""
    open(f, "ab").write(b'<NonRealTimeMeta><Device manufacturer="Sony" modelName="ILME-FX3" serialNo="1"/>'); assert pl.camera(f) == "FX3"
    item = type("I", (), {"GetMetadata": lambda s, k: {"Camera Type": "ILCE-7M4", "Camera #": "B"}.get(k, "")})(); assert pl.from_resolve(item) == "A7M4 B" and pl.from_resolve(object()) == ""


def test_selects_sources_and_server():
    import threading, urllib.request
    from amg import selects as s, panel_server as ps, resolve_bridge as rb
    saved = []
    def monkey(o, k, v): saved.append((o, k, getattr(o, k))); setattr(o, k, v)
    srv = None
    try:
        p, mp, _ = _selects_project(monkey); src = mp.root.clips
        it = FakeItem("C2", 86400, 86500, src[1]); it.GetLeftOffset = lambda: 50
        it2 = FakeItem("C2", 86500, 86550, src[1]); it2.GetLeftOffset = lambda: 150
        p.tl.tracks["video"][0][:] = [it, it2]
        c = s.collect("timeline"); assert len(c) == 1 and c[0]["ranges"] == [[2.0, 8.0]]
        old = SelItem.GetClipProperty; monkey(SelItem, "GetClipProperty", lambda self, k: "50" if k == "FPS" else old(self, k))   # 50 fps file, 25 fps timeline
        assert s.collect("timeline")[0]["ranges"] == [[1.0, 5.0]]; monkey(SelItem, "GetClipProperty", old)
        # speech: nothing from outside the cut, and two parts of a clip are never joined into one take
        w = [{"word": x, "start": i * .5, "end": i * .5 + .45} for i, x in enumerate("weak muscles cause most of the back pain that people feel".split())]
        L = s._speech_lines([{"id": 0, "media": src[1].p, "duration": 20, "ranges": [[1.0, 2.6], [3.0, 5.0]], "_words": w, "_sound": {"db": [], "clip": []}}])
        got = [(t["start"], t["end"], t["text"]) for l in L for t in l["takes"]]
        assert sorted(x[2] for x in got) == ["back pain that people", "cause most of"] and all(any(a <= x[0] and x[1] <= b for a, b in ([1.0, 2.6], [3.0, 5.0])) for x in got)
        folder = os.path.dirname(src[0].p); open(os.path.join(folder, "._C1.mp4"), "w").close(); open(os.path.join(folder, "X.braw"), "w").close()
        assert [x["name"] for x in s.collect("folder", folder)] == ["B1.mp4", "C2.mp4", "C10.mp4", "X.braw"]
        mp.root.clips = []        # footage that is only on disk is imported when the timeline is made
        srv = ps.ThreadingHTTPServer(("127.0.0.1", 0), ps.Handler); threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        def call(path, body=None):
            q = urllib.request.Request(base + path, json.dumps(body).encode() if body is not None else None)
            try: return json.loads(urllib.request.urlopen(q).read())
            except urllib.error.HTTPError as e: return json.loads(e.read())
        assert call("/api/selects_name", {"short": "Knee"})["short"] == "Knee" and "Unknown stage" in call("/api/selects_stage", {"stage": "X"})["error"]
        assert call("/api/selects_plan", {"source": "folder", "folder": folder})["groups"][0]["clips"]
        assert "error" not in call("/api/selects_find", {"source": "folder", "folder": folder, "mode": "broll"}); _run_selects(s)
        st = call("/api/selects"); assert st["clips"][3]["issue"].startswith("Camera RAW") and len(st["broll"]) == 3 and st["lines"] == []
        assert call("/api/selects_options", {"strict": 95})["broll"][0]["verdict"]["why"]
        assert "Nothing is selected" in call("/api/selects_build", {"what": "broll"})["error"]
        call("/api/selects_options", {"strict": 40}); r = call("/api/selects_build", {"what": "broll"})
        assert r["clips"] >= 3 and mp.root.subs[-1].GetName() == os.path.basename(folder)
        d2 = tempfile.mkdtemp(); os.makedirs(d2 + "/01_VIDEO/A_ROLL/cam"); bins = {"a_roll": "A", os.path.basename(d2).lower(): "TOP"}
        assert s._bin_for(mp, mp.root, bins, d2 + "/01_VIDEO/A_ROLL/cam/x.mp4", d2) == "A" and s._bin_for(mp, mp.root, bins, d2 + "/y.mp4", d2) == "TOP"
        ps.save_settings({"ai": "off"}); assert "switched off" in call("/api/selects_meaning", {})["error"]
        assert "error" in call("/api/selects_thumb?clip=77&t=1") and "error" in call("/api/selects_line", {"id": 5})
    finally:
        if srv: srv.shutdown()
        ps.save_settings({"ai": "on"})
        for o, k, v in reversed(saved): setattr(o, k, v)


def test_clip_length_is_right_in_both_ways_of_counting():
    from amg import projects, resolve_bridge as rb
    rb._resolve = FakeResolve(); _, restore = _fakes(); mp = rb.project().GetMediaPool()
    try:
        projects.create(tempfile.mkdtemp())
        for mp.exclusive in (False, True, True):
            it = rb.place_clip(FakeMPItem("/a.mov"), 2, 1.0, 1)
            assert it.GetEnd() - it.GetStart() == 25 and rb.timeline().tracks["video"][0].count(it) == 1
        assert len(rb.timeline().tracks["video"][0]) == 4  # the short try is gone
    finally:
        rb._end_extra[0] = 0; restore()


def test_effects_are_checked_and_go_to_the_right_place():
    from amg import brand, drafts, effects, hyperframes_render as hfr, projects, resolve_bridge as rb, server as srv
    _, restore = _fakes(); keep = rb.render_timeline_proxy; rb, tl, made, rb.render_timeline_proxy = _footage_project()
    from amg import footage; footage.analyze()
    try:
        bad = lambda r, word: "error" in r and word in r["error"]
        assert bad(srv.eg_effect(1, [{"kind": "sparkle"}]), "There are") and bad(srv.eg_effect(1, [{"kind": "grain"}]), "end_sec")
        assert bad(srv.eg_effect(1, [{"kind": "shine"}]), "add_effects") and bad(srv.eg_effect(1, [{"kind": "rgb", "color": "red"}]), "RRGGBB")
        r = srv.eg_effect(1.0, [{"kind": "punch", "strength": 9}, {"kind": "rgb", "at": .1}]); d = drafts.get(r["draft"])
        assert d["template"] == "Shot" and d["props"]["fx"][0] == {"kind": "push", "strength": 2.0} and srv.covers_frame(d), d
        assert bad(srv.eg_effect(1.2, [{"kind": "shake"}]), "already")
        kit = brand.load(rb.WORK_DIR)
        page = drafts.live_dir(d, kit); html = open(os.path.join(page, "index.html")).read()
        assert len(os.listdir(os.path.join(page, "a"))) == round((d["t1"] - d["t0"]) * 25) and "data-motion-blur" not in html and "fx.js" in html
        g = srv.eg_effect(1.0, [{"kind": "dust"}], end_sec=3.0); g = drafts.get(g["draft"])
        assert g["template"] == "Scene" and g["props"]["effect"] and not srv.covers_frame(g)
        c = srv.eg_caption("hi there", 3, 5)["draft"]
        assert bad(srv.add_effects(c, [{"kind": "trail"}]), "footage") and bad(srv.add_effects(c, [{"kind": "shake", "at": 9}]), "after the end")
        out = srv.add_effects(c, [{"kind": "shake", "at": .5}], motion_blur=2); assert out["effects"] and out["motion_blur"] == 2, out
        work = tempfile.mkdtemp(); hfr.build_project("Caption", drafts.get(c)["props"], kit, 1080, 1920, 2, work)
        html = open(os.path.join(work, "index.html")).read()
        assert 'data-motion-blur="on" data-motion-blur-shutter="540"' in html and '<script src="fx.js">' in html
        assert srv.add_effects(c, [])["effects"] == []
        assert set(effects.KINDS) - effects.FOOTAGE_ONLY <= set(__import__("re").findall(r"^    (\w+)\(e, k\)", open(os.path.join(hfr.HF_DIR, "fx.js")).read(), 8))
    finally:
        rb.render_timeline_proxy = keep; restore()


def test_camera_flow_measures_a_pan():
    from amg import effects
    from PIL import Image
    rng = np.random.default_rng(1); big = np.asarray(Image.fromarray(rng.integers(0, 255, (40, 60), np.uint8)).resize((900, 480), Image.BICUBIC))
    d = tempfile.mkdtemp(); fs = []
    for i in range(4):
        fs.append(os.path.join(d, f"{i}.png")); Image.fromarray(big[:, 100 + 16 * i:100 + 16 * i + 320]).save(fs[-1])
    flow = effects.camera_flow(fs)
    assert len(flow) == 4 and all(abs(x + .05) < .006 and abs(y) < .006 for x, y in flow), flow


def test_working_files_stay_in_the_project():
    from amg import projects, resolve_bridge as rb
    rb._resolve = FakeResolve(); _, restore = _fakes()
    try:
        d = tempfile.mkdtemp(); os.makedirs(os.path.join(d, "00_ADMIN")); projects.create(d); rb._holder_cache.clear()
        p = rb.holder_item().p
        assert p.startswith(os.path.join(d, "00_ADMIN", "Hub") + os.sep) and rb._is_ours(type("I", (), {"GetMediaPoolItem": lambda s: FakeMPItem(p)})())
        assert rb.cache_dir("settings").startswith(d) and sorted(x for x in os.listdir(d) if x[0] == ".") == []
    finally:
        restore()

def test_window_server_notices_an_update(monkeypatch):
    from amg import panel_server as ps
    assert ps.installed_version() == ps.__version__ and not ps.outdated()
    monkeypatch.setattr(ps, "__version__", "0.0.1"); assert ps.outdated()
    monkeypatch.setitem(ps.RENDER, "running", True); assert not ps.outdated()  # never in the middle of work
