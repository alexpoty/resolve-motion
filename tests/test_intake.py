"""Autosort and Grabber, on temporary folders and a fake Resolve."""
import os, sys, tempfile, time, wave, zipfile
import pytest
sys.path.insert(0, os.path.dirname(__file__))
from test_all import FakeResolve, FakeItem
from amg import speech
from amg import intake as it, projects, resolve_bridge as rb


def put(*parts, data=b"x"):
    f = os.path.join(*parts); os.makedirs(os.path.dirname(f), exist_ok=True)
    open(f, "wb").write(data); return f


def sound(path, sec):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(1); w.setframerate(100); w.writeframes(b"\x80" * int(sec * 100))
    return path


def files(root):
    return sorted(os.path.relpath(os.path.join(b, f), root) for b, _, fs in os.walk(root) for f in fs if "Hub" not in b and "04_GRAPHICS/TL" not in b)


def setup():
    rb._resolve = FakeResolve(); it._next_import[0] = 0; it._sizes.clear(); it.grab_stop()
    speech._unknown.clear(); speech.hear = lambda p: "a_roll" if "talk" in p else "b_roll"
    root = os.path.realpath(tempfile.mkdtemp())
    for t, subs in it.TEMPLATE.items():
        for x in subs or [""]: os.makedirs(os.path.join(root, t, x), exist_ok=True)
    projects.create(root)
    it.make_bins()
    return root, rb.project().GetMediaPool()


def heard():
    for _ in range(200):
        if not speech.JOB["running"]: return
        time.sleep(0.01)
    assert False


def bins(mp):
    out = {}
    def walk(f, path):
        for x in f.subs:
            out["/".join(path + [x.n])] = [os.path.basename(c.p) for c in x.clips]; walk(x, path + [x.n])
    walk(mp.root, []); return out


def test_project_file_lives_in_admin_and_bins_repeat_the_folders():
    root, mp = setup()
    assert os.path.exists(f"{root}/00_ADMIN/Hub/project.json") and not os.path.exists(f"{root}/.motion")
    b = bins(mp)
    assert "02_AUDIO/MUSIC" in b and "07_EXPORTS/SOCIAL" in b and not any("Hub" in x for x in b) and it.make_bins() == {"bins": 0}
    os.makedirs(f"{root}/01_VIDEO/fx3"); os.makedirs(f"{root}/from client")
    assert it.make_bins() == {"bins": 1} and "01_VIDEO/fx3" in bins(mp) and "from client" not in bins(mp)
    moved = root + "_moved"; os.rename(root, moved)
    projects.open_folder(moved)
    assert projects.active()["folder"] == moved and it.state()["media"] == moved
    new = tempfile.mkdtemp(); os.makedirs(f"{new}/00_ADMIN"); pid = projects.active()["id"]
    projects.duplicate(pid, new)
    assert os.path.exists(f"{new}/00_ADMIN/Hub/project.json") and projects.active()["folder"] == new


def test_loose_files_go_to_the_structure_and_back():
    root, mp = setup()
    sound(f"{root}/Sunny day.wav", 60); sound(f"{root}/door.wav", 2); sound(f"{root}/VO_take1.wav", 40)
    for n in ("C0001.MP4", "C0001M01.XML", "pexels-city.mp4", "photo.jpg", "client logo.png", "Script v2.docx", "brief.pdf", "x.zzz", "half.mp4.part"):
        put(root, n)
    before = files(root); pl = it.plan()
    assert files(root) == before and [x["name"] for x in pl["left"]] == ["x.zzz"]
    assert it.sort_now()["moved"] == 10
    now = files(root)
    for f in ("02_AUDIO/MUSIC/Sunny day.wav", "02_AUDIO/SFX/door.wav", "02_AUDIO/VOICEOVER/VO_take1.wav", "01_VIDEO/B_ROLL/C0001.MP4", "01_VIDEO/B_ROLL/C0001M01.XML",
              "01_VIDEO/STOCK/pexels-city.mp4", "01_VIDEO/STILLS/photo.jpg", "04_GRAPHICS/LOGOS/client logo.png",
              "00_ADMIN/Video Scripts/Script v2.docx", "00_ADMIN/Project Docs/brief.pdf", "x.zzz", "half.mp4.part"):
        assert f in now, f
    assert it.undo()["back"] == 10 and files(root) == before


