// Files: folder structure, sorting, and Grabber for downloaded music. Server side: amg/intake.py
(() => {
  let box, side, timer = 0, plan = null, kinds = {}, heard = "", places = { leave: "Don't copy, leave the file there" }, note = "", made = false;
  const css = `
    .files-page { max-width:860px; margin:0 auto; padding:24px 20px 110px; }
    .files-page h2 { font-size:32px; letter-spacing:-.03em; }
    .files-steps { display:flex; gap:8px; flex-wrap:wrap; margin:16px 0; }
    .files-row { display:flex; gap:10px; align-items:center; padding:5px 0; }
    .files-row > span:first-child { flex:1; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
    .files-row > .hint { max-width:55%; text-align:right; }
    .files-check { display:flex; gap:8px; align-items:center; margin:8px 0; } .files-check input { width:auto; }
    .files-row select { width:auto; min-height:30px; max-width:55%; }
    .files-path { word-break:break-all; } .files-list { max-height:42vh; overflow:auto; }
    .files-chips { display:flex; flex-wrap:wrap; gap:6px; margin:10px 0; } .files-line { display:flex; gap:8px; align-items:center; margin:8px 0; }`;
  const files = (n, w = "file") => `${n} ${w}${n === 1 ? "" : "s"}`;
  const size = n => n > 1e9 ? (n / 1e9).toFixed(1) + " GB" : n > 1e6 ? Math.round(n / 1e6) + " MB" : Math.max(1, Math.round(n / 1e3)) + " KB";
  const row = (a, b, btn) => {
    const d = document.createElement("div"); d.className = "files-row";
    d.innerHTML = `<span>${esc(a)}</span><span class="hint">${esc(b || "")}</span>`;
    if (btn) d.appendChild(btn); return d;
  };
  const button = (text, run, primary) => {
    const b = document.createElement("button"); b.className = "btn" + (primary ? " primary" : ""); b.textContent = text; b.onclick = run; return b;
  };
  const q = (el, name) => el.querySelector(`[data-f="${name}"]`);

  async function run(what, body, say) {
    note = "Working…"; if (box) q(box, "note").textContent = note;
    const r = await post("/api/files_" + what, body).catch(() => ({ error: "The hub's server is not responding" }));
    note = r.error || (say ? say(r) : ""); if (!r.error) plan = null;
    await load(); return r;
  }
  async function pick(prompt, current) {
    const r = await post("/api/pick_folder", { prompt, current });
    if (r.error) { note = r.error; load(); }
    return r.path;
  }
  async function look() { kinds = {}; note = "Looking at the files…"; q(box, "note").textContent = note; await replan(); }
  async function replan() {
    const r = await post("/api/files_plan", { kinds }).catch(() => ({ error: "The hub's server is not responding" }));
    const n = r.error ? 0 : r.moves.length + r.left.length + r.clips.length + r.clips_left.length;
    plan = n ? r : null; note = r.error || (n ? "" : nothing(r)); load();
  }
  // Says where it looked, so an empty answer is never a riddle
  const nothing = r => `Nothing to sort. No loose files in “${r.root.split("/").pop()}” on disk, and `
    + (r.resolve ? `no loose clips in Master, 01_VIDEO or 02_AUDIO of “${r.resolve}”.` : "Resolve could not be checked: open this video's project there and press Sort files again.");
  const sorted = r => r.need_confirm ? "Resolve can't be checked right now. Press Sort again."
    : [r.moved ? `Moved ${files(r.moved, "item")} on disk.` : "", r.copied ? `Copied ${files(r.copied)} into the project.` : "", r.clips ? `Moved ${files(r.clips, "clip")} to the bins in Resolve.` : ""].filter(Boolean).join(" ") + (r.errors.length ? " Not moved: " + r.errors.join("; ") : "");
  // Where an item goes, as a list to pick another place from
  function where(m, prefix = "") {
    const sel = document.createElement("select"); sel.setAttribute("aria-label", "Where to put " + (m.group || m.name));
    const add = (v, t) => sel.add(new Option(t, v));
    add(m.leave ? "leave" : m.own || "", m.leave ? places.leave : "→ " + prefix + m.folder + (m.new_folder ? ", new folder" : ""));
    m.choices.filter(k => k !== m.kind && !(k === "leave" && m.leave) && places[k]).forEach(k => add(k, places[k]));
    if (m.leave) add("copy", "Copy into the project"); else if (m.own) add("", "Automatic");
    sel.onchange = () => { sel.blur(); if (sel.value) kinds[m.key] = sel.value; else delete kinds[m.key]; replan(); };
    return sel;
  }
  function item(m, name, prefix) {
    if (!(m.choices || []).length) return row(name, "→ " + (prefix || "") + m.folder + (m.new_folder ? ", new folder" : ""));
    return row(name, "", where(m, prefix));
  }
  const undone = r => [r.back || !(r.clips || r.copies) ? `Put back ${files(r.back, "item")}.` : "", r.clips ? `Put ${files(r.clips, "clip")} back.` : "", r.copies ? `${files(r.copies, "clip")} use${r.copies === 1 ? "s" : ""} the original again.` : "",
    r.kept.length ? `Copies still in the project: ${r.kept.join(", ")}.` : ""].filter(Boolean).join(" ") + (r.in_use.length ? ` Already used, left in place: ${r.in_use.join(", ")}.` : "")
    + (r.failed.length ? ` Could not put back: ${r.failed.join(", ")}.` : "");
  const binned = r => r.bins ? `Made ${files(r.bins, "bin")} in Resolve.` : "Resolve already has all the bins.";

  function main(el) {
    box = el;
    el.innerHTML = `<style>${css}</style><div class="files-page">
      <h2>Project files</h2><div class="hint files-path" data-f="root"></div>
      <div data-f="check" style="margin-top:14px"></div>
      <div class="files-steps" data-f="steps"></div>
      <div data-f="note" role="status"></div><div data-f="state" class="hint"></div>
      <div class="files-list" data-f="list"></div>
      <label class="files-check"><input type="checkbox" data-f="auto"> Sort new files automatically</label>
      <label class="files-check"><input type="checkbox" data-f="res"> Add sorted files to the matching bins in Resolve</label>
      <details><summary>Where each kind goes</summary><div data-f="kinds"></div></details></div>`;
    q(el, "auto").onchange = e => run("auto", { on: e.target.checked });
    q(el, "res").onchange = e => run("to_resolve", { on: e.target.checked });
  }

  function sidePanel(el) {
    side = el;
    el.innerHTML = `<h3>Music Grabber</h3>
      <div class="hint">Pick a site. It opens in your browser, and each track you download goes into this project and into Resolve.</div>
      <div class="files-chips" data-f="sites"></div>
      <div class="files-line"><input data-f="url" placeholder="Any other site"><button class="btn" data-f="open">Open</button></div>
      <label class="files-check"><input type="checkbox" data-f="on"> <span data-f="gstate"></span></label>
      <label class="files-check"><input type="checkbox" data-f="all"> Catch videos and pictures too</label>
      <div class="files-line"><span class="hint files-path" data-f="dir" style="flex:1"></span><button class="btn" data-f="dirpick">Change…</button></div>
      <div data-f="caught"></div>`;
    q(el, "open").onclick = () => run("grab", { on: true, url: q(el, "url").value });
    q(el, "url").onkeydown = e => { if (e.key === "Enter") q(el, "open").click(); };
    q(el, "on").onchange = e => run("grab", { on: e.target.checked });
    q(el, "all").onchange = e => run("grab", { on: true, all: e.target.checked });
    q(el, "dirpick").onclick = async () => { const p = await pick("Folder your browser downloads to", ""); if (p) run("downloads", { path: p }); };
  }

  function drawMain(s) {
    q(box, "root").textContent = s.media || "";
    q(box, "note").textContent = s.work || note;
    const steps = q(box, "steps"); steps.innerHTML = "";
    if (!s.project) { q(box, "state").textContent = "Create or open a project first."; q(box, "list").innerHTML = q(box, "check").innerHTML = ""; return; }
    if (s.found) {
      const bins = button("Create structure", () => run("bins", {}, binned), s.bins_missing > 0); bins.disabled = !s.structured || s.bins_missing === 0; steps.append(bins);
      const sort = button("Sort files…", look, !(s.bins_missing > 0)); steps.append(sort);
    }
    steps.append(button("Change folder…", async () => { const p = await pick("Main folder of this video project", s.media); if (p) run("folder", { path: p }); }));
    if (s.undo) steps.append(button("Undo last sort", () => run("undo", {}, undone)));
    q(box, "state").textContent = !s.found ? (s.error || "Folder not found. Connect the disk or change the folder.")
      : [s.structured ? "" : "Create structure needs your folder preset: copy 01_VIDEO, 02_AUDIO, 04_GRAPHICS and the rest into this folder.",
         s.structured && s.bins_missing === 0 ? "Resolve already has the structure." : "", s.auto_note].filter(Boolean).join(" ");
    drawSetup(s.checklist);
    q(box, "auto").checked = !!s.auto; q(box, "res").checked = !!s.to_resolve;
    const list = q(box, "list"); list.innerHTML = "";
    (s.failed || []).forEach(f => list.append(row(f.name, f.why, button("Try again", () => run("retry")))));
    if (plan) {
      const n = plan.moves.length, rows = plan.clips.filter(m => !m.moving && !m.leave || m.bin.join("/") !== m.from.join("/")), c = rows.length, act = document.createElement("div"); act.className = "files-line";
      if (!plan.checked) list.append(row("Can't check which files Resolve uses. Open this video's project there first, or a used clip may go offline."));
      const what = [n ? files(n, "item") : "", c ? files(c, "clip") : ""].filter(Boolean).join(" and ");
      if (plan.copying) list.append(row(`Files from outside will be copied into the project: ${size(plan.copying)}. The originals stay.`));
      if (n || c) act.append(button(plan.checked ? `Move ${what}` : "Move anyway", () => run("sort", { confirm: !plan.checked, resolve: plan.resolve, kinds }, sorted), true));
      if (plan.listening) {
        act.innerHTML = ""; const l = s.listen || {}, t = document.createElement("span"); t.style.flex = "1";
        t.textContent = `Listening, to tell speech, music and effects apart: ${Math.min((l.done || 0) + 1, l.total || 1)} of ${l.total || plan.listening}`;
        act.append(t, button("Skip", async () => { await post("/api/files_listen_skip"); replan(); }));
      }
      act.append(button("Cancel", () => { plan = null; note = ""; post("/api/files_listen_stop"); load(); })); list.append(act);
      const video = [...plan.moves, ...plan.clips.filter(m => !m.moving)].filter(m => (m.choices || []).includes("a_roll"));
      if (video.length > 1) {
        const all = document.createElement("select"); all.setAttribute("aria-label", "Where to put all videos");
        all.add(new Option("Choose one by one", "-")); all.add(new Option("Automatic", ""));
        video[0].choices.filter(k => k !== "leave" && places[k]).forEach(k => all.add(new Option(places[k], k)));
        const same = video.every(m => (m.own || "") === (video[0].own || "")); all.value = same ? video[0].own || "" : "-";
        all.onchange = () => { all.blur(); if (all.value === "-") return; video.forEach(m => { if (all.value) kinds[m.key] = all.value; else delete kinds[m.key]; }); replan(); };
        list.append(row("All videos", "", all));
      }
      if (s.listen && s.listen.error) list.append(row("Speech can't be recognised: " + s.listen.error));
      plan.moves.forEach(m => list.append(item(m, m.name + (m.count > 1 ? ` (${files(m.count)})` : "") + (m.used ? " · its clip in Resolve follows" : ""))));
      plan.left.forEach(m => list.append(row(m.name, "stays: " + m.why)));
      const only = plan.clips.filter(m => !m.moving);
      if (only.length || plan.clips_left.length) {
        const h = document.createElement("div"); h.className = "hint"; h.style.marginTop = "10px";
        h.textContent = `Clips in “${plan.resolve}” in Resolve`; list.append(h);
      }
      const seen = new Set();   // a dropped bin moves as one line
      const from = ms => ms.some(m => m.copy) ? ` · copy, ${size(ms.reduce((a, m) => a + (m.copy || 0), 0))}` : "";
      only.forEach(m => {
        if (!m.group) return list.append(item(m, m.name + from([m]), "bin "));
        if (seen.has(m.key + m.folder)) return; seen.add(m.key + m.folder);
        const all = only.filter(x => x.key === m.key && x.folder === m.folder);
        list.append(item(m, `${m.group} (${files(all.length, "clip")})${from(all)}`, "bin "));
      });
      plan.clips_left.forEach(m => list.append(row(m.name, "stays: " + m.why)));
    }
    const table = q(box, "kinds"); table.innerHTML = "";
    (s.folders || []).forEach(f => table.append(row(f.label, f.folder, f.own ? button("Reset", () => run("kind_folder", { kind: f.kind }))
      : button("Change…", async () => { const p = await pick("Folder for: " + f.label, s.media); if (p) run("kind_folder", { kind: f.kind, path: p }); }))));
  }

  // Timeline names and the cache, above the buttons. The checklist itself is drawn by the hub's shell.
  function drawSetup(k) {
    const c = q(box, "check"); if (c.contains(document.activeElement)) return;
    c.innerHTML = "";
    if (!k || !k.steps.length) return;
    const line = document.createElement("div"); line.className = "files-line";
    line.innerHTML = `<label for="files-short">Short project name</label><input id="files-short" style="width:160px" value="${esc(k.short)}"><span class="hint">${esc(k.short)}_A_ROLL_SELECTS</span>`;
    line.querySelector("input").onchange = e => { const name = e.target.value; e.target.blur(); run("short", { name }, r => `New selects will start with ${r.short}. Existing timelines keep their names.`); };
    const size = document.createElement("label"); size.className = "files-check"; size.innerHTML = `<input type="checkbox" ${k.full ? "checked" : ""}> Big project: assembly, rough cut and final cut as separate timelines`;
    size.querySelector("input").onchange = e => { const full = e.target.checked; e.target.blur(); run("size", { full }); };
    c.append(line, size);
    if (!k.steps.find(x => x.id === "cache").done) {
      const l = document.createElement("div"); l.className = "files-line";
      l.innerHTML = `<span style="flex:1">Resolve keeps its cache outside this project</span>`;
      l.append(button("Keep cache in the project", () => run("cache", {}, () => "Resolve will keep this project's cache in the project folder. Old cache files stay where they were.")));
      c.append(l);
    }
  }

  // The whole project checklist (amg/checklist.py): steps the hub can see tick themselves, the rest by a click
  function report(k) {
    if (!Hub.path) return;
    const open = { brief: "brief", script: "brief", filmed: "brief", selects: "selects", music: "files", graphics: "graphics", assembly: "", rough: "", final: "", grade: "", mix: "", review: "", export: "" };
    Hub.path((k?.steps || []).map(x => ({ step: x.id, id: x.id in open ? open[x.id] : "files", label: x.title, done: x.done, note: x.info || (x.done ? "" : x.hint), group: x.group, optional: x.optional,
      ...(x.done && !x.by_hand ? {} : { toggle: async () => { await post("/api/files_check", { id: x.id, on: !x.by_hand }); await check(); } }) })));
  }
  async function check() { const s = await api("/api/files").catch(() => null); report(s && s.checklist); }

  function drawSide(s) {
    const g = s.grab, sites = q(side, "sites"), url = q(side, "url"); sites.innerHTML = "";
    g.sites.forEach(x => { const b = button(x.name, () => run("grab", { on: true, url: x.url })); b.className = "chip"; sites.append(b); });
    if (s.site && !made && !g.sites.some(x => x.url === s.site)) url.value = s.site;
    made = true;
    q(side, "on").checked = g.on; q(side, "all").checked = g.all; q(side, "dir").textContent = "Watches " + s.downloads;
    q(side, "gstate").textContent = g.error || (g.on ? `Grabber is on: new tracks go to “${s.project || "the open project"}”` : "Watch Downloads for new tracks");
    const c = q(side, "caught"); c.innerHTML = "";
    (s.caught || []).forEach(x => c.append(row(x.name, x.in_resolve ? `${x.folder}, in Resolve` : `${x.folder}, waiting for Resolve`)));
  }

  async function load() {
    clearTimeout(timer);
    const s = await api("/api/files").catch(() => null);
    if (s) (s.folders || []).forEach(f => { places[f.kind] = f.folder; });
    const now = s && s.listen ? s.listen.done + "/" + s.listen.running : "";
    if (plan && plan.listening && now !== heard) { heard = now; return replan(); }
    if (s && box && !(plan && box.contains(document.activeElement) && document.activeElement.tagName === "SELECT")) drawMain(s);
    if (s && side) drawSide(s);
    if (s) report(s.checklist);
    clearTimeout(timer); timer = setTimeout(load, plan && plan.listening ? 700 : 2500);
  }

  Hub.tool({
    id: "files", label: "Files", order: 10, timeline: false,
    icon: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    main, side: sidePanel, check, show: load, hide() { clearTimeout(timer); },
  });
})();
