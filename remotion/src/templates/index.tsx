import React from "react";
import { AbsoluteFill, Easing, Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import {
  alpha, applyCase, BaseProps, calmSpring, EASE_IN, EASE_OUT, EASE_OUT_EXPO, enterExit, fontCss, luminance, sec,
  surfaceCss, SurfaceStyle, textOn, tween, useBrandFonts, useFloat, useIn, useOut, Words,
} from "../core";

const scale = (w: number) => w / 1080;

// ---------------------------------------------------------------- Caption
export type CaptionProps = BaseProps & {
  text: string;
  highlight?: string[];
  highlightStyle?: "color" | "marker" | "underline";
  style?: SurfaceStyle;
  fill?: string;
  textColor?: string;
  y?: number; // 0 bottom .. 1 top (center of the block)
  x?: number;
  sizePx?: number;
  floatPx?: number;
  wordByWord?: boolean;
  maxWidth?: number; // fraction of width
  icon?: string; // emoji or short glyph before the text
};

export const Caption: React.FC<CaptionProps> = (p) => {
  const { kit, width, height } = p;
  useBrandFonts(kit, p.fontFaces);
  const s = scale(width);
  const style = p.style ?? "pill";
  const pin = useIn(kit, 0, "premium");
  const pout = useOut(kit);
  const fl = useFloat(p.floatPx ?? 0);
  const size = (p.sizePx ?? kit.text.size_px) * s;
  const words = p.text.split(/\s+/).length;
  const multiline = words > 5;
  const y = p.y ?? kit.layout.caption_y;
  return (
    <AbsoluteFill>
      <div
        style={{
          position: "absolute",
          left: (p.x ?? 0.5) * width - width / 2,
          width,
          top: `${(1 - y) * 100}%`,
          transform: `translateY(-50%) translateY(${fl}px)`,
          display: "flex",
          justifyContent: "center",
        }}
      >
        <div style={{ maxWidth: width * (p.maxWidth ?? 1 - 2 * kit.layout.safe_x), filter: style !== "plain" && kit.shape.shadow > 0 && style !== "glass" ? `drop-shadow(0 ${14 * s}px ${22 * s}px ${alpha("#000000", kit.shape.shadow * 0.8 * (1 - pout))})` : undefined }}>
        <div
          style={{
            ...surfaceCss(kit, style, s, multiline, p.fill),
            ...enterExit(kit, pin, pout, { scaleFrom: style === "plain" ? 1 : 0.97, blur: 0, distance: 18 * s }),
            clipPath: style === "plain" ? undefined
              : `inset(0 ${((1 - pin) * 50).toFixed(3)}% 0 ${((1 - pin) * 50).toFixed(3)}% round ${style === "glass" || multiline ? kit.shape.card_radius_px * s : 999}px)`,
            padding: style === "plain" ? 0 : `${kit.shape.pad_y_px * s}px ${kit.shape.pad_x_px * s}px`,
            display: "flex",
            alignItems: "center",
            gap: size * 0.35,
            textShadow: style === "plain" ? `0 ${3 * s}px ${14 * s}px ${alpha("#000000", 0.45)}` : undefined,
          }}
        >
          {p.icon ? <span style={{ fontSize: size * 0.95, lineHeight: 1 }}>{p.icon}</span> : null}
          <Words kit={kit} text={p.text} start={style === "plain" ? 0 : Math.round(0.12 * p.fps)} highlight={p.highlight} highlightStyle={p.highlightStyle}
            color={p.textColor ?? textOn(kit, style, p.fill)} size={size} wordByWord={p.wordByWord ?? true} />
        </div>
        </div>
      </div>
    </AbsoluteFill>
  );
};

// --------------------------------------------------------------- Headline
export type HeadlineProps = BaseProps & {
  lead: string;
  keyword: string;
  keywordSec?: number;
  y?: number;
  keyScale?: number;
  keyColor?: string;
  keyFont?: "display" | "sans";
  leadColor?: string;
  italicKey?: boolean;
};

export const Headline: React.FC<HeadlineProps> = (p) => {
  const { kit, width, fps } = p;
  useBrandFonts(kit, p.fontFaces);
  const frame = useCurrentFrame();
  const s = scale(width);
  const lead = (kit.text.size_px * 0.75) * s;
  const keyF = kit.fonts[p.keyFont ?? "display"];
  const kStart = sec(p.keywordSec ?? 0.35, fps);
  const kp = tween(frame, fps, kStart / fps, 0.9, EASE_OUT_EXPO);
  const kop = tween(frame, fps, kStart / fps, 0.4, EASE_OUT);
  const out = useOut(kit);
  const kw = applyCase(p.keyword, kit.text.case);
  const keySize = Math.min(lead * (p.keyScale ?? 6), (width * 0.92) / Math.max(1, kw.length * 0.55));
  const leadColor = p.leadColor ?? (luminance(kit.colors.background) > 0.55 ? kit.colors.text_dark : kit.colors.text);
  const settle = 0.05 * (1 - kp) - 0.025;
  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", left: 0, right: 0, top: `${(1 - (p.y ?? 0.78)) * 100}%`, transform: "translateY(-50%)", display: "flex", flexDirection: "column", alignItems: "center", opacity: 1 - out, filter: out > 0 ? `blur(${out * 8}px)` : undefined }}>
        <div style={{ maxWidth: width * 0.86 }}>
          <Words kit={kit} text={p.lead} start={0} stagger={2} color={leadColor} size={lead} exit={false} />
        </div>
        <div
          style={{
            ...fontCss(keyF),
            fontStyle: p.italicKey ? "italic" : fontCss(keyF).fontStyle,
            fontSize: keySize,
            lineHeight: 0.95,
            marginTop: lead * 0.1,
            color: p.keyColor ?? kit.colors.accent,
            letterSpacing: `${settle.toFixed(4)}em`,
            whiteSpace: "nowrap",
            overflow: "hidden",
            padding: "0.04em 0.06em 0.12em",
          }}
        >
          <span style={{
            display: "inline-block",
            transform: `translate3d(0, ${((1 - kp) * 100).toFixed(3)}%, 0) scale(${(1.06 - 0.06 * kp).toFixed(5)})`,
            opacity: kop,
            filter: kp < 0.995 ? `blur(${((1 - kp) * 6).toFixed(2)}px)` : undefined,
            textShadow: `0 ${10 * s}px ${40 * s}px ${alpha(p.keyColor ?? kit.colors.accent, 0.3)}`,
          }}>{kw}</span>
        </div>
      </div>
    </AbsoluteFill>
  );
};