def test_dropped_folders():
    root, mp = setup()
    put(root, "fx3", "C1.MP4"); put(root, "fx3", "C1M01.XML"); put(root, "fx3", "day2", "C2.MP4")
    put(root, "A7", "PRIVATE", "M4ROOT", "CLIP", "C9.MP4"); put(root, "A7", "PRIVATE", "M4ROOT", "THMBNL", "C9T01.JPG")
    sound(f"{root}/Music/song.wav", 50); sound(f"{root}/Music/Album/b.wav", 50)
    put(root, "from client", "a.mov"); put(root, "from client", "logo.svg"); put(root, "from client", "deep", "doc.pdf"); put(root, "from client", ".DS_Store")
    assert not it.sort_now()["errors"]
    assert [f for f in files(root) if not f.startswith(".")] == ["00_ADMIN/Project Docs/doc.pdf", "01_VIDEO/A7/PRIVATE/M4ROOT/CLIP/C9.MP4", "01_VIDEO/A7/PRIVATE/M4ROOT/THMBNL/C9T01.JPG",
        "01_VIDEO/B_ROLL/a.mov", "01_VIDEO/B_ROLL/fx3/C1.MP4", "01_VIDEO/B_ROLL/fx3/C1M01.XML", "01_VIDEO/B_ROLL/fx3/day2/C2.MP4", "02_AUDIO/MUSIC/Album/b.wav",
        "02_AUDIO/MUSIC/song.wav", "04_GRAPHICS/LOGOS/logo.svg"], files(root)
    assert not os.path.exists(f"{root}/from client") and not os.path.exists(f"{root}/Music")
    it.import_tick(); b = bins(mp)
    assert b["01_VIDEO/B_ROLL/fx3"] == ["C1.MP4"] and b["01_VIDEO/B_ROLL/fx3/day2"] == ["C2.MP4"] and b["01_VIDEO/A7"] == ["C9.MP4"]
    assert b["02_AUDIO/MUSIC"] == ["song.wav"] and b["02_AUDIO/MUSIC/Album"] == ["b.wav"]
    r = it.undo()  # imported: they stay, or the clips would go offline
    assert os.path.exists(f"{root}/01_VIDEO/B_ROLL/fx3/C1.MP4") and "fx3" in r["in_use"] and os.path.exists(f"{root}/from client/deep/doc.pdf")


def test_used_files_never_move():
    root, mp = setup()
    a, b = put(root, "used.mp4"), put(root, "cam", "used2.mp4"); put(root, "seq_001.png"); put(root, "free.mp4")
    mp.SetCurrentFolder(mp.root); mp.ImportMedia([a, b, f"{root}/seq_[001-009].png"])
    d = os.path.join(root, "00_ADMIN", "Hub", "previews"); g = put(root, "inmotion.jpg")
    projects._write(os.path.join(d, "drafts.json"), [{"id": "1", "props": {"source": g}}])
    r = it.sort_now()
    assert r["moved"] == 1 and {x["name"]: x["why"] for x in r["left"]} == {"used.mp4": "used in Resolve", "cam": "used in Resolve",
        "seq_001.png": "used in Resolve", "inmotion.jpg": "used in Motion"}
    # another Resolve project is open: nothing can be checked, so nothing moves by itself
    put(root, "new.mp4"); rb._resolve = FakeResolve(); rb._resolve.p.name = "Other"
    assert it.sort_now()["need_confirm"] and os.path.exists(f"{root}/new.mp4")


def test_nothing_is_overwritten():
    root, _ = setup()
    put(root, "01_VIDEO", "B_ROLL", "a.mp4", data=b"old"); put(root, "a.mp4", data=b"new")
    it.sort_now()
    assert open(f"{root}/01_VIDEO/B_ROLL/a.mp4", "rb").read() == b"old" and open(f"{root}/01_VIDEO/B_ROLL/a 2.mp4", "rb").read() == b"new"


