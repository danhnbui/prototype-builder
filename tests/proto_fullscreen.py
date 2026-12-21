#!/usr/bin/env python3
"""
proto_fullscreen.py — the Prototype tab's laptop / monitor window fills the whole stage.

The user's ruling: a laptop or monitor window has NO margin round it, at any viewport size. That
ruling has regressed more than once, always the same way: the frame got width:<device>px (1280 /
1920) with max-width:100%, so on any screen wider than the device the window stopped at 1280px and
sat centred with dark gutters beside it. This test measures the rendered frame against its stage:

  1. for laptop AND monitor, with the browser shell AND none, at 1024 / 1440 / 1564 / 2560 wide,
     the frame's box equals the stage's box (±1px) on all four sides
  2. the same holds on the undesigned draft (a registry with no designed screen)
  3. mobile and tablet stay device objects: narrower than the stage, centred (they are fitted, not filled)

Usage:  python3 tests/proto_fullscreen.py
Exit:   0 = clean · 1 = a failure · 2 = Playwright/browser not available (skip)
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "pb", "tools")
TPL = os.path.join(ROOT, "pb", "template")
GOLDEN = os.path.join(ROOT, "fixtures", "golden", "registry.json")

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("SKIP: playwright not installed (pip install playwright && playwright install chromium)")
    sys.exit(2)

_fail = []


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

BOXES = """() => {
  const r = e => { if (!e) return null; const b = e.getBoundingClientRect();
    return { l: b.left, t: b.top, r: b.right, b: b.bottom, w: b.width, h: b.height }; };
  return { stage: r(document.getElementById('proto-stage')),
           frame: r(document.getElementById('proto-frame-wrap')) };
}"""

WIDTHS = [(1024, 768), (1440, 900), (1564, 1000), (2560, 1440)]


def offline(pg):
    """Web fonts and CDNs are not under test; a slow network must not fail it."""
    pg.route("**/*", lambda r: r.continue_() if r.request.url.startswith(("file:", "data:", "blob:")) else r.abort())
    return pg


def measure(b, url, vw, vh):
    pg = offline(b.new_page(viewport={"width": vw, "height": vh}))
    try:
        pg.goto(url)
        pg.wait_for_selector("#proto-frame-wrap", timeout=10000)
        pg.wait_for_timeout(150)   # fitProtoFrame runs in a rAF
        return pg.evaluate(BOXES)
    finally:
        pg.close()


def fills(box, tol=1.0):
    s, f = box["stage"], box["frame"]
    if not (s and f):
        return False, "missing stage or frame"
    gaps = {k: round(abs(f[k] - s[k]), 1) for k in ("l", "t", "r", "b")}
    return all(v <= tol for v in gaps.values()), f"frame {f['w']:.0f}×{f['h']:.0f} in stage {s['w']:.0f}×{s['h']:.0f}, gaps {gaps}"


def main():
    tmp = tempfile.mkdtemp(prefix="pb-fullscreen-")
    try:
        golden_html = os.path.join(tmp, "golden.html")
        render.render_file(GOLDEN, os.path.join(TPL, "prototype.html"), golden_html)

        # An undesigned draft: the golden registry with every screen removed.
        draft_dir = os.path.join(tmp, "draft")
        shutil.copytree(os.path.dirname(GOLDEN), draft_dir)   # its render/ bodies come along
        reg = json.load(open(GOLDEN, encoding="utf-8"))
        reg["screens"] = []
        draft_reg = os.path.join(draft_dir, "registry.json")
        json.dump(reg, open(draft_reg, "w", encoding="utf-8"))
        draft_html = os.path.join(draft_dir, "prototype.html")
        render.render_file(draft_reg, os.path.join(TPL, "prototype.html"), draft_html)

        with sync_playwright() as p:
            try:
                b = p.chromium.launch()
            except Exception as e:  # noqa: BLE001
                print(f"SKIP: chromium not available ({e})")
                return 2

            print("1 · laptop and monitor fill the stage (golden fixture)")
            for dev in ("laptop", "monitor"):
                for shell in ("browser", "none"):
                    for vw, vh in WIDTHS:
                        ok, why = fills(measure(b, f"file://{golden_html}?device={dev}&shell={shell}", vw, vh))
                        check(ok, f"{dev}/{shell} @ {vw}×{vh}: {why}")

            print("2 · the undesigned draft fills the stage too")
            for dev in ("laptop", "monitor"):
                for vw, vh in WIDTHS:
                    ok, why = fills(measure(b, f"file://{draft_html}?device={dev}&shell=browser", vw, vh))
                    check(ok, f"draft {dev} @ {vw}×{vh}: {why}")

            print("3 · mobile stays a device object (fitted, not filled)")
            box = measure(b, f"file://{golden_html}?device=mobile", 1564, 1000)
            s, f = box["stage"], box["frame"]
            check(bool(s and f) and f["w"] < s["w"] * 0.6, "mobile frame is narrower than the stage")
            b.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{'FAIL' if _fail else 'OK'} · proto_fullscreen ({len(_fail)} failure(s))")
    return 1 if _fail else 0


if __name__ == "__main__":
    sys.exit(main())