// ------------------------------------------------------------------- List
export type ListItem = { text: string; start: number; highlight?: string[]; icon?: string };
export type ListProps = BaseProps & {
  items: ListItem[];
  y?: number; // top of list
  x?: number;
  colored?: boolean;
  from?: "left" | "right" | "up";
  numbered?: boolean;
  sizePx?: number;
  style?: SurfaceStyle;
};

export const List: React.FC<ListProps> = (p) => {
  const { kit, width, fps } = p;
  useBrandFonts(kit, p.fontFaces);
  const frame = useCurrentFrame();
  const s = scale(width);
  const size = (p.sizePx ?? kit.text.size_px * 0.85) * s;
  const out = useOut(kit);
  const align = p.x !== undefined && p.x < 0.4 ? "flex-start" : "center";
  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", left: p.x !== undefined && p.x < 0.4 ? `${p.x * 100}%` : 0, right: align === "center" ? 0 : undefined, top: `${(1 - (p.y ?? 0.7)) * 100}%`, display: "flex", flexDirection: "column", alignItems: align, gap: 18 * s }}>
        {p.items.map((it, i) => {
          const f0 = sec(it.start, fps);
          const ip = tween(frame, fps, f0 / fps, 0.7, EASE_OUT_EXPO);
          const fill = p.colored ?? true ? kit.colors.palette[i % kit.colors.palette.length] : undefined;
          const st: SurfaceStyle = p.style ?? (p.colored ?? true ? "accent" : "pill");
          const myOut = tween(frame, fps, p.durationInFrames / fps - 0.38 - (p.items.length - 1 - i) * 0.05, 0.3, EASE_IN);
          return (
            <div key={i} style={{
              ...surfaceCss(kit, st, s, false, fill),
              ...enterExit(kit, ip, myOut, { from: p.from ?? "right", distance: 70 * s, scaleFrom: 0.98, blur: 3 }),
              padding: `${kit.shape.pad_y_px * s}px ${kit.shape.pad_x_px * s}px`,
              display: "flex", alignItems: "center", gap: size * 0.4,
            }}>
              {p.numbered ? (
                <span style={{ ...fontCss(kit.fonts.sans), fontSize: size * 0.7, width: size * 1.1, height: size * 1.1, borderRadius: 99, display: "grid", placeItems: "center", background: alpha("#FFFFFF", 0.22), color: textOn(kit, st, fill) }}>{i + 1}</span>
              ) : it.icon ? <span style={{ fontSize: size * 0.9 }}>{it.icon}</span> : null}
              <Words kit={kit} text={it.text} start={f0 + Math.round(0.08 * fps)} stagger={1} exit={false} highlight={it.highlight} color={textOn(kit, st, fill)} size={size} />
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};

// ---------------------------------------------------------------- Counter
export type CounterProps = BaseProps & {
  value: number; prefix?: string; suffix?: string; decimals?: number; label?: string;
  countSec?: number; y?: number; color?: string; sizePx?: number; style?: SurfaceStyle;
};

export const Counter: React.FC<CounterProps> = (p) => {
  const { kit, width, fps } = p;
  useBrandFonts(kit, p.fontFaces);
  const frame = useCurrentFrame();
  const s = scale(width);
  const pin = useIn(kit, 0, "smooth");
  const out = useOut(kit);
  const t = interpolate(frame, [2, 2 + sec(p.countSec ?? 1.2, fps)], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.bezier(0.22, 1, 0.36, 1) });
  const v = p.value * t;
  const num = v.toLocaleString("ru-RU", { minimumFractionDigits: p.decimals ?? 0, maximumFractionDigits: p.decimals ?? 0 });
  const size = (p.sizePx ?? kit.text.big_size_px * 0.75) * s;
  const done = 0;
  const labelColor = luminance(kit.colors.background) > 0.55 && (p.style ?? "plain") === "plain" ? kit.colors.text_dark : kit.colors.text;
  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", left: 0, right: 0, top: `${(1 - (p.y ?? 0.62)) * 100}%`, transform: "translateY(-50%)", display: "flex", justifyContent: "center" }}>
        <div style={{ ...surfaceCss(kit, p.style ?? "plain", s, true), ...enterExit(kit, pin, out, { kind: "smooth" }), padding: (p.style ?? "plain") === "plain" ? 0 : `${30 * s}px ${50 * s}px`, display: "flex", flexDirection: "column", alignItems: "center" }}>
          <div style={{ ...fontCss(kit.fonts.sans), fontWeight: 900, fontSize: size, lineHeight: 1, color: p.color ?? kit.colors.accent, fontVariantNumeric: "tabular-nums", transform: `scale(${1 + done})`, textShadow: `0 ${8 * s}px ${30 * s}px ${alpha("#000000", 0.25)}` }}>
            {p.prefix}{num}{p.suffix}
          </div>
          {p.label ? <div style={{ marginTop: 10 * s }}><Words kit={kit} text={p.label} start={8} color={labelColor} size={kit.text.size_px * 0.7 * s} font={kit.fonts.sans_regular} /></div> : null}
        </div>
      </div>
    </AbsoluteFill>
  );
};

// ------------------------------------------------------------- LowerThird
export type LowerThirdProps = BaseProps & { name: string; role: string; y?: number; x?: number };

export const LowerThird: React.FC<LowerThirdProps> = (p) => {
  const { kit, width, fps } = p;
  useBrandFonts(kit, p.fontFaces);
  const frame = useCurrentFrame();
  const s = scale(width);
  const out = useOut(kit);
  const bar = tween(frame, fps, 0, 0.55, EASE_OUT_EXPO);
  const n = tween(frame, fps, 0.12, 0.75, EASE_OUT_EXPO);
  const r = tween(frame, fps, 0.12 + Math.max(0.1, kit.motion.stagger_sec), 0.75, EASE_OUT_EXPO);
  const size = kit.text.size_px * s;
  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", left: `${(p.x ?? kit.layout.safe_x) * 100}%`, top: `${(1 - (p.y ?? 0.2)) * 100}%`, transform: "translateY(-50%)", display: "flex", gap: 16 * s, opacity: 1 - out }}>
        <div style={{ width: 8 * s, borderRadius: 99, background: kit.colors.accent, transformOrigin: "top", transform: `scaleY(${bar})` }} />
        <div style={{ display: "flex", flexDirection: "column", gap: 10 * s, alignItems: "flex-start" }}>
          <div style={{ ...surfaceCss(kit, "pill", s, false), padding: `${kit.shape.pad_y_px * s}px ${kit.shape.pad_x_px * s}px`, clipPath: `inset(0 ${(1 - n) * 100}% 0 0 round ${kit.shape.card_radius_px * s}px)` }}>
            <span style={{ ...fontCss(kit.fonts.sans), fontSize: size, color: textOn(kit, "pill"), whiteSpace: "nowrap", display: "inline-block", transform: `translateX(${(1 - n) * -30 * s}px)` }}>{applyCase(p.name, kit.text.case)}</span>
          </div>
          <div style={{ ...surfaceCss(kit, "accent", s, false), padding: `${kit.shape.pad_y_px * 0.6 * s}px ${kit.shape.pad_x_px * 0.8 * s}px`, clipPath: `inset(0 ${(1 - r) * 100}% 0 0 round ${kit.shape.card_radius_px * s}px)` }}>
            <span style={{ ...fontCss(kit.fonts.sans_regular), fontSize: size * 0.72, color: textOn(kit, "accent"), whiteSpace: "nowrap" }}>{p.role}</span>
          </div>
        </div>
      </div>
    </AbsoluteFill>
  );
};

// --------------------------------------------------------------- BigWord
export type BigWordProps = BaseProps & { text: string; y?: number; color?: string; sizePx?: number; outline?: boolean };

export const BigWord: React.FC<BigWordProps> = (p) => {
  const { kit, width, durationInFrames } = p;
  useBrandFonts(kit, p.fontFaces);
  const frame = useCurrentFrame();
  const s = scale(width);
  const pin = useIn(kit, 0, "smooth");
  const out = useOut(kit);
  const txt = applyCase(p.text, kit.text.case);
  const size = Math.min((p.sizePx ?? kit.text.big_size_px) * s, (width * 0.94) / Math.max(1, txt.length * 0.56));
  const zoom = interpolate(frame, [0, durationInFrames], [1, 1.07]);
  const col = p.color ?? kit.colors.accent;
  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", left: 0, right: 0, top: `${(1 - (p.y ?? 0.72)) * 100}%`, transform: `translateY(-50%) scale(${zoom})`, textAlign: "center" }}>
        <span style={{
          ...fontCss(kit.fonts.display), fontSize: size, lineHeight: 1, whiteSpace: "nowrap",
          color: p.outline ? "transparent" : undefined,
          WebkitTextStroke: p.outline ? `${3 * s}px ${col}` : undefined,
          backgroundImage: p.outline ? undefined : `linear-gradient(180deg, ${col} 0%, ${alpha(col, 0.78)} 100%)`,
          WebkitBackgroundClip: p.outline ? undefined : "text",
          backgroundClip: p.outline ? undefined : "text",
          WebkitTextFillColor: p.outline ? undefined : "transparent",
          display: "inline-block",
          opacity: pin * (1 - out),
          filter: `blur(${(1 - pin) * 24 + out * 10}px) drop-shadow(0 ${12 * s}px ${36 * s}px ${alpha(col, 0.35)})`,
          letterSpacing: `${0.08 * (1 - pin) - 0.02}em`,
        }}>{txt}</span>
      </div>
    </AbsoluteFill>
  );
};

