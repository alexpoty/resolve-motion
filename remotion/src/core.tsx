import React, { useEffect, useState } from "react";
import {
  staticFile,
  continueRender,
  delayRender,
  Easing,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

// ------------------------------------------------------------------ brand
export type Font = { family: string; style: string };
export type Kit = {
  name: string;
  fonts: { sans: Font; sans_regular: Font; display: Font };
  colors: {
    background: string;
    grid: string;
    surface: string;
    surface_opacity: number;
    text: string;
    text_dark: string;
    accent: string;
    accent2?: string;
    palette: string[];
    alert?: string;
  };
  shape: {
    pill_radius: number;
    card_radius_px: number;
    pad_x_px: number;
    pad_y_px: number;
    border_px: number;
    border_color: string;
    shadow: number;
  };
  text: { size_px: number; big_size_px: number; case: "as_is" | "upper" | "lower"; tracking: number };
  motion: { in: "premium" | "spring" | "smooth" | "slide_up" | "fade"; out: "fade" | "slide_down" | "shrink"; in_frames: number; out_frames: number; stagger_sec: number };
  layout: { caption_y: number; safe_x: number };
};

export type FontFaceDef = { family: string; src: string; weight: string; style: string; unicodeRange?: string | null };

export type BaseProps = {
  kit: Kit;
  fontFaces?: FontFaceDef[];
  width: number;
  height: number;
  fps: number;
  durationInFrames: number;
};

const WEIGHTS: [RegExp, number][] = [
  [/thin|hairline/i, 100],
  [/extra ?light|ultra ?light/i, 200],
  [/light/i, 300],
  [/medium/i, 500],
  [/semi ?bold|demi/i, 600],
  [/extra ?bold|ultra ?bold/i, 800],
  [/black|heavy/i, 900],
  [/bold/i, 700],
];

export const fontCss = (f: Font): React.CSSProperties => {
  const w = WEIGHTS.find(([re]) => re.test(f.style))?.[1] ?? 400;
  return {
    fontFamily: `"${f.family}", "Helvetica Neue", Helvetica, Arial, sans-serif`,
    fontWeight: w,
    fontStyle: /italic|oblique/i.test(f.style) ? "italic" : "normal",
    fontStretch: /condensed/i.test(f.style) ? "condensed" : "normal",
  };
};

export const applyCase = (s: string, c: Kit["text"]["case"]) =>
  c === "upper" ? s.toUpperCase() : c === "lower" ? s.toLowerCase() : s;

/** Loads brand fonts: installed system fonts work as is; others are fetched from Google Fonts. */
export const useBrandFonts = (kit: Kit, faces: FontFaceDef[] = []) => {
  const [handle] = useState(() => delayRender("brand fonts", { timeoutInMilliseconds: 20000 }));
  useEffect(() => {
    if (faces.length) {
      // fonts the plugin already downloaded into public/fonts
      Promise.all(faces.map(async (f) => {
        const ff = new FontFace(f.family, `url(${staticFile(f.src)}) format("woff2")`, {
          weight: f.weight, style: f.style, ...(f.unicodeRange ? { unicodeRange: f.unicodeRange } : {}),
        });
        try { (document.fonts as unknown as { add: (f: FontFace) => void }).add(await ff.load()); } catch { /* keep going with fallbacks */ }
      })).finally(() => continueRender(handle));
      return;
    }
    const fams = Array.from(new Set([kit.fonts.sans.family, kit.fonts.sans_regular.family, kit.fonts.display.family]));
    const tasks = fams.map(async (fam) => {
      if (document.fonts.check(`16px "${fam}"`) && (await isInstalled(fam))) return;
      const id = "gf-" + fam.replace(/\W+/g, "-");
      if (!document.getElementById(id)) {
        const link = document.createElement("link");
        link.id = id;
        link.rel = "stylesheet";
        link.href = `https://fonts.googleapis.com/css2?family=${encodeURIComponent(fam)}:ital,wght@0,100..900;1,100..900&display=block`;
        document.head.appendChild(link);
        await new Promise((r) => { link.onload = r; link.onerror = r; setTimeout(r, 6000); });
      }
      await Promise.all([400, 500, 700, 900].map((w) => document.fonts.load(`${w} 40px "${fam}"`).catch(() => null)));
    });
    Promise.all(tasks).finally(() => continueRender(handle));
  }, [handle, kit, faces]);
};

const isInstalled = async (fam: string) => {
  // a font is "installed" if text measured with it differs from the fallback
  const c = document.createElement("canvas").getContext("2d")!;
  const probe = "mmmmmmmmmmlli1WQ@#";
  c.font = `72px monospace`;
  const base = c.measureText(probe).width;
  c.font = `72px "${fam}", monospace`;
  return Math.abs(c.measureText(probe).width - base) > 0.5;
};

export const alpha = (hex: string, a: number) => {
  let h = hex.replace("#", "");
  if (h.length === 3) h = h.split("").map((x) => x + x).join("");
  const n = parseInt(h, 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
};

export const luminance = (hex: string) => {
  let h = hex.replace("#", "");
  if (h.length === 3) h = h.split("").map((x) => x + x).join("");
  const n = parseInt(h, 16);
  return (0.299 * ((n >> 16) & 255) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255)) / 255;
};

// --------------------------------------------------------------- motion
// Premium feel: short distances, quint/expo ease-out, masked reveals, no bounce.
// All timings are in seconds so they look the same at 24, 25, 30 or 60 fps.
export const sec = (s: number, fps: number) => Math.round(s * fps);

export const EASE_OUT = Easing.bezier(0.25, 1, 0.5, 1); // easeOutQuart (gentle start)
export const EASE_OUT_EXPO = Easing.bezier(0.22, 1, 0.36, 1); // quint: no first-frame jump
export const EASE_IN = Easing.bezier(0.64, 0, 0.78, 0); // easeInQuint
export const EASE_IN_OUT = Easing.bezier(0.83, 0, 0.17, 1);

const DUR = { premium: 0.62, smooth: 0.7, slide_up: 0.6, fade: 0.45, spring: 0.7 } as const;

/** progress 0..1 between t0 and t0+dur seconds (in frames of the current composition) */
export const useTween = (startSec: number, durSec: number, easing = EASE_OUT) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return interpolate(frame / fps, [startSec, startSec + durSec], [0, 1], {
    extrapolateLeft: "clamp", extrapolateRight: "clamp", easing,
  });
};

