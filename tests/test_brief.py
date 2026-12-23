"""Brief: works by hand and without Resolve; Claude is asked only by ask_ai."""
import io, json, os, sys, tempfile, threading, time, urllib.error, urllib.parse, urllib.request, zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_all import FakeResolve  # noqa: E402  (sets the work folder of the tests)
from amg import brand as bk, brief as b, checklist, engines, intake, panel_server as ps, projects, resolve_bridge as rb, selects  # noqa: E402

H = lambda what, /, **data: b.handle(what, data, {"ai": "on"})


def setup(tree=True):
    rb._resolve = FakeResolve()
    root = os.path.join(os.path.realpath(tempfile.mkdtemp()), "[5]_Client_Knee_2026")
    os.makedirs(root)
    for t, subs in (intake.TEMPLATE.items() if tree else []):
        for x in subs or [""]: os.makedirs(os.path.join(root, t, x), exist_ok=True)
    projects.create(root)
    b.JOB.update(running=False, error=None, note="", script=None)
    return root


def answers(monkeypatch, *replies):
    asked, left = [], list(replies)
    def ask(prompt, settings, stop=None, web=False):
        ask.web = web
        asked.append(prompt); r = left.pop(0)
        if isinstance(r, Exception): raise r
        return "Here you are:\n```json\n" + json.dumps(r) + "\n```"
    monkeypatch.setattr(engines, "ask", ask)
    return asked


def run(what, **data):
    r, code = H("ai", what=what, **data)
    assert code == 200, r
    for _ in range(300):
        if not b.busy(): return b.state()
        time.sleep(.01)
    raise AssertionError("still running")


def test_by_hand_never_asks_claude_and_never_needs_resolve(monkeypatch):
    root = setup(); monkeypatch.setattr(engines, "ask", lambda *a: 1 / 0)
    def closed(): raise rb.ResolveError("Resolve is closed")
    monkeypatch.setattr(rb, "connect", closed, raising=False); monkeypatch.setattr(rb, "project", closed)
    st, _ = H("set", language="ru", fields={"goal": "Запись", "nonsense": "x"})
    assert st["fields"] == {"goal": "Запись"} and "Для кого видео" in st["questions"] and "Что должно измениться" not in st["questions"]
    i = H("idea", title="Knee", hook="Your knee clicks?")[0]["idea"]
    st, _ = H("new", idea=i); s = st["scripts"][0]
    assert [x["part"] for x in s["scenes"]] == ["Hook", "Body", "Body", "Payoff", "CTA"] and s["scenes"][0]["say"] == "Your knee clicks?" and st["script"] == s["id"]
    s["scenes"][1].update(say="Squat slowly", shots=[{"kind": "B", "what": "Knee", "size": "close", "place": "Gym"}, {"kind": "A", "what": "Coach", "size": "Wide", "place": "gym"}])
    st, _ = H("script", script=s)
    assert [(x["code"], x["size"]) for x in st["list"]] == [("V01-S02b", "Wide"), ("V01-S02a", "Close"), ("V01-S01", "")]
    H("shot", script=s["id"], id=st["list"][0]["id"], set={"done": True})
    assert b.progress() == {"started": True, "brief": False, "scripts": 1, "shots": 3, "filmed": 1}
    assert H("script_do", id=s["id"], do="delete")[0]["scripts"] == [] and H("restore")[0]["scripts"][0]["title"] == "Knee"
    H("set", mode="story"); assert [x["part"] for x in H("new")[0]["scripts"][-1]["scenes"]][-2:] == ["Moment", "After"]
    assert os.path.isfile(f"{root}/00_ADMIN/Hub/brief/brief.json") and H("nope")[1] == 404 and H("script", script={"id": "zz"})[1] == 400
    assert H("set", folder="/other", source="x")[1] == 409 and not b.load()["source"]      # typed for another project


def docx(text):
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w") as z: z.writestr("word/document.xml", f"<w:document><w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p><w:p><w:r><w:t>Two &amp;amp; three</w:t></w:r></w:p></w:body></w:document>")
    return f.getvalue()


