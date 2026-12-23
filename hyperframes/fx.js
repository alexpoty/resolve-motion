// Effects for any graphic: P.fx = [{ kind, at, dur, strength, target, ... }]. Works on top of the finished timeline,
// so the same list can be added to a scene, a template or subtitles, changed and taken away again.
// Each effect rests at zero before and after its moment, and every frame can be drawn on its own.
window.MotionFX = function (ctx) {
  const { P, stage, tl, W, H, D, s, accent } = ctx, full = !!ctx.full, NS = "http://www.w3.org/2000/svg";
  const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v)), TAU = Math.PI * 2;
  const rng = (seed) => () => { seed |= 0; seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
  const smooth = (x) => { x = clamp(x); return x * x * (3 - 2 * x); };
  const bump = (x) => x <= 0 || x >= 1 ? 0 : Math.sin(Math.PI * x) ** 2;                         // in and out
  const hit = (x, rise = .12) => x <= 0 || x >= 1 ? 0 : smooth(x / rise) * (1 - smooth((x - rise) / (1 - rise)));  // fast in, slow out
  const rgba = (c, a) => { const n = parseInt(String(c).replace("#", "").slice(0, 6), 16) || 0; return `rgba(${n >> 16 & 255},${n >> 8 & 255},${n & 255},${a})`; };

  // progress of one effect as a function of its own time; called for every frame the renderer asks for
  function run(e, dur, paint) { const c = { t: 0 }, at = clamp(e.at ?? 0, 0, Math.max(0, D - .05)), d = Math.min(e.dur ?? dur, D - at); paint(0, d); tl.fromTo(c, { t: 0 }, { t: 1, duration: d, ease: "none", immediateRender: false, onUpdate: () => paint(c.t, d) }, at); return at; }
  const targets = (e) => { if (!e.target) return [stage]; const n = [...stage.querySelectorAll(e.target)]; if (!n.length) throw new Error(`effect ${e.kind}: nothing matches ${e.target}`); return n; };
  const sheet = (css, tag = "div") => { const n = document.createElement(tag); n.className = "abs"; n.style.cssText = "inset:0;pointer-events:none;" + css; n.dataset.motionBlur = "off"; stage.appendChild(n); return n; };

  // several effects may filter one element at the same moment: each owns a slot, the element gets them all
  const slots = new Map();
  function slot(node) {
    if (!slots.has(node)) slots.set(node, []);
    const all = slots.get(node), i = all.push("") - 1, host = node === stage ? stage : wrap(node);
    return (v) => { all[i] = v; host.style.filter = all.filter(Boolean).join(" "); };
  }
  // the scene itself may animate the filter of its element, so an effect sits on a wrapper around it
  const wraps = new Map();
  function wrap(node) { if (!wraps.has(node)) { const w = document.createElement("div"); w.style.cssText = "position:absolute;inset:0"; if (getComputedStyle(node).position !== "absolute" || node.ownerSVGElement) { wraps.set(node, node); return node; } node.replaceWith(w); w.appendChild(node); wraps.set(node, w); } return wraps.get(node); }
  let fid = 0;
  function filter(body) { const id = "fx" + (++fid), svg = document.createElementNS(NS, "svg"); svg.setAttribute("width", 0); svg.setAttribute("height", 0); svg.style.position = "absolute"; svg.innerHTML = `<filter id="${id}" x="-15%" y="-15%" width="130%" height="130%" color-interpolation-filters="sRGB">${body}</filter>`; document.body.appendChild(svg); return { url: `url(#${id})`, q: (n) => svg.querySelector(n) }; }
  const RGB = (src) => `<feOffset class="r" in="${src}" result="ro"/><feOffset class="b" in="${src}" result="bo"/>
    <feColorMatrix in="ro" values="1 0 0 0 0 0 0 0 0 0 0 0 0 0 0 1 0 0 0 0" result="x0"/><feColorMatrix in="ro" values="1 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 1 0" result="R"/>
    <feColorMatrix in="${src}" values="0 0 0 0 0 0 1 0 0 0 0 0 0 0 0 0 0 0 1 0" result="G"/><feColorMatrix in="bo" values="0 0 0 0 0 0 0 0 0 0 0 0 1 0 0 0 0 0 1 0" result="B"/>
    <feBlend in="R" in2="G" mode="screen" result="RG"/><feBlend in="RG" in2="B" mode="screen" result="mix"/>${full ? `<feComposite in="mix" in2="ro" operator="in" result="m1"/><feComposite in="m1" in2="bo" operator="in" result="m2"/><feMerge><feMergeNode in="SourceGraphic"/><feMergeNode in="m2"/></feMerge>` : ""}`;  // at the frame's edge the picture itself, not a missing channel

  // camera moves use translate / rotate / scale, which do not touch the transforms the scene animates
  const cam = [];
  function camera() { let x = 0, y = 0, r = 0, z = 1; cam.forEach((c) => { x += c.x; y += c.y; r += c.r; z *= c.z; }); stage.style.translate = `${x.toFixed(2)}px ${y.toFixed(2)}px`; stage.style.rotate = `${r.toFixed(3)}deg`; stage.style.scale = z.toFixed(5); }

  const KIND = {
    // ---- camera
    shake(e, k) { const c = { x: 0, y: 0, r: 0, z: 1 }, f = rng(e.seed ?? 11), ph = [f(), f(), f()].map((v) => v * TAU), fr = e.speed ?? 11; cam.push(c);
      run(e, .5, (p, d) => { const a = p <= 0 || p >= 1 ? 0 : (1 - p) ** 2 * smooth(p * 14) * k, t = p * d * TAU; c.x = a * 26 * s * (Math.sin(t * fr + ph[0]) + .5 * Math.sin(t * fr * 1.73 + ph[1])) / 1.5; c.y = a * 32 * s * (Math.sin(t * fr * 1.13 + ph[2]) + .5 * Math.sin(t * fr * 2.1 + ph[0])) / 1.5; c.r = a * .9 * Math.sin(t * fr * .7 + ph[1]); c.z = full ? 1 + a * .06 : 1; camera(); }); },
    punch(e, k) { const c = { x: 0, y: 0, r: 0, z: 1 }; cam.push(c); run(e, .7, (p) => { c.z = 1 + .09 * k * hit(p, .22); camera(); }); },
    // ---- lens
    rgb(e, k) { const F = filter(RGB("SourceGraphic")), r = F.q(".r"), b = F.q(".b"), a = (e.angle ?? 0) * Math.PI / 180, set = targets(e).map(slot);
      run(e, .4, (p) => { const v = 13 * s * k * (e.hold ? 1 : hit(p, .16)), on = p > 0 && p < 1 && v > .3; r.setAttribute("dx", -v * Math.cos(a)); r.setAttribute("dy", -v * Math.sin(a)); b.setAttribute("dx", v * Math.cos(a)); b.setAttribute("dy", v * Math.sin(a)); set.forEach((f) => f(on ? F.url : "")); }); },
    glitch(e, k) { const F = filter(`<feTurbulence type="fractalNoise" baseFrequency="0.0001 0.006" numOctaves="1" seed="1" result="n"/><feComponentTransfer in="n" result="st"><feFuncR type="discrete" tableValues=".5 .5 .5 .2 .5 .5 .85 .5 .36 .5"/><feFuncG type="linear" slope="0" intercept=".5"/><feFuncA type="linear" slope="0" intercept="1"/></feComponentTransfer>
      <feDisplacementMap in="SourceGraphic" in2="st" xChannelSelector="R" yChannelSelector="G" result="d"/>${RGB("d")}`), set = targets(e).map(slot), T = F.q("feTurbulence"), M = F.q("feDisplacementMap"), r = F.q(".r"), b = F.q(".b");
      run(e, .45, (p, d) => { const st = Math.floor(p * d * 15), f = rng(st * 97 + (e.seed ?? 5)), quiet = f() < .22, v = p > 0 && p < 1 && !quiet ? k * (.4 + .6 * bump(p)) * (.5 + f()) : 0; T.setAttribute("seed", 1 + st * 7); T.setAttribute("baseFrequency", `0.0001 ${(.0025 + f() * .007).toFixed(4)}`); M.setAttribute("scale", 190 * s * v); r.setAttribute("dx", -9 * s * v); b.setAttribute("dx", 9 * s * v); set.forEach((g) => g(v ? F.url : "")); }); },
    // to: "sharp" (default) | "blur" | "both" = out of focus and back
    focus(e, k) { const set = targets(e).map(slot); run(e, e.to === "both" ? 1.1 : .7, (p) => { const v = (e.to === "both" ? bump(p) : e.to === "blur" ? smooth(p) : 1 - smooth(p)) * 26 * s * k; set.forEach((f) => f(v > .4 ? `blur(${v.toFixed(2)}px)` : "")); }); },
    wave(e, k) { const F = filter(`<feTurbulence type="fractalNoise" baseFrequency="${.0022 / s} ${.0036 / s}" numOctaves="1" seed="${e.seed ?? 4}" result="t"/><feComponentTransfer in="t" result="n"><feFuncA type="linear" slope="0" intercept="1"/></feComponentTransfer><feDisplacementMap in="SourceGraphic" in2="n" xChannelSelector="R" yChannelSelector="G"/>`), set = targets(e).map(slot), M = F.q("feDisplacementMap");
      run(e, .9, (p) => { const v = p > 0 && p < 1 ? (full ? bump(p) : 1 - smooth(p)) : 0; M.setAttribute("scale", 320 * s * k * v); set.forEach((f) => f(v > .004 ? F.url : "")); }); },
    bw(e, k) { const set = targets(e).map(slot); run(e, 1.2, (p) => { const v = smooth(p * 5) * smooth((1 - p) * 5) * Math.min(1, k); set.forEach((f) => f(v > .01 ? `grayscale(${v.toFixed(3)}) contrast(${(1 + .18 * v).toFixed(3)})` : "")); }); },
    // ---- light
    glow(e, k) { const c = e.color || accent, set = targets(e).map(slot); run(e, .9, (p) => { const v = e.hold ? smooth(p * 5) * smooth((1 - p) * 5) : hit(p, .25); set.forEach((f) => f(v > .01 ? `drop-shadow(0 0 ${10 * s * v}px ${rgba(c, Math.min(1, .75 * v * k))}) drop-shadow(0 0 ${38 * s * v}px ${rgba(c, Math.min(1, .6 * v * k))})` : "")); }); },
    // a soft bar of light, seen only on the element itself; white things need a color to show it
    shine(e, k) { targets(e).forEach((n) => { if (n === stage) throw new Error("shine needs a target: the headline or the object that shines");
        const F = filter(`<feFlood flood-color="${e.color || "#ffffff"}" flood-opacity="${Math.min(1, .95 * k)}" x="0" y="-50%" width="10" height="200%" result="f"/><feGaussianBlur in="f" stdDeviation="${20 * s} 0" x="-15%" y="-15%" width="130%" height="130%" result="g"/><feComposite in="g" in2="SourceAlpha" operator="in" result="h"/><feMerge><feMergeNode in="SourceGraphic"/><feMergeNode in="h"/></feMerge>`), set = slot(n), bar = F.q("feFlood");
        const b = n.getBoundingClientRect(), o = wrap(n).getBoundingClientRect(), w = Math.max(60 * s, b.width * .14), x0 = b.left - o.left - w - 60 * s, x1 = b.right - o.left + 60 * s; bar.setAttribute("width", w);
        run(e, .8, (p) => { bar.setAttribute("x", x0 + (x1 - x0) * smooth(p)); set(p > 0 && p < 1 ? F.url : ""); }); }); },
    // on footage the bright parts bloom first, a graphic gets a white sheet
    flash(e, k) {
      if (full && !e.color) { const F = filter(`<feGaussianBlur in="SourceGraphic" stdDeviation="${34 * s}" result="g"/><feColorMatrix in="g" result="l" values="1 0 0 0 0 0 1 0 0 0 0 0 1 0 0 0 0 0 1 0"/><feBlend in="l" in2="SourceGraphic" mode="screen" result="b"/><feComponentTransfer in="b"><feFuncR type="linear"/><feFuncG type="linear"/><feFuncB type="linear"/></feComponentTransfer>`), M = F.q("feColorMatrix"), f3 = ["feFuncR", "feFuncG", "feFuncB"].map(F.q), set = targets(e).map(slot);
        return run(e, .35, (p) => { const v = hit(p, .14) * k, a = (Math.min(1, v * .95)).toFixed(3), w = Math.min(.7, v * .42); M.setAttribute("values", `${a} 0 0 0 0 0 ${a} 0 0 0 0 0 ${a} 0 0 0 0 0 1 0`); f3.forEach((n) => { n.setAttribute("slope", (1 - w).toFixed(3)); n.setAttribute("intercept", w.toFixed(3)); }); set.forEach((f) => f(v > .01 ? F.url : "")); }); }
      const n = sheet(`background:${e.color || "#fff"};opacity:0`); run(e, .35, (p) => { n.style.opacity = (.85 * k * hit(p, .14)).toFixed(4); }); },
    leak(e, k) { const n = sheet(`opacity:0;overflow:hidden;mix-blend-mode:${full ? "screen" : "normal"}`), warm = e.color ? [e.color, e.color, "#ffffff"] : ["#ff6a1a", "#ff9a3c", "#ffd9a0"], left = e.from !== "right", f = rng(e.seed ?? 3);
      const spots = warm.map((c, i) => { const b = document.createElement("div"), r = (1.3 - i * .3) * H * .62; b.style.cssText = `position:absolute;width:${r}px;height:${r * 1.5}px;border-radius:50%;filter:blur(${(190 - 34 * i) * s}px);background:${c};opacity:${full ? .95 - i * .12 : .5 - i * .1}`; n.appendChild(b); return { b, r, y: (.1 + f() * .5) * H, v: .5 + f() * .5 }; });
      run(e, 1.6, (p) => { n.style.opacity = (bump(p) * Math.min(1, k)).toFixed(4); spots.forEach((o, i) => { const x = -o.r * .75 + (p * o.v + i * .08) * W * 1.1; o.b.style.transform = `translate(${left ? x : W - x - o.r}px,${o.y - o.r * .5 + p * 90 * s * (i - 1)}px) rotate(${18 - 26 * p}deg)`; }); }); },
    // ---- matter
    burst(e, k) { const [x, y] = point(e), f = rng(e.seed ?? 9), n = Math.round(e.count ?? 56), g = canvas(), cols = [e.color || accent, "#ffffff", e.color || accent], L = [...Array(n)].map((_, i) => ({ a: f() * TAU, v: (300 + 760 * f()) * s * k, r: (6 + 15 * f() ** 2) * s, c: cols[i % 3], life: .55 + .45 * f() }));
      run(e, .9, (p, d) => { g.clearRect(0, 0, W, H); if (p <= 0 || p >= 1) return; L.forEach((o) => { const u = p / o.life; if (u >= 1) return; const go = (t) => { const w = 1 - (1 - clamp(t)) ** 3; return [x + Math.cos(o.a) * o.v * w, y + Math.sin(o.a) * o.v * w + 190 * s * t * t]; }, [x1, y1] = go(u), [x0, y0] = go(u - .07 / d); g.globalAlpha = (1 - u) ** .8 * smooth(u * 12); g.strokeStyle = o.c; g.lineWidth = o.r * (1 - .6 * u); g.lineCap = "round"; g.beginPath(); g.moveTo(x0, y0); g.lineTo(x1, y1 + .01); g.stroke(); }); }); },
    ring(e, k) { const [x, y] = point(e), g = canvas(), c = e.color || accent; run(e, .8, (p) => { g.clearRect(0, 0, W, H); if (p <= 0 || p >= 1) return; [0, .16].forEach((o, i) => { const u = clamp((p - o) / (1 - o)); if (!u) return; const r = (1 - (1 - u) ** 3) * 520 * s * k; g.globalAlpha = (1 - u) * (i ? .45 : .9); g.strokeStyle = c; g.lineWidth = (1 - u) * 34 * s + 1; g.beginPath(); g.arc(x, y, r, 0, TAU); g.stroke(); }); }); },
    dust(e, k) { const f = rng(e.seed ?? 21), g = canvas(), n = Math.round((e.count ?? 46) * Math.min(1.6, k)), L = [...Array(n)].map(() => ({ x: f() * W, y: f() * H, z: .25 + f() ** 2, vx: (f() - .4) * 46 * s, vy: -(10 + 34 * f()) * s, ph: f() * TAU })), c = e.color || "#fff6e2";
      run({ at: 0, dur: D, ...e }, D, (p, d) => { g.clearRect(0, 0, W, H); const t = p * d, on = smooth(t / .8) * smooth((d - t) / .8), m = 60 * s, wx = W + 2 * m, wy = H + 2 * m; L.forEach((o) => { const x = ((o.x + o.vx * o.z * t + 16 * s * Math.sin(t * .8 + o.ph)) % wx + wx) % wx - m, y = ((o.y + o.vy * o.z * t) % wy + wy) % wy - m, r = (3 + 22 * o.z ** 3) * s, a = on * (.65 - .42 * o.z) * (.7 + .3 * Math.sin(t * 1.3 + o.ph)), q = g.createRadialGradient(x, y, 0, x, y, r); q.addColorStop(0, rgba(c, a)); q.addColorStop(.55, rgba(c, a * .6)); q.addColorStop(1, rgba(c, 0)); g.fillStyle = q; g.fillRect(x - r, y - r, 2 * r, 2 * r); }); }); },
    lines(e, k) { const [x, y] = point(e), g = canvas(), n = 64, R = Math.hypot(W, H) * .62, c = e.color || "#ffffff"; run(e, .5, (p, d) => { g.clearRect(0, 0, W, H); const v = bump(p) * Math.min(1, k); if (!v) return; const f = rng(Math.floor(p * d * 15) * 31 + 7); g.fillStyle = c; for (let i = 0; i < n; i++) { const a = (i + f()) / n * TAU, w = (.008 + .026 * f()) * v, r = R * (.5 + .34 * f() - .12 * v); g.globalAlpha = (.35 + .5 * f()) * v; g.beginPath(); g.moveTo(x + Math.cos(a) * r, y + Math.sin(a) * r); g.lineTo(x + Math.cos(a - w) * R * 2.2, y + Math.sin(a - w) * R * 2.2); g.lineTo(x + Math.cos(a + w) * R * 2.2, y + Math.sin(a + w) * R * 2.2); g.fill(); } }); },
    // ---- film: whole length unless told otherwise
    grain(e, k) { const z = 256, g0 = document.createElement("canvas"); g0.width = g0.height = z; const c = g0.getContext("2d"), im = c.createImageData(z, z), f = rng(77); for (let i = 0; i < im.data.length; i += 4) { const v = f() + f() - 1; im.data[i] = im.data[i + 1] = im.data[i + 2] = v > 0 ? 255 : 0; im.data[i + 3] = Math.abs(v) * 62 * k; } c.putImageData(im, 0, 0);
      const n = sheet(`inset:-${z}px;background-image:url(${g0.toDataURL()});background-size:${z * 1.4 * s}px`); n.style.opacity = 0; run({ at: 0, dur: D, ...e }, D, (p, d) => { const t = p * d, r = rng(Math.floor(t * 24) * 13 + 1); n.style.opacity = (smooth(t / .4) * smooth((d - t) / .4)).toFixed(3); n.style.transform = `translate(${Math.round((r() - .5) * z)}px,${Math.round((r() - .5) * z)}px)`; }); },
    vignette(e, k) { const n = sheet(`background:radial-gradient(75% 62% at 50% 48%,transparent 42%,rgba(0,0,0,${.62 * Math.min(1.4, k)}));opacity:0`); run({ at: 0, dur: D, ...e }, D, (p, d) => { n.style.opacity = (smooth(p * d / .7) * smooth((1 - p) * d / .7)).toFixed(3); }); },
    bars(e, k) { const h = Math.min(.2, .1 * k) * H, a = sheet(`bottom:auto;height:${h}px;background:#000`), b = sheet(`top:auto;height:${h}px;background:#000`); run({ at: 0, dur: D, ...e }, D, (p, d) => { const v = smooth(p * d / .7) * smooth((1 - p) * d / .7); a.style.transform = `translateY(${-(1 - v) * h - 1}px)`; b.style.transform = `translateY(${(1 - v) * h + 1}px)`; }); },
  };
  // where matter flies from: x / y (0..1, y from the top) or the middle of the target
  function point(e) { if (e.target) { const n = stage.querySelector(e.target); if (!n) throw new Error(`effect ${e.kind}: nothing matches ${e.target}`); const b = n.getBoundingClientRect(), o = stage.getBoundingClientRect(), z = o.width / W || 1; return [(b.left + b.width / 2 - o.left) / z, (b.top + b.height / 2 - o.top) / z]; } return [(e.x ?? .5) * W, (e.y ?? .5) * H]; }
  function canvas() { const n = sheet("width:100%;height:100%", "canvas"); n.width = W; n.height = H; return n.getContext("2d"); }

  return { kinds: Object.keys(KIND), apply: (list) => (list || []).forEach((e) => { if (!KIND[e.kind]) throw new Error(`no effect called ${e.kind}`); KIND[e.kind](e, clamp(e.strength ?? 1, 0, 2)); }) };
};
