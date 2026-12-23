// Resolve Motion: the motion toolkit used by custom scenes, real-frame transitions and subtitle styles.
// Everything is driven by one paused GSAP timeline, so any frame can be drawn on its own.
window.Motion = function (P, K) {
  const W = P.width, H = P.height, D = P.duration, s = Math.min(W, H) / 1080;
  const stage = document.getElementById("stage");
  const plugins = [window.CustomEase, window.DrawSVGPlugin, window.MorphSVGPlugin].filter(Boolean);
  if (plugins.length) gsap.registerPlugin(...plugins);
  const tl = gsap.timeline({ paused: true });
  const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));

  const flags = {};

  // seeded: the same frame always looks the same
  let seed = 0x9e3779b9;
  const rand = (a = 0, b = 1) => { seed |= 0; seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return a + ((t ^ t >>> 14) >>> 0) / 4294967296 * (b - a); };
  Math.random = () => rand();

  // ---------------------------------------------------------------- color
  const rgb = (c) => { let h = String(c).replace("#", ""); if (h.length === 3) h = h.replace(/./g, "$&$&"); const n = parseInt(h.slice(0, 6), 16) || 0; return [n >> 16 & 255, n >> 8 & 255, n & 255]; };
  const hex = (a) => "#" + a.map((v) => Math.round(clamp(v, 0, 255)).toString(16).padStart(2, "0")).join("");
  const mix = (a, b, t) => { const x = rgb(a), y = rgb(b); return hex(x.map((v, i) => v + (y[i] - v) * t)); };
  const alpha = (c, a) => `rgba(${rgb(c).join(",")},${a})`;
  const lum = (c) => { const v = rgb(c).map((x) => { x /= 255; return x <= .03928 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4; }); return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]; };
  const bright = (c) => { const v = rgb(c); return (.299 * v[0] + .587 * v[1] + .114 * v[2]) / 255; };
  const contrast = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + .05) / (Math.min(x, y) + .05); };
  // move a color toward black/white until it is dark/bright enough to sit under text
  const toBright = (c, max) => { let t = 0, o = c; while (bright(o) > max && t < 1) { t += .04; o = mix(c, "#000000", t); } return o; };
  const toLight = (c, min) => { let t = 0, o = c; while (bright(o) < min && t < 1) { t += .04; o = mix(c, "#ffffff", t); } return o; };

  const T = (P.look === "reel" && P.reel && P.reel.theme) || {};
  const C = { accent: T.accent || K.colors.accent, surface: K.colors.surface, light: K.colors.text || "#ffffff", dark: K.colors.text_dark || "#111114",
    ground: K.colors.background || "#ffffff", palette: K.colors.palette || [] };
  C.onAccent = contrast(C.accent, "#ffffff") >= contrast(C.accent, "#111114") ? "#ffffff" : "#111114";
  // accent as text: strong enough on a dark or a light ground
  C.accentOn = (ground) => { let c = C.accent, t = 0; const to = lum(ground) > .4 ? "#000000" : "#ffffff"; while (contrast(c, ground) < 3.2 && t < .9) { t += .06; c = mix(C.accent, to, t); } return c; };
  const F = { text: `'${T.textFont || K.fonts.sans.family}','Inter',system-ui,sans-serif`, display: `'${T.accentFont || (K.fonts.display || K.fonts.sans).family}','${K.fonts.sans.family}',sans-serif` };
  const r = document.documentElement.style;
  Object.entries({ "--accent": C.accent, "--on-accent": C.onAccent, "--surface": C.surface, "--light": C.light, "--dark": C.dark, "--ground": C.ground, "--font": F.text, "--display": F.display, "--u": `${s}px` }).forEach(([k, v]) => r.setProperty(k, v));

  // ---------------------------------------------------------------- easing by role
  const CE = window.CustomEase;
  const ease = {
    // nothing starts at full speed: every curve leaves from rest, then lands slowly
    arrive: CE ? CE.create("rmArrive", "M0,0 C0.2,0 0.08,1 1,1") : "power3.inOut",
    settle: CE ? CE.create("rmSettle", "M0,0 C0.16,0 0.22,1.02 0.55,1.012 0.72,1.006 0.84,1 1,1") : "power3.inOut", // a breath of weight, no bounce
    soft: CE ? CE.create("rmSoft", "M0,0 C0.25,0.1 0.2,1 1,1") : "power2.out", move: "sine.inOut", swing: CE ? CE.create("rmSwing", "M0,0 C0.45,0 0.15,1 1,1") : "power3.inOut",
    leave: CE ? CE.create("rmLeave", "M0,0 C0.45,0 0.65,0.85 1,1") : "power2.inOut", linear: "none",
  };

  // ---------------------------------------------------------------- blur that follows speed
  let fid = 0;
  function smear(node, axis) {
    const id = "sm" + (++fid);
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("width", 0); svg.setAttribute("height", 0); svg.style.position = "absolute";
    svg.innerHTML = `<filter id="${id}" x="-40%" y="-40%" width="180%" height="180%"><feGaussianBlur stdDeviation="0 0"/></filter>`;
    document.body.appendChild(svg);
    const g = svg.querySelector("feGaussianBlur");
    return (v) => { const b = Math.min(v, 40 * s); if (b < .6) { node.style.filter = ""; return; } g.setAttribute("stdDeviation", axis === "x" ? `${b} 0` : axis === "y" ? `0 ${b}` : `${b * .6} ${b * .6}`); node.style.filter = `url(#${id})`; };
  }
  // travel with motion blur: M.travel(el, {x:[-400,0], y, scale, rotate}, at, dur, ease)
  // The renderer blurs every plain tween along its real path (see blur in hyperframes_render.py); the live player
  // has no shutter, so there the blur is an estimate from the speed.
  function travel(node, v, at = 0, dur = .8, e = "arrive", o = {}) {
    node = q(node); const keys = Object.keys(v), side = (i) => Object.fromEntries(keys.map((n) => [n, v[n][i]]));
    if (o.blur === 0) node.dataset.motionBlur = "off";
    tl.fromTo(node, side(0), { ...side(1), duration: dur, ease: ease[e] || e }, at);
    if (P.lite && o.blur !== 0 && P.blur !== 0) {
      const fn = gsap.parseEase(ease[e] || e), dx = v.x ? Math.abs(v.x[1] - v.x[0]) : 0, dy = v.y ? Math.abs(v.y[1] - v.y[0]) : 0, ds = v.scale ? Math.abs(v.scale[1] - v.scale[0]) * 300 * s : 0;
      const set = smear(node, ds > Math.max(dx, dy) ? "both" : dx >= dy ? "x" : "y"), reach = Math.max(dx, dy, ds), h = .5 / (60 * dur), c = { p: 0 };
      tl.fromTo(c, { p: 0 }, { p: 1, duration: dur, ease: "none", immediateRender: false, onUpdate: () => set(Math.abs(fn(clamp(c.p + h)) - fn(clamp(c.p - h))) * reach * .32 * (o.blur || 1)) }, at);
    }
    if (o.fade) tl.fromTo(node, { opacity: 0 }, { opacity: 1, duration: Math.min(.3, dur * .5), ease: "sine.out" }, at);
    return at + dur;
  }

  // ---------------------------------------------------------------- text
  const q = (n) => typeof n === "string" ? stage.querySelector(n) : n;
  const joined = /[\u0590-\u08FF\u0900-\u0DFF]/;  // scripts whose letters must stay in one piece
  function split(node, by = "words", masked = false) {
    node = q(node); const parts = [];
    const wrap = (text, style) => { const i = document.createElement("span"); i.style.cssText = "display:inline-block;will-change:transform;" + (style || ""); i.textContent = text; parts.push(i);
      if (!masked) return i; const m = document.createElement("span"); m.style.cssText = "display:inline-block;overflow:hidden;vertical-align:top;padding:.12em .06em .2em;margin:-.12em -.06em -.2em"; m.appendChild(i); return m; };
    const walk = (n) => [...n.childNodes].forEach((c) => {
      if (c.nodeType === 1) return walk(c);
      if (c.nodeType !== 3 || !c.textContent.trim()) return;
      const f = document.createDocumentFragment();
      c.textContent.split(/(\s+)/).forEach((w) => {
        if (!w) return; if (/^\s+$/.test(w)) return f.appendChild(document.createTextNode(" "));
        if (by === "chars" && !joined.test(w)) { const b = document.createElement("span"); b.style.cssText = "display:inline-block;white-space:nowrap"; [...w].forEach((ch) => b.appendChild(wrap(ch))); f.appendChild(b); } else f.appendChild(wrap(w));
      });
      c.replaceWith(f);
    });
    walk(node); return parts;
  }
  // text entrances. Returns the moment the text has landed; after that it stays still.
  function reveal(node, how = "mask", at = 0, o = {}) {
    node = q(node);
    if (node.ownerSVGElement) { tl.fromTo(node, { opacity: 0, filter: `blur(${9 * s}px)` }, { opacity: 1, filter: "blur(0px)", duration: .55, ease: "sine.out" }, at); return at + .55; } // svg text can't hold spans
    const each = o.each, end = (n, st, d) => at + st * Math.max(0, n - 1) + d;
    if (how === "blur") { const w = split(node), st = each ?? .07; tl.fromTo(w, { opacity: 0, y: 14 * s, filter: `blur(${9 * s}px)` }, { opacity: 1, y: 0, filter: "blur(0px)", duration: .55, ease: ease.soft, stagger: st }, at); return end(w.length, st, .55); }
    if (how === "ink") { const w = split(node), st = each ?? .085; tl.fromTo(w, { opacity: .16 }, { opacity: 1, duration: .32, ease: "sine.inOut", stagger: st }, at); return end(w.length, st, .32); }
    if (how === "chars") { const w = split(node, "chars"), st = each ?? Math.min(.045, .6 / w.length); tl.fromTo(w, { opacity: 0, yPercent: 24, filter: `blur(${5 * s}px)` }, { opacity: 1, yPercent: 0, filter: "blur(0px)", duration: .55, ease: ease.soft, stagger: st }, at); return end(w.length, st, .55); }
    if (how === "wipe") { const d = o.dur ?? .8; tl.fromTo(node, { clipPath: "inset(-20% 106% -25% -5%)" }, { clipPath: "inset(-20% -5% -25% -5%)", duration: d, ease: ease.swing }, at); return at + d; }
    if (how === "track") { const d = o.dur ?? 1.1; tl.fromTo(node, { letterSpacing: ".32em", opacity: 0, filter: `blur(${7 * s}px)` }, { letterSpacing: o.tracking ?? getComputedStyle(node).letterSpacing, opacity: 1, filter: "blur(0px)", duration: d, ease: ease.arrive }, at); return at + d; }
    if (how === "whip") { const d = o.dur ?? .7, from = o.from === "right" ? 1 : -1; return travel(node, { x: [from * W * .7, 0] }, at, d, "arrive", { fade: true }); }
    if (how === "drop") { const w = split(node), st = each ?? .06; w.forEach((x, i) => { tl.fromTo(x, { scale: 1.35, opacity: 0, filter: `blur(${12 * s}px)` }, { scale: 1, opacity: 1, filter: "blur(0px)", duration: .5, ease: ease.soft }, at + i * st); }); return end(w.length, st, .5); }
    if (how === "tilt") { const w = split(node, "words", true), st = each ?? .07; tl.fromTo(w, { yPercent: 138, rotate: 7, transformOrigin: "0% 100%" }, { yPercent: 0, rotate: 0, duration: .9, ease: ease.arrive, stagger: st }, at); return end(w.length, st, .9); }
    const w = split(node, "words", true), st = each ?? .075; tl.fromTo(w, { yPercent: 138 }, { yPercent: 0, duration: .9, ease: ease.arrive, stagger: st }, at); return end(w.length, st, .9);
  }
  // exits are seen too: a bit shorter than entrances, never a blink, finished by the last frame
  function leave(node, how = "blur", at, o = {}) {
    node = q(node); const d = o.dur ?? .45; at = Math.max(0, Math.min(at ?? D, D - d - .03)); flags.left = true;
    if (how === "wipe") tl.fromTo(node, { clipPath: "inset(-20% -5% -25% -5%)" }, { clipPath: "inset(-20% -5% -25% 106%)", duration: d, ease: ease.leave, immediateRender: false }, at);
    else if (how === "whip") travelOut(node, (o.to === "left" ? -1 : 1) * W * .9, at, d);
    else if (how === "cut") tl.set(node, { autoAlpha: 0 }, at);
    else if (how === "shrink") tl.to(node, { scale: .86, opacity: 0, duration: d, ease: ease.leave }, at);
    else if (how === "up") tl.to(node, { y: `-=${60 * s}`, opacity: 0, duration: d, ease: ease.leave }, at);
    else tl.to(node, { opacity: 0, y: `-=${18 * s}`, filter: `blur(${10 * s}px)`, duration: d, ease: "sine.inOut" }, at);
    return at + d;
  }
  function travelOut(node, dist, at, d) { tl.to(node, { x: dist, duration: d, ease: "power3.in" }, at); }

  // number that counts with digits that don't jump around
  function count(node, from, to, at = 0, dur = 1.1, fmt) {
    node = q(node); const dec = (String(to).split(".")[1] || "").length, f = fmt || ((v) => v.toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec }));
    node.style.fontVariantNumeric = "tabular-nums"; const c = { v: from }; node.textContent = f(from);
    tl.fromTo(c, { v: from }, { v: to, duration: dur, ease: "power3.out", immediateRender: false, onUpdate: () => { node.textContent = f(+c.v.toFixed(dec)); } }, at); return at + dur;
  }
  // stroke that draws itself (any svg shape)
  function draw(path, at = 0, dur = .8, e = "move") {
    path = q(path); const L = path.getTotalLength(); path.style.strokeDasharray = `${L} ${L + 1}`;
    tl.fromTo(path, { strokeDashoffset: L }, { strokeDashoffset: 0, duration: dur, ease: ease[e] || e }, at); return at + dur;
  }

  // ---------------------------------------------------------------- grounds (full-frame backgrounds)
  const svgUrl = (x) => `url("data:image/svg+xml,${encodeURIComponent(x)}")`;
  const grain = (o = .1) => `${svgUrl(`<svg xmlns='http://www.w3.org/2000/svg' width='320' height='320'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.8' numOctaves='2' seed='7' stitchTiles='stitch'/><feColorMatrix values='0 0 0 0 .5  0 0 0 0 .5  0 0 0 0 .5  0 0 0 1.6 -.4'/></filter><rect width='320' height='320' filter='url(#n)' opacity='${o}'/></svg>`)}`;
  // M.ground({tone:"dark"|"light", kind:"light"|"paper"|"blueprint"|"contour"|"plane"|"dots", color, enter:"cut"|"wipe"|"iris", at})
  function ground(o = {}) {
    const dark = (o.tone || "dark") === "dark", src = o.color || (dark ? (bright(C.surface) < .45 ? C.surface : C.accent) : C.ground);
    const base = dark ? toBright(src, .13) : toLight(src, .9), ink = dark ? "#ffffff" : "#111114", acc = C.accent;
    const g = document.createElement("div"); g.className = "abs ground"; g.style.cssText = `inset:0;background:${base};overflow:hidden`;
    const layer = (css) => { const n = document.createElement("div"); n.style.cssText = "position:absolute;inset:-12%;" + css; g.appendChild(n); return n; };
    const drift = (n, x, y) => tl.fromTo(n, { x: 0, y: 0 }, { x: x * s * D, y: y * s * D, duration: D, ease: "none" }, 0);
    const k = o.kind || "light", lift = dark ? mix(base, acc, .3) : mix(base, acc, .13);
    const lx = o.x ?? 72, ly = o.y ?? 18;
    if (k === "light") { drift(layer(`background:radial-gradient(60% 46% at ${lx}% ${ly}%,${lift},transparent 72%)`), -14, 8); layer(`background:radial-gradient(70% 50% at ${100 - lx}% 104%,${alpha(dark ? "#000000" : mix(base, "#000000", .12), dark ? .5 : .55)},transparent 70%)`); }
    else if (k === "plane") { const n = layer(`background:linear-gradient(${o.angle ?? 118}deg,transparent 49.9%,${dark ? mix(base, acc, .2) : mix(base, acc, .12)} 50%)`); drift(n, -10, 0); }
    else if (k === "blueprint") { const c = alpha(ink, dark ? .13 : .11), z = 72 * s; drift(layer(`background-image:linear-gradient(${c} ${1.5 * s}px,transparent 0),linear-gradient(90deg,${c} ${1.5 * s}px,transparent 0);background-size:${z}px ${z}px;-webkit-mask:radial-gradient(75% 60% at ${lx}% ${ly + 20}%,#000,transparent)`), -8, -8); layer(`background:radial-gradient(55% 42% at ${lx}% ${ly}%,${alpha(lift, .8)},transparent 72%)`); }
    else if (k === "dots") { const z = 40 * s; layer(`background-image:radial-gradient(${alpha(ink, .16)} ${2.2 * s}px,transparent ${2.8 * s}px);background-size:${z}px ${z}px;-webkit-mask:linear-gradient(${o.angle ?? 200}deg,#000 0%,transparent 62%)`); }
    else if (k === "contour") { let p = ""; for (let i = 0; i < 16; i++) { let d = ""; for (let a = 0; a <= 72; a++) { const t = a / 72 * Math.PI * 2, R = 70 + i * 52, w = 1 + .13 * Math.sin(t * 3 + i * .22) + .08 * Math.sin(t * 5 - i * .35); d += (a ? "L" : "M") + (lx * 10 + R * w * Math.cos(t)).toFixed(1) + " " + (ly * 17 + R * w * Math.sin(t)).toFixed(1); } p += `<path d="${d}Z"/>`; }
      const n = layer(""); n.innerHTML = `<svg viewBox="0 0 1000 ${1000 * H / W}" preserveAspectRatio="xMidYMid slice" style="width:100%;height:100%"><g fill="none" stroke="${mix(base, dark ? acc : ink, dark ? .34 : .2)}" stroke-width="1.6">${p}</g></svg>`; tl.fromTo(n, { rotate: 0 }, { rotate: 1.2 * D, duration: D, ease: "none" }, 0); }
    else if (k === "paper") { layer(`background:radial-gradient(90% 70% at 50% 40%,transparent 40%,${alpha(dark ? "#000000" : "#6b5f4c", dark ? .4 : .16)})`); }
    const gr = layer(`background-image:${grain(k === "paper" ? .2 : .09)};mix-blend-mode:${dark ? "soft-light" : "multiply"}`); gr.className = "grain";
    stage.prepend(g);
    const at = o.at ?? 0;
    if (o.enter) flags.enter = true; if (o.exit) flags.exit = true; flags.ground = true;
    if (o.enter === "wipe") { flags.enter = false; flags.enterAt = at; }  // the whole scene comes in behind one soft edge, see curtain()
    else if (o.enter === "iris") tl.fromTo(g, { clipPath: `circle(0% at ${lx}% ${ly}%)` }, { clipPath: `circle(150% at ${lx}% ${ly}%)`, duration: .9, ease: ease.swing }, at);
    if (o.exit === "wipe") flags.exit = false;
    else if (o.exit === "iris") tl.fromTo(stage, { clipPath: `circle(150% at ${lx}% ${ly}%)` }, { clipPath: `circle(0% at ${lx}% ${ly}%)`, duration: .65, ease: ease.swing, immediateRender: false }, D - .68);
    g.base = base; g.ink = dark ? "#ffffff" : "#141417"; g.accentText = C.accentOn(base);
    stage.style.color = g.ink; return g;
  }
  // a full scene comes and goes behind one soft edge that keeps moving in the same direction
  function curtain(dir, enter, exit) {
    const deg = { up: 0, down: 180, left: 270, right: 90 }[dir] ?? 0, soft = 22, c = { i: enter ? 0 : 1, o: 0 };
    const paint = () => {
      const m = [];
      if (c.i < 1) { const e = c.i * (100 + soft); m.push(`linear-gradient(${deg}deg,#000 ${e - soft}%,transparent ${e}%)`); }
      if (c.o > 0) { const e = c.o * (100 + soft); m.push(`linear-gradient(${deg}deg,transparent ${e - soft}%,#000 ${e}%)`); }
      stage.style.webkitMaskImage = m.join(",") || "none"; stage.style.webkitMaskComposite = "source-in";
    };
    if (enter) { tl.fromTo(c, { i: 0 }, { i: 1, duration: .85, ease: ease.swing, onUpdate: paint }, flags.enterAt || 0); paint(); }
    if (exit) tl.fromTo(c, { o: 0 }, { o: 1, duration: .75, ease: ease.swing, immediateRender: false, onUpdate: paint }, Math.max(.9, D - .8));
  }
  // called after the scene is built: what the scene itself did not take care of
  const asked = [];
  function finish() {
    if (P.effect) flags.left = true;  // nothing but effects: they come and go by themselves
    const all = [...asked, ...(P.fx || [])];
    if (all.length) window.MotionFX({ P, stage, tl, W, H, D, s, accent: C.accent, full: P.covers === "full" }).apply(all);
    if (P.covers === "full") {
      const dir = P.curtain || ["up", "left", "up", "right"][String(P.title || P.html || "").length % 4], room = D > 1.8;
      curtain(dir, flags.ground && !flags.enter, room && !flags.exit);
      // the camera never quite stops, so a finished layout does not freeze
      if (P.still !== true) tl.fromTo(stage, { scale: 1 }, { scale: 1 + Math.min(.045, .009 * D), transformOrigin: "50% 46%", duration: D, ease: "none" }, 0);
    } else if (!flags.left && D > 1) tl.to(stage, { opacity: 0, duration: .45, ease: "sine.inOut" }, D - .48);
  }

  // darken the footage a little where text sits (instead of a box)
  function scrim(side = "bottom", o = .55) { const n = document.createElement("div"); n.className = "abs scrim"; const a = { bottom: 0, top: 180, left: 90, right: 270 }[side] ?? 0; n.style.cssText = `inset:0;background:linear-gradient(${a}deg,rgba(0,0,0,${o}),rgba(0,0,0,${o * .5}) 24%,transparent 52%)`; stage.before(n);  // outside the stage: a shake or a glitch moves the graphic, not the shade under it
    tl.fromTo(n, { opacity: 0 }, { opacity: 1, duration: .6, ease: "sine.inOut" }, 0); tl.to(n, { opacity: 0, duration: .5, ease: "sine.inOut" }, D - .53); return n; }

  // ---------------------------------------------------------------- 3D
  // M.three((T) => { ...build with T.scene, T.camera; return (t) => {pose at second t} }, {fov, box:[x,y,w,h]})
  function three(build, o = {}) {
    if (!window.THREE) throw new Error("3D needs three:true on the scene");
    const X = window.THREE, [bx, by, bw, bh] = o.box || [0, 0, W, H], cv = document.createElement("canvas");
    cv.className = "abs"; cv.style.cssText = `left:${bx}px;top:${by}px;width:${bw}px;height:${bh}px`; (o.into ? q(o.into) : stage).appendChild(cv);
    const R = new X.WebGLRenderer({ canvas: cv, alpha: true, antialias: true, preserveDrawingBuffer: true }); R.setPixelRatio(1); R.setSize(bw, bh, false);
    R.toneMapping = X.ACESFilmicToneMapping; R.toneMappingExposure = o.exposure ?? 1.05; R.shadowMap.enabled = true; R.shadowMap.type = X.PCFSoftShadowMap;
    const scene = new X.Scene(), camera = new X.PerspectiveCamera(o.fov ?? 28, bw / bh, .1, 100); camera.position.set(0, .6, 9); camera.lookAt(0, 0, 0);
    const pm = new X.PMREMGenerator(R); scene.environment = pm.fromScene(new X.RoomEnvironment(), .04).texture; scene.environmentIntensity = o.env ?? .55;
    const key = new X.DirectionalLight("#fff1de", 2.4); key.position.set(4, 7, 5); key.castShadow = true; key.shadow.mapSize.set(1024, 1024); key.shadow.radius = 7; Object.assign(key.shadow.camera, { left: -6, right: 6, top: 6, bottom: -6 }); key.shadow.bias = -.0006;
    const rim = new X.DirectionalLight(mix(C.accent, "#ffffff", .4), 1.8); rim.position.set(-5, 3, -5); scene.add(key, rim);
    const api = { THREE: X, scene, camera, renderer: R, key, rim, color: (c) => new X.Color(c),
      mat: (c, m = {}) => new X.MeshPhysicalMaterial({ color: c, roughness: .48, metalness: 0, clearcoat: .25, clearcoatRoughness: .5, ...m }),
      box: (w, h, d, rad = .12, m) => { const n = new X.Mesh(new X.RoundedBoxGeometry(w, h, d, 6, rad), m || api.mat(C.accent)); n.castShadow = n.receiveShadow = true; return n; },
      floor: (y = -1.5, a = .32) => { const n = new X.Mesh(new X.PlaneGeometry(40, 40), new X.ShadowMaterial({ opacity: a })); n.rotation.x = -Math.PI / 2; n.position.y = y; n.receiveShadow = true; scene.add(n); return n; },
      picture: (src, w, h, rad = .1) => { const t = new X.TextureLoader().load(src, () => frame()); t.colorSpace = X.SRGBColorSpace; const g = new X.Group(), b = api.box(w, h, .08, Math.min(.04, rad), api.mat("#ffffff")); const p = new X.Mesh(new X.PlaneGeometry(w * .97, h * .97), new X.MeshBasicMaterial({ map: t, toneMapped: false })); p.position.z = .042; g.add(b, p); return g; },
      ramp: (t, a, b, e = "move") => gsap.parseEase(ease[e] || e)(clamp((t - a) / (b - a))) };
    const pose = build(api) || (() => {}), c = { t: 0 };
    // the camera glides around the object from the first frame to the last (o.orbit degrees, 0 = locked)
    const arc = (o.orbit ?? 9) * Math.PI / 180, Y = new X.Vector3(0, 1, 0), turn = new X.Quaternion();
    function shot(t) {
      pose(t); const p0 = camera.position.clone(), q0 = camera.quaternion.clone(), k = t / D;
      if (arc) { const a = arc * (k - .5); camera.position.applyAxisAngle(Y, a).multiplyScalar(1.03 - .06 * k); camera.quaternion.premultiply(turn.setFromAxisAngle(Y, a)); }
      return () => { camera.position.copy(p0); camera.quaternion.copy(q0); };
    }
    // real motion blur: a fast frame is the average of moments inside the shutter, a slow one is drawn once
    const shutter = P.lite || o.blur === 0 ? 0 : (P.blur ?? 1) * .75 / 30, most = o.samples ?? 12, pt = new X.Vector3();
    function marks(t) {
      const back = shot(t), out = []; scene.updateMatrixWorld(); camera.updateMatrixWorld();
      scene.traverseVisible((n) => { if (!n.isMesh || n.material.isShadowMaterial) return; const g = n.geometry; if (!g.boundingBox) g.computeBoundingBox(); const b = g.boundingBox;
        [b.min, b.max].forEach((v) => { pt.copy(v).applyMatrix4(n.matrixWorld).project(camera); out.push(n.id, pt.x * bw / 2, pt.y * bh / 2); }); });
      back(); return out;
    }
    function reach(t) { const a = marks(Math.max(0, t - shutter / 2)), b = marks(Math.min(D, t + shutter / 2)); let far = 0; if (a.length !== b.length) return 0; for (let i = 0; i < a.length; i += 3) if (a[i] === b[i]) far = Math.max(far, Math.hypot(a[i + 1] - b[i + 1], a[i + 2] - b[i + 2])); return Math.min(far, 2000); }
    let out = null, sum = null;
    if (shutter) {
      cv.removeAttribute("class"); out = document.createElement("canvas"); out.className = "abs"; out.width = bw; out.height = bh; out.style.cssText = cv.style.cssText; cv.replaceWith(out);
      sum = out.getContext("2d", { colorType: "float16", pixelFormat: "float16" });  // 16 bit, or the average shows bands
    }
    function frame() {
      const n = shutter ? clamp(Math.ceil(reach(c.t) / (3 * s)), 1, most) : 1;
      if (sum) { sum.globalCompositeOperation = "source-over"; sum.clearRect(0, 0, bw, bh); sum.globalCompositeOperation = "lighter"; sum.globalAlpha = 1 / n; }
      for (let i = 0; i < n; i++) { const back = shot(clamp(c.t + (n > 1 ? ((i + .5) / n - .5) * shutter : 0), 0, D)); R.render(scene, camera); back(); if (sum) sum.drawImage(cv, 0, 0); }
      api.samples = n;
    }
    frame(); tl.fromTo(c, { t: 0 }, { t: D, duration: D, ease: "none", onUpdate: frame }, 0); api.canvas = out || cv; return api;
  }

  const fit = (node, maxW, max = 400, min = 24) => { node = q(node); let z = max * s; node.style.whiteSpace = "nowrap"; node.style.fontSize = z + "px"; const w = node.scrollWidth; if (w > maxW) node.style.fontSize = Math.max(min * s, z * maxW / w) + "px"; return parseFloat(node.style.fontSize); };
  return { P, K, W, H, D, s, stage, tl, ease, C, F, rand, clamp, mix, alpha, bright, contrast, split, reveal, leave, travel, count, draw, ground, scrim, three, fit, grain, q, finish, fx: (kind, o = {}) => { asked.push({ ...o, kind }); }, exit: (how) => { flags.exit = how === "cut"; } };
};