// -------------------------------------------------------------- Brackets
export type BracketsProps = BaseProps & { x?: number; y?: number; w?: number; h?: number; color?: string; label?: string };

export const Brackets: React.FC<BracketsProps> = (p) => {
  const { kit, width, height, fps } = p;
  const frame = useCurrentFrame();
  const s = scale(width);
  const k = tween(frame, fps, 0, 0.6, EASE_OUT_EXPO);
  const out = useOut(kit);
  const W = (p.w ?? 0.45) * width, H = (p.h ?? 0.28) * height;
  const cx = (p.x ?? 0.5) * width, cy = (1 - (p.y ?? 0.62)) * height;
  const g = 1 + 0.25 * (1 - k);
  const arm = Math.min(W, H) * 0.22, t = 7 * s, col = p.color ?? "#FFFFFF";
  const corner = (sx: number, sy: number) => {
    const x = cx + sx * (W / 2) * g, y = cy + sy * (H / 2) * g;
    return <path key={`${sx}${sy}`} d={`M ${x} ${y - sy * arm} L ${x} ${y} L ${x - sx * arm} ${y}`} fill="none" stroke={col} strokeWidth={t} strokeLinecap="round" strokeLinejoin="round" />;
  };
  return (
    <AbsoluteFill style={{ opacity: Math.min(1, k * 2) * (1 - out) }}>
      <svg width={width} height={height} style={{ filter: `drop-shadow(0 0 ${6 * s}px ${alpha("#000000", 0.4)})` }}>
        {corner(-1, -1)}{corner(1, -1)}{corner(-1, 1)}{corner(1, 1)}
      </svg>
    </AbsoluteFill>
  );
};