def test_files_of_the_client_and_word_files():
    root = setup()
    b.add_document("../brief.docx", docx("One")); b.add_document("brief.docx", docx("One")); b.add_document("brief.docx", docx("Other"))
    assert b.load()["source"].startswith("One\nTwo &amp; three") and sorted(os.listdir(f"{root}/00_ADMIN/Project Docs")) == ["brief.docx", "brief_V2.docx"]
    for name, data in (("a.pdf", b"junk"), ("a.exe", b"x"), ("a.txt", b"  ")):
        try: b.add_document(name, data); assert False
        except b.BriefError: pass
    assert b.read_document("a.txt", "Привет".encode("utf-16")) == "Привет"
    s = H("new")[0]["scripts"][0]; s["title"] = 'Knee: "why" <1/2>'; s["scenes"][0].update(say="A & B\nnext", hint=""); H("script", script=s)
    r, _ = H("export", what="script", id=s["id"]); r2, _ = H("export", what="script", id=s["id"])
    assert os.path.dirname(r["path"]) == f"{root}/00_ADMIN/Video Scripts" and r2["file"].endswith("_V2.docx")
    assert "A & B\nnext" in b.read_document("x.docx", open(r["path"], "rb").read()) and H("export", what="shots")[1] == 200
    plain = setup(tree=False); s = H("new")[0]["scripts"][0]      # no structure of his: nothing but one scripts folder
    H("export", what="script", id=s["id"]); assert os.listdir(plain + "/scripts") and not os.path.exists(plain + "/00_ADMIN/Video Scripts")


SCRIPT = {"title": "New", "hooks": ["One?", "Two?"], "scenes": [{"part": "Hook", "say": "One?", "text": "ONE", "seconds": 0, "shots": [{"kind": "a", "size": "medium", "what": "Face", "place": "Gym"}]}, {"part": "CTA", "say": "Write me", "seconds": "x", "shots": None}]}


def test_claude_only_on_request(monkeypatch):
    setup(); b.set_rules("social", "MY COURSE RULES")
    asked = answers(monkeypatch, {"fields": {"goal": "Sales", "audience": "", "message": "M"}}, {"ideas": [{"title": "A", "hook": "h"}, {"title": "B"}, "junk"]}, SCRIPT, RuntimeError("limit reached"), {**SCRIPT, "title": "X"}, {"say": "Said better", "text": ""}, {"hooks": ["Three?", "One?"]})
    H("set", source="We sell knees", fields={"message": "Mine"}); assert not asked
    st = run("fill"); assert st["fields"] == {"message": "Mine", "goal": "Sales"} and "1 of" in st["job"]["note"]
    st = run("ideas", wish="about pain"); ids = [x["id"] for x in st["ideas"]]
    assert len(ids) == 2 and "MY COURSE RULES" in asked[1] and "about pain" in asked[1] and "Vyral" not in asked[1]
    st = run("script", ideas=ids)      # the limit ends on the second one: the first is kept
    assert [x["title"] for x in st["scripts"]] == ["A"] and "limit reached" in st["job"]["error"] and "by hand" in st["job"]["error"]
    sid = st["scripts"][0]["id"]
    st = run("script", script=sid, wish="shorter"); assert st["scripts"][0]["id"] == sid and st["scripts"][0]["undo"]
    st = run("scene", script=sid, scene=st["scripts"][0]["scenes"][0]["id"]); assert st["scripts"][0]["scenes"][0]["say"] == "Said better"
    assert H("script_do", id=sid, do="undo")[0]["scripts"][0]["scenes"][0]["say"] == "One?"
    assert run("hooks", script=sid)["scripts"][0]["hooks"] == ["One?", "Two?", "Three?"] and len(asked) == 7
    assert "switched off" in b.handle("ai", {"what": "ideas"}, {"ai": "off"})[0]["error"] and len(asked) == 7
    monkeypatch.setattr(engines, "ask", lambda p, s, stop, **k: stop.wait(5) and "")
    H("ai", what="ideas"); assert H("set", mode="story")[1] == 409 and H("ai", what="ideas")[1] == 400
    H("stop"); time.sleep(.1); assert not b.busy() and b.JOB["note"] == "Stopped"


