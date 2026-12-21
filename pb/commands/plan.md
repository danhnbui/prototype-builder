---
description: Design the structure — the implementation plan and the per-tab task breakdown, consuming the information architecture /pb:clarify chose at its G-IA gate (one task per planned screen and for the hub; --ia places one late job), and the first authoring of the flow, erd and content slices (wireflow + five-lens QA checklist held to a coverage contract — every job a story, every story scenarios; entity table + ERD with 5 guardrails; the wording deck), plus a gap-fill pass that only appends to a populated flow or deck. Routine changes need none of this: /pb:build reconciles flow and erd automatically on every trio write. Run this for first population, for gap-filling coverage and for restructuring.
---

# /pb:plan

Design the structure before anything is built: the plan, the tasks, and the two slices that describe
how the product flows and what it holds.

> **This is not a sync command.** `flow` and `erd` are reconciled **automatically** by `/pb:build` on
> every trio write (`${CLAUDE_PLUGIN_ROOT}/docs/canon.md` § *Auto-sync*) — nodes inserted, edges repaired, rows added and
> dropped, in the same turn, with no command to remember. You run `/pb:plan` for the two things the
> reconcile deliberately will not do: **first population** and **restructuring** (a new flow, a
> re-authored QA pass, a new entity with relationships, a diagram past 9 nodes). Absorbs the former
> `/pb:flow` and `/pb:data`.

## Flags
| Flag | Effect |
|---|---|
| *(none)* | Plan + tasks, consuming the IA `/pb:clarify` chose (§2) — it stops and names `/pb:clarify` when none was chosen — then author `flow`, `erd` and `content`, or **gap-fill** whichever is already populated (§4, §6) |
| `--ia [<job-id>] [--into <screen-id>]` | Only §2b, placing a late job in the chosen IA — and, on a populated flow, that job's story, scenarios and wordings. With `--into`: fold that job into an existing or planned screen. With a job id alone: ask where it goes, or plan one screen under the hub as it is. Bare: the same for every job no screen serves. Never regroups — that is `/pb:clarify` §1c |
| `--flow` | Only author / restructure the `flow` slice, or gap-fill it when populated (§4) |
| `--data` | Only author / restructure the `erd` slice |
| `--content` | Only author / gap-fill the `content` slice — the wording deck, and the glossary terms it needs (§6) |
| `--mock` | With the erd pass: also generate `erd.mock[]` data-set variants (§5c) |
| `--replan` | Re-author `memory/plan.md` + `memory/tasks.md` only; leave the `flow`, `erd` and `content` slices alone |

## Pre-write schema check
Apply the **Schema compatibility** check (`${CLAUDE_PLUGIN_ROOT}/docs/canon.md` § *Schema compatibility*) before writing to the registry. Below
`CURRENT_SCHEMA` → print the banner and suggest `/pb:update-version`. Stop (do not write) if the
current write touches a slice a pending version update changes.

---

## 1 · Plan
Invoke `ref-prd` (structured context), `think-layout` (structure), `think-logic` (state / rules). Read
`memory/spec.md` + `memory/constitution.md`. Produce `memory/plan.md`: the approach per user story,
honoring the Stack + DS locks.

## 2 · Consume the IA
`/pb:clarify` §1c chooses the information architecture: N groupings of the approved jobs, scored on
the compare page, one promoted at **▛ G-IA ▟**. This pass reads that choice and turns it into work. It
never authors, regroups or re-derives it. `ref-ia` §6 says what `promote` wrote and what stays derived.

1. **Is there a chosen IA?** (The default path, `--replan` and `--ia` need one; `--flow` / `--data`
   alone do not.) If `ia.jobs[]` is empty, `ia.populated` is false, or no grouping was promoted
   (`ia.layers[]` is empty) → **stop** before writing anything and say: *No approved IA — run
   `/pb:clarify` (the jobs at G-JTBD, then the grouping at G-IA), then re-run `/pb:plan`.* Never derive
   jobs from `memory/spec.md` and never draft a grouping here: a structure nobody scored is the
   failure §1c exists to prevent.