def test_auto_takes_only_new_finished_files():
    root, _ = setup()
    put(root, "old.mp4"); it.set_auto(True)
    f = put(root, "new.mp4")
    assert it.auto_tick() == 0
    open(f, "ab").write(b"more")  # still growing
    assert it.auto_tick() == 0 and it.auto_tick() == 0
    heard(); assert it.auto_tick() == 1  # after listening to it
    assert os.path.exists(f"{root}/old.mp4") and os.path.exists(f"{root}/01_VIDEO/B_ROLL/new.mp4")
    it.undo(); it.auto_tick(); it.auto_tick(); it.auto_tick()
    assert os.path.exists(f"{root}/new.mp4")  # undone files are left alone


def test_media_folder_is_found_above_and_can_be_changed():
    rb._resolve = FakeResolve()
    video = os.path.realpath(tempfile.mkdtemp())
    for x in ("01_VIDEO", "02_AUDIO", "04_GRAPHICS/TITLES/14-01-2027"): os.makedirs(os.path.join(video, x))
    projects.create(f"{video}/04_GRAPHICS/TITLES/14-01-2027")
    assert it.state()["media"] == video
    other = os.path.realpath(tempfile.mkdtemp()); it.set_media(other)
    assert it.state()["media"] == other and it.state()["chosen"]
    for bad in ("/", "~", "/nope"):
        try: it.set_media(bad); assert False
        except it.IntakeError: pass


def test_grabber():
    root, mp = setup()
    dl = tempfile.mkdtemp(); sound(f"{dl}/before.wav", 60)
    it.grab_start(dl)
    os.rename(f"{dl}/before.wav", f"{dl}/renamed.wav"); put(dl, "invoice.pdf"); put(dl, "clip.mp4")
    sound(f"{dl}/track.wav", 60); open(f"{dl}/busy.mp3", "wb").write(b"1"); put(dl, "busy.mp3.crdownload")
    sound(f"{dl}/whoosh 3.wav", 1); src = sound(f"{tempfile.mkdtemp()}/stem.wav", 60)
    with zipfile.ZipFile(f"{dl}/pack.zip", "w") as z: z.write(src, "../../evil/drums.wav"); z.writestr("license.txt", "x")
    with zipfile.ZipFile(f"{dl}/other.zip", "w") as z: z.writestr("a.txt", "x"); z.writestr("b.txt", "x")
    assert it.grab_tick() == 0 and it.grab_tick() == 3 and it.grab_tick() == 0
    assert files(root) == ["02_AUDIO/MUSIC/drums.wav", "02_AUDIO/MUSIC/track.wav", "02_AUDIO/SFX/whoosh 3.wav"]
    assert sorted(os.listdir(dl)) == ["busy.mp3", "busy.mp3.crdownload", "clip.mp4", "invoice.pdf", "other.zip", "pack.zip", "renamed.wav"]
    it.import_tick()
    assert sorted(bins(mp)["02_AUDIO/MUSIC"]) == ["drums.wav", "track.wav"] and all(c["in_resolve"] for c in it.state()["caught"])
    # the project's disk is gone: downloads wait, then arrive
    sound(f"{dl}/late.wav", 60); it.grab_tick(); os.rename(root, root + "_off")
    assert it.grab_tick() == 0 and it.GRAB["error"] and os.path.exists(f"{dl}/late.wav")
    os.rename(root + "_off", root)
    assert it.grab_tick() == 1 and not it.GRAB["error"]
    assert it.grab_tick(now=it.GRAB["last"] + it.IDLE_OFF + 1) == 0 and not it.GRAB["on"]


def test_import_waits_for_the_right_project():
    root, _ = setup(); right = rb._resolve
    put(root, "a.mp4"); it.sort_now()
    rb._resolve = FakeResolve(); rb._resolve.p.name = "Other"
    assert it.import_tick() == 0 and it.state()["waiting"] == 1 and not bins(rb.project().GetMediaPool())
    rb._resolve = right; it._next_import[0] = 0
    assert it.import_tick() == 1 and it.state()["waiting"] == 0


