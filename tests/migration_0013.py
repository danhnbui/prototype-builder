#!/usr/bin/env python3
"""
migration_0013.py — schema 14 → 15: flow.flows[] + flow.canvas (docs/flow-canvas-spec.md).

  1. Seeding from ia.jobs[].screens[]: one flow per job that has screens — id from the job id, name from
     `want`, jobs, entry = first screen, screens in order, one end {done, Done, from: last screen}.
  2. No screen is placed twice: a screen another flow already holds is skipped; a job left with none
     seeds nothing; a duplicate inside one job's list is placed once.
  3. No IA (absent, empty, jobs without screens): flows is [] — and canvas is still added.
  4. Idempotent: a second up() changes nothing; an authored (non-empty) flows is never touched, and an
     existing canvas is kept.
  5. down() removes both keys, stamps 14, leaves the rest of the flow slice; up→down→up round-trips.
  6. Seeded flows pass R-FLOWS (no ERROR) on a registry whose screens exist.
  7. The chain: 0013 registered, reaches CURRENT_SCHEMA (15), the template carries flows [] + canvas.
  8. The runner: dry-run writes nothing; --apply seeds and stamps; --rollback and --to 14 undo it.

Usage:  python3 tests/migration_0013.py
Exit:   0 = all passed · 1 = a failure
"""
import copy
import importlib.util
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MIG = os.path.join(ROOT, "pb", "migrations", "0013_flows.py")
MANIFEST = os.path.join(ROOT, "pb", "migrations", "manifest.py")
RUNNER = os.path.join(ROOT, "pb", "migrations", "migrate_runner.py")
TEMPLATE = os.path.join(ROOT, "pb", "template", "registry.template.json")
sys.path.insert(0, os.path.join(ROOT, "pb", "tools"))

fails = []


def check(cond, msg):
    print(("  ✓ " if cond else "  ✗ ") + msg)
    if not cond:
        fails.append(msg)


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


m = _load(MIG, "m0013")
mf = _load(MANIFEST, "manifest")

SCREENS = [{"id": s} for s in ("login", "dashboard", "account", "settings", "help")]
JOBS = [
    {"id": "sign-in", "want": "Sign in to my workspace", "screens": ["login", "dashboard"]},
    {"id": "manage-account", "want": "Manage my account", "screens": ["dashboard", "account", "settings"]},
    {"id": "get-help", "want": "Get help", "screens": ["help", "help"]},
    {"id": "idle", "want": "A job with no screens", "screens": []},
    {"id": "noscreens", "want": "A job with the key missing"},
    {"id": "only-placed", "want": "Everything is placed already", "screens": ["login", "account"]},
]


def reg(jobs=JOBS, v=14, flow=None, ia=True):
    r = {"meta": {"name": "t", "schemaVersion": v}, "screens": copy.deepcopy(SCREENS),
         "flow": copy.deepcopy(flow) if flow is not None else {"populated": False, "stories": []}}
    if ia:
        r["ia"] = {"populated": True, "jobs": copy.deepcopy(jobs), "layers": [], "rules": []}
    return r


print("1 · seeding from ia.jobs[].screens[]")
out = m.up(reg())
fl = out["flow"]["flows"]
check(out["meta"]["schemaVersion"] == 15, "stamped 15")
check([f["id"] for f in fl] == ["sign-in", "manage-account", "get-help"], f"one flow per job with screens, in job order ({[f['id'] for f in fl]})")
f0 = fl[0]
check(f0 == {"id": "sign-in", "name": "Sign in to my workspace", "jobs": ["sign-in"], "entry": "login",
             "screens": ["login", "dashboard"], "ends": [{"id": "done", "label": "Done", "from": "dashboard"}]},
      "id from the job id, name from want, jobs, entry = first screen, screens in order, one end from the last screen")
check(out["flow"]["canvas"] == {"layout": "auto"}, "flow.canvas = {layout: auto}")
check(out["flow"]["populated"] is False and out["flow"]["stories"] == [], "the rest of the flow slice is untouched")
nameless = m.up(reg([{"id": "j", "screens": ["login"]}]))
check(nameless["flow"]["flows"][0]["name"] == "j", "a job with no `want` is named by its id")

print("2 · no screen is placed twice")
placed = [s for f in fl for s in f["screens"]]
check(len(placed) == len(set(placed)), f"every screen at most once across flows ({placed})")
check(fl[1]["screens"] == ["account", "settings"] and fl[1]["entry"] == "account",
      "manage-account skips 'dashboard' (already in sign-in); its entry is its first remaining screen")
check(fl[1]["ends"][0]["from"] == "settings", "…and its end hangs off its last remaining screen")
check(fl[2]["screens"] == ["help"], "a screen repeated inside one job is placed once")
check(all(f["id"] not in ("idle", "noscreens", "only-placed") for f in fl),
      "a job with no screens, no key, or only already-placed screens seeds no flow")

print("3 · empty list with no IA")
for label, r in (("no ia key", reg(ia=False)), ("ia.jobs []", reg([])),
                 ("jobs without screens", reg([{"id": "a", "want": "x"}, {"id": "b", "screens": []}])),
                 ("ia not an object", dict(reg(ia=False), ia=[])), ("jobs not a list", dict(reg(ia=False), ia={"jobs": None}))):
    o = m.up(r)
    check(o["flow"]["flows"] == [] and o["flow"]["canvas"] == {"layout": "auto"} and o["meta"]["schemaVersion"] == 15,
          f"{label}: flows [] and canvas added, 15 stamped")