2. **Read it.** `ia.jobs[].screens[]` (existing and planned screen ids per job), `ia.layers[]` (one
   purpose per depth) and `meta.navHub` (the hub). The promoted slot's `.ia.json`, archived beside its
   manifest under `memory/explore/_closed/`, gives each planned screen's `name`, `depth`, `parent` and
   `purpose`, and the hub's `items[]`.
3. **The IA's tasks.** One task per **planned screen that has no `screens[]` entry yet** — slice
   `screen`, agent `pb-builder`; its acceptance names the jobs it serves, its parent and the layer
   purpose it answers to. When `meta.navHub` names an id with no body yet, one task builds the hub
   (slice `component`): its acceptance is the slot's `hub.items[]`, each a `{label, screen}` nav-item
   literal the site map reads, and every planned screen's task depends on it. An existing screen the
   IA moved (a new parent or depth) gets a `screen` task to re-wire its navigation; one it left in
   place gets none.
4. **Say the gaps out loud** in the plan rather than leaving them for someone to notice:
   - **A job the IA left unhandled** is scope this plan does not cover. List it, with
     `/pb:plan --ia <job-id>` as the way to place it later.
   - **A registry screen no job points at** is a screen nobody has justified. Ask whether it is needed.
   When the hub has a body, the site map is derived from it and from the render bodies; the **draft** site map
   `/pb:clarify` §1c saved as `ia.sitemap[]` is no longer drawn. It is harmless to leave; `slice.py drafts --clear`
   removes it when no other unapproved line is waiting.
5. **Link both directions.** Give each `flow.stories[]` entry a `jobs[]` list of the ids it exercises.
   Leave the story's prose `jtbd` untouched — a narrative and a standing need are not the same thing.
   A job no story links is a coverage gap, not a detail — §4b's contract.

### 2b · A late job — `--ia [<job-id>] [--into <screen-id>]`
A job approved after the IA was chosen, or one it left unhandled, is **placed, never regrouped**:
- `--ia <job-id> --into <screen-id>` → add `<screen-id>` to that job's `screens[]`. The screen must be
  in `screens[]` or already planned in another job's `screens[]`.
- `--ia <job-id>` → ask which screen it folds into. When none fits, plan **one** new screen under an
  existing parent, at a depth `ia.layers[]` already names, and add its `screen` task.
- `--ia` alone → the same for every job no screen serves, one at a time. A job G-IA left out on
  purpose is confirmed with the user before it is placed.
- A job that needs a new hub item or a new layer, or that moves another job, is a regrouping →
  **stop** and name `/pb:clarify` §1c.

It writes that job's `screens[]` (slice `ia`, `slice.py set ia jobs.<id>`) and nothing else **in the IA**: never `ia.layers[]`, never
`meta.navHub`. When `flow.populated`, it then also runs §4's gap-fill for that one job — a story whose
`jobs[]` names it and whose scenarios meet §4b's contract (3 for a `P1` job, one not the happy path) — and
the job's new wordings under §6. Nothing already in the flow or the deck is touched. Record the placement
in `memory/plan.md`.

## 3 · Task breakdown (grouped by tab)
Invoke `agent-orchestrate-tasks`. Produce `memory/tasks.md` — tasks grouped by the 4 prototype tabs
(Prototype · Project Summary · UX Design · Data) **plus the design-system site**. Each task lists:
- **acceptance** — how you'll know it's done.
- **skill** — which skill the build step invokes (`think-layout`, `think-logic`, `design-component-build`,
  `craft-connect-flow`, …).
- **agent** — which of the 8 `pb-*` agents runs it, routed by `slice`.
- **deps** — comma-separated task ids that must finish first, or `none`.
- **slice** — the one registry slice it touches: `screen` · `component` · `logic` · `tokens` · `flow` ·
  `erd` · `ia` · `content` · `meta`.

§2's tasks land here: a `screen` task per planned screen, a `component` task for a hub not yet built.
What the IA left open is not invented as work: a job to place later is an `ia` task (agent
`pb-clarifier`, running `/pb:plan --ia <job-id>`), and a missing layer purpose or a regrouping goes
back to `/pb:clarify` §1c.

These five fields are what `/pb:orchestrate` reads to dispatch each task in dependency waves. Plan a
`flow` or `erd` task **only** for work the reconcile will not do: first population, a gap-fill or
re-authored QA pass, a restructured diagram, a new entity's relationships. A `content` task (agent
`pb-flow`, which has Write, Edit and Bash) depends on the `flow` task it words. A wave carrying such a task **owns** that
slice for the wave — the reconcile stands down.

