"""Live check, run by hand with DaVinci Resolve open: do clips really follow their files, with trims, grade and markers?

    AMG_WORK_DIR=<empty folder> python tests/live_follow.py <empty folder for the test files>

Works only in its own Resolve project (ZZ_HubFollowTest), made here and deleted at the end, on files made here.
Refuses to start while another project with a timeline is open, so nobody's work is switched away.
"""
import json, os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from amg import intake as it, projects, resolve_bridge as rb
from amg.audio import ffmpeg_exe

NAME, out = "ZZ_HubFollowTest", {}


def ff(*a):
    subprocess.run([ffmpeg_exe(), "-v", "error", "-y", *a], check=True)


def shot(path):
    """Average colour of the frame under the playhead: changes if the grade is lost or the clip is offline."""
    import numpy as np
    from PIL import Image
    rb.project().ExportCurrentFrameAsStill(path)
    for _ in range(50):
        if os.path.exists(path) and os.path.getsize(path): break
        time.sleep(0.1)
    return [round(float(x), 1) for x in np.asarray(Image.open(path).convert("RGB")).reshape(-1, 3).mean(0)]


def facts(root, n):
    tl, r = rb.timeline(), []
    for kind in ("video", "audio"):
        for i in range(1, tl.GetTrackCount(kind) + 1):
            for x in tl.GetItemListInTrack(kind, i) or []:
                m = x.GetMediaPoolItem()
                r.append({"name": x.GetName(), "kind": kind, "start": x.GetStart(), "end": x.GetEnd(), "left": x.GetLeftOffset(), "color": x.GetClipColor(),
                          "markers": sorted(x.GetMarkers() or {}), "pool_markers": sorted(m.GetMarkers() or {}) if m else None, "online": bool(m) and os.path.exists(m.GetClipProperty("File Path"))})
    return {"items": r, "picture": shot(os.path.join(root, f"still{n}.png"))}


def main(work):
    lib, root = os.path.join(work, "library"), os.path.join(work, "[00]_Test_Follow_2026")
    pm = rb.resolve().GetProjectManager()
    now = pm.GetCurrentProject()
    if now and now.GetTimelineCount():
        sys.exit(f"Another project is open: {now.GetName()}. Close it first.")
    before = now.GetName() if now else None
    for t, subs in it.TEMPLATE.items():
        for x in subs or [""]: os.makedirs(os.path.join(root, t, x))
    os.makedirs(lib)
    ff("-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=25", "-f", "lavfi", "-i", "anoisesrc=a=0.01", "-t", "10", "-pix_fmt", "yuv420p", f"{root}/WHEEL.mp4")
    ff("-f", "lavfi", "-i", "testsrc=size=1280x720:rate=25", "-t", "8", "-pix_fmt", "yuv420p", f"{lib}/drone.mp4")
    ff("-f", "lavfi", "-i", "sine=f=300", "-t", "2", f"{lib}/whoosh.wav")
    p = pm.CreateProject(NAME)
    if not p: sys.exit("Resolve did not create the test project")
    try:
        p.SetSetting("timelineFrameRate", "25")
        projects.create(root); it.make_bins()
        mp = p.GetMediaPool(); mp.SetCurrentFolder(mp.GetRootFolder())
        wheel, drone, hit = (mp.ImportMedia([f])[0] for f in (f"{root}/WHEEL.mp4", f"{lib}/drone.mp4", f"{lib}/whoosh.wav"))
        wheel.AddMarker(20, "Red", "pool", "", 1)
        mp.CreateEmptyTimeline("T"); p.SetCurrentTimeline(p.GetTimelineByIndex(1))
        items = mp.AppendToTimeline([{"mediaPoolItem": wheel, "startFrame": 50, "endFrame": 120}, {"mediaPoolItem": drone, "startFrame": 30, "endFrame": 90}])
        mp.AppendToTimeline([{"mediaPoolItem": hit}])
        items[0].AddMarker(5, "Blue", "item", "", 1); items[0].SetClipColor("Orange")
        out["graded"] = items[0].SetCDL({"NodeIndex": "1", "Slope": "1.6 0.7 0.5", "Offset": "0 0 0", "Power": "1 1 1", "Saturation": "1"})
        rb.resolve().OpenPage("color"); rb.timeline().SetCurrentTimecode("01:00:01:00"); time.sleep(2)
        a = out["before"] = facts(work, 1)
        pl = it.plan()
        for _ in range(120):
            if not it.speech.JOB["running"]: break
            time.sleep(1)
        pl = it.plan(); out["plan"] = {"moves": [[m["name"], m["folder"], m["used"]] for m in pl["moves"]], "clips": [[c["name"], c["folder"], c["copy"]] for c in pl["clips"]],
                                       "left": pl["left"] + pl["clips_left"], "listen": dict(it.speech.JOB)}
        t = time.time(); out["sort"] = it.sort_now(resolve=pl["resolve"]); out["seconds"] = round(time.time() - t, 1); time.sleep(1)
        b = out["after"] = facts(work, 2)
        out["files"] = sorted(os.path.relpath(c.GetClipProperty("File Path"), work) for c in (wheel, drone, hit))
        out["undo"] = it.undo(); time.sleep(1)
        c = out["undone"] = facts(work, 3)
        out["files_undone"] = sorted(os.path.relpath(x.GetClipProperty("File Path"), work) for x in (wheel, drone, hit))
        near = lambda x, y: all(abs(i - j) < 1 for i, j in zip(x["picture"], y["picture"]))
        out["ok"] = a["items"] == b["items"] == c["items"] and near(a, b) and near(a, c) and all(x["online"] for x in b["items"]) and not out["sort"]["errors"]
    finally:
        pm.SaveProject(); pm.CloseProject(p)
        if before: pm.LoadProject(before)
        out["test project deleted"] = pm.DeleteProject(NAME)
        print(json.dumps(out, indent=1, ensure_ascii=False))


main(os.path.abspath(sys.argv[1]))