export const tween = (frame: number, fps: number, startSec: number, durSec: number, easing = EASE_OUT) =>
  interpolate(frame / fps, [startSec, startSec + durSec], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing });

/** Critically damped spring (no overshoot) for things that should feel physical but calm. */
export const calmSpring = (frame: number, fps: number, startSec: number, durSec = 0.7) =>
  spring({ frame: frame - startSec * fps, fps, durationInFrames: Math.round(durSec * fps), config: { damping: 200 } });

export const inDuration = (kit: Kit) => DUR[(kit.motion.in as keyof typeof DUR)] ?? DUR.premium;

/** 0..1 entrance progress, kit-driven feel. startFrame kept for compatibility (frames). */
export const useIn = (kit: Kit, startFrame: number, override?: Kit["motion"]["in"]) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const kind = override ?? kit.motion.in;
  const d = DUR[(kind as keyof typeof DUR)] ?? DUR.premium;
  if (kind === "spring") return calmSpring(frame, fps, startFrame / fps, d);
  return tween(frame, fps, startFrame / fps, d, kind === "fade" ? Easing.bezier(0.33, 1, 0.68, 1) : EASE_OUT);
};

/** 0..1 exit progress (1 = gone), fast ease-in during the last ~0.35 s. */
export const useOut = (kit: Kit, endFrame?: number) => {
  const frame = useCurrentFrame();
  const { durationInFrames, fps } = useVideoConfig();
  const end = (endFrame ?? durationInFrames) / fps;
  const d = Math.max(0.25, Math.min(0.45, kit.motion.out_frames / fps * 1.6));
  return interpolate(frame / fps, [end - d, end], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: EASE_IN });
};

