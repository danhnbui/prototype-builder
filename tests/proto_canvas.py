#!/usr/bin/env python3
"""
proto_canvas.py — the Prototype tab's Canvas view (docs/flow-canvas-spec.md, "What the user sees").

The registry slice `flow.flows[]` is built here, on a temp copy of fixtures/golden (3 screens: login,
dashboard, account), so this test needs nothing but the shell. Every expectation is derived from that
registry and from what window.PB_LOGIC.nav reports at render, never from a hard-coded count.

  1  the Sandbox's View segment (Prototype | Canvas) switches the view; the single view is as it was
  2  ?view=canvas&flow=<id> opens the board on that flow's lane
  3  one lane per flow in flow.flows[] order, then Unassigned when a screen is in no flow
  4  Start, End, decision and exit nodes; the exit text, both forms
  5  arrows: one layer under the frames; screen→screen == PB_LOGIC.nav inside a lane; every flows[] edge drawn
  6  live frames: Sandbox device size and chrome, roles gate every frame, placeholders below 35% zoom
  7  a link to a screen in the same flow pans to it and pulses it, and the board is not re-rendered
  8  an exit box and a link to another flow jump, highlight for ~2 s, and show a Back chip that returns
  9  Pick (I) works inside a canvas frame, and names that frame's screen
 10  duplicate ids across frames: the frame in use owns the bare ids
 11  the structure tree lists flows → screens and pans on click; Compare is disabled with a reason
 12  V · F · 0; switching back opens the screen last clicked
 13  no flows → every screen in Unassigned, with the /pb:plan --flow line
 14  geometry: no two edges share a line for more than 8px; no label sits on another path, an arrowhead or a label
     (the Sign up / Settings board, fixtures/flows, and an Unassigned lane)
 15  a link to a screen the role cannot see: the single view's silence, matched
 16  a caption is never under a ring, and never cut off at the top
 17  the board opens at max(fit, 35%) held on the first lane's Start, with something live; F fits everything
 18  the pan and zoom survive a Sandbox repaint; a stale board never swallows a navigation; a 390 px window
 19  fixtures/flows (read only): the same counts, derived from its own registry
 20  the canvas code is one headed CSS section and one headed JS section

Usage:  python3 tests/proto_canvas.py
Exit:   0 = clean · 1 = a failure · 2 = Playwright/browser not available (skip)
"""
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "pb", "tools")
TPL = os.path.join(ROOT, "pb", "template")
GOLDEN_DIR = os.path.join(ROOT, "fixtures", "golden")
PROTO = os.path.join(TPL, "prototype.html")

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

FLOWS = [
    {"id": "signup", "name": "Sign up", "roles": ["guest", "member"], "entry": "login", "screens": ["login", "dashboard"],
     "decisions": [{"id": "valid", "label": "Valid?", "from": "login",
                    "branches": [{"label": "Yes", "to": "dashboard"}, {"label": "No", "to": "abandon"}]}],
     "ends": [{"id": "done", "label": "Signed in", "from": "dashboard"}, {"id": "abandon", "label": "Abandoned", "from": "login"}],
     "exits": [{"to": "flow:settings", "from": "dashboard", "label": "Manage account"}]},
    {"id": "settings", "name": "Settings", "entry": "account", "screens": ["account"],
     "ends": [{"id": "saved", "label": "Saved", "from": "account"}],
     "exits": [{"to": "screen:dashboard", "from": "account"}]},
]


def _patch_body(path, old, new):
    s = open(path, encoding="utf-8").read()
    i = s.rindex(old)
    open(path, "w", encoding="utf-8").write(s[:i] + new + s[i + len(old):])


def fixture(tmp, name, flows):
    """A copy of the golden project (registry + render bodies) with `flows` as flow.flows (None: no key at all)."""
    d = os.path.join(tmp, name)
    shutil.copytree(GOLDEN_DIR, d)
    reg_path = os.path.join(d, "registry.json")
    reg = json.load(open(reg_path, encoding="utf-8"))
    if flows is not None:
        reg["flow"]["flows"] = json.loads(json.dumps(flows))
        reg["flow"]["canvas"] = {"layout": "auto"}
    json.dump(reg, open(reg_path, "w", encoding="utf-8"))
    # a plain same-flow link, and an id both bodies use (rule 4)
    dupe = ('<div id="dupe-panel">idle</div><button id="dupe-btn" type="button" '
            "onclick=\"document.getElementById('dupe-panel').textContent='clicked in ' + this.closest('[data-cv-screen]').getAttribute('data-cv-screen')\">Dupe</button>")
    _patch_body(os.path.join(d, "render", "screens", "login.js"), "'</div></div>';",
                "'<a id=\"skip\" href=\"#\" data-nav=\"dashboard\">Skip to dashboard</a>" + dupe.replace("'", "\\'") + "</div></div>';")
    _patch_body(os.path.join(d, "render", "screens", "dashboard.js"), "'</div>';",
                "'<a id=\"signout\" href=\"#\" data-nav=\"login\">Sign out</a>" + dupe.replace("'", "\\'") + "</div>';")   # a link back, in the same flow
    out = os.path.join(d, "prototype.html")
    render.render_file(reg_path, PROTO, out)
    return out, reg


def offline(pg):
    pg.route("**/*", lambda r: r.continue_() if r.request.url.startswith(("file:", "data:", "blob:")) else r.abort())
    return pg