def test_routes():
    root, _ = setup(); saved = {}
    h = lambda what, data={}, busy=False: it.handle(what, data, {"downloads_dir": tempfile.gettempdir()}, saved.update, busy)
    assert h("bins")[1] == 200 and h("plan")[1] == 200 and h("sort", busy=True)[1] == 409 and h("nope")[1] == 404
    assert h("grab", {"on": True, "url": "file:///etc"})[1] == 400 and h("grab", {"on": True, "url": "artlist.io"})[1] == 200
    assert saved["grab_site"] == "https://artlist.io" and it.GRAB["on"] and h("grab", {})[1] == 200 and not it.GRAB["on"]


def test_checklist_ticks_itself_and_by_hand():
    from amg import checklist as ck
    root, mp = setup()
    look = lambda: (ck._facts.update(at=0), {s["id"]: s["done"] for s in ck.state()["steps"]})[1]
    s = look()
    assert s["folder"] and s["project"] and s["bins"] and not (s["cache"] or s["sorted"] or s["selects"] or s["music"] or s["export"])
    assert "rough" not in s and not s["dropped"]
    ck.set_full(True); ck.tick("color", True); sound(f"{root}/song.wav", 60); it.sort_now(); it.import_tick()
    ck.use_project_cache(); put(root, "07_EXPORTS", "SOCIAL", "reel.mp4")
    rb.timeline().name = "Hibbs_SELECTS_A_ROLL"
    s = look()
    assert s["color"] and "rough" in s and s["dropped"] and s["sorted"] and s["imported"] and s["cache"] and s["music"] and s["export"] and s["selects"] and not s["final"]
    assert rb.project().settings[ck.CACHE_KEY].startswith(f"{root}/00_ADMIN/Hub/")
    good = rb._resolve; rb._resolve = FakeResolve(); rb._resolve.p.name = "Other"
    assert look()["selects"]  # another project is open: what was seen stays
    rb._resolve = good; ck.tick("color", False); rb.timeline().name = "x"
    assert not look()["color"] and not look()["selects"]
    rb.project().SetSetting = lambda k, v: False; rb.project().settings.clear()
    try: ck.use_project_cache(); assert False
    except it.IntakeError as e: assert "by hand" in str(e)


def test_short_timeline_names():
    from amg import naming as nm
    for a, b in {"[46]_BrandonHibbs_EliteHP_2026": "BrandonHibbs", "08-01-2027-Patella tendon rehab": "Patella", "08.01.2027, Patel": "Patel", "14-01-2027": "Project",
                 "#46_ BrandonHibbs": "BrandonHibbs", "Ролик 3": "Ролик_3"}.items():
        assert nm.shorten(a) == b, (a, nm.shorten(a))
    for a, b in {"[49]_BrandonHibbs_WorldGym_2026": ("BrandonHibbs", "WorldGym"), "[47]_KidsHospital_Photo_Jan2026": ("KidsHospital", "Photo"),
                 "[48]_Doberman_KidsHospital_Walkthrough_2026": ("Doberman", "KidsHospital_Walkthrough"), "[43]_CarEdit_IS250_2026": ("CarEdit", "IS250")}.items():
        assert tuple(nm.parse_folder(a).values()) == b
    assert nm.parse_folder("Templates") is None and nm.parse_folder("08-01-2027-Patella tendon rehab") is None
    rb._resolve = FakeResolve(); root = os.path.join(os.path.realpath(tempfile.mkdtemp()), "[49]_BrandonHibbs_WorldGym_2026")
    for x in ("00_ADMIN", "01_VIDEO", "02_AUDIO", "04_GRAPHICS"): os.makedirs(os.path.join(root, x))
    projects.create(root + "/00_ADMIN")  # picked the admin folder itself: same project
    assert projects.active()["folder"] == root and os.path.exists(f"{root}/00_ADMIN/Hub/project.json") and nm.suggest(root)["client"] == "BrandonHibbs"
    video = "08-01-2027-Patella tendon rehab"
    assert nm.timeline_name("SELECTS", "A-roll", "fx3") == "WorldGym_A_ROLL_SELECTS_FX3" and nm.timeline_name("ASSEMBLY", short=nm.video_name(video)) == "Patella_ASSEMBLY"
    rb.timeline().name = "Patella_ROUGH_CUT"
    assert nm.timeline_name("ROUGH_CUT", short="Patella") == "Patella_ROUGH_CUT_V2" and nm.video_name("Patella_ROUGH_CUT_V2") == "Patella"
    nm.set_short_name("Gym")
    assert nm.timeline_name("SELECTS", "B_ROLL") == "Gym_B_ROLL_SELECTS" and nm.video_name("Timeline 1") == nm.video_name("WorldGym_RAW") == "Gym"
    assert [nm.stage_of(x) for x in ("Patel final cut v3", "TL_A_ROLL_SELECTS", "TL_fx3_RAW", "Drawing")] == ["FINAL_CUT", "SELECTS", "RAW", None]



