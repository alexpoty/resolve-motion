# Subtitles for one client

Three styles per client, clearly different from each other, all from the same family of fonts and colors, so any of them is still this client. Usual set: a calm one for explaining, a strong one for hooks and offers, a special one with the client's own trick.

Each style has roles: hook (first 2-3 s), main (carries the video, must never tire), accent (2-5 strongest phrases per minute).
Start from who speaks to whom. A clinic: quiet weight, no caps, marks drawn like a pen. A coach: heavy, words land on the beat. A lawyer or finance: plates, left aligned, no tricks.

Fields (subtitle_styles().allowed has the ranges)
- layout: line, split (small line, huge key word), stack, poster (lines fill the width), single (one word at a time).
- enter: rise, tilt, blur, drop, whip, wipe, ink (whole phrase is there, words light up when spoken), cut. pace: spoken or phrase.
- key: how the key word stands out: color, block, line, marker, none. keyFont display, keyItalic, keyScale.
- plate: none, surface, light, accent. radius 0-1. align, caps, tracking, weight, size, lead, words (per phrase).
Rules: main never bigger than 1.6 and with at most one device (either plate or mark). single only up to 3 words a second. poster only for the hook. If fast speech, words 4-5 and ink or blur. No two styles share the same enter and key for main.
Name them by character ("Calm voice"), and say in note when to use which.