// ------------------------------------------------------------- ImageCard
export type ImageCardProps = BaseProps & {
  src: string; // file name inside public/ (the renderer copies it there)
  x?: number; y?: number; w?: number; // w = card width as fraction of frame width
  radiusPx?: number; tilt?: number; floatPx?: number; caption?: string; frame?: "card" | "none" | "phone" | "polaroid";
  kenBurns?: boolean;
};

export const ImageCard: React.FC<ImageCardProps> = (p) => {
  const { kit, width, height, fps, durationInFrames } = p;
  useBrandFonts(kit, p.fontFaces);
  const frame = useCurrentFrame();
  const s = scale(width);
  const k = calmSpring(frame, fps, 0, 0.9);
  const out = useOut(kit);
  const fl = useFloat(p.floatPx ?? 6 * s);
  const w = (p.w ?? 0.62) * width;
  const kind = p.frame ?? "card";
  const radius = (p.radiusPx ?? kit.shape.card_radius_px) * s * (kind === "phone" ? 1.6 : 1);
  const zoom = p.kenBurns ?? true ? interpolate(frame, [0, durationInFrames], [1.04, 1.14]) : 1;
  const tilt = (p.tilt ?? 0) * (1 - 0.3 * k);
  const pad = kind === "polaroid" ? 16 * s : kind === "phone" ? 14 * s : 0;
  return (
    <AbsoluteFill>
      <div style={{
        position: "absolute", left: `${(p.x ?? 0.5) * 100}%`, top: `${(1 - (p.y ?? 0.55)) * 100}%`, width: w,
        transform: `translate(-50%, -50%) translateY(${fl + (1 - k) * 60 * s}px) rotate(${tilt}deg) scale(${0.9 + 0.1 * k})`,
        opacity: Math.min(1, k * 1.8) * (1 - out), filter: out > 0 ? `blur(${out * 8}px)` : undefined,
      }}>
        <div style={{
          padding: pad, paddingBottom: kind === "polaroid" ? 60 * s : pad,
          background: kind === "polaroid" ? "#FBFBF8" : kind === "phone" ? "#0B0B0C" : undefined,
          borderRadius: radius + pad,
          boxShadow: `0 ${6 * s}px ${14 * s}px ${alpha("#000000", 0.25)}, 0 ${30 * s}px ${70 * s}px ${alpha("#000000", 0.4)}`,
          border: kind === "phone" ? `${2 * s}px solid ${alpha("#FFFFFF", 0.15)}` : undefined,
        }}>
          <div style={{ borderRadius: radius, overflow: "hidden", aspectRatio: kind === "phone" ? "9 / 19" : undefined }}>
            <Img src={staticFile(p.src)} style={{ display: "block", width: "100%", height: kind === "phone" ? "100%" : "auto", objectFit: "cover", transform: `scale(${zoom})` }} />
          </div>
          {p.caption ? (
            <div style={{ ...fontCss(kit.fonts.sans), fontSize: kit.text.size_px * 0.55 * s, color: kind === "polaroid" ? "#222" : kit.colors.text, textAlign: "center", marginTop: 12 * s }}>{p.caption}</div>
          ) : null}
        </div>
      </div>
    </AbsoluteFill>
  );
};