@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")  # nap() ends the loop this way
def test_background_import_waits_for_selects():
    """The background loop leaves the Media Pool alone while a timeline is built or footage is searched."""
    import threading
    from amg import intake, panel_server as ps, selects
    ran, saved = [], (intake.grab_tick, intake.auto_tick, intake.import_tick, intake.time.sleep)
    done = threading.Event()

    def nap(sec):  # ends the loop's thread when the test is over
        if done.wait(0.01):
            raise SystemExit
    intake.time = type("T", (), {**{k: getattr(time, k) for k in ("time", "strftime", "localtime")}, "sleep": staticmethod(nap)})
    intake.grab_tick, intake.auto_tick, intake.import_tick = (lambda n=n: ran.append(n) for n in ("grab", "auto", "import"))
    try:
        selects.JOB["running"] = True
        assert ps.resolve_busy()
        intake.watch(ps.resolve_busy, ps.POOL)
        time.sleep(0.15); assert "grab" in ran and "import" not in ran and "auto" not in ran
        with ps.POOL:
            selects.JOB["running"] = False
            time.sleep(0.15); assert "import" not in ran
        time.sleep(0.15); assert "import" in ran
    finally:
        done.set(); selects.JOB["running"] = False; time.sleep(0.05)
        intake.time = time
        intake.grab_tick, intake.auto_tick, intake.import_tick = saved[:3]


def test_clips_in_master_go_to_the_bins():
    root, mp = setup()
    away = tempfile.mkdtemp()
    paths = [put(away, "C0001.MP4"), put(away, "B-roll gym.mov"), sound(f"{away}/song.wav", 60), put(root, "01_VIDEO", "A_ROLL", "C2.MP4"),
             put(root, "01_VIDEO", "A7", "PRIVATE", "M4ROOT", "CLIP", "C9.MP4"), put(root, "loose.mov"), put(away, "x.zzz"), put(away, "Caption_1234567890123.mov"), ""]
    rb.import_media(paths, mp.root)
    rb.project().tl = mp.tl = None  # an empty project has no timeline yet
    disk = files(root); pl = it.plan()
    assert len(pl["clips"]) == 6 and [x["name"] for x in pl["clips_left"]] == ["x.zzz"] and len(mp.root.clips) == 9
    try: it.sort_now(resolve="Client"); assert False
    except it.IntakeError: pass
    r = it.sort_now(resolve=pl["resolve"]); b = bins(mp)
    assert r["clips"] == 6 and not r["moved"] and not r["errors"] and files(root) == disk
    assert b["01_VIDEO/B_ROLL"] == ["C0001.MP4", "B-roll gym.mov", "loose.mov"] and not b["01_VIDEO"] and b["02_AUDIO/MUSIC"] == ["song.wav"]
    assert b["01_VIDEO/A_ROLL"] == ["C2.MP4"] and b["01_VIDEO/A7"] == ["C9.MP4"] and len(mp.root.clips) == 3
    assert it.state()["undo"] == 6
    v = next(x for x in next(x for x in mp.root.subs if x.n == "01_VIDEO").subs if x.n == "B_ROLL"); mp.MoveClips([v.clips[0]], next(x for x in mp.root.subs if x.n == "05_VFX"))
    assert it.undo()["clips"] == 5 and bins(mp)["05_VFX"] == ["C0001.MP4"] and not it.state()["undo"]
    mp.root.subs = []; pl = it.plan()  # no structure in Resolve yet: nothing moves
    assert not pl["clips"] and "Create structure" in " ".join(x["why"] for x in pl["clips_left"])