class Tab:
    def __init__(self, browser, url, w=1440, h=900):
        self.ctx = browser.new_context(viewport={"width": w, "height": h})
        try:
            self.ctx.grant_permissions(["clipboard-read", "clipboard-write"])
        except Exception:  # noqa: BLE001 — a build that refuses it: the Pick check falls back to the on-screen notice
            pass
        self.page = offline(self.ctx.new_page())
        self.errors = []
        self.page.on("console", lambda m: self.errors.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.page.goto(url)

    def ev(self, js, arg=None):
        return self.page.evaluate(js, arg) if arg is not None else self.page.evaluate(js)

    def ready(self, live=1):
        self.page.wait_for_selector("#cv-stage", timeout=10000)
        self.page.wait_for_function("n => window.pbCvStats && pbCvStats() && pbCvStats().live >= n", arg=live, timeout=10000)
        return self

    def settle(self, ms=700):
        self.page.wait_for_timeout(ms)

    def show(self, screen, scale=0.5):
        """Put a screen in the middle of the board (instantly) and wait for its frame to be live."""
        self.ev("([id, s]) => pbCvPan(id, { instant: true, minScale: s })", [screen, scale])
        self.page.wait_for_selector(f'.cv-node--screen[data-cv-screen="{screen}"][data-live]', timeout=8000)
        self.settle(150)

    def off_center(self, screen):
        return self.ev("""(id) => { const n = document.querySelector('.cv-node--screen[data-cv-screen="' + id + '"]').getBoundingClientRect();
          const v = document.getElementById('cv-viewport').getBoundingClientRect();
          return [Math.round(n.left + n.width / 2 - (v.left + v.width / 2)), Math.round(n.top + n.height / 2 - (v.top + v.height / 2))]; }""", screen)

    def close(self):
        self.ctx.close()


def count(t, sel):
    return t.ev("s => document.querySelectorAll(s).length", sel)


# What the arrows look like, read off the page (stage coordinates: each path carries its corner points in
# data-pts, each label its centre in left/top and its real size in offsetWidth/Height).
#   overlaps  two segments of DIFFERENT edges on one line (within 4px) over more than 8px
#   hits      a label box that touches any edge's path (1.5px of line either side), any edge's arrowhead (the 26px
#             square at the end of every path), or another label
GEOM_JS = """() => {
  const E = [...document.querySelectorAll('.cv-edge')].map(p => ({ i: +p.dataset.i, id: p.dataset.from + ' > ' + p.dataset.to,
    pts: p.dataset.pts.split(' ').map(s => s.split(',').map(Number)) }));
  const segs = [];
  E.forEach(e => { for (let k = 1; k < e.pts.length; k++) { const a = e.pts[k - 1], b = e.pts[k];
    segs.push({ e: e.i, id: e.id, x0: Math.min(a[0], b[0]), x1: Math.max(a[0], b[0]), y0: Math.min(a[1], b[1]), y1: Math.max(a[1], b[1]), hz: Math.abs(a[1] - b[1]) < 0.01 }); } });
  const overlaps = [];
  for (let i = 0; i < segs.length; i++) for (let j = i + 1; j < segs.length; j++) {
    const s = segs[i], t = segs[j];
    if (s.e === t.e || s.hz !== t.hz) continue;
    const near = s.hz ? Math.abs(s.y0 - t.y0) < 4 : Math.abs(s.x0 - t.x0) < 4;
    const len = s.hz ? Math.min(s.x1, t.x1) - Math.max(s.x0, t.x0) : Math.min(s.y1, t.y1) - Math.max(s.y0, t.y0);
    if (near && len > 8) overlaps.push(s.id + '  vs  ' + t.id + '  (' + Math.round(len) + 'px at ' + (s.hz ? 'y=' + Math.round(s.y0) : 'x=' + Math.round(s.x0)) + ')');
  }
  const heads = E.map(e => { const p = e.pts[e.pts.length - 2], q = e.pts[e.pts.length - 1], l = Math.hypot(q[0] - p[0], q[1] - p[1]) || 1;
    const cx = q[0] - (q[0] - p[0]) / l * 11, cy = q[1] - (q[1] - p[1]) / l * 11; return { e: e.i, id: e.id, x0: cx - 13, x1: cx + 13, y0: cy - 13, y1: cy + 13 }; });
  const labels = [...document.querySelectorAll('.cv-elabel')].map(l => { const w = l.offsetWidth, h = l.offsetHeight, cx = parseFloat(l.style.left), cy = parseFloat(l.style.top);
    return { e: +l.dataset.i, text: l.textContent, x0: cx - w / 2, x1: cx + w / 2, y0: cy - h / 2, y1: cy + h / 2 }; });
  const hit = (a, b) => a.x0 < b.x1 && a.x1 > b.x0 && a.y0 < b.y1 && a.y1 > b.y0;
  const hits = [];
  labels.forEach((L, i) => {
    segs.forEach(s => { if (hit(L, { x0: s.x0 - 1.5, x1: s.x1 + 1.5, y0: s.y0 - 1.5, y1: s.y1 + 1.5 })) hits.push('"' + L.text + '" on the path ' + s.id); });
    heads.forEach(h => { if (hit(L, h)) hits.push('"' + L.text + '" on the arrowhead of ' + h.id); });
    labels.forEach((M, j) => { if (j > i && hit(L, M)) hits.push('"' + L.text + '" on the label "' + M.text + '"'); });
  });
  return { overlaps: overlaps, hits: hits, nseg: segs.length, nlab: labels.length };
}"""


def check_geometry(page, label):
    g = page.evaluate(GEOM_JS)
    check(g["nseg"] > 0, f"{label}: {g['nseg']} edge segments and {g['nlab']} labels to look at")
    check(not g["overlaps"], f"{label}: no two edge segments share a line for more than 8px ({len(g['overlaps'])} do: {g['overlaps'][:3]})")
    check(not g["hits"], f"{label}: no label sits on another path, an arrowhead or a label ({len(g['hits'])} do: {g['hits'][:3]})")
    return g


def lane_offset(t, lane):
    """[dx, dy] of a lane's box centre from the centre of the viewport, and the lane's left/top inside it."""
    return t.ev("""(id) => { const l = document.querySelector('.cv-lane[data-cv-lane="' + id + '"]').getBoundingClientRect(), v = document.getElementById('cv-viewport').getBoundingClientRect();
      return [Math.round(l.left + l.width / 2 - (v.left + v.width / 2)), Math.round(l.top + l.height / 2 - (v.top + v.height / 2)), Math.round(l.left - v.left), Math.round(l.top - v.top), Math.round(l.width), Math.round(l.height), Math.round(v.width), Math.round(v.height)]; }""", lane)


def main():
    tmp = tempfile.mkdtemp(prefix="pb-canvas-")
    try:
        both, reg = fixture(tmp, "both", FLOWS)
        part_flows = [FLOWS[0]]
        partial, _ = fixture(tmp, "partial", part_flows)
        none_html, _ = fixture(tmp, "none", None)
        empty_html, _ = fixture(tmp, "empty", [])
        U = "file://" + both

        with sync_playwright() as p:
            try:
                b = p.chromium.launch()
            except Exception as e:  # noqa: BLE001
                print(f"SKIP: chromium not available ({e})")
                return 2

            # ── 1 · the View segment ────────────────────────────────────────────────────────────────
            print("1 · the Sandbox's View segment")
            t = Tab(b, U)
            t.page.wait_for_selector("#proto-frame-wrap")
            check(count(t, ".cv-stage") == 0 and t.ev("state.protoView") == "single", "the Prototype view is the default, and draws no board")
            t.page.keyboard.press("s")
            t.page.wait_for_selector("#pb-insp")
            seg = t.ev("""() => { const b = [...document.querySelectorAll('#pb-insp [data-sbx-f^="view-"]')];
              return { n: b.length, labels: b.map(x => x.textContent.trim()), on: b.filter(x => x.getAttribute('aria-checked') === 'true').map(x => x.textContent.trim()),
                       lbl: [...document.querySelectorAll('#pb-insp .sbx-row-lbl')].map(x => x.textContent.trim()) }; }""")
            check(seg["labels"] == ["Prototype", "Canvas"] and seg["on"] == ["Prototype"], f"a View segment reads Prototype | Canvas, Prototype on ({seg['labels']}, {seg['on']})")
            check(seg["lbl"].index("View") < seg["lbl"].index("Device"), f"…and sits above Device ({seg['lbl']})")
            t.page.click('#pb-insp [data-sbx-v="canvas"]')
            t.ready()
            check(t.ev("state.protoView") == "canvas" and count(t, "#proto-frame") == 0, "Canvas replaces the single view")
            check(t.ev("document.querySelector('#pb-insp [data-sbx-v=\"canvas\"]').getAttribute('aria-checked')") == "true", "…and the segment follows")
            t.page.click('#pb-insp [data-sbx-v="single"]')
            t.page.wait_for_selector("#proto-frame-wrap")
            check(count(t, ".cv-stage") == 0 and t.ev("state.protoView") == "single", "Prototype brings the single view back")
            check(not t.errors, f"no console errors ({t.errors[:2]})")
            t.close()

            # ── 2 · the deep link ───────────────────────────────────────────────────────────────────
            print("2 · ?view=canvas&flow=<id>")
            t = Tab(b, U + "?view=canvas&flow=settings").ready(0)
            t.settle(300)
            off = lane_offset(t, "settings")
            check(abs(off[0]) <= 8 and abs(off[1]) <= 8, f"the board opens with that lane's box centred in the window (off by {off[0]}, {off[1]}; lane {off[4]}×{off[5]} in {off[6]}×{off[7]})")
            check(lane_offset(t, "signup")[3] < 0, "…not on the first lane")
            t.close()
            t = Tab(b, U + "?view=canvas&flow=signup").ready(0)
            t.settle(300)
            off = lane_offset(t, "signup")
            # a lane wider than the window at the readable floor (35%) cannot be centred sideways: it is held by its left edge, so its Start shows
            check(abs(off[1]) <= 8 and 0 <= off[2] <= 80 and off[4] * 1 > off[6] * 0.9,
                  f"a lane wider than the window is centred up-and-down and held by its left edge (off by {off[0]}, {off[1]}; left {off[2]})")
            check(t.ev("() => { const s = document.querySelector('.cv-node--start[data-cv-lane=\"signup\"]').getBoundingClientRect(); return s.left > 0 && s.right < innerWidth; }"), "…so its Start is on screen")
            t.close()
            t = Tab(b, U + "?view=canvas&flow=nope").ready(1)
            check(t.ev("pbCvStats().lanes") == 2 and not t.errors, "an unknown flow id is ignored (the board still opens)")
            t.close()
            t = Tab(b, U + "?flow=settings")
            t.page.wait_for_selector("#proto-frame-wrap")
            check(count(t, ".cv-stage") == 0, "?flow= alone does not turn the canvas on")
            t.close()

            # ── 3 · lanes ───────────────────────────────────────────────────────────────────────────
            print("3 · lanes")
            t = Tab(b, U + "?view=canvas").ready()
            lanes = t.ev("[...document.querySelectorAll('.cv-lane')].map(l => [l.getAttribute('data-cv-lane'), l.querySelector('.cv-lane-t').textContent, l.getBoundingClientRect().top])")
            check([x[0] for x in lanes] == [f["id"] for f in FLOWS] and [x[1] for x in lanes] == [f["name"] for f in FLOWS],
                  f"one titled lane per flow, in flow.flows[] order ({[x[1] for x in lanes]})")
            check(lanes[0][2] < lanes[1][2], "…stacked top to bottom")
            gap = t.ev("""() => { const a = pbCvStats(); const s = document.getElementById('cv-stage'); const L = [...document.querySelectorAll('.cv-lane')].map(e => [parseFloat(e.style.top), parseFloat(e.style.height)]);
              return L[1][0] - (L[0][0] + L[0][1]); }""")
            check(gap == 120, f"lanes are 120px apart (gap {gap})")
            check(count(t, '.cv-lane[data-cv-lane="unassigned"]') == 0, "every screen has a home, so no Unassigned lane")
            check(t.ev("pbCvStats().nodes") == 3, "every screen of the registry is a node")
            t.close()
            t = Tab(b, "file://" + partial + "?view=canvas").ready()
            ids = t.ev("[...document.querySelectorAll('.cv-lane')].map(l => l.getAttribute('data-cv-lane'))")
            un = t.ev("[...document.querySelectorAll('.cv-node--screen[data-cv-lane=\"unassigned\"]')].map(n => n.getAttribute('data-cv-screen'))")
            check(ids == ["signup", "unassigned"], f"a screen in no flow adds an Unassigned lane, last ({ids})")
            check(sorted(un) == ["account"], f"…holding exactly that screen ({un})")
            check("in no flow" in t.ev("document.querySelector('.cv-lane[data-cv-lane=\"unassigned\"] .cv-lane-m').textContent")
                  and count(t, ".cv-lane-hint") == 0, "…and, with flows declared, no /pb:plan hint")
            t.close()

            # ── 4 · the nodes ───────────────────────────────────────────────────────────────────────
            print("4 · Start · End · decision · exit")
            t = Tab(b, U + "?view=canvas&role=admin").ready()
            n_start = count(t, ".cv-node--start")
            n_end = count(t, ".cv-node--end")
            n_dec = count(t, ".cv-node--decision")
            n_exit = count(t, ".cv-exit")
            want_ends = sum(len(f["ends"]) for f in FLOWS)
            check(n_start == len(FLOWS), f"a Start pill per flow ({n_start})")
            end_labels = t.ev("[...document.querySelectorAll('.cv-node--end .cv-pill-t')].map(e => e.textContent)")
            check(n_end == want_ends and sorted(end_labels) == sorted(e["label"] for f in FLOWS for e in f["ends"]),
                  f"every End, labelled ({n_end} == {want_ends}: {end_labels})")
            check(n_dec == 1 and t.ev("document.querySelector('.cv-node--decision').getAttribute('title')") == "Valid?", "the decision is a diamond carrying its label")
            exits = t.ev("[...document.querySelectorAll('.cv-exit')].map(e => [e.textContent.trim(), e.getAttribute('data-cv-exit')])")
            check(n_exit == 2, f"an exit box per exits[] entry ({exits})")
            check(["→ Settings", "flow:settings"] in exits, "an exit to a flow reads → <Flow name>")
            check(["→ Dashboard (in Sign up)", "screen:dashboard"] in exits, "an exit to another flow's screen reads → <Screen> (in <Flow>)")
            st = t.ev("""() => { const css = n => getComputedStyle(document.querySelector(n)); return { exit: css('.cv-exit').borderTopStyle, dec: css('.cv-decision').clipPath }; }""")
            check(st["exit"] == "dashed" and "polygon" in st["dec"], f"an exit box is dashed and a decision a diamond ({st})")
            # an End sits in a row below the node it leaves; Start sits before the entry screen
            pos = t.ev("""() => { const r = s => document.querySelector(s).getBoundingClientRect();
              return { endBelow: r('.cv-node--end[data-cv-end="done"]').top >= r('.cv-node--screen[data-cv-screen="dashboard"] .cv-box').bottom - 1,
                       startLeft: r('.cv-node--start[data-cv-lane="signup"]').right <= r('.cv-node--screen[data-cv-screen="login"]').left,
                       order: r('.cv-node--screen[data-cv-screen="login"]').left < r('.cv-node--decision').left && r('.cv-node--decision').left < r('.cv-node--screen[data-cv-screen="dashboard"]').left }; }""")
            check(pos["endBelow"] and pos["startLeft"] and pos["order"], f"Start → entry → decision → next screen, left to right; the End below its screen ({pos})")
            t.close()

            # ── 5 · arrows ──────────────────────────────────────────────────────────────────────────
            print("5 · arrows")
            t = Tab(b, U + "?view=canvas&role=admin").ready()
            home = {}
            for f in FLOWS:
                for s in f["screens"]:
                    home.setdefault(s, f["id"])
            nav = t.ev("window.PB_LOGIC.nav.edges")
            nav_in = [e for e in nav if home.get(e[0]) and home.get(e[0]) == home.get(e[1])]
            flow_edges = 0
            for f in FLOWS:
                flow_edges += 1 + len(f.get("ends", [])) + len(f.get("exits", []))
                for d in f.get("decisions", []):
                    flow_edges += 1 + len(d["branches"])
            total = count(t, ".cv-edge")
            check(count(t, ".cv-edge--nav") == len(nav_in),
                  f"screen→screen arrows are PB_LOGIC.nav inside a lane ({count(t, '.cv-edge--nav')} drawn, {len(nav_in)} of {len(nav)} nav edges are inside a flow: {nav_in})")
            check(total >= len(nav_in) + flow_edges, f"arrows ≥ nav edges in flows + flows[] edges ({total} ≥ {len(nav_in)} + {flow_edges})")
            check(len(nav) > len(nav_in), "(a link that leaves its lane is a jump, not a line: it has no arrow)")
            check(count(t, "svg.cv-edges") == 1 and t.ev("""() => { const s = document.querySelector('svg.cv-edges'), n = document.querySelector('.cv-node');
              return !!(s.compareDocumentPosition(n) & Node.DOCUMENT_POSITION_FOLLOWING); }"""), "all arrows are one SVG layer, under the nodes")
            orth = t.ev("""() => [...document.querySelectorAll('.cv-edge')].every(p => !/[CSAT]/.test(p.getAttribute('d').replace(/[QLMZ]/g, '')) )""")
            check(orth, "every path is made of straight runs (orthogonal)")
            lab = t.ev("[...document.querySelectorAll('.cv-elabel')].map(e => e.textContent)")
            check("Yes" in lab and "No" in lab and "Manage account" in lab, f"branch and exit labels ride their arrows ({lab})")
            back = t.ev("[...document.querySelectorAll('.cv-edge--back')].length")
            check(back >= 1, f"a link that goes back is drawn dashed, above the row ({back})")
            ov = t.ev("""() => { const frames = [...document.querySelectorAll('.cv-node--screen .cv-box')].map(e => e.getBoundingClientRect());
              // sample every path; no sample may lie inside a frame (a route never crosses a screen)
              let bad = 0;
              document.querySelectorAll('.cv-edge').forEach(p => { const L = p.getTotalLength(); for (let i = 1; i < 60; i++) { const q = p.getPointAtLength(L * i / 60), m = p.getScreenCTM();
                const x = q.x * m.a + m.e, y = q.y * m.d + m.f; if (frames.some(r => x > r.left + 2 && x < r.right - 2 && y > r.top + 2 && y < r.bottom - 2)) bad++; } });
              return bad; }""")
            check(ov == 0, f"no arrow runs across a frame ({ov} samples inside one)")
            t.close()

            # ── 6 · live frames ─────────────────────────────────────────────────────────────────────
            print("6 · live frames")
            t = Tab(b, U + "?view=canvas&role=admin").ready()
            t.show("login", 0.5)
            fr = t.ev("""() => { const f = document.querySelector('.cv-node--screen[data-cv-screen="login"] .proto-frame'); return { w: f.offsetWidth, h: f.offsetHeight, tab: !!f.querySelector('.proto-tabbar'),
              cls: f.className, scr: f.querySelector('.proto-screen').classList.contains('pb-product'), scheme: getComputedStyle(f).colorScheme, text: f.textContent.includes('Sign in') }; }""")
            check(fr["w"] == 1280 and fr["h"] == 832, f"a frame is the Sandbox's device size ({fr['w']}×{fr['h']} laptop)")
            check(fr["tab"] and "proto-shell--browser" in fr["cls"] and fr["text"], "…with the Sandbox's chrome and the screen's own content")
            check(fr["scr"] and fr["scheme"] == "light", f"…on the product's light island ({fr['scheme']})")
            t.close()
            for q, want in (("&shell=none", 0), ("&shell=app", 0)):
                t = Tab(b, U + "?view=canvas&role=admin" + q).ready()
                t.show("login")
                kind = "none" if "none" in q else "app"
                has = t.ev("""(k) => ({ tab: !!document.querySelector('.cv-frame .proto-tabbar'), app: !!document.querySelector('.cv-frame .proto-appbar') })""", kind)
                check((not has["tab"]) and (has["app"] == (kind == "app")), f"chrome follows the Sandbox: {kind} ({has})")
                t.close()
            t = Tab(b, U + "?view=canvas&role=admin&device=mobile").ready()
            t.show("login")
            fr = t.ev("""() => { const f = document.querySelector('.cv-frame'); return { w: f.offsetWidth, cls: f.className, bar: !!f.querySelector('.proto-statusbar'), bez: getComputedStyle(f).borderTopWidth }; }""")
            check(fr["w"] == 429 and "proto-frame--mobile" in fr["cls"] and fr["bar"] and fr["bez"] == "12px", f"phone and tablet keep their bezels ({fr})")
            t.close()
            t = Tab(b, U + "?view=canvas").ready()
            den = t.ev("""() => { const n = document.querySelector('.cv-node--screen[data-cv-screen="account"]'); return { cls: n.className, note: n.querySelector('.cv-ph-note').textContent }; }""")
            check("cv-node--denied" in den["cls"] and "Member" in den["note"], f"the role applies to every frame: a screen the role cannot see says so ({den['note']})")
            t.page.keyboard.press("s")
            t.page.wait_for_selector("#pb-insp")
            t.page.select_option("#sbx-role", "admin")
            t.settle(300)
            t.show("account", 0.5)
            check(count(t, '.cv-node--screen[data-cv-screen="account"] .proto-screen') == 1, "…and a role that may see it gets its frame")
            t.ev("() => setProtoRole('member')")
            t.settle(300)
            hid = t.ev("""() => { const b = document.querySelector('.cv-node--screen[data-cv-screen="dashboard"] [data-roles="admin"]'); return b ? getComputedStyle(b).display : 'absent'; }""")
            t.show("dashboard", 0.5)
            hid = t.ev("""() => { const b = document.querySelector('.cv-node--screen[data-cv-screen="dashboard"] [data-roles="admin"]'); return b ? getComputedStyle(b).display : 'absent'; }""")
            check(hid == "none", f"element-level gating (data-roles) applies inside a canvas frame ({hid})")
            t.close()
            t = Tab(b, U + "?view=canvas&role=admin").ready()
            t.ev("() => pbCvPan('login', { instant: true, minScale: 0.5 })")
            t.page.wait_for_function("() => pbCvStats().live >= 1")
            t.ev("() => { const c = document.getElementById('cv-viewport'); }")
            t.page.keyboard.press("f")
            t.page.wait_for_function("() => pbCvStats().view.scale < 0.35", timeout=5000)
            t.page.wait_for_function("() => pbCvStats().live === 0", timeout=5000)
            ph = t.ev("[...document.querySelectorAll('.cv-node--screen .cv-ph-n')].map(e => e.textContent)")
            check(sorted(ph) == ["Create Account", "Dashboard", "Login"], f"below 35% every frame is a placeholder that names its screen ({ph})")
            check(count(t, ".cv-frame") == 0, "…and holds no live content")
            t.page.keyboard.press("0")
            t.page.wait_for_function("() => pbCvStats().live >= 1", timeout=5000)
            check(abs(t.ev("pbCvStats().view.scale") - 1) < 0.01, "0 returns to 100% and the frames come back")
            t.close()

            # ── 7 · a link in the same flow ─────────────────────────────────────────────────────────
            print("7 · a link to a screen in the same flow")
            t = Tab(b, U + "?view=canvas&role=admin").ready()
            t.show("login", 0.5)
            t.ev("() => { document.getElementById('cv-stage').setAttribute('data-keep', '1'); }")
            before = t.off_center("login")
            t.page.click('.cv-node--screen[data-cv-screen="login"] #skip')
            t.page.wait_for_function("() => document.querySelector('.cv-node--screen[data-cv-screen=\"dashboard\"]').classList.contains('is-pulse')", timeout=3000)
            check(True, "the target frame pulses")
            t.settle(900)
            off = t.off_center("dashboard")
            check(abs(off[0]) < 40 and abs(off[1]) < 40, f"…and the board panned to it (off centre by {off}, was {t.off_center('login')} for the source)")
            check(t.ev("document.getElementById('cv-stage').getAttribute('data-keep')") == "1", "the board was not re-rendered")
            check(t.ev("document.getElementById('cv-back').hidden") is True, "a same-lane link offers no Back chip")
            check(t.ev("state.protoScreenId") == "dashboard", "…and the screen you are on is the target")
            t.close()

            # ── 8 · exits and links to another flow ─────────────────────────────────────────────────
            print("8 · exit box · a link to another flow · Back")
            t = Tab(b, U + "?view=canvas&role=admin").ready()
            t.show("dashboard", 0.5)
            prior = t.ev("pbCvStats().view")
            t.page.click('.cv-exit[data-cv-exit="flow:settings"]')
            t.page.wait_for_function("() => !document.getElementById('cv-back').hidden", timeout=3000)
            check(True, "an exit box click shows a Back chip")
            t.page.wait_for_selector('.cv-lane[data-cv-lane="settings"].is-hl', timeout=3000)
            t.settle(700)
            off = t.off_center("account")
            check(abs(off[0]) < 40 and abs(off[1]) < 40, f"…pans to the flow it names (entry frame off centre by {off})")
            check(t.ev("document.querySelector('.cv-node--screen[data-cv-screen=\"account\"]').classList.contains('is-hl')"), "…and highlights where it landed")
            t.settle(1700)
            check(not t.ev("document.querySelector('.cv-lane[data-cv-lane=\"settings\"]').classList.contains('is-hl')"), "…for about two seconds")
            t.page.click("#cv-back")
            t.settle(700)
            now = t.ev("pbCvStats().view")
            check(abs(now["tx"] - prior["tx"]) < 1 and abs(now["ty"] - prior["ty"]) < 1 and abs(now["scale"] - prior["scale"]) < 0.001 and t.ev("document.getElementById('cv-back').hidden"),
                  f"Back returns to the prior view and goes ({prior['tx']:.0f},{prior['ty']:.0f}) → ({now['tx']:.0f},{now['ty']:.0f})")
            t.show("account", 0.5)
            t.page.click('.cv-exit[data-cv-exit="screen:dashboard"]')
            t.page.wait_for_selector('.cv-node--screen[data-cv-screen="dashboard"].is-hl', timeout=3000)
            check(not t.ev("document.getElementById('cv-back').hidden"), "an exit to another flow's screen lands on that screen, highlighted, with Back")
            t.close()
            t = Tab(b, U + "?view=canvas&role=admin").ready()
            t.show("dashboard", 0.5)
            prior = t.ev("pbCvStats().view")
            t.page.click('.cv-node--screen[data-cv-screen="dashboard"] [data-roles="admin"]')   # data-nav="account": another flow's screen
            t.page.wait_for_function("() => !document.getElementById('cv-back').hidden", timeout=3000)
            t.page.wait_for_selector('.cv-node--screen[data-cv-screen="account"].is-hl', timeout=3000)
            check(True, "a link inside a frame that leaves its flow is a jump too: highlight and Back")
            t.page.click("#cv-back")
            t.settle(700)
            now = t.ev("pbCvStats().view")
            check(abs(now["tx"] - prior["tx"]) < 1 and abs(now["ty"] - prior["ty"]) < 1, "…and Back returns")
            t.close()

            # ── 9 · Pick ────────────────────────────────────────────────────────────────────────────
            print("9 · Pick inside a canvas frame")
            t = Tab(b, U + "?view=canvas&role=admin").ready()
            t.show("dashboard", 0.6)
            t.page.keyboard.press("i")
            t.page.wait_for_selector("body.pb-picking")
            t.page.hover('.cv-node--screen[data-cv-screen="dashboard"] h1, .cv-node--screen[data-cv-screen="dashboard"] [data-cmp="heading"]')
            t.page.wait_for_selector("#pb-inspect-label", state="visible", timeout=3000)
            label = t.ev("document.getElementById('pb-inspect-label').textContent")
            check(label.strip() != "" and "Login" not in label, f"hovering names the element ({label.strip()[:60]!r})")
            screen_before = t.ev("state.protoScreenId")
            t.page.click('.cv-node--screen[data-cv-screen="dashboard"] [data-roles="admin"]')   # a link: picking must not follow it
            t.settle(500)
            check(t.ev("state.protoScreenId") == screen_before and t.ev("document.getElementById('cv-back').hidden"), "a click picks; it does not operate the frame")
            try:
                clip = t.ev("() => navigator.clipboard.readText()")
            except Exception:  # noqa: BLE001
                clip = t.ev("document.getElementById('pb-inspect-label').textContent")
            check("Dashboard" in clip and "Login" not in clip, f"what was copied names the frame's own screen ({clip[:70]!r})")
            t.page.keyboard.press("i")
            check(not t.ev("document.body.classList.contains('pb-picking')"), "I again ends Pick")
            t.page.keyboard.press("m")
            t.page.wait_for_selector("body.pb-spacing")
            t.page.hover('.cv-node--screen[data-cv-screen="dashboard"] .proto-screen > div > div, .cv-node--screen[data-cv-screen="dashboard"] [data-cmp="heading"]')
            t.settle(200)
            check(count(t, "#pb-sp-layer > div") > 0, "Spacing measures inside a frame (the zoom is read off, so a chip reads CSS px)")
            t.page.keyboard.press("m")
            t.close()

            # ── 10 · duplicate ids ──────────────────────────────────────────────────────────────────
            print("10 · duplicate ids across frames")
            t = Tab(b, U + "?view=canvas&role=admin").ready()
            t.ev("() => pbCvShowLane('signup', false)")
            t.page.wait_for_selector('.cv-node--screen[data-cv-screen="login"][data-live]')
            t.page.wait_for_selector('.cv-node--screen[data-cv-screen="dashboard"][data-live]')
            ids = t.ev("() => [...document.querySelectorAll('#dupe-panel, [id^=\"dupe-panel\"]')].map(e => e.id)")
            check(len(ids) == 2 and len(set(ids)) == 2, f"two frames, one id: the second wears a suffix, so the document has none twice ({ids})")
            t.page.click('.cv-node--screen[data-cv-screen="dashboard"] #dupe-btn, .cv-node--screen[data-cv-screen="dashboard"] [id^="dupe-btn"]')
            t.settle(200)
            txt = t.ev("""() => Object.fromEntries(['login', 'dashboard'].map(s => [s, document.querySelector('.cv-node--screen[data-cv-screen="' + s + '"] [id^="dupe-panel"]').textContent]))""")
            check(txt == {"login": "idle", "dashboard": "clicked in dashboard"}, f"a handler that looks its panel up by id finds the clicked frame's ({txt})")
            t.page.click('.cv-node--screen[data-cv-screen="login"] #dupe-btn, .cv-node--screen[data-cv-screen="login"] [id^="dupe-btn"]')
            t.settle(200)
            txt = t.ev("""() => Object.fromEntries(['login', 'dashboard'].map(s => [s, document.querySelector('.cv-node--screen[data-cv-screen="' + s + '"] [id^="dupe-panel"]').textContent]))""")
            check(txt == {"login": "clicked in login", "dashboard": "clicked in dashboard"}, f"…and the other frame, once it is the one in use ({txt})")
            t.close()

            # ── 11 · structure tree · Compare ───────────────────────────────────────────────────────
            print("11 · the structure tree · Compare")
            t = Tab(b, U + "?view=canvas&role=admin").ready()
            t.ev("() => toggleProtoStructPanel()")
            t.page.wait_for_selector("#proto-struct-panel.is-open")
            rows = t.ev("""() => [...document.querySelectorAll('#proto-struct-panel .pb-tree-page')].map(r => [r.classList.contains('cv-tree-lane') ? 'flow' : 'screen', r.querySelector('span').textContent])""")
            check(rows == [["flow", "Sign up"], ["screen", "Login"], ["screen", "Dashboard"], ["flow", "Settings"], ["screen", "Create Account"]],
                  f"it lists flows → their screens ({rows})")
            t.page.click('#proto-struct-panel [data-cv-tree-screen="account"]')
            t.settle(900)
            off = t.off_center("account")
            check(abs(off[0]) < 40 and abs(off[1]) < 40, f"clicking a screen pans to it ({off})")
            check(t.ev("document.querySelector('[data-cv-tree-screen=\"account\"]').classList.contains('is-active')"), "…and marks it")
            t.page.click('#proto-struct-panel [data-cv-tree-lane="signup"]')
            t.settle(900)
            off = lane_offset(t, "signup")
            check(abs(off[1]) <= 8 and 0 <= off[2] <= 80, f"…and a flow pans to its lane, centred (off by {off[0]}, {off[1]}; left {off[2]})")
            t.page.click('#proto-struct-panel [data-cv-tree-lane="settings"]')
            t.settle(900)
            off = lane_offset(t, "settings")
            check(abs(off[0]) <= 8 and abs(off[1]) <= 8, f"…a lane that fits is centred both ways (off by {off[0]}, {off[1]})")
            t.page.keyboard.press("s")
            t.page.wait_for_selector("#pb-insp")
            cmp_ = t.ev("() => { const b = document.querySelector('#pb-insp [data-sbx-f=\"compare\"]'); return { off: b.disabled, why: b.title }; }")
            check(cmp_["off"] and "Canvas" in cmp_["why"], f"Compare is disabled, and its tooltip says why ({cmp_['why'][:60]!r}…)")
            t.close()

            # ── 12 · keys · switching back ──────────────────────────────────────────────────────────
            print("12 · V · F · 0 · switching back")
            t = Tab(b, U + "?role=admin")
            t.page.wait_for_selector("#proto-frame-wrap")
            t.page.keyboard.press("v")
            t.ready()
            check(t.ev("state.protoView") == "canvas", "V turns the Canvas on from the Prototype")
            t.show("dashboard", 0.6)
            t.page.click('.cv-node--screen[data-cv-screen="dashboard"] h1, .cv-node--screen[data-cv-screen="dashboard"] [data-cmp="heading"]')
            t.page.keyboard.press("v")
            t.page.wait_for_selector("#proto-frame-wrap")
            check(t.ev("state.protoView") == "single" and "Welcome back" in t.ev("document.getElementById('proto-frame').textContent"),
                  "V again goes back, and opens the screen last clicked on the board")
            t.page.keyboard.press("v")
            t.ready()
            fit_before = t.ev("pbCvStats().view.scale")
            t.page.keyboard.press("f")
            t.settle(500)
            s_fit = t.ev("pbCvStats().view.scale")
            vw = t.ev("[document.getElementById('cv-viewport').clientWidth, document.getElementById('cv-viewport').clientHeight]")
            W, H = t.ev("[pbCvStats().W, pbCvStats().H]")
            check(abs(s_fit - min((vw[0] - 64) / W, (vw[1] - 64) / H)) < 0.01, f"F fits the whole board ({s_fit:.3f})")
            t.page.keyboard.press("0")
            t.settle(600)
            check(abs(t.ev("pbCvStats().view.scale") - 1) < 0.01, "0 is 100%")
            check(t.ev("document.getElementById('cv-zoom-readout').textContent") == "100%", "the readout says so")
            cap = t.ev("""() => { const n = document.querySelector('.cv-node--screen[data-cv-screen="dashboard"]'), v = document.getElementById('cv-viewport').getBoundingClientRect();
              const f = n.querySelector('.cv-box').getBoundingClientRect(), c = n.querySelector('.cv-cap').getBoundingClientRect();
              return { dx: Math.round(f.left + f.width / 2 - (v.left + v.width / 2)), capTop: Math.round(c.top - v.top), capBottom: Math.round(c.bottom - v.top) }; }""")
            check(abs(cap["dx"]) <= 8 and cap["capTop"] >= 0, f"…centred on the frame last clicked (Dashboard: {cap['dx']}px off sideways), its caption below the top edge ({cap['capTop']}px)")
            t.close()
            # nothing clicked: the first frame of the lane nearest the middle of the window
            t = Tab(b, U + "?view=canvas&role=admin").ready()
            t.ev("() => { const S = PB_CV.S, P = S.lanes.settings; S.ctl.centerOn(P.x + P.w / 2, P.y + P.h / 2, 0.45, false); }")
            t.settle(300)
            t.page.keyboard.press("0")
            t.settle(600)
            check(abs(t.off_center("account")[0]) <= 8 and abs(t.ev("pbCvStats().view.scale") - 1) < 0.01,
                  f"with nothing clicked, 0 lands on the first frame of the lane nearest the middle (Settings → Create Account, off by {t.off_center('account')})")
            t.ev("() => { const S = PB_CV.S, P = S.lanes.signup; S.ctl.centerOn(P.x + P.w * 0.6, P.y + P.h / 2, 0.45, false); }")
            t.settle(300)
            t.page.keyboard.press("0")
            t.settle(600)
            check(abs(t.off_center("login")[0]) <= 8, f"…and from the other lane, Sign up → Login (off by {t.off_center('login')})")
            t.close()
            t = Tab(b, U + "?view=canvas&role=admin").ready()
            # typing is not a shortcut
            t.show("login", 0.6)
            s0 = t.ev("pbCvStats().view.scale")
            t.page.fill('.cv-node--screen[data-cv-screen="login"] input[type=text]', "")
            t.page.type('.cv-node--screen[data-cv-screen="login"] input[type=text]', "vf0")
            check(t.ev("state.protoView") == "canvas" and abs(t.ev("pbCvStats().view.scale") - s0) < 0.01
                  and t.ev("document.querySelector('.cv-node--screen[data-cv-screen=\"login\"] input[type=text]').value") == "vf0",
                  "V, F and 0 typed into a field are text, not keys")
            t.close()

            # ── 13 · no flows ───────────────────────────────────────────────────────────────────────
            print("13 · no flows")
            for label, html in (("flow.flows absent", none_html), ("flow.flows empty", empty_html)):
                t = Tab(b, "file://" + html + "?view=canvas").ready()
                lanes = t.ev("[...document.querySelectorAll('.cv-lane')].map(l => l.getAttribute('data-cv-lane'))")
                hint = t.ev("(document.querySelector('.cv-lane-hint') || {}).textContent || ''")
                check(lanes == ["unassigned"] and t.ev("pbCvStats().nodes") == 3, f"{label}: every screen is in one Unassigned lane ({lanes})")
                check("/pb:plan --flow" in hint and count(t, ".cv-node--start") == 0 and count(t, ".cv-node--end") == 0, f"…with one line naming /pb:plan --flow, and no Start or End ({hint.strip()[:70]!r})")
                check(not t.errors, f"…and no console errors ({t.errors[:2]})")
                t.close()

            # ── 14 · edges leave room ───────────────────────────────────────────────────────────────
            print("14 · every edge has its own line; no label sits on another line or an arrowhead")
            t = Tab(b, U + "?view=canvas&role=admin").ready()
            check_geometry(t.page, "the Sign up / Settings board")
            check(not t.errors, f"no console errors ({t.errors[:2]})")
            t.close()
            fx_dir = os.path.join(ROOT, "fixtures", "flows")
            fx_html = os.path.join(tmp, "fx.html")
            if os.path.exists(os.path.join(fx_dir, "registry.json")):
                render.render_file(os.path.join(fx_dir, "registry.json"), PROTO, fx_html)
                t = Tab(b, "file://" + fx_html + "?view=canvas&role=admin").ready()
                g = check_geometry(t.page, "fixtures/flows")
                # the repro: 100%, the strips below Login and Dashboard
                for name, dx in (("login", 200), ("dashboard", -200)):
                    t.ev("([n, dx]) => { const S = PB_CV.S, x = S.nodes[n]; S.ctl.centerOn(x.cx + dx, x.rowBottom + 40, 1, false); }", [name, dx])
                    t.settle(300)
                    strip = t.ev("""(n) => { const v = document.getElementById('cv-viewport').getBoundingClientRect(), box = document.querySelector('.cv-node--screen[data-cv-screen="' + n + '"] .cv-box').getBoundingClientRect();
                      const lab = [...document.querySelectorAll('.cv-elabel')].map(l => l.getBoundingClientRect()).filter(r => r.bottom > box.bottom && r.top < box.bottom + 400);
                      const pills = [...document.querySelectorAll('.cv-node--end, .cv-node--exit')].map(e => e.getBoundingClientRect()).filter(r => r.top > box.bottom && r.top < box.bottom + 400);
                      return { labels: lab.length, pills: pills.length, inside: lab.every(r => r.left >= v.left && r.right <= v.right) }; }""", name)
                    check(strip["pills"] >= 2 and strip["labels"] >= 1, f"at 100% the strip below {name.title()} shows its End and exit boxes with their labels ({strip})")
                t.close()
            t = Tab(b, "file://" + none_html + "?view=canvas&role=admin").ready()
            check_geometry(t.page, "the Unassigned lane (no flows)")
            t.close()

            # ── 15 · a link to a screen the role cannot see ─────────────────────────────────────────
            print("15 · a link to a screen the role cannot see does what the single view does")
            # wireProtoNav refuses a data-nav to a screen the role may not see — without a word, and without moving.
            # The canvas inherits that handler, so it matches: nothing moves, no toast, no jump, no error.
            t = Tab(b, U)    # role: member (the default); Create Account is admin-only
            t.page.wait_for_selector("#proto-frame-wrap")
            t.page.click('#proto-frame [data-nav="account"]')
            t.settle(400)
            single = t.ev("() => ({ screen: state.protoScreenId, toast: !!document.querySelector('#pb-ui-toast.is-on'), pb: !!document.querySelector('#proto-toast-wrap .proto-toast') })")
            check(single == {"screen": "login", "toast": False, "pb": False}, f"single view: the link does nothing and says nothing ({single})")
            t.close()
            t = Tab(b, U + "?view=canvas").ready()
            t.show("login", 0.5)
            v0 = t.ev("pbCvStats().view")
            t.page.click('.cv-node--screen[data-cv-screen="login"] [data-nav="account"]')
            t.settle(500)
            canvas = t.ev("() => ({ screen: state.protoScreenId, toast: !!document.querySelector('#pb-ui-toast.is-on'), pb: !!document.querySelector('#proto-toast-wrap .proto-toast'), back: document.getElementById('cv-back').hidden })")
            v1 = t.ev("pbCvStats().view")
            check(canvas == {"screen": "login", "toast": False, "pb": False, "back": True} and abs(v0["tx"] - v1["tx"]) < 1 and abs(v0["ty"] - v1["ty"]) < 1 and not t.errors,
                  f"canvas: the same — the board stays where it is, no Back chip, no error ({canvas})")
            t.close()

            # ── 16 · captions and rings ─────────────────────────────────────────────────────────────
            print("16 · a caption is never covered by a ring, and never cut off at the top")
            t = Tab(b, U + "?view=canvas&role=admin").ready()
            ring = t.ev("""() => { const n = document.querySelector('.cv-node--screen[data-cv-screen="login"]'), box = n.querySelector('.cv-box'), cap = n.querySelector('.cv-cap');
              const a = getComputedStyle(n, '::after'), b = getComputedStyle(box, '::after');
              const nr = n.getBoundingClientRect(), cr = cap.getBoundingClientRect();
              return { onNode: a.content !== 'none' && a.top === '-8px' && a.left === '-8px', onBox: b.content !== 'none' && b.content !== 'normal', capInside: cr.top >= nr.top - 0.5 && cr.bottom <= nr.bottom }; }""")
            check(ring["onNode"] and not ring["onBox"] and ring["capInside"], f"the ring is drawn round the whole node (caption included), not over the frame's top edge ({ring})")
            t.show("dashboard", 0.6)
            t.ev("() => pbCvPan('dashboard', { scale: 1, instant: true })")
            t.settle(300)
            cap = t.ev("""() => { const v = document.getElementById('cv-viewport').getBoundingClientRect(), c = document.querySelector('.cv-node--screen[data-cv-screen="dashboard"] .cv-cap').getBoundingClientRect();
              return [Math.round(c.top - v.top), Math.round(v.bottom - c.bottom)]; }""")
            check(cap[0] >= 0 and cap[1] >= 0, f"at 100% a screen taller than the window is held by its top, caption visible ({cap[0]}px below the top edge)")
            for sid in ("login", "dashboard", "account"):
                t.ev("(id) => pbCvPan(id, { scale: 1, instant: true })", sid)
                t.settle(120)
                c = t.ev("""(id) => { const v = document.getElementById('cv-viewport').getBoundingClientRect(), c = document.querySelector('.cv-node--screen[data-cv-screen="' + id + '"] .cv-cap').getBoundingClientRect(); return c.top - v.top; }""", sid)
                check(c >= 0, f"…{sid} too ({c:.0f}px)")
            t.close()

            # ── 17 · the first view ─────────────────────────────────────────────────────────────────
            print("17 · the board opens readable, with something live; F still fits everything")
            t = Tab(b, U + "?view=canvas&role=admin").ready()
            t.settle(400)
            st = t.ev("pbCvStats()")
            fit = t.ev("() => Math.min((document.getElementById('cv-viewport').clientWidth - 64) / pbCvStats().W, (document.getElementById('cv-viewport').clientHeight - 64) / pbCvStats().H)")
            check(fit < 0.35, f"(the whole board fits only at {fit * 100:.0f}% — below the 35% where frames stop being live)")
            check(abs(st["view"]["scale"] - max(fit, 0.35)) < 0.005 and st["live"] >= 1, f"it opens at max(fit, 35%) = {st['view']['scale'] * 100:.0f}%, with {st['live']} live frame(s)")
            start = t.ev("() => { const s = document.querySelector('.cv-node--start').getBoundingClientRect(), v = document.getElementById('cv-viewport').getBoundingClientRect(); return [Math.round(s.left - v.left), Math.round(s.top - v.top), s.right <= v.right, s.bottom <= v.bottom]; }")
            check(start[0] >= 0 and start[1] >= 0 and start[2] and start[3], f"…held on the first lane's Start, which is on screen ({start})")
            t.page.keyboard.press("f")
            t.settle(500)
            check(t.ev("pbCvStats().view.scale") < 0.35 and t.ev("pbCvStats().live") == 0, "F still fits the whole board")
            t.close()
            # a board that is readable whole opens whole
            tiny = [{"id": "solo", "name": "Solo", "entry": "login", "screens": ["login", "dashboard", "account"], "ends": [{"id": "x", "label": "Done", "from": "account"}]}]
            small, _ = fixture(tmp, "small", tiny)
            t = Tab(b, "file://" + small + "?view=canvas&device=mobile", w=1800, h=1100).ready()
            t.settle(400)
            fit = t.ev("() => Math.min((document.getElementById('cv-viewport').clientWidth - 64) / pbCvStats().W, (document.getElementById('cv-viewport').clientHeight - 64) / pbCvStats().H)")
            check(fit >= 0.35 and abs(t.ev("pbCvStats().view.scale") - fit) < 0.01, f"…a board that is readable whole opens whole ({fit * 100:.0f}%)")
            t.close()

            # ── 18 · what survives ──────────────────────────────────────────────────────────────────
            print("18 · the view survives a repaint, a tab and a narrow window")
            t = Tab(b, U + "?view=canvas&role=admin").ready()
            t.show("dashboard", 0.7)
            t.page.mouse.move(700, 500)
            t.page.mouse.wheel(0, 0)
            v0 = t.ev("pbCvStats().view")
            t.page.keyboard.press("s")
            t.page.wait_for_selector("#pb-insp")
            t.page.click('#pb-insp .proto-shell-btn:has-text("None")')
            t.settle(500)
            v1 = t.ev("pbCvStats().view")
            check(abs(v0["tx"] - v1["tx"]) < 1 and abs(v0["ty"] - v1["ty"]) < 1 and abs(v0["scale"] - v1["scale"]) < 0.001,
                  "a Sandbox change repaints the board in place: the pan and zoom you had are kept")
            check(count(t, ".cv-frame .proto-tabbar") == 0 and count(t, ".cv-frame") >= 1, "…and the frames wear the new chrome")
            t.page.click('.meta-tab[data-meta-view="summary"]')   # the board is still in PB_CV.S, off the page
            t.settle(200)
            t.ev("() => setProtoScreen('account')")   # something asks for a screen while another tab is open
            check(t.ev("state.protoScreenId") == "account" and t.ev("state.protoDirty") is True,
                  "a screen asked for while another tab is open is not lost to the stale board (the Prototype repaints when you return)")
            t.page.click('.meta-tab[data-meta-view="prototype"]')
            t.ready(0)
            check(t.ev("state.protoView") == "canvas" and count(t, ".cv-stage") == 1, "…and coming back to the Prototype tab is the Canvas again")
            t.close()
            t = Tab(b, U + "?view=canvas&role=admin", w=390, h=844).ready()
            box = t.ev("() => { const c = document.getElementById('cv-canvas').getBoundingClientRect(); return [Math.round(c.width), Math.round(c.height), document.documentElement.scrollWidth]; }")
            check(box[0] == 390 and box[1] > 600 and box[2] <= 390 and not t.errors, f"at 390 px the board fills the window and the page does not scroll sideways ({box}, {t.errors[:1]})")
            t.close()

            # ── 19 · the official fixture ───────────────────────────────────────────────────────────
            print("19 · fixtures/flows (read only): the same rules, from its own registry")
            fx_dir = os.path.join(ROOT, "fixtures", "flows")
            if os.path.exists(os.path.join(fx_dir, "registry.json")):
                fx = json.load(open(os.path.join(fx_dir, "registry.json"), encoding="utf-8"))
                flows = (fx.get("flow") or {}).get("flows") or []
                fx_html = os.path.join(tmp, "fx.html")
                render.render_file(os.path.join(fx_dir, "registry.json"), PROTO, fx_html)
                t = Tab(b, "file://" + fx_html + "?view=canvas&role=admin").ready()
                known = {s["id"] for s in fx["screens"]}
                home, lanes = {}, []
                for f in flows:
                    mine = []
                    for s in [f.get("entry")] + list(f.get("screens") or []):
                        if s in known and s not in home:
                            home[s] = f["id"]
                            mine.append(s)
                    lanes.append((f, mine))
                free = [s["id"] for s in fx["screens"] if s["id"] not in home]
                want_lanes = [f["id"] for f, m in lanes] + (["unassigned"] if free else [])
                got = t.ev("[...document.querySelectorAll('.cv-lane')].map(l => l.getAttribute('data-cv-lane'))")
                check(got == want_lanes, f"{len(flows)} flows → {len(want_lanes)} lanes, in order ({got})")
                f_edges = n_end = n_dec = n_exit = n_start = 0
                for f, mine in lanes:
                    if not mine:
                        continue
                    n_start += 1
                    f_edges += 1
                    ends = {e["id"] for e in f.get("ends", []) if e.get("from") in mine}
                    n_end += len(ends)
                    f_edges += len(ends)
                    for e in f.get("exits", []):
                        ok = e.get("from") in mine and ((e["to"].startswith("flow:") and e["to"][5:] in {x["id"] for x in flows}) or (e["to"].startswith("screen:") and e["to"][7:] in known))
                        n_exit += ok
                        f_edges += ok
                    for d in f.get("decisions", []):
                        if d.get("from") not in mine:
                            continue
                        n_dec += 1
                        f_edges += 1
                        for br in d.get("branches", []):
                            to = br["to"]
                            if to in mine or to in ends:
                                f_edges += 1
                            elif (to.startswith("flow:") and to[5:] in {x["id"] for x in flows}) or to in known:
                                n_exit += 1
                                f_edges += 1
                nav = t.ev("window.PB_LOGIC.nav.edges")
                nav_in = [e for e in nav if home.get(e[0]) and home.get(e[0]) == home.get(e[1])]
                check(count(t, ".cv-node--start") == n_start and count(t, ".cv-node--end") == n_end and count(t, ".cv-node--decision") == n_dec and count(t, ".cv-exit") == n_exit,
                      f"Start {n_start} · End {n_end} · decision {n_dec} · exit {n_exit}, as its flows[] say")
                check(count(t, ".cv-edge") >= len(nav_in) + f_edges, f"arrows {count(t, '.cv-edge')} ≥ nav edges in flows ({len(nav_in)} of the {len(nav)} PB_LOGIC.nav reports) + flows[] edges ({f_edges})")
                check(not t.errors, f"no console errors ({t.errors[:2]})")
                t.close()
            else:
                print("  - SKIPPED (fixtures/flows is not there)")

            # ── 20 · structure of the source ────────────────────────────────────────────────────────
            print("20 · one CSS section, one JS section")
            src = open(PROTO, encoding="utf-8").read()
            style_end = src.index("</style>")
            css_head = [m.start() for m in re.finditer(r"FLOW CANVAS — the Prototype tab's \"Canvas\" view", src[:style_end])]
            js_head = [m.start() for m in re.finditer(r"FLOW CANVAS — the Prototype tab's second view", src)]
            check(len(css_head) == 1 and len(js_head) == 1, "each section has one header comment")
            first_cv_css = re.search(r"\.cv-[a-z]", src[:style_end])
            check(first_cv_css and first_cv_css.start() > css_head[0], "no .cv- rule sits outside the CSS section")
            sect = src[css_head[0]:style_end]
            raw = re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", sect)
            check(not raw, f"the CSS section uses no raw colour ({raw[:3]})")
            check(re.search(r"RULES", src[js_head[0]:js_head[0] + 600]) is not None, "the JS header states the rules")
            outside = [m.start() for m in re.finditer(r"\bpbCv[A-Z]\w*", src) if not (js_head[0] <= m.start() < src.index("    /* Boot */"))]
            hooks = sorted({re.match(r"pbCv[A-Za-z]+", src[i:]).group(0) for i in outside})
            check(len(hooks) <= 10, f"the rest of the shell calls in through {len(hooks)} hooks ({', '.join(hooks)})")
            b.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if _fail:
        print(f"FAIL — {len(_fail)} check(s):")
        for m in _fail:
            print(f"  · {m}")
        return 1
    print("OK — the Canvas view holds.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
