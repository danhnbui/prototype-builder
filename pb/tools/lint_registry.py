#!/usr/bin/env python3
"""
pb-check — the contract validator (refit plan Phase 1, T1.1).

Machine-checks a registry.json against the data contract the playbook promises, so
violations are caught before render / hand-off instead of compiled silently. Pure
stdlib (NS4); a validator is not a render, so the token levers (NS2/NS3) are untouched.

Severity → exit code:
  0  clean (no findings)
  1  warnings only
  2  at least one error

--strict promotes the "strict" rules below from WARN to ERROR (default is WARN so existing
projects don't hard-break — NS6, a migration path). Other rules are fixed severity.

Each finding prints as:  <SEVERITY> [<CODE>] <location>: <message>

Rules (severity · default → under --strict):
  R-IO R-JSON R-SHAPE R-KEBAB R-DUPID R-RENDERFN R-LEVEL R-SCRIPT R-SPECSRC R-NEST
  R-ORGID R-RENDERSRC(missing file) R-DTCG-TYPE(bad $type)
  R-LEVEL-ORDER(an atom composes)                                           ERROR · always
  R-HEX · R-PX                       raw hex / px in a body                 WARN → ERROR
  R-COMPOSE · R-COMPOSE-MATCH(declared, not composed)
  R-LEVEL-ORDER(composes its own level or higher)
                                     the component-first / atomic law       WARN → ERROR
  R-PROP-DECLARED                    a component body reads props.X that properties[]
                                     does not declare (wiring props — dataX, ariaX, onX,
                                     id, className, full, layout keys — are skipped)  WARN → ERROR
  R-PROP-USED                        a properties[].options[] value the body never renders
                                     (no branch, literal, lookup key or pass-through)
                                     · the `state` property — a fake interactive state  WARN → ERROR
                                     · any other property                   WARN · always
  R-COMPOSE-TEXT R-COMPOSE-MATCH(composed, not declared) R-LEVEL-ORDER(composes nothing)
  R-NEST-HINT R-PROPTYPE R-RENDERSRC(both set) R-DTCG-TYPE(legacy shape)
  R-TOKENREF R-DANGER R-FLOW R-ERD                                          WARN · always
  R-LOGICSRC                         a component / screen whose logicSrc names a file that does
                                     not exist (relative to the registry dir)   ERROR · always
  R-INLINE-DATA                      a `data:` URI or base64 run over 8 KB inside a renderSrc
                                     body, a styleSrc sheet or a runtime[] src file — it is read
                                     by every command and compiled into prototype.html. Move it
                                     to an asset file                           WARN → ERROR
  R-RETIRED-DATA                     meta.others holds data (retired, D-33, but it still
                                     works): /pb:update-version --apply (migration 0012) moves
                                     it to memory/others.md                     WARN → ERROR
  R-RETIRED-LIVE                     meta.others is still read by the project's own render or
                                     runtime files: move it to a runtime/ module. ADVISORY: a
                                     WARN in every mode, never raises the exit code
  R-RETIRED                          meta.tradeoffs holds data (retired, D-33,
                                     but it still works). ADVISORY: a WARN in every mode,
                                     never promoted by --strict, never raises the exit code
  R-ENTRY                            meta.demo only: an entry names an unknown screen / role /
                                     persona / seed, lacks id / name / screen, repeats an id,
                                     is a second default, pairs a persona with another role, or
                                     starts a role on a screen that role cannot see   WARN → ERROR
  R-PERM                             meta.permissions / meta.personas only: bad levels, a matrix
                                     naming an undeclared role or level, a bad persona; with
                                     permissions, a literal data-can / pbCan() capability or level
                                     the matrix does not declare                      WARN → ERROR
  R-RESEARCH                         research only: a study with a bad id or status, a target
                                     the registry no longer holds, or an evidence file that is
                                     gone (not a recording the hand-off withheld). ADVISORY: research.py verify is the gate    WARN · always
  R-COVERAGE                         a populated flow where an ia.jobs[] job has no story linking it
                                     through jobs[], or a story has no scenarios[]. ADVISORY:
                                     a WARN in every mode, never promoted by --strict, never
                                     raises the exit code; /pb:plan fills the gap
  R-CONTENT                          ia.jobs[] holds jobs but content.terms[] is empty, or a
                                     populated flow has no content.strings[]. ADVISORY (as above);
                                     /pb:clarify drafts the terms, /pb:plan the strings
  R-IA-NEST                          a key ia.ia / flow.flow / content.content …: the slice's own
                                     name nested inside it (a `slice.py set ia ia.jobs` slip).
                                     ADVISORY (as above)
  R-FLOWS                            flow.flows[] only, when non-empty (schema 15):
                                     ERROR · an entry / screens / decisions / ends / exits id that
                                       does not resolve, a screen in two flows, a flow without an
                                       entry or without ≥ 1 end, a duplicate flow id
  R-FLOWS-GAP                        WARN · a nav link that leaves its flow with no exits[] entry, a
                                       screen in no flow, a flow whose entry reaches no end
                                       (the nav links come from logic_extract, as the site map's do).
                                     ADVISORY: a seeded or half-authored flows list is normal
                                     mid-project, so gaps never block a build
  R-EXEC (--exec only)             a body throws, returns a non-string or '' when run
                                     with {} and once per `state` option   ERROR · always
  R-NEST-FIGMA (--figma only)        a declared nested global has no Figma instance  ERROR

Usage:  python3 lint_registry.py [--strict] [--exec] [--report] [--sync-elements] <registry.json>
        python3 lint_registry.py --figma <registry.json> <figma-transfer.json>
        python3 lint_registry.py --help

--exec          also RUN every render body in node (R-EXEC): components once with {} and
                once per `state` option on their default props, screens once with {};
                pbUse is stubbed so each body is judged alone. Opt-in. No node on PATH →
                one line saying no body was executed (skipped, not passed) and the static
                verdict alone; node is an isolated exception to the stdlib-only core.
                A body is somebody else's code, so it runs in a context that reaches no host
                object and has eval / new Function switched off; a body that needs them
                reports as R-EXEC ("Code generation from strings disallowed").
--report        rank, never gate: a histogram by code, the items carrying the most, the
                shape metrics, and a "fix first" list. ALWAYS exits 0 — at 87 findings on a
                real project a flat list is unreadable, and the ordering is the product.
                Thresholds from an optional memory/doctor.json beside the registry. Also a
                `resources` block — the registry's largest keys, backups, open and closed explore
                rounds, .pb-patches/, .claude/worktrees/ (report only), .preview/server.log, the
                preview server — ranked with the command that fixes it.
--sync-elements APPEND a screens[].elements[] entry per composed-but-undeclared component.
                Append-only and idempotent; never edits, reorders or removes an entry. Takes the
                registry lock (exit 2 with a message naming the holder if it is held) and writes
                atomically; every other mode is read-only and takes no lock.
"""
import glob
import importlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tokens as _tok  # noqa: E402  (sibling module; the W3C DTCG token resolver)
pbslice = importlib.import_module("slice")  # the registry write path: lock + atomic write (`import slice` shadows the builtin)
from logic_extract import strip_comments  # noqa: E402  (quote-aware; the props scans read code, not prose)
import logic_extract as _logic_extract  # noqa: E402  (R-FLOWS reads the same derived nav edges the site map does)
import others_refs as _others_refs  # noqa: E402  (which project files still read meta.others)
import spec_parts as _parts  # noqa: E402  (anatomy parts from either sidecar shape: parts[] or schema-13 instanceOf)

# Tokens the shell's runtime references by name; absence is a latent Principle-1 gap.
RUNTIME_REQUIRED_TOKENS = ("danger",)

_KEBAB = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")
_PX = re.compile(r"\b\d+(?:\.\d+)?px\b")
_SCRIPT_CLOSE = re.compile(r"</\s*script", re.IGNORECASE)

# Atomic-design levels + their composition rank (higher composes lower). `foundation` = tokens;
# a screen is implicitly `page`. Component-first / atomic law: only atoms emit raw primitives;
# every level above composes lower-level components via pbUse() (mirrors the shell runtime).
LEVEL_ENUM = {"atom", "molecule", "organism", "template", "page"}
LEVEL_RANK = {"foundation": 0, "atom": 1, "molecule": 2, "organism": 3, "template": 4, "page": 5}
_CONTROL_TAGS = ("button", "input", "select", "textarea", "a", "form", "img", "video", "canvas", "iframe")
_TEXT_TAGS = ("h1", "h2", "h3", "h4", "h5", "h6", "p", "label", "small", "strong", "em")
_CONTROL_RE = re.compile(r"<(" + "|".join(_CONTROL_TAGS) + r")(?=[\s/>])", re.IGNORECASE)
_TEXT_RE = re.compile(r"<(" + "|".join(_TEXT_TAGS) + r")(?=[\s/>])", re.IGNORECASE)
_PBUSE = re.compile(r"pbUse\(\s*['\"]([a-z0-9][a-z0-9-]*)['\"]")

ERROR, WARN = "ERROR", "WARN"

# Set by the last check() run: how many var(--…) references were composed at runtime and so
# could not be verified statically. --report prints it under information; it is never a finding.
_TOKENREF_DYNAMIC = [0]


class Finding:
    __slots__ = ("severity", "code", "where", "msg")

    def __init__(self, severity, code, where, msg):
        self.severity = severity
        self.code = code
        self.where = where
        self.msg = msg

    def line(self):
        return f"{self.severity} [{self.code}] {self.where}: {self.msg}"


def pascal(id_):
    return "".join(part[:1].upper() + part[1:] for part in str(id_).split("-") if part)


# A part name that is PROSE, not a label: it carries sentence punctuation. R-NEST-HINT skips
# these outright. Measured: 6 of the 12 hints on a real project came from matching a word
# inside a description like "Toolbar — search + three filter comboboxes + download" (→ combobox)
# or "Hidden input carrying the value" (→ input). A substring/token test cannot tell those from
# a real label, so the discriminator is the punctuation that marks it as a sentence.
_PROSE_NAME = re.compile(r"[—–,:;+()/]|\.\s|\S\s+\S+\s+\S+\s+\S+")
_WORDS = re.compile(r"[a-z0-9]+")


def _hint_component(name, ids_by_len):
    """The component id a part NAME most likely refers to, or None (R-NEST-HINT).

    Whole-token, longest-match, prose-rejecting — in that order. The old rule was a bare
    substring test (`g in name.lower()`), which fired on any id appearing anywhere in a
    10-word description. `ids_by_len` is the component-id list sorted longest-first so
    'Department Tag Select' resolves to 'department-tag-select', not 'select', and
    'Label Wrap' to 'label-wrap', not 'label' — the specific answer, not the first one.
    """
    raw = str(name or "").strip()
    if not raw or _PROSE_NAME.search(raw):
        return None
    toks = _WORDS.findall(raw.lower())
    if not toks or len(toks) > 4:
        return None
    joined = "-".join(toks)
    for cid in ids_by_len:                     # longest id first → most specific wins
        parts = cid.split("-")
        n = len(parts)
        if n > len(toks):
            continue
        if joined == cid:
            return cid
        # the id's words as a CONSECUTIVE run of the name's words
        if any(toks[i:i + n] == parts for i in range(len(toks) - n + 1)):
            return cid
    return None


# A `default` that is a STRING but opens like a collection literal. `'[]'` is not an empty
# list — it is a two-character string, and `'[]'.map` is not a function.
_COLLECTION_LITERAL = re.compile(r"^\s*[\[{]")


# A `var(--name)` reference in a render body. Group 1 is the name, group 2 whatever follows
# inside the parens — a fallback, or nothing. Names are captured loosely on purpose so a
# runtime-composed one still matches and can be recognised as such rather than missed.
_VAR_REF = re.compile(r"var\(\s*--([A-Za-z0-9_$\-]*(?:\$\{[^}]*\}[A-Za-z0-9_$\-]*)*)\s*(,[^)]*)?\)")
# A name built by interpolation — `var(--bg-${tone}-muted)`, `var(--space-${size})`. Its real
# value is only known at runtime, so it is counted and reported as information, never a finding.
_VAR_DYNAMIC = re.compile(r"\$\{|\$\{?[A-Za-z_]")


_CUSTOM_PROP = re.compile(r"(?m)^\s*--([A-Za-z0-9_-]+)\s*:")
# The same, anywhere in a body — inline `style="--x:…"` and a generated <style> alike.
_CUSTOM_PROP_ANY = re.compile(r"--([A-Za-z0-9_-]+)\s*:")
_SHELL_PROPS_CACHE = []


def _shell_custom_props():
    """The custom properties the shipped shell declares in its own <style> — the OTHER producer
    of `var(--x)`, beside the project's tokens. Returns None when the shell cannot be read, which
    switches R-TOKENREF off rather than letting it report every shell variable as missing."""
    if _SHELL_PROPS_CACHE:
        return _SHELL_PROPS_CACHE[0]
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "template", "prototype.html")
    try:
        with open(path, encoding="utf-8") as f:
            html = f.read()
    except OSError:
        _SHELL_PROPS_CACHE.append(None)
        return None
    props = set()
    for style in re.findall(r"<style[^>]*>(.*?)</style>", html, re.S):
        props |= set(_CUSTOM_PROP.findall(style))
    _SHELL_PROPS_CACHE.append(props or None)
    return _SHELL_PROPS_CACHE[0]


# ── responsive: styleSrc sheets + meta.responsive ──────────────────────────────────────────
# The device frames are <div>s in one document, so a width/height @media rule answers the
# BROWSER WINDOW, never the frame — a 429px phone frame on a 1440px monitor matches
# `min-width: 1024px`. Responsive rules are `@container pb-screen (…)` (pb/template/product.css).
_DEVICE_CLASS = {"mobile": "compact", "tablet": "medium", "laptop": "expanded",
                 "monitor": "expanded", "desktop": "expanded"}
_MEDIA_SIZE = re.compile(r"@media[^{]*\b(?:min-|max-)?(?:width|height|device-width|aspect-ratio)\b")
_CONTAINER_PRELUDE = re.compile(r"@container[^{]*\{")
_CSS_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_CSS_PRELUDE = re.compile(r"([^{};]+)\{")
_R_UTIL = re.compile(r"(?<![\w-])r-(?:compact|medium-up|expanded-up|below-expanded|cols)(?![\w-])")
_ADAPTS = re.compile(r"@container\b")


# ── retired fields (D-33) ──────────────────────────────────────────────────────────────────
# `meta.tradeoffs` (collapsed into ia.rules[] by migration 0010) and `meta.others` (its sub-tab
# is gone) are retired but never removed: AGENTS.md §3 says add, then deprecate. A project may keep
# live data in them — one reads `meta.others` from its own runtime module — so the finding says
# it still works and where to move the data. It is advisory in every mode: a WARN that --strict does
# not promote and that does not raise the exit code (see ADVISORY_CODES).
RETIRED_META = {
    "tradeoffs": "a trade-off is a rule — move each one to ia.rules[] with its decision{} (UX Design → Logic)",
    "others": "it has no schema, writer or check — move the data to a runtime module (registry.runtime[] → "
              "runtime/*.js) or to the slice that owns it",
}


