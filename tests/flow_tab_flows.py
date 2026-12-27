#!/usr/bin/env python3
"""
flow_tab_flows.py — UX Design → User Flow draws its diagram in a project that has `flow.flows[]`.

Schema 15 added `flow.flows[]`: one entry per flow, a list of screens for the Canvas, with no
`mermaid` text of its own. The User Flow tab preferred `flows[]` over `flow.mermaid` and handed
Mermaid each entry's `mermaid` field, which was the text "undefined". Mermaid threw, and the tab
showed "Diagrams couldn't load … check your connection" in every project on schema 15, online or
not. No test saw it, because every browser test blocks the network and so never loads Mermaid.

Mermaid is replaced here by a stub that records the text it is asked to draw and rejects text that
is not a diagram, which is what the real one does.

  1  fixtures/flows (schema 15, flows[] without diagrams): the tab draws `flow.mermaid`
  2  a flow that carries its own `mermaid` is still the one drawn, and the picker lists only those
  3  text Mermaid rejects says the diagram has an error; it does not blame the connection

Usage:  python3 tests/flow_tab_flows.py
Exit:   0 = clean · 1 = a failure · 2 = Playwright/browser not available (skip)
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "pb", "tools")
SHELL = os.path.join(ROOT, "pb", "template", "prototype.html")
FLOWS = os.path.join(ROOT, "fixtures", "flows")

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("SKIP: playwright not installed (pip install playwright && playwright install chromium)")
    sys.exit(2)

_fail = []

STUB = """
window.__drawn = [];
window.mermaid = {
  initialize: function () {},
  run: function (o) {
    var bad = false;
    document.querySelectorAll(o.querySelector).forEach(function (el) {
      var t = el.textContent; window.__drawn.push(t);
      if (/^\\s*(flowchart|graph|erDiagram)\\b/.test(t)) el.innerHTML = '<svg data-stub="1"></svg>'; else bad = true;
    });
    return bad ? Promise.reject(new Error('parse error')) : Promise.resolve();
  }
};
"""


def check(cond, msg):
    print(f"  {'✓' if cond else '✗'} {msg}")
    if not cond:
        _fail.append(msg)


def project(d, name, edit=None):
    """A copy of the flows fixture, optionally edited, rendered to one HTML file. Returns its path."""
    dst = os.path.join(d, name)
    shutil.copytree(FLOWS, dst)
    reg_path = os.path.join(dst, "registry.json")
    if edit:
        with open(reg_path, encoding="utf-8") as f:
            reg = json.load(f)
        edit(reg)
        with open(reg_path, "w", encoding="utf-8") as f:
            json.dump(reg, f)
    out = os.path.join(dst, "out.html")
    subprocess.run([sys.executable, os.path.join(TOOLS, "render.py"), reg_path, SHELL, out],
                   check=True, capture_output=True, timeout=120)
    return out


def open_flow_tab(b, path):
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    pg.route("**/*", lambda r: r.continue_() if r.request.url.startswith(("file:", "data:", "blob:")) else r.abort())
    pg.add_init_script(STUB)
    pg.goto("file://" + path)
    pg.wait_for_selector("button.meta-tab", timeout=10000)
    pg.locator("button.meta-tab", has_text="UX Design").click()
    pg.locator('[data-ux-view="flow"]').click()
    pg.wait_for_timeout(600)
    return pg


def main():
    d = tempfile.mkdtemp(prefix="pb-flowtab-")
    try:
        with sync_playwright() as p:
            try:
                b = p.chromium.launch()
            except Exception as e:  # noqa: BLE001
                print("SKIP: Chromium cannot be launched (%s)" % str(e).splitlines()[0])
                return 2

            print("1 · schema 15: flows[] are screen lists, the diagram is flow.mermaid")
            pg = open_flow_tab(b, project(d, "plain"))
            drawn = pg.evaluate("window.__drawn")
            check(len(drawn) == 1 and drawn[0].lstrip().startswith(("flowchart", "graph")),
                  "Mermaid is handed the flow's diagram text (got %r)" % (drawn[0][:24] if drawn else None))
            check(pg.locator("#flow-stage svg").count() == 1, "the diagram is drawn")
            check(pg.locator(".pb-diagram-fail").count() == 0, "no failure message")
            check(pg.locator(".pb-flow-select").count() == 0, "no flow picker: no flow carries its own diagram")
            pg.close()

            print("2 · a flow with its own diagram is the one drawn")
            def own(reg):
                reg["flow"]["flows"][0]["mermaid"] = "flowchart LR\n  A([Start]) --> B[Own]"
            pg = open_flow_tab(b, project(d, "own", own))
            drawn = pg.evaluate("window.__drawn")
            check(len(drawn) == 1 and "B[Own]" in drawn[0], "the flow's own diagram is drawn")
            check(pg.locator(".pb-diagram-fail").count() == 0, "no failure message")
            pg.close()

            print("3 · text Mermaid rejects is a diagram error, not a connection error")
            def broken(reg):
                reg["flow"]["mermaid"] = "this is not a diagram"
            pg = open_flow_tab(b, project(d, "broken", broken))
            msg = pg.locator(".pb-diagram-fail").inner_text() if pg.locator(".pb-diagram-fail").count() else ""
            check("couldn\u2019t be drawn" in msg, "says the diagram could not be drawn")
            check("connection" not in msg, "does not blame the connection")
            pg.close()
            b.close()
    finally:
        shutil.rmtree(d, ignore_errors=True)

    print("\n%s" % ("FAIL: %d" % len(_fail) if _fail else "all passed"))
    return 1 if _fail else 0


if __name__ == "__main__":
    sys.exit(main())