def test_talking_clips_are_a_roll_and_the_user_can_switch():
    root, mp = setup(); a = tempfile.mkdtemp()
    vid = next(x for x in mp.root.subs if x.n == "01_VIDEO")
    rb.import_media([put(a, "talk.mp4"), put(a, "wheel.mp4")], vid)  # an earlier sort left them loose in 01_VIDEO
    rb.import_media([put(a, "talk 2.mp4")], mp.root); put(root, "talk 3.mp4")
    assert it.plan()["listening"] == 4; heard(); pl = it.plan()
    assert not pl["listening"] and {c["name"]: c["folder"] for c in pl["clips"]} == {
        "talk.mp4": "01_VIDEO/A_ROLL", "talk 2.mp4": "01_VIDEO/A_ROLL", "wheel.mp4": "01_VIDEO/B_ROLL"}
    own = {next(c["key"] for c in pl["clips"] if c["name"] == "wheel.mp4"): "stock", pl["moves"][0]["key"]: "b_roll", "x": "zzz"}
    assert it.plan(own)["moves"][0]["folder"] == "01_VIDEO/B_ROLL"
    assert it.sort_now(own=own)["clips"] == 3 and os.path.exists(f"{root}/01_VIDEO/B_ROLL/talk 3.mp4")
    b = bins(mp); assert b["01_VIDEO/A_ROLL"] == ["talk 2.mp4", "talk.mp4"] and b["01_VIDEO/STOCK"] == ["wheel.mp4"]
    assert not it.plan()["clips"] and it.undo()["clips"] == 3 and sorted(bins(mp)["01_VIDEO"]) == ["talk.mp4", "wheel.mp4"]


def test_bins_dropped_into_master():
    root, mp = setup(); a = tempfile.mkdtemp()
    def bin(name, *names, up=None):
        f = mp.AddSubFolder(up or mp.root, name)
        if names: rb.import_media([put(a, n) for n in names], f)
        return f
    bin("day 2", "talk b.mp4", up=bin("Car shoot", "w1.mp4", "w2.mp4")); bin("Mixed", "m.mp4", "pic.jpg"); bin("Songs", "voiceover.wav")
    bin("TL", "logo.png"); bin("Graphics of hub", "Caption_1234567890123.mov", "photo.jpg"); bin("Empty")
    it.plan(); heard(); before = bins(mp); pl = it.plan()
    assert {c["name"] for c in pl["clips"]} == {"w1.mp4", "w2.mp4", "talk b.mp4", "m.mp4", "pic.jpg", "voiceover.wav"}
    assert it.sort_now()["clips"] == 6; b = bins(mp)
    assert b["01_VIDEO/B_ROLL/Car shoot"] == ["w1.mp4", "w2.mp4"] and b["01_VIDEO/A_ROLL/Car shoot/day 2"] == ["talk b.mp4"]
    assert b["01_VIDEO/B_ROLL"] == ["m.mp4"] and b["01_VIDEO/STILLS"] == ["pic.jpg"] and b["02_AUDIO/MUSIC"] == ["voiceover.wav"]
    assert not {"Car shoot", "Mixed", "Songs"} & set(b) and {"TL", "Graphics of hub", "Empty", "01_VIDEO"} <= set(b)
    assert it.undo()["clips"] == 6 and {k: v for k, v in bins(mp).items() if k in before} == before


def test_silent_clip_needs_no_speech_support():
    import importlib, subprocess
    importlib.reload(speech); f = os.path.join(tempfile.mkdtemp(), "v.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=5", "-t", "2", f], check=True)
    assert speech.hear(f) == "b_roll"
    g = f[:-4] + "_loud.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-i", f, "-f", "lavfi", "-i", "sine", "-t", "2", g], check=True)
    from amg import transcribe
    old, transcribe.words = transcribe.words, lambda *a, **k: [{"text": w, "start": i * .5, "end": i * .5 + .45} for i, w in enumerate("hello this is my new gym".split())]
    try: assert speech.hear(g) == "a_roll"
    finally: transcribe.words = old