def _check_retired(add, meta, strict=False, base_dir=None, reg=None):
    for field, where_to in RETIRED_META.items():
        if not meta.get(field):          # absent, null, "", [], {}, 0, false: nothing to move
            continue
        if field == "others":
            # Not advisory: migration 0012 moves meta.others to memory/others.md, so a project that
            # still carries it has one command to run. It stays a WARN until --strict (the CI gate).
            size = len(json.dumps(meta[field], ensure_ascii=False))
            readers = _others_refs.others_readers(base_dir, reg or {})
            if readers:
                # Live data in a retired field: moving it would empty the prototype, so this is an
                # advisory WARN in every mode (R-RETIRED-LIVE, ADVISORY_CODES): no --strict ERROR, exit 0. The fix is to relocate the data first.
                add(WARN, "R-RETIRED-LIVE", "meta.others",
                    f"meta.others ({size / 1024:.1f} KB) is read by {_others_refs.summarize(readers)} — "
                    f"live data in a retired field; move it to a runtime/ module (registry.runtime[]) "
                    f"and read it from there")
                continue
            add(ERROR if strict else WARN, "R-RETIRED-DATA", "meta.others",
                f"meta.others holds data ({size / 1024:.1f} KB) — the field is retired (D-33) and "
                f"registry.json is read by every command; run /pb:update-version --apply "
                f"(migration 0012) to move it to memory/others.md")
            continue
        add(WARN, "R-RETIRED", f"meta.{field}",
            f"meta.{field} holds data — the field is retired (D-33) but still works, and nothing here "
            f"removes it. When convenient: {where_to}")


# ── the demo model (v2.5): meta.permissions · meta.personas · meta.demo ───────────────────
# All three are optional and none is declared by a project that predates v2.5, so every check
# below starts from "is the field there" and a registry without them gets no finding at all.
# Demo behaviour, not access control: the checks catch a typo the Sandbox would otherwise shrug
# off with a console warning, so the entry a reviewer opens is the entry the author meant.
_CAP_CHARS = r"[A-Za-z0-9_.\-]+"
# data-can="cap" / data-can="cap:level", either quote, escaped or not. The value is a closed set of
# characters, so `data-can="' + pbEscape(props.can) + '"` (a dynamic value between two quotes) is
# never read as a literal.
_DATA_CAN = re.compile(r"(?<![\w-])data-can=\\?([\"'])(" + _CAP_CHARS + r")(?::(" + _CAP_CHARS + r"))?\\?\1")
# pbCan('cap'[, 'level']): a literal only when it ends at a comma or a paren.
_PB_CAN = re.compile(r"\bpbCan\(\s*([\"'])([^\"'\\]+)\1\s*([,)])(?:\s*([\"'])([^\"'\\]*)\4\s*[,)])?")


def _present(meta, key):
    return key in meta and meta[key] is not None


def _ids_of(items):
    """The string ids of a list of {id} objects (or bare strings); anything else is skipped."""
    out = []
    for it in items if isinstance(items, list) else []:
        v = it.get("id") if isinstance(it, dict) else it
        if isinstance(v, str) and v:
            out.append(v)
    return out


def _capability_uses(text):
    """[(capability, level-or-None)] for each literal data-can / pbCan() in code with comments removed."""
    if "data-can" not in text and "pbCan" not in text:
        return []
    text = strip_comments(text)
    uses = [(m.group(2), m.group(3)) for m in _DATA_CAN.finditer(text)]
    uses += [(m.group(2), m.group(5) if m.group(3) == "," else None) for m in _PB_CAN.finditer(text)]
    return uses


def _check_demo_model(add, reg, meta, components, screens, base_dir, strict):
    sev = ERROR if strict else WARN
    has_perm, has_people, has_demo = (_present(meta, k) for k in ("permissions", "personas", "demo"))
    if not (has_perm or has_people or has_demo):
        return

    roles = meta.get("roles") if isinstance(meta.get("roles"), list) else []
    role_ids = set(_ids_of(roles))
    admin_ids = {r.get("id") for r in roles if isinstance(r, dict) and r.get("isAdmin")}
    perm = meta.get("permissions") if isinstance(meta.get("permissions"), dict) else {}
    levels = perm.get("levels")
    levels_ok = (isinstance(levels, list) and bool(levels) and all(isinstance(x, str) and x for x in levels)
                 and len(set(levels)) == len(levels))
    persona_role = {}                                   # persona id -> its role, for R-ENTRY

    # ── R-PERM ───────────────────────────────────────────────────────────────
    if has_perm:
        if not isinstance(meta["permissions"], dict):
            add(sev, "R-PERM", "meta.permissions", "meta.permissions must be an object {levels, matrix}")
        else:
            if not levels_ok:
                add(sev, "R-PERM", "meta.permissions.levels",
                    "levels must be a non-empty list of unique strings, lowest first (the first means "
                    "no access), e.g. [\"none\", \"view\", \"approve\"]")
            matrix = perm.get("matrix")
            if matrix is not None and not isinstance(matrix, dict):
                add(sev, "R-PERM", "meta.permissions.matrix", "matrix must be an object {<role id>: {<capability>: <level>}}")
            for rid, row in (matrix.items() if isinstance(matrix, dict) else []):
                where = f"meta.permissions.matrix[{rid!r}]"
                if rid not in role_ids:
                    add(sev, "R-PERM", where,
                        f"the matrix row names role {rid!r}, which meta.roles does not declare — "
                        "declare the role or fix the row's id")
                if not isinstance(row, dict):
                    add(sev, "R-PERM", where, "a matrix row must be an object {<capability>: <level>}")
                    continue
                for cap, lvl in row.items():
                    if levels_ok and lvl not in levels:
                        add(sev, "R-PERM", f"{where}[{cap!r}]",
                            f"capability {cap!r} is set to {lvl!r}, which is not in levels "
                            f"({', '.join(levels)}) — use one of them")
    if has_people:
        people = meta["personas"]
        if not isinstance(people, list):
            add(sev, "R-PERM", "meta.personas", "meta.personas must be a list of {id, name, role, scope?}")
            people = []
        seen = set()
        for i, p in enumerate(people):
            if not isinstance(p, dict):
                add(sev, "R-PERM", f"meta.personas[{i}]", "a persona must be an object {id, name, role, scope?}")
                continue
            pid = p.get("id")
            where = f"meta.personas[{i}] id={pid!r}"
            for field in ("id", "name", "role"):
                if not isinstance(p.get(field), str) or not p.get(field):
                    add(sev, "R-PERM", where, f"persona is missing its {field!r} — every persona needs id, name and role")
            if isinstance(pid, str) and pid:
                if pid in seen:
                    add(sev, "R-PERM", where, f"persona id {pid!r} is used twice — ids must be unique")
                seen.add(pid)
                persona_role.setdefault(pid, p.get("role"))
            role = p.get("role")
            if isinstance(role, str) and role and role not in role_ids:
                add(sev, "R-PERM", where, f"persona {pid!r} has role {role!r}, which meta.roles does not declare — "
                                          "declare the role or fix the persona")
            if "scope" in p and not isinstance(p["scope"], dict):
                add(sev, "R-PERM", where, f"persona {pid!r} has a scope that is not an object — scope is plain "
                                          "data, e.g. {\"region\": \"north\"}")

    # Literal capabilities in bodies, runtime modules and styles. Dynamic values are not checked;
    # a file with no data-can / pbCan in it is never even comment-stripped.
    if has_perm and isinstance(meta["permissions"], dict):
        caps = set()
        if isinstance(perm.get("matrix"), dict):
            for row in perm["matrix"].values():
                if isinstance(row, dict):
                    caps |= set(row)
        seen_use = set()

        def scan(label, text):
            for cap, lvl in _capability_uses(text) if isinstance(text, str) else []:
                if (label, cap, lvl) in seen_use:
                    continue
                seen_use.add((label, cap, lvl))
                if cap not in caps:
                    add(sev, "R-PERM", label,
                        f"capability {cap!r} is used but no meta.permissions.matrix row names it — "
                        "add it to a row, or fix the name")
                if lvl is not None and levels_ok and lvl not in levels:
                    add(sev, "R-PERM", label,
                        f"level {lvl!r} (with capability {cap!r}) is not in meta.permissions.levels "
                        f"({', '.join(levels)})")

        for kind, items in (("component", components), ("screen", screens)):
            for i, item in enumerate(items):
                if isinstance(item, dict):
                    label = f"{kind}s[{i}] id={item.get('id', '')!r}"
                    scan(label, _body_of(item, base_dir))
                    css = _style_of(item, base_dir)
                    scan(label + " styleSrc", _CSS_COMMENT.sub("", css) if css else css)
        for i, entry in enumerate(reg.get("runtime") if isinstance(reg.get("runtime"), list) else []):
            src = entry.get("src") if isinstance(entry, dict) else None
            if src and base_dir is not None:
                try:
                    with open(os.path.normpath(os.path.join(base_dir, src)), encoding="utf-8") as f:
                        scan(f"runtime[{i}] src={src!r}", f.read())
                except OSError:
                    pass

    # ── R-ENTRY ──────────────────────────────────────────────────────────────
    if not has_demo:
        return
    demo = meta["demo"]
    if not isinstance(demo, dict):
        add(sev, "R-ENTRY", "meta.demo", "meta.demo must be an object {seeds, entries}")
        return
    seeds = demo.get("seeds") if demo.get("seeds") is not None else []
    entries = demo.get("entries") if demo.get("entries") is not None else []
    if not isinstance(seeds, list):
        add(sev, "R-ENTRY", "meta.demo.seeds", "seeds must be a list of ids or {id, name}")
        seeds = []
    if not isinstance(entries, list):
        add(sev, "R-ENTRY", "meta.demo.entries", "entries must be a list of {id, name, screen, ...}")
        entries = []
    seed_ids, seen = set(), set()
    for i, sd in enumerate(seeds):
        sid = sd.get("id") if isinstance(sd, dict) else sd
        if not isinstance(sid, str) or not sid:
            add(sev, "R-ENTRY", f"meta.demo.seeds[{i}]", "a seed is a non-empty string or an object {id, name}")
            continue
        if sid in seen:
            add(sev, "R-ENTRY", f"meta.demo.seeds[{i}] id={sid!r}", f"seed id {sid!r} is used twice — ids must be unique")
        seen.add(sid)
        seed_ids.add(sid)

    screen_by_id = {s["id"]: s for s in screens if isinstance(s, dict) and isinstance(s.get("id"), str)}
    persona_ids = set(persona_role)
    seen, defaults = set(), []
    for i, e in enumerate(entries):
        if not isinstance(e, dict):
            add(sev, "R-ENTRY", f"meta.demo.entries[{i}]", "an entry must be an object {id, name, screen, ...}")
            continue
        eid = e.get("id")
        where = f"meta.demo.entries[{i}] id={eid!r}"
        for field in ("id", "name", "screen"):
            if not isinstance(e.get(field), str) or not e.get(field):
                add(sev, "R-ENTRY", where, f"entry is missing its {field!r} — every entry needs id, name and screen")
        if isinstance(eid, str) and eid:
            if eid in seen:
                add(sev, "R-ENTRY", where, f"entry id {eid!r} is used twice — ids must be unique")
            seen.add(eid)
        if e.get("default") is True:
            defaults.append(eid)
        scr, role, per, seed = (e.get(k) for k in ("screen", "role", "persona", "seed"))
        if isinstance(scr, str) and scr and scr not in screen_by_id:
            add(sev, "R-ENTRY", where, f"screen {scr!r} is not a screen in this registry — use one of its screens[].id")
        if isinstance(role, str) and role and role not in role_ids:
            add(sev, "R-ENTRY", where, f"role {role!r} is not in meta.roles — declare it or fix the entry")
        if isinstance(per, str) and per and per not in persona_ids:
            add(sev, "R-ENTRY", where, f"persona {per!r} is not in meta.personas — declare it or fix the entry")
        if isinstance(seed, str) and seed and seed not in seed_ids:
            add(sev, "R-ENTRY", where, f"seed {seed!r} is not in meta.demo.seeds — declare it or fix the entry")
        if (isinstance(per, str) and per in persona_role and isinstance(role, str) and role
                and persona_role[per] != role):
            add(sev, "R-ENTRY", where,
                f"persona {per!r} belongs to role {persona_role[per]!r}, but the entry starts as role {role!r} — "
                "pick a persona of that role or change the role")
        allowed = screen_by_id.get(scr, {}).get("roles") if isinstance(scr, str) else None
        if (isinstance(role, str) and role in role_ids and role not in admin_ids
                and isinstance(allowed, list) and allowed and role not in allowed):
            add(sev, "R-ENTRY", where,
                f"role {role!r} cannot see screen {scr!r} (screens[].roles allows {', '.join(map(str, allowed))}) — "
                "the entry would fall through to another screen; pick a role the screen allows")
    if len(defaults) > 1:
        add(sev, "R-ENTRY", "meta.demo.entries",
            f"{len(defaults)} entries have default: true ({', '.join(repr(d) for d in defaults)}) — at most one may")


def _check_research(add, reg, components, screens, base_dir):
    """R-RESEARCH: the study records still point at something. A screen removed after a study closed
    leaves a dangling target that is worth seeing and not worth failing a build over, so WARN always."""
    research = reg.get("research")
    if research is None:
        return
    if not isinstance(research, dict) or not isinstance(research.get("studies", []), list):
        add(WARN, "R-RESEARCH", "research", "research must be an object {populated, studies[]}")
        return
    ia = reg.get("ia") if isinstance(reg.get("ia"), dict) else {}
    flow = reg.get("flow") if isinstance(reg.get("flow"), dict) else {}
    stories = [s for s in flow.get("stories") or [] if isinstance(s, dict)]
    known = {"job": set(_ids_of(ia.get("jobs") or [])), "rule": set(_ids_of(ia.get("rules") or [])),
             "screen": set(_ids_of(screens)), "component": set(_ids_of(components)),
             "story": {s.get("id") for s in stories} | {s.get("title") for s in stories}}
    for i, study in enumerate(research.get("studies") or []):
        if not isinstance(study, dict):
            add(WARN, "R-RESEARCH", f"research.studies[{i}]", "a study must be an object — research.py writes them")
            continue
        sid = study.get("id")
        where = f"research.studies[{i}] id={sid!r}"
        if not (isinstance(sid, str) and re.match(r"^rs-[a-z0-9-]+$", sid)):
            add(WARN, "R-RESEARCH", where, "a study id looks like rs-<kebab>")
        if study.get("status") not in ("draft", "approved", "fielding", "analysed", "applied"):
            add(WARN, "R-RESEARCH", where, f"unknown status {study.get('status')!r}")
        for t in study.get("targets") or []:
            if isinstance(t, dict) and t.get("kind") in known and t.get("id") not in known[t.get("kind")]:
                add(WARN, "R-RESEARCH", where, f"target {t.get('kind')}:{t.get('id')} is no longer in this registry")
        for ev in study.get("evidence") or []:
            if not isinstance(ev, dict) or ev.get("dropped"):
                continue
            if isinstance(ev.get("withheld"), dict) and ev["withheld"]:
                continue        # left out of this hand-off on purpose: the row and its sha256 stay, the file is absent
            src = ev.get("file")
            if not (isinstance(src, str) and base_dir and os.path.isfile(os.path.join(base_dir, src))):
                add(WARN, "R-RESEARCH", where, f"evidence {ev.get('id')!r} is missing on disk: {src!r}")


