# Flow canvas view mode — spec (agreed with the user 2026-12-21)

Full plan: https://claude.ai/artifact/7fns8YmDyLUAe1QBTDwXKn. This file is the contract the
implementation follows; where code and this file disagree, this file wins.

## What the user sees
- The Sandbox menu gets a **View** segment above Device: **Prototype** (today's view, default) | **Canvas**.
- Canvas: one pan/zoom board (reuse `initCanvas(prefix, …)` in `pb/template/prototype.html`). Each flow is a
  titled lane; lanes stack top to bottom in `flow.flows[]` order, then an "Unassigned" lane for screens in no flow.
- In a lane, left to right: a **Start** pill → the entry screen → screens in user order, **decision** diamonds
  inline, **End** pills (one or more, labelled) and **exit** link boxes in a row below the node they leave from.
- Screen nodes are **live frames** at the Sandbox device size with the Sandbox chrome (browser/app/none).
  Phone and tablet keep bezels. Clicking a link inside a frame that targets a screen in the same flow pans to
  that frame and pulses it. Pick (I) and Spacing (M) work inside frames. Role/persona apply to every frame.
- Exit box: dashed, text "→ <Flow name>" or, for a screen homed in another flow, "→ <Screen name> (in <Flow name>)".
  Click pans to that flow/screen, highlights it ~2 s, and shows a **Back** chip that returns to the prior view.
- A screen belongs to exactly ONE flow (its home). Other flows reach it only through an exit box.
- Layout is automatic and computed at render (never stored): column = longest forward distance from Start;
  back links routed above the row; ends/exits in a row below; column width = widest frame + 96px; lanes 120px apart.
- Arrows: screen→screen from `window.PB_LOGIC.nav` (already derived from data-go / data-nav / setProtoScreen);
  Start/decision/end/exit arrows from `flow.flows[]`. Orthogonal SVG paths in one layer under the frames.
- Performance: frames render at real size, scaled by the canvas zoom. Only frames intersecting the viewport
  (+1 frame margin) hold live content (IntersectionObserver); others show a light placeholder with the screen
  name. Below 35% zoom all frames are placeholders. Duplicate ids across frames: suffix + click forwarding as
  compare mode does (`pbForwardClick`). Target: first draw < 1 s and ≤ 12 live frames at once with 40 screens.
- State `state.protoView = 'single' | 'canvas'`; deep link `?view=canvas[&flow=<id>]`; keys V (toggle view),
  F (fit board), 0 (100%). Compare is disabled in Canvas view (tooltip says why). Structure tree lists flows →
  screens and pans on click. Switching back opens the screen last clicked on the canvas.
- No flows: every screen in the "Unassigned" lane plus one line naming `/pb:plan --flow`.
- The single (Prototype) view is unchanged; `tests/proto_fullscreen.py` must keep passing.

## Schema 15: `flow.flows[]` and `flow.canvas`
```
flow.flows[] = {
  id: kebab string, unique                         (required)
  name: string                                      (required)
  jobs?: [ia.jobs[].id]
  roles?: [meta.roles[].id]
  entry: screen id                                  (required)
  screens: [screen id, in user order]               (required; a screen in at most one flow)
  decisions?: [{ id, label, from: screen id, branches: [{ label, to }] }]
              to = screen id | end id | "flow:<flow id>"
  ends: [{ id, label, from: screen id }]            (required, ≥ 1)
  exits?: [{ to: "flow:<id>" | "screen:<id>", from: screen id, label? }]
}
flow.canvas = { layout: "auto" }
```
Lint code **R-FLOWS** (pb/tools/lint_registry.py):
- ERROR: an id in entry/screens/decisions/ends/exits that does not resolve; a screen in two flows' screens;
  a flow without entry or without ≥ 1 end; duplicate flow ids.
- WARN: a nav link (render bodies) leaving a flow with no matching exits entry; a screen in no flow;
  a flow from whose entry no end is reachable.
Only runs when `flow.flows` exists and is non-empty.

Migration **0013_flows** (14 → 15): add `flow.flows: []` and `flow.canvas: {layout:"auto"}`; when
`ia.jobs[].screens[]` exist, seed one flow per job with screens (id from the job id, name from the job's `want`,
entry = first screen, screens in order, one end `{id:"done", label:"Done", from:<last screen>}`), skipping any
screen already placed in an earlier flow. `down()` removes both keys.

## Writers
- `/pb:clarify` §1c promote (`pb/tools/explore.py promote`): also seeds `flow.flows[]` as above when it is empty.
- `/pb:plan --flow` §4e: authors entry, decisions, ends, exits; must pass R-FLOWS before writing.
- `/pb:build` reconcile: keeps flow screen ids in step on add/remove/rename; reports outgoing links with no exit.