### 3b · The demo's start points
From the flow you author, propose `meta.demo.entries` (the whole-flow start, plus one per role with a
distinct journey) and `meta.demo.seeds`, and add one `meta` task for them (`canon.md` § *The demo model*).
Bodies read `pbRole()`, `pbCan()`, `pbSeed()` and `pbCtx()`; they don't write their own role module.

---

## 4 · Author the flow slice
**Unpopulated** → author the whole slice, §4a–§4c, §4e, then §4d. **Populated, and nothing structural is asked for** → run
the **gap-fill pass** instead of skipping: compute what §4b's contract finds missing (a job no story's
`jobs[]` names, a story with no scenarios, a `P1` job short of 3 scenarios or of a non-happy one, a spec
Edge case with no scenario or `coverageWarnings` entry) and append *only* that — a story for an uncovered
job, a scenario for an uncovered edge. It **never rewrites an existing story, scenario, `path`, node or
warning**: that would discard the `lastResult` `/pb:test` wrote. A restructuring (a new flow, a node past
9) is still the author pass. Nothing missing → say so in one line and write nothing. No drift check runs
here — a flow is a representation, not a trio decision.

**Inputs.** `memory/spec.md` (stories, JTBDs, acceptance scenarios) + `memory/plan.md`. Invoke
`craft-connect-flow` for navigation / shared-state / entry-exit patterns.

### 4a · One combined wireflow (the rules — each violation is a defect)
One Mermaid `flowchart LR` covering the whole prototype; push per-story detail into `[[Subprocess]]` nodes.
- `LR` direction; single `Start`, ≥1 `End`; no dead-ends (loop-backs are fine).
- Only the 6 shapes: stadium `([…])` · rectangle `[…]` · diamond `{…?}` · parallelogram `[/…/]` ·
  subprocess `[[…]]` · cylinder `[(…)]`.
- 5–9 nodes per flow (7±2); excess → extract a subprocess, then **ASK** if still over.
- Decision labels end with `?`; every branch labeled `-- Yes -->` / `-- No -->`.
- Sentence case; verbs in actions; **no** emojis / HTML / Title Case / ALL CAPS.
- Screen-shaped node labels SHOULD match a `registry.screens[].name`, so the flow reads against the real screens.

### 4b · The user-story test checklist (wear the QA hat)
One entry per story: `**<title> (P1)** — <JTBD>`, its **Path** through the flow, and a `- [ ]` per
acceptance scenario. Tag each `{ text, category }` with `category ∈ ux | ui | function | business | system-edge`:
- **ux** — focus order, affordances, feedback, empty/loading states.
- **ui** — visual correctness (error border AND text, tokens, responsive at the target size).
- **function** — the happy path and validation actually work.
- **business** — rules and policy (locked accounts, entitlements, limits).
- **system-edge** — concurrency, rate limits, timeouts, double-submit, offline.

**The coverage contract.** A flow is not done until all four hold; `lint_registry.py` reports a miss as
`R-COVERAGE` (advisory):
1. **Every `ia.jobs[]` job has at least one story** that links it through `jobs[]`.
2. **Every story has scenarios** — a story with none covers nothing.
3. **A `P1` job has at least 3 scenarios** across the stories that serve it, **at least one of them not the
   happy path** — a `business`, `system-edge`, `ux` (empty / error) or validation-failure scenario.
4. **Every item in the spec's Edge cases section** (`memory/spec.md`) becomes a scenario on the story it
   belongs to, or a `flow.coverageWarnings` entry below. None is dropped, none is left only in the spec.

Then list **coverage gaps** — edges the QA pass found that the flow/screens do **not** cover yet. Write
them to `flow.coverageWarnings` as `{ category, title, note, status? }`:
- **`title`** — the gap in **one line**, under ~90 characters: the claim, not its history. This is the
  row the Test Cases tab shows; `note` opens underneath it.
- **`note`** — the detail: why, where, what was measured, the dated follow-ups. Write as much as the
  finding deserves — it is collapsed by default, so length costs the reader nothing.
