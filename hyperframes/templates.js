// ResolveMotion HyperFrames templates (GSAP). Props come in window.P, brand kit in window.K.
// A THEME decides the look of every template. Presets (P.look):
//   clean - calm editorial: white cards, dark text, one accent, soft shadows, gentle fade-ups.
//   trend - creator style: heavy caps + italic serif accents, glow, sticker boxes, blur-pops.
//   reel  - copied from a reference reel: P.reel.theme (saved per project) over the trend/clean base.
// No overshoot easing anywhere.
(function () {
  const P = window.P, K = window.K, W = P.width, H = P.height, D = P.duration;
  const s = Math.min(W, H) / 1080;
  const root = document.getElementById("stage");
  const rgba = (hex, a) => { const h = String(hex).replace("#", ""); const n = parseInt(h.length === 3 ? h.split("").map((c) => c + c).join("") : h.slice(0, 6), 16); return `rgba(${n >> 16 & 255},${n >> 8 & 255},${n & 255},${a})`; };
  const lum = (hex) => { const n = parseInt(String(hex).replace("#", "").slice(0, 6), 16); return (0.299 * (n >> 16 & 255) + 0.587 * (n >> 8 & 255) + 0.114 * (n & 255)) / 255; };
  const el = (html) => { const d = document.createElement("div"); d.innerHTML = html.trim(); return d.firstChild; };
  const norm = (w) => w.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
  const esc = (t) => String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;");
  const tl = gsap.timeline({ paused: true });
  const posY = (y) => `top:${((1 - y) * 100).toFixed(3)}%;transform:translateY(-50%);`;

  // ---------------------------------------------------------------- theme
  const PRESET = {
    clean: { textFont: K.fonts.sans.family, textWeight: 650, caps: false, tracking: -0.015,
      plainColor: "#ffffff", box: "card", boxColor: "#ffffff", boxOpacity: 0.97, radius: 26, border: 0, borderColor: "#ffffff",
      shadow: 0.22, glow: 0, highlight: "underline", accentFont: null, accentItalic: false, enter: "rise", speed: 1,
      stagger: 0.045, image: "card", imageTilt: 0, stickerTilt: 0, sizeScale: 1, outro: "fade", align: "center" },
    trend: { textFont: K.fonts.sans.family, textWeight: 900, caps: true, tracking: -0.03,
      plainColor: "#ffffff", box: "none", boxColor: "#0e0e12", boxOpacity: 0.8, radius: 20, border: 1.5, borderColor: "rgba(255,255,255,.14)",
      shadow: 0.45, glow: 0.5, highlight: "box", accentFont: (K.fonts.display || {}).family || "Instrument Serif", accentItalic: true,
      enter: "pop", speed: 1, stagger: 0.07, image: "sticker", imageTilt: -4, stickerTilt: -2, sizeScale: 1.15, outro: "blur", align: "center" },
  };
  const R = P.look === "reel" ? (P.reel || {}) : {};
  const base = P.look === "trend" || R.base === "trend" ? "trend" : "clean";
  const TH = Object.assign({}, PRESET[base], R.theme || {});
  // neighbouring graphics don't all arrive the same way: the entrance follows from the graphic itself
  if (!(R.theme || {}).enter) {
    const key = String(P.text || P.title || P.lead || P.top || ((P.items || [])[0] || {}).text || ""), h = [...key].reduce((n, c) => (n * 31 + c.charCodeAt(0)) >>> 0, 7);
    const kinds = base === "trend" ? ["pop", "slide", "blur"] : ["rise", "slide", "blur"];
    TH.enter = P.enter || (key ? kinds[h % 3] : kinds[0]);
  }
  // word masks (.m) clip only for the masked "rise"; otherwise let text halos breathe
  if (TH.enter !== "rise") { const st = document.createElement("style"); st.textContent = ".m{overflow:visible}"; document.head.appendChild(st); }
  // one curve per job: words land softly, objects have weight, marks are drawn, the hero is the fastest
  // every curve starts from rest (a power.out starts at full speed and reads as a jerk)
  const bez = (x1, y1, x2, y2) => (p) => { const f = (a, b, t) => 3 * a * t * (1 - t) ** 2 + 3 * b * t * t * (1 - t) + t ** 3; let lo = 0, hi = 1; for (let i = 0; i < 24; i++) { const m = (lo + hi) / 2; f(x1, x2, m) < p ? lo = m : hi = m; } return p <= 0 ? 0 : p >= 1 ? 1 : f(y1, y2, (lo + hi) / 2); };
  gsap.registerEase("rmSoft", bez(.25, .1, .2, 1)); gsap.registerEase("rmGlide", bez(.2, 0, .1, 1)); gsap.registerEase("rmSwing", bez(.45, 0, .15, 1));
  const E = { word: "rmSoft", obj: "rmGlide", mark: "rmSwing", hero: "rmGlide", sweep: "rmSwing", out: "sine.inOut" };
  const ACC = TH.accent || P.accent || K.colors.accent;
  const onAcc = TH.onAccent || (lum(ACC) > 0.6 ? "#111114" : "#ffffff");
  const T = base === "trend" || TH.enter === "pop" || TH.enter === "scale";
  const SANS = `font-family:'${TH.textFont}','Inter',system-ui,-apple-system,sans-serif;font-weight:${TH.textWeight};`;
  const AFONT = TH.accentFont ? `font-family:'${TH.accentFont}','Instrument Serif',Georgia,serif;font-weight:400;${TH.accentItalic ? "font-style:italic;" : ""}` : "";
  const CASE = (t) => TH.caps ? t.toUpperCase() : (K.text.case === "upper" ? t.toUpperCase() : K.text.case === "lower" ? t.toLowerCase() : t);
  const BASE = (P.sizePx || K.text.size_px || 64) * s * (TH.sizeScale || 1);
  // legibility on bright backgrounds: soft dark halo hugging the letters + drop shadow
  const SHADOW = `0 0 ${2 * s}px rgba(0,0,0,.65),0 0 ${10 * s}px rgba(0,0,0,.5),0 ${4 * s}px ${22 * s}px rgba(0,0,0,${0.35 + TH.shadow * 0.5})`;
  // colored text without a box (light accents vanish on white walls): stronger halo
  const CSHADOW = `0 0 ${2 * s}px rgba(0,0,0,.8),0 0 ${8 * s}px rgba(0,0,0,.7),0 0 ${26 * s}px rgba(0,0,0,.45),0 ${4 * s}px ${20 * s}px rgba(0,0,0,.5)`;
  const SP = (d) => d * 1.35 / (TH.speed || 1);
  const boxText = TH.boxTextColor || (lum(TH.boxColor) > 0.6 ? "#16161a" : "#ffffff");
  const boxCss = (rad) => `background:${rgba(TH.boxColor, TH.boxOpacity)};border-radius:${rad}px;color:${boxText};
    box-shadow:0 ${16 * s}px ${44 * s}px rgba(0,0,0,${TH.shadow})${TH.border ? `,inset 0 0 0 ${TH.border * s}px ${TH.borderColor}` : ""}${TH.glow ? `,0 0 ${40 * s}px ${rgba(ACC, TH.glow * 0.6)}` : ""};`;
  const align = TH.align === "left" ? "flex-start" : "center";
  const leftPad = TH.align === "left" ? `padding-left:${W * K.layout.safe_x}px;` : "";

  function words(text, hlList) {
    const hl = new Set((hlList || []).map(norm));
    return CASE(esc(text)).split(/\s+/).filter(Boolean).map((w) => {
      const on = hl.has(norm(w));
      return `<span class="m"><span class="w${on ? " hl" : ""}"><i class="mk"></i><b>${w}</b></span></span>`;
    }).join(" ");
  }
  const outro = (target) => tl.to(target, TH.outro === "blur" ? { scale: 0.96, opacity: 0, filter: `blur(${8 * s}px)`, duration: 0.42, ease: E.out }
    : TH.outro === "cut" ? { opacity: 0, duration: 0.04 } : { y: -14 * s, opacity: 0, duration: 0.42, ease: E.out }, Math.max(0.5, D - 0.45));

  // word entrance by theme
  function enter(sel, at, each) {
    if (!sel.length) return;
    each = SP(each ?? TH.stagger) / 1.35;
    const e = TH.enter;
    if (e === "pop") tl.fromTo(sel, { yPercent: 40, scale: 1.18, opacity: 0, filter: `blur(${10 * s}px)` },
      { yPercent: 0, scale: 1, opacity: 1, filter: "blur(0px)", duration: SP(0.36), ease: E.word, stagger: each }, at);
    else if (e === "blur") tl.fromTo(sel, { opacity: 0, filter: `blur(${12 * s}px)` }, { opacity: 1, filter: "blur(0px)", duration: SP(0.32), ease: "power1.out", stagger: each }, at);
    else if (e === "slide") tl.fromTo(sel, { x: -46 * s, opacity: 0, filter: `blur(${6 * s}px)` }, { x: 0, opacity: 1, filter: "blur(0px)", duration: SP(0.42), ease: E.obj, stagger: each }, at);
    else if (e === "scale") tl.fromTo(sel, { scale: 0.72, opacity: 0 }, { scale: 1, opacity: 1, duration: SP(0.34), ease: E.word, stagger: each }, at);
    else if (e === "typewriter") tl.fromTo(sel, { opacity: 0 }, { opacity: 1, duration: 0.01, stagger: SP(Math.max(each, 0.08)) / 1.35 }, at);
    else if (e === "fade") tl.fromTo(sel, { opacity: 0 }, { opacity: 1, duration: SP(0.5), ease: "power1.out", stagger: each }, at);
    else tl.from(sel, { yPercent: 112, duration: SP(0.58), ease: E.obj, stagger: each }, at);
  }
  // highlighted words: box (sticker) | underline | color
  function highlight(scope, at) {
    scope.querySelectorAll(".hl").forEach((h, i) => {
      const mk = h.querySelector(".mk"), b = h.querySelector("b"), t = at + i * 0.14;
      if (AFONT && TH.highlight !== "underline") b.setAttribute("style", `${AFONT}font-size:1.12em;letter-spacing:-0.01em`);
      if (TH.highlight === "box") {
        h.classList.add("hlT");
        b.style.color = onAcc;
        mk.style.cssText += `background:${ACC};border-radius:${10 * s}px;${TH.glow ? `box-shadow:0 0 ${36 * s}px ${rgba(ACC, TH.glow)}` : ""}`;
        tl.fromTo(mk, { scale: 0, rotate: TH.stickerTilt - 6 }, { scale: 1, rotate: TH.stickerTilt, duration: SP(0.32), ease: E.word }, t);
      } else if (TH.highlight === "underline") {
        h.style.padding = "0";
        mk.style.cssText += `top:auto;bottom:0.04em;height:0.09em;border-radius:99px;background:${ACC};transform-origin:left center`;
        tl.fromTo(mk, { scaleX: 0 }, { scaleX: 1, duration: SP(0.42), ease: E.mark }, t);
        tl.to(b, { color: ACC, duration: 0.4, ease: "power2.out" }, t);
      } else {
        h.style.padding = "0";
        tl.to(b, { color: ACC, textShadow: CSHADOW, duration: SP(0.4), ease: "power2.out" }, t);
      }
    });
  }
  // container entrance (cards / pills)
  function boxIn(node, at, rad) {
    if (T) tl.fromTo(node, { scale: 0.82, opacity: 0, filter: `blur(${8 * s}px)` }, { scale: 1, opacity: 1, filter: "blur(0px)", duration: SP(0.36), ease: E.obj }, at);
    else if (TH.enter === "slide") tl.fromTo(node, { clipPath: `inset(0 100% 0 0 round ${rad}px)` }, { clipPath: `inset(0 0% 0 0 round ${rad}px)`, duration: SP(0.46), ease: E.sweep }, at);
    else tl.fromTo(node, { y: 26 * s, scale: 0.97, opacity: 0 }, { y: 0, scale: 1, opacity: 1, duration: SP(0.42), ease: E.obj }, at);
  }

  const B = {};

  // ------------------------------------------------------------------ Caption
  B.Caption = () => {
    const size = BASE * 1.1, multi = P.text.split(/\s+/).length > 5;
    const plain = P.style === "plain" || TH.box === "none";
    const rad = TH.box === "pill" && !multi ? 999 : TH.radius * s;
    const wrap = el(`<div class="abs" style="left:0;right:0;${posY(P.y ?? 0.3)}display:flex;justify-content:${align};${leftPad}">
      <div class="box" style="max-width:${W * (1 - 2 * K.layout.safe_x)}px;${plain ? `color:${TH.plainColor};text-shadow:${SHADOW};` : `padding:${size * 0.32}px ${size * 0.62}px;${boxCss(rad)}`}
        ${SANS}font-size:${size}px;text-align:${TH.align === "left" ? "left" : "center"};line-height:1.12;letter-spacing:${TH.tracking}em">${words(P.text, P.highlight)}</div></div>`);
    root.appendChild(wrap);
    if (!plain) boxIn(wrap.querySelector(".box"), 0, rad);
    enter(wrap.querySelectorAll(".w"), plain ? 0 : 0.1);
    highlight(wrap, T ? 0.35 : 0.6);
    outro(wrap);
  };

  // ---------------------------------------------------------------- TitleCard
  // Full-screen interstitial (reel-style cream card): optional number/kicker, big title with accent words.
  B.TitleCard = () => {
    const bg = P.bg || TH.cardBg || "#F3EDE3";
    const ink = P.ink || TH.cardInk || (lum(bg) > 0.6 ? "#16161a" : "#ffffff");
    const size = Math.min(BASE * 1.55 * (P.scale || 1), (W * 0.86) / Math.max(4, Math.max(...String(P.title).split(/\s+/).map((w) => w.length)) * 0.6));
    const wrap = el(`<div class="abs" style="inset:0;background:${bg};display:flex;flex-direction:column;justify-content:center;align-items:${align};
      ${leftPad}padding-right:${W * K.layout.safe_x}px;padding-left:${W * K.layout.safe_x}px;gap:${size * 0.35}px;${SANS}color:${ink}">
      ${P.number != null && P.number !== "" ? `<div class="num" style="font-size:${size * 0.9}px;line-height:1;width:${size * 1.4}px;height:${size * 1.4}px;border-radius:999px;
        display:flex;align-items:center;justify-content:center;background:${ACC};color:${onAcc}">${esc(P.number)}</div>` : ""}
      ${P.kicker ? `<div class="kick" style="font-size:${size * 0.38}px;opacity:.7;text-transform:uppercase;letter-spacing:0.14em">${words(P.kicker)}</div>` : ""}
      <div class="ttl" style="font-size:${size}px;line-height:1.05;letter-spacing:${TH.tracking}em;text-align:${TH.align === "left" ? "left" : "center"};max-width:${W * 0.86}px">${words(P.title, P.highlight)}</div>
      ${P.sub ? `<div class="sub" style="font-size:${size * 0.42}px;opacity:.75;text-align:center;max-width:${W * 0.8}px">${words(P.sub)}</div>` : ""}</div>`);
    root.appendChild(wrap);
    wrap.querySelectorAll(".ttl .hl b").forEach((b) => b.style.color = ACC);
    const inn = P.transition || "wipe";
    if (inn === "fade") tl.fromTo(wrap, { opacity: 0 }, { opacity: 1, duration: SP(0.35), ease: "power1.out" }, 0);
    else tl.fromTo(wrap, { clipPath: "inset(100% 0 0 0)" }, { clipPath: "inset(0% 0 0 0)", duration: SP(0.5), ease: E.sweep }, 0);
    const num = wrap.querySelector(".num");
    if (num) tl.fromTo(num, { scale: 0.4, opacity: 0 }, { scale: 1, opacity: 1, duration: SP(0.34), ease: E.word }, 0.25);
    enter(wrap.querySelectorAll(".kick .w"), 0.3, 0.04);
    enter(wrap.querySelectorAll(".ttl .w"), 0.38);
    highlight(wrap.querySelector(".ttl"), 0.7);
    wrap.querySelectorAll(".ttl .hl b").forEach((b) => { if (TH.highlight === "box") b.style.color = onAcc; });
    enter(wrap.querySelectorAll(".sub .w"), 0.6, 0.03);
    if (inn === "fade") tl.to(wrap, { opacity: 0, duration: 0.45, ease: "sine.inOut" }, Math.max(0.6, D - 0.45));
    else tl.to(wrap, { clipPath: "inset(0 0 100% 0)", duration: 0.55, ease: E.sweep }, Math.max(0.6, D - 0.55));
  };

  // --------------------------------------------------------------- Transition
  // Short full-screen transition over a cut: wipe | flash | circle | bars | blur. Peak = middle of the clip.
  B.Transition = () => {
    const c = P.color || ACC, st = P.style || "wipe", m = D / 2, dir = P.direction || "left";
    if (st === "flash") {
      const f = el(`<div class="abs" style="inset:0;background:${P.color || "#ffffff"}"></div>`); root.appendChild(f);
      tl.fromTo(f, { opacity: 0 }, { opacity: 0.95, duration: m * 0.8, ease: "power2.in" }, 0);
      tl.to(f, { opacity: 0, duration: m, ease: "power2.out" }, m);
    } else if (st === "circle") {
      const f = el(`<div class="abs" style="inset:0;background:${c}"></div>`); root.appendChild(f);
      tl.fromTo(f, { clipPath: "circle(0% at 50% 50%)" }, { clipPath: "circle(75% at 50% 50%)", duration: m, ease: "expo.in" }, 0);
      tl.to(f, { clipPath: "circle(0% at 50% 50%)", duration: m, ease: "expo.out" }, m);
    } else if (st === "bars") {
      const n = 5;
      for (let i = 0; i < n; i++) {
        const b = el(`<div class="abs" style="left:0;right:0;top:${(i * 100) / n}%;height:${100 / n + 0.2}%;background:${c};${i % 2 ? "filter:brightness(0.88);" : ""}"></div>`); root.appendChild(b);
        const dl = i * m * 0.04;  // all bars closed before the middle of the clip
        tl.fromTo(b, { xPercent: i % 2 ? 100 : -100 }, { xPercent: 0, duration: m * 0.6, ease: "expo.in" }, dl);
        tl.to(b, { xPercent: i % 2 ? -100 : 100, duration: m * 0.6, ease: "expo.out" }, m + dl);
      }
    } else if (st === "blur") {  // an overlay clip can't blur the video under it: soft glow bloom instead
      const f = el(`<div class="abs" style="inset:-20%;background:radial-gradient(circle at 50% 50%,${P.color || "#ffffff"} 0%,${rgba(P.color || "#ffffff", 0.85)} 45%,${rgba(P.color || "#ffffff", 0)} 75%)"></div>`); root.appendChild(f);
      tl.fromTo(f, { opacity: 0, scale: 0.6 }, { opacity: 1, scale: 1.6, duration: m, ease: "power2.in" }, 0);
      tl.to(f, { opacity: 0, scale: 2.2, duration: m, ease: "power2.out" }, m);
    } else {  // wipe: a color panel sweeps over the cut and off the other side
      const f = el(`<div class="abs" style="inset:0;background:${c}"></div>`); root.appendChild(f);
      const a = dir === "up" ? "yPercent" : "xPercent", sg = dir === "right" || dir === "down" ? -1 : 1;
      tl.fromTo(f, { [a]: 100 * sg }, { [a]: 0, duration: m, ease: "expo.in" }, 0);
      tl.to(f, { [a]: -100 * sg, duration: m, ease: "expo.out" }, m);
    }
  };

  // ----------------------------------------------------------------- Headline
  B.Headline = () => {
    const lead = Math.max(P.leadSize ? P.leadSize * s : BASE * 0.78, 56 * s);
    const serifKey = !!AFONT;
    const kw = serifKey ? esc(P.keyword) : CASE(esc(P.keyword));
    const key = Math.min(lead * (P.keyScale || (serifKey ? 4.6 : 3.4)), (W * 0.88) / Math.max(1, kw.length * (serifKey ? 0.46 : 0.58)));
    const keyStyle = serifKey
      ? `${AFONT}color:${P.keyColor || ACC};text-shadow:${CSHADOW}`
      : `${SANS}font-weight:800;color:${P.keyColor || ACC};letter-spacing:-0.035em;text-shadow:${CSHADOW}`;
    const wrap = el(`<div class="abs" style="left:0;right:0;${posY(P.y ?? 0.78)}text-align:center">
      <div class="lead" style="${SANS}font-size:${lead}px;color:${TH.plainColor};text-shadow:${SHADOW};
        ${TH.caps ? "letter-spacing:0.06em" : "letter-spacing:-0.01em"}">${words(P.lead)}</div>
      <div class="m" style="font-size:${key}px;line-height:1.05;padding:0 0.08em 0.12em"><span class="kw" style="display:inline-block;${keyStyle}">${kw}</span></div></div>`);
    root.appendChild(wrap);
    enter(wrap.querySelectorAll(".lead .w"), 0, 0.05);
    const at = P.keywordSec ?? 0.5, k = wrap.querySelector(".kw");
    if (T) tl.fromTo(k, { yPercent: 60, scale: 1.25, opacity: 0 }, { yPercent: 0, scale: 1, opacity: 1, duration: SP(0.42), ease: E.hero }, at);
    else if (TH.enter === "rise") tl.from(k, { yPercent: 150, duration: SP(0.62), ease: E.hero }, at);
    // only "rise" has a mask: without it the word would be visible, waiting below its place
    else tl.fromTo(k, { yPercent: 45, opacity: 0, filter: `blur(${10 * s}px)` }, { yPercent: 0, opacity: 1, filter: "blur(0px)", duration: SP(0.62), ease: E.hero }, at);
    outro(wrap);
  };

  // -------------------------------------------------------------------- Stack
  B.Stack = () => {
    const size = BASE;
    const pillLight = TH.box === "card" || TH.box === "pill";
    const pillCss = !pillLight
      ? `background:linear-gradient(100deg,${ACC},${rgba(ACC, 0.82)});color:${onAcc};border-radius:${16 * s}px;transform:rotate(${TH.stickerTilt}deg);box-shadow:${TH.glow ? `0 0 ${44 * s}px ${rgba(ACC, TH.glow)},` : ""}0 ${14 * s}px ${30 * s}px rgba(0,0,0,.35)`
      : boxCss(999);
    const wrap = el(`<div class="abs" style="left:0;right:0;${posY(P.y ?? 0.42)}display:flex;flex-direction:column;align-items:${align};${leftPad}gap:${size * 0.3}px;${SANS}">
      <div class="top" style="font-size:${size * (TH.caps ? 1 : 0.6)}px;color:${TH.plainColor};text-shadow:${SHADOW};text-transform:uppercase;letter-spacing:${TH.caps ? "-0.02em" : "0.14em"}">${words(P.top)}</div>
      <div class="pill" style="position:relative;overflow:hidden;font-size:${size}px;padding:${size * 0.2}px ${size * 0.6}px;${pillCss};letter-spacing:-0.02em">
        ${words(P.bottom)}${TH.glow && !pillLight ? `<i class="shine"></i>` : ""}</div></div>`);
    root.appendChild(wrap);
    enter(wrap.querySelectorAll(".top .w"), 0, 0.06);
    const g = P.gapSec ?? 0.3, pill = wrap.querySelector(".pill");
    if (!pillLight) {
      tl.fromTo(pill, { scale: 0.4, rotate: TH.stickerTilt - 8, opacity: 0 }, { scale: 1, rotate: TH.stickerTilt, opacity: 1, duration: SP(0.36), ease: E.obj }, g);
      const sh = pill.querySelector(".shine");
      if (sh) tl.fromTo(sh, { xPercent: -160 }, { xPercent: 260, duration: 0.9, ease: "power2.inOut" }, g + 0.35);
    } else tl.fromTo(pill, { clipPath: "inset(0 50% 0 50% round 999px)" }, { clipPath: "inset(0 0% 0 0% round 999px)", duration: SP(0.5), ease: E.sweep }, g);
    enter(pill.querySelectorAll(".w"), g + 0.08, 0.06);
    outro(wrap);
  };

  // ------------------------------------------------------------------ Kinetic
  B.Kinetic = () => {
    const size = Math.max(BASE * 2, 56 * s);
    P.words.forEach((w, i) => {
      const end = w.end ?? (P.words[i + 1]?.start ?? D);
      const ser = AFONT && w.accent;
      const n = el(`<div class="abs" style="left:0;right:0;${posY(P.y ?? 0.4)}text-align:center;font-size:${size * (ser ? 1.15 : 1)}px;line-height:1;
        ${ser ? AFONT : `${SANS}letter-spacing:-0.035em;`}
        color:${w.accent ? ACC : TH.plainColor};text-shadow:${w.accent ? CSHADOW : SHADOW};visibility:hidden">${ser ? esc(w.text) : CASE(esc(w.text))}</div>`);
      root.appendChild(n);
      tl.set(n, { visibility: "visible" }, w.start);
      if (T) tl.fromTo(n, { scale: 1.35, yPercent: -50, filter: `blur(${12 * s}px)`, opacity: 0 },
        { scale: 1, yPercent: -50, filter: "blur(0px)", opacity: 1, duration: SP(0.2), ease: E.word }, w.start);
      else tl.fromTo(n, { yPercent: -30, opacity: 0 }, { yPercent: -50, opacity: 1, duration: SP(0.24), ease: E.word }, w.start);
      tl.set(n, { visibility: "hidden" }, end);
    });
  };

  // ---------------------------------------------------------------- Subtitles
  // P.chunks = [{text, start, end, highlight?}] in seconds from the clip start; P.hide = [[a, b], ...]
  // (times when another text graphic is on screen: subtitles step aside there)
  B.Subtitles = () => {
    const size = BASE * (P.scale || 0.95);
    const hide = P.hide || [];
    const covered = (a, b) => hide.some(([x, y]) => a < y && b > x);
    (P.chunks || []).forEach((c) => {
      if (covered(c.start + 0.05, c.end - 0.05)) return;
      const boxed = TH.box !== "none" && P.boxed !== false;
      const n = el(`<div class="abs" style="left:0;right:0;${posY(P.y ?? 0.3)}display:flex;justify-content:center;visibility:hidden">
        <div class="sb" style="max-width:${W * 0.84}px;${boxed ? `padding:${size * 0.18}px ${size * 0.42}px;${boxCss(TH.radius * s)}` : `color:${TH.plainColor};text-shadow:${SHADOW};`}
          ${SANS}font-size:${size}px;line-height:1.1;text-align:center;letter-spacing:${TH.tracking}em">${words(c.text, c.highlight)}</div></div>`);
      root.appendChild(n);
      tl.set(n, { visibility: "visible" }, c.start);
      const ws = n.querySelectorAll(".w");
      const per = Math.max(0.05, (c.end - c.start) / Math.max(1, ws.length));
      if (P.karaoke !== false && TH.enter !== "typewriter") {  // words light up as they are spoken
        ws.forEach((w, i) => tl.fromTo(w, { opacity: 0.72 }, { opacity: 1, duration: 0.12, ease: "power1.out" }, c.start + i * per));
        tl.fromTo(n.querySelector(".sb"), { scale: 0.94, opacity: 0 }, { scale: 1, opacity: 1, duration: SP(0.18), ease: E.word }, c.start);
      } else enter(ws, c.start, per);
      highlight(n, c.start + 0.1);
      tl.set(n, { visibility: "hidden" }, c.end);
    });
  };

  // --------------------------------------------------------------------- List
  B.List = () => {
    const size = BASE * 0.8, pal = K.colors.palette || [ACC];
    const from = P.from || "right";
    const wrap = el(`<div class="abs" style="left:0;right:0;${posY(P.y ?? 0.4)}display:flex;flex-direction:column;align-items:${align};${leftPad}gap:${size * 0.32}px"></div>`);
    root.appendChild(wrap);
    P.items.forEach((it, i) => {
      const c = TH.highlight === "box" || P.colored === false ? ACC : (it.color || pal[i % pal.length]);
      const icon = it.icon ? esc(it.icon) : (P.numbered ? String(i + 1) : (T ? "✓" : ""));
      const n = el(`<div class="it" style="display:flex;align-items:center;gap:${size * 0.45}px;min-width:${W * 0.5}px;max-width:${W * 0.86}px;padding:${size * 0.32}px ${size * 0.6}px ${size * 0.32}px ${size * 0.36}px;${boxCss(TH.radius * s)};
        ${SANS}font-size:${size}px;letter-spacing:-0.015em">
        <span class="ic" style="flex:none;width:${size * 1.25}px;height:${size * 1.25}px;border-radius:${TH.radius > 16 ? 999 : 10 * s}px;background:${icon ? c : "transparent"};color:${lum(c) > 0.6 ? "#111" : "#fff"};
          display:flex;align-items:center;justify-content:center;font-size:${size * 0.8}px;font-weight:800;${!icon ? `border:${3 * s}px solid ${c}` : ""}">${icon}</span>
        <span class="tx">${words(it.text, it.highlight)}</span></div>`);
      wrap.appendChild(n);
      const t = it.start ?? i * 0.35, dx = from === "left" ? -1 : from === "right" ? 1 : 0;
      tl.fromTo(n, { x: dx * 80 * s, y: dx ? 0 : 40 * s, opacity: 0, filter: T ? `blur(${10 * s}px)` : "blur(0px)" },
        { x: 0, y: 0, opacity: 1, filter: "blur(0px)", duration: SP(0.42), ease: E.obj }, t);
      tl.from(n.querySelector(".ic"), { scale: 0, rotate: T ? -40 : 0, duration: SP(0.32), ease: E.word }, t + 0.12);
      enter(n.querySelectorAll(".w"), t + 0.1, 0.04);
      highlight(n, t + 0.35);
    });
    outro(wrap);
  };

  // ---------------------------------------------------------------- ImageCard
  B.ImageCard = () => {
    const w = W * (P.w || 0.62), x = P.x ?? 0.5, y = P.y ?? 0.6;
    const kind = P.frame && !["card", "polaroid", "phone"].includes(P.frame) ? P.frame : (P.frame === "polaroid" ? "sticker" : TH.image);
    const tilt = P.tilt || TH.imageTilt;
    const frame = kind === "sticker" ? `border:${12 * s}px solid #fff;border-radius:${22 * s}px;box-shadow:0 ${26 * s}px ${60 * s}px rgba(0,0,0,.5)`
      : kind === "round" ? `border-radius:999px;box-shadow:0 ${24 * s}px ${60 * s}px rgba(0,0,0,.4),0 0 0 ${4 * s}px ${ACC}`
      : kind === "none" ? "" : `border-radius:${(TH.radius + 2) * s}px;box-shadow:0 ${24 * s}px ${60 * s}px rgba(0,0,0,.35),0 0 0 ${1 * s}px rgba(255,255,255,.18)`;
    const capLight = TH.highlight !== "box";
    const cap = P.caption ? `<div class="cap" style="position:absolute;left:50%;bottom:${-28 * s}px;transform:translate(-50%,0) rotate(${-TH.stickerTilt}deg);white-space:nowrap;
        ${SANS}font-size:${BASE * 0.55}px;padding:${BASE * 0.16}px ${BASE * 0.42}px;border-radius:${TH.radius > 16 ? 999 : 12 * s}px;
        background:${capLight ? "#fff" : ACC};color:${capLight ? "#16161a" : onAcc};box-shadow:0 ${10 * s}px ${26 * s}px rgba(0,0,0,.3)">${CASE(esc(P.caption))}</div>` : "";
    const wrap = el(`<div class="abs" style="left:${x * 100}%;top:${(1 - y) * 100}%;width:${w}px;transform:translate(-50%,-50%)">
      <div class="card" style="position:relative;transform:rotate(${tilt}deg)">
        <div class="ph" style="overflow:hidden;${frame};aspect-ratio:${kind === "round" ? "1/1" : (P.aspect || "4/3")};background:#222">
          <img src="${P.src}" style="width:100%;height:100%;object-fit:cover;display:block" /></div>${cap}</div></div>`);
    root.appendChild(wrap);
    const card = wrap.querySelector(".card"), img = wrap.querySelector("img");
    if (T) tl.fromTo(card, { scale: 0.62, rotate: tilt - 9, opacity: 0 }, { scale: 1, rotate: tilt, opacity: 1, duration: SP(0.44), ease: E.obj }, 0);
    else tl.fromTo(card, { y: 40 * s, scale: 0.95, opacity: 0 }, { y: 0, scale: 1, opacity: 1, duration: SP(0.52), ease: E.obj }, 0);
    tl.fromTo(img, { scale: 1.14 }, { scale: 1, duration: SP(0.9), ease: E.word }, 0);  // settles once, then the picture stays still
    if (P.floatPx > 0) tl.to(card, { y: -P.floatPx * s, duration: Math.max(0.5, D / 2), ease: "sine.inOut", yoyo: true, repeat: 1 }, 0.6);
    const c = wrap.querySelector(".cap");
    if (c) tl.from(c, { scale: 0, opacity: 0, duration: SP(0.32), ease: E.word }, T ? 0.3 : 0.38);
    outro(wrap);
  };

  (B[P.template] || B.Caption)();
  if ((P.fx || []).length) window.MotionFX({ P, stage: root, tl, W, H, D, s, accent: ACC, full: P.template === "TitleCard" }).apply(P.fx);
  window.__timelines["main"] = tl;
  tl.seek(0);
})();
