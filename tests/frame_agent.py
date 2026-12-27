#!/usr/bin/env python3
"""
frame_agent.py — Pick and Spacing inside a real app a screen FRAMES, through the preview's frame proxy.

Boots a stand-in app (stdlib, its elements carrying React-style fibers so Pick has component names to read), a
copy of the golden whose login screen is an <iframe> of that app, and serve.py with frame-proxy.json. Asserts:

  1  the page opened at 127.0.0.1 lands on localhost, and the frame is pointed at the proxy
  2  the agent loads in the frame and its own <script> tag is gone from the DOM (React 18 hydration)
  3  the bar's Pick reaches the frame; hover names the component chain, skipping React Router's
     WithComponentProps wrapper; a click copies and does not operate the app
  4  Alt-click while picking operates the app: a router link navigates (routers ignore modified clicks)
  5  Spacing draws chips for the hovered element's padding
  6  I and Esc inside the frame keep the bar's buttons in step
  7  a 404 page in the frame still has the agent
  8  a link to the app's own address leaves the proxy: with Pick on, the frame is marked data-pb-agent="none"
     and a toast says it left the frame proxy; R brings the screen back through the proxy
  9  no page errors in the prototype

Usage:  python3 tests/frame_agent.py
Exit:   0 = all passed · 1 = a failure · 2 = Playwright/browser not available
"""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVE = os.path.join(ROOT, "pb", "tools", "serve.py")
GOLDEN = os.path.join(ROOT, "fixtures", "golden")

_failures = []


def check(cond, msg):
    print("  %s %s" % ("✓" if cond else "✗", msg))
    if not cond:
        _failures.append(msg)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# Fibers the way React keeps them: el.__reactFiber$<id>, .type a function, .return the parent fiber.
FIBERS = """<script>
function named(n){ var f = function(){}; Object.defineProperty(f, 'name', {value: n}); return f; }
function fiber(el, chain){ var f = null; chain.forEach(function(n){ f = {type: named(n), return: f}; });
  el['__reactFiber$t'] = {type: el.tagName.toLowerCase(), return: f}; }
document.addEventListener('DOMContentLoaded', function(){
  fiber(document.getElementById('go'), ['App', 'WithComponentProps2', 'Home', 'Card', 'Counter']);
  fiber(document.getElementById('nav'), ['App', 'WithComponentProps2', 'Home', 'Card']);
  document.getElementById('go').addEventListener('click', function(e){ var b = e.currentTarget; b.textContent = 'Count ' + (++window.n); });
  document.getElementById('nav').addEventListener('click', function(e){ if (e.altKey) return; e.preventDefault(); history.pushState(null, '', '/page2'); document.body.setAttribute('data-route', 'page2'); });
});
window.n = 0;
</script>"""