/** Container entrance/exit: rise + fade + tiny scale, optional slide from a side. */
export const enterExit = (
  kit: Kit,
  p: number,
  o: number,
  opts: { from?: "up" | "down" | "left" | "right" | "none"; distance?: number; scaleFrom?: number; blur?: number; kind?: Kit["motion"]["in"] } = {},
): React.CSSProperties => {
  const d = opts.distance ?? 26;
  const from = opts.from ?? "up";
  const dx = from === "left" ? -d : from === "right" ? d : 0;
  const dy = from === "up" ? d : from === "down" ? -d : 0;
  const scaleFrom = opts.scaleFrom ?? 0.96;
  const blur = (opts.blur ?? 4) * (1 - p) + 4 * o;
  const scale = (scaleFrom + (1 - scaleFrom) * p) * (kit.motion.out === "shrink" ? 1 - 0.06 * o : 1);
  const outY = kit.motion.out === "slide_down" ? 18 * o : -10 * o;
  return {
    opacity: Math.min(1, p * 1.25) * (1 - o),
    transform: `translate3d(${(dx * (1 - p)).toFixed(3)}px, ${(dy * (1 - p) + outY).toFixed(3)}px, 0) scale(${scale.toFixed(5)})`,
    filter: blur > 0.15 ? `blur(${blur.toFixed(2)}px)` : undefined,
    willChange: "transform, opacity",
  };
};

export const useFloat = (px: number, period = 3.2) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return px ? Math.sin((frame / fps / period) * Math.PI * 2) * px : 0;
};

// -------------------------------------------------------------- surfaces
export type SurfaceStyle = "pill" | "accent" | "glass" | "plain" | "outline";

export const surfaceCss = (kit: Kit, style: SurfaceStyle, s: number, multiline: boolean, fill?: string): React.CSSProperties => {
  const c = kit.colors;
  const sh = kit.shape;
  const radius = multiline || sh.pill_radius < 1 ? sh.card_radius_px * s * (sh.pill_radius < 1 && !multiline ? Math.max(0.3, sh.pill_radius) * 2 : 1) : 999;
  const shadow = sh.shadow > 0
    ? `0 ${4 * s}px ${10 * s}px ${alpha("#000000", sh.shadow * 0.45)}, 0 ${18 * s}px ${40 * s}px ${alpha("#000000", sh.shadow * 0.7)}`
    : undefined;
  const border = sh.border_px ? `${sh.border_px * s}px solid ${sh.border_color}` : undefined;
  switch (style) {
    case "plain":
      return {};
    case "accent":
      return { background: fill ?? c.accent, borderRadius: radius, boxShadow: shadow };
    case "outline":
      return { border: `${Math.max(2, sh.border_px || 3) * s}px solid ${fill ?? c.accent}`, borderRadius: radius };
    case "glass":
      return {
        background: `linear-gradient(160deg, ${alpha("#FFFFFF", 0.22)} 0%, ${alpha("#FFFFFF", 0.08)} 55%, ${alpha("#FFFFFF", 0.12)} 100%)`,
        border: `${1.5 * s}px solid ${alpha("#FFFFFF", 0.32)}`,
        borderRadius: Math.min(radius, sh.card_radius_px * s * 1.2),
        boxShadow: `inset 0 ${1 * s}px 0 ${alpha("#FFFFFF", 0.35)}, 0 ${20 * s}px ${50 * s}px ${alpha("#000000", 0.35)}`,
      };
    default:
      return { background: alpha(fill ?? c.surface, c.surface_opacity), borderRadius: radius, boxShadow: shadow, border };
  }
};

export const textOn = (kit: Kit, style: SurfaceStyle, fill?: string) => {
  if (style === "accent") return luminance(fill ?? kit.colors.accent) > 0.6 ? kit.colors.text_dark : "#FFFFFF";
  if (style === "plain") return luminance(kit.colors.background) > 0.55 ? kit.colors.text_dark : kit.colors.text;
  if (style === "glass") return "#FFFFFF";
  return luminance(fill ?? kit.colors.surface) > 0.6 ? kit.colors.text_dark : kit.colors.text;
};

