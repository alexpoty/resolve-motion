// Transition made of the video's own frames on both sides of a cut. P.a / P.b: frame files before / after it.
// Every frame is the average of many positions inside the shutter, so the motion blur is real.
(function () {
  const M = Motion(window.P, window.K), { P, W, H, D, stage, tl, C, clamp } = M;
  const cv = document.createElement("canvas"); cv.width = W; cv.height = H; cv.style.cssText = "position:absolute;inset:0;width:100%;height:100%"; stage.appendChild(cv);
  const real = cv.getContext("2d", { alpha: false }); let g = real;
  const load = (src) => { const i = new Image(); i.src = src; return i; };
  const A = P.a.map(load), B = P.b.map(load), dir = P.direction || "left", st = P.style || "whip";
  const fA = P.focusA || [.5, .5], fB = P.focusB || [.5, .5], N = { whip: 44, push: 32, slats: 32, zoom: 26, roll: 26 }[st] || 14, NS = P.lite ? 18 : N;  // lite: the live player
  const e = (n) => gsap.parseEase(n), S = { inOut: e("expo.inOut"), hard: e("power4.inOut"), mid: e("power3.inOut"), soft: e("power2.inOut"), in3: e("power2.in"), out4: e("power2.out") };
  const sign = dir === "left" || dir === "up" ? -1 : 1, vert = dir === "up" || dir === "down";

  // image with mirrored copies around it, so no move ever shows an empty edge
  function tiles(img, o) {
    g.save(); g.translate(W * o.cx, H * o.cy); g.rotate(o.rot || 0); g.scale(o.z || 1, o.z || 1); g.translate(-W * o.fx + (o.x || 0), -H * o.fy + (o.y || 0));
    const z = o.z || 1, need = (o.rot ? .6 : 0) + .02, nx = z < 1 || o.rot ? Math.ceil((1 / z - 1) / 2 + need + .5) : 0, xs = o.xs || [-nx, nx], ys = o.ys || [-nx, nx];
    for (let i = xs[0]; i <= xs[1]; i++) for (let j = ys[0]; j <= ys[1]; j++) { g.save(); g.translate(i * W, j * H); if (i & 1) { g.translate(W, 0); g.scale(-1, 1); } if (j & 1) { g.translate(0, H); g.scale(1, -1); } g.drawImage(img, 0, 0, W + .5, H + .5); g.restore(); }
    g.restore();
  }
  const full = (img) => g.drawImage(img, 0, 0, W, H);

  const STYLE = {
    // camera whips across: A, two mirrored copies, B
    whip(p, a, b) { const k = S.mid(p) * 3, L = vert ? H : W; for (let i = 0; i < 4; i++) { const off = (i - k) * L * -sign; if (Math.abs(off) >= L) continue; const im = i < 2 ? a : b, flip = i === 1 || i === 2;
      g.save(); g.translate(vert ? 0 : off, vert ? off : 0); if (flip) { if (vert) { g.translate(0, H); g.scale(1, -1); } else { g.translate(W, 0); g.scale(-1, 1); } } g.drawImage(im, 0, 0, W + 1, H + 1); g.restore(); } },
    // dive into a detail of A, come out of a detail of B
    zoom(p, a, b) { const c = P.at ?? .5, m = clamp((p - c) / .16 + .5);  // the two shots melt into each other at full speed
      if (m < 1) { const k = S.in3(Math.min(1, p / c)), z = 3 ** (k + Math.max(0, p / c - 1) * 2); tiles(a, { cx: fA[0] + (.5 - fA[0]) * k, cy: fA[1] + (.5 - fA[1]) * k, fx: fA[0], fy: fA[1], z }); }
      if (m > 0) { const x = (p - c) / (1 - c), k = 1 - S.out4(clamp(x)), z = .6 ** (k + Math.max(0, -x) * 2); g.globalAlpha = m; tiles(b, { cx: fB[0], cy: fB[1], fx: fB[0], fy: fB[1], z }); g.globalAlpha = 1; } },
    // B slides over A, A gives way slower: depth instead of a flat push
    push(p, a, b) { const k = S.mid(p), L = vert ? H : W, d = sign; g.save(); g.translate(vert ? 0 : k * L * .35 * d, vert ? k * L * .35 * d : 0); full(a); g.fillStyle = `rgba(0,0,0,${.42 * k})`; g.fillRect(-W, -H, 3 * W, 3 * H); g.restore(); g.save(); const o = (1 - k) * L * -d; g.translate(vert ? 0 : o, vert ? o : 0); if (k > 0 && k < 1) { g.shadowColor = "rgba(0,0,0,.5)"; g.shadowBlur = 90 * M.s; } full(b); g.restore(); },
    // the brand shape grows out of a point and B is inside it
    shape(p, a, b) { const k = S.mid(p); tiles(a, { cx: .5, cy: .5, fx: .5, fy: .5, z: 1 + k * .12 }); const x = fA[0] * W, y = fA[1] * H, far = Math.hypot(Math.max(x, W - x), Math.max(y, H - y)) * 1.04; const ring = (r, fill) => { g.save(); g.beginPath(); if ((P.shape || "round") === "round") g.arc(x, y, Math.max(.01, r), 0, 7); else { const w = r * 1.5, rad = Math.max(0, r * .42 * (1 - k)); g.roundRect(x - w, y - w, w * 2, w * 2, rad); } fill(); g.restore(); };
      const edge = Math.sin(Math.PI * clamp(k * 1.05)) * .11; ring(far * k * (1 + edge * 1.6), () => { g.fillStyle = P.color || C.accent; g.fill(); }); ring(far * k, () => { g.clip(); const z = 1.16 - .16 * S.soft(p); tiles(b, { cx: fA[0], cy: fA[1], fx: fA[0], fy: fA[1], z }); }); },
    // vertical slats follow one another
    slats(p, a, b) { const n = P.count || 5; full(a); for (let i = 0; i < n; i++) { const o = (sign < 0 ? i : n - 1 - i) / (n - 1), k = S.hard(clamp((p - o * .3) / .7)), x = Math.floor(i * W / n), w = Math.ceil(W / n) + 1, y = (1 - k) * H; g.save(); g.beginPath(); g.rect(x, 0, w, H); g.clip(); g.translate(0, -k * H * .3); full(a); g.translate(0, k * H * .3); g.drawImage(b, 0, y, W, H); g.restore(); } },
    // same framing on both sides: A's subject moves onto B's subject while they dissolve
    match(p, a, b) { const k = S.mid(p), za = P.sizeA || 1, zb = P.sizeB || 1, sz = Math.exp(Math.log(za) + (Math.log(zb) - Math.log(za)) * k), cx = fA[0] + (fB[0] - fA[0]) * k, cy = fA[1] + (fB[1] - fA[1]) * k; tiles(a, { cx, cy, fx: fA[0], fy: fA[1], z: sz / za, xs: [-1, 1], ys: [-1, 1] }); g.globalAlpha *= clamp((k - .32) / .36); tiles(b, { cx, cy, fx: fB[0], fy: fB[1], z: sz / zb, xs: [-1, 1], ys: [-1, 1] }); },
    // quarter roll with a slight zoom
    roll(p, a, b) { const c = .5, z = (k) => 1 + .5 * k; if (p < c) { const k = S.in3(p / c); tiles(a, { cx: .5, cy: .5, fx: .5, fy: .5, z: z(k), rot: k * .9 * sign, xs: [-1, 1], ys: [-1, 1] }); } else { const k = 1 - S.out4((p - c) / c); tiles(b, { cx: .5, cy: .5, fx: .5, fy: .5, z: z(k), rot: -k * .9 * sign, xs: [-1, 1], ys: [-1, 1] }); } },
  };
  // one pass, no shutter: light and focus instead of movement
  const OPTIC = {
    light(p, a, b) { const k = Math.sin(Math.PI * p) ** 1.4, m = S.soft(clamp((p - .25) / .5)); const pic = (im, al) => { g.globalAlpha = al; g.filter = `brightness(${1 + k * .32})`; tiles(im, { cx: .5, cy: .5, fx: .5, fy: .5, z: 1 + k * .05 }); g.filter = "none"; }; pic(a, 1); if (m > 0) pic(b, m);
      if (k > .01) { g.globalCompositeOperation = "screen"; g.filter = `blur(${46 * M.s}px) brightness(1.15)`; [[a, 1 - m], [b, m]].forEach(([im, v]) => { if (v > .01) { g.globalAlpha = k * .4 * v; g.drawImage(im, -60, -60, W + 120, H + 120); } }); g.filter = "none"; const x = (sign < 0 ? 1.1 - p * 1.2 : p * 1.2 - .1) * W, q = g.createRadialGradient(x, H * .3, 0, x, H * .3, W * .95); q.addColorStop(0, "rgba(255,226,186,1)"); q.addColorStop(.35, "rgba(255,170,104,.55)"); q.addColorStop(1, "rgba(255,120,60,0)"); g.globalAlpha = k * .62; g.fillStyle = q; g.fillRect(0, 0, W, H); } g.globalAlpha = 1; g.globalCompositeOperation = "source-over"; },
    focus(p, a, b) { const k = Math.sin(Math.PI * p), r = k * 34 * M.s, m = S.mid(clamp((p - .3) / .4)), pad = r * 2.2; const pic = (im, al) => { g.globalAlpha = al; g.filter = r > .4 ? `blur(${r}px)` : "none"; g.drawImage(im, -pad, -pad * H / W, W + pad * 2, H + pad * 2 * H / W); }; pic(a, 1); if (m > 0) pic(b, m); g.filter = "none"; g.globalAlpha = 1; },
  };

  const cutAt = P.cutAt ?? .5;
  function paint(p) {
    // both shots keep playing: A until the cut, B from it
    const pick = (list, x) => list[Math.max(0, Math.min(list.length - 1, Math.floor(x * list.length + 1e-6)))];
    const a = pick(A, clamp(p / cutAt, 0, .9999)), b = pick(B, clamp((p - cutAt) / (1 - cutAt), 0, .9999));
    g.setTransform(1, 0, 0, 1, 0, 0); g.globalAlpha = 1; g.filter = "none";
    if (p <= 0) return full(a); if (p >= 1) return full(b);
    if (OPTIC[st]) return OPTIC[st](p, a, b);
    const f = STYLE[st] || STYLE.whip, shut = (P.shutter ?? .9) / Math.max(4, D * 30);
    for (let i = 0; i < NS; i++) { const q = clamp(p + ((i + .5) / NS - .5) * shut); layer(f, q, a, b, 1 / (i + 1)); } real.globalAlpha = 1;
  }
  // each shutter sample is composed on its own, then averaged in
  const off = document.createElement("canvas"); off.width = W; off.height = H; const og = off.getContext("2d", { alpha: false });
  function layer(f, q, a, b, w) { g = og; og.setTransform(1, 0, 0, 1, 0, 0); og.globalAlpha = 1; f(q, a, b); g = real; real.globalAlpha = w; real.drawImage(off, 0, 0); }
  const c = { p: 0 };
  const hf = window.__hf = window.__hf || {}; hf.buildReady = hf.buildReady || {};  // the first frame waits for the pictures
  hf.buildReady.cut = Promise.all([...A, ...B].map((i) => i.decode().catch(() => {}))).then(() => {
    paint(0); tl.fromTo(c, { p: 0 }, { p: 1, duration: D, ease: "none", onUpdate: () => paint(c.p) }, 0);
    if ((P.fx || []).length) window.MotionFX({ P, stage, tl, W, H, D, s: M.s, accent: C.accent, full: true }).apply(P.fx);
    window.__timelines = window.__timelines || {}; window.__timelines.main = tl; tl.seek(0, false);
  });
})();