- **`status`** — `open` (the default, and what a gap is) · `resolved` (it was fixed; keep the note as
  the record) · `accepted` (a deliberate decision, not a gap). Only `open` counts in the tab's gap
  tally, and only `open` renders on the warning rail.

**Never delete a settled warning** — set its `status`. A gap that was fixed, and a gap someone decided
to live with, are both things the next reader needs; deleting them loses why. But leaving them `open`
is worse than either: on a real project it reported **22 coverage gaps** when several had been resolved
weeks earlier and several more were recorded decisions. A stale count is a wrong count.

`title` and `status` are optional and additive — a warning with neither still renders (the note becomes
its own headline, clamped to two lines until opened) and still counts as open.

### 4c · Make a scenario executable (optional `test{}`)
A scenario is a manual checkbox by default (`☐`). Attach a `test{}` block to make it runnable by
`/pb:test`, and it reports `✓` / `✗` / `○` from its `lastResult` instead:
```
{ "text": "Valid credentials land on the dashboard.", "category": "function",
  "test": { "start": "login",
            "steps": [ { "do": "fill", "target": "Email", "value": "ada@example.com" },
                       { "do": "fill", "target": "Password", "value": "hunter2hunter2" },
                       { "do": "click", "target": "submit" } ],
            "expect": [ { "screen": "dashboard" }, { "no-console-error": true } ] } }
```
- **start** — the `screens[].id` the sandbox begins on.
- **steps[].do** ∈ `fill` · `click` · `nav` · `submit` · `toggle-password` · `back`. `fill` takes `value`
  and a `target` (field label · CSS selector · `data-*` value); the rest take a `target`; `back` takes none.
- **expect[]** — exactly one of `{"screen":"<id>"}` · `{"text":"..."}` · `{"errors":{"min":N}}` /
  `{"errors":{"count":N}}` · `{"toast":"..."}` · `{"no-console-error":true}`.

Author `test{}` only where the flow is real enough to drive. **Do not** author `lastResult` — `/pb:test`
writes it.

### 4e · Author the flows list
`flow.flows[]` is the one source the canvas draws (schema in `${CLAUDE_PLUGIN_ROOT}/docs/canon.md` § Flows). If `/pb:clarify`
promote already seeded it, edit what is there; never start over. One entry per flow:
- **entry** — the screen the flow opens on; **screens** — its screen ids in the order a user meets them.
- **decisions** — one per diamond in 4a: `{ id, label, from, branches:[{ label, to }] }`, `to` a screen, an end id or `flow:<id>`.
- **ends** — at least one, each labelled (`Done`, `Cancelled`), `from` the screen it closes on.
- **exits** — where the flow hands off: `flow:<id>`, or `screen:<id>` for a screen homed in another flow. A screen has
  **one home flow**; everywhere else it is a link box, never a second copy.

It must pass **R-FLOWS** before it is written: `python3 "${CLAUDE_PLUGIN_ROOT}/tools/lint_registry.py" registry.json`
reports no ERROR (an unresolved id, a screen in two flows, a flow with no entry or no end). Then generate the combined
Mermaid wireflow of 4a **from `flows[]`**, so the diagram and the canvas never disagree.

### 4d · Write it
Structured data, never a baked HTML blob. Into `registry.json` → `flow`:
```
{ "populated": true,
  "mermaid": "<the flowchart LR source>",
  "stories": [ { "title", "priority", "jtbd", "path", "jobs": ["<ia.job id>", …],
                 "nodes": ["<mermaid-node-id>", …],
                 "scenarios": [ { "text", "category", "test"?: { … } }, … ] }, … ],
  "coverageWarnings": [ { "category", "title", "note", "status"? }, … ] }
```
Set each story's **`path`** to its route (`"Start → Login → Dashboard"`) — hovering the story highlights
that path. Add **`nodes`** (the exact Mermaid node ids) to make the highlight precise.

Give each new story an **`id`** (`s-<kebab>`): it is how `slice.py` addresses it. **Write through
`slice.py`, with `--create-list`** wherever the list might not exist yet (`flow` is seeded with
`stories: []` now, but an older project is not): `set flow stories.<id> --create-list` appends one story;
`set flow mermaid`, `set flow populated` (patch `true`) and `set flow coverageWarnings --create-list` write
the rest. A story that has no `id` (written before they had one) is reached by position — `stories.3`.
To add scenarios to a story, `get` its `scenarios`, then `set` that story's `scenarios` to the existing
entries **verbatim** followed by the new ones — a scenario you did not add is byte-for-byte what it was,
`lastResult` included.