def test_ideas_follow_the_clients_niche(monkeypatch):
    first = setup(); W = rb.WORK_DIR
    bk.save(W, "Smile Clinic", {"sources": {"site": "smile.example"}}); bk.activate(W, "Smile Clinic"); projects.update(client="Smile Clinic")
    try:
        film(("Old video", [], ["x"])); setup(); projects.update(client="Smile Clinic")
        study = {"fields": {"niche": "Dentist", "words": ["I am afraid of the drill"], "themes": "Fear"}, "pages": ["https://smile.example", "junk"]}
        asked = answers(monkeypatch, study, {"ideas": [{"title": "A", "theme": "Fear"}]}, {"ideas": [{"title": "B"}]}, SCRIPT)
        st = run("ideas")      # a client is enough, the brief is empty; the first time the niche is studied too
        assert len(asked) == 2 and "Link: smile.example" in asked[0] and "afraid of the drill" in asked[1] and "Old video" in asked[1] and st["ideas"][0]["theme"] == "Fear"
        assert st["client"]["niche"]["words"] == "I am afraid of the drill" and st["client"]["pages"] == ["https://smile.example"]
        H("niche", client="Smile Clinic", set={"words": "Mine"}); assert H("niche", client="Other", set={"words": "x"})[1] == 400
        H("set", mode="story"); st = run("ideas"); assert len(asked) == 3 and "Kama Muta" in asked[2] and "Mine" in asked[2]
        run("script", ideas=[st["ideas"][0]["id"]]); assert "Fear" in asked[3]
        bk.rename(W, "Smile Clinic", "Smile"); assert b.client()["niche"]["words"] == "Mine" and not bk.niche(W, "Smile Clinic") and "Smile Clinic" not in bk.list_brands(W)
        assert "_niche" not in bk.list_brands(W); bk.delete(W, "Smile"); assert not bk.niche(W, "Smile") and b.client() is None
    finally: bk.activate(W, "Default") if "Default" in bk.list_brands(W) else bk.activate(W, bk.DEFAULT["name"])
    assert "or choose a client" in run("ideas")["job"]["error"] and first


def test_pdf_to_print():
    from pypdf import PdfReader
    setup(); H("set", language="ru"); film(("Колено и бедро", ["Ещё начало"], ["Привет, это колено", "Очень длинно " * 300]))
    sid = b.load()["scripts"][0]["id"]
    d = b.load(); d["scripts"][0]["scenes"][0]["shots"] = [b._shot({"what": f"Кадр {i}", "place": "Зал" if i % 2 else "Улица"}) for i in range(20)]; b.save(d)
    for what in ("script", "shots"):
        r, code = b.handle("export", {"what": what, "id": sid, "as": "pdf"}, {}); assert code == 200 and r["file"].endswith(".pdf"), r
        text = "\n".join(p.extract_text() for p in PdfReader(r["path"]).pages); assert "Привет, это колено" in text and "Кадр 19" in text and "2 / " in text
    assert b.handle("export", {"what": "shots", "as": "exe"}, {})[1] == 400


def heard(*said):
    d = selects.load()
    d["lines"] = [{"id": i, "takes": [{"id": 0, "clip": 0, "start": i * 10, "end": i * 10 + 4, "text": t, "score": 80, "why": []}], "pick": 0, "best": 0, "on": True, "why": "", "close": False, "topic": ""} for i, t in enumerate(said)]
    selects.save(d)


def film(*scripts):
    for title, hooks, says in scripts:
        s = H("new")[0]; s = next(x for x in s["scripts"] if x["id"] == s["script"])
        s.update(title=title, hooks=hooks, scenes=[{"part": f"P{i}", "say": t} for i, t in enumerate(says, 1)]); H("script", script=s)


