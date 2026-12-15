// ResolveMotion HyperFrames templates (GSAP). Props come in window.P, brand kit in window.K.
// Each builder fills #root and adds tweens to the master timeline `tl`.
(function () {
  const P = window.P, K = window.K, W = P.width, H = P.height, D = P.duration;
  const s = W / 1080;
  const root = document.getElementById("stage");
  const WEIGHTS = { thin: 100, extralight: 200, light: 300, regular: 400, medium: 500, semibold: 600, bold: 700, extrabold: 800, black: 900, heavy: 900 };
  const fw = (f) => WEIGHTS[String(f.style || "Bold").toLowerCase().replace(/[\s_-]|italic/g, "")] || 700;
  const font = (f) => `font-family:'${f.family}',system-ui,sans-serif;font-weight:${fw(f)};`;
  const rgba = (hex, a) => { const h = hex.replace("#", ""); const n = parseInt(h.length === 3 ? h.split("").map((c) => c + c).join("") : h, 16); return `rgba(${n >> 16 & 255},${n >> 8 & 255},${n & 255},${a})`; };
  const cased = (t) => K.text.case === "upper" ? t.toUpperCase() : K.text.case === "lower" ? t.toLowerCase() : t;
  const el = (html) => { const d = document.createElement("div"); d.innerHTML = html.trim(); return d.firstChild; };
  const clean = (w) => w.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
  const tl = gsap.timeline({ paused: true });
  const posY = (y) => `top:${((1 - y) * 100).toFixed(3)}%;transform:translateY(-50%);`;

  // words wrapped in masks; returns inner spans
  function words(text, opts = {}) {
    const hl = new Set((opts.highlight || []).map(clean));
    return cased(text).split(/\s+/).filter(Boolean).map((w) => {
      const on = hl.has(clean(w));
      return `<span class="m"><span class="w${on ? " hl" : ""}">${on && opts.marker ? `<i class="mk"></i>` : ""}<b>${w}</b></span></span>`;
    }).join(" ");
  }
  function exitAll(target) {
    tl.to(target, { yPercent: -8, opacity: 0, duration: 0.34, ease: "power2.in" }, Math.max(0.5, D - 0.36));
  }
  const rise = (sel, at, stagger = 0.05, dur = 0.85) =>
    tl.from(sel, { yPercent: 115, duration: dur, ease: "expo.out", stagger: { each: stagger, amount: Math.min(0.5, stagger * 12) } }, at);

  const B = {};

  B.Caption = () => {
    const size = (P.sizePx || K.text.size_px) * s, style = P.style || "pill";
    const multi = P.text.split(/\s+/).length > 5;
    const pad = `${K.shape.pad_y_px * s}px ${K.shape.pad_x_px * s}px`;
    const bg = style === "plain" ? "transparent" : style === "accent" ? K.colors.accent : rgba(K.colors.surface, K.colors.surface_opacity);
    const col = style === "accent" ? K.colors.text_dark : K.colors.text;
    const rad = multi ? K.shape.card_radius_px * s : 999;
    const wrap = el(`<div class="abs" style="left:0;right:0;${posY(P.y ?? K.layout.caption_y)}display:flex;justify-content:center">
      <div class="box" style="max-width:${W * (1 - 2 * K.layout.safe_x)}px;padding:${pad};border-radius:${rad}px;background:${bg};
        ${style !== "plain" ? `box-shadow:0 ${14 * s}px ${40 * s}px ${rgba("#000000", K.shape.shadow)};` : ""}
        ${font(K.fonts.sans)}font-size:${size}px;color:${col};text-align:center;line-height:1.15;letter-spacing:-0.012em">
        ${words(P.text, { highlight: P.highlight, marker: (P.highlightStyle || "marker") === "marker" })}</div></div>`);
    root.appendChild(wrap);
    const box = wrap.querySelector(".box");
    if (style !== "plain") tl.fromTo(box, { clipPath: `inset(0 50% 0 50% round ${rad}px)` }, { clipPath: `inset(0 0% 0 0% round ${rad}px)`, duration: 0.7, ease: "expo.out" }, 0);
    rise(wrap.querySelectorAll(".w"), style === "plain" ? 0 : 0.12, 0.045);
    const acc = K.colors.accent;
    wrap.querySelectorAll(".hl").forEach((h, i) => {
      const mk = h.querySelector(".mk");
      if (mk) {
        mk.style.background = acc;
        tl.fromTo(mk, { scaleX: 0 }, { scaleX: 1, duration: 0.55, ease: "power3.inOut" }, 0.55 + i * 0.12);
        tl.to(h.querySelector("b"), { color: K.colors.text_dark, duration: 0.3, ease: "power1.inOut" }, 0.7 + i * 0.12);
      } else tl.to(h.querySelector("b"), { color: acc, duration: 0.4, ease: "power2.out" }, 0.5 + i * 0.1);
    });
    exitAll(wrap);
  };

  B.Headline = () => {
    const lead = (P.leadSize || K.text.size_px * 0.75) * s;
    const kw = cased(P.keyword);
    const key = Math.min(lead * (P.keyScale || 6), (W * 0.9) / Math.max(1, kw.length * 0.56));
    const lum = (h) => { const n = parseInt(h.replace("#", ""), 16); return (0.299 * (n >> 16 & 255) + 0.587 * (n >> 8 & 255) + 0.114 * (n & 255)) / 255; };
    const leadCol = P.leadColor || (lum(K.colors.background) > 0.55 ? K.colors.text_dark : K.colors.text);
    const kf = P.keyFont === "sans" ? K.fonts.sans : K.fonts.display;
    const wrap = el(`<div class="abs" style="left:0;right:0;${posY(P.y ?? 0.78)}text-align:center">
      <div class="lead" style="${font(K.fonts.sans)}font-size:${lead}px;color:${leadCol};letter-spacing:-0.01em">${words(P.lead)}</div>
      <div class="m key" style="${font(kf)}font-size:${key}px;line-height:1.02;color:${P.keyColor || K.colors.accent};padding:0 0.06em 0.1em;letter-spacing:-0.025em">
        <span class="kw" style="display:inline-block">${kw}</span></div></div>`);
    root.appendChild(wrap);
    rise(wrap.querySelectorAll(".lead .w"), 0, 0.05, 0.8);
    const at = P.keywordSec ?? 0.55;
    tl.from(wrap.querySelector(".kw"), { yPercent: 105, scale: 1.04, letterSpacing: "0.06em", duration: 1.1, ease: "expo.out" }, at);
    exitAll(wrap);
  };

  B.Stack = () => {
    const size = K.text.size_px * 1.2 * s, acc = P.pillColor || K.colors.accent;
    const wrap = el(`<div class="abs" style="left:0;right:0;${posY(P.y ?? 0.42)}display:flex;flex-direction:column;align-items:center;gap:${size * 0.28}px;${font({ family: K.fonts.sans.family, style: "Bold" })}font-size:${size}px;text-transform:uppercase">
      <div class="top" style="color:${K.colors.text};letter-spacing:0.01em">${words(P.top)}</div>
      <div class="pill" style="border:${3 * s}px solid ${acc};border-radius:999px;padding:${size * 0.16}px ${size * 0.55}px;background:rgba(0,0,0,.55);color:${acc}">${words(P.bottom)}</div></div>`);
    root.appendChild(wrap);
    rise(wrap.querySelectorAll(".top .w"), 0, 0.06);
    const g = P.gapSec ?? 0.25, pill = wrap.querySelector(".pill");
    tl.fromTo(pill, { clipPath: "inset(0 50% 0 50% round 999px)" }, { clipPath: "inset(0 0% 0 0% round 999px)", duration: 0.75, ease: "expo.out" }, g);
    tl.fromTo(pill, { boxShadow: `0 0 0px ${rgba(acc, 0)}` }, { boxShadow: `0 0 ${40 * s}px ${rgba(acc, 0.45)}`, duration: 0.8, ease: "power2.out" }, g + 0.2);
    rise(pill.querySelectorAll(".w"), g + 0.12, 0.06);
    exitAll(wrap);
  };

  B.Kinetic = () => {
    const size = (P.sizePx || K.text.size_px * 1.9) * s;
    P.words.forEach((w, i) => {
      const end = w.end ?? (P.words[i + 1]?.start ?? D);
      const n = el(`<div class="abs" style="left:0;right:0;${posY(P.y ?? 0.4)}text-align:center;${font({ family: K.fonts.sans.family, style: "Black" })}font-size:${size}px;line-height:1;letter-spacing:-0.03em;
        color:${w.accent ? K.colors.accent : K.colors.text};text-shadow:0 ${6 * s}px ${24 * s}px rgba(0,0,0,.5);visibility:hidden">${cased(w.text)}</div>`);
      root.appendChild(n);
      tl.set(n, { visibility: "visible" }, w.start);
      tl.fromTo(n, { scale: 0.86, yPercent: -40, filter: "blur(6px)", opacity: 0 },
        { scale: 1, yPercent: -50, filter: "blur(0px)", opacity: 1, duration: 0.28, ease: "expo.out" }, w.start);
      tl.set(n, { visibility: "hidden" }, end);
    });
  };

  B.List = () => {
    const size = K.text.size_px * 0.9 * s, pal = K.colors.palette || [K.colors.accent];
    const wrap = el(`<div class="abs" style="left:0;right:0;${posY(P.y ?? 0.62)}display:flex;flex-direction:column;align-items:center;gap:${size * 0.3}px"></div>`);
    root.appendChild(wrap);
    P.items.forEach((it, i) => {
      const c = it.color || pal[i % pal.length];
      const n = el(`<div class="it" style="background:${c};border-radius:999px;padding:${size * 0.2}px ${size * 0.6}px;${font(K.fonts.sans)}font-size:${size}px;color:#fff;box-shadow:0 ${10 * s}px ${30 * s}px rgba(0,0,0,.3)">${words(it.text)}</div>`);
      wrap.appendChild(n);
      const t = it.start ?? i * 0.35;
      tl.fromTo(n, { clipPath: "inset(0 50% 0 50% round 999px)", y: 24 * s }, { clipPath: "inset(0 0% 0 0% round 999px)", y: 0, duration: 0.7, ease: "expo.out" }, t);
      rise(n.querySelectorAll(".w"), t + 0.1, 0.05, 0.75);
    });
    exitAll(wrap);
  };

  (B[P.template] || B.Caption)();
  window.__timelines["main"] = tl;
  tl.seek(0);
})();