o = m.up({"meta": {"schemaVersion": 14}})
check(o["flow"] == {"flows": [], "canvas": {"layout": "auto"}}, "no flow slice at all: it is created with both keys")
o = m.up({"meta": {"schemaVersion": 14}, "flow": "weird"})
check(o["flow"] == "weird" and o["meta"]["schemaVersion"] == 15, "a flow that is not an object is left alone, 15 stamped")
o = m.up({})
check(o["meta"]["schemaVersion"] == 15, "a registry with no meta gets one")

print("4 · idempotent")
once = m.up(reg())
twice = m.up(copy.deepcopy(once))
check(twice == once, "up twice == up once")
authored = [{"id": "mine", "name": "Mine", "entry": "help", "screens": ["help"],
             "ends": [{"id": "x", "label": "X", "from": "help"}]}]
o = m.up(reg(flow={"flows": authored, "canvas": {"layout": "auto", "extra": 1}}))
check(o["flow"]["flows"] == authored and o["flow"]["canvas"] == {"layout": "auto", "extra": 1},
      "an authored flows[] and an existing canvas are never touched, even with jobs to seed from")
o = m.up(reg(flow={"flows": []}))
check(len(o["flow"]["flows"]) == 3, "an existing EMPTY flows[] is seeded")

print("5 · down removes both keys")
d = m.down(copy.deepcopy(once))
check("flows" not in d["flow"] and "canvas" not in d["flow"] and d["meta"]["schemaVersion"] == 14, "both keys gone, 14 stamped")
check(d == reg(), "up then down gives back the original registry")
check(m.up(m.down(copy.deepcopy(once))) == once, "up → down → up is stable")
check(m.down({"meta": {"schemaVersion": 15}})["meta"]["schemaVersion"] == 14, "down with no flow slice is fine")
check(m.down({"meta": {}, "flow": []})["flow"] == [], "down on a non-object flow leaves it")

print("6 · seeded flows pass R-FLOWS")
import lint_registry as L  # noqa: E402
bad = [f for f in L.check(m.up(reg()), strict=True) if f.code == "R-FLOWS" and f.severity == "ERROR"]
check(bad == [], f"no R-FLOWS ERROR on the seeded flows ({[f.line() for f in bad]})")

print("7 · the chain")
check(mf.CURRENT_SCHEMA == 15, f"CURRENT_SCHEMA is 15 (got {mf.CURRENT_SCHEMA})")
check((14, 15, "0013_flows") in mf._REGISTRY, "0013 registered in the chain")
check(max(t for _f, t, _s in mf._REGISTRY) == mf.CURRENT_SCHEMA, "the chain reaches CURRENT_SCHEMA")
check([x.__name__ for x in mf.chain(14, 15)] == ["0013_flows"], "chain(14, 15) is [0013_flows]")
check(m.FROM == 14 and m.TO == 15 and isinstance(m.describe(), str) and "\n" not in m.describe(), "FROM/TO and a one-line describe()")
tpl = json.load(open(TEMPLATE, encoding="utf-8"))
check(tpl["meta"]["schemaVersion"] == mf.CURRENT_SCHEMA, "the template is stamped CURRENT_SCHEMA")
check(tpl["flow"].get("flows") == [] and tpl["flow"].get("canvas") == {"layout": "auto"}, "the template carries flow.flows [] and flow.canvas")

print("8 · the runner")
proj = tempfile.mkdtemp(prefix="pb-m0013-")
rp = os.path.join(proj, "registry.json")
orig = {"meta": {"name": "t", "schemaVersion": 14}, "tokens": {}, "components": [], "screens": copy.deepcopy(SCREENS),
        "flow": {"populated": False, "stories": []}, "ia": {"populated": True, "jobs": copy.deepcopy(JOBS)}}
json.dump(orig, open(rp, "w", encoding="utf-8"), indent=2, ensure_ascii=False)


def runner(*a):
    return subprocess.run([sys.executable, RUNNER, rp] + list(a), capture_output=True, text=True, cwd=proj)


before = open(rp, encoding="utf-8").read()
r = runner()
check(r.returncode == 0 and open(rp, encoding="utf-8").read() == before, "dry-run writes nothing")
check("0013_flows" in r.stdout, "the dry-run plan names 0013_flows")
r = runner("--apply")
res = json.load(open(rp, encoding="utf-8"))
check(r.returncode == 0 and res["meta"]["schemaVersion"] == 15 and len(res["flow"]["flows"]) == 3
      and res["flow"]["canvas"] == {"layout": "auto"}, f"--apply seeds the flows and stamps 15 (rc={r.returncode})")
r = runner("--rollback")
res = json.load(open(rp, encoding="utf-8"))
check(r.returncode == 0 and res == orig, f"--rollback restores the original registry (rc={r.returncode})")
runner("--apply")
r = runner("--apply", "--to", "14")
res = json.load(open(rp, encoding="utf-8"))
check(r.returncode == 0 and res["meta"]["schemaVersion"] == 14 and "flows" not in res["flow"] and "canvas" not in res["flow"],
      f"--to 14: down() removes both keys (rc={r.returncode})")

print()
if fails:
    print(f"✗ {len(fails)} failure(s)")
    sys.exit(1)
print("✓ migration 0013 — all checks passed")