// ---------------------------------------------------------- BrandBackdrop
export type BackdropProps = BaseProps & { grid?: boolean; vignette?: boolean; glow?: boolean };

/** Full-frame brand background (paper + grid / glow), for a track under a shrunk speaker. */
export const Backdrop: React.FC<BackdropProps> = (p) => {
  const { kit, width } = p;
  const s = scale(width);
  const c = kit.colors;
  const g = 54 * s;
  return (
    <AbsoluteFill style={{ background: c.background }}>
      {p.grid ?? true ? (
        <AbsoluteFill style={{
          backgroundImage: `linear-gradient(${c.grid} ${1.5 * s}px, transparent ${1.5 * s}px), linear-gradient(90deg, ${c.grid} ${1.5 * s}px, transparent ${1.5 * s}px)`,
          backgroundSize: `${g}px ${g}px`, backgroundPosition: "center center",
        }} />
      ) : null}
      {p.glow ? <AbsoluteFill style={{ background: `radial-gradient(60% 40% at 50% 35%, ${alpha(c.accent, 0.25)} 0%, transparent 70%)` }} /> : null}
      {p.vignette ?? true ? <AbsoluteFill style={{ background: `radial-gradient(120% 90% at 50% 45%, transparent 55%, ${alpha("#000000", luminance(c.background) > 0.5 ? 0.08 : 0.45)} 100%)` }} /> : null}
    </AbsoluteFill>
  );
};

