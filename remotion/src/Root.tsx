import React from "react";
import { CalculateMetadataFunction, Composition } from "remotion";
import { BaseProps, Kit } from "./core";
import { Backdrop, BigWord, Brackets, Caption, Counter, Headline, ImageCard, Kinetic, List, LowerThird, Stack } from "./templates";
import defaultKit from "./default-kit.json";

// Size, fps and length come from the props the plugin passes for each render.
const meta: CalculateMetadataFunction<BaseProps> = ({ props }) => ({
  width: props.width,
  height: props.height,
  fps: props.fps,
  durationInFrames: Math.max(1, Math.round(props.durationInFrames)),
});

const base: BaseProps = { kit: defaultKit as unknown as Kit, width: 1080, height: 1920, fps: 30, durationInFrames: 90 };

const comps = [
  { id: "Caption", component: Caption, props: { ...base, text: "Don't wait until it's too late", highlight: ["late"] } },
  { id: "Headline", component: Headline, props: { ...base, lead: "Nobody cares what you", keyword: "sell" } },
  { id: "List", component: List, props: { ...base, items: [{ text: "Late payments", start: 0.2 }, { text: "Collections", start: 0.6 }, { text: "Bankruptcy", start: 1.0 }] } },
  { id: "Counter", component: Counter, props: { ...base, value: 12500, prefix: "$", suffix: "+", label: "в месяц" } },
  { id: "LowerThird", component: LowerThird, props: { ...base, name: "Oleksandr", role: "Video editor" } },
  { id: "BigWord", component: BigWord, props: { ...base, text: "Denied" } },
  { id: "Brackets", component: Brackets, props: { ...base } },
  { id: "ImageCard", component: ImageCard, props: { ...base, src: "sample.jpg" } },
  { id: "Stack", component: Stack, props: { ...base, top: "Stronger presence", bottom: "Greater trust" } },
  { id: "Kinetic", component: Kinetic, props: { ...base, words: [{ text: "Just", start: 0 }, { text: "tell", start: 0.35 }, { text: "me", start: 0.6, accent: true }] } },
  { id: "Backdrop", component: Backdrop, props: { ...base } },
] as const;

export const Root: React.FC = () => (
  <>
    {comps.map((c) => (
      <Composition
        key={c.id}
        id={c.id}
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        component={c.component as React.FC<any>}
        defaultProps={c.props}
        calculateMetadata={meta as CalculateMetadataFunction<any>}
        width={1080}
        height={1920}
        fps={30}
        durationInFrames={90}
      />
    ))}
  </>
);