**Line by line** (`${CLAUDE_PLUGIN_ROOT}/docs/canon.md` § *Line by line*; about 2.5 s a line). On a first authoring,
each story is saved the moment it is written and **each of its scenarios is its own call** —
`slice.py set flow stories.<id> --create-list` with the story and an empty `scenarios`, then
`slice.py append flow stories.<id>.scenarios` with one scenario per call (add `--key text` so a repeat merges) —
so the Test Cases tab fills while the checklist is written. A story or scenario still waiting for G-DESIGN is a draft
(`--draft`): write it for real after the gate and `slice.py drafts --clear`. Set `flow.populated` with the first
story (`slice.py set flow populated`, `true`). On a gap-fill of a populated flow, `append` is also how one missing
scenario is added without rewriting the list. The wireflow (`mermaid`) is one value: write it once, when complete.

> `flow.html` is **legacy only** — a pre-baked fallback used when `flow.mermaid` is absent. Do not author it.

---

## 5 · Author the erd slice
Skip if `erd.populated` and nothing structural is being asked for.

### 5a · Extract entities
From `memory/spec.md` ("Key Entities" + entity-like nouns) + `memory/plan.md` (relationships). Per entity:
**Name** (PascalCase singular) · **purpose** (1 line) · **attributes** (generic types only — `identifier`,
`text`, `number`, `timestamp`, `boolean`, `json`) · **relationships** (with cardinality).

Produce **(a)** a field/type/example table — one row per attribute, `Entity · field · type · example · notes`
— and **(b)** a Mermaid `erDiagram` with explicit cardinality.

### 5b · The 5 guardrails
| # | Guardrail | On failure |
|---|---|---|
| 1 | Every entity has a PK | add `PK`; warn if ambiguous |
| 2 | Every FK references an existing entity | add the referenced entity as a stub; warn |
| 3 | Cardinality explicit (`\|\|--o{`, `}o--o{`, …) | default `\|\|--o{`; warn if ambiguous |
| 4 | Entity names PascalCase singular | auto-correct; warn on collision |
| 5 | All spec "Key Entities" attributes represented | add missing; warn with list |

If any failed, still write the diagram but **prepend a TODO block** listing the warnings.

Write into `registry.json` → `erd`:
```
{ "populated": true,
  "table": [ { "entity", "field", "type", "example", "notes" }, … ],
  "mermaid": "<the erDiagram source>",
  "warnings": [ … ] }
```

**Line by line** (`${CLAUDE_PLUGIN_ROOT}/docs/canon.md` § *Line by line*; about 2.5 s a line). Each `table[]` row is its own
call as soon as it is written — `slice.py append erd table` with `{ entity, field, type, example, notes }`, with
`--key entity,field` so a repeat merges — and the first one is followed by `slice.py set erd populated` (`true`).
The Data tab shows the rows as a table while they arrive; the `mermaid` diagram is one value, written once the
entities are final. A row waiting for G-DESIGN is a draft (`--draft`), written for real after the gate, then
`slice.py drafts --clear`.

### 5c · Mock data-set variants (`--mock` only)
```
"mock": [ { "entity": "<PascalCase>", "label": "<New user|Empty|Returning|…>",
            "rows": [ { "<field>": <value>, … }, … ] }, … ]
```
Each entity renders its **own** switcher in the Table view, only when it has mock sets. Author the three
standard review scenarios per entity — **New user** (just signed up), **Empty** (0 rows → the no-data
state), **Returning** (established and populated). Row keys are the entity's field names; values are
realistic and type-appropriate. The always-present "Schema" chip shows the field/type/example definition.

> `erd.html` is **legacy only**. Do not author it; emit `table[]` + `mermaid`.

---

## 6 · Author the content slice (`--content`, and the bare command)
The wording deck of UX Design → Content: the canonical text for every action, status and message the
stories name, so two screens never phrase one thing two ways. It follows the flow — the stories are where
the actions and messages are — and it appends; it rewrites nothing.

