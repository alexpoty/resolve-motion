// ResolveMotion HyperFrames templates (GSAP). Props come in window.P, brand kit in window.K.
// Two looks (P.look, set per graphic or from the panel setting "look"):
//   clean - calm editorial: white cards, dark text, one accent, soft shadows, gentle fade-ups.
//   trend - creator style: heavy sans + italic serif accents, glow, sticker boxes, punchy blur-pops.
// Each builder fills #stage and adds tweens to the master timeline `tl`. No overshoot easing.
(function () {
  const P = window.P, K = window.K, W = P.width, H = P.height, D = P.duration;
  const LOOK = P.look === "trend" ? "trend" : "clean";
  const T = LOOK === "trend";
  const s = Math.min(W, H) / 1080;
  const root = document.getElementById("stage");
  const ACC = P.accent || K.colors.accent;
  const SANS = `font-family:'${K.fonts.sans.family}','Inter',system-ui,-apple-system,sans-serif;`;
  const SERIF = `font-family:'${(K.fonts.display || {}).family || "Instrument Serif"}','Instrument Serif',Georgia,serif;font-style:italic;font-weight:400;`;
  const rgba = (hex, a) => { const h = String(hex).replace("#", ""); const n = parseInt(h.length === 3 ? h.split("").map((c) => c + c).join("") : h, 16); return `rgba(${n >> 16 & 255},${n >> 8 & 255},${n & 255},${a})`; };
  const lum = (hex) => { const n = parseInt(String(hex).replace("#", "").slice(0, 6), 16); return (0.299 * (n >> 16 & 255) + 0.587 * (n >> 8 & 255) + 0.114 * (n & 255)) / 255; };
  const onAcc = lum(ACC) > 0.6 ? "#111114" : "#ffffff";
  const cased = (t) => K.text.case === "upper" ? t.toUpperCase() : K.text.case === "lower" ? t.toLowerCase() : t;
  const el = (html) => { const d = document.createElement("div"); d.innerHTML = html.trim(); return d.firstChild; };
  const norm = (w) => w.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
  const esc = (t) => String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;");
  const tl = gsap.timeline({ paused: true });
  const posY = (y) => `top:${((1 - y) * 100).toFixed(3)}%;transform:translateY(-50%);`;
  const BASE = (P.sizePx || K.text.size_px || 64) * s;
  const SHADOW = T ? `0 ${4 * s}px ${18 * s}px rgba(0,0,0,.55),0 0 ${2 * s}px rgba(0,0,0,.6)` : `0 ${2 * s}px ${12 * s}px rgba(0,0,0,.35)`;

  // text -> masked word spans; highlighted words get class hl
  function words(text, hlList) {
    const hl = new Set((hlList || []).map(norm));
    return cased(esc(text)).split(/\s+/).filter(Boolean).map((w) => {
      const on = hl.has(norm(w));
      return `<span class="m"><span class="w${on ? " hl" : ""}"><i class="mk"></i><b>${w}</b></span></span>`;
    }).join(" ");
  }
  const outro = (target) => tl.to(target, T ? { scale: 0.96, opacity: 0, filter: `blur(${8 * s}px)`, duration: 0.3, ease: "power2.in" }
    : { y: -14 * s, opacity: 0, duration: 0.35, ease: "power2.in" }, Math.max(0.5, D - 0.36));
  // word entrance: clean = soft rise, trend = blur pop
  function enter(sel, at, each = 0.05) {
    if (!sel.length) return;
    if (T) tl.fromTo(sel, { yPercent: 40, scale: 1.18, opacity: 0, filter: `blur(${10 * s}px)` },
      { yPercent: 0, scale: 1, opacity: 1, filter: "blur(0px)", duration: 0.5, ease: "expo.out", stagger: each }, at);
    else tl.from(sel, { yPercent: 110, duration: 0.8, ease: "expo.out", stagger: each }, at);
  }
  // highlighted words: clean = accent color + underline draw; trend = sticker box slam in serif italic
  function highlight(scope, at) {
    scope.querySelectorAll(".hl").forEach((h, i) => {
      const mk = h.querySelector(".mk"), b = h.querySelector("b"), t = at + i * 0.14;
      if (T) {
        h.classList.add("hlT");
        b.setAttribute("style", `${SERIF}color:${onAcc};font-size:1.12em;letter-spacing:-0.01em`);
        mk.style.cssText += `background:${ACC};border-radius:${10 * s}px;transform:rotate(-2deg) scale(0);box-shadow:0 0 ${36 * s}px ${rgba(ACC, 0.55)}`;
        tl.fromTo(mk, { scale: 0, rotate: -8 }, { scale: 1, rotate: -2, duration: 0.45, ease: "expo.out" }, t);
      } else {
        h.style.padding = "0";
        mk.style.cssText += `top:auto;bottom:0.04em;height:0.09em;border-radius:99px;background:${ACC};transform-origin:left center`;
        tl.fromTo(mk, { scaleX: 0 }, { scaleX: 1, duration: 0.6, ease: "power3.inOut" }, t);
        tl.to(b, { color: ACC, duration: 0.4, ease: "power2.out" }, t);
      }
    });
  }

  const B = {};

  // ------------------------------------------------------------------ Caption
  B.Caption = () => {
    const size = BASE * (T ? 1.3 : 1.1), multi = P.text.split(/\s+/).length > 5;
    const plain = P.style === "plain" || (T && P.style !== "pill");
    const cardBg = T ? "rgba(14,14,18,.78)" : "rgba(255,255,255,.97)";
    const col = T ? "#ffffff" : "#16161a";
    const rad = T ? 22 * s : (multi ? 26 * s : 999);
    const wrap = el(`<div class="abs" style="left:0;right:0;${posY(P.y ?? K.layout.caption_y)}display:flex;justify-content:center">
      <div class="box" style="max-width:${W * (1 - 2 * K.layout.safe_x)}px;${plain ? "" : `padding:${size * 0.32}px ${size * 0.62}px;border-radius:${rad}px;background:${cardBg};
        box-shadow:0 ${18 * s}px ${50 * s}px rgba(0,0,0,${T ? 0.45 : 0.22})${T ? `,inset 0 0 0 ${1.5 * s}px rgba(255,255,255,.14)` : ""};`}
        ${SANS}font-weight:${T ? 900 : 650};font-size:${size}px;color:${col};text-align:center;line-height:1.12;letter-spacing:${T ? "-0.03em" : "-0.015em"};
        ${plain ? `text-shadow:${SHADOW};` : ""}${T ? "text-transform:uppercase;" : ""}">${words(P.text, P.highlight)}</div></div>`);
    root.appendChild(wrap);
    const box = wrap.querySelector(".box");
    if (!plain) tl.fromTo(box, { y: 26 * s, scale: 0.97, opacity: 0 }, { y: 0, scale: 1, opacity: 1, duration: 0.6, ease: "power3.out" }, 0);
    enter(wrap.querySelectorAll(".w"), plain ? 0 : 0.1, T ? 0.07 : 0.045);
    highlight(wrap, T ? 0.35 : 0.6);
    outro(wrap);
  };

  // ----------------------------------------------------------------- Headline
  B.Headline = () => {
    const lead = (P.leadSize ? P.leadSize * s : BASE * 0.7);
    const kw = cased(esc(P.keyword));
    const key = Math.min(lead * (P.keyScale || (T ? 4.6 : 3.4)), (W * 0.88) / Math.max(1, kw.length * (T ? 0.46 : 0.58)));
    const keyStyle = T
      ? `${SERIF}background:linear-gradient(180deg,#ffffff 10%,${ACC} 95%);-webkit-background-clip:text;background-clip:text;color:transparent;filter:drop-shadow(0 0 ${28 * s}px ${rgba(ACC, 0.5)})`
      : `${SANS}font-weight:800;color:${P.keyColor || ACC};letter-spacing:-0.035em`;
    const wrap = el(`<div class="abs" style="left:0;right:0;${posY(P.y ?? 0.78)}text-align:center">
      <div class="lead" style="${SANS}font-weight:${T ? 800 : 500};font-size:${lead}px;color:#fff;text-shadow:${SHADOW};
        ${T ? "text-transform:uppercase;letter-spacing:0.06em" : "letter-spacing:-0.01em"}">${words(P.lead)}</div>
      <div class="m" style="font-size:${key}px;line-height:1.05;padding:0 0.08em 0.12em"><span class="kw" style="display:inline-block;${keyStyle}">${kw}</span></div></div>`);
    root.appendChild(wrap);
    enter(wrap.querySelectorAll(".lead .w"), 0, 0.05);
    const at = P.keywordSec ?? 0.5, k = wrap.querySelector(".kw");
    if (T) tl.fromTo(k, { yPercent: 60, scale: 1.25, opacity: 0, filter: `blur(${16 * s}px) drop-shadow(0 0 0 transparent)` },
      { yPercent: 0, scale: 1, opacity: 1, filter: `blur(0px) drop-shadow(0 0 ${28 * s}px ${rgba(ACC, 0.5)})`, duration: 0.7, ease: "expo.out" }, at);
    else tl.from(k, { yPercent: 105, duration: 1.0, ease: "expo.out" }, at);
    outro(wrap);
  };

  // -------------------------------------------------------------------- Stack
  B.Stack = () => {
    const size = BASE * (T ? 1.15 : 1.0);
    const pillCss = T
      ? `background:linear-gradient(100deg,${ACC},${rgba(ACC, 0.82)});color:${onAcc};border-radius:${16 * s}px;transform:rotate(-2deg);box-shadow:0 0 ${44 * s}px ${rgba(ACC, 0.5)},0 ${14 * s}px ${30 * s}px rgba(0,0,0,.35)`
      : `background:#fff;color:#16161a;border-radius:999px;box-shadow:0 ${16 * s}px ${44 * s}px rgba(0,0,0,.25)`;
    const wrap = el(`<div class="abs" style="left:0;right:0;${posY(P.y ?? 0.42)}display:flex;flex-direction:column;align-items:center;gap:${size * 0.3}px;${SANS}">
      <div class="top" style="font-weight:${T ? 900 : 600};font-size:${size * (T ? 1 : 0.6)}px;color:#fff;text-shadow:${SHADOW};text-transform:uppercase;letter-spacing:${T ? "-0.02em" : "0.14em"}">${words(P.top)}</div>
      <div class="pill" style="position:relative;overflow:hidden;font-weight:${T ? 900 : 700};font-size:${size}px;padding:${size * 0.2}px ${size * 0.6}px;${pillCss};${T ? "text-transform:uppercase;letter-spacing:-0.02em" : "letter-spacing:-0.02em"}">
        ${words(P.bottom)}${T ? `<i class="shine"></i>` : ""}</div></div>`);
    root.appendChild(wrap);
    enter(wrap.querySelectorAll(".top .w"), 0, 0.06);
    const g = P.gapSec ?? 0.3, pill = wrap.querySelector(".pill");
    if (T) {
      tl.fromTo(pill, { scale: 0.4, rotate: -10, opacity: 0 }, { scale: 1, rotate: -2, opacity: 1, duration: 0.5, ease: "expo.out" }, g);
      const sh = pill.querySelector(".shine");
      tl.fromTo(sh, { xPercent: -160 }, { xPercent: 260, duration: 0.9, ease: "power2.inOut" }, g + 0.35);
    } else tl.fromTo(pill, { clipPath: "inset(0 50% 0 50% round 999px)" }, { clipPath: "inset(0 0% 0 0% round 999px)", duration: 0.75, ease: "expo.out" }, g);
    enter(pill.querySelectorAll(".w"), g + 0.08, 0.06);
    outro(wrap);
  };

  // ------------------------------------------------------------------ Kinetic
  B.Kinetic = () => {
    const size = BASE * (T ? 2.4 : 1.9);
    P.words.forEach((w, i) => {
      const end = w.end ?? (P.words[i + 1]?.start ?? D);
      const serif = T && w.accent;
      const n = el(`<div class="abs" style="left:0;right:0;${posY(P.y ?? 0.4)}text-align:center;font-size:${size * (serif ? 1.15 : 1)}px;line-height:1;
        ${serif ? SERIF : `${SANS}font-weight:${T ? 900 : 700};letter-spacing:-0.035em;${T ? "text-transform:uppercase;" : ""}`}
        color:${w.accent ? ACC : "#fff"};text-shadow:${w.accent && T ? `0 0 ${30 * s}px ${rgba(ACC, 0.6)},` : ""}${SHADOW};visibility:hidden">${cased(esc(w.text))}</div>`);
      root.appendChild(n);
      tl.set(n, { visibility: "visible" }, w.start);
      if (T) tl.fromTo(n, { scale: 1.35, yPercent: -50, filter: `blur(${12 * s}px)`, opacity: 0 },
        { scale: 1, yPercent: -50, filter: "blur(0px)", opacity: 1, duration: 0.26, ease: "expo.out" }, w.start);
      else tl.fromTo(n, { yPercent: -30, opacity: 0 }, { yPercent: -50, opacity: 1, duration: 0.35, ease: "power3.out" }, w.start);
      tl.set(n, { visibility: "hidden" }, end);
    });
  };

  // --------------------------------------------------------------------- List
  B.List = () => {
    const size = BASE * (T ? 0.92 : 0.85), pal = K.colors.palette || [ACC];
    const from = P.from || "right";
    const wrap = el(`<div class="abs" style="left:0;right:0;${posY(P.y ?? 0.62)}display:flex;flex-direction:column;align-items:center;gap:${size * 0.32}px"></div>`);
    root.appendChild(wrap);
    P.items.forEach((it, i) => {
      const c = T ? ACC : (P.colored === false ? ACC : (it.color || pal[i % pal.length]));
      const icon = it.icon ? esc(it.icon) : (P.numbered ? String(i + 1) : (T ? "✓" : ""));
      const card = T
        ? `background:rgba(14,14,18,.8);color:#fff;border-radius:${20 * s}px;box-shadow:inset 0 0 0 ${1.5 * s}px rgba(255,255,255,.14),0 ${16 * s}px ${40 * s}px rgba(0,0,0,.4)`
        : `background:#fff;color:#16161a;border-radius:${18 * s}px;box-shadow:0 ${12 * s}px ${34 * s}px rgba(0,0,0,.22)`;
      const n = el(`<div class="it" style="display:flex;align-items:center;gap:${size * 0.45}px;min-width:${W * 0.5}px;max-width:${W * 0.86}px;padding:${size * 0.32}px ${size * 0.6}px ${size * 0.32}px ${size * 0.36}px;${card};
        ${SANS}font-weight:${T ? 800 : 600};font-size:${size}px;letter-spacing:-0.015em">
        <span class="ic" style="flex:none;width:${size * 1.25}px;height:${size * 1.25}px;border-radius:${T ? 12 * s : 999}px;background:${icon ? c : "transparent"};color:${lum(c) > 0.6 ? "#111" : "#fff"};
          display:flex;align-items:center;justify-content:center;font-size:${size * 0.8}px;font-weight:800;${!icon ? `border:${3 * s}px solid ${c}` : ""}">${icon}</span>
        <span class="tx">${words(it.text, it.highlight)}</span></div>`);
      wrap.appendChild(n);
      const t = it.start ?? i * 0.35, dx = from === "left" ? -1 : from === "right" ? 1 : 0;
      tl.fromTo(n, { x: dx * 80 * s, y: dx ? 0 : 40 * s, opacity: 0, filter: T ? `blur(${10 * s}px)` : "blur(0px)" },
        { x: 0, y: 0, opacity: 1, filter: "blur(0px)", duration: 0.6, ease: "expo.out" }, t);
      tl.from(n.querySelector(".ic"), { scale: 0, rotate: T ? -40 : 0, duration: 0.45, ease: "expo.out" }, t + 0.12);
      enter(n.querySelectorAll(".w"), t + 0.1, 0.04);
      highlight(n, t + 0.35);
    });
    outro(wrap);
  };

  // ---------------------------------------------------------------- ImageCard
  B.ImageCard = () => {
    const w = W * (P.w || 0.62), x = P.x ?? 0.5, y = P.y ?? 0.6;
    const tilt = P.tilt ?? (T ? -4 : 0);
    const frame = T ? `border:${12 * s}px solid #fff;border-radius:${22 * s}px;box-shadow:0 ${26 * s}px ${60 * s}px rgba(0,0,0,.5)`
      : `border-radius:${28 * s}px;box-shadow:0 ${24 * s}px ${60 * s}px rgba(0,0,0,.35),0 0 0 ${1 * s}px rgba(255,255,255,.18)`;
    const cap = P.caption ? `<div class="cap" style="position:absolute;left:50%;bottom:${-28 * s}px;transform:translate(-50%,0) rotate(${T ? 2 : 0}deg);white-space:nowrap;
        ${SANS}font-weight:${T ? 900 : 650};font-size:${BASE * 0.62}px;padding:${BASE * 0.16}px ${BASE * 0.42}px;border-radius:${T ? 12 * s : 999}px;
        background:${T ? ACC : "#fff"};color:${T ? onAcc : "#16161a"};${T ? "text-transform:uppercase;" : ""}box-shadow:0 ${10 * s}px ${26 * s}px rgba(0,0,0,.3)">${esc(P.caption)}</div>` : "";
    const wrap = el(`<div class="abs" style="left:${x * 100}%;top:${(1 - y) * 100}%;width:${w}px;transform:translate(-50%,-50%)">
      <div class="card" style="position:relative;transform:rotate(${tilt}deg)">
        <div class="ph" style="overflow:hidden;${frame};aspect-ratio:${P.aspect || "4/3"};background:#222">
          <img src="${P.src}" style="width:100%;height:100%;object-fit:cover;display:block" /></div>${cap}</div></div>`);
    root.appendChild(wrap);
    const card = wrap.querySelector(".card"), img = wrap.querySelector("img");
    if (T) tl.fromTo(card, { scale: 0.35, rotate: tilt - 14, opacity: 0 }, { scale: 1, rotate: tilt, opacity: 1, duration: 0.6, ease: "expo.out" }, 0);
    else tl.fromTo(card, { y: 40 * s, scale: 0.95, opacity: 0 }, { y: 0, scale: 1, opacity: 1, duration: 0.8, ease: "power3.out" }, 0);
    tl.fromTo(img, { scale: 1.0 }, { scale: 1.08, duration: D, ease: "none" }, 0);
    if (P.floatPx !== 0) tl.to(card, { y: -(P.floatPx ?? 6) * s, duration: Math.max(0.5, D / 2), ease: "sine.inOut", yoyo: true, repeat: 1 }, 0.6);
    const c = wrap.querySelector(".cap");
    if (c) tl.from(c, { scale: 0, opacity: 0, duration: 0.45, ease: "expo.out" }, T ? 0.35 : 0.45);
    outro(wrap);
  };

  (B[P.template] || B.Caption)();
  window.__timelines["main"] = tl;
  tl.seek(0);
})();
