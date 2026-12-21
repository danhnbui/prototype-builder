# Version Updates — Product Builder

Registry schema versioning for Product Builder. Keeps existing projects in contract
with newer plugin code without breaking existing workflows.

## schemaVersion vs plugin SemVer

`meta.schemaVersion` (an integer in `registry.json`) is intentionally independent of
the plugin's SemVer in `pb/.claude-plugin/plugin.json`:

| Version field | Bumps when |
|---|---|
| `meta.schemaVersion` | The registry or template **contract** changes — a new required field, a shape change, a renamed key |
| Plugin SemVer | Any release: features, fixes, docs, refactors |

**Current schema: 15** (`0013_flows`: `flow.flows[]` + `flow.canvas`, seeded from `ia.jobs[].screens[]`) — defined as `CURRENT_SCHEMA` in `pb/migrations/manifest.py`.
An unstamped registry (no `meta.schemaVersion`) is treated as schema 2 (the v1.2 contract).

## When to bump CURRENT_SCHEMA

Bump `CURRENT_SCHEMA` only when you change the registry/template contract in a way
that would make the new plugin code incompatible with an old registry:
- Adding a field that the plugin now requires but old registries don't have.
- Changing the shape of an existing field (e.g. string → structured dict).
- Renaming a key.

Do **not** bump for: cosmetic command changes, new commands, docs updates, or changes
that don't alter what `registry.json` must contain.

## Authoring a version update

1. Increment `CURRENT_SCHEMA` in `pb/migrations/manifest.py`.
2. Create `pb/migrations/000N_slug.py` (next in numeric sequence):

   ```python
   FROM = N - 1
   TO = N

   def up(reg, base_dir=None):   # base_dir = the registry's dir, for sidecar files (e.g. render/*.js)
       import copy
       reg = copy.deepcopy(reg)
       # ... additive changes; set meta.schemaVersion last ...
       reg.setdefault("meta", {})["schemaVersion"] = TO
       return reg

   def down(reg, base_dir=None):
       import copy
       reg = copy.deepcopy(reg)
       # ... best-effort reversal ...
       reg.get("meta", {})["schemaVersion"] = FROM
       return reg

   def describe():
       return "vX.Y → vX.Z: <one-line summary of what changed>."

   def memory_notes():
       return None  # or an advisory string for the user to apply to constitution.md
   ```

3. Add `(FROM, TO, "000N_slug")` to `_REGISTRY` in `pb/migrations/manifest.py`.
4. Verify against a representative registry with `/pb:update-version` in dry-run mode (then
   `--apply` / `--rollback`) — confirm the round-trip restores the original.

### Authoring rules

| Rule | Detail |
|---|---|
| **Idempotent `up()`** | Running `up()` twice must produce the same result as once. |
| **Deep copy** | Both `up()` and `down()` operate on `copy.deepcopy(reg)` — never mutate the input. |
| **Stamp `schemaVersion`** | `up()` sets `meta.schemaVersion = TO`; `down()` sets it back to `FROM`. |
| **Memory rule** | `memory_notes()` is advisory only — surfaced to the user, never auto-written to `memory/`. |
| **Sidecars** | A step may rewrite `spec/components/*.json` / `spec/screens/*.json` (via `base_dir`); the runner snapshots both before the chain and restores them on failure and `--rollback`. Any other file a step writes is not snapshotted — keep that write reversible in `down()`. |
| **Stdlib-only** | No new dependencies. Match the style of `render.py` and `serve.py`. |
| **No principle edits** | Version updates NEVER auto-edit `memory/constitution.md`, the Stack Lock, or the DS Lock. |

## dry-run / apply / rollback flow

```bash
# See the plan — writes nothing:
/pb:update-version

# Apply version updates:
/pb:update-version --apply

# Roll back to the latest backup:
/pb:update-version --rollback

# Target a specific version:
/pb:update-version --apply --to 3

# Operate on a non-default registry:
/pb:update-version --registry path/to/registry.json --apply
```

The runner (`pb/migrations/migrate_runner.py`) follows this sequence on `--apply`:

1. Read `meta.schemaVersion` (absent → 2).
2. If already at `CURRENT_SCHEMA`: print `✓ Already on schema N. No schema update needed.` — then, as for every run, the **release report** (below). A dry run stops there; `--apply` goes on to record the version (step 7).
3. Take the registry lock (`registry.json.lock`). A second writer waits a few seconds, then the runner
   prints one line naming the holder and **exits 1** — nothing is touched.
4. Back up `registry.json` → `.pb-backups/registry.<from>.<ISO-ts>.json`, and `spec/components` +
   `spec/screens` → `.pb-backups/spec.<from>.<ISO-ts>/`.
5. Run the version-update chain (it may write sidecars — `0011` does; a step that needs none is in memory only).
6. Validate: call `render.py`'s `build_html` on the result — if it raises, abort (registry untouched).
7. Write `registry.json` once (temp file + `os.replace`), with `meta.pbVersion` set to the installed plugin version — an optional, additive field (no schema bump) that the release report reads next time. The report itself is read-only and runs on every dry run.
8. Re-render `prototype.html`.
9. Print a summary; surface any `memory_notes()` as an advisory block.

On failure **before** step 7: `registry.json` untouched; the sidecars the chain rewrote are put back from
their snapshot (files a step created are removed); backup preserved.
On failure **after** step 7: restore `registry.json` **and** the sidecars from backup; then report.

On `--rollback`: take the lock, then find the latest `registry.*.json` in `.pb-backups/` — the **newest by
modification time**, not by name (a same-second `-2` suffix breaks name order) — and:

1. **Snapshot what is on disk now** — `registry.json` and `spec/` — to `.pb-backups/pre-rollback.<ts>/`
   (a rollback restores the state from before the update, so edits made since would otherwise be
   overwritten). If the copy fails, nothing is restored.
2. Restore the backup, and its `spec.<from>.<ts>/` snapshot, if it has one.
3. Re-render and confirm.

**Backups are never deleted** — a rollback adds one, so a rollback is itself undoable.

Dry-run takes no lock and writes nothing. Other files a step writes (render bodies, logic contracts)
are not snapshotted; the registry and the spec sidecars are.

## The advisory memory rule

Version updates NEVER auto-edit `memory/constitution.md`, the Stack Lock, or the DS Lock.

If a schema change implies a rule change (e.g. a new naming convention or a new
required field the user must populate), the version update's `memory_notes()` returns an
advisory string. The runner surfaces it at `--apply` time under an "Advisory" banner.
The user applies it by hand.

## Changelog convention

Each schema-bumping release should include a "Version updates" subsection in `changelog.md`:

```markdown
### Version updates
- `CURRENT_SCHEMA` → N: <brief summary of contract change>
- Version update `000N_slug`: <describe() text>
```

## Phase 3–4 non-goals (deferred — do not build now)

The following are out of scope for the current implementation. Note them here to
avoid re-debating them:

| Non-goal | Why deferred |
|---|---|
| **`init --import` auto-running the version update** | Needs UX decision on silent vs. interactive update at import time |
| **Richer lossy `down()` reversal** | Current `down()` is best-effort — it removes additive fields but does not strip structured data added in a newer schema (v1.2 code ignores unknown keys, so the registry remains usable) |

These become Phase 3–4 tasks.
