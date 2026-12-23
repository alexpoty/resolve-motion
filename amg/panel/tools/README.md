# Hub tools

Every `*.js` file in this folder is loaded by the hub window and registers one tool.
The tool appears in the bottom dock by itself; `index.html` does not need a change.

```js
Hub.tool({
  id: "selects", label: "Selects", order: 20,      // Brief 5, Files 10, Selects 20, Captions 30, Graphics 40, Music 50
  icon: '<circle cx="6" cy="6" r="3"/>',           // inside of a 24x24 stroked svg
  placeholder: "Only steady close-ups…",           // prompt text in the dock
  timeline: false,                                 // hide the video timeline while the tool is open
  main(el) {},   // fills the centre instead of the video, called once; leave out to keep the video
  side(el) {},   // right panel, 320px, called once; leave out for no panel
  show() {}, hide() {},   // each time the tool opens or closes
  check() {},            // called every 15 s and when a project opens: report progress with Hub.steps()
  ask(text) {},  // text typed in the dock while the tool is open; leave out to send it to the Claude chat
});
```

- Globals: `$`, `api(path)`, `post(path, body)`, `esc(text)`, `window._status`, `Hub.open(id)`, `Hub.send(text)` (a Claude request).
- `Hub.steps("selects", [{ label: "Pick the best takes", done: true, note: "2 timelines" }]);` puts the tool's lines in the
  project checklist at the top. The first line that is not done is shown as the next step; `optional: true` never is.
  `toggle(done) {}` makes a line that a person ticks by hand; save the tick and call `Hub.steps` again.
- `Hub.side("selects", false)` hides the right panel while there is nothing to show in it.
- `Hub.path([...])` gives the whole checklist at once (files.js does it from amg/checklist.py); `Hub.steps` lines are then not
  shown. Extra fields: `id` = the tool a click opens, `group` = heading, `toggle` = the tick can be set by hand.
- `Hub.lanes.music = [{ t0, t1, label, color }]; drawTimeline();` shows a tool's clips as a lane on the timeline.
- Shared classes: `.btn`, `.btn.primary`, `.chip` (`.on`), `.seg`, `.card`, `.hint`, `h2`, `h3`, inputs and range sliders.
  Colours are the CSS variables at the top of `index.html`. Prefix your own classes with the tool id.
- Keep server routes in the tool's own Python module.
- UI text is English.