def _check_coverage(add, reg):
    """R-COVERAGE / R-CONTENT / R-IA-NEST — all advisory (ADVISORY_CODES). Every check starts from
    "is the slice there", so a project with no `ia`, no `content` or no `flow` gets nothing."""
    for kind in ("ia", "flow", "content", "erd"):
        node = reg.get(kind)
        if isinstance(node, dict) and kind in node:
            add(WARN, "R-IA-NEST", kind,
                f"{kind}.{kind} is a nested copy of the slice's own name — `slice.py set {kind} {kind}.x` "
                f"writes {kind}.x, not {kind}.{kind}.x. Move its contents up and delete the key")
    ia = reg.get("ia") if isinstance(reg.get("ia"), dict) else {}
    flow = reg.get("flow") if isinstance(reg.get("flow"), dict) else {}
    content = reg.get("content") if isinstance(reg.get("content"), dict) else {}
    jobs = ia.get("jobs") if isinstance(ia.get("jobs"), list) else []
    stories = [s for s in (flow.get("stories") if isinstance(flow.get("stories"), list) else [])
               if isinstance(s, dict)]
    if flow.get("populated"):
        linked = set()
        for s in stories:
            js = s.get("jobs")
            linked.update(j for j in (js if isinstance(js, list) else []) if isinstance(j, str))
        for jid in _ids_of(jobs):
            if jid not in linked:
                add(WARN, "R-COVERAGE", f"ia.jobs id={jid!r}",
                    "no story lists this job in jobs[] — run /pb:plan --flow (a gap-fill pass appends one)")
        for i, s in enumerate(stories):
            sc = s.get("scenarios")
            if not (isinstance(sc, list) and sc):
                add(WARN, "R-COVERAGE", f"flow.stories[{i}] {s.get('title') or s.get('id') or ''}".rstrip(),
                    "story has no scenarios[] — a story with nothing to run covers nothing")
    if jobs and not (isinstance(content.get("terms"), list) and content.get("terms")):
        add(WARN, "R-CONTENT", "content.terms",
            "ia.jobs[] holds jobs but the glossary is empty — /pb:clarify drafts content.terms[] from them")
    if flow.get("populated") and not (isinstance(content.get("strings"), list) and content.get("strings")):
        add(WARN, "R-CONTENT", "content.strings",
            "the flow is populated but content.strings[] is empty — /pb:plan --content authors the wording deck")


def _nav_edges(base_dir):
    """The screen→screen links the render bodies make (data-go / data-nav / setProtoScreen / nav-prop
    literals), as a list of (from, to) pairs — the SAME derivation `logic_extract` feeds the site map and
    window.PB_LOGIC.nav, not a second parser. None when it cannot be derived (no project folder, or the
    extractor failed): the nav-based checks are then skipped, never guessed."""
    if not base_dir or not os.path.isfile(os.path.join(base_dir, "registry.json")):
        return None
    try:
        edges = _logic_extract.extract(base_dir)["nav"]["edges"]
    except (Exception, SystemExit):
        return None
    return [(e[0], e[1]) for e in edges if isinstance(e, (list, tuple)) and len(e) == 2]


def _check_flows(add, reg, base_dir=None):
    """R-FLOWS — flow.flows[] (schema 15, docs/flow-canvas-spec.md). Runs only when flow.flows exists and
    is non-empty. ERROR: a bad shape; an id in entry / screens / decisions / ends / exits that does not
    resolve; a screen in two flows' screens; a flow without an entry or without ≥ 1 end; a duplicate
    flow id. WARN: a nav link leaving a flow with no matching exits[] entry; a screen in no flow; a flow
    from whose entry no end is reachable."""
    flow = reg.get("flow")
    if not isinstance(flow, dict) or "flows" not in flow:
        return
    flows = flow["flows"]
    if flows in (None, []):
        return
    if not isinstance(flows, list):
        add(ERROR, "R-FLOWS", "flow.flows", "flow.flows must be an array")
        return
    screens = reg.get("screens") if isinstance(reg.get("screens"), list) else []
    screen_ids = set(_ids_of(screens))
    flow_ids = set()
    for f in flows:
        if isinstance(f, dict) and isinstance(f.get("id"), str) and f.get("id"):
            flow_ids.add(f["id"])

    home = {}            # screen id -> the flow id that holds it
    seen_flow = {}
    for i, f in enumerate(flows):
        if not isinstance(f, dict):
            add(ERROR, "R-FLOWS", f"flow.flows[{i}]", "a flow must be an object")
            continue
        fid = f.get("id")
        where = f"flow.flows[{i}]" + (f" id={fid!r}" if isinstance(fid, str) and fid else "")
        if not (isinstance(fid, str) and fid):
            add(ERROR, "R-FLOWS", where, "a flow needs an id")
        elif fid in seen_flow:
            add(ERROR, "R-FLOWS", where, f"duplicate flow id (also flow.flows[{seen_flow[fid]}])")
        else:
            seen_flow[fid] = i
        if not (isinstance(f.get("name"), str) and f.get("name")):
            add(ERROR, "R-FLOWS", where, "a flow needs a name")

        entry = f.get("entry")
        if not (isinstance(entry, str) and entry):
            add(ERROR, "R-FLOWS", where, "a flow needs an entry screen")
        elif entry not in screen_ids:
            add(ERROR, "R-FLOWS", f"{where}.entry", f"{entry!r} is not a screen id")

        own = f.get("screens")
        if not isinstance(own, list):
            add(ERROR, "R-FLOWS", where, "a flow needs a screens[] array")
            own = []
        mine = set()
        for sid in own:
            if not (isinstance(sid, str) and sid in screen_ids):
                add(ERROR, "R-FLOWS", f"{where}.screens", f"{sid!r} is not a screen id")
                continue
            if sid in mine:
                add(ERROR, "R-FLOWS", f"{where}.screens", f"screen {sid!r} is listed twice in this flow")
                continue
            mine.add(sid)
            if sid in home and home[sid] != fid:
                add(ERROR, "R-FLOWS", f"{where}.screens",
                    f"screen {sid!r} is already in flow {home[sid]!r} — a screen belongs to exactly one flow "
                    "(reach it from another flow through exits[])")
            else:
                home.setdefault(sid, fid)

        ends = f.get("ends")
        end_ids = set()
        if not (isinstance(ends, list) and ends):
            add(ERROR, "R-FLOWS", where, "a flow needs at least one end (ends[])")
            ends = []
        for j, e in enumerate(ends):
            ewhere = f"{where}.ends[{j}]"
            if not isinstance(e, dict):
                add(ERROR, "R-FLOWS", ewhere, "an end must be an object")
                continue
            eid = e.get("id")
            if not (isinstance(eid, str) and eid):
                add(ERROR, "R-FLOWS", ewhere, "an end needs an id")
            else:
                if eid in end_ids:
                    add(ERROR, "R-FLOWS", ewhere, f"duplicate end id {eid!r} in this flow")
                end_ids.add(eid)
            if not (isinstance(e.get("from"), str) and e.get("from") in screen_ids):
                add(ERROR, "R-FLOWS", ewhere, f"from {e.get('from')!r} is not a screen id")

        decisions = f.get("decisions")
        if decisions is not None and not isinstance(decisions, list):
            add(ERROR, "R-FLOWS", f"{where}.decisions", "decisions must be an array")
            decisions = []
        decision_ids = set()
        for j, d in enumerate(decisions or []):
            dwhere = f"{where}.decisions[{j}]"
            if not isinstance(d, dict):
                add(ERROR, "R-FLOWS", dwhere, "a decision must be an object")
                continue
            did = d.get("id")
            if not (isinstance(did, str) and did):
                add(ERROR, "R-FLOWS", dwhere, "a decision needs an id")
            else:
                if did in decision_ids or did in end_ids:
                    add(ERROR, "R-FLOWS", dwhere, f"duplicate id {did!r} among this flow's decisions and ends")
                decision_ids.add(did)
            if not (isinstance(d.get("from"), str) and d.get("from") in screen_ids):
                add(ERROR, "R-FLOWS", dwhere, f"from {d.get('from')!r} is not a screen id")
            branches = d.get("branches")
            if not isinstance(branches, list):
                add(ERROR, "R-FLOWS", dwhere, "a decision needs a branches[] array")
                continue
            for k, b in enumerate(branches):
                to = b.get("to") if isinstance(b, dict) else None
                if not isinstance(to, str):
                    add(ERROR, "R-FLOWS", f"{dwhere}.branches[{k}]", "a branch needs a `to`")
                elif to.startswith("flow:"):
                    if to[5:] not in flow_ids:
                        add(ERROR, "R-FLOWS", f"{dwhere}.branches[{k}]", f"{to!r} is not a flow id")
                elif to not in screen_ids and to not in end_ids:
                    add(ERROR, "R-FLOWS", f"{dwhere}.branches[{k}]",
                        f"{to!r} is neither a screen id nor one of this flow's end ids")

        exits = f.get("exits")
        if exits is not None and not isinstance(exits, list):
            add(ERROR, "R-FLOWS", f"{where}.exits", "exits must be an array")
            exits = []
        for j, x in enumerate(exits or []):
            xwhere = f"{where}.exits[{j}]"
            if not isinstance(x, dict):
                add(ERROR, "R-FLOWS", xwhere, "an exit must be an object")
                continue
            to = x.get("to")
            if not isinstance(to, str) or not (to.startswith("flow:") or to.startswith("screen:")):
                add(ERROR, "R-FLOWS", xwhere, f"to {to!r} must be \"flow:<flow id>\" or \"screen:<screen id>\"")
            elif to.startswith("flow:") and to[5:] not in flow_ids:
                add(ERROR, "R-FLOWS", xwhere, f"{to!r} is not a flow id")
            elif to.startswith("screen:") and to[7:] not in screen_ids:
                add(ERROR, "R-FLOWS", xwhere, f"{to!r} is not a screen id")
            if not (isinstance(x.get("from"), str) and x.get("from") in screen_ids):
                add(ERROR, "R-FLOWS", xwhere, f"from {x.get('from')!r} is not a screen id")

    # ── WARN: screens in no flow ────────────────────────────────────────────
    for sid in _ids_of(screens):
        if sid not in home:
            add(WARN, "R-FLOWS-GAP", f"screens id={sid!r}", "screen is in no flow — it shows in the Canvas \"Unassigned\" lane")

    edges = _nav_edges(base_dir)
    if edges is None:
        return          # the nav links cannot be derived: skip the two nav-based WARNs rather than guess

    # ── WARN: a nav link that leaves its flow with no exits[] entry ─────────
    exit_by_from = {}
    for f in flows:
        if isinstance(f, dict) and isinstance(f.get("exits"), list):
            for x in f["exits"]:
                if isinstance(x, dict) and isinstance(x.get("from"), str) and isinstance(x.get("to"), str):
                    exit_by_from.setdefault(x["from"], set()).add(x["to"])
    for a, b in sorted(set(edges)):
        if a not in home or b not in home or home[a] == home[b]:
            continue
        if not ({"flow:" + home[b], "screen:" + b} & exit_by_from.get(a, set())):
            add(WARN, "R-FLOWS-GAP", f"flow {home[a]!r}",
                f"screen {a!r} links to {b!r} (flow {home[b]!r}) but the flow has no exits[] entry for it — "
                f"add {{to: \"flow:{home[b]}\", from: \"{a}\"}}")

    # ── WARN: no end reachable from the entry ───────────────────────────────
    out = {}
    for a, b in edges:
        out.setdefault(a, set()).add(b)
    for i, f in enumerate(flows):
        if not (isinstance(f, dict) and isinstance(f.get("entry"), str) and f.get("entry") in screen_ids
                and isinstance(f.get("ends"), list) and f["ends"] and isinstance(f.get("screens"), list)):
            continue          # already an ERROR above
        mine = {s for s in f["screens"] if isinstance(s, str)}
        end_from = {}
        for e in f["ends"]:
            if isinstance(e, dict) and isinstance(e.get("id"), str):
                end_from[e["id"]] = e.get("from")
        branch_to = {}
        for d in f.get("decisions") or []:
            if isinstance(d, dict) and isinstance(d.get("from"), str) and isinstance(d.get("branches"), list):
                for b in d["branches"]:
                    if isinstance(b, dict) and isinstance(b.get("to"), str):
                        branch_to.setdefault(d["from"], set()).add(b["to"])
        reached, ends_hit, todo = set(), set(), [f["entry"]]
        while todo:
            s = todo.pop()
            if s in reached:
                continue
            reached.add(s)
            for t in out.get(s, ()):
                if t in mine:
                    todo.append(t)
            for t in branch_to.get(s, ()):
                if t in end_from:
                    ends_hit.add(t)
                elif t in mine:
                    todo.append(t)
        ends_hit |= {eid for eid, frm in end_from.items() if frm in reached}
        if not ends_hit:
            add(WARN, "R-FLOWS-GAP", f"flow.flows[{i}] id={f.get('id')!r}",
                "no end is reachable from the entry screen through the links, decisions and ends declared — "
                "an end's `from` screen, or a decision branch to it, must be reachable")


def _size_classes(meta):
    devs = meta.get("devices") if isinstance(meta.get("devices"), list) else []
    return {_DEVICE_CLASS[d] for d in devs if d in _DEVICE_CLASS}


