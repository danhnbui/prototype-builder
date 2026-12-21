#!/usr/bin/env python3
"""
proto_canvas_perf.py — the Canvas view with 40 screens (docs/flow-canvas-spec.md, "Performance").

The golden project's three screens are cloned to 40 in a temp copy of the registry (each clone gets its own
render body, a link to the next clone, and a place in a flow), then the board is opened and driven:

  1  the board draws in < 1 s after load (in-page: layout + markup + the first live frame; and wall clock
     from the load event to the first live frame)
  2  at most 12 frames hold live content at any moment — sampled every animation frame while the view is
     zoomed and panned across the whole board — and the rest are placeholders
  3  below 35% zoom no frame is live
  4  a board of 40 UNASSIGNED screens (no flows) draws and caps the same way, as a grid, not a mile-wide row
  5  the board is built from one SVG layer and one node per screen, however many frames are live

Usage:  python3 tests/proto_canvas_perf.py
Exit:   0 = clean · 1 = a failure · 2 = Playwright/browser not available (skip)
"""
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "pb", "tools")
TPL = os.path.join(ROOT, "pb", "template")
GOLDEN_DIR = os.path.join(ROOT, "fixtures", "golden")

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("SKIP: playwright not installed (pip install playwright && playwright install chromium)")
    sys.exit(2)

_fail = []
N = 40
MAX_LIVE = 12


def check(cond, msg):
    print(f"  {'✓' if cond else '✗'} {msg}")
    if not cond:
        _fail.append(msg)


