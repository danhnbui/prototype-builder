#!/usr/bin/env python3
"""
flows_lint.py — lint rule R-FLOWS (schema 15, flow.flows[]; docs/flow-canvas-spec.md).

  1. fixtures/flows/registry.json is clean under --strict (exit 0, no R-FLOWS finding).
  2. R-FLOWS does not run when flow.flows is missing, null or [] (a project that has none is untouched).
  3. Each ERROR fires on a broken copy of that fixture: an unresolved entry / screens / decision from /
     branch to / end from / exit to / exit from; a screen in two flows; a flow with no entry; a flow
     with no end; a duplicate flow id; a bad shape. The fixture's own ids never fire it.
  4. WARN: a screen in no flow; a nav link leaving its flow with no exits[] entry (the links come from
     logic_extract — a data-nav in a render body — and a matching exits[] entry silences it); a flow
     whose entry reaches no end.
  5. The WARNs carry the advisory code R-FLOWS-GAP (never gating); R-FLOWS ERROR exits 2.

Usage:  python3 tests/flows_lint.py
Exit:   0 = all passed · 1 = a failure
"""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINT = os.path.join(ROOT, "pb", "tools", "lint_registry.py")
FIXTURE = os.path.join(ROOT, "fixtures", "flows")
sys.path.insert(0, os.path.join(ROOT, "pb", "tools"))
import lint_registry as L  # noqa: E402

fails = []


def check(cond, msg):
    print(("  ✓ " if cond else "  ✗ ") + msg)
    if not cond:
        fails.append(msg)


BASE = json.load(open(os.path.join(FIXTURE, "registry.json"), encoding="utf-8"))


def reg():
    return copy.deepcopy(BASE)


def flows_findings(r, base_dir=None, severity=None):
    out = [f for f in L.check(r, strict=True, base_dir=base_dir) if f.code in ("R-FLOWS", "R-FLOWS-GAP")]
    return [f for f in out if severity is None or f.severity == severity]


def fires(r, needle, severity="ERROR", base_dir=None):
    return any(needle in f.msg or needle in f.where for f in flows_findings(r, base_dir, severity))


def project(mutate_reg=None, bodies=None):
    """A temp copy of fixtures/flows (registry + render/), the registry mutated, some bodies replaced."""
    d = tempfile.mkdtemp(prefix="pb-flows-")
    shutil.copytree(os.path.join(FIXTURE, "render"), os.path.join(d, "render"))
    r = reg()
    if mutate_reg:
        mutate_reg(r)
    for rel, text in (bodies or {}).items():
        with open(os.path.join(d, rel), "w", encoding="utf-8") as f:
            f.write(text)
    with open(os.path.join(d, "registry.json"), "w", encoding="utf-8") as f:
        json.dump(r, f, indent=2, ensure_ascii=False)
    return d, r


print("1 · the fixture is clean")
p = subprocess.run([sys.executable, LINT, "--strict", os.path.join(FIXTURE, "registry.json")],
                   capture_output=True, text=True)
check(p.returncode == 0, f"lint_registry.py --strict fixtures/flows/registry.json exits 0 (rc={p.returncode})")
check("R-FLOWS" not in p.stdout, "no R-FLOWS finding on the fixture")
fl = BASE["flow"]["flows"]
check(len(fl) == 2 and sum(len(f.get("decisions", [])) for f in fl) == 1
      and len(fl[0]["ends"]) == 2 and sum(len(f.get("exits", [])) for f in fl) == 3
      and BASE["flow"]["canvas"] == {"layout": "auto"} and BASE["meta"]["schemaVersion"] == 15,
      "fixture shape: 2 flows, 1 decision, 2 ends in the first, 3 exits (2 sign-in→account, 1 account→sign-in), canvas auto, schema 15")

print("2 · it only runs when flow.flows is non-empty")
for label, mut in (("missing", lambda r: r["flow"].pop("flows")), ("null", lambda r: r["flow"].update(flows=None)),
                   ("[]", lambda r: r["flow"].update(flows=[])), ("no flow slice", lambda r: r.pop("flow"))):
    r = reg()
    mut(r)
    check(flows_findings(r) == [], f"flows {label}: no R-FLOWS finding (screens in no flow are not reported)")

print("3 · every ERROR fires on a broken registry")


def broken(mut):
    r = reg()
    mut(r)
    return r