**Inputs.** `flow.stories[]` (their scenarios, `path`s and `nodes`), `content.terms[]` (`slice.py get
content terms --full`), the screens' names, and `ia.rules[]` state labels where a rule declares them.

**The shape.** `content.strings[]` entries are `{ "key", "text", "kind", "note"? }`:
- `key` — a stable kebab or dotted name (`action-submit-review`, `status.cycle-overdue`), unique in the deck.
- `kind` ∈ `action` · `status` · `label` · `title` · `empty` · `toast` · `error`.
- `text` — the wording itself, in the product's language; `note` — where it appears or a condition.

**One string per action, status and message the stories name** — the button that submits, the status a
scenario asserts, the toast a `test{}` expects, the empty state a `ux` scenario describes, the error a
`business` scenario triggers. Use each term's `term` as written; **never a word in any term's `avoid[]`**
(`aka[]` words are what the team says, not what the screen shows).

**Gap-fill, never rewrite.** `slice.py get content strings --full` first (`get` caps at 8,000 characters without `--full`, and a cut list is not JSON); a `key` already there is left exactly
as written. Append only what is missing, **one wording per call, as it is written** (*Line by line*, about 2.5 s a
line): `slice.py append content strings --key key` with `{ key, text, kind, note? }` — a repeat of a `key` merges
instead of duplicating, and the list is created if it is missing. (Writing the existing list followed by the new
entries in one `slice.py set content strings --create-list` is still correct; it just does not stream.) Set
`content.populated` to `true` with the first one (`slice.py set content populated`, patch `true`).

**No glossary yet** (`content.terms` empty or absent — an older project, or `/pb:clarify` skipped): draft the
terms the wordings use as `content.terms[]` (shape: `/pb:clarify` §1b1, one per `id`, `--create-list`),
take their meaning only from the spec or PRD, and tell the user those terms are **unreviewed** — list them
by name, and name `/pb:clarify` as where they get approved. Never write a term whose meaning no source states.

---

## Result
`memory/plan.md` + `memory/tasks.md` (with the IA's screen and hub tasks), each story's `jobs[]`, a late
job's `screens[]` (and, on a populated flow, its story) under `--ia`, and whichever of `flow` / `erd` /
`content` this run authored or gap-filled — one line each: `+N stories +M scenarios · +K strings`, with the
jobs or edges still uncovered named. Then
`/pb:build --render` to see it. Next: `/pb:build` (one slice at a time) or `/pb:orchestrate` (the whole
plan in agent waves).

## NEVER
- NEVER author, regroup or re-derive the IA — no jobs drafted from `memory/spec.md`, no `ia.layers[]`,
  no `meta.navHub`. With no chosen IA, stop and name `/pb:clarify`; `--ia` places one job, nothing more.
- NEVER violate a flow rule (a defect, not a style choice); NEVER omit the checklist — it is what makes
  the tab testable.
- NEVER use emojis / HTML / Title Case / ALL CAPS in node labels; NEVER mix flow directions.
- NEVER use raw SQL types (`varchar`, `int`) — use the generic set.
- NEVER suppress a guardrail warning, and never omit the diagram even when guardrails fail — write
  something; the warnings say what to fix.
- NEVER re-author a populated slice on a routine change. `/pb:build`'s reconcile owns that, and
  re-authoring discards the `lastResult` values `/pb:test` wrote. A populated flow gets §4's gap-fill pass:
  it appends a story or a scenario, and rewrites none.
- NEVER leave a job without a story, a story without scenarios, or an Edge case without a scenario or a
  `coverageWarnings` entry (§4b's contract) — and NEVER pad one to satisfy it: a scenario that checks nothing
  is worse than the gap.
- NEVER write a `content.strings[]` entry that uses a term's `avoid[]` word, rewrite one that exists, or
  invent a term's meaning (§6). NEVER put the slice's own name in a `slice.py` path (`set ia jobs.<id>`,
  not `set ia ia.jobs.<id>`).
- NEVER run a drift check here — a flow is a representation, not a trio decision.

> **Skill degrade (NS6).** If a skill this command invokes fails to load, say so explicitly and proceed
> with its core intent — never silently skip the step.
