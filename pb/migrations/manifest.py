"""
pb/migrations/manifest.py — Schema version constant + migration chain.

CURRENT_SCHEMA is the single source of truth for the registry contract
(8 = DTCG tokens, 9 = required atomic level / component-first,
10 = anatomy/spec/usage/uiLogic externalized to spec/ sidecars via specSrc,
11 = the logic contract via logicSrc + the `ia` slice + registry.runtime[],
12 = meta.tradeoffs[] collapsed into ia.rules[] as decision-carrying rules,
13 = component spec sidecars in the Specs-plugin shape — anatomy/layout/elements/shape,
measured by tools/spec_measure.py,
14 = a non-empty retired meta.others moved out to memory/others.md, the field emptied,
15 = flow.flows[] + flow.canvas — the Canvas view's flows, seeded from ia.jobs[].screens[]).
It is intentionally decoupled from the plugin's SemVer in plugin.json:
  - Plugin SemVer bumps on any release (features, fixes, docs, refactors).
  - CURRENT_SCHEMA bumps ONLY when the registry/template contract changes
    (a new required field, a shape change, a renamed key).

Migration module contract — each 000N_slug.py must export:
  FROM: int           — schema version this migration reads
  TO: int             — schema version this migration produces
  up(reg, base_dir=None) -> dict   — upgrade; idempotent where feasible; return the
                        modified dict. base_dir (the registry's directory) is passed by
                        the runner so a migration may read/write sidecar files (e.g.
                        0002 extracts render bodies to render/*.js). File I/O happens
                        only on --apply. Migrations that don't need it ignore the arg.
  down(reg, base_dir=None) -> dict — best-effort rollback; caveats documented per module
  describe() -> str   — one-line human summary shown in the dry-run plan
  memory_notes() -> str | None  — (optional) advisory text surfaced to the user at
                        --apply for rule changes they must apply by hand to
                        memory/constitution.md. NEVER auto-written by the engine.

Phase 3–4 non-goals (see docs/version-updates.md):
  - Shell-drift detection via a template version marker
  - init --import auto-running migrate
  - Richer lossy down() reversal
"""

import importlib.util
import os

CURRENT_SCHEMA = 15

# Ordered registry: (FROM, TO, filename_stem).
# Add a new tuple here when authoring a new migration.
_REGISTRY = [
    (2, 3, "0001_v12_to_v13"),
    (3, 4, "0002_v13_to_v14"),
    (4, 5, "0003_ds_source"),
    (5, 6, "0004_export_tier"),
    (6, 7, "0005_entry"),
    (7, 8, "0006_dtcg_tokens"),
    (8, 9, "0007_atomic_level"),
    (9, 10, "0008_externalize_spec"),
    (10, 11, "0009_logic_contract"),
    (11, 12, "0010_tradeoff_rules"),
    (12, 13, "0011_specs_shape"),
    (13, 14, "0012_others_out"),
    (14, 15, "0013_flows"),
]


def _load(stem):
    """Load a migration module by filename stem, resolved relative to this file."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), stem + ".py")
    spec = importlib.util.spec_from_file_location(stem, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def chain(from_v: int, to_v: int):
    """Return an ordered list of migration modules for the from_v → to_v path.

    Forward (up):   from_v < to_v — modules in ascending FROM order.
    Backward (down): from_v > to_v — modules in descending TO order.
    Returns [] when from_v == to_v.
    Raises ValueError if no contiguous path exists in _REGISTRY.
    """
    if from_v == to_v:
        return []

    result = []
    cur = from_v

    if from_v < to_v:
        while cur < to_v:
            found = False
            for f, t, stem in _REGISTRY:
                if f == cur and t == cur + 1:
                    result.append(_load(stem))
                    cur += 1
                    found = True
                    break
            if not found:
                raise ValueError(
                    f"No forward migration step from schema {cur} to {cur + 1}. "
                    f"Add it to pb/migrations/_REGISTRY in manifest.py."
                )
    else:
        while cur > to_v:
            found = False
            for f, t, stem in _REGISTRY:
                if t == cur and f == cur - 1:
                    result.append(_load(stem))
                    cur -= 1
                    found = True
                    break
            if not found:
                raise ValueError(
                    f"No backward migration step from schema {cur} to {cur - 1}. "
                    f"Add it to pb/migrations/_REGISTRY in manifest.py."
                )

    return result