cases = [
    ("entry that is not a screen", lambda r: r["flow"]["flows"][0].update(entry="nope"), "'nope' is not a screen id"),
    ("a screens[] id that is not a screen", lambda r: r["flow"]["flows"][0]["screens"].append("ghost"), "'ghost' is not a screen id"),
    ("a screen in two flows", lambda r: r["flow"]["flows"][1]["screens"].append("login"), "already in flow 'sign-in'"),
    ("a screen listed twice in one flow", lambda r: r["flow"]["flows"][0]["screens"].append("login"), "listed twice"),
    ("a flow without an entry", lambda r: r["flow"]["flows"][1].pop("entry"), "needs an entry"),
    ("a flow without ends", lambda r: r["flow"]["flows"][1].update(ends=[]), "at least one end"),
    ("a flow with no ends key", lambda r: r["flow"]["flows"][1].pop("ends"), "at least one end"),
    ("a duplicate flow id", lambda r: r["flow"]["flows"][1].update(id="sign-in"), "duplicate flow id"),
    ("a flow without a name", lambda r: r["flow"]["flows"][1].pop("name"), "needs a name"),
    ("a flow without screens[]", lambda r: r["flow"]["flows"][1].pop("screens"), "screens[] array"),
    ("an end whose from is not a screen", lambda r: r["flow"]["flows"][0]["ends"][0].update({"from": "nowhere"}), "'nowhere' is not a screen id"),
    ("an end without an id", lambda r: r["flow"]["flows"][0]["ends"][0].pop("id"), "an end needs an id"),
    ("a duplicate end id", lambda r: r["flow"]["flows"][0]["ends"][1].update(id="rejected"), "duplicate end id"),
    ("a decision whose from is not a screen", lambda r: r["flow"]["flows"][0]["decisions"][0].update({"from": "nowhere"}), "'nowhere' is not a screen id"),
    ("a branch to nothing", lambda r: r["flow"]["flows"][0]["decisions"][0]["branches"][0].update(to="void"), "neither a screen id nor one of this flow's end ids"),
    ("a branch to a flow that is not there", lambda r: r["flow"]["flows"][0]["decisions"][0]["branches"][0].update(to="flow:zzz"), "'flow:zzz' is not a flow id"),
    ("an exit to a flow that is not there", lambda r: r["flow"]["flows"][0]["exits"][0].update(to="flow:zzz"), "'flow:zzz' is not a flow id"),
    ("an exit to a screen that is not there", lambda r: r["flow"]["flows"][0]["exits"][0].update(to="screen:zzz"), "'screen:zzz' is not a screen id"),
    ("an exit with a bare target", lambda r: r["flow"]["flows"][0]["exits"][0].update(to="account"), "must be"),
    ("an exit whose from is not a screen", lambda r: r["flow"]["flows"][0]["exits"][0].update({"from": "nowhere"}), "'nowhere' is not a screen id"),
    ("flows that is not an array", lambda r: r["flow"].update(flows={"a": 1}), "must be an array"),
    ("a flow that is not an object", lambda r: r["flow"]["flows"].append("x"), "must be an object"),
]
for label, mut, needle in cases:
    check(fires(broken(mut), needle), f"ERROR: {label}")
r = broken(lambda r: r["flow"]["flows"][0]["exits"][0].update(to="screen:account"))
check(flows_findings(r, severity="ERROR") == [], "an exit to screen:<id> and to flow:<id> both resolve")
r = broken(lambda r: r["flow"]["flows"][0]["decisions"][0]["branches"][1].update(to="flow:account"))
check(flows_findings(r, severity="ERROR") == [], "a branch to flow:<id> resolves")

d, _ = project(lambda r: r["flow"]["flows"][1].update(entry="nope"))
p = subprocess.run([sys.executable, LINT, "--strict", os.path.join(d, "registry.json")], capture_output=True, text=True)
check(p.returncode == 2 and "ERROR [R-FLOWS]" in p.stdout, f"a broken registry exits 2 through the CLI (rc={p.returncode})")

print("4 · WARN rules")
r = broken(lambda r: r["flow"]["flows"].pop(1))
w = flows_findings(r, severity="WARN")
check(any("'account'" in f.where and "in no flow" in f.msg for f in w), "WARN: a screen in no flow (the other flow removed)")
check(flows_findings(r, severity="ERROR") == [] or all("flow:account" in f.msg for f in flows_findings(r, severity="ERROR")),
      "…removing a flow leaves only the dangling flow:account exit as an ERROR")

def body(screen, *links):
    """A render body whose ONLY screen links are the given data-nav targets (the extractor reads these)."""
    anchors = "".join('<a data-nav=\\"%s\\">x</a>' % t for t in links)
    return {"render/screens/%s.js" % screen:
            "function renderScreen%s(props) {\n  return '<div>%s</div>';\n}\n" % (screen.capitalize(), anchors)}


def bodies(**links):
    """All three screen bodies, each with exactly the links given (none by default): the fixture's own
    real links (login->account, ...) are replaced, so a test that needs "no link" really has none."""
    out = {}
    for s in ("login", "dashboard", "account"):
        out.update(body(s, *links.get(s, ())))
    return out


def exit_from(r, flow_i, frm):
    return next(x for x in r["flow"]["flows"][flow_i]["exits"] if x["from"] == frm)


# the fixture's own bodies carry real links; they are detected, and the fixture's exits cover them
d, r = project()
check(set(L._nav_edges(d)) == {("login", "dashboard"), ("login", "account"), ("dashboard", "account"),
                               ("account", "dashboard"), ("account", "login")},
      "the fixture's real links (incl. the dataNav / dataGo props) are detected by logic_extract")