class App(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _html(self, status, body):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        port = self.server.server_address[1]
        if self.path.startswith("/missing"):
            return self._html(404, "<html><head></head><body><h1 id='nf' style='padding:20px'>Not found</h1></body></html>")
        return self._html(200, "<!doctype html><html><head><title>app</title>" + FIBERS + "</head>"
                          "<body style='margin:0;font-family:sans-serif'><main style='padding:24px'>"
                          "<button id='go' style='padding:12px 16px'>Count 0</button> "
                          "<a id='nav' href='/page2'>Page 2</a> "
                          "<a id='lost' href='/missing'>Missing</a> "
                          "<a id='abs' href='http://localhost:%d/'>Home by its full address</a>"
                          "</main></body></html>" % port)


def run():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Playwright not installed — skipping (dev/CI-only dependency).")
        sys.exit(2)

    class Quiet(ThreadingHTTPServer):
        def handle_error(self, request, client_address):   # a frame torn down mid-response is normal here
            pass
    app = Quiet(("127.0.0.1", 0), App)
    app.daemon_threads = True
    threading.Thread(target=app.serve_forever, daemon=True).start()
    app_origin = "http://localhost:%d" % app.server_address[1]
    fp_port = free_port()
    tmp = tempfile.mkdtemp(prefix="pb-fa-")
    proj = os.path.join(tmp, "p")
    shutil.copytree(GOLDEN, proj)
    with open(os.path.join(proj, "frame-proxy.json"), "w") as fh:
        json.dump({"target": app_origin, "port": fp_port}, fh)
    with open(os.path.join(proj, "render", "screens", "login.js"), "w") as fh:
        fh.write("function renderScreenLogin(props) {\n  return '<iframe src=\"%s/\" title=\"app\" allow=\"clipboard-write\" "
                 "style=\"border:0;width:100%%;height:100%%;display:block\"></iframe>';\n}\n" % app_origin)
    port = free_port()
    proc = subprocess.Popen([sys.executable, SERVE, os.path.join(proj, "registry.json"), "--no-open", "--host", "127.0.0.1",
                             "--port", str(port), "--idle-exit", "0"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        deadline = time.time() + 20
        while time.time() < deadline:
            line = proc.stdout.readline()
            if not line or "Ctrl-C to stop" in line:
                break
        print("Pick and Spacing inside a framed app, through the frame proxy:")
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch()
            except Exception as e:
                print("Could not launch Chromium (%s)." % e)
                sys.exit(2)
            ctx = browser.new_context(viewport={"width": 1366, "height": 820})
            ctx.grant_permissions(["clipboard-read", "clipboard-write"])
            page = ctx.new_page()
            page.route(re.compile(r"^https?://(?!127\.0\.0\.1|localhost)"), lambda r: r.fulfill(status=200, body=""))
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto("http://127.0.0.1:%d/" % port, wait_until="load")
            page.wait_for_selector(".proto-screen iframe", timeout=10000)
            page.wait_for_timeout(1200)

            check(page.url.startswith("http://localhost:%d/" % port), "1 the prototype at 127.0.0.1 lands on localhost")
            src = page.get_attribute(".proto-screen iframe", "src")
            check(src == "http://localhost:%d/" % fp_port, "1 the frame is pointed at the proxy (%s)" % src)

            def F():
                return [f for f in page.frames if f != page.main_frame][0]
            f = F()
            check(f.evaluate("() => !!window.__pbFrameAgent"), "2 the agent runs in the frame")
            check(f.evaluate("() => document.querySelectorAll('[data-pb-frame-agent]').length") == 0,
                  "2 its <script> tag removed itself before hydration")

            page.click(".meta-pick")
            page.wait_for_timeout(300)
            check("pbfa-picking" in f.evaluate("() => document.documentElement.className"), "3 the bar's Pick reaches the frame")
            box = f.locator("#go").bounding_box()
            page.mouse.move(box["x"] - 30, box["y"] - 30)
            page.mouse.move(box["x"] + 5, box["y"] + 5, steps=6)
            page.wait_for_timeout(250)
            label = f.evaluate("() => (document.querySelector('.pbfa-label') || {}).textContent || ''")
            check("Home › Card › Counter" in label and "WithComponentProps" not in label,
                  "3 hover names the component chain, without the router's wrapper (%r)" % label)
            page.mouse.click(box["x"] + 5, box["y"] + 5)
            page.wait_for_timeout(400)
            check(f.text_content("#go") == "Count 0", "3 a pick-click does not operate the app")
            clip = page.evaluate("() => navigator.clipboard.readText().catch(() => '')")
            check("Counter" in clip and "(button)" in clip, "3 a pick-click copies the reference (%r)" % clip)

            nb = f.locator("#nav").bounding_box()
            page.keyboard.down("Alt")
            page.mouse.click(nb["x"] + 4, nb["y"] + 4)
            page.keyboard.up("Alt")
            page.wait_for_timeout(300)
            check(f.evaluate("() => location.pathname") == "/page2", "4 Alt-click while picking follows a router link")

            page.click(".meta-spacing")
            page.mouse.move(box["x"] + 8, box["y"] + 8, steps=3)
            page.wait_for_timeout(300)
            chips = f.evaluate("() => [...document.querySelectorAll('.pbfa-chip.padding')].map(c => c.textContent)")
            check("12" in chips and "16" in chips, "5 Spacing shows the padding (%s)" % chips)

            f.focus("#go")
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)
            check(page.get_attribute(".meta-pick", "aria-pressed") == "false" and page.get_attribute(".meta-spacing", "aria-pressed") == "false",
                  "6 Esc inside the frame turns both of the bar's buttons off")
            page.keyboard.press("i")
            page.wait_for_timeout(300)
            check(page.get_attribute(".meta-pick", "aria-pressed") == "true", "6 I inside the frame turns the bar's Pick on")
            page.keyboard.press("i")
            page.wait_for_timeout(200)

            f.click("#lost")
            page.wait_for_timeout(1200)
            f = F()
            check(f.evaluate("() => !!window.__pbFrameAgent"), "7 a 404 page in the frame has the agent")
            f.evaluate("() => history.back()")
            page.wait_for_timeout(1200)

            F().click("#abs")
            page.wait_for_timeout(1000)
            page.click(".meta-pick")
            page.wait_for_timeout(2200)
            check(page.get_attribute(".proto-screen iframe", "data-pb-agent") == "none",
                  "8 a frame that left the proxy is marked data-pb-agent=none")
            toast = page.evaluate("() => { const t = document.getElementById('pb-ui-toast'); return t ? t.textContent : ''; }")
            check("can’t reach the app" in toast and "left the frame proxy" in toast, "8 a toast says why (%r)" % toast[:80])
            page.click(".meta-pick")
            page.mouse.move(600, 10)
            page.keyboard.press("r")
            page.wait_for_timeout(1500)
            check(F().url.startswith("http://localhost:%d/" % fp_port), "8 R brings the screen back through the proxy")

            check(not errors, "9 no page errors in the prototype (got %s)" % errors)
            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        app.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    if _failures:
        print("\n✗ %d failed" % len(_failures))
        sys.exit(1)
    print("\n✓ All frame agent checks passed.")


if __name__ == "__main__":
    run()
