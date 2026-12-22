// Subtitles in a style made for one client. P.style = { hook, main, accent }: three roles of one family.
// P.chunks = [{ start, end, role, words: [{ t, start, end, key }] }] in seconds from the clip start.
// P.hide = [[a, b], ...]: times when another graphic owns the screen.
(function () {
  const M = Motion(window.P, window.K), { P, K, W, H, D, s, stage, tl, C, F, ease } = M;
  const st = document.createElement("style");
  st.textContent = `.ph{position:absolute;left:0;right:0;visibility:hidden}.in{position:absolute;left:0;right:0;top:0;transform:translateY(-50%);display:flex;flex-direction:column}
    .ln{display:block}.w{display:inline-block;position:relative;white-space:nowrap}.w>i,.w>b{display:inline-block;font-style:inherit;font-weight:inherit;position:relative}
    .mask{overflow:hidden;padding:.1em .08em .2em;margin:-.1em -.08em -.2em}.w>.km{position:absolute;z-index:0;transform:scaleX(0);transform-origin:0 50%}.w>b{z-index:1}`;
  document.head.appendChild(st);
  const HALO = `0 0 ${2 * s}px rgba(0,0,0,.55),0 ${2 * s}px ${14 * s}px rgba(0,0,0,.5),0 0 ${34 * s}px rgba(0,0,0,.28)`;
  const ROLE = { font: "text", weight: 700, size: 1, caps: false, tracking: -.02, lead: 1.08, enter: "rise", pace: "spoken", layout: "line", align: "center", key: "color", plate: "none", keyScale: 1, dim: 1 };
  const role = (n) => Object.assign({}, ROLE, (P.style || {}).main || {}, (P.style || {})[n] || {});
  const PLATE = { surface: [C.surface, M.contrast(C.surface, "#ffffff") > 4 ? "#ffffff" : "#111114"], light: ["#ffffff", "#141417"], accent: [C.accent, C.onAccent] };
  const covered = (c) => (P.hide || []).some(([a, b]) => c.start + .05 < b && c.end - .05 > a);

  function phrase(c) {
    const R = role(c.role), size = (K.text.size_px || 64) * s * 1.16 * R.size * (P.scale || 1), plate = PLATE[R.plate];
    const ink = plate ? plate[1] : R.ink === "accent" ? C.accentOn("#101010") : "#ffffff";
    const onKey = plate ? (R.plate === "accent" ? plate[1] : C.accentOn(plate[0])) : C.accentOn("#101010");
    const side = W * (R.align === "center" ? .08 : (K.layout.safe_x || .08)), y = R.y ?? P.y ?? .3;
    const box = document.createElement("div"); box.className = "ph"; box.style.top = (1 - y) * 100 + "%"; stage.appendChild(box);
    const inn = document.createElement("div"); inn.className = "in"; box.appendChild(inn);
    inn.style.cssText = `align-items:${{ left: "flex-start", right: "flex-end" }[R.align] || "center"};padding:0 ${side}px;color:${ink};font-family:${R.font === "display" ? F.display : F.text};font-weight:${R.weight};font-size:${size}px;line-height:${R.lead};letter-spacing:${R.tracking}em;text-align:${R.align};${R.italic ? "font-style:italic;" : ""}`;
    const cs = (t) => R.caps ? t.toUpperCase() : t;
    const words = c.words.map((w) => {
      const o = document.createElement("span"); o.className = "w"; const b = document.createElement("b"); b.textContent = cs(w.t); if (!plate) o.style.textShadow = HALO;
      if (w.key) { if (R.keyFont === "display") b.style.fontFamily = F.display; if (R.keyItalic) b.style.fontStyle = "italic"; if (R.keyScale !== 1) b.style.fontSize = R.keyScale + "em"; }
      o.appendChild(b); return { ...w, o, b };
    });

    // ---- layout: how the words of one phrase sit together
    const lines = [], line = (ws) => { const l = document.createElement("span"); l.className = "ln"; ws.forEach((w, i) => { if (i) l.appendChild(document.createTextNode(" ")); l.appendChild(w.o); }); inn.appendChild(l); lines.push(l); return l; };
    const maxW = W - side * 2;
    const single = R.layout === "single";
    if (R.layout === "stack" || R.layout === "poster") {
      // short words share a line, so the block reads as a shape and not as a ladder
      let run = [], n = 0; const goal = Math.max(5, Math.round(words.reduce((a, w) => a + w.t.length, 0) / Math.min(4, Math.ceil(words.length / 1.6))));
      words.forEach((w) => { if (run.length && n + w.t.length + 1 > goal + 1 && !(run.length === 1 && run[0].t.length <= 3)) { line(run); run = []; n = 0; } run.push(w); n += w.t.length + 1; }); if (run.length) line(run);
      if (R.layout === "poster") lines.forEach((l) => { l.style.fontSize = Math.min(size * 2.1, size * maxW * .86 / Math.max(1, l.offsetWidth)) + "px"; l.style.lineHeight = .92; });
    } else if (R.layout === "split" && words.some((w) => w.key) && words.length > 1) {
      let run = []; const flush = () => { if (run.length) { const l = line(run); l.style.fontSize = ".56em"; l.style.lineHeight = 1.15; run = []; } };
      words.forEach((w) => { if (w.key) { flush(); const l = line([w]); w.b.style.fontFamily = F.display; w.b.style.fontSize = ""; l.style.fontSize = "1.7em"; l.style.lineHeight = 1; } else run.push(w); }); flush();
    } else if (single) { inn.style.display = "block"; words.forEach((w) => { const l = line([w]); l.style.cssText = "position:absolute;left:0;right:0;top:0;transform:translateY(-50%);text-align:center;visibility:hidden"; }); }
    else line(words);
    lines.forEach((l) => { l.style.maxWidth = maxW + "px"; const w = Math.max(...[...l.querySelectorAll(".w")].map((x) => x.offsetWidth)); if (w > maxW) l.style.fontSize = parseFloat(getComputedStyle(l).fontSize) * maxW / w + "px"; });
    if (plate) { const t = single ? lines : [inn]; if (!single) { const wrap = document.createElement("div"); wrap.style.cssText = `background:${plate[0]};padding:.2em .42em .24em;border-radius:${(R.radius ?? .18)}em;max-width:${maxW}px`; while (inn.firstChild) wrap.appendChild(inn.firstChild); inn.appendChild(wrap); c.plate = wrap; } else t.forEach((l) => { l.firstChild.style.cssText += `;background:${plate[0]};padding:.08em .3em .12em;border-radius:${(R.radius ?? .18)}em`; }); }

    // ---- time
    const end = Math.min(c.end, D), at = (w) => R.pace === "spoken" || single ? Math.max(c.start, Math.min(w.start, end - .1)) : c.start;
    tl.set(box, { visibility: "visible" }, c.start);
    if (c.plate) { if (R.enter === "cut") tl.set(c.plate, { opacity: 1 }, c.start); else tl.fromTo(c.plate, { clipPath: `inset(0 ${R.align === "left" ? "100% 0 0" : "50% 0 50%"})` }, { clipPath: "inset(0 0% 0 0%)", duration: .24, ease: ease.move }, c.start); }
    words.forEach((w, i) => {
      const t0 = at(w) + (R.pace === "spoken" || single ? 0 : i * .035), n = w.b, one = { immediateRender: true };
      if (single) { tl.set(lines[i], { visibility: "visible" }, t0); if (i + 1 < words.length) tl.set(lines[i], { visibility: "hidden" }, at(words[i + 1])); }
      if (R.enter === "rise" || R.enter === "tilt") { w.o.classList.add("mask"); w.o.style.textShadow = plate ? "" : `0 ${2 * s}px ${8 * s}px rgba(0,0,0,.55)`; tl.fromTo(n, { yPercent: 140, rotate: R.enter === "tilt" ? 8 : 0, transformOrigin: "0 100%" }, { yPercent: 0, rotate: 0, duration: .3, ease: "power4.out", ...one }, t0); }
      else if (R.enter === "blur") tl.fromTo(n, { opacity: 0, filter: `blur(${8 * s}px)` }, { opacity: 1, filter: "blur(0px)", duration: .18, ease: "power1.out", ...one }, t0);
      else if (R.enter === "drop") tl.fromTo(n, { opacity: 0, scale: 1.5, filter: `blur(${9 * s}px)` }, { opacity: 1, scale: 1, filter: "blur(0px)", duration: .18, ease: "power3.out", ...one }, t0);
      else if (R.enter === "whip") tl.fromTo(n, { opacity: 0, x: -90 * s, filter: `blur(${7 * s}px)` }, { opacity: 1, x: 0, filter: "blur(0px)", duration: .22, ease: "power4.out", ...one }, t0);
      else if (R.enter === "wipe") tl.fromTo(n, { clipPath: "inset(-10% 106% -20% -5%)" }, { clipPath: "inset(-10% -5% -20% -5%)", duration: .22, ease: ease.move, ...one }, t0);
      else if (R.enter === "ink") { tl.fromTo(n, { opacity: 0 }, { opacity: R.dim < 1 ? R.dim : .55, duration: .1, ease: "none", ...one }, c.start); tl.to(n, { opacity: 1, duration: .12, ease: "none" }, Math.max(c.start + .1, Math.min(w.start, end - .1))); }
      else tl.fromTo(n, { opacity: 0 }, { opacity: 1, duration: .01, ...one }, t0);
      if (w.key) mark(R, w, Math.min(t0 + .1, end - .2), onKey, plate);
    });
    if (c.role === "hook" && R.leave !== "cut" && end - c.start > .8) tl.to(inn, { opacity: 0, filter: `blur(${8 * s}px)`, duration: .14, ease: "power1.in" }, end - .14);
    if (single) tl.set(lines, { visibility: "hidden" }, end);
    tl.set(box, { visibility: "hidden" }, end);
  }

  // ---- how the key word stands out
  function mark(R, w, t, onKey, plate) {
    const kind = R.key;
    if (kind === "none") return;
    const add = (css) => { const k = document.createElement("i"); k.className = "km"; k.style.cssText = css; w.o.insertBefore(k, w.b); return k; };
    if (kind === "block") {
      const bg = plate && R.plate === "accent" ? C.surface : C.accent, fg = plate && R.plate === "accent" ? PLATE.surface[1] : C.onAccent;
      w.o.style.margin = "0 .1em"; const k = add(`inset:.02em -.13em -.02em;background:${bg};border-radius:${R.radius ?? .12}em`); w.o.classList.remove("mask");
      tl.to(k, { scaleX: 1, duration: .2, ease: ease.move }, t); tl.to(w.b, { color: fg, duration: .08, ease: "none" }, t + .08); tl.set(w.o, { textShadow: "none" }, t + .1);
    } else if (kind === "line") { const k = add(`left:0;right:0;bottom:-.02em;height:.085em;background:${onKey};border-radius:1em`); w.o.classList.remove("mask"); tl.to(k, { scaleX: 1, duration: .3, ease: ease.move }, t); }
    else if (kind === "marker") { const k = add(`left:-.08em;right:-.08em;bottom:.06em;height:.42em;background:${C.accent}`); w.o.classList.remove("mask"); tl.to(k, { scaleX: 1, duration: .24, ease: ease.move }, t); }
    else tl.to(w.b, { color: onKey, duration: .1, ease: "none" }, t);
  }

  const go = () => { (P.chunks || []).filter((c) => !covered(c)).forEach(phrase); if (tl.duration() < D) tl.set({}, {}, D); window.__timelines = window.__timelines || {}; window.__timelines.main = tl; tl.seek(0, false); };
  const hf = window.__hf = window.__hf || {}; hf.buildReady = hf.buildReady || {};
  hf.buildReady.subs = Promise.all([document.fonts.ready, ...[...document.fonts].map((f) => f.load().catch(() => {}))]).then(go);
})();