def _load(stem, path):
    spec = importlib.util.spec_from_file_location(stem, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[stem] = m
    spec.loader.exec_module(m)
    return m


render = _load("render", os.path.join(TOOLS, "render.py"))
GEOM_JS = _load("proto_canvas", os.path.join(ROOT, "tests", "proto_canvas.py")).GEOM_JS   # the arrow geometry check, shared with proto_canvas.py


def board(tmp, name, flowed, hub=False, stack=False):
    """The golden project grown to N screens, each clone linking on to the next.
    flowed: 4 flows of 10 screens each; else no flow.flows at all (one Unassigned lane).
    hub: instead, 14 clones in ONE flow where every screen also links back to the first — thirteen links stacked on one node.
    stack: no flows, and every clone ALSO keeps golden's two links (to dashboard and to account) — 37 links into each of two nodes."""
    n = 14 if hub else N
    d = os.path.join(tmp, name)
    shutil.copytree(GOLDEN_DIR, d)
    reg_path = os.path.join(d, "registry.json")
    reg = json.load(open(reg_path, encoding="utf-8"))
    base = next(s for s in reg["screens"] if s["id"] == "login")
    body = open(os.path.join(d, "render", "screens", "login.js"), encoding="utf-8").read()
    if hub:
        reg["screens"] = []
    ids = [s["id"] for s in reg["screens"]]
    names = [f"clone-{i:02d}" for i in range(n - len(ids))] if not hub else [f"hub-{i:02d}" for i in range(n)]
    for i, sid in enumerate(names):
        nxt = names[(i + 1) % len(names)]
        fn = "renderScreen" + sid.title().replace("-", "")
        # the clone's own two links (golden's button props) go to the next clone, or — in the hub — one to the hub
        src = body.replace("renderScreenLogin", fn)
        if not stack:
            src = src.replace("dataGo: 'dashboard'", f"dataGo: '{names[0] if hub else nxt}'").replace("dataNav: 'account'", f"dataNav: '{nxt}'")
        src = src.replace("'</div></div>';", f"'<a data-nav=\"{nxt}\" href=\"#\">Next</a></div></div>';")
        open(os.path.join(d, "render", "screens", f"{sid}.js"), "w", encoding="utf-8").write(src)
        clone = json.loads(json.dumps(base))
        clone.update({"id": sid, "name": sid.replace("-", " ").title(), "renderFn": fn, "renderSrc": f"render/screens/{sid}.js"})
        reg["screens"].append(clone)
        ids.append(sid)
    assert len(reg["screens"]) == n
    if hub:
        reg["flow"]["flows"] = [{"id": "hub", "name": "Hub", "entry": ids[0], "screens": ids, "ends": [{"id": "done", "label": "Done", "from": ids[-1]}]}]
    elif flowed:
        per = N // 4
        reg["flow"]["flows"] = [
            {"id": f"f{k}", "name": f"Flow {k}", "entry": ids[k * per], "screens": ids[k * per:(k + 1) * per],
             "ends": [{"id": f"e{k}", "label": "Done", "from": ids[(k + 1) * per - 1]}],
             "exits": [{"to": f"flow:f{(k + 1) % 4}", "from": ids[k * per]}]}
            for k in range(4)]
    json.dump(reg, open(reg_path, "w", encoding="utf-8"))
    out = os.path.join(d, "prototype.html")
    render.render_file(reg_path, os.path.join(TPL, "prototype.html"), out)
    return out


def sample_script():
    """A per-frame sampler: the most frames that were ever live at once (by the DOM, not by the board's own count)."""
    return """() => { window.__max = 0; window.__samples = 0;
      const tick = () => { const n = document.querySelectorAll('.cv-node--screen[data-live]').length; if (n > window.__max) window.__max = n; window.__samples++; window.__raf = requestAnimationFrame(tick); };
      tick(); }"""


def run(b, label, url, total=N):
    print(label)
    ctx = b.new_context(viewport={"width": 1440, "height": 900})
    pg = ctx.new_page()
    pg.route("**/*", lambda r: r.continue_() if r.request.url.startswith(("file:", "data:", "blob:")) else r.abort())
    errors = []
    pg.on("console", lambda m: errors.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(url, wait_until="load")
    t0 = time.time()
    pg.wait_for_function("() => document.querySelector('.cv-node--screen[data-live]')", timeout=10000)
    wall = (time.time() - t0) * 1000
    st = pg.evaluate("pbCvStats()")
    check(st["drawMs"] < 1000 and st["firstLiveMs"] is not None and st["firstLiveMs"] < 1000,
          f"draws in < 1 s: layout + markup {st['drawMs']:.0f} ms, first live frame {st['firstLiveMs']:.0f} ms after the draw began")
    check(wall < 1000, f"…and the first live frame is there {wall:.0f} ms after the load event")
    check(st["nodes"] == total and pg.locator(".cv-node--screen").count() == total, f"a node per screen ({st['nodes']})")
    check(pg.locator("svg.cv-edges").count() == 1, f"one SVG edge layer, {st['edges']} arrows")
    pg.evaluate(sample_script())
    pg.wait_for_timeout(300)
    live0 = pg.locator(".cv-node--screen[data-live]").count()
    check(1 <= live0 <= MAX_LIVE, f"{live0} live frames at the opening view (≤ {MAX_LIVE})")

    # drive the view across the whole board: several zooms, and a pan to every screen
    worst = 0
    for scale in (0.36, 0.5, 1.0, 0.36, 0.2, 0.36):
        pg.evaluate("s => { const S = PB_CV.S; S.ctl.centerOn(S.lay.W / 2, S.lay.H / 2, s, false); }", scale)
        pg.wait_for_timeout(250)
        n = pg.locator(".cv-node--screen[data-live]").count()
        worst = max(worst, n)
        if scale < 0.35:
            check(n == 0 and pg.locator(".cv-ph").count() == total, f"at {int(scale * 100)}% every frame is a placeholder ({n} live, {pg.locator('.cv-ph').count()} placeholders)")
        else:
            check(n <= MAX_LIVE, f"at {int(scale * 100)}% across the middle of the board: {n} live ≤ {MAX_LIVE}")
    ids = pg.evaluate("[...document.querySelectorAll('.cv-node--screen')].map(n => n.getAttribute('data-cv-screen'))")
    for sid in ids:
        pg.evaluate("id => pbCvPan(id, { instant: true, minScale: 0.5 })", sid)
        pg.wait_for_timeout(40)
    pg.wait_for_timeout(250)
    mx = pg.evaluate("window.__max")
    smp = pg.evaluate("window.__samples")
    check(mx <= MAX_LIVE, f"over the whole run ({smp} frames sampled, a pan to each of the {len(ids)} screens): never more than {mx} live at once")
    check(worst >= 1 and mx >= 1, "…and frames do go live where the view is")
    n_ph = pg.locator(".cv-node--screen .cv-ph").count()
    check(n_ph >= total - MAX_LIVE, f"the rest are placeholders ({n_ph} of {total})")
    # many edges stacked above the frames, or into a strip, each keep a line of their own
    g = pg.evaluate(GEOM_JS)
    check(g["nseg"] >= st["edges"] and not g["overlaps"], f"{g['nseg']} edge segments: none shares a line with another's for more than 8px ({len(g['overlaps'])} do: {g['overlaps'][:2]})")
    check(not g["hits"], f"…and no label sits on a path, an arrowhead or another label ({len(g['hits'])} do: {g['hits'][:2]})")
    lv = pg.evaluate("""() => { const S = PB_CV.S; return S.lay.plans.map(P => [P.lane.id, P.chanLv, P.stripLv, P.chanH]); }""")
    print(f"    channel levels / strip levels per lane (the tallest channel is what holds the stacked links): {lv}")
    check(not errors, f"no console errors ({errors[:2]})")
    ctx.close()
    return st


def main():
    tmp = tempfile.mkdtemp(prefix="pb-canvas-perf-")
    try:
        flowed = board(tmp, "flowed", True)
        plain = board(tmp, "plain", False)
        hub = board(tmp, "hub", True, hub=True)
        stack = board(tmp, "stack", False, stack=True)
        with sync_playwright() as p:
            try:
                b = p.chromium.launch()
            except Exception as e:  # noqa: BLE001
                print(f"SKIP: chromium not available ({e})")
                return 2
            st = run(b, "1 · 40 screens in 4 flows", "file://" + flowed + "?view=canvas")
            print(f"    board {st['W']:.0f} × {st['H']:.0f}, {st['lanes']} lanes")
            st2 = run(b, "2 · 40 screens in no flow (one Unassigned lane)", "file://" + plain + "?view=canvas")
            check(st2["lanes"] == 1 and st2["W"] < 40 * 1000, f"…laid out as a grid ({st2['W']:.0f} × {st2['H']:.0f}), not a row of 40")
            st3 = run(b, "3 · a hub: 14 screens in one flow, every one linking back to the first", "file://" + hub + "?view=canvas", total=14)
            check(st3["lanes"] == 1 and st3["edges"] >= 13 + 13, f"…{st3['edges']} arrows in one lane, thirteen of them stacked on the hub's top")
            st4 = run(b, "4 · the worst case: 40 unassigned screens, 37 of them linking to the same two", "file://" + stack + "?view=canvas")
            check(st4["edges"] >= 37 * 2, f"…{st4['edges']} arrows, 74 of them stacked on two screens, each on a line of its own")
            b.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print()
    if _fail:
        print(f"FAIL — {len(_fail)} check(s):")
        for m in _fail:
            print(f"  · {m}")
        return 1
    print("OK — 40 screens draw fast and never hold more than 12 frames.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