const clean = (w: string) => w.toLowerCase().replace(/[.,!?:;«»"“”()]/g, "");

/**
 * Text that reveals word by word from under a mask (each word rises out of its own
 * clipped line box), with a soft opacity ramp. Highlights: accent color, a marker that
 * sweeps in behind the word, or an underline that draws on. Exit: words lift out.
 */
export const Words: React.FC<{
  kit: Kit;
  text: string;
  start: number; // frames
  stagger?: number; // frames between words (kept for API); converted to seconds
  highlight?: string[];
  highlightStyle?: "color" | "marker" | "underline";
  color: string;
  accent?: string;
  font?: Font;
  size: number;
  align?: "center" | "left";
  lineHeight?: number;
  wordByWord?: boolean;
  exit?: boolean;
}> = ({ kit, text, start, stagger = 2, highlight = [], highlightStyle = "color", color, accent, font, size, align = "center", lineHeight = 1.14, wordByWord = true, exit = true }) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const hl = new Set(highlight.map(clean));
  const words = applyCase(text, kit.text.case).split(/\s+/).filter(Boolean);
  const acc = accent ?? kit.colors.accent;
  const t0 = start / fps;
  const step = Math.min(0.07, Math.max(0.035, (stagger / 30) * 0.9)); // seconds between words
  const total = Math.max(1, words.length - 1) * step;
  const stepClamped = total > 0.6 ? 0.6 / Math.max(1, words.length - 1) : step; // long lines stay quick
  const end = durationInFrames / fps;
  const outD = 0.32;
  return (
    <div
      style={{
        ...fontCss(font ?? kit.fonts.sans),
        fontSize: size,
        lineHeight,
        color,
        letterSpacing: `${(kit.text.tracking - 1) * 0.05 - 0.012}em`,
        display: "flex",
        flexWrap: "wrap",
        justifyContent: align === "center" ? "center" : "flex-start",
        columnGap: size * 0.25,
        rowGap: 0,
        fontKerning: "normal",
        textRendering: "geometricPrecision",
        WebkitFontSmoothing: "antialiased",
      }}
    >
      {words.map((w, i) => {
        const ws = t0 + (wordByWord ? i * stepClamped : 0);
        const p = tween(frame, fps, ws, 0.55, EASE_OUT_EXPO);
        const op = tween(frame, fps, ws, 0.32, Easing.bezier(0.33, 1, 0.68, 1));
        const wo = exit ? tween(frame, fps, end - outD - (words.length - 1 - i) * 0.012, outD, EASE_IN) : 0;
        const isHl = hl.has(clean(w));
        const mk = isHl ? tween(frame, fps, ws + 0.18, 0.5, EASE_IN_OUT) : 0;
        const textColor = isHl && highlightStyle === "color" ? acc
          : isHl && highlightStyle === "marker" ? (luminance(acc) > 0.6 ? kit.colors.text_dark : "#FFFFFF") : color;
        const colorNow = isHl && highlightStyle === "marker" ? mixColor(color, textColor, mk) : isHl && highlightStyle === "color" ? mixColor(color, acc, tween(frame, fps, ws + 0.1, 0.4)) : textColor;
        return (
          <span key={i} style={{ position: "relative", isolation: "isolate", display: "inline-block", padding: isHl && highlightStyle === "marker" ? "0 0.14em" : undefined }}>
            {isHl && highlightStyle === "marker" ? (
              <span style={{ position: "absolute", left: 0, right: 0, top: "0.06em", bottom: "0.02em", background: acc, borderRadius: size * 0.14, transformOrigin: "left center", transform: `scaleX(${mk.toFixed(4)})`, zIndex: -1, opacity: 1 - wo }} />
            ) : null}
            {/* mask: the line box clips the word while it rises in / lifts out */}
            <span style={{ display: "inline-block", overflow: "hidden", padding: "0.08em 0.02em 0.14em", margin: "-0.08em -0.02em -0.14em", verticalAlign: "top" }}>
              <span style={{
                display: "inline-block",
                transform: `translate3d(0, ${((1 - p) * 105 - wo * 105).toFixed(3)}%, 0)`,
                opacity: op * (1 - wo * 0.6),
                color: colorNow,
                willChange: "transform",
              }}>{w}</span>
            </span>
            {isHl && highlightStyle === "underline" ? (
              <span style={{ position: "absolute", left: 0, right: 0, bottom: -size * 0.05, height: Math.max(2, size * 0.08), background: acc, borderRadius: 99, transformOrigin: "left", transform: `scaleX(${(mk * (1 - wo)).toFixed(4)})` }} />
            ) : null}
          </span>
        );
      })}
    </div>
  );
};

const hexToRgb = (hex: string) => {
  let h = hex.replace("#", "");
  if (h.length === 3) h = h.split("").map((x) => x + x).join("");
  const n = parseInt(h, 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
};
export const mixColor = (a: string, b: string, t: number) => {
  if (!a.startsWith("#") || !b.startsWith("#")) return t < 0.5 ? a : b;
  const A = hexToRgb(a), B = hexToRgb(b);
  return `rgb(${A.map((v, i) => Math.round(v + (B[i] - v) * t)).join(",")})`;
};

export const Frame: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <div style={{ position: "absolute", inset: 0, overflow: "hidden" }}>{children}</div>
);