def test_footage_follows_the_script(monkeypatch):
    setup()
    film(("Knee", ["Three signs your knee is overloaded"], ["Your knee clicks when you squat", "Weak hips push the knee inside", "Strengthen the hips twice a week", "Write me the word knee"]),
         ("Back", [], ["Sitting does not destroy your back", "Stand up every forty minutes", "Write me the word knee"]))
    assert H("match")[0]["heard"] == 0 and "None of the scripts" in H("use")[0]["error"]
    heard("Stand up every forty minutes please", "Sitting doesn't destroy your back", "What are we having for lunch today", "Weak hips push the knee inside", "So your knee clicks when you squat", "Write me the word knee", "And your knee will thank you when hips do the work")
    r, _ = H("match"); got = [(x["video"], x["n"], x["state"]) for x in r["scenes"]]
    assert got == [(1, 1, "found"), (1, 2, "found"), (1, 3, "missing"), (1, 4, "found"), (2, 1, "found"), (2, 2, "found"), (2, 3, "missing")] and r["scenes"][6]["elsewhere"] == 1
    asked = answers(monkeypatch, {"links": [{"line": 6, "scene": 0}, {"line": 99, "scene": 0}, {"line": 2, "scene": 50}]})
    assert "Claude found 1 more" in run("link")["job"]["note"] and "lunch" in asked[0] and H("match")[0]["scenes"][2]["state"] == "found"
    assert H("use")[0] == {"lines": 6, "videos": 2}
    d = selects.load()
    assert [x["id"] for x in d["lines"]] == [4, 3, 6, 5, 1, 0, 2] and [x["on"] for x in d["lines"]] == [True] * 6 + [False] and d["lines"][0]["why"] == "V01-S01 P1" and d["lines"][-1]["why"] == "Not in the script" and d["topics"] == ["Knee", "Back"] and d["options"]["above"] is False
    assert H("match")[0]["scenes"][2]["state"] == "found"        # the order in Selects doesn't change what is matched
    heard("Weak hips push the knee inside", "Weak hips push the knee", "Your knee clicks when you squat", "Three signs your knee is overloaded", "Strengthen the hips twice a week write me the word knee")
    H("use"); why = {x["id"]: x["why"] for x in selects.load()["lines"]}
    assert why[1] == "Said again" and why[4].startswith("V01-S03") and "Another opening" in (why[2], why[3]) and H("match")[0]["scenes"][3]["state"] == "found"


def test_checklist_and_server(monkeypatch):
    root = setup(); steps = lambda: {x["id"]: x for x in checklist.state()["steps"]}
    s = steps(); assert s["brief"]["optional"] and not s["brief"]["done"] and not s["bins"]["optional"]      # footage only: not pushed to write a brief
    H("set", fields={"goal": "a", "audience": "b", "message": "c"}); s = steps(); assert s["brief"]["done"] and not s["script"]["optional"]
    srv = ps.ThreadingHTTPServer(("127.0.0.1", 0), ps.Handler); threading.Thread(target=srv.serve_forever, daemon=True).start()
    def call(path, body=None):
        q = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}{path}", body if isinstance(body, bytes) or body is None else json.dumps(body).encode())
        try: return json.loads(urllib.request.urlopen(q).read())
        except urllib.error.HTTPError as e: return json.loads(e.read())
    try:
        assert call("/api/brief")["claude"] is True and call("/api/brief_set", {"seconds": 45})["seconds"] == 45
        r = call("/api/brief_file?name=" + urllib.parse.quote("Бриф.txt") + "&folder=" + urllib.parse.quote(root), "Колено".encode()); assert r["file"] == "Бриф.txt" and r["source"] == "Колено"
        assert "Another project" in call("/api/brief_file?name=a.txt&folder=/x", b"x")["error"]
        monkeypatch.setattr(ps, "installed_version", lambda: "9.9.9"); assert ps.outdated()
        b.JOB["running"] = True; assert not ps.outdated()      # an update waits for Claude's answer
        try: ps.switch_project(lambda: None); assert False
        except projects.ProjectError: pass
        finally: b.JOB["running"] = False; monkeypatch.setattr(ps, "installed_version", lambda: ps.__version__)
        projects.close() if hasattr(projects, "close") else monkeypatch.setattr(projects, "active", lambda: None)
        assert call("/api/brief") == {"project": False} and "error" in call("/api/brief_set", {"seconds": 5})
    finally: srv.shutdown()
