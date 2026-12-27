#!/usr/bin/env python3
"""
logic_shell_helpers.py — the undefined-helper check knows the helpers the shell installs from a table.

The demo-model helpers (pbRole, pbPersona, pbCan, pbSeed, pbEntry, pbCtx, pbBack, pbSandboxRow) are
object keys copied onto `window`, not `function NAME` declarations, so `collect_shell_defs()` missed
them and `logic_check.py` reported L-UNDEF for a body that used them as the canon says to:
5 false errors and exit 2 on fixtures/demo-model.

  1  every demo-model helper is a shell definition
  2  fixtures/demo-model, golden and flows have no L-UNDEF finding
  3  a helper that really is defined nowhere is still reported

Hermetic, no browser.  Usage:  python3 tests/logic_shell_helpers.py     Exit: 0 = pass · 1 = a failure
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "pb", "tools")
sys.path.insert(0, TOOLS)

import logic_extract as lx  # noqa: E402

FAIL = []
HELPERS = ("pbRole", "pbPersona", "pbCan", "pbSeed", "pbEntry", "pbCtx", "pbBack", "pbSandboxRow")


def check(cond, msg):
    print(("  ✓ " if cond else "  ✗ ") + msg)
    if not cond:
        FAIL.append(msg)


def run_check(registry):
    p = subprocess.run([sys.executable, os.path.join(TOOLS, "logic_check.py"), registry],
                       capture_output=True, text=True, timeout=120)
    return p.returncode, p.stdout + p.stderr


def main():
    print("1 · the shell's table of helpers")
    shell = lx.default_shell_path()
    text = lx.strip_comments(open(shell, encoding="utf-8").read()) + "\n" + lx.strip_comments(lx.runtime_beside(shell) or "")
    defs = lx.collect_shell_defs(text)
    for name in HELPERS:
        check(name in defs, "%s is a shell definition" % name)

    print("2 · the fixtures")
    for name in ("demo-model", "golden", "flows"):
        _rc, out = run_check(os.path.join(ROOT, "fixtures", name, "registry.json"))
        check("L-UNDEF" not in out, "%s: no L-UNDEF finding" % name)

    print("3 · a helper defined nowhere is still an error")
    d = tempfile.mkdtemp(prefix="pb-undef-")
    try:
        shutil.copytree(os.path.join(ROOT, "fixtures", "golden"), os.path.join(d, "p"))
        reg_path = os.path.join(d, "p", "registry.json")
        with open(reg_path, encoding="utf-8") as f:
            reg = json.load(f)
        body = os.path.join(d, "p", reg["screens"][0]["renderSrc"])
        with open(body, "a", encoding="utf-8") as f:
            f.write("\nfunction goNowhere() { return pbNoSuchHelper(1); }\n")
        rc, out = run_check(reg_path)
        check("L-UNDEF" in out and "pbNoSuchHelper" in out and rc == 2, "pbNoSuchHelper() is reported, exit 2")
    finally:
        shutil.rmtree(d, ignore_errors=True)

    print("\n%s" % ("FAIL: %d" % len(FAIL) if FAIL else "all passed"))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