// ---------------------------------------------------------------- Stack
// Two-tier label: a caps line on top, then an outlined accent pill that wipes open
// and its text rises inside. Clean, no bounce.
type StackProps = BaseProps & {
  top: string;
  bottom: string;
  y?: number;
  pillColor?: string; // outline / glow colour (default accent)
  gapSec?: number; // delay before the pill
};
export const Stack: React.FC<StackProps> = (p) => {
  const { kit, width, fps } = p;
  useBrandFonts(kit, p.fontFaces);
  const frame = useCurrentFrame();
  const s = scale(width);
  const size = kit.text.size_px * 1.2 * s;
  const acc = p.pillColor ?? kit.colors.accent;
  const g = p.gapSec ?? 0.22;
  const out = useOut(kit);
  const wipe = tween(frame, fps, g, 0.55, EASE_OUT_EXPO);
  const glow = tween(frame, fps, g + 0.2, 0.6, EASE_OUT);
  const caps = (t: string) => t.toUpperCase();
  return (
    <AbsoluteFill>
      <div style={{
        position: "absolute", left: 0, right: 0, top: `${(1 - (p.y ?? 0.42)) * 100}%`,
        display: "flex", flexDirection: "column", alignItems: "center", gap: size * 0.28,
        transform: `translateY(-50%) translate3d(0, ${(-out * 14 * s).toFixed(2)}px, 0)`, opacity: 1 - out,
      }}>
        <Words kit={{ ...kit, text: { ...kit.text, case: "upper" } }} text={caps(p.top)} start={0} stagger={2}
          color={kit.colors.text} size={size} exit={false}
          font={{ family: kit.fonts.sans.family, style: "Bold" }} />
        <div style={{
          border: `${3 * s}px solid ${acc}`,
          borderRadius: 999,
          padding: `${size * 0.16}px ${size * 0.55}px`,
          background: alpha("#000000", 0.55),
          boxShadow: `0 0 ${36 * s * glow}px ${alpha(acc, 0.45 * glow)}, inset 0 0 ${18 * s * glow}px ${alpha(acc, 0.18 * glow)}`,
          clipPath: `inset(0 ${((1 - wipe) * 50).toFixed(3)}% 0 ${((1 - wipe) * 50).toFixed(3)}% round 999px)`,
        }}>
          <Words kit={{ ...kit, text: { ...kit.text, case: "upper" } }} text={caps(p.bottom)} start={Math.round((g + 0.12) * fps)}
            stagger={2} color={acc} size={size} exit={false} font={{ family: kit.fonts.sans.family, style: "Bold" }} />
        </div>
      </div>
    </AbsoluteFill>
  );
};

