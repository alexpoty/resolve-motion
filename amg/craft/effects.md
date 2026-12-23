# Effects

An effect is punctuation: it marks the one moment that matters. Good editing has long calm stretches and a few hits. If the
viewer notices the effect before the meaning, take it out.

How many
- 2-4 effect moments per minute, never two in a row, never on every cut. Interviews, medical and sad topics: 0-2, only push, focus, bw.
- One main effect per moment. A combo is one main and one or two quiet helpers within the same 0.3 s (push + rgb; shake + flash 0.5).
- The effect starts on the spoken word or 1-2 frames before it, with the thing it stresses: the number lands, the object falls, the cut comes.
- Strength 0.6-1 is normal. 1.5+ only for sport, gaming, a hook in the first 2 seconds.

Motion blur is always on: everything that moves fast is smeared like in a camera. Nothing to do. motion_blur 2 for a dream or a
speed look, 0 for pixel-sharp interface demos.

On the footage: eg_effect(start_sec, [...]), made of the video's own frames, up to 4 s
- push: fast zoom onto x, y and back; the strongest word, a reaction, a detail. Aim at the subject (shot notes). stay: true holds the zoom.
- shake: a hit, a fall, a slam, bass. Never while someone speaks calmly.
- rgb: 0.3-0.4 s of split color on a hit; tech, energy. glitch: error, "wrong", hack, before/after. Not for health or luxury.
- focus: out of focus and back; a thought, dizziness, change of subject. wave: water, heat, dizziness, dream.
- bw: the "before", a memory, a mistake; give dur = the length of the phrase.
- leak: warm light for the good ending, memory, summer. trail: ghosts of movement, only if the shot moves. smear: long shutter, only if
  the shot moves; hides a hectic pan. freeze: a still moment to put a name or a label on; then the graphic belongs on top.
Over the footage, any length (give end_sec): grain, dust, vignette, bars (film look: once for a whole section, not in pieces),
flash (0.35 s), lines (speed, surprise), burst and ring (a success, a tap, a point on the picture; x, y).
A lasting look (grain, vignette) is the colorist's job: only if the user asks for a film look.

On a graphic: add_effects(draft_id, [...]) or M.fx(kind, {...}) in a scene's js
- shine: light runs over a word or an object that has landed; target needed. On white text give it the accent color.
- glow: light behind the key word for a moment, not all the time. burst, ring: at the moment something lands or a number is reached.
- shake, punch: the whole graphic answers a heavy landing. A thing that falls and lands without shake has no weight.
- rgb, glitch: entrance or exit of a tech graphic. wave at 0: the graphic comes out of water. focus {to: "sharp"}: rack focus onto it.
- flash with a full scene: the first 2 frames after a hard hit. grain on a full scene takes away the computer look.
Seconds count from the start of the graphic, so an effect belongs to the action: same number as in the tl call.

Together with transitions: a whip or zoom is an effect already. At most rgb 0.5 on it, or a small shake right after the landing.
Then review_graphic. Ask: would the moment be weaker without it?