check(flows_findings(r, d) == [], "…and every one that leaves its flow has an exits[] entry: no finding")
d, r = project(lambda r: exit_from(r, 1, "account").update({"from": "dashboard"}))
check(any("'account' links to 'login'" in f.msg for f in flows_findings(r, d, "WARN")),
      "drop the account flow's exit and its real links back to sign-in are reported")

# a nav link leaving the flow
d, r = project(lambda r: r["flow"]["flows"][0].pop("exits"), bodies(dashboard=["account"]))
w = flows_findings(r, d, "WARN")
check(any("'dashboard'" in f.msg and "'account'" in f.msg and "no exits[] entry" in f.msg for f in w),
      "WARN: a data-nav link leaving the flow with no exits[] entry (links read via logic_extract)")
check(len(w) == 1 and not any(f.severity == "ERROR" for f in flows_findings(r, d)), "…exactly that one, and only a WARN")
d, r = project(None, bodies(dashboard=["account"]))
check(flows_findings(r, d) == [], "the fixture's exit {to: flow:account, from: dashboard} silences it")
d, r = project(lambda r: exit_from(r, 0, "dashboard").update(to="screen:account"), bodies(dashboard=["account"]))
check(flows_findings(r, d) == [], "an exit to screen:account silences it too")
d, r = project(lambda r: exit_from(r, 0, "dashboard").update({"from": "login"}), bodies(dashboard=["account"]))
check(any("'dashboard'" in f.msg and "no exits[] entry" in f.msg for f in flows_findings(r, d, "WARN")),
      "an exit from a DIFFERENT screen does not silence it")
d, r = project(lambda r: exit_from(r, 0, "dashboard").update(to="flow:sign-in"), bodies(dashboard=["account"]))
check(any("'dashboard'" in f.msg and "no exits[] entry" in f.msg for f in flows_findings(r, d, "WARN")),
      "an exit to the WRONG flow does not silence it")
d, r = project(None, bodies(login=["dashboard"], dashboard=["login"]))
check(flows_findings(r, d) == [], "a link between two screens of the SAME flow needs no exit")
check(flows_findings(reg(), None, "WARN") == [], "no project folder: the nav-based WARNs are skipped, not guessed")


def cut_ends(r):
    f = r["flow"]["flows"][0]
    f["decisions"] = []
    f["ends"] = [{"id": "signed-in", "label": "Signed in", "from": "dashboard"}]


# reachability of an end from the entry
d, r = project(cut_ends, bodies(login=["dashboard"]))
check(flows_findings(r, d) == [], "reachability: login -> dashboard by a link reaches the end at dashboard")
d, r = project(cut_ends)
check(flows_findings(r, d) == [], "reachability: the fixture's real login -> dashboard link does the same")
d, r = project(cut_ends, bodies())
w = flows_findings(r, d, "WARN")
check(any("no end is reachable" in f.msg and "'sign-in'" in f.where for f in w),
      "WARN: no link/decision leads from the entry to the end's screen -> no end reachable")
d, r = project(lambda r: (cut_ends(r), r["flow"]["flows"][0].update(decisions=[{
    "id": "valid", "label": "?", "from": "login", "branches": [{"label": "Yes", "to": "signed-in"}]}])), bodies())
check(flows_findings(r, d) == [], "a decision branch straight to an end id makes that end reachable")
d, r = project(lambda r: (cut_ends(r), r["flow"]["flows"][0].update(decisions=[{
    "id": "valid", "label": "?", "from": "login", "branches": [{"label": "Yes", "to": "dashboard"}]}])), bodies())
check(flows_findings(r, d) == [], "a decision branch to a screen makes that screen's end reachable")
d, r = project(lambda r: (cut_ends(r), r["flow"]["flows"][0].update(decisions=[{
    "id": "valid", "label": "?", "from": "login", "branches": [{"label": "Out", "to": "flow:account"}]}])), bodies())
check(any("no end is reachable" in f.msg for f in flows_findings(r, d, "WARN")),
      "a decision branch to another flow is not an end: still unreachable")

print("5 · exit codes")
d, _ = project(lambda r: r["flow"]["flows"][0].pop("exits"), bodies(dashboard=["account"]))
p = subprocess.run([sys.executable, LINT, os.path.join(d, "registry.json")], capture_output=True, text=True)
check("[R-FLOWS-GAP]" in p.stdout and "ERROR" not in p.stdout and "WARN [R-FLOWS]" not in p.stdout,
      f"a flow gap is reported as R-FLOWS-GAP, never as an R-FLOWS error (rc={p.returncode})")
check("R-FLOWS-GAP" in L.ADVISORY_CODES and "R-FLOWS" not in L.ADVISORY_CODES,
      "R-FLOWS-GAP is advisory (gaps never block); R-FLOWS errors still gate")

print()
if fails:
    print(f"✗ {len(fails)} failure(s)")
    sys.exit(1)
print("✓ flows lint — all checks passed")
