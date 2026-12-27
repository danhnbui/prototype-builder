#!/usr/bin/env python3
"""
reach_props.py — the static reachability check reads a component-first project correctly.

Only an atom may emit a raw attribute, so a button writes  data-nav="' + pbEscape(props.dataNav) + '"
and the screen passes  dataNav: 'account'.  The check used to read that JavaScript as the target:

  - `test_run.py --server` reported 3 false T-REACH errors on the golden fixture (exit 2)
  - `test_run.py --explore` called every screen a dead end and two of three unreachable

  pure half   _extract_targets(): a computed attribute is skipped · a literal attribute is kept ·
              a dataNav / dataGo / dataRedirect prop is a target · a typo in either is still found
  fixtures    golden and flows: no T-REACH finding · no dead end · nothing unreachable

Hermetic, no browser.  Usage:  python3 tests/reach_props.py     Exit: 0 = pass · 1 = a failure
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pb", "tools"))

import test_run as tr  # noqa: E402

FAIL = []


def check(cond, msg):
    print(("  ✓ " if cond else "  ✗ ") + msg)
    if not cond:
        FAIL.append(msg)


def main():
    print("1 · _extract_targets")
    atom = """if (props.dataNav) a += ' data-nav="' + pbEscape(props.dataNav) + '"';"""
    check(tr._extract_targets(atom) == [], "a computed attribute is not a target")
    check(tr._extract_targets('<a data-nav="account">') == [("data-nav", "account")], "a literal attribute is kept")
    screen = "pbUse('button', { label: 'Go', dataNav: 'account' }) + pbUse('button', { dataGo: \"home\" })"
    check(sorted(tr._extract_targets(screen)) == [("data-go", "home"), ("data-nav", "account")],
          "dataNav and dataGo props are targets")
    check(tr._extract_targets("pbUse('button', { dataRedirect: 'done' })") == [("data-redirect", "done")],
          "a dataRedirect prop is a target")

    print("2 · a typo is still an error")
    reg = {"screens": [{"id": "home", "render": "pbUse('button', { dataNav: 'acount' })"},
                       {"id": "account", "render": '<a data-nav="hom">'}],
           "components": [{"id": "button", "render": atom}]}
    found = sorted(f.where for f in tr.reachability_findings(reg, ROOT))
    check(len(found) == 2 and "acount" in found[1] and "hom" in found[0],
          "a mistyped prop and a mistyped attribute are both reported (%d found)" % len(found))

    print("3 · the fixtures")
    for name in ("golden", "flows"):
        base = os.path.join(ROOT, "fixtures", name)
        path = os.path.join(base, "registry.json")
        with open(path, encoding="utf-8") as f:
            reg = json.load(f)
        check(tr.reachability_findings(reg, base) == [], "%s: no T-REACH finding" % name)
        text = subprocess.run([sys.executable, os.path.join(ROOT, "pb", "tools", "test_run.py"), "--explore", path],
                              capture_output=True, text=True, timeout=60).stdout
        check("dead-ends (no outgoing navigation): (none)" in text, "%s: no screen is called a dead end" % name)
        check("unreachable (never a navigation target): (none)" in text, "%s: no screen is called unreachable" % name)
        check("broken links" not in text, "%s: no broken link" % name)

    print("\n%s" % ("FAIL: %d" % len(FAIL) if FAIL else "all passed"))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