// ---------------------------------------------------------------- Kinetic
// One word / short chunk at a time, synced to speech. Crisp pop: scale 0.88 -> 1 with
// expo ease, tiny blur, instant hard cut to the next word (no fade mush).
type KineticProps = BaseProps & {
  words: { text: string; start: number; end?: number; accent?: boolean }[]; // seconds
  y?: number;
  sizePx?: number;
};
export const Kinetic: React.FC<KineticProps> = (p) => {
  const { kit, width, fps } = p;
  useBrandFonts(kit, p.fontFaces);
  const frame = useCurrentFrame();
  const t = frame / fps;
  const s = scale(width);
  const size = (p.sizePx ?? kit.text.size_px * 1.9) * s;
  let i = -1;
  p.words.forEach((w, k) => { if (t >= w.start) i = k; });
  if (i < 0) return null;
  const w = p.words[i];
  const endT = w.end ?? (p.words[i + 1]?.start ?? p.durationInFrames / fps);
  if (t > endT) return null;
  const k = tween(frame, fps, w.start, 0.22, EASE_OUT_EXPO);
  const col = w.accent ? kit.colors.accent : kit.colors.text;
  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", left: 0, right: 0, top: `${(1 - (p.y ?? 0.4)) * 100}%`, display: "flex", justifyContent: "center", transform: "translateY(-50%)" }}>
        <div style={{
          ...fontCss({ family: kit.fonts.sans.family, style: "Black" }),
          fontSize: size, color: col, letterSpacing: "-0.03em", lineHeight: 1,
          transform: `translate3d(0, ${((1 - k) * 0.12 * size).toFixed(2)}px, 0) scale(${(0.88 + 0.12 * k).toFixed(4)})`,
          opacity: Math.min(1, k * 2.2),
          filter: k < 0.98 ? `blur(${((1 - k) * 5).toFixed(2)}px)` : undefined,
          textShadow: `0 ${6 * s}px ${24 * s}px ${alpha("#000000", 0.55)}${w.accent ? `, 0 0 ${30 * s}px ${alpha(kit.colors.accent, 0.5)}` : ""}`,
        }}>
          {applyCase(w.text, kit.text.case)}
        </div>
      </div>
    </AbsoluteFill>
  );
};