def _style_of(item, base_dir):
    src = item.get("styleSrc")
    if not src or base_dir is None:
        return None
    try:
        with open(os.path.normpath(os.path.join(base_dir, src)), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def _check_styles(add, meta, components, screens, comp_by_id, base_dir, hex_px_sev, strict):
    """styleSrc sheets are scoped, token-only and use container queries; and when the project
    says it is responsive, every screen can reach a rule that adapts it."""
    for kind, items in (("component", components), ("screen", screens)):
        for i, item in enumerate(items):
            if not isinstance(item, dict) or not item.get("styleSrc"):
                continue
            where = f"{kind}s[{i}] id={item.get('id', '')!r}"
            css = _style_of(item, base_dir)
            if css is None:
                if base_dir is not None:
                    add(ERROR, "R-STYLESRC", where, f"styleSrc file not found: {item['styleSrc']}")
                continue
            css = _CSS_COMMENT.sub("", css)
            if _MEDIA_SIZE.search(css):
                add(ERROR if strict else WARN, "R-STYLE-MEDIA", where,
                    "a size @media rule answers the browser window, not the device frame — "
                    "use @container pb-screen (min-width: …) (see pb/template/product.css)")
            scope = (".c-" if kind == "component" else ".s-") + item.get("id", "")
            for pre in _CSS_PRELUDE.findall(css):
                pre = pre.strip()
                if not pre or pre.startswith("@") or re.fullmatch(r"(from|to|[\d.]+%)(\s*,\s*(from|to|[\d.]+%))*", pre):
                    continue
                for sel in (x.strip() for x in pre.split(",")):
                    if sel and not re.match(re.escape(scope) + r"(?![\w-])", sel):
                        add(WARN, "R-STYLE-SCOPE", where,
                            f"selector {sel!r} is not scoped to {scope} — a sheet styles its own "
                            f"root class and what is inside it, never another item")
                        break
            body = _CONTAINER_PRELUDE.sub("{", css)
            for m in dict.fromkeys(_HEX.findall(body)):
                add(hex_px_sev, "R-HEX", where, f"raw hex {m} in styleSrc — use a token (Principle 2)")
            for m in dict.fromkeys(_PX.findall(body)):
                add(hex_px_sev, "R-PX", where, f"raw px {m} in styleSrc — use a token (Principle 2)")

    classes = _size_classes(meta)
    responsive = meta.get("responsive")
    if len(classes) < 2:
        return
    if responsive is None:
        # An older project that was never asked. Asking is /pb:build §1b's job, before its next
        # screen/component write — an additive field must not turn an existing project's CI red.
        return
    if responsive is False:
        add(WARN, "R-RESPONSIVE", "meta.responsive",
            f"meta.responsive is false but meta.devices spans {len(classes)} size classes — the "
            "other frames show an unadapted layout; trim meta.devices to the primary device")
        return

    texts = {}

    def text_of(item):
        key = id(item)
        if key not in texts:
            texts[key] = (_body_of(item, base_dir) or "") + "\n" + (_style_of(item, base_dir) or "")
        return texts[key]

    for i, scr in enumerate(screens):
        if not isinstance(scr, dict):
            continue
        seen, stack, adapts = set(), [scr], False
        while stack and not adapts:
            it = stack.pop()
            t = text_of(it)
            if _ADAPTS.search(t) or _R_UTIL.search(t):
                adapts = True
                break
            for oid in _PBUSE.findall(t):
                if oid not in seen and isinstance(comp_by_id.get(oid), dict):
                    seen.add(oid)
                    stack.append(comp_by_id[oid])
        if not adapts:
            add(WARN, "R-RESPONSIVE", f"screens[{i}] id={scr.get('id', '')!r}",
                f"meta.responsive is true across {', '.join(sorted(classes))} but nothing this screen "
                "renders adapts — no @container rule and no r-* size-class utility in its body, its "
                "styleSrc, or any component it composes")


def _check_token_refs(add, reg, components, screens, base_dir, resolved):
    """R-TOKENREF — a render body asks for a custom property that nothing will ever set.

    The inverse of the unused-token count in --report, and the one that actually breaks a screen:
    an unresolvable `var(--x)` makes the browser drop the whole declaration, silently, with no
    console error. It happens when a token is renamed or retired and consumers still say the old
    name, when a `$value` aliases something missing, or when a `$value` is a composite (shadow,
    typography) that a single custom property cannot hold.

    WHAT COUNTS AS A PRODUCER — getting this wrong is what makes a rule like this useless. Three
    things legitimately set a custom property, and the first draft of this rule knew only the first:
      1. the project's tokens (alias-resolved; composites are skipped, so they read as absent)
      2. the SHELL, which declares 58 of its own (`--border`, `--font-body`, `--bg-soft`, …)
      3. a render body, for a component-scoped property it sets and reads itself
         (`--pb-stat-tone-bg`) or that a parent sets inline on its root (`--pb-tt-max`)
    Resolving against (1) alone reported every golden component and both demo screens — all false.

    AND A FALLBACK CHANGES THE QUESTION. `var(--x, y)` is a deliberate statement that `--x` may be
    unset, so an absent name there is the design working, not a defect. It has exactly one failure
    mode, and it is the nastiest in this whole class: if `--x` EXISTS but resolves to nothing, the
    fallback does NOT apply — the declaration is invalid and is dropped. So:

        no fallback + no producer      -> a finding
        fallback    + resolves empty   -> a finding (the trap)
        fallback    + simply absent    -> not a finding, ever

    A name composed at runtime (`var(--bg-${tone}-muted)`) is not a name until it runs; those are
    counted and reported as information. With no shell to read the rule does not run at all — a
    check that cannot see one of its three producers is worse than no check.

    Returns the count of runtime-composed references, which --report prints as information.
    """
    shell_vars = _shell_custom_props()
    if shell_vars is None:
        return 0

    bodies = {}
    for kind, items in (("component", components), ("screen", screens)):
        for i, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            body = _body_of(item, base_dir)
            if body and "--" in body:
                bodies[(kind, i)] = body
    # Producer 3, collected across ALL bodies: the component that SETS `--pb-tt-max` on a root is
    # usually not the one that reads it.
    body_vars = set()
    for body in bodies.values():
        body_vars |= set(_CUSTOM_PROP_ANY.findall(body))
    producers = set(resolved) | shell_vars | body_vars
    empty = {n for n, v in resolved.items() if isinstance(v, str) and not v.strip()}

    dynamic = 0
    for (kind, i), body in bodies.items():
        if "var(--" not in body:
            continue
        dangling, trapped = set(), set()
        for m in _VAR_REF.finditer(body):
            name, fallback = m.group(1), bool(m.group(2))
            if not name or _VAR_DYNAMIC.search(name):
                dynamic += 1
            elif name in empty:
                trapped.add(name)
            elif not fallback and name not in producers:
                dangling.add(name)
        if not dangling and not trapped:
            continue
        item = (components if kind == "component" else screens)[i]
        where = f"{kind}s[{i}] id={item.get('id', '')!r}"
        if dangling:
            add(WARN, "R-TOKENREF", where,
                "body references var(--%s) with no fallback, and nothing sets %s — not the token "
                "document, not the shell, not any render body. The declaration is dropped silently."
                % ("), var(--".join(sorted(dangling)), "it" if len(dangling) == 1 else "them"))
        if trapped:
            add(WARN, "R-TOKENREF", where,
                "token(s) %s exist but resolve to nothing, so var(--…, fallback) does NOT fall "
                "back — a fallback applies only when a property is UNSET. Give them a value or "
                "remove them." % ", ".join(sorted(trapped)))
    return dynamic


def _check_prop_types(add, comp, where):
    """R-PROPTYPE — a collection prop whose declared type and default disagree (D-26).

    Two shapes, both measured on a real project and both wrong in the hand-off bundle a
    developer receives:
      1. type array/object, default a string   — `{"type":"array","default":"[{name:'…'}]"}`
      2. type string, default a collection lit — `{"type":"string","default":"[]"}`

    Why it matters beyond documentation: the design-system site builds a demo from
    `default`, so a component whose body does `props.rows.map(...)` gets the STRING `'[]'`
    and throws. 11 of 133 components on the real project fail exactly this way. The
    prototype is unaffected — there a parent passes real props via pbUse and the default
    never fires — which is why nothing caught it until the second site existed.
    """
    for j, pr in enumerate(comp.get("properties") or []):
        if not isinstance(pr, dict):
            continue
        typ, dflt, pid = pr.get("type"), pr.get("default"), pr.get("id", f"#{j}")
        if typ in ("array", "object") and isinstance(dflt, str):
            add(WARN, "R-PROPTYPE", f"{where} properties[{pid!r}]",
                f"type {typ!r} but default is a string ({dflt[:40]!r}…) — a demo built from "
                f"this default gets a string, not a {typ}; use a real {typ} literal")
        elif typ == "string" and isinstance(dflt, str) and _COLLECTION_LITERAL.match(dflt):
            add(WARN, "R-PROPTYPE", f"{where} properties[{pid!r}]",
                f"default {dflt[:40]!r} looks like a collection but type is 'string' — "
                f"declare \"type\":\"array\" (or \"object\") and give a real literal")


# ── the props contract: R-PROP-DECLARED · R-PROP-USED ───────────────────────────────────
# `properties[]` is what three consumers believe a component takes: the design-system site
# builds its demo and its variant grid from it, and the Figma and React hand-offs lower it
# into component properties. A body that reads a prop nobody declared, or a declared option
# the body never renders, makes all three describe a component that does not exist.
#
# WIRING props are skipped by R-PROP-DECLARED: runtime attributes a parent hands an atom to
# pass straight through (`dataNav`, `dataAction`, `id`, `className`, `full`, …). Three sources,
# none invented here: the set registry_to_figma.instance_props drops as "prototype-runtime
# attrs, not DS properties"; the id / class props logic_extract counts as DOM-handle producers
# (`idPrefix`, `cls`, `wrapClass`, `rowClass`); and the DOM's own wiring attributes (`htmlFor`,
# `href`, `tabIndex`, `roles` → data-roles). Measured: without this guard every button in the
# golden fixture and 9 of the 10 reads one real project's button makes are reported, none a variant.
_WIRING_PROP = re.compile(
    r"^(?:data[A-Z_$][\w$]*|data-[\w-]+|aria[A-Z][\w$]*|aria-[\w-]+|on[A-Z][\w$]*"
    r"|id|idPrefix|key|className|class|cls|wrapClass|rowClass|htmlFor|href|tabIndex|roles"
    r"|full|dir|gap|padding|maxWidth|grow|align|justify)$")
_OBJECT_PROTO = {"hasOwnProperty", "toString", "toLocaleString", "valueOf", "constructor",
                 "isPrototypeOf", "propertyIsEnumerable"}
# `var p = props || {};` — the body reads its props through another name.
_PROPS_ALIAS = re.compile(r"\b(?:var|let|const)\s+([A-Za-z_$][\w$]*)\s*=\s*props\s*"
                          r"(?:\|\|\s*\{\s*\}\s*)?(?=[;,\n)])")
# `var { tone, size: sz, state = 'default', ...rest } = props;`
_PROPS_DESTRUCT = re.compile(r"\b(?:var|let|const)\s*\{([^}]*)\}\s*=\s*(?:props|\(\s*props\b)")
_CALL_KEYWORD_TAIL = re.compile(r"(?:^|[^\w$])(?:if|while|for|switch|catch|return|typeof|void|in|of)\s*$")
_MEMBERSHIP_TESTS = {"if", "while", "switch", "indexOf", "lastIndexOf", "includes", "has",
                     "hasOwnProperty", "test", "match", "search", "startsWith", "endsWith"}


def _blank_strings(code):
    """`code` with the inside of every '…' and "…" literal blanked to spaces, quotes kept — so a
    read scan never mistakes markup text (`'<i>props.tone</i>'`) for a read. Template literals
    are left whole: their `${…}` holes are code. Run on comment-stripped text."""
    out, i, n, q = [], 0, len(code), None
    while i < n:
        c = code[i]
        if q:
            if c == "\\" and i + 1 < n:
                out.append("  ")
                i += 2
                continue
            if c == q or c == "\n":
                q = None
                out.append(c)
            else:
                out.append(" ")
            i += 1
            continue
        if c in ("'", '"'):
            q = c
        elif c == "`":                         # copy the template through untouched
            j = i + 1
            while j < n and code[j] != "`":
                j += 2 if code[j] == "\\" else 1
            out.append(code[i:j + 1])
            i = j + 1
            continue
        out.append(c)
        i += 1
    return "".join(out)


def _props_names(text):
    """The names `props` is read through in a body: `props` itself plus any plain alias."""
    names = {"props"}
    names |= {m.group(1) for m in _PROPS_ALIAS.finditer(text)}
    return names


def _prop_reads(text, names):
    """Every prop name a (comment-stripped) body reads: `props.x`, `props?.x`, `props['x']`, an
    alias's `p.x`, and destructured keys. Object-prototype names are not props."""
    alt = "|".join(re.escape(n) for n in sorted(names))
    rx = re.compile(r"(?<![\w$.])(?:%s)\s*(?:\?\.|\.)\s*([A-Za-z_$][\w$]*)"
                    r"|(?<![\w$.])(?:%s)\s*\[\s*(['\"])([^'\"\\]+)\2\s*\]" % (alt, alt))
    reads = set()
    for m in rx.finditer(text):
        reads.add(m.group(1) or m.group(3))
    for m in _PROPS_DESTRUCT.finditer(text):
        for part in m.group(1).split(","):
            key = re.split(r"[:=]", part, 1)[0].strip()
            if key and not key.startswith("..."):
                reads.add(key.strip("'\""))
    return reads - _OBJECT_PROTO


def _props_escape_whole(text, names):
    """True when the whole props object leaves the body — handed to a call (`helper(props)`,
    `pbUse('x', props)`, `Object.assign({}, props)`) or spread (`...props`). Its values may then
    be rendered somewhere this scan cannot see, so R-PROP-USED stays silent rather than guess."""
    alt = "|".join(re.escape(n) for n in sorted(names))
    if re.search(r"\.\.\.\s*(?:%s)\b" % alt, text):
        return True
    for m in re.finditer(r"(\(|,)\s*(?:%s)\s*(?=[,)])" % alt, text):
        before = text[:m.start()].rstrip()
        if re.match(r"[^)]*\)\s*(?:=>|\{)", text[m.end():]) or \
                re.search(r"\bfunction\s*[\w$]*\s*\([^)]*$", text[:m.end()]):
            continue              # a parameter list — `function renderCmpX(props) {`, `(props) =>`
        if m.group(1) == "(":
            if not before or not re.search(r"[\w$\])]$", before) or _CALL_KEYWORD_TAIL.search(before):
                continue          # `if (props)` is a test, not a hand-off
        return True
    return False


def _prop_passes_through(text, pid, names):
    """True when the prop's value flows into output or a child UNBRANCHED — concatenated into
    markup (`'btn--' + props.tone`, `${props.tone}`), set as an object value (`tone: props.tone`,
    a pbUse child's prop), or passed to a call. Every value then reaches the DOM, so which of
    them are styled is a question for CSS this scan cannot read; the rule stays silent."""
    alt = "|".join(re.escape(n) for n in sorted(names))
    ref = r"(?:(?:%s)\s*(?:\?\.|\.)\s*%s(?![\w$])|(?:%s)\s*\[\s*['\"]%s['\"]\s*\])" % (
        alt, re.escape(pid), alt, re.escape(pid))
    fallback = r"(?:\s*(?:\|\||\?\?)\s*(?:'[^'\n]*'|\"[^\"\n]*\"|[\w$.]+))?"

    def flows(r):
        # A value, not a test: `+ (props.state === 'x' ? …)` compares the prop, it does not
        # hand it on, so a comparison or `&&` / `?` straight after the reference disqualifies it.
        v = r + r"(?!\s*(?:[=!]==?|[<>]=?|&&|\?(?![?.])))"
        if any(re.search(p, text) for p in (
                r"\+\s*\(?\s*" + v,                              # '…' + props.x
                r + fallback + r"\s*\)?\s*\+",                   # props.x + '…'
                r"\$\{\s*" + v,                                  # `${props.x}`
                r"[\w$'\"\]]\s*:\s*\(?\s*" + v)):                # { tone: props.x } · a : props.x
            return True
        # helper(props.x) — but a membership TEST is not a hand-off: `STATES.indexOf(props.state)`
        # whitelists the value and the branch after it still decides what renders. Counting it
        # hid a real project's programme card, whose declared 'joined' state falls back to 'live'.
        for m in re.finditer(r"([\w$]+)\s*\(\s*" + r + fallback + r"\s*[,)]", text):
            if m.group(1) not in _MEMBERSHIP_TESTS:
                return True
        return False

    if flows(ref):
        return True
    # one hop through a local that HOLDS the value (any fallback after it, but not a comparison):
    # `var tone = props.tone || 'default';` · `, state = props.state || (…);` then `'x--' + tone`
    for m in re.finditer(r"(?:\b(?:var|let|const)\s+|,\s*)([A-Za-z_$][\w$]*)\s*=\s*\(?\s*" + ref
                         + r"\s*(?:\|\||\?\?|\)|[;,\n])", text):
        if flows(r"(?<![\w$.])%s(?![\w$])" % re.escape(m.group(1))):
            return True
    return False


def _option_rendered(text, pid, value, default, names):
    """Whether the body can render option `value` of prop `pid` — the R-PROP-USED test.

    Five ways a value counts as rendered, each a false-positive guard measured on a real body:
      1. it is the prop's `default` — the fall-through every `=== 'other'` branch leaves
         (golden `button`: `props.state === 'disabled'`; `'default'` is never written). With no
         `default` declared the FIRST option is the fall-through (a `ds-link` with options
         link · brand, whose body tests 'brand' only);
      2. it appears as a quoted literal anywhere in the code — a branch, a whitelist, a case;
      3. it is an object KEY — a lookup table (`var TONE = { muted: … }; TONE[props.tone]`);
      4. a boolean option (`true`/`false`, JSON or string) on a prop the body tests for
         truthiness or against a bare boolean (`if (props.dots)`, `!!props.caret`,
         `props.coverage !== false`);
      5. the prop passes through unbranched (see _prop_passes_through — checked by the caller).
    """
    v = _js_value(value)
    if default is not None and _js_value(default) == v:
        return True
    ev = re.escape(v)
    if re.search(r"(['\"`])%s\1" % ev, text):
        return True
    if re.search(r"(?:(?<![\w$.-])%s|(['\"])%s\1)\s*:(?!:)" % (ev, ev), text):
        return True
    if v in ("true", "false"):
        alt = "|".join(re.escape(n) for n in sorted(names))
        ref = r"(?:%s)\s*\.\s*%s(?![\w$])" % (alt, re.escape(pid))
        if re.search(ref + r"\s*(?:&&|\|\||\?(?![?.])|\)|[=!]==?\s*(?:true|false)\b)", text) or \
           re.search(r"!\s*" + ref, text):
            return True
    return False


def _js_value(value):
    """An option value as the body would write it: JSON booleans are `true`/`false` (Python's
    `str(True)` is 'True', which no JS body ever compares against)."""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _check_props(add, comp, where, body, strict):
    """R-PROP-DECLARED + R-PROP-USED for one component. Comments are stripped first, so a
    header that mentions `props.legacy` or a retired option is not read as code."""
    if not isinstance(body, str) or not body.strip():
        return
    text = strip_comments(body)          # literals kept: an option is matched against them
    bare = _blank_strings(text)          # literals blanked: markup text is never a read
    names = _props_names(bare)
    declared = {}
    for pr in comp.get("properties") or []:
        if isinstance(pr, dict):
            pid = pr.get("id") or pr.get("name")
            if isinstance(pid, str) and pid:
                declared[pid] = pr

    reads = _prop_reads(bare, names)
    undeclared = sorted(n for n in reads - set(declared)
                        if not _WIRING_PROP.match(n))
    if undeclared:
        add(ERROR if strict else WARN, "R-PROP-DECLARED", where,
            "body reads %s, which properties[] does not declare — the design-system demo and "
            "variant grid, and the Figma / React hand-offs, cannot see %s; declare each (type + "
            "default) or stop reading it" % (", ".join("props." + n for n in undeclared),
                                             "it" if len(undeclared) == 1 else "them"))

    if _props_escape_whole(bare, names):
        return
    for pid, pr in declared.items():
        opts = pr.get("options")
        if not isinstance(opts, list) or not opts or _prop_passes_through(bare, pid, names):
            continue
        default = pr.get("default")
        if default is None:
            first = opts[0].get("value") if isinstance(opts[0], dict) else opts[0]
            default = first if not isinstance(first, (dict, list)) else None
        missing = []
        for o in opts:
            val = o.get("value") if isinstance(o, dict) else o
            if val is None or isinstance(val, (dict, list)):
                continue
            if not _option_rendered(text, pid, val, default, names):
                missing.append(_js_value(val))
        if not missing:
            continue
        is_state = pid == "state"
        how = ("the body never reads props.%s at all" % pid if pid not in reads else
               "no branch, literal or lookup names %s" % ("it" if len(missing) == 1 else "them"))
        add(ERROR if (strict and is_state) else WARN, "R-PROP-USED", f"{where} properties[{pid!r}]",
            "declares %s but the body never renders %s — %s, so that cell of the variant grid "
            "paints the default%s"
            % (", ".join(repr(m) for m in missing), "it" if len(missing) == 1 else "them", how,
               " (a declared state nothing renders is a fake interactive state: branch on it, "
               "or drop the option)" if is_state else "; branch on it or drop the option"))


def check(reg, strict=False, base_dir=None):
    """Return a list of Finding for the registry dict. strict promotes hex/px to errors.

    base_dir (the registry's directory) lets the validator resolve `renderSrc` body files
    so it scans the real bodies — exactly what render.py compiles.
    """
    findings = []
    hex_px_sev = ERROR if strict else WARN
    # Component-first / atomic law: enforced (ERROR) under the strict contract (r0_hygiene / CI),
    # WARN otherwise so an un-migrated project isn't hard-broken mid-flight (NS6). R-LEVEL is
    # always ERROR — `level` is a required field like renderFn (schema 9).
    compose_sev = ERROR if strict else WARN

    def add(sev, code, where, msg):
        findings.append(Finding(sev, code, where, msg))

    # ── shape sanity ─────────────────────────────────────────────────────────
    if not isinstance(reg, dict):
        add(ERROR, "R-SHAPE", "<root>", "registry must be a JSON object")
        return findings
    for key, typ, label in (("components", list, "array"),
                            ("screens", list, "array"),
                            ("tokens", dict, "object"),
                            ("meta", dict, "object")):
        if key in reg and not isinstance(reg[key], typ):
            add(ERROR, "R-SHAPE", key, f"{key} must be a JSON {label}")

    # Re-inline anatomy/spec/usage/uiLogic from specSrc sidecars (schema 10) before the
    # anatomy-dependent checks read them; mutates `reg` in place so the loops below see them.
    _resolve_specs(add, reg, base_dir)

    components = reg.get("components") if isinstance(reg.get("components"), list) else []
    screens = reg.get("screens") if isinstance(reg.get("screens"), list) else []
    tokens = reg.get("tokens") if isinstance(reg.get("tokens"), dict) else {}

    comp_ids = set()
    comp_by_id = {}

    # ── components: kebab id, uniqueness, renderFn, render-body scans ─────────
    seen_comp = {}
    for i, c in enumerate(components):
        if not isinstance(c, dict):
            add(ERROR, "R-SHAPE", f"components[{i}]", "component must be an object")
            continue
        cid = c.get("id", "")
        where = f"components[{i}] id={cid!r}"
        if not _KEBAB.match(str(cid)):
            add(ERROR, "R-KEBAB", where, "component id must be kebab-case")
        if cid in seen_comp:
            add(ERROR, "R-DUPID", where,
                f"duplicate component id (also components[{seen_comp[cid]}]) — "
                f"ids must be unique across global+local (R4)")
        else:
            seen_comp[cid] = i
        comp_ids.add(cid)
        comp_by_id.setdefault(cid, c)
        _check_renderfn(add, c, "renderCmp", where)
        if c.get("level") not in LEVEL_ENUM:
            add(ERROR, "R-LEVEL", where,
                f"level {c.get('level')!r} missing or not in {sorted(LEVEL_ENUM)} — required (schema 9)")
        _check_prop_types(add, c, where)
        cbody = _resolve_body(add, c, where, base_dir)
        _scan_body(add, cbody, where, hex_px_sev)
        _check_props(add, c, where, cbody, strict)

    # ── anatomy nesting: declared globals must be instanced (R-NEST / R-NEST-HINT) ──
    # Mirrors screens[].elements[].orgId (R-ORGID): a component anatomy part that IS a
    # reused global declares it via `orgId`, so the Figma hand-off nests an INSTANCE of
    # the global instead of baking a copy (constitution Principle 10). The hand-off can't
    # infer reuse from the render JS, so the registry must make it explicit. The matching
    # terms are DERIVED from the registry's actual global ids — no hardcoded names.
    global_ids = {cid for cid, c in comp_by_id.items()
                  if isinstance(c, dict) and c.get("scope") == "global"}
    # R-NEST-HINT stays scoped to GLOBALS. D-10 makes a local orgId legal, but the hint's job
    # is DS instance reuse in the Figma hand-off, which is a global concern; widening it to
    # every component turned 12 hints into 64 on a real project — precise, and exactly the
    # noise D-22 exists to remove. The local-child case is served by making it legal (above)
    # and by --sync-elements for the screen half.
    # Sorted longest-first so the most specific id wins (see _hint_component).
    all_ids_by_len = sorted((cid for cid in comp_by_id if isinstance(cid, str)),
                            key=lambda s: (-len(s.split("-")), -len(s), s))
    for i, c in enumerate(components):
        if not isinstance(c, dict):
            continue
        cid = c.get("id", "")
        # Either shape: legacy anatomy.parts[] or the schema-13 measured anatomy, whose
        # `instance` parts carry their component as `instanceOf` (read here as orgId).
        new_shape = _parts.label(c) != "anatomy.parts[]"
        for p in _parts.parts(c):
            where = f"components[{i}] id={cid!r} part#{p.get('n')}" + (f" ({p.get('name')})" if new_shape else "")
            org = p.get("orgId")
            if org is not None:
                # D-10: an orgId may reference ANY registry component, local or global.
                # The old rule ERRORed on a local target, which contradicted R-COMPOSE-MATCH
                # by construction: on a real project non-atom components compose 132
                # local-child edges, so of 57 components carrying the composed-not-declared
                # warning only 4 could be cleared by declaring globals — 39 were blocked
                # outright. registry_to_figma.py already lowers a non-DS child as a FRAME
                # from anatomy, so the restriction guarded nothing. The Figma publish-key
                # concern stays with R-NEST-FIGMA.
                if comp_by_id.get(org) is None:
                    add(ERROR, "R-NEST", where,
                        f"part {'instanceOf' if new_shape else 'orgId'} {org!r} resolves to no component")
            elif c.get("scope") != "global":
                # drift detector: a part that LOOKS like a component but doesn't declare it
                # Resolve against EVERY component, then emit only when the best match is a
                # global. A part named 'Toggle Input' resolves to the local `toggle-input`,
                # not the global `input` — and now that a local orgId is legal (D-10),
                # suggesting `input` there would be wrong advice. A check that would print a
                # wrong answer stays quiet instead (D-08).
                hit = _hint_component(p.get("name"), all_ids_by_len)
                if hit and hit in global_ids:
                    fix = (f"is not an instance of it — compose it with pbUse('{hit}') and re-measure "
                           f"(spec_measure.py)" if new_shape else f"has no orgId — add \"orgId\":\"{hit}\"")
                    add(WARN, "R-NEST-HINT", where,
                        f"part name {p.get('name')!r} looks like the component {hit!r} "
                        f"but {fix} to force instance reuse in the Figma hand-off")

    # ── screens: kebab id, uniqueness, renderFn, orgId refs, render-body ──────
    seen_screen = {}
    for i, s in enumerate(screens):
        if not isinstance(s, dict):
            add(ERROR, "R-SHAPE", f"screens[{i}]", "screen must be an object")
            continue
        sid = s.get("id", "")
        where = f"screens[{i}] id={sid!r}"
        if not _KEBAB.match(str(sid)):
            add(ERROR, "R-KEBAB", where, "screen id must be kebab-case")
        if sid in seen_screen:
            add(ERROR, "R-DUPID", where,
                f"duplicate screen id (also screens[{seen_screen[sid]}])")
        else:
            seen_screen[sid] = i
        _check_renderfn(add, s, "renderScreen", where)
        _scan_body(add, _resolve_body(add, s, where, base_dir), where, hex_px_sev)
        for j, el in enumerate(s.get("elements", []) or []):
            if not isinstance(el, dict):
                continue
            org = el.get("orgId")
            if org is not None and org not in comp_ids:
                add(ERROR, "R-ORGID", f"{where} elements[{j}]",
                    f"orgId {org!r} resolves to no component")

    # ── composition law: only atoms emit primitives; molecules+ compose via pbUse() ─────
    # R-COMPOSE (no inlined controls above atom level), R-COMPOSE-TEXT (prefer text atoms),
    # R-COMPOSE-MATCH (the pbUse tree matches declared elements[]/anatomy.parts[] orgIds),
    # R-LEVEL-ORDER (compose strictly lower levels; atoms are leaves). This is what lowers
    # 1:1 to a clean Figma INSTANCE tree in the bridge.
    def _declared_orgids(kind, item):
        if kind == "screen":
            return {el.get("orgId") for el in (item.get("elements") or [])
                    if isinstance(el, dict) and el.get("orgId")}
        return {p.get("orgId") for p in _parts.parts(item) if p.get("orgId")}

    for kind, items in (("component", components), ("screen", screens)):
        for i, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            where = f"{kind}s[{i}] id={item.get('id', '')!r}"
            lvl = item.get("level") or ("page" if kind == "screen" else None)
            rank = LEVEL_RANK.get(lvl)
            body = _body_of(item, base_dir)
            composed = set(_PBUSE.findall(body or ""))
            declared = _declared_orgids(kind, item)
            if lvl == "atom":
                if composed:
                    add(ERROR, "R-LEVEL-ORDER", where,
                        f"an atom composes {sorted(composed)} via pbUse — atoms are leaves; only molecules+ compose")
                continue
            if lvl is None:
                continue  # component missing level already flagged by R-LEVEL
            ctl = sorted({m.lower() for m in _CONTROL_RE.findall(body or "")})
            if ctl:
                add(compose_sev, "R-COMPOSE", where,
                    f"non-atom ({lvl}) body inlines raw control tag(s) <{'>, <'.join(ctl)}> — compose a component via pbUse() instead")
            txt = sorted({m.lower() for m in _TEXT_RE.findall(body or "")})
            if txt:
                add(WARN, "R-COMPOSE-TEXT", where,
                    f"non-atom body inlines raw text tag(s) <{'>, <'.join(txt)}> — prefer a heading/paragraph atom")
            missing = declared - composed
            extra = composed - declared
            if missing:
                add(compose_sev, "R-COMPOSE-MATCH", where,
                    f"declared component(s) {sorted(missing)} are not composed (pbUse) in the render body")
            if extra:
                # A measured anatomy is not typed, so its fix is to re-measure; a child passed into
                # another component's slot is only measured when that slot's container is marked.
                hint = ("" if kind == "screen" or _parts.label(item) == "anatomy.parts[]" else
                        " — re-measure (spec_measure.py); a child passed into another component's slot is"
                        " measured once that component marks the slot's container data-part-type=\"slot\"")
                add(WARN, "R-COMPOSE-MATCH", where,
                    f"body composes {sorted(extra)} not declared in "
                    f"{'elements[]' if kind == 'screen' else _parts.label(item)}{hint}")
            if rank is not None:
                for oid in sorted(composed):
                    child = comp_by_id.get(oid)
                    crank = LEVEL_RANK.get(child.get("level")) if isinstance(child, dict) else None
                    if crank is not None and crank >= rank:
                        add(compose_sev, "R-LEVEL-ORDER", where,
                            f"composes {oid!r} at level {child.get('level')!r} (>= its own {lvl!r}) — compose strictly lower levels")
                if lvl in ("molecule", "organism", "template") and not composed:
                    add(WARN, "R-LEVEL-ORDER", where,
                        f"{lvl} composes no lower-level component (no pbUse) — inlining markup that should be a component?")

    _check_styles(add, reg.get("meta") if isinstance(reg.get("meta"), dict) else {},
                  components, screens, comp_by_id, base_dir, hex_px_sev, strict)
    _check_retired(add, reg.get("meta") if isinstance(reg.get("meta"), dict) else {}, strict, base_dir, reg)
    _check_logicsrc(add, components, screens, base_dir)
    _check_inline_data(add, reg, components, screens, base_dir, ERROR if strict else WARN)
    _check_demo_model(add, reg, reg.get("meta") if isinstance(reg.get("meta"), dict) else {},
                      components, screens, base_dir, strict)
    _check_research(add, reg, components, screens, base_dir)
    _check_coverage(add, reg)
    _check_flows(add, reg, base_dir)

    # ── tokens: W3C DTCG $type validity + legacy-shape + runtime-required presence ──
    # tokens is a DTCG document (flat or nested-with-aliases). Validate each token's $type
    # against the DTCG type set; flag any surviving legacy {value, kind} token; and confirm
    # the runtime-required tokens resolve (by CSS-var name, so nesting is handled).
    for name, t in tokens.items():
        if isinstance(name, str) and name.startswith("$"):
            continue
        if isinstance(t, dict) and "$value" not in t and "value" in t and "kind" in t:
            add(WARN, "R-DTCG-TYPE", f"tokens.{name}",
                "legacy {value, kind} token — run /pb:update-version to convert to DTCG {$value, $type}")
    for row in _tok.to_list(tokens):
        typ = row.get("type")
        if typ is not None and typ not in _tok.DTCG_TYPES:
            add(ERROR, "R-DTCG-TYPE", f"tokens.{'.'.join(row['path'])}",
                f"$type {typ!r} is not a W3C DTCG type ({', '.join(sorted(_tok.DTCG_TYPES))})")
    resolved = _tok.resolve(tokens)
    for req in RUNTIME_REQUIRED_TOKENS:
        if req not in resolved:
            add(WARN, "R-DANGER", "tokens",
                f"runtime-required token {req!r} is missing — the error runtime styles "
                f"with var(--{req}); add it or fresh submits show no danger border")

    # The other direction, and the one that actually breaks a screen: a body asking for a
    # custom property the token document cannot supply. R-DANGER above checks four names pb's
    # own runtime needs; this checks every name the PROJECT's bodies reference.
    _TOKENREF_DYNAMIC[0] = _check_token_refs(add, reg, components, screens, base_dir, resolved)

    # ── flow / erd shape sanity when populated ────────────────────────────────
    flow = reg.get("flow") or {}
    if isinstance(flow, dict) and flow.get("populated"):
        if not isinstance(flow.get("mermaid"), str) or not flow.get("mermaid"):
            add(WARN, "R-FLOW", "flow", "populated flow needs a non-empty mermaid string")
        if not isinstance(flow.get("stories"), list):
            add(WARN, "R-FLOW", "flow", "populated flow needs a stories[] array")
    erd = reg.get("erd") or {}
    if isinstance(erd, dict) and erd.get("populated"):
        if not isinstance(erd.get("mermaid"), str) or not erd.get("mermaid"):
            add(WARN, "R-ERD", "erd", "populated erd needs a non-empty mermaid string")
        if not isinstance(erd.get("table"), list):
            add(WARN, "R-ERD", "erd", "populated erd needs a table[] array")

    return findings


def check_nesting_figma(reg, transfer):
    """Verify every anatomy part that declares a nested global (`orgId`) has a recorded
    INSTANCE in figma-transfer.json — proof the hand-off reused the global instead of
    baking a local copy (G-FP6 invariant #7 / constitution Principle 10). Runs over the
    two committed contracts, so CI asserts it without needing the Figma plugin.

    Returns a list of Finding (R-NEST-FIGMA)."""
    findings = []

    def add(sev, code, where, msg):
        findings.append(Finding(sev, code, where, msg))

    components = reg.get("components") if isinstance(reg.get("components"), list) else []
    comp_by_id = {}
    for c in components:
        if isinstance(c, dict):
            comp_by_id.setdefault(c.get("id", ""), c)
    tcomps = transfer.get("components", {}) if isinstance(transfer, dict) else {}

    for i, c in enumerate(components):
        if not isinstance(c, dict):
            continue
        cid = c.get("id", "")
        for p in _parts.parts(c):
            org = p.get("orgId")
            if not org:
                continue
            where = f"components[{i}] id={cid!r} part#{p.get('n')} -> {org!r}"
            parent = tcomps.get(cid) or {}
            nested = (parent.get("nestedInstances") or {}) if isinstance(parent, dict) else {}
            rec = nested.get(org)
            if not isinstance(rec, dict) or not rec.get("instanceId"):
                add(ERROR, "R-NEST-FIGMA", where,
                    f"declared nested global {org!r} has no recorded instance in "
                    f"figma-transfer.components.{cid}.nestedInstances — the hand-off baked "
                    f"it in instead of instancing the global")
                continue
            # the nested instance must reuse the SAME published DS component as the global
            want = ((tcomps.get(org) or {}).get("dsMatch") or {}).get("componentKey")
            got = rec.get("componentKey")
            if want and got and want != got:
                add(ERROR, "R-NEST-FIGMA", where,
                    f"nested instance componentKey {got!r} != the global {org!r}'s DS key "
                    f"{want!r} — it instances a different component than the global reuses")
    return findings


# ── R-EXEC (--exec): run every body once, the way the page will ──────────────────────────
# `--strict` is static, so a body that throws, returns nothing, or declares a function nobody
# calls passes it (on one real project a header comment above `function renderX(){}` shipped
# past seven builders and a clean --strict, rendering `undefined`, and the project had to run its own
# node gate by hand: "run your body and assert it returns a non-empty string").
#
# The harness is node's `vm`, fed on stdin — no temp file, no shell, so a project path with
# glob syntax in it (`[HR] Project`) cannot break it. Each body is wrapped by render.py's own
# _render_fn_bodies, so the gate sees exactly the wrap decision the page gets, the comment case included.
# The shared runtime (pbFrame, pbSlot, …) loads as shipped; then pbUse is stubbed to a marker so
# a body is judged alone — a broken child fails the child, not every parent that composes it.
_EXEC_PRELUDE = r"""
var window = this, self = this;
function pbEscape(s){ return String(s == null ? '' : s).replace(/[&<>"']/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]; }); }
var __pbNoop = function () {};
var setTimeout = function () { return 0; }, clearTimeout = __pbNoop, setInterval = setTimeout,
    clearInterval = __pbNoop, requestAnimationFrame = setTimeout, cancelAnimationFrame = __pbNoop;
"""
_EXEC_STUBS = r"""
pbUse = function (id) { return '<pb-use data-id="' + pbEscape(id) + '"></pb-use>'; };
"""
# A body is somebody else's code (a bundle from another person can be linted), so the context it
# runs in must not reach the host. Three things hold that, each tested in tests/lint_rules.py:
#   * the context's global is made from `Object.create(null)` and handed nothing. A global built from
#     `{}` (or from `{ console }`) inherits the HOST's Object.prototype, so `this.constructor.constructor`
#     is the host's Function and `…('return process')()` returns `process`; `quiet` as a host object
#     did the same through `console.log.constructor`.
#   * `console` is built INSIDE the context, so no host function or object is reachable from a body.
#   * `codeGeneration: { strings: false, wasm: false }` — eval, new Function and the Function
#     constructor throw an EvalError, so a body cannot make code the harness did not wrap. A body that
#     needs them reports as an R-EXEC finding saying so (it does not crash the run).
# What leaves the context is a JSON STRING built in the context (the result's type, or a message),
# parsed here — never an object whose getter could run while the host reads it.
_EXEC_SANDBOX = r"""
var console = { log: function () {}, info: function () {}, warn: function () {}, error: function () {}, debug: function () {} };
var __pbJSON = JSON, __pbString = String;
var __pbCall = function (fn, propsJson) {
  var f, out;
  try { f = this[fn]; } catch (e) { f = undefined; }
  if (typeof f !== 'function') return __pbJSON.stringify({ error: __pbString(fn) + ' is not a function' });
  try { out = f.call(this, __pbJSON.parse(propsJson)); }
  catch (e) {
    var m;
    try { m = __pbString((e && e.message) || e); } catch (_) { m = 'threw a value that cannot be printed'; }
    return __pbJSON.stringify({ error: m.split('\n')[0].slice(0, 160) });
  }
  return __pbJSON.stringify({ type: out === null ? 'null' : typeof out,
                              empty: typeof out === 'string' && !out.trim() });
};
"""
_EXEC_HARNESS = r"""
'use strict';
const vm = require('vm');
const util = require('util');
const job = JSON.parse(require('fs').readFileSync(0, 'utf8'));
// A thrown value is read without running any code of its own: a data property only, never a getter or a Proxy trap.
const msg = (e) => {
  if (typeof e === 'string') return e.split('\n')[0].slice(0, 160);
  if (e === null || typeof e !== 'object' || util.types.isProxy(e)) return 'threw a value that is not an Error';
  const d = Object.getOwnPropertyDescriptor(e, 'message');
  return d && typeof d.value === 'string' ? d.value.split('\n')[0].slice(0, 160) : 'threw a value that is not an Error';
};
const ctx = vm.createContext(Object.create(null),
  { codeGeneration: { strings: false, wasm: false }, microtaskMode: 'afterEvaluate' });
const run = (code, name) => vm.runInContext(code, ctx, { timeout: job.ms, filename: name });
const notes = [];
run(job.sandbox, 'pb-exec-sandbox.js');
run(job.prelude + '\nvar PB_REGISTRY = ' + job.registry + ';', 'pb-exec-prelude.js');
try { run(job.runtime, 'runtime.js'); } catch (e) { notes.push(['runtime.js', msg(e)]); }
run(job.stubs, 'pb-exec-stubs.js');
for (const m of job.modules) { try { run(m.js, m.src); } catch (e) { notes.push([m.src, msg(e)]); } }
const results = [];
for (const b of job.bodies) {
  const r = { key: b.key, runs: [] };
  try { run(b.js, b.src); } catch (e) { r.compile = msg(e); results.push(r); continue; }
  for (const p of b.runs) {
    try {
      const out = JSON.parse(run('__pbCall(' + JSON.stringify(b.fn) + ',' + JSON.stringify(p.props) + ')', b.src));
      r.runs.push(out.error ? { label: p.label, error: out.error }
                            : { label: p.label, type: out.type, empty: out.empty });
    } catch (e) { r.runs.push({ label: p.label, error: msg(e) }); }
  }
  results.push(r);
}
process.stdout.write(JSON.stringify({ notes, results }));
"""


def check_exec(reg, base_dir, node=None, ms=2000):
    """R-EXEC — execute every render body in Node and fail on a throw, a non-string or an empty
    string. Components run once with `{}` and once per `state` option (on their default props,
    as the design-system grid paints that cell); screens run once with `{}`.

    Opt-in (`--exec`). Node is an isolated exception to the stdlib-only core (DESIGN.md
    constraint 2), so with no `node` on PATH this returns no findings and one note saying the
    bodies were NOT executed — skipped, never passed. Returns (findings, notes)."""
    import shutil
    import subprocess
    node = node or shutil.which("node")
    if not node:
        return [], ["R-EXEC skipped — node not found on PATH; no render body was executed "
                    "(not a pass)"]
    import render as _render  # noqa: E402  (sibling; lazy — the static lint never needs it)

    findings = []

    def add(sev, code, where, msg):
        findings.append(Finding(sev, code, where, msg))

    _resolve_specs(lambda *a: None, reg, base_dir)   # usage.example feeds the state runs
    bodies, raw = [], {}
    for kind, key in (("component", "components"), ("screen", "screens")):
        items = reg.get(key) if isinstance(reg.get(key), list) else []
        for i, item in enumerate(items):
            if not isinstance(item, dict) or not item.get("renderFn"):
                continue
            src = item.get("renderSrc")
            if src and not os.path.isfile(os.path.join(base_dir or ".", src)):
                continue                                  # R-RENDERSRC already says so
            body = _body_of(item, base_dir)
            if not src and not body:
                continue
            where = f"{kind}s[{i}] id={item.get('id', '')!r}"
            js, _missing = _render._render_fn_bodies(
                {"components": [{"renderFn": item["renderFn"], "render": body}]})
            runs = [{"label": "{}", "props": "{}"}]
            for pr in (item.get("properties") or []) if kind == "component" else []:
                if isinstance(pr, dict) and pr.get("id") == "state":
                    for o in pr.get("options") or []:
                        val = o.get("value") if isinstance(o, dict) else o
                        if val is None:
                            continue
                        props = dict(_render._default_props(item))
                        props["state"] = val
                        runs.append({"label": f"state={val}",
                                     "props": json.dumps(props, ensure_ascii=False)})
            bodies.append({"key": where, "fn": item["renderFn"], "src": src or where,
                           "js": js, "runs": runs})
            raw[where] = body
    modules = []
    for entry in reg.get("runtime") or []:
        if isinstance(entry, dict) and entry.get("src"):
            js, _tags, _miss = _render.load_runtime({"runtime": [entry]}, base_dir or ".")
            if js:
                modules.append({"src": entry["src"], "js": js})
    slim = {"meta": reg.get("meta") or {}, "tokens": reg.get("tokens") or {},
            "components": [{k: c.get(k) for k in ("id", "renderFn", "level", "scope", "properties")}
                           for c in reg.get("components") or [] if isinstance(c, dict)],
            "screens": [{k: s.get(k) for k in ("id", "renderFn", "roles")}
                        for s in reg.get("screens") or [] if isinstance(s, dict)]}
    job = {"ms": ms, "sandbox": _EXEC_SANDBOX, "prelude": _EXEC_PRELUDE, "stubs": _EXEC_STUBS, "modules": modules,
           "runtime": _render.load_shared_runtime(), "bodies": bodies,
           "registry": json.dumps(slim, ensure_ascii=False).replace("</", "<\\/")}
    budget = 30 + sum(len(b["runs"]) for b in bodies) * ms / 1000.0
    try:
        p = subprocess.run([node, "-e", _EXEC_HARNESS], input=json.dumps(job, ensure_ascii=False),
                           capture_output=True, text=True, encoding="utf-8", timeout=budget)
        out = json.loads(p.stdout) if p.returncode == 0 else None
    except subprocess.TimeoutExpired:
        add(ERROR, "R-EXEC", "<exec>", f"node did not finish within {budget:.0f}s — blocked, not passed")
        return findings, []
    except (OSError, ValueError) as e:
        out, p = None, None
        err = str(e)
    if out is None:
        err = (p.stderr.strip().splitlines() or ["no output"])[-1] if p is not None else err
        add(ERROR, "R-EXEC", "<exec>", f"the execution gate could not run ({err[:160]}) — blocked, not passed")
        return findings, []

    notes = ["R-EXEC note: %s did not load under node (%s) — a body that calls it may fail here "
             "for that reason, not its own" % (src, why) for src, why in out.get("notes") or []]
    for r in out.get("results") or []:
        where = r.get("key", "?")
        if r.get("compile"):
            add(ERROR, "R-EXEC", where,
                f"body does not compile ({r['compile']}) — every render body shares one script in "
                f"the page, so this one takes all the others down with it")
            continue
        bad = []
        for run in r.get("runs") or []:
            if run.get("error"):
                bad.append(f"{run['label']} threw {run['error']}")
            elif run.get("type") != "string":
                bad.append(f"{run['label']} returned {run.get('type')}, not a string")
            elif run.get("empty"):
                bad.append(f"{run['label']} returned an empty string")
        if not bad:
            continue
        hint = ""
        body = raw.get(where, "")
        if "{} returned an empty string" in bad:
            hint = (" — a body that renders nothing to give helpers a scope belongs in "
                    "registry.runtime[] (runtime/*.js), not in a component")
        if any("returned undefined" in b for b in bad) and not body.lstrip().startswith("function ") \
                and strip_comments(body).lstrip().startswith("function "):
            hint = (" — the file opens with a comment, then declares `function …`: render.py wraps it "
                    "as a function BODY, so the named function is declared and never called. "
                    "Write the body as bare statements")
        if any("Code generation from strings" in b for b in bad):
            hint += (" — --exec runs a body with eval, new Function and the Function constructor switched "
                     "off (a body is somebody else's code and must not reach the host). Build the value "
                     "without generating code; this is the gate's rule, not necessarily a defect in the page")
        add(ERROR, "R-EXEC", where, "; ".join(bad) + hint)
    return findings, notes


def _resolve_specs(add, reg, base_dir):
    """Re-inline anatomy/spec/usage/uiLogic from `specSrc` sidecars (schema 10) so the anatomy
    checks (R-NEST/R-ORGID/R-COMPOSE-MATCH) see the real parts. Mirrors render.load_specs but,
    like _resolve_body, emits an ERROR finding on a missing sidecar rather than raising."""
    if base_dir is None:
        return
    for kind in ("components", "screens"):
        items = reg.get(kind)
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            src = item.get("specSrc")
            if not src:
                continue
            where = f"{kind}[id={item.get('id')!r}]"
            path = os.path.normpath(os.path.join(base_dir, src))
            try:
                with open(path, encoding="utf-8") as f:
                    for k, v in json.load(f).items():
                        item[k] = v
            except FileNotFoundError:
                add(ERROR, "R-SPECSRC", where, f"specSrc file not found: {src}")
            except json.JSONDecodeError as e:
                add(ERROR, "R-SPECSRC", where, f"specSrc is invalid JSON: {src} ({e.msg})")


def _check_logicsrc(add, components, screens, base_dir):
    """R-LOGICSRC: a logicSrc that names a file that is not there. Existence only — the sidecar's
    content is logic_extract.py's; a dangling pointer is what leaves the Logic tab empty."""
    if base_dir is None:
        return
    for kind, items in (("components", components), ("screens", screens)):
        for item in items:
            if not isinstance(item, dict):
                continue
            src = item.get("logicSrc")
            if not src or not isinstance(src, str):
                continue
            if not os.path.isfile(os.path.normpath(os.path.join(base_dir, src))):
                add(ERROR, "R-LOGICSRC", f"{kind}[id={item.get('id')!r}]", f"logicSrc file not found: {src}")


# R-INLINE-DATA. A `data:` URI (base64 or percent-encoded) or a bare base64-looking run over 8 KB. The
# URI branch ends at a quote, a closing paren, a backslash or whitespace; the bare-run branch only starts
# at the beginning of a run (the lookbehind), which keeps the scan linear on a large file.
INLINE_DATA_BYTES = 8 * 1024
_INLINE_DATA = re.compile(
    r"data:[A-Za-z0-9.+/-]+(?:;[A-Za-z0-9=.+_-]+)*,[^\s'\"`)\\]*"
    r"|(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{%d,}={0,2}" % (INLINE_DATA_BYTES + 1))


def _check_inline_data(add, reg, components, screens, base_dir, sev):
    """Scan every renderSrc body, styleSrc sheet and runtime[] src file once (three screens may share
    one body). One finding per hit: file, line, size, and where the data should live instead."""
    if base_dir is None:
        return
    files = {}                                  # normalised path -> (the src as written, who names it)
    for kind, items in (("component", components), ("screen", screens)):
        for item in items:
            if not isinstance(item, dict):
                continue
            for field in ("renderSrc", "styleSrc"):
                src = item.get(field)
                if src and isinstance(src, str):
                    files.setdefault(os.path.normpath(os.path.join(base_dir, src)),
                                     (src, f"{kind} {item.get('id')!r}"))
    runtime = reg.get("runtime")
    for i, entry in enumerate(runtime if isinstance(runtime, list) else []):
        src = entry.get("src") if isinstance(entry, dict) else None
        if src and isinstance(src, str):
            files.setdefault(os.path.normpath(os.path.join(base_dir, src)), (src, f"runtime[{i}]"))
    for path, (src, owner) in files.items():
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
        except (OSError, UnicodeDecodeError):
            continue                            # a missing file is R-RENDERSRC / R-STYLESRC's finding
        for m in _INLINE_DATA.finditer(text):
            n = len(m.group(0))
            if n <= INLINE_DATA_BYTES:
                continue
            line = text.count("\n", 0, m.start()) + 1
            what = "data: URI" if m.group(0).startswith("data:") else "base64-looking run"
            add(sev, "R-INLINE-DATA", f"{src}:{line}",
                f"{n / 1024:.0f} KB {what} inline ({owner}) — over the {INLINE_DATA_BYTES // 1024} KB limit; "
                f"move it to an asset file next to the registry and reference it by path, so registry.json, "
                f"the body and prototype.html stay readable and small")


def _resolve_body(add, item, where, base_dir):
    """Return the render body to scan, resolving renderSrc (v1.4 schema 4).

    Precedence: renderSrc > legacy render. Both present -> WARN (R-RENDERSRC). A
    renderSrc pointing at a missing file -> ERROR (mirrors render.py failing closed).
    """
    src = item.get("renderSrc")
    legacy = item.get("render", "")
    if not src:
        return legacy
    if legacy:
        add(WARN, "R-RENDERSRC", where,
            "both renderSrc and a legacy render string are present — renderSrc wins; "
            "remove the inline render")
    if base_dir is None:
        return legacy  # can't resolve without a path; skip body scan
    path = os.path.normpath(os.path.join(base_dir, src))
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        add(ERROR, "R-RENDERSRC", where, f"renderSrc file not found: {src}")
        return ""


def _body_of(item, base_dir):
    """Read a render body WITHOUT emitting findings — the compose pass re-reads bodies the
    id/renderFn loops already resolved (via _resolve_body), so this avoids double warnings."""
    src = item.get("renderSrc")
    if src and base_dir is not None:
        try:
            with open(os.path.normpath(os.path.join(base_dir, src)), encoding="utf-8") as f:
                return f.read()
        except OSError:
            return ""
    return item.get("render", "") or ""


def _check_renderfn(add, item, prefix, where):
    fn = item.get("renderFn")
    expected = prefix + pascal(item.get("id", ""))
    if not fn:
        add(ERROR, "R-RENDERFN", where, f"missing renderFn (expected {expected!r})")
    elif fn != expected:
        add(ERROR, "R-RENDERFN", where,
            f"renderFn {fn!r} breaks the naming contract (expected {expected!r})")


def _scan_body(add, body, where, hex_px_sev):
    """Scan a render-body string for the page-killer and raw hex/px."""
    if not isinstance(body, str) or not body:
        return
    if _SCRIPT_CLOSE.search(body):
        add(ERROR, "R-SCRIPT", where,
            "render body contains a literal '</script>' — it kills the page; "
            "emit it split (e.g. '<\\/scr'+'ipt>') or via the </ -> <\\/ render escape")
    for m in dict.fromkeys(_HEX.findall(body)):  # de-dup, preserve order
        add(hex_px_sev, "R-HEX", where, f"raw hex {m} in render body — use a token (Principle 2)")
    for m in dict.fromkeys(_PX.findall(body)):
        add(hex_px_sev, "R-PX", where, f"raw px {m} in render body — use a token (Principle 2)")


def _load_json(path):
    """Load a JSON file, failing closed with a one-line R-IO/R-JSON message (no traceback)."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        print(f"ERROR [R-IO] {path}: file not found", file=sys.stderr)
        sys.exit(2)
    except json.JSONDecodeError as e:
        print(f"ERROR [R-JSON] {path}: invalid JSON (line {e.lineno}, column {e.colno}): {e.msg}",
              file=sys.stderr)
        sys.exit(2)


# Advisory codes are printed like any other finding but never move the exit code (and --strict does
# not promote them): a project that keeps live data in a retired field must stay green in CI.
ADVISORY_CODES = frozenset({"R-RETIRED", "R-RETIRED-LIVE", "R-COVERAGE", "R-CONTENT", "R-IA-NEST", "R-FLOWS-GAP"})


def _report(findings, label, ok_msg):
    """Print findings, then exit 0 (clean) / 1 (warnings) / 2 (any error). Advisory findings are
    printed and counted apart; on their own they exit 0."""
    gating = [f for f in findings if f.code not in ADVISORY_CODES]
    advisory = len(findings) - len(gating)
    errors = [f for f in gating if f.severity == ERROR]
    warns = [f for f in gating if f.severity == WARN]
    for f in findings:
        print(f.line())
    note = f" ({advisory} advisory, not counted)" if advisory else ""
    if not gating:
        print(f"✓ {label}: {ok_msg}{note}")
        sys.exit(0)
    print(f"{label}: {len(errors)} error(s), {len(warns)} warning(s){note}")
    sys.exit(2 if errors else 1)


def sync_elements(reg, path, base_dir):
    """--sync-elements (D-11): APPEND a screens[].elements[] entry per composed-but-undeclared
    component. Returns (added, undeclared_report).

    Append-only, and every rule here is load-bearing:
      * never edit, reorder or remove an existing entry — on a real project the 208 existing
        entries carry hand-written labels averaging 345 chars (111 with a date) plus token
        lists; regenerating them destroys authoring nobody can reproduce;
      * declared-but-not-composed is REPORTED, never deleted (it may be a not-yet-built part);
      * idempotent — a second run is a byte-for-byte no-op.
    Measured on a real project: 66 composed-but-undeclared, 0 declared-but-not-composed, so
    append-only clears the screen half of R-COMPOSE-MATCH completely.

    A read-modify-write of registry.json: the CALLER holds `slice.registry_lock` and loaded `reg`
    inside it (main does), and the write here is atomic.
    """
    added, stale = [], []
    for s in reg.get("screens") or []:
        if not isinstance(s, dict):
            continue
        body = _body_of(s, base_dir) or ""
        composed = set(_PBUSE.findall(body))
        els = s.setdefault("elements", [])
        declared = {e.get("orgId") for e in els if isinstance(e, dict) and e.get("orgId")}
        for oid in sorted(composed - declared):
            els.append({"id": oid, "label": f"(auto) composed {oid}",
                        "orgId": oid, "state": "default"})
            added.append((s.get("id"), oid))
        for oid in sorted(declared - composed):
            stale.append((s.get("id"), oid))
    if added:
        pbslice._write(path, reg)       # atomic; the caller holds the registry lock (see main)
    return added, stale


def _pascal_calls(text, cid):
    """True when `text` reaches component `cid` other than through pbUse — i.e. a direct
    `renderCmpX(...)` or `window['renderCmpX'](...)`. The sidebar is reached exactly this
    way from header-footer-app, and missing it is what made a naive orphan check report 36
    orphans on a project that has none."""
    return f"renderCmp{pascal(cid)}" in text


def _th(th, key, default):
    """A threshold as a number: a hand-edited memory/doctor.json value that is not one falls back to the default."""
    try:
        v = float(th.get(key, default))
    except (TypeError, ValueError):
        return float(default)
    return v if v == v else float(default)


def _resources(reg, path, base_dir, th, flag):
    """--report's `resources` block: what the project has piled up, ranked, with the fix named.

    Prints its rows and returns the "fix first" lines it earned. Measured by clean.py (the tool that
    prunes it), so the number here and the number there are one measurement. Never raises for a
    project that has no memory/, no explore/ or no .preview/ — each is just zero."""
    import clean as _clean
    base_dir = base_dir or "."
    rank = []

    # registry weight: which top-level key (and which key under meta) holds the bytes
    total = max(1, len(json.dumps(reg, ensure_ascii=False)))
    top = sorted(((len(json.dumps(v, ensure_ascii=False)), k) for k, v in reg.items()), reverse=True)
    if top:
        size, key = top[0]
        share = size / total
        # a key of a few KB is never the problem, however large its share of a small registry
        heavy = share > _th(th, "registry_key_share", 0.35) and size / 1024 > _th(th, "slice_kb", 20)
        print(f"  largest key         {key} ({size / 1024:.0f} KB, {share:.0%} of registry){flag(heavy)}")
        if heavy:
            rank.append(f"registry key '{key}' is {size / 1024:.0f} KB — {share:.0%} of registry.json, which every "
                        f"command loads; move the bulk to a sidecar (renderSrc / specSrc / logicSrc for a component "
                        f"or screen); slice.py reads one slice at a time")
    meta = reg.get("meta")
    if isinstance(meta, dict) and meta:
        msize, mkey = max((len(json.dumps(v, ensure_ascii=False)), k) for k, v in meta.items())
        print(f"  largest meta key    meta.{mkey} ({msize / 1024:.0f} KB, {msize / total:.0%} of registry)")

    data = _clean.scan(os.path.abspath(base_dir), os.path.abspath(path))
    mb = 1024 * 1024
    places = data["backups"]
    n_back = sum(v["count"] for v in places.values())
    b_bytes = sum(v["bytes"] for v in places.values())
    over_b = n_back > _th(th, "backups_count", 20) or b_bytes / mb > _th(th, "backups_mb", 50)
    where = " · ".join(f"{v['count']} in {k}/" for k, v in places.items())
    print(f"  backups             {n_back:5d} ({where})  {b_bytes / mb:.1f} MB{flag(over_b)}")
    if over_b:
        rank.append(f"{n_back} backups, {b_bytes / mb:.0f} MB — nothing prunes them on its own; keep the newest 10 in each place: "
                    f"clean.py --apply --keep-backups 10 (run `clean.py` first to see what it would delete)")

    op = data["open"]
    oldest = max(op, key=lambda r: r["ageDays"], default=None)
    over_o = bool(oldest) and oldest["ageDays"] > _th(th, "explore_open_days", 3)
    print(f"  explore open        {len(op):5d}" + (f"  (oldest {oldest['target']}, {oldest['ageDays']:.1f} days)" if oldest else "")
          + flag(over_o))
    if over_o:
        old = [r for r in op if r["ageDays"] > _th(th, "explore_open_days", 3)]
        rank.append(f"{len(old)} explore round(s) open more than {_th(th, 'explore_open_days', 3):g} days "
                    f"(oldest: {oldest['target']}, {oldest['ageDays']:.0f} days) — decide it, or drop it: "
                    f"explore.py reject {oldest['target']}")

    c = data["closed"]
    over_c = c["bytes"] / mb > _th(th, "explore_closed_mb", 50)
    print(f"  explore closed      {c['count']:5d} round(s)  {c['bytes'] / mb:.1f} MB{flag(over_c)}")
    if over_c:
        rank.append(f"closed explore rounds take {c['bytes'] / mb:.0f} MB in {c['count']} round(s) — keep the newest 5: "
                    f"clean.py --apply --keep-closed 5")

    pt = data["patches"]
    over_p = pt["bytes"] / mb > _th(th, "patches_mb", 50) or pt["count"] > _th(th, "patches_count", 30)
    print(f"  .pb-patches         {pt['count']:5d} task folder(s)  {pt['bytes'] / mb:.1f} MB{flag(over_p)}")
    if over_p:
        rank.append(f".pb-patches/ holds {pt['count']} task folder(s), {pt['bytes'] / mb:.0f} MB — /pb:orchestrate writes one per task and "
                    f"nothing prunes them; keep the newest 10: clean.py --apply --keep-patches 10 (run `clean.py` first)")

    wt = data["worktrees"]
    if wt["count"]:
        print(f"  worktrees           {wt['count']:5d} in .claude/worktrees/  {wt['bytes'] / mb:.1f} MB  (report only — clean.py never deletes them)")

    log_kb = data["serverLog"]["bytes"] / 1024
    over_l = log_kb > _th(th, "server_log_kb", 1024)
    print(f"  server.log          {log_kb:8.0f} KB{flag(over_l)}")
    if over_l:
        rank.append(f".preview/server.log is {log_kb:.0f} KB — clean.py --apply trims it to its last 256 KB")

    orph = data["candidates"]["orphans"]
    if orph:
        print(f"  candidate folders   {len(orph):5d} with no open round  ⚠")
        rank.append(f"{len(orph)} render/_candidates/ folder(s) belong to no open round "
                    f"({', '.join(o['target'] for o in orph[:4])}) — clean.py --apply removes them")

    sv = data["server"]
    if sv.get("running"):
        idle = sv.get("idleSeconds")
        idle_min = idle / 60.0 if isinstance(idle, (int, float)) else None
        stuck = idle_min is not None and idle_min >= _th(th, "preview_idle_min", 60)
        print(f"  preview server      running at {sv['url']}"
              + (f", idle {idle_min:.0f} min" if idle_min is not None else "") + flag(stuck))
        if stuck:
            rank.append(f"the preview server has sat idle for {idle_min:.0f} min — serve.py --stop "
                        f"(a current server stops itself when idle; this one predates that, or was started with --idle-exit 0)")
    else:
        print("  preview server      not running")
    return rank


GENERATED_HTML = ("prototype.html", "design-system.html")


def _git_tracked(base_dir, name):
    """True / False when git can say whether `name` (next to the registry) is tracked, None when it
    cannot (no git, not a work tree, a timeout). Quiet by design: this is a report row, not a gate."""
    import subprocess
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        inside = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=base_dir, env=env,
                                capture_output=True, text=True, timeout=5)
        if inside.returncode != 0 or inside.stdout.strip() != "true":
            return None
        tracked = subprocess.run(["git", "ls-files", "--error-unmatch", "--", name], cwd=base_dir, env=env,
                                 capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return tracked.returncode == 0


def _size_block(reg, path, base_dir, th, flag):
    """--report's "Where the size goes": the bytes an agent pays to open this project, by owner.
    Prints its rows and returns the "fix first" lines it earned. ≈ tokens is bytes / 4 — an estimate."""
    base = base_dir or "."
    rank = []
    reg_bytes = os.path.getsize(path) if os.path.isfile(path) else len(json.dumps(reg, ensure_ascii=False).encode("utf-8"))
    print(f"  registry.json       {reg_bytes:9,d} bytes  ≈ {reg_bytes // 4:,d} tokens")
    sizes = sorted(((len(json.dumps(v, ensure_ascii=False).encode("utf-8")), k) for k, v in reg.items()), reverse=True)
    slice_total = max(1, sum(n for n, _ in sizes))
    print("  top slices by bytes (share of the slices, compact JSON)")
    for n, k in sizes[:5]:
        print(f"    {k:<16s} {n:9,d} bytes  {'≈ %s tokens' % format(n // 4, ','):<20s}{n / slice_total:5.0%}")
    if not sizes:
        print("    (none)")

    mem = os.path.join(base, "memory")
    limit = _th(th, "memory_file_kb", 64)
    md = []
    if os.path.isdir(mem):
        for name in sorted(os.listdir(mem)):
            fp = os.path.join(mem, name)
            if name.endswith(".md") and os.path.isfile(fp):
                md.append((name, os.path.getsize(fp)))
    total = sum(n for _, n in md)
    big = sorted(((n, name) for name, n in md if n / 1024 > limit), reverse=True)
    print(f"  memory/*.md         {len(md):5d} file(s)  {total / 1024:.0f} KB  ≈ {total // 4:,d} tokens")
    for n, name in big:
        print(f"    {name:<28s} {n / 1024:8.0f} KB  ≈ {n // 4:,d} tokens  ⚠ over {limit:g} KB")
    if not big:
        print(f"    (no file over {limit:g} KB)")
    if big:
        rank.append(f"{len(big)} memory file(s) over {limit:g} KB ({', '.join(name for _, name in big[:4])}; "
                    f"≈ {sum(n for n, _ in big) // 4:,d} tokens) — an agent that reads memory/ pays for them every "
                    f"session; split them by topic or move the history out of memory/")
    for name, n in md:
        if name.startswith("decisions"):
            print(f"    {name:<28s} {n / 1024:8.0f} KB  ≈ {n // 4:,d} tokens  (decisions log)")

    states = {name: _git_tracked(os.path.abspath(base), name) for name in GENERATED_HTML}
    if all(v is None for v in states.values()):
        print("  generated HTML tracked by git   n/a (not in a git work tree, or no git on this machine)")
    else:
        tracked = [name for name, v in states.items() if v]
        for name in GENERATED_HTML:
            if states[name] is None:
                continue
            size = os.path.getsize(os.path.join(base, name)) if os.path.isfile(os.path.join(base, name)) else 0
            print(f"  {name:<19s} {'tracked' if states[name] else 'not tracked'}"
                  + (f"  {size / 1024 / 1024:.1f} MB" if size else "") + flag(states[name]))
        if tracked:
            rank.append(f"{' and '.join(tracked)} {'is' if len(tracked) == 1 else 'are'} tracked by git — a derived file "
                        f"(render.py rebuilds it) that adds its full size to every commit; add "
                        f"{' and '.join(tracked)} to .gitignore and run: git rm --cached {' '.join(tracked)}")
    return rank


def report(reg, path, base_dir, findings):
    """--report (D-22): rank, never gate. Always exits 0.

    lint emits 87 flat warnings on a real project — accurate and unreadable. The product
    here is the ORDERING: which code dominates, which item carries the most, and what the
    shape metrics say. Thresholds come from an optional memory/doctor.json beside the
    registry (absent → the measured defaults below), which is what keeps this at schema 10.
    """
    import collections
    th = {"body_lines_warn": 500, "body_lines_high": 1000, "registry_kb": 500,
          "slice_kb": 20, "decisions_kb": 500,
          # the resources block (clean.py's pile): how much a project may accumulate before it is ranked
          "backups_mb": 50, "backups_count": 20, "explore_open_days": 3, "explore_closed_mb": 50,
          "patches_mb": 50, "patches_count": 30,
          "server_log_kb": 1024, "registry_key_share": 0.35, "preview_idle_min": 60,
          # the size block: a memory/*.md file above this many KB is ranked (≈ 16k tokens)
          "memory_file_kb": 64}
    cfg = os.path.join(base_dir or ".", "memory", "doctor.json")
    if os.path.isfile(cfg):
        try:
            th.update(json.load(open(cfg, encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            print("note: memory/doctor.json unreadable — using defaults")

    comps = reg.get("components") or []
    screens = reg.get("screens") or []
    items = [x for x in comps + screens if isinstance(x, dict)]
    bodies = {}
    for it in items:
        b = _body_of(it, base_dir)
        if b:
            bodies[it.get("id")] = b
    joined = "\n".join(bodies.values())

    print("── findings by code " + "─" * 40)
    by_code = collections.Counter(f.code for f in findings)
    for code, n in by_code.most_common():
        sev = "ERROR" if any(f.severity == ERROR for f in findings if f.code == code) else "warn"
        print(f"  {n:5d}  {code:<18s} {sev}")
    if not findings:
        print("  (none)")

    print("\n── items carrying the most " + "─" * 33)
    per_item = collections.Counter(
        m.group(1) for f in findings for m in [re.search(r"id='([^']+)'", f.where)] if m)
    for iid, n in per_item.most_common(8):
        print(f"  {n:5d}  {iid}")
    if not per_item:
        print("  (none)")

    print("\n── shape " + "─" * 51)
    reg_kb = os.path.getsize(path) / 1024 if os.path.isfile(path) else 0
    # Count each BODY FILE once. Three screens can share one renderSrc (they do on a real
    # project), and counting it per screen would report 16 oversized bodies where there are 14.
    by_src = {}
    for it in items:
        src = it.get("renderSrc") or it.get("id")
        if it.get("id") in bodies:
            by_src.setdefault(src, (it.get("id"), bodies[it["id"]]))
    lines = {ident: text.count("\n") + 1 for ident, text in by_src.values()}
    over = sorted((n, k) for k, n in lines.items() if n > th["body_lines_warn"])
    high = [x for x in over if x[0] > th["body_lines_high"]]
    biggest = max(lines.items(), key=lambda kv: kv[1], default=("—", 0))
    slices = sorted(((len(json.dumps(it, ensure_ascii=False)), it.get("id")) for it in items),
                    reverse=True)
    def flag(cond):
        return "  ⚠" if cond else ""
    print(f"  registry            {reg_kb:8.0f} KB{flag(reg_kb > th['registry_kb'])}")
    print(f"  components/screens  {len(comps):5d} / {len(screens)}")
    print(f"  tokens              {len(reg.get('tokens') or {}):5d}")
    print(f"  bodies > {th['body_lines_warn']:<4d} lines {len(over):5d}{flag(over)}"
          f"   > {th['body_lines_high']} lines: {len(high)}")
    print(f"  largest body        {biggest[0]} ({biggest[1]} lines)")
    if slices:
        print(f"  largest slice       {slices[0][1]} ({slices[0][0] / 1024:.0f} KB)"
              f"{flag(slices[0][0] / 1024 > th['slice_kb'])}")
    dec = os.path.join(base_dir or ".", "memory", "decisions.md")
    d_kb = 0
    if os.path.isfile(dec):
        d_kb = os.path.getsize(dec) / 1024
        sibs = len(glob.glob(os.path.join(glob.escape(base_dir or "."), "memory", "decisions-*.md")))
        rotated = f"  (+{sibs} rotated sibling{'s' if sibs != 1 else ''})" if sibs else ""
        print(f"  decisions log       {d_kb:8.0f} KB{flag(d_kb > th['decisions_kb'])}{rotated}")

    print("\n── where the size goes " + "─" * 37)
    try:
        size_rank = _size_block(reg, path, base_dir, th, flag)
    except Exception as e:      # rank, never gate
        size_rank = []
        print(f"  (size unavailable: {type(e).__name__}: {e})")

    print("\n── resources " + "─" * 47)
    try:
        res_rank = _resources(reg, path, base_dir, th, flag)
    except Exception as e:      # rank, never gate — and never crash on a project that lacks a folder
        res_rank = []
        print(f"  (resources unavailable: {type(e).__name__}: {e})")

    print("\n── information (never a finding) " + "─" * 27)
    # Orphans. GUARDED: a component is reached by pbUse OR by a direct renderCmp* call.
    # Without the second clause this reports 36 on a project whose true count is 0.
    used = set(_PBUSE.findall(joined))
    orphans = [c.get("id") for c in comps if isinstance(c, dict)
               and c.get("id") not in used and not _pascal_calls(joined, c.get("id", ""))]
    print(f"  components reached by nothing      {len(orphans)}"
          + (f"  {orphans[:6]}" if orphans else ""))
    # Unused tokens. INFORMATION by decision: a design system ships full ramps, so an
    # unreferenced token is not a defect. Runtime-composed names are honoured.
    names = []
    _tok_walk(reg.get("tokens") or {}, "", names)
    dyn = set(re.findall(r"var\(--([a-z0-9-]*)'\s*\+", joined)) | \
          set(re.findall(r"'--([a-z0-9-]*)'\s*\+", joined))
    unref = [n for n in names
             if f"--{n}" not in joined and not any(p and n.startswith(p) for p in dyn)]
    print(f"  tokens never referenced            {len(unref)} of {len(names)}"
          f"   (a DS ships full ramps — not a defect)")
    st = reg.get("staleness")
    if isinstance(st, dict) and st and all(
            all(v == 0 for v in g.values()) for g in st.values() if isinstance(g, dict)):
        print("  staleness                          present but all zero — nothing writes it (deprecated)")

    print("\n── fix first " + "─" * 47)
    rank = []
    if any(f.severity == ERROR for f in findings):
        rank.append(f"{sum(1 for f in findings if f.severity == ERROR)} error(s) — these block --strict")
    if by_code.get("R-COMPOSE-MATCH"):
        # --sync-elements only writes screens[].elements[]; components declare theirs by hand.
        # Recommending it once the screen half is already clear sends the reader in a circle.
        screen_half = sum(1 for f in findings
                          if f.code == "R-COMPOSE-MATCH" and f.where.startswith("screens["))
        rank.append(f"{by_code['R-COMPOSE-MATCH']} R-COMPOSE-MATCH — run --sync-elements to clear "
                    f"the screen half ({screen_half})" if screen_half else
                    f"{by_code['R-COMPOSE-MATCH']} R-COMPOSE-MATCH, all on components — the screen "
                    f"half is clear; declare each component's elements[] by hand or drop the claim")
    if by_code.get("R-PROPTYPE"):
        rank.append(f"{by_code['R-PROPTYPE']} R-PROPTYPE — each one is a component that cannot demo, and wrong docs in the hand-off")
    if high:
        rank.append(f"{len(high)} body/bodies over {th['body_lines_high']} lines — use slice.py --no-prose to keep context small")
    if d_kb > th["decisions_kb"]:
        rank.append(f"decisions log at {d_kb:.0f} KB — rotate it: "
                    f"clean.py --apply --rotate-decisions (or decisions_rotate.py memory/decisions.md --apply; "
                    f"whole entries, by date, verified lossless)")
    if by_code.get("R-LOGICSRC"):
        rank.append(f"{by_code['R-LOGICSRC']} R-LOGICSRC — a logicSrc points at a file that is not there; "
                    f"point it at the real sidecar, or drop the field")
    if by_code.get("R-INLINE-DATA"):
        rank.append(f"{by_code['R-INLINE-DATA']} R-INLINE-DATA — over {INLINE_DATA_BYTES // 1024} KB of image data inline in a body, "
                    f"sheet or runtime file; move each to an asset file and reference it by path")
    if by_code.get("R-RETIRED-DATA"):
        rank.append("R-RETIRED-DATA — meta.others still holds data: /pb:update-version --apply (migration 0012)")
    rank.extend(size_rank)
    rank.extend(res_rank)
    for i, r in enumerate(rank, 1):
        print(f"  {i}. {r}")
    if not rank:
        print("  nothing ranked — clean")
    print()


def _tok_walk(node, trail, out):
    for k, v in node.items():
        if isinstance(k, str) and k.startswith("$"):
            continue
        name = f"{trail}-{k}" if trail else k
        if isinstance(v, dict) and "$value" in v:
            out.append(name)
        elif isinstance(v, dict):
            _tok_walk(v, name, out)


def main():
    args = sys.argv[1:]
    if "--help" in args or "-h" in args:
        print(__doc__.strip())
        sys.exit(0)
    strict = "--strict" in args
    figma = "--figma" in args
    do_report = "--report" in args
    do_sync = "--sync-elements" in args
    do_exec = "--exec" in args
    args = [a for a in args if a not in ("--strict", "--figma", "--report", "--sync-elements", "--exec")]

    # --figma: cross-check the registry against figma-transfer.json (nested-global reuse).
    if figma:
        if len(args) != 2:
            sys.exit("usage: lint_registry.py --figma <registry.json> <figma-transfer.json>")
        reg = _load_json(args[0])
        transfer = _load_json(args[1])
        _report(check_nesting_figma(reg, transfer),
                "lint_registry.py --figma", f"clean — {args[0]} × {args[1]}")
        return

    if len(args) != 1:
        sys.exit("usage: lint_registry.py [--strict] [--exec] [--report] [--sync-elements] <registry.json>"
                 "  |  lint_registry.py --figma <registry.json> <figma-transfer.json>"
                 "  |  lint_registry.py --help")
    path = args[0]
    base_dir = os.path.dirname(os.path.abspath(path))

    # --sync-elements: an append-only registry write, then stop. Never combined with a report
    # run, so the numbers a report prints always describe the file as it is on disk. The registry
    # is loaded INSIDE the lock — a copy read before it could be seconds old and the write would
    # undo whatever another writer saved in between — and a held lock is refused, not ignored.
    if do_sync:
        if not os.path.isfile(path):
            _load_json(path)            # exits 2 with the R-IO line; no lock file is created for nothing
        try:
            with pbslice.registry_lock(path, "lint_registry --sync-elements"):
                added, stale = sync_elements(_load_json(path), path, base_dir)
        except pbslice.RegistryLocked as e:
            print(f"ERROR [R-LOCK] {path}: {e}", file=sys.stderr)
            sys.exit(2)
        for sid, oid in added:
            print(f"  + screens[{sid!r}].elements[]: {oid}")
        for sid, oid in stale:
            print(f"  ? screens[{sid!r}] declares {oid!r} but the body does not compose it "
                  f"— left in place; remove it by hand if it is stale")
        print(f"lint_registry.py --sync-elements: {len(added)} appended, "
              f"{len(stale)} declared-but-not-composed, 0 removed — {path}")
        sys.exit(0)

    reg = _load_json(path)
    findings = check(reg, strict=strict, base_dir=base_dir)

    # --exec: run every body in node (R-EXEC). No node → one line that says nothing ran.
    if do_exec:
        ran, notes = check_exec(reg, base_dir)
        findings += ran
        for n in notes:
            print(n)

    # --report: ranks and never gates (D-22). Always exit 0, whatever the findings say.
    if do_report:
        report(reg, path, base_dir, findings)
        sys.exit(0)

    _report(findings, "lint_registry.py --strict" if strict else "lint_registry.py", f"clean — {path}")


if __name__ == "__main__":
    main()
