/* Brief: client's brief -> ideas -> scripts -> shot list -> what of it is in the footage. Server side: amg/brief.py (/api/brief*).
   Everything works by hand. Claude is asked only by the buttons marked with a star, class needs-ai. */
(() => {
  const css = document.createElement("style");
  css.textContent = `
  .brief-root { height:100%; overflow:auto; padding:4px 4px 120px; box-sizing:border-box; } .brief-root [hidden], .brief-side [hidden] { display:none !important; }
  .brief-top { display:flex; align-items:center; gap:12px; margin-bottom:22px; flex-wrap:wrap; } .brief-top .seg { width:max-content; } .brief-top .brief-dim { flex:1; min-width:140px; }
  .brief-page { max-width:1120px; margin:0 auto; } .brief-page h2 { margin:0; font-size:24px; font-weight:600; letter-spacing:-.01em; } .brief-page h3 { margin:0; font-size:15px; font-weight:600; }
  .brief-dim { color:#a6a6a6; font-size:13px; line-height:1.45; } .brief-err { color:#ff8a80; }
  .brief-row { display:flex; align-items:center; gap:8px; flex-wrap:wrap; } .brief-head { display:flex; align-items:center; gap:8px; flex-wrap:wrap; margin-bottom:18px; } .brief-head h2 { flex:1; min-width:200px; }
  .brief-root textarea, .brief-side textarea { width:100%; box-sizing:border-box; display:block; background:#1e1e1e; color:#f4f4f4; border:1px solid transparent; border-radius:10px; padding:10px 12px; font:inherit; line-height:1.45; resize:vertical; min-height:44px; }
  .brief-side textarea { background:#2a2a2a; } .brief-root textarea:focus, .brief-side textarea:focus { outline:0; border-color:#8a8a8a; } .brief-root input:not([type=checkbox]), .brief-root select { background:#1e1e1e; }
  .brief-paste { background:#1e1e1e; border-radius:14px; padding:14px; margin-bottom:28px; } .brief-paste textarea { background:#2a2a2a; min-height:120px; margin-bottom:12px; } .brief-paste .brief-dim { flex:1; }
  .brief-client { background:#1e1e1e; border-radius:14px; padding:14px; margin-bottom:28px; } .brief-client textarea { background:#2a2a2a; }
  .brief-fields { display:grid; grid-template-columns:repeat(auto-fit,minmax(300px,1fr)); gap:18px 20px; } .brief-fields label { display:block; } .brief-fields span { display:block; margin-bottom:7px; font-weight:500; }
  .brief-ideas { display:grid; grid-template-columns:repeat(auto-fill,minmax(310px,1fr)); gap:14px; } .brief-idea { background:#1e1e1e; border-radius:14px; padding:14px; display:flex; flex-direction:column; gap:8px; }
  .brief-idea textarea, .brief-idea input:not([type=checkbox]) { background:#1e1e1e; border-radius:8px; padding:6px 8px; margin:0 -8px; width:calc(100% + 16px); min-height:0; resize:none; overflow:hidden; } .brief-idea textarea:hover, .brief-idea input:not([type=checkbox]):hover, .brief-idea textarea:focus, .brief-idea input:not([type=checkbox]):focus { background:#2a2a2a; }
  .brief-idea input.t { font-weight:600; font-size:16px; } .brief-idea .brief-row { margin-top:auto; padding-top:6px; } .brief-idea > .brief-row > :first-child { margin-right:auto; } .brief-idea label { flex:none; }
  .brief-root input[type=checkbox] { width:18px; min-height:18px; height:18px; margin:0; accent-color:#ff7d4d; flex:none; }
  .brief-scripts { display:flex; gap:6px; flex-wrap:wrap; margin-bottom:22px; } .brief-scripts .chip { max-width:260px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
  .brief-title { font-size:24px !important; font-weight:600; letter-spacing:-.01em; background:none !important; padding:0 8px !important; margin-left:-8px; flex:1; min-width:220px; } .brief-title:hover, .brief-title:focus { background:#1e1e1e !important; }
  .brief-time { font-variant-numeric:tabular-nums; } .brief-time b { font-weight:600; font-size:16px; } .brief-long b { color:#ff7d4d; }
  .brief-open { background:#1e1e1e; border-radius:14px; padding:14px; margin:0 0 20px; display:flex; flex-direction:column; gap:10px; } .brief-open textarea { resize:none; overflow:hidden; background:#2a2a2a; } .brief-open p { margin:0; display:grid; grid-template-columns:minmax(0,1fr) auto auto; gap:8px; align-items:center; }
  .brief-scene { display:grid; grid-template-columns:104px minmax(0,1.5fr) minmax(0,1fr); gap:10px 16px; padding:16px 0; border-top:1px solid #2a2a2a; } .brief-scene .n { display:flex; flex-direction:column; gap:6px; } .brief-scene .n input { font-weight:600; }
  .brief-col { display:flex; flex-direction:column; gap:8px; min-width:0; } .brief-say { font-size:16px !important; }
  .brief-shot { display:grid; grid-template-columns:38px minmax(0,1fr) 34px; gap:6px; } .brief-shot .more { grid-column:2; display:grid; grid-template-columns:96px minmax(0,1fr); gap:6px; }
  .brief-kind { min-height:40px; padding:0; border-radius:10px; font-weight:600; } .brief-kind.b { color:#ff9a73; }
  .brief-x { appearance:none; border:0; background:none; color:#a6a6a6; font:inherit; min-height:34px; padding:0 8px; border-radius:8px; cursor:pointer; } .brief-x:hover:not(:disabled) { color:#fff; background:#2a2a2a; } .brief-x:disabled { opacity:.35; cursor:default; } .brief-x:focus-visible { outline:2px solid #f4f4f4; }
  .brief-tools { grid-column:2 / -1; display:flex; gap:2px; margin-top:-4px; margin-left:-8px; flex-wrap:wrap; }
  .brief-list { width:100%; border-collapse:collapse; margin:10px 0 26px; } .brief-list td { border-top:1px solid #2a2a2a; padding:10px 10px 10px 0; vertical-align:middle; } .brief-list td:nth-child(2) { white-space:nowrap; font-variant-numeric:tabular-nums; } .brief-list tr.done td > * { opacity:.5; }
  .brief-found { display:grid; grid-template-columns:86px 90px minmax(0,1fr); gap:14px; padding:12px 0; border-top:1px solid #2a2a2a; } .brief-found.missing b { color:#ff7d4d; } .brief-found p { margin:0; line-height:1.4; } .brief-found b { font-weight:600; }
  .brief-work { display:flex; align-items:center; gap:14px; background:#1e1e1e; border-radius:14px; padding:12px 12px 12px 16px; margin-bottom:20px; position:sticky; top:0; z-index:3; } .brief-work span { flex:1; } .brief-work i { width:9px; height:9px; border-radius:5px; background:#ff7d4d; animation:brief-pulse 1.2s infinite alternate; } @keyframes brief-pulse { to { opacity:.25; } } @media (prefers-reduced-motion:reduce) { .brief-work i { animation:none; } }
  .brief-busy { opacity:.55; pointer-events:none; } .brief-none { max-width:560px; padding:5vh 0; display:flex; flex-direction:column; gap:16px; align-items:flex-start; }
  .brief-side { display:flex; flex-direction:column; gap:20px; } .brief-side h2 { margin:0; font-size:17px; font-weight:600; } .brief-side label > span { display:block; margin-bottom:6px; } .brief-side .two { display:grid; grid-template-columns:1fr 1fr; gap:10px; } .brief-side pre { white-space:pre-wrap; font:inherit; margin:0; background:#2a2a2a; border-radius:10px; padding:12px; max-height:260px; overflow:auto; font-size:13px; line-height:1.5; } .brief-side .btn { width:100%; margin-top:10px; } .brief-side summary { cursor:pointer; font-weight:600; } .brief-side details textarea { min-height:180px; margin-top:10px; }
  @media (max-width:1180px) { .brief-scene { grid-template-columns:92px minmax(0,1fr); } .brief-scene .brief-col:nth-child(3) { grid-column:2; } }`;
  document.head.append(css);

  const STEPS = [["brief", "Brief"], ["ideas", "Ideas"], ["script", "Script"], ["shots", "Shots"], ["footage", "Footage"]];
  const STATES = { found: "Found", partly: "Partly", missing: "Missing", question: "Question", silent: "No words" };
  const star = '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" style="fill:#ff7d4d;stroke:none;vertical-align:-2px"><path d="M12 2l2.6 7.4L22 12l-7.4 2.6L12 22l-2.6-7.4L2 12l7.4-2.6z"/></svg>';
  const ai = (what, label, more = "", title = "One request to Claude") => `<button class="btn needs-ai" data-ai="${what}" ${more} title="${title}">${star}${label}</button>`;
  const clock = t => Math.floor(t / 60) + ":" + String(Math.floor(t % 60)).padStart(2, "0");
  const many = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`, plus = o => `<option value="">${o}</option>`;
  let M, D, S = null, F = null, step = "", cur = "", shown = false, timer = 0, msg = "", bad = false, undo = false, openings = false, about = false;
  const m = q => M.querySelector(q), d = q => D.querySelector(q);
  const script = () => S.scripts.find(x => x.id === cur) || S.scripts[0];

  // ---- saving: what is typed is kept here and sent a moment later; any button first sends what is waiting
  const waiting = new Map(); let typing = 0, chain = Promise.resolve();
  const call = (what, body) => chain = chain.then(() => post("/api/brief_" + what, { folder: S?.folder, ...body })).catch(() => ({ error: "The hub is not answering" }));
  const later = (key, what, body) => { waiting.set(key, [what, body]); clearTimeout(typing); typing = setTimeout(flush, 700); };
  async function flush() {
    clearTimeout(typing); const all = [...waiting.entries()]; waiting.clear(); let ok = true;
    for (const [k, [what, body]] of all) {
      const r = await call(what, typeof body === "function" ? body() : body);
      if (r.error) { ok = false; say(r.error, true); if (/not answering/.test(r.error) && !waiting.has(k)) waiting.set(k, [what, body]); }
      else if (S) { S.questions = r.questions; S.list = r.list; drawSide(); }
    }
    return ok;
  }
  const say = (text, err) => { msg = text; bad = !!err; undo = false; drawMsg(); };
  const drawMsg = () => { const e = m("#brief_msg"); e.innerHTML = esc(msg) + (undo ? ` <button class="brief-x" data-do="restore" style="text-decoration:underline">Bring it back</button>` : ""); e.classList.toggle("brief-err", bad); };
  async function send(what, body) {
    if (!await flush()) return { error: msg };
    say(""); const r = await call(what, body);
    if (r.error) say(r.error, true); else if (r.fields) { if (r.script) cur = r.script; draw(r); }
    return r;
  }
  async function load() {
    clearTimeout(timer); if (!shown) return;
    try { await chain; const was = S?.job?.running, r = await api("/api/brief"); draw(r); if (was && !r.job?.running) done(r.job); } catch (e) { say("The hub is not answering", true); timer = setTimeout(load, 3000); }
  }
  function done(j) {
    j.error ? say(j.error, true) : say(j.note || "");
    if (j.what === "link") footage();
    if (j.what === "study" && !j.error) { about = true; draw(S); }
  }
  async function claude(what, body) {
    const r = await send("ai", { what, ...body });
    if (!r.error && what === "script" && body.ideas) go("script");
  }
  const go = async s => { await flush(); step = s; say(""); m(".brief-root").scrollTop = 0; draw(S); if (s === "footage") footage(); };
  async function footage() { F = null; const r = await call("match", {}); F = r; if (step === "footage") draw(S); }

  // ---- drawing
  const grow = () => M.querySelectorAll("textarea[data-grow]").forEach(e => { e.style.height = "auto"; e.style.height = e.scrollHeight + 2 + "px"; });
  function draw(r) {
    clearTimeout(timer);
    if (r.error) return say(r.error, true);
    const none = r.project === false; m("#brief_noproj").hidden = !none; m("#brief_all").hidden = none; Hub.side("brief", !none);
    if (none) { S = null; return; }
    if (S && S.folder !== r.folder) { waiting.clear(); cur = ""; step = ""; F = null; }
    S = r; if (!step) step = S.scripts.length ? "script" : S.ideas.length ? "ideas" : "brief";
    if (S.job.script && S.job.running === false && S.job.script !== draw.last) { draw.last = S.job.script; if (S.scripts.some(x => x.id === S.job.script)) cur = S.job.script; }
    const run = S.job.running; M.querySelectorAll("[data-step]").forEach(b => { b.classList.toggle("on", b.dataset.step === step); b.setAttribute("aria-pressed", b.dataset.step === step); });
    m("#brief_work").hidden = !run; m("#brief_step").textContent = S.job.step || "Asking Claude"; m("#brief_page").classList.toggle("brief-busy", run); m("#brief_page").inert = run; D.inert = run;
    const act = document.activeElement, key = m("#brief_page").contains(act) && act.dataset.k, at = key && act.selectionStart;
    m("#brief_page").innerHTML = { brief: pBrief, ideas: pIdeas, script: pScript, shots: pShots, footage: pFootage }[step](); grow();
    if (key) { const e = m(`[data-k="${CSS.escape(key)}"]`); if (e) { e.focus(); try { e.setSelectionRange(at, at); } catch (x) {} } }
    drawSide(); if (run) timer = setTimeout(load, 1000);
  }
  const pBrief = () => `<div class="brief-paste"><textarea data-k="source" aria-label="Client's text" placeholder="Paste the client's brief, a chat or your notes from the call">${esc(S.source)}</textarea>
      <div class="brief-row"><button class="btn" data-do="file">Add a file</button>${ai("fill", "Fill in the fields")}<span class="brief-dim">${S.files.length ? esc(S.files.join(", ")) : "PDF, Word or text, you can also drop it here"}</span></div></div>
    ${pClient()}
    <div class="brief-fields">${S.form.map(f => `<label><span>${esc(f.label)}</span><textarea data-k="f_${f.key}" data-field="${f.key}" data-grow rows="2">${esc(S.fields[f.key] || "")}</textarea></label>`).join("")}</div>
    <div class="brief-row" style="margin-top:24px"><button class="btn primary" data-step="ideas">Next: ideas</button><button class="btn" data-do="new">Straight to a script</button></div>`;

  const known = c => c && S.about.some(f => f.key !== "niche" && c.niche[f.key]);
  const pClient = () => { const c = S.client; if (!c) return `<div class="brief-client brief-row"><span class="brief-dim" style="flex:1">Choose a client, and ideas and scripts are built around their niche.</span><button class="btn" data-do="clients">Choose a client</button></div>`;
    return `<div class="brief-client"><div class="brief-row"><div style="flex:1;min-width:200px"><h3>${esc(c.name)}</h3><div class="brief-dim">${known(c) ? "Ideas and scripts are built around this niche, in all projects of this client." : c.links.length ? "The niche is not studied yet." : "Write what they do, or add their website to the client's card."}</div></div>
      ${ai("study", known(c) ? "Fill in the rest" : "Study the niche", "", "One longer request: Claude reads the client's website and searches the web")}<button class="btn" data-do="niche" aria-expanded="${about}">${about ? "Hide" : "Open"}</button></div>
      ${about ? `<div class="brief-fields" style="margin-top:16px">${S.about.map(f => `<label><span>${esc(f.label)}</span><textarea data-k="n_${f.key}" data-niche="${f.key}" data-grow rows="2">${esc(c.niche[f.key])}</textarea></label>`).join("")}</div>${c.pages.length ? `<div class="brief-dim" style="margin-top:12px;overflow-wrap:anywhere">Read: ${c.pages.map(esc).join(", ")}</div>` : ""}` : ""}</div>`; };

  const pIdeas = () => {
    const on = S.ideas.filter(x => x.on), get = ai("ideas", S.ideas.length ? "Get more ideas" : "Get ideas", "", S.mode === "social" ? "One request to Claude, 10 ideas" : "One request to Claude, 3 stories");
    if (!S.ideas.length) return `<div class="brief-none"><h2>No ideas yet</h2><div class="brief-dim">Write your own, or let Claude offer ${S.mode === "social" ? "10 short videos" : "3 different stories"} ${S.client ? `for ${esc(S.client.name)} and their niche` : "from the brief"}. Claude starts only when you press the button.${S.claude && S.client && !known(S.client) ? " The first time it also studies the niche, that is 2 requests." : ""}</div><div class="brief-row"><button class="btn primary" data-do="idea">Add my idea</button>${get}</div></div>`;
    return `<div class="brief-head"><h2>${many(S.ideas.length, "idea")}</h2>${on.length ? ai("write", `Write ${many(on.length, "script")}`, "", `${many(on.length, "request")} to Claude`) : ""}${get}<button class="btn" data-do="idea">Add my idea</button></div>
      <div class="brief-ideas">${S.ideas.map(x => `<div class="brief-idea" data-idea="${x.id}"><input class="t" data-k="t_${x.id}" data-i="title" value="${esc(x.title)}" placeholder="Title" aria-label="Title">
        <textarea data-k="h_${x.id}" data-i="hook" data-grow rows="1" placeholder="First line" aria-label="First line">${esc(x.hook)}</textarea><textarea data-k="x_${x.id}" data-i="text" data-grow rows="1" placeholder="What happens" aria-label="What happens">${esc(x.text)}</textarea>
        ${x.theme || x.kind || x.why ? `<div class="brief-dim">${esc([x.theme, x.kind, x.why].filter(Boolean).join(". "))}</div>` : ""}
        <div class="brief-row"><label class="brief-row needs-ai" title="Choose several, then write them in one go"><input type="checkbox" data-pick="${x.id}"${x.on ? " checked" : ""}>Choose</label><button class="btn" data-do="new" data-id="${x.id}">Write it myself</button><button class="brief-x" data-do="noidea" data-id="${x.id}" aria-label="Delete idea">✕</button></div></div>`).join("")}</div>`;
  };

  const secs = sc => { if (sc.seconds) return sc.seconds; const q = /^\s*(Q|В|П)\s*:/.test(sc.say), n = q ? 0 : sc.say.replace(/\[[^\]]*\]/g, " ").split(/\s+/).filter(w => /[\p{L}\p{N}]/u.test(w)).length; return n ? Math.max(1, Math.round(n / S.pace.wpm * 600) / 10) : 3; };
  const total = s => s.scenes.reduce((a, x) => a + secs(x), 0);
  const timeText = s => { const t = total(s); return `<span class="brief-time${s.seconds && t > s.seconds * 1.1 ? " brief-long" : ""}"><b>${clock(t)}</b>${s.seconds ? ` of ${clock(s.seconds)}${t > s.seconds * 1.1 ? ", too long" : ""}` : ""}</span>`; };
  const tabs = () => `<div class="brief-scripts">${S.scripts.map((x, i) => `<button class="chip${x === script() ? " on" : ""}" data-script="${x.id}">${i + 1}. ${esc(x.title)}</button>`).join("")}<button class="chip" data-do="new">+ New script</button></div>`;
  function pScript() {
    const s = script();
    if (!s) return `<div class="brief-none"><h2>No scripts yet</h2><div class="brief-dim">Start with an empty structure (${esc(S.parts.join(", "))}) and write it yourself, or choose ideas and let Claude write them.</div><div class="brief-row"><button class="btn primary" data-do="new">Start by hand</button><button class="btn" data-step="ideas">Go to ideas</button></div></div>`;
    const places = [...new Set(S.scripts.flatMap(x => x.scenes.flatMap(y => y.shots.map(z => z.place))).filter(Boolean))]; let t = 0;
    return tabs() + `<datalist id="brief_places">${places.map(p => `<option value="${esc(p)}">`).join("")}</datalist><datalist id="brief_parts">${S.parts.map(p => `<option value="${p}">`).join("")}</datalist>
      <div class="brief-head"><input class="brief-title" data-k="title" value="${esc(s.title)}" aria-label="Title of the script"><span id="brief_total">${timeText(s)}</span></div>
      <div class="brief-row" style="margin-bottom:18px"><button class="btn primary" data-do="save" data-as="pdf" data-id="${s.id}">Save PDF</button><button class="btn" data-do="save" data-as="docx" data-id="${s.id}">Word</button>${ai("script", "Rewrite")}<button class="btn" data-do="openings" aria-expanded="${openings}">Openings${s.hooks.length ? ` (${s.hooks.length})` : ""}</button>
        ${s.undo ? `<button class="btn" data-act="undo">Undo Claude's change</button>` : ""}<span style="flex:1"></span><button class="brief-x" data-act="up" aria-label="Earlier in the list"${s === S.scripts[0] ? " disabled" : ""}>←</button><button class="brief-x" data-act="down" aria-label="Later in the list"${s === S.scripts[S.scripts.length - 1] ? " disabled" : ""}>→</button><button class="brief-x" data-act="copy">Duplicate</button><button class="brief-x" data-act="delete">Delete</button></div>
      ${openings ? `<div class="brief-open"><div class="brief-row"><h3 style="flex:1">Other ways to open it</h3>${ai("hooks", "5 more openings")}<select id="brief_kinds" style="width:210px" aria-label="Add an opening from a pattern">${plus("Add from a pattern…")}${S.hook_kinds.map(([k, x]) => `<option value="${esc(x)}">${esc(k)}: ${esc(x)}</option>`).join("")}</select></div>
        ${s.hooks.map((h, i) => `<p><textarea data-k="hook_${i}" data-hook="${i}" data-grow rows="1" aria-label="Opening ${i + 1}">${esc(h)}</textarea><button class="btn" data-usehook="${i}"${s.scenes[0]?.say === h ? " disabled" : ""}>${s.scenes[0]?.say === h ? "In use" : "Use"}</button><button class="brief-x" data-nohook="${i}" aria-label="Delete opening">✕</button></p>`).join("") || `<div class="brief-dim">Film several openings of one video and keep the best one.</div>`}</div>` : ""}
      ${s.scenes.map((sc, i) => { const a = t; t += secs(sc); return `<div class="brief-scene" data-scene="${i}"><div class="n"><input data-k="p_${sc.id}" data-s="part" list="brief_parts" value="${esc(sc.part)}" aria-label="Part"><span class="brief-dim brief-time" data-at="${i}">${clock(a)} to ${clock(t)}</span>${sc.say && !/^\s*(Q|В|П)\s*:/.test(sc.say) ? "" : `<input type="number" min="0" step="0.5" data-k="sec_${sc.id}" data-s="seconds" value="${sc.seconds || ""}" placeholder="3 s" aria-label="Length of this scene in seconds">`}</div>
        <div class="brief-col"><textarea class="brief-say" data-k="s_${sc.id}" data-s="say" data-grow rows="2" aria-label="Speech" placeholder="${esc(sc.hint || "What is said")}">${esc(sc.say)}</textarea><textarea data-k="x_${sc.id}" data-s="text" data-grow rows="1" aria-label="Text on screen" placeholder="Text on screen">${esc(sc.text)}</textarea></div>
        <div class="brief-col">${sc.shots.map((x, k) => `<div class="brief-shot" data-shot="${k}"><button class="btn brief-kind${x.kind === "B" ? " b" : ""}" data-kind title="${x.kind}-roll, press to change" aria-label="${x.kind}-roll">${x.kind}</button><input data-k="w_${x.id}" data-h="what" value="${esc(x.what)}" placeholder="What is in the frame" aria-label="What is in the frame"><button class="brief-x" data-noshot aria-label="Delete shot">✕</button>
          <div class="more"><select data-h="size" aria-label="Size">${["", "Wide", "Medium", "Close"].map(z => `<option value="${z}"${z === x.size ? " selected" : ""}>${z || "Size"}</option>`).join("")}</select><input data-k="l_${x.id}" data-h="place" list="brief_places" value="${esc(x.place)}" placeholder="Place" aria-label="Place"></div></div>`).join("")}</div>
        <div class="brief-tools"><button class="brief-x" data-scenedo="shot">+ Shot</button><button class="brief-x" data-scenedo="add">+ Scene below</button><button class="brief-x" data-scenedo="up"${i ? "" : " disabled"} aria-label="Move scene up">↑</button><button class="brief-x" data-scenedo="down"${i < s.scenes.length - 1 ? "" : " disabled"} aria-label="Move scene down">↓</button><button class="brief-x" data-scenedo="del">Delete scene</button><button class="brief-x needs-ai" data-ai="scene" title="One request to Claude">${star} Rewrite scene</button></div></div>`; }).join("")}
      ${s.scenes.length ? "" : `<button class="btn" data-do="scene">Add a scene</button>`}`;
  }

  function pShots() {
    if (!S.list.length) return `<div class="brief-none"><h2>No shots yet</h2><div class="brief-dim">The shot list builds itself from the scripts, sorted by place.</div><button class="btn primary" data-step="script">Go to the scripts</button></div>`;
    const by = new Map(); for (const x of S.list) { const k = x.place.toLowerCase(); by.has(k) ? by.get(k).push(x) : by.set(k, [x]); }
    const n = S.list.filter(x => x.done).length;
    return `<div class="brief-head"><h2>${n} of ${S.list.length} filmed</h2><button class="btn" data-do="save" data-as="docx">Word</button><button class="btn primary" data-do="save" data-as="pdf">Save PDF</button></div>` + [...by.values()].map(g => `<h3>${esc(g[0].place || "Any place")}</h3><table class="brief-list"><tbody>${g.map(x => `<tr class="${x.done ? "done" : ""}" data-of="${x.script}" data-id="${x.id}">
      <td style="width:28px"><input type="checkbox" data-t="done"${x.done ? " checked" : ""} aria-label="${x.code} is filmed"></td><td style="width:86px"><button class="brief-x" data-goto="${x.script}" title="${esc(x.title)}" style="padding:0">${x.code}</button></td><td style="width:120px">${x.kind}-roll${x.size ? ", " + x.size.toLowerCase() : ""}</td>
      <td><div>${esc(x.what || (x.kind === "A" ? "Speaker" : ""))}</div>${x.kind === "A" && x.say ? `<div class="brief-dim">${esc(x.say)}</div>` : ""}</td><td style="width:210px"><input data-t="props" data-k="pr_${x.id}" value="${esc(x.props)}" placeholder="Props, people" aria-label="Props, people"></td><td style="width:112px"><label class="brief-row brief-dim"><input type="checkbox" data-t="optional"${x.optional ? " checked" : ""}>If time</label></td></tr>`).join("")}</tbody></table>`).join("");
  }

  function pFootage() {
    if (!S.scripts.length) return `<div class="brief-none"><h2>No scripts to compare with</h2><button class="btn primary" data-step="script">Go to the scripts</button></div>`;
    if (!F) return `<div class="brief-dim">Comparing…</div>`;
    if (F.error) return `<div class="brief-dim brief-err">${esc(F.error)}</div>`;
    if (!F.heard) return `<div class="brief-none"><h2>After the shoot</h2><div class="brief-dim">Let Selects listen to the footage. Then you see here which lines of the script are filmed and which are missing, and the best takes line up by the script.</div><button class="btn primary" data-do="selects">Open Selects</button></div>`;
    const need = F.scenes.filter(x => !["silent", "question"].includes(x.state)), ok = need.filter(x => x.state === "found").length, more = F.free && F.scenes.some(x => ["missing", "partly", "question"].includes(x.state));
    return `<div class="brief-head"><h2>${ok} of ${need.length} scenes found</h2>${more ? ai("link", "Find the rest by meaning") : ""}<button class="btn primary" data-do="use"${F.found ? "" : " disabled"} title="The order in Selects becomes the order of the script">Use in Selects</button></div>` +
      S.scripts.map((s, v) => `<h3 style="margin:22px 0 10px">${v + 1}. ${esc(s.title)}</h3>` + F.scenes.filter(x => x.script === s.id).map(x => `<div class="brief-found ${x.state}"><b>${STATES[x.state]}</b><span class="brief-dim">${esc(x.part)}</span><div><p>${esc(x.say || "No speech in this scene")}</p>${x.lines.filter(l => l !== x.say).map(l => `<p class="brief-dim">Said: ${esc(l)}</p>`).join("")}${x.elsewhere ? `<p class="brief-dim">Also said in video ${x.elsewhere}</p>` : ""}</div></div>`).join("")).join("");
  }

  function drawSide() {
    if (!S) return;
    D.querySelectorAll("[data-mode]").forEach(b => { b.classList.toggle("on", b.dataset.mode === S.mode); b.setAttribute("aria-pressed", b.dataset.mode === S.mode); });
    d("#brief_modehint").textContent = S.mode === "social" ? "Many short videos: Hook, Body, Payoff, CTA." : "One story that moves people (Kama Muta): Hook, Bond, Threat, Turn, Moment, After.";
    d("#brief_lang").value = S.language; if (document.activeElement !== d("#brief_sec")) d("#brief_sec").value = S.seconds || ""; d("#brief_sec").placeholder = S.length[S.mode];
    d("#brief_ask").hidden = step !== "brief" || !S.questions; d("#brief_q").textContent = S.questions;
    if (document.activeElement !== d("#brief_rules")) d("#brief_rules").value = S.rules[S.mode]; d("#brief_ruleson").textContent = S.rules[S.mode] ? "in use" : "";
    d("#brief_pace").textContent = `Time is counted at ${S.pace.wpm} words a minute${S.pace.measured ? ", measured in Selects" : ""}.`;
    d("#brief_claude").innerHTML = S.claude ? `Claude works only when you press a button with ${star}. Everything else is done here.` : "Claude is off. Everything here works by hand.";
  }

  // ---- changes
  const keep = s => later("script_" + s.id, "script", () => ({ script: S.scripts.find(x => x.id === s.id) || s }));
  const id = () => Math.random().toString(16).slice(2, 10).padEnd(8, "0");
  const structure = async s => { keep(s); await flush(); draw(S); };       // scenes and shots added, moved or removed
  function times() { const s = script(); let t = 0; m("#brief_total").innerHTML = timeText(s); s.scenes.forEach((x, i) => { const a = t; t += secs(x); m(`[data-at="${i}"]`).textContent = `${clock(a)} to ${clock(t)}`; }); }
  async function addFile(list) {
    if (!await flush()) return;
    for (const f of list) {
      say(`Reading ${f.name}…`);
      try { const r = await api(`/api/brief_file?name=${encodeURIComponent(f.name)}&folder=${encodeURIComponent(S.folder)}`, { method: "POST", body: f }); if (r.error) return say(r.error, true); step = "brief"; draw(r); say(`${f.name} is added`); }
      catch (e) { return say("The hub is not answering", true); }
    }
  }
  const saved = r => r.error ? say(r.error, true) : say(`Saved in ${r.folder}: ${r.file}`);

  Hub.tool({
    id: "brief", label: "Brief", order: 5, timeline: false, placeholder: "Funnier, shorter…",
    icon: '<path d="M6 3h9l4 4v14H6z"/><path d="M9.5 11h6M9.5 15h6"/>',
    main(el) {
      M = document.createElement("div"); M.style.cssText = "height:100%"; el.append(M);
      M.innerHTML = `<div class="brief-root"><p id="brief_noproj" class="hint" hidden>Create or open a project first.</p><div id="brief_all" class="brief-page" hidden>
        <div class="brief-top"><div class="seg">${STEPS.map(([k, t]) => `<button data-step="${k}">${t}</button>`).join("")}</div><div id="brief_msg" class="brief-dim" role="status"></div></div>
        <div id="brief_work" class="brief-work" role="status" hidden><i></i><span id="brief_step"></span><button class="btn" id="brief_stop">Stop</button></div><div id="brief_page"></div></div>
        <input type="file" id="brief_file" accept=".pdf,.docx,.txt,.md" multiple hidden></div>`;
      m("#brief_file").onchange = e => { addFile([...e.target.files]); e.target.value = ""; };
      M.onclick = async e => {
        const b = e.target.closest("button"); if (!b || !S) return; const x = b.dataset, s = script();
        if (b.id === "brief_stop") { b.disabled = true; await call("stop", {}); b.disabled = false; return; }
        if (x.step) return go(x.step);
        if (x.script) { await flush(); cur = x.script; return draw(S); }
        if (x.goto) { cur = x.goto; return go("script"); }
        if (x.act) { const r = await send("script_do", { id: s.id, do: x.act }); if (!r.error && x.act === "delete") { cur = ""; draw(S); msg = "Deleted."; undo = true; drawMsg(); } return; }
        if (x.ai) {
          if (x.ai === "write") return claude("script", { ideas: S.ideas.filter(i => i.on).map(i => i.id) });
          if (x.ai === "scene") return claude("scene", { script: s.id, scene: s.scenes[+b.closest("[data-scene]").dataset.scene].id });
          return claude(x.ai, ["script", "hooks"].includes(x.ai) ? { script: s.id } : {});
        }
        if (x.do === "file") return m("#brief_file").click();
        if (x.do === "new") { const r = await send("new", { idea: x.id || "" }); if (!r.error) { await go("script"); m('[data-s="say"]')?.focus(); } return; }
        if (x.do === "idea") { const r = await send("idea", { title: "" }); if (!r.error) { const t = m(`[data-k="t_${r.idea}"]`); t.scrollIntoView({ block: "center" }); t.focus(); } return; }
        if (x.do === "noidea") { const r = await send("idea", { id: x.id, delete: true }); if (!r.error) { msg = "Deleted."; undo = true; drawMsg(); } return; }
        if (x.do === "restore") return send("restore", {});
        if (x.do === "save") { if (!await flush()) return; say("Saving…"); return saved(await call("export", { what: x.id ? "script" : "shots", id: x.id, as: x.as })); }
        if (x.do === "clients") return Hub.open("clients");
        if (x.do === "niche") { about = !about; await flush(); return draw(S); }
        if (x.do === "openings") { openings = !openings; return draw(S); }
        if (x.do === "selects") return Hub.open("selects");
        if (x.do === "use") { const r = await send("use", {}); if (!r.error) { say(`Selects follow the script now: ${many(r.lines, "line")}`); Hub.open("selects"); } return; }
        if (x.usehook) { const sc = s.scenes[0], h = s.hooks[+x.usehook]; if (!sc) return; if (sc.say && !s.hooks.includes(sc.say)) s.hooks.push(sc.say); sc.say = h; return structure(s); }
        if (x.nohook) { s.hooks.splice(+x.nohook, 1); return structure(s); }
        const blank = part => ({ id: id(), part, say: "", text: "", seconds: 0, hint: "", shots: [{ id: id(), kind: "A", what: "", size: "", place: "", props: "", optional: false, done: false }] });
        if (x.do === "scene") { s.scenes.push(blank("")); return structure(s); }
        const row = b.closest("[data-scene]"); if (!row) return; const i = +row.dataset.scene, sc = s.scenes[i], k = +(b.closest("[data-shot]")?.dataset.shot ?? -1);
        if (x.kind !== undefined) sc.shots[k].kind = sc.shots[k].kind === "A" ? "B" : "A"; else if (x.noshot !== undefined) sc.shots.splice(k, 1);
        else if (x.scenedo === "shot") sc.shots.push({ id: id(), kind: "B", what: "", size: "", place: sc.shots[0]?.place || "", props: "", optional: false, done: false });
        else if (x.scenedo === "add") s.scenes.splice(i + 1, 0, blank(sc.part)); else if (x.scenedo === "del") s.scenes.splice(i, 1);
        else if (x.scenedo === "up" || x.scenedo === "down") s.scenes.splice(i + (x.scenedo === "up" ? -1 : 1), 0, s.scenes.splice(i, 1)[0]); else return;
        structure(s);
      };
      M.oninput = e => {
        const t = e.target, x = t.dataset, v = t.value; if (!S) return;
        if (x.grow !== undefined) { t.style.height = "auto"; t.style.height = t.scrollHeight + 2 + "px"; }
        if (x.k === "source") { S.source = v; return later("source", "set", () => ({ source: S.source })); }
        if (x.niche) { S.client.niche[x.niche] = v; return later("n_" + x.niche, "niche", { client: S.client.name, set: { [x.niche]: v } }); }
        if (x.field) { S.fields[x.field] = v; return later("f_" + x.field, "set", { fields: { [x.field]: v } }); }
        if (x.i) { const i = S.ideas.find(y => y.id === t.closest("[data-idea]").dataset.idea); i[x.i] = v; return later("i_" + i.id, "idea", () => ({ id: i.id, title: i.title, hook: i.hook, text: i.text })); }
        if (x.t === "props") { const r = t.closest("tr").dataset, sh = S.scripts.find(y => y.id === r.of).scenes.flatMap(y => y.shots).find(y => y.id === r.id); sh.props = v; return later("pr_" + r.id, "shot", { script: r.of, id: r.id, set: { props: v } }); }
        const s = script(); if (!s) return;
        if (x.k === "title") { s.title = v; const c = m(".brief-scripts .on"); c.textContent = `${S.scripts.indexOf(s) + 1}. ${v}`; }
        else if (x.hook) s.hooks[+x.hook] = v;
        else if (x.s) { const sc = s.scenes[+t.closest("[data-scene]").dataset.scene]; sc[x.s] = x.s === "seconds" ? Number(v) || 0 : v; if (x.s === "say" && v.trim() && !/^\s*(Q|В|П)\s*:/.test(v)) sc.seconds = 0; times(); }
        else if (x.h) s.scenes[+t.closest("[data-scene]").dataset.scene].shots[+t.closest("[data-shot]").dataset.shot][x.h] = v;
        else return;
        keep(s);
      };
      M.onchange = async e => {
        const t = e.target, x = t.dataset; if (!S) return;
        if (x.pick) return send("idea", { id: x.pick, on: t.checked });
        if (x.t === "done" || x.t === "optional") { const r = t.closest("tr").dataset; return send("shot", { script: r.of, id: r.id, set: { [x.t]: t.checked } }); }
        if (t.id === "brief_kinds" && t.value) { const s = script(); s.hooks.push(t.value); await structure(s); const h = M.querySelectorAll("[data-hook]"); h[h.length - 1].focus(); }
      };
    },
    side(el) {
      D = document.createElement("div"); D.className = "brief-side"; el.append(D);
      D.innerHTML = `<h2>What are we making?</h2><div><div class="seg"><button data-mode="social">Social</button><button data-mode="story">Story</button></div><div id="brief_modehint" class="brief-dim" style="margin-top:10px"></div></div>
        <div class="two"><label><span>Language</span><select id="brief_lang"><option value="en">English</option><option value="ru">Russian</option><option value="uk">Ukrainian</option></select></label><label><span>Length, seconds</span><input type="number" id="brief_sec" min="5" max="3600"></label></div><div id="brief_pace" class="brief-dim" style="margin-top:-10px"></div>
        <div id="brief_ask"><h2 style="margin-bottom:10px">Still to ask the client</h2><pre id="brief_q" tabindex="0"></pre><button class="btn" id="brief_copy">Copy the message</button></div>
        <details><summary>Your own rules <span id="brief_ruleson" class="brief-dim"></span></summary><textarea id="brief_rules" aria-label="Your own rules" placeholder="Paste notes from your course or your own structure"></textarea><div class="brief-dim" style="margin-top:8px">Claude puts them above the built-in rules, in all projects. They stay on this Mac.</div></details>
        <div id="brief_claude" class="brief-dim"></div>`;
      D.onclick = async e => {
        const b = e.target.closest("button"); if (!b || !S) return;
        if (b.dataset.mode) return send("set", { mode: b.dataset.mode });
        if (b.id !== "brief_copy") return;
        let ok = false; try { await navigator.clipboard.writeText(S.questions); ok = true; } catch (x) { getSelection().selectAllChildren(d("#brief_q")); ok = document.execCommand("copy"); }
        b.textContent = ok ? "Copied" : "Press Cmd+C"; setTimeout(() => b.textContent = "Copy the message", 2000);
      };
      D.onchange = e => { if (e.target.id === "brief_lang") send("set", { language: e.target.value }); if (e.target.id === "brief_sec") send("set", { seconds: Number(e.target.value) || 0 }); };
      D.oninput = e => { if (e.target.id !== "brief_rules") return; const mode = S.mode; S.rules[mode] = e.target.value; later("rules_" + mode, "rules", () => ({ mode, text: S.rules[mode] })); };
    },
    show() { shown = true; load().then(() => { if (step === "footage" && S) footage(); }); },
    hide() { shown = false; clearTimeout(timer); flush(); },
    check() { if (shown && !waiting.size && !S?.job?.running && (window._status?.project?.folder || "") !== (S?.folder || "")) load(); },
    drop(files) { if (S && !S.job.running) addFile(files); },
    ask(text) {
      if (!S) return; if (S.job.running) return;
      if (step === "ideas") return claude("ideas", { wish: text });
      if (step === "script" && script()) return claude("script", { script: script().id, wish: text });
      say("Open Ideas to ask for ideas, or Script to change a script", true);
    },
  });
  addEventListener("pagehide", () => { for (const [what, body] of waiting.values()) navigator.sendBeacon("/api/brief_" + what, new Blob([JSON.stringify({ folder: S?.folder, ...(typeof body === "function" ? body() : body) })], { type: "application/json" })); });
})();
