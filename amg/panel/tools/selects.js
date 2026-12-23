/* Selects: footage -> timelines -> the best pieces. Server side: amg/selects.py (/api/selects*). */
(() => {
  const css = document.createElement("style");
  css.textContent = `
  .sel-root { position:relative; height:100%; overflow:auto; padding:4px 4px 110px; box-sizing:border-box; } .sel-root [hidden], .sel-side [hidden] { display:none !important; }
  .sel-head { display:flex; align-items:center; gap:10px; min-height:44px; margin-bottom:16px; flex-wrap:wrap; } .sel-head h2 { flex:1; margin:0; font-size:24px; font-weight:600; letter-spacing:-.01em; }
  .sel-setup { max-width:680px; margin:4vh auto 0; display:flex; flex-direction:column; gap:22px; } .sel-setup h2 { margin:0; font-size:28px; font-weight:600; letter-spacing:-.02em; } .sel-setup h3 { margin:0 0 10px; }
  .sel-row { display:flex; align-items:center; gap:8px; flex-wrap:wrap; } .sel-row select { width:auto; } .sel-dim { opacity:.7; font-size:13px; } .sel-err { color:#ff8a80; }
  .sel-lay { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:12px; }
  .sel-lay button { appearance:none; font:inherit; color:inherit; text-align:left; cursor:pointer; background:#1e1e1e; border:2px solid transparent; border-radius:14px; padding:16px; display:flex; flex-direction:column; gap:12px; }
  .sel-lay button[aria-pressed=true] { border-color:#f4f4f4; } .sel-lay b { font-weight:600; } .sel-lay span { font-size:13px; opacity:.7; }
  .sel-bars { height:42px; display:flex; flex-direction:column; justify-content:center; gap:4px; } .sel-bars div { display:flex; gap:3px; } .sel-bars i { height:10px; border-radius:3px; background:#6b6b6b; flex:1; } .sel-bars i.hot { background:#ff7d4d; }
  .sel-bar { height:6px; border-radius:3px; background:#383838; overflow:hidden; margin-top:14px; } .sel-bar i { display:block; height:100%; background:#ff7d4d; transition:width .3s; }
  .sel-grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(180px,1fr)); gap:20px 14px; } .sel-shot.off { opacity:.62; } .sel-shot.off img { filter:grayscale(1); }
  .sel-pic { position:relative; } .sel-pic .play { appearance:none; border:0; padding:0; display:block; width:100%; aspect-ratio:16/11; border-radius:12px; overflow:hidden; background:#000; cursor:pointer; } .sel-pic img { width:100%; height:100%; object-fit:cover; display:block; }
  .sel-tick { appearance:none; position:absolute; right:6px; top:6px; width:36px; height:36px; border:0; background:none; padding:5px; cursor:pointer; } .sel-tick i { display:grid; place-items:center; width:26px; height:26px; box-sizing:border-box; border-radius:13px; border:2px solid #fff; background:rgba(0,0,0,.35); color:transparent; font-style:normal; font-size:14px; } .sel-tick[aria-pressed=true] i { background:#ff7d4d; border-color:#ff7d4d; color:#141414; }
  .sel-cap { display:flex; justify-content:space-between; gap:8px; margin-top:8px; } .sel-cap span:first-child { min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; } .sel-cap b { font-weight:600; font-variant-numeric:tabular-nums; }
  .sel-line { display:grid; grid-template-columns:132px minmax(0,1fr) auto; gap:16px; padding:12px 0; border-top:1px solid #2a2a2a; align-items:start; } .sel-line.off { opacity:.5; } .sel-line p { margin:0 0 4px; font-size:16px; line-height:1.4; }
  .sel-link { appearance:none; border:0; background:none; font:inherit; color:inherit; text-decoration:underline; text-underline-offset:3px; cursor:pointer; padding:0; } .sel-take { display:grid; grid-template-columns:auto 28px minmax(0,1fr) auto; gap:10px; padding:9px 12px; border-radius:10px; background:#222; margin-top:6px; align-items:baseline; } .sel-take input { width:auto; accent-color:#ff7d4d; margin:0; }
  .sel-side { display:flex; flex-direction:column; gap:20px; min-height:100%; box-sizing:border-box; } .sel-side h2 { margin:0; font-size:17px; font-weight:600; } .sel-side label { display:block; } .sel-side label > span { display:flex; justify-content:space-between; margin-bottom:6px; } .sel-side label em { font-style:normal; opacity:.7; } .sel-side input[type=range] { width:100%; } .sel-side textarea { width:100%; box-sizing:border-box; min-height:96px; resize:vertical; }
  .sel-side #sel_b { gap:13px; } .sel-end { position:sticky; bottom:-20px; padding:12px 0 20px; margin-bottom:-20px; background:#1e1e1e; margin-top:auto; display:flex; flex-direction:column; gap:10px; } .sel-end .btn { justify-content:center; width:100%; }
  .sel-dot { flex:none; display:inline-block; width:12px; height:12px; border-radius:6px; background:#555; vertical-align:-1px; margin-right:6px; }
  .sel-spot { margin-bottom:30px; } .sel-spot header { display:flex; align-items:center; gap:10px; margin-bottom:12px; } .sel-spot header .sel-dot { width:20px; height:20px; border-radius:10px; margin:0; } .sel-spot header input { width:220px; font-size:17px; font-weight:600; } .sel-spot header select { width:auto; }
  .sel-tiles { display:grid; grid-template-columns:repeat(auto-fill,minmax(130px,1fr)); gap:14px 10px; } .sel-tile { appearance:none; border:0; background:none; padding:0; font:inherit; font-size:13px; color:inherit; text-align:left; cursor:pointer; min-width:0; } .sel-tile img { display:block; width:100%; aspect-ratio:16/10; object-fit:cover; border-radius:10px; background:#000; margin-bottom:6px; outline:3px solid transparent; outline-offset:-3px; } .sel-tile[aria-pressed=true] img { outline-color:#ff7d4d; } .sel-tile span { display:block; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
  .sel-side label.sel-check { display:flex; gap:10px; align-items:flex-start; cursor:pointer; } .sel-side label.sel-check > span { display:block; margin:0; } .sel-check input { width:18px; height:18px; flex:none; margin:1px 0 0; accent-color:#ff7d4d; } .sel-check small { display:block; font-size:13px; opacity:.7; } .sel-side input[type=text] { width:100%; box-sizing:border-box; } .sel-cam { display:flex; align-items:center; gap:10px; margin-top:8px; } .sel-cam span { flex:none; } .sel-check .sel-dot { margin-left:0; } .sel-check b { font-weight:400; white-space:nowrap; margin-right:10px; }
  .sel-player { position:absolute; inset:0; z-index:5; background:rgba(12,12,12,.94); display:grid; place-items:center; border-radius:14px; } .sel-player video { max-width:94%; max-height:84%; border-radius:12px; background:#000; } .sel-player .btn { position:absolute; right:12px; top:12px; }`;
  document.head.append(css);

  const SLIDERS = [["focus", "Focus", 0, 100, 5], ["exposure", "Exposure", 0, 100, 5], ["motion", "Movement", 0, 100, 5], ["steady", "Steadiness", 0, 100, 5],
                   ["strict", "How strict", 0, 95, 5], ["length", "Piece length", 1, 15, .5], ["per_clip", "Pieces per clip", 1, 10, 1]];
  const word = (k, v) => k === "length" ? v + " s" : k === "per_clip" ? v : k === "strict" ? (v < 25 ? "take most" : v < 55 ? "balanced" : v < 75 ? "good only" : "best only")
    : v < 5 ? "ignore" : v < 40 ? "less" : v <= 60 ? "normal" : v < 90 ? "more" : "first of all";
  const sec = s => s < 60 ? Math.round(s * 10) / 10 + " s" : Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0");
  const at = t => Math.floor(t / 60) + ":" + String(Math.floor(t % 60)).padStart(2, "0");
  const many = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
  let M, D, S = null, T = null, to = {}, view = null, setup = false, plan = null, off = new Set(), layout = "each", picked = false, place = false, folder = "", timer = 0, wait = 0, planN = 0, shown = false, msg = "", bad = false;
  const chosen = new Set(), open = new Set(), m = q => M.querySelector(q), d = q => D.querySelector(q);

  const ask = async (what, body) => { try { return await post("/api/selects_" + what, body); } catch (e) { return { error: "The hub is not answering" }; } };
  const say = (text, err) => { msg = text; bad = !!err; for (const e of [m("#sel_msg"), d("#sel_msg2")]) { e.textContent = text; e.classList.toggle("sel-err", bad); } };
  const send = async (what, body) => { say(""); const r = await ask(what, body); r.error ? say(r.error, true) : draw(r); return r; };
  async function load() {
    clearTimeout(timer); if (!shown) return;
    try { draw(await api("/api/selects")); } catch (e) { say("The hub is not answering", true); timer = setTimeout(load, 3000); }
  }

  // ---- where the selects go: a timeline that exists, or a new one
  async function where() {
    const r = await ask("targets"); if (r.error) return;
    const first = !T; T = r;
    for (const k of ["speech", "broll"]) if (first || to[k] && !T.timelines.some(t => t.uid === to[k])) to[k] = T.last[k] || "";
    drawWhere();
  }
  function drawWhere() {
    if (!T) return;
    for (const k of ["speech", "broll"]) d("#sel_to_" + k).innerHTML = `<option value="">+ New: ${esc(T.new[k])}</option>` + T.timelines.map(t => `<option value="${esc(t.uid)}"${t.uid === to[k] ? " selected" : ""}>${esc(t.name)}</option>`).join("");
  }

  // ---- step 1: what footage, laid out how
  async function look() {
    const n = ++planN; plan = null; drawSetup();
    const r = await ask("plan", { source: m("#sel_source").value, folder });
    if (n !== planN) return;
    plan = r.error ? { error: r.error, groups: [] } : r; off.clear();
    const days = (plan.days || []).length;
    if (!picked && plan.much && days > 1 && layout !== "none") layout = "day";      // a lot of footage: by day unless told otherwise
    if (plan.groups.length < 2 && layout === "each" || days < 2 && layout === "day") layout = "one";
    drawSetup();
  }
  function drawSetup() {
    const g = plan ? plan.groups : [], on = g.filter(x => !off.has(x.name)), n = on.reduce((a, x) => a + x.clips, 0);
    m("#sel_groups").innerHTML = !plan ? `<span class="sel-dim">Looking at the footage…</span>` : plan.error ? `<span class="sel-err">${esc(plan.error)}</span>`
      : g.map(x => `<button class="chip${off.has(x.name) ? "" : " on"}" data-group="${esc(x.name)}" aria-pressed="${!off.has(x.name)}">${esc(x.name || "Clips")} · ${x.clips}</button>`).join("");
    const bars = (rows, hot) => `<div class="sel-bars">${rows.map(k => `<div>${Array.from({ length: k }, (_, i) => `<i${hot && i % 3 === 1 ? ' class="hot"' : ""}></i>`).join("")}</div>`).join("")}</div>`;
    m("#sel_lay").innerHTML = [["each", bars([5, 7, 3]), "Separate timelines", g.length > 1 ? on.map(x => x.name).slice(0, 3).join(", ") + (on.length > 3 ? "…" : "") : "Only one source here"], ["one", bars([9]), "One long timeline", "Everything in a row, uncut"], ...(plan && (plan.days || []).length > 1 ? [["day", bars([4, 6, 2]), "By shooting day", `${plan.days.length} days, ${plan.days[0].date} to ${plan.days[plan.days.length - 1].date}`]] : []), ["none", bars([9], true), "Selects only", "No timelines of raw footage"]]
      .map(([k, pic, t, h]) => `<button data-lay="${k}" aria-pressed="${layout === k}"${k === "each" && g.length < 2 ? " disabled" : ""}>${pic}<div><b>${t}</b><br><span>${esc(h)}</span></div></button>`).join("");
    m("#sel_go").disabled = !n; m("#sel_go").textContent = layout === "none" ? "Find selects" : "Make timelines and find selects";
    const nm = m("#sel_short").value.trim() || (S && S.short) || "Project";
    m("#sel_names").textContent = `${nm}_${layout === "none" ? "" : (layout === "day" ? "DAY01_" : layout === "each" && on.length ? on[0].name.toUpperCase() + "_" : "") + "RAW, " + nm + "_"}A_ROLL_SELECTS`;
    m("#sel_count").textContent = n ? many(n, "clip") : ""; m("#sel_back").hidden = !(S && S.clips.length);
  }
  async function go() {
    const all = plan.groups.every(x => !off.has(x.name));
    m("#sel_go").disabled = true;
    const r = await send("find", { source: m("#sel_source").value, folder, layout, groups: all ? null : plan.groups.map(x => x.name).filter(x => !off.has(x)),
                                   mode: m("#sel_mode").value, language: m("#sel_language").value, model: m("#sel_model").value });
    m("#sel_go").disabled = false;
    if (!r.error) { setup = false; view = null; draw(r); where(); }
  }

  // ---- everything
  function draw(r) {
    clearTimeout(timer);
    if (r.error) return say(r.error, true);
    if (r.short && document.activeElement !== m("#sel_short")) m("#sel_short").value = r.short;
    const none = r.project === false; m("#sel_noproj").hidden = !none;
    if (none) { m("#sel_setup").hidden = m("#sel_work").hidden = m("#sel_result").hidden = true; d("#sel_ctl").hidden = true; return; }
    const first = !S; S = r; const j = r.job, run = j.running, any = r.clips.length > 0;
    if (first) {
      for (const k of ["mode", "language", "model"]) m("#sel_" + k).value = r.options[k];
      if (r.source) { m("#sel_source").value = r.source.kind; folder = r.source.folder || ""; }
      if (r.raw.length) layout = "none";      // they are in Resolve already
      d("#sel_brief").value = r.options.brief; d("#sel_seconds").value = r.options.seconds || "";
    }
    const start = !run && (setup || !any);
    if (start && m("#sel_setup").hidden) look();
    m("#sel_setup").hidden = !start; m("#sel_work").hidden = !run; m("#sel_result").hidden = start || run; d("#sel_ctl").hidden = start || run; Hub.side("selects", !(start || run));
    if (run) {
      m("#sel_step").textContent = j.step || "Starting"; m("#sel_of").textContent = j.total ? `${Math.min(j.done + 1, j.total)} of ${j.total}` : "";
      m("#sel_work .sel-bar i").style.width = j.total ? 100 * j.done / j.total + "%" : "12%"; timer = setTimeout(load, 1000); return;
    }
    if (j.error && !msg) say(j.error, true); else if (j.note && !msg) say(j.note);
    if (start) return;
    const has = { speech: r.lines.length > 0, broll: r.broll.length > 0, places: r.places.length > 0 };
    if (!view || !has[view]) view = has.speech ? "speech" : "broll";
    M.querySelectorAll("[data-view]").forEach(b => { b.classList.toggle("on", b.dataset.view === view); b.disabled = !has[b.dataset.view]; });
    const issues = r.clips.filter(c => c.issue);
    m("#sel_skipped").textContent = issues.length ? "Skipped: " + issues.slice(0, 3).map(c => `${c.name} (${c.issue})`).join(", ") + (issues.length > 3 ? ` and ${issues.length - 3} more` : "") : "";
    d("#sel_b").hidden = view !== "broll"; d("#sel_s").hidden = view !== "speech"; d("#sel_p").hidden = view !== "places";
    ({ speech: drawLines, broll: drawShots, places: drawPlaces })[view](r);
    const a = r.lines.filter(l => l.on).length, b = r.broll.flatMap(c => c.picks).filter(p => p.on).length;
    d("#sel_choose").hidden = place; d("#sel_place").hidden = !place;
    d("#sel_row_speech").hidden = !a; d("#sel_row_broll").hidden = !b;
    const g = r.groups, o = r.options, names = { none: "no sections", day: "by shooting day", topic: "by meaning", place: "by location" }, by = o.group === "auto" ? g.auto : o.group, fresh = a && !to.speech || b && !to.broll;
    d("#sel_group").innerHTML = [["auto", `Automatic: ${names[g.auto]}`], ["none", "No sections"], ["day", `By shooting day${g.days > 1 ? ` (${g.days})` : ""}`, g.days < 2], ["topic", `By meaning${g.topics ? ` (${g.topics})` : ""}`, !r.lines.length || !r.claude && !g.topics], ["place", `By location${g.places > 1 ? ` (${g.places})` : ""}`, g.places < 2], ["source", `By source${g.sources > 1 ? ` (${g.sources})` : ""}`, g.sources < 2]]
      .map(([k, t, no]) => `<option value="${k}"${k === o.group ? " selected" : ""}${no && k !== o.group ? " disabled" : ""}>${t}</option>`).join("");
    d("#sel_split").hidden = by === "none" || !fresh;
    D.querySelectorAll("[data-split]").forEach(e => e.classList.toggle("on", !!+e.dataset.split === !!o.split));
    d("#sel_ghint").textContent = by === "topic" && b ? "B-roll joins what was said around the time it was shot." : g.much && by === "none" ? "That is a lot for one long run. Sections make it easier to find things." : by !== "none" && (!o.split || !fresh) ? "A blue marker starts every section." : "";
    D.querySelectorAll("[data-above]").forEach(e => e.classList.toggle("on", !!+e.dataset.above === !!o.above));
    d("#sel_ahint").textContent = o.above ? "Every clip in full: selects on the upper track, what was not taken stays under them." + (a && r.lines.some((l, i) => i && l.on && r.lines[i - 1].on && l.id < r.lines[i - 1].id) ? " Lines lie in shooting order here. To keep the order you see, use Selects only." : "") : "Only the selects, one after another in the order you see.";
    const spots = r.places.length, tick2 = (k, on, no) => { d("#sel_x_" + k).checked = on && !no; d("#sel_x_" + k).disabled = !!no; };
    tick2("colors", o.colors, spots < 2 && !r.places.some(p => p.own)); tick2("color_groups", o.color_groups, !r.color_groups.length); tick2("bins", o.bins);
    d("#sel_h_colors").innerHTML = spots > 1 ? r.places.map(p => `<b>${dot(p.color)}${esc(p.name)}</b>`).join(" ") : "One location, nothing to tell apart";
    d("#sel_h_color_groups").textContent = r.color_groups.length ? r.color_groups.join(", ") : "One camera and one location: not needed";
    const one = document.activeElement !== d("#sel_shots"); if (one) d("#sel_shots").value = o.shots; d("#sel_shots").hidden = !o.bins;
    d("#sel_h_bins").textContent = [r.topics.length && "A-roll by topic", spots > 1 ? "B-roll by location, inside each:" : "B-roll:"].filter(Boolean).join(". ");
    d("#sel_ghint").hidden = !d("#sel_ghint").textContent; d("#sel_own").hidden = !(a && to.speech || b && to.broll);
    d("#sel_sum").innerHTML = d("#sel_sum2").innerHTML = [a && `A-roll: ${many(a, "line")}, ${sec(r.seconds.speech)}`, b && `B-roll: ${many(b, "piece")}, ${sec(r.seconds.broll)}`].filter(Boolean).join("<br>") || "Nothing is selected yet";
    d("#sel_next").disabled = d("#sel_build").disabled = !(a + b);
    d("#sel_build").textContent = !fresh ? "Add to the timeline" : a && to.speech || b && to.broll ? "Add and create" : "Create timeline";
  }
  const dot = c => `<i class="sel-dot" style="background:${(S && S.colors[c]) || "#555"}"></i>`;
  const spot = id => { const c = S.clips.find(x => x.id === id), p = c && S.places.find(x => x.id === c.place); return p && S.places.length > 1 ? `<span title="${esc(p.name)}">${dot(p.color)}</span>` : ""; };
  // ---- where it was shot: the hub proposes, the user renames, recolors, joins and moves
  function drawPlaces(r) {
    const by = p => r.clips.filter(c => c.place === p.id && !c.issue), typing = M.contains(document.activeElement) && document.activeElement.dataset.place;
    for (const id of chosen) if (!r.clips.some(c => c.id === id)) chosen.delete(id);
    m("#sel_title").textContent = many(r.places.length, "location");
    if (!typing) m("#sel_body").innerHTML = r.places.map(p => `<section class="sel-spot"><header>${dot(p.color)}<input type="text" data-place="${p.id}" value="${esc(p.name)}" maxlength="40" aria-label="Name of the location">
        <select data-color="${p.id}" aria-label="Clip color"><option value="">No color</option>${Object.keys(r.colors).map(c => `<option${c === p.color ? " selected" : ""}>${c}</option>`).join("")}</select><span class="sel-dim">${many(by(p).length, "clip")}</span></header>
        <div class="sel-tiles">${by(p).map(c => `<button class="sel-tile" data-clip="${c.id}" aria-pressed="${chosen.has(c.id)}"><img loading="lazy" alt="" src="/api/selects_thumb?clip=${c.id}&t=${(c.duration / 2).toFixed(1)}"><span title="${esc(c.name)}">${esc(c.name)}</span><span class="sel-dim">${esc(c.cam || "Camera not known")}</span></button>`).join("")}</div></section>`).join("");
    const cams = [...new Set(r.clips.filter(c => !c.issue).map(c => c.cam || ""))], n = chosen.size;
    d("#sel_look").hidden = !r.claude; d("#sel_move").hidden = !n; d("#sel_hint").hidden = !!n; d("#sel_n").textContent = many(n, "clip") + " chosen";
    d("#sel_names2").innerHTML = r.places.map(p => `<option value="${esc(p.name)}">`).join(""); d("#sel_cams2").innerHTML = cams.filter(Boolean).map(c => `<option value="${esc(c)}">`).join("");
    if (!D.contains(document.activeElement) || !document.activeElement.dataset.cam) d("#sel_cams").innerHTML = cams.map(c => `<div class="sel-cam"><input type="text" maxlength="24" data-cam="${esc(c)}" value="${esc(c)}" placeholder="Not known, type it" aria-label="Camera"><span class="sel-dim">${many(r.clips.filter(x => !x.issue && (x.cam || "") === c).length, "clip")}</span></div>`).join("");
  }
  const pic = (c, a, b, name) => `<button class="play" data-play="${c},${a},${b}" aria-label="Play ${esc(name)}"><img loading="lazy" alt="" src="/api/selects_thumb?clip=${c}&t=${((a + b) / 2).toFixed(1)}"></button>`;
  const tick = (attr, on) => `<button class="sel-tick" ${attr} aria-pressed="${on}" aria-label="Use it"><i>✓</i></button>`;
  function drawShots(r) {
    const good = r.broll.flatMap(c => c.picks.map(p => ({ ...p, c }))).sort((a, b) => b.score - a.score), rest = r.broll.filter(c => !c.picks.length), n = good.filter(p => p.on).length;
    m("#sel_title").textContent = `${many(n, "good piece")} out of ${many(r.broll.length, "clip")}`;
    m("#sel_body").innerHTML = `<div class="sel-grid">` + good.map(p => `<div class="sel-shot${p.on ? "" : " off"}"><div class="sel-pic">${pic(p.c.clip, p.start, p.end, p.c.name)}${tick(`data-piece="${p.c.clip},${p.start},${p.end},${p.on ? 0 : 1}"`, p.on)}</div>
        <div class="sel-cap"><span title="${esc(p.c.name)}">${spot(p.c.clip)}${esc(p.c.name)}</span><b>${p.score}</b></div><div class="sel-dim">${at(p.start)} to ${at(p.end)}, ${esc([p.camera, ...p.why].join(", ").toLowerCase())}</div></div>`).join("")
      + rest.map(c => `<div class="sel-shot off"><div class="sel-pic">${pic(c.clip, 0, Math.min(c.duration, 20), c.name)}</div><div class="sel-cap"><span title="${esc(c.name)}">${esc(c.name)}</span><b>${c.verdict.score}</b></div><div class="sel-dim">${esc(c.verdict.why)}</div></div>`).join("") + `</div>`;
    for (const [k] of SLIDERS) { const e = d("#sel_o_" + k), v = r.options[k]; if (document.activeElement !== e) e.value = v; d("#sel_w_" + k).textContent = word(k, v); }
    d("#sel_camera").value = r.options.camera;
  }
  function drawLines(r) {
    const n = r.lines.filter(l => l.on).length; m("#sel_title").textContent = `${many(n, "line")} out of ${r.lines.length}`;
    d("#sel_meaning").hidden = !r.claude;
    d("#sel_ai").textContent = r.ai ? r.ai.summary : r.claude ? "Now: best take of every line, chosen on this Mac. Claude reads only the text, one request." : "Claude is off. Takes are chosen on this Mac.";
    m("#sel_body").innerHTML = r.lines.map((l, i) => {
      const t = l.takes.find(x => x.id === l.pick), more = l.takes.length > 1;
      return `<div class="sel-line${l.on ? "" : " off"}"><div class="sel-pic">${pic(t.clip, t.start, t.end, "this line")}${tick(`data-on="${l.id},${l.on ? 0 : 1}"`, l.on)}</div><div><p>${esc(t.text)}</p>
        <div class="sel-dim">${spot(t.clip)}${sec(t.end - t.start)} · ${esc(l.why || t.why.join(", "))}${more ? ` · <button class="sel-link" data-open="${l.id}" aria-expanded="${open.has(l.id)}">${l.takes.length} takes${l.close ? ", close call" : ""}</button>` : ""}</div>
        ${more && open.has(l.id) ? l.takes.map(x => `<div class="sel-take"><input type="radio" name="sel_l${l.id}" data-take="${l.id},${x.id}"${x.id === l.pick ? " checked" : ""} aria-label="Use this take"><b>${x.score}</b><span>${esc(x.text)}<br><span class="sel-dim">${esc(x.why.join(", "))}</span></span><button class="sel-link" data-play="${x.clip},${x.start},${x.end}">Play</button></div>`).join("") : ""}</div>
        <div class="sel-row"><button class="btn" data-move="${l.id},${i - 1}"${i ? "" : " disabled"} aria-label="Move up">↑</button><button class="btn" data-move="${l.id},${i + 1}"${i < r.lines.length - 1 ? "" : " disabled"} aria-label="Move down">↓</button></div></div>`;
    }).join("");
  }
  const shut = () => { const v = m("video"); m(".sel-player").hidden = true; v.pause(); v.removeAttribute("src"); v.load(); };
  const meaning = () => send("meaning", { brief: d("#sel_brief").value, seconds: Number(d("#sel_seconds").value) || 0 });

  Hub.tool({
    id: "selects", label: "Selects", order: 20, timeline: false, placeholder: "Only steady shots, strongest line first…",
    icon: '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M8.5 8L20 18M8.5 16L20 6"/>',
    main(el) {
      M = document.createElement("div"); M.className = "sel-root"; el.append(M);
      M.innerHTML = `<div id="sel_msg" class="sel-dim" role="status"></div><p id="sel_noproj" class="hint" hidden>Create or open a project first.</p>
        <div id="sel_setup" class="sel-setup" hidden><h2>What footage do we start with?</h2>
          <div><div class="sel-row" style="margin-bottom:12px"><select id="sel_source" aria-label="Where the footage is"><option value="project">All project footage</option><option value="bin">Open bin</option><option value="selected">Selected clips</option><option value="timeline">Open timeline</option><option value="folder">Folder on disk…</option></select><span id="sel_count" class="sel-dim"></span></div><div id="sel_groups" class="sel-row"></div></div>
          <div><h3>Lay it out in Resolve as</h3><div id="sel_lay" class="sel-lay"></div></div>
          <div class="sel-row"><label for="sel_short">Short name for timelines</label><input type="text" id="sel_short" maxlength="40" style="width:150px"><span id="sel_names" class="sel-dim"></span></div>
          <div class="sel-row"><select id="sel_mode" aria-label="What to look for"><option value="auto">Speech and B-roll</option><option value="speech">Speech only</option><option value="broll">B-roll only</option></select>
            <select id="sel_language" aria-label="Language"><option value="">Auto language</option><option value="en">English</option><option value="ru">Russian</option><option value="uk">Ukrainian</option></select>
            <select id="sel_model" aria-label="Speech recognition"><option value="small">Fast listening</option><option value="medium">Accurate listening</option><option value="large">Best listening</option></select></div>
          <div class="sel-row"><button class="btn primary" id="sel_go" disabled></button><button class="btn" id="sel_back" hidden>Back to results</button></div></div>
        <div id="sel_work" class="sel-setup" hidden><div role="status"><h2 id="sel_step"></h2><div class="sel-bar"><i></i></div></div><div class="sel-row"><span id="sel_of" class="sel-dim" style="flex:1"></span><button class="btn" id="sel_stop">Stop</button></div></div>
        <div id="sel_result" hidden><div class="sel-head"><h2 id="sel_title"></h2><button class="btn" id="sel_new">Change footage</button><div class="seg"><button data-view="broll">B-roll</button><button data-view="speech">Speech</button><button data-view="places">Locations</button></div></div><div id="sel_body"></div><p id="sel_skipped" class="sel-dim"></p></div>
        <div class="sel-player" hidden><video controls></video><button class="btn" id="sel_shut">Close</button></div>`;
      M.onclick = async e => {
        const b = e.target.closest("button"); if (!b) { if (e.target.classList.contains("sel-player")) shut(); return; } const x = b.dataset;
        if (b.id === "sel_go") return go(); if (b.id === "sel_stop") return send("stop"); if (b.id === "sel_shut") return shut();
        if (b.id === "sel_new") { setup = true; say(""); return draw(S); } if (b.id === "sel_back") { setup = false; say(""); return draw(S); }
        if (x.group !== undefined) { off.has(x.group) ? off.delete(x.group) : off.add(x.group); drawSetup(); }
        else if (x.lay) { layout = x.lay; picked = true; drawSetup(); }
        else if (x.clip) { const i = +x.clip; chosen.has(i) ? chosen.delete(i) : chosen.add(i); b.setAttribute("aria-pressed", chosen.has(i)); drawPlaces(S); m(`[data-clip="${i}"]`).focus(); }
        else if (x.view) { view = x.view; say(""); draw(S); }
        else if (x.open) { const i = +x.open; open.has(i) ? open.delete(i) : open.add(i); draw(S); }
        else if (x.play) { const [c, a, z] = x.play.split(","), v = m("video"); m(".sel-player").hidden = false; v.src = `/api/selects_clip?clip=${c}&start=${a}&end=${z}`; v.play().catch(() => {}); m("#sel_shut").focus(); }
        else if (x.move) { const [id, to] = x.move.split(",").map(Number); send("line", { id, to }); }
        else if (x.on) { const [id, on] = x.on.split(",").map(Number); send("line", { id, on: !!on }); }
        else if (x.piece) { const [clip, start, end, on] = x.piece.split(",").map(Number); send("piece", { clip, start, end, on: !!on }); }
      };
      M.onkeydown = e => { if (e.key === "Escape" && !m(".sel-player").hidden) shut(); };
      M.onchange = async e => {
        if (e.target.dataset.take) { const [id, take] = e.target.dataset.take.split(",").map(Number); return send("line", { id, take }); }
        if (e.target.dataset.place) { const i = +e.target.dataset.place, v = e.target.value; e.target.blur(); return send("place", { id: i, name: v }); }
        if (e.target.dataset.color) return send("place", { id: +e.target.dataset.color, color: e.target.value });
        if (e.target.id === "sel_short") { await send("name", { short: e.target.value }); return drawSetup(); }
        if (e.target.id !== "sel_source") return;
        if (e.target.value === "folder") {
          const f = await post("/api/pick_folder", { prompt: "Choose the folder with your footage" }).catch(() => ({ error: "The hub is not answering" }));
          if (!f.path) { e.target.value = "project"; if (f.error) say(f.error, true); } else folder = f.path;
        }
        look();
      };
    },
    side(el) {
      D = document.createElement("div"); D.className = "sel-side"; el.append(D);
      D.innerHTML = `<div id="sel_ctl" class="sel-side" style="flex:1" hidden><div id="sel_choose" class="sel-side" style="flex:1">
        <div id="sel_b" class="sel-side" style="min-height:0"><h2>What counts as good</h2>${SLIDERS.map(([k, t, a, b, s]) => `<label><span>${t}<em id="sel_w_${k}"></em></span><input type="range" id="sel_o_${k}" min="${a}" max="${b}" step="${s}"></label>`).join("")}
          <label><span>Camera</span><select id="sel_camera"><option value="any">Any</option><option value="static">Static and handheld</option><option value="moving">Moving</option></select></label><div class="sel-dim">Measured on this Mac. No Claude limit used.</div></div>
        <div id="sel_s" class="sel-side" style="min-height:0"><h2>What the video should say</h2><textarea id="sel_brief" aria-label="What the video should say" placeholder="Reel about back pain, strongest line first"></textarea>
          <label><span>Length, seconds</span><input type="number" id="sel_seconds" min="0" max="3600" placeholder="Any"></label><div id="sel_ai" class="sel-dim"></div><button class="btn" id="sel_meaning">Choose by meaning</button><button class="btn" id="sel_local">Best take of every line</button></div>
        <div id="sel_p" class="sel-side" style="min-height:0"><h2>Where and with what it was shot</h2><div class="sel-dim">Told apart by color and time on this Mac. Rename them, choose a color, or give two the same name to join them.</div>
          <div id="sel_look"><button class="btn" id="sel_places" style="width:100%">Name them with Claude</button><div class="sel-dim" style="margin-top:8px">Claude sees one small picture of every clip, one request.</div></div>
          <div id="sel_hint" class="sel-dim">Something in the wrong place? Click the clips to move them.</div>
          <div id="sel_move" class="sel-side" style="min-height:0;gap:10px" hidden><b id="sel_n"></b><input type="text" id="sel_mv_place" list="sel_names2" maxlength="40" placeholder="Location, old or new" aria-label="Location"><input type="text" id="sel_mv_cam" list="sel_cams2" maxlength="24" placeholder="Camera" aria-label="Camera"><div class="sel-row"><button class="btn primary" id="sel_mv">Move</button><button class="btn" id="sel_mv_no">Cancel</button></div></div>
          <datalist id="sel_names2"></datalist><datalist id="sel_cams2"></datalist><div><h3 style="margin:0">Cameras</h3><div id="sel_cams"></div></div></div>
        <div class="sel-end"><div id="sel_sum" class="sel-dim"></div><button class="btn primary" id="sel_next">Put them on a timeline</button></div></div>
        <div id="sel_place" class="sel-side" style="flex:1;gap:16px" hidden><h2>Where do they go?</h2>
          <label id="sel_row_speech"><span>A-roll</span><select id="sel_to_speech" data-to="speech" style="width:100%"></select></label><label id="sel_row_broll"><span>B-roll</span><select id="sel_to_broll" data-to="broll" style="width:100%"></select></label>
          <div><div class="seg"><button data-above="1">Over the footage</button><button data-above="0">Selects only</button></div><div id="sel_ahint" class="sel-dim" style="margin-top:8px"></div></div>
          <div id="sel_own" class="sel-dim">On your own timeline they go to the end. What is there stays as it is, repeats are skipped.</div>
          <label><span>Sections</span><select id="sel_group" style="width:100%"></select></label><div class="seg" id="sel_split"><button data-split="0">One timeline</button><button data-split="1">Separate</button></div><div id="sel_ghint" class="sel-dim"></div>
          ${[["colors", "Clip color by location"], ["color_groups", "Groups on the Color page"], ["bins", "Empty folders in SELECTS"]].map(([k, t]) => `<label class="sel-check"><input type="checkbox" id="sel_x_${k}"><span>${t}<small id="sel_h_${k}"></small></span></label>`).join("")}<input type="text" id="sel_shots" maxlength="200" aria-label="Folders by shot size, separated by commas">
          <details class="sel-dim"><summary style="cursor:pointer">Bigger video? Copy the open timeline as a stage</summary><input type="text" id="sel_video" maxlength="40" style="width:100%;box-sizing:border-box;margin-top:10px" aria-label="Name of this video" placeholder="Video name, from the timeline"><div class="seg" style="margin-top:10px"><button data-stage="ASSEMBLY">Assembly</button><button data-stage="ROUGH_CUT">Rough cut</button><button data-stage="FINAL_CUT">Final cut</button></div></details>
          <div class="sel-end"><div id="sel_msg2" class="sel-dim" role="status"></div><div id="sel_sum2" class="sel-dim"></div><button class="btn primary" id="sel_build"></button><button class="btn" id="sel_prev">Back</button></div></div></div>`;
      D.onclick = async e => {
        const b = e.target.closest("button"); if (!b) return;
        if (b.dataset.stage) { say("Copying in Resolve…"); const r = await ask("stage", { stage: b.dataset.stage, short: d("#sel_video").value.trim() }); return r.error ? say(r.error, true) : say(`Open in Resolve: ${r.timeline}, a copy of ${r.from}`); }
        if (b.dataset.above) return send("options", { above: !!+b.dataset.above });
        if (b.id === "sel_places") return send("places");
        if (b.id === "sel_mv_no") { chosen.clear(); return draw(S); }
        if (b.id === "sel_mv") {
          const name = d("#sel_mv_place").value.trim(), cam = d("#sel_mv_cam").value.trim(); if (!name && !cam) return say("Type a location or a camera", true);
          const got = await send("place", { clips: [...chosen], ...(name ? { name } : {}), ...(cam ? { cam } : {}) });
          if (!got.error) { chosen.clear(); d("#sel_mv_place").value = d("#sel_mv_cam").value = ""; draw(S); } return;
        }
        if (b.dataset.split) return send("options", { split: !!+b.dataset.split });
        if (b.id === "sel_next" || b.id === "sel_prev") { place = b.id === "sel_next"; say(""); if (place) where(); return draw(S); }
        if (b.id === "sel_meaning") meaning(); else if (b.id === "sel_local") send("local");
        else if (b.id === "sel_build") {
          b.disabled = true; say("Building in Resolve…"); const r = await ask("build", { what: "all", split: S.options.split, into: to }); b.disabled = false;
          if (!r.error) { T = null; await where(); draw(S); }
          r.error ? say(r.error, true) : !r.clips ? say("Nothing new to add: these pieces are on the timeline already") : say(`In Resolve: ${[...new Set(r.timelines)].join(", ")}. ${S.options.above ? `${many(r.clips, "select")} on the upper track, ${many(r.below, "piece")} left under them` : `Added ${r.clips}`}${r.color_groups.length ? `. Color page: ${many(r.color_groups.length, "group")}` : ""}${r.bins.length ? `. ${many(r.bins.length, "new empty folder")}` : ""}${r.skipped ? `, ${r.skipped} were there already` : ""}${r.bin ? `. Saved in ${r.bin}` : ""}${r.warning ? ". " + r.warning : ""}`);
        }
      };
      D.oninput = e => { const k = e.target.id.replace("sel_o_", ""); if (k === e.target.id) return; d("#sel_w_" + k).textContent = word(k, +e.target.value); clearTimeout(wait); wait = setTimeout(() => send("options", { [k]: e.target.value }), 120); };
      D.onchange = e => { if (e.target.id === "sel_group") { const v = e.target.value; return v === "topic" && !S.topics.length ? send("topics") : send("options", { group: v }); }
        if (e.target.id.startsWith("sel_x_")) return send("options", { [e.target.id.slice(6)]: e.target.checked }); if (e.target.id === "sel_shots") { const v = e.target.value; e.target.blur(); return send("options", { shots: v }); }
        if (e.target.dataset.cam !== undefined) { const was = e.target.dataset.cam, v = e.target.value.trim(); e.target.blur(); return send("place", { clips: S.clips.filter(c => !c.issue && (c.cam || "") === was).map(c => c.id), cam: v }); }
        if (e.target.dataset.to) { to[e.target.dataset.to] = e.target.value; return draw(S); } if (e.target.id === "sel_camera") send("options", { camera: e.target.value }); };
    },
    show() { shown = true; load(); where(); },
    hide() { shown = false; clearTimeout(timer); shut(); },
    ask(text) {
      if (!S || !S.clips.length || S.job.running) return say(S && S.job.running ? "Still working on the footage" : "Find selects first", true);
      if (view === "broll") return send("tune", { text });
      d("#sel_brief").value = text; meaning();
    },
  });
})();
