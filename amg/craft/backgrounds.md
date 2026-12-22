# When a background, and which one

A full background hides the speaker. It must earn that.

Yes: a new chapter; from problem to solution; an idea that can't be filmed (time, risk, money, inside the body); a process or comparison; one number that matters; the call to action; footage too busy or poor to put text on.
No: emotion, a personal story, eye contact at a key sentence, hands showing something, a phrase under 1.5 s, two in a row without the speaker in between.
In between: M.scrim("bottom") darkens only the side with the text. Prefer it to a box.

M.ground({kind, tone, x, y, enter, exit})
- light: soft light from one side. The default, works with everything.
- plane: two flat tones meeting on a diagonal. Statements, comparisons.
- blueprint: fine grid. Mechanisms, plans, measurements, technology.
- dots: quieter grid, fades out. Data, lists.
- contour: height lines around a point. Body, land, depth, pressure.
- paper: texture only. Stories, history, craft, food.
tone: "dark" or "light" from the client's colors; x, y (0-100) is where the light or the center sits. Put it behind the hero, not in the middle by habit.
enter / exit: left out, the whole scene comes and goes behind one soft edge (0.8 s); "iris" opens from the point x, y; "cut" is a hard cut, only on a strong beat. The next graphic starts after the exit has begun. An iris should start at the object it comes from.

Choose the tone against the footage: dark footage, light ground (and the other way round) gives a clear change; the same tone feels like one space. Keep one family of grounds for a video.
A background always has at least two layers (light plus texture), text contrast 4.5:1 or more: M.ground returns {base, ink, accentText}; use ink for text and accentText for the accent.
