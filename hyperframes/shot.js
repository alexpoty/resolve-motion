// An effect on the footage itself. P.a: the video's own frames for this moment, P.fx: the effects (see fx.js).
// The first and the last frame are the untouched picture, so the clip joins the footage without a seam.
(function () {
  const M = Motion(window.P, window.K), { P, W, H, D, s, stage, tl, clamp } = M;
  const cv = document.createElement("canvas"); cv.width = W; cv.height = H; cv.className = "abs"; cv.style.cssText = "inset:0;width:100%;height:100%"; stage.appendChild(cv);
  const real = cv.getContext("2d", { alpha: false }), off = document.createElement("canvas"); off.width = W; off.height = H; const g = off.getContext("2d", { alpha: false });
  const A = P.a.map((src) => { const i = new Image(); i.src = src; return i; }), n = A.length, TAU = Math.PI * 2;
  const smooth = (x) => { x = clamp(x); return x * x * (3 - 2 * x); }, at = (i) => A[Math.max(0, Math.min(n - 1, i))];
  const OWN = { shake: .6, push: .9, trail: 1, smear: 1, freeze: .8 }, own = [], rest = [];
  (P.fx || []).forEach((e) => OWN[e.kind] ? own.push({ ...e, at: clamp(e.at ?? 0, 0, D - .1), dur: e.dur ?? OWN[e.kind], k: clamp(e.strength ?? 1, 0, 2) }) : rest.push(e));
  own.forEach((e) => { e.dur = Math.min(e.dur, D - e.at); });
  const part = (e, t) => (t - e.at) / e.dur;

  // where the camera is at second t: shake and push-in, both back at rest when they end
  function camera(t) {
    const c = { x: 0, y: 0, r: 0, z: 1, fx: .5, fy: .5 };
    own.forEach((e, i) => {
      const p = part(e, t); if (p <= 0 || p >= 1) return;
      if (e.kind === "shake") { const a = (1 - p) ** 2 * smooth(p * 14) * e.k, w = t * TAU, f = e.speed ?? 9, h = i * 1.7; c.x += a * 30 * s * (Math.sin(w * f + h) + .5 * Math.sin(w * f * 1.73 + 1)) / 1.5; c.y += a * 38 * s * (Math.sin(w * f * 1.13 + 2 + h) + .5 * Math.sin(w * f * 2.1)) / 1.5; c.r += a * .014 * Math.sin(w * f * .7 + h); c.z *= 1 + a * .085; }
      if (e.kind === "push") { const v = e.stay ? smooth(p / .3) * smooth((1 - p) / .3) : smooth(p / .26) * (1 - smooth((p - .26) / .74)); c.z *= 1 + .32 * e.k * v; c.fx = e.x ?? .5; c.fy = e.y ?? .5; }
    });
    return c;
  }
  function place(img, c) { g.save(); g.translate(W * c.fx + c.x, H * c.fy + c.y); g.rotate(c.r); g.scale(c.z, c.z); g.translate(-W * c.fx, -H * c.fy); g.drawImage(img, 0, 0, W, H); g.restore(); }
  const put = (img, a) => { real.globalAlpha = a; real.drawImage(img, 0, 0, W, H); };

  function paint(t) {
    const i = Math.min(n - 1, Math.floor(t / D * n + 1e-6)); let img = at(i);
    real.globalAlpha = 1;
    const fr = own.find((e) => e.kind === "freeze" && part(e, t) > 0 && part(e, t) < 1), hold = fr && at(Math.floor(fr.at / D * n + 1e-6)), melt = fr ? clamp((part(fr, t) * fr.dur - fr.dur + .16) / .16) : 0;
    if (fr) img = hold;
    // the shutter: many camera positions inside one frame, averaged
    const h = (P.blur ?? 1) * .75 / 30, c0 = camera(t - h / 2), c1 = camera(t + h / 2), far = Math.hypot(c1.x - c0.x, c1.y - c0.y) + Math.abs(c1.z - c0.z) * H * .6 + Math.abs(c1.r - c0.r) * H * .5;
    const N = clamp(Math.ceil(far / (2.5 * s)), 1, P.lite ? 8 : 28);
    for (let j = 0; j < N; j++) { const c = N > 1 ? camera(t + ((j + .5) / N - .5) * h) : camera(t); if (c.z === 1 && !c.x && !c.y) { put(img, 1 / (j + 1)); continue; } place(img, c); put(off, 1 / (j + 1)); }
    if (fr && melt > 0) put(at(i), melt);
    own.forEach((e) => {
      const p = part(e, t); if (p <= 0 || p >= 1) return; const v = smooth(p / .25) * smooth((1 - p) / .25) * Math.min(1, e.k);
      if (e.kind === "trail") for (let j = 1; j <= 5; j++) put(at(i - j * 2), v * .5 * .72 ** j);                  // ghosts of the last moments
      if (e.kind === "smear") {  // long shutter: the moments between two frames are the nearer frame, moved along with the camera
        const F = P.flow || [], half = v * 1.1 * e.k, f = F[i] || [0, 0], N = clamp(Math.ceil(2 * half * Math.hypot(f[0] * W, f[1] * H) / (5 * s)), 5, P.lite ? 9 : 40);
        for (let j = 0; j < N; j++) { const u = ((j + .5) / N - .5) * 2 * half, d = Math.round(u), k = clamp(i + d, 0, n - 1), q = F[Math.min(k, F.length - 1)] || [0, 0], o = k === i + d ? u - d : 0, x = q[0] * W * o, y = q[1] * H * o;
          place(at(k), { x: 0, y: 0, r: 0, z: 1, fx: .5, fy: .5 }); place(at(k), { x, y, r: 0, z: 1, fx: .5, fy: .5 }); put(off, 1 / (j + 1)); }
      }
    });
    real.globalAlpha = 1;
  }
  const c = { t: 0 }, hf = window.__hf = window.__hf || {}; hf.buildReady = hf.buildReady || {};
  hf.buildReady.shot = Promise.all(A.map((i) => i.decode().catch(() => {}))).then(() => {
    paint(0); tl.fromTo(c, { t: 0 }, { t: D, duration: D, ease: "none", onUpdate: () => paint(c.t) }, 0);
    MotionFX({ P, stage, tl, W, H, D, s, accent: M.C.accent, full: true }).apply(rest);
    window.__timelines = window.__timelines || {}; window.__timelines.main = tl; tl.seek(0, false);
  });
})();
