#!/usr/bin/env python3
"""
frame_proxy.py — the preview's frame proxy (pb/tools/frame_proxy.py) and how serve.py starts it. Stdlib only.

The proxy serves a project's real app on a second local port and adds pb's frame agent to its pages, so Pick and
Spacing reach inside a framed app. Each check below is a way it used to feel unstable:

  config     frame-proxy.json and the flags: a bad file or value is a sentence, no target means off
  inject     the agent tag lands right after <head>, once, NOT async (it runs and removes itself before React
             hydrates), and carries only safe parent origins
  proxy      Host guard; X-Frame-Options and CSP frame-ancestors dropped (other directives kept); Location back to
             the proxy; the agent on 200 AND error pages (404 / 500), never on JS, a 304 or a HEAD
  speed      ten kept-alive requests on one connection stay fast: with Nagle's algorithm on, each waited about
             40 ms for a delayed ACK (a 0.4 s page took 4.7 s)
  websocket  an Upgrade (Vite's HMR) is tunnelled byte for byte, its Origin rewritten to the app
  identity   /__pb/frame-proxy.json names the preview that owns it; holder() reads it, None for anything else
  serve.py   with frame-proxy.json the banner names the proxy, 127.0.0.1 redirects the prototype to localhost
             (same site as the app, so its cookies reach the frame) and the page learns window.PB_PREVIEW.
             frameProxy; a second preview for the same app shares the first one's proxy; one for another app,
             or a port held by a stranger, gets frameProxyError, which the page shows when a tool is on

Usage:  python3 tests/frame_proxy.py
Exit:   0 = all passed · 1 = a failure
"""
import http.client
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
sys.path.insert(0, os.path.join(ROOT, "pb", "tools"))
import frame_proxy  # noqa: E402

SERVE = os.path.join(ROOT, "pb", "tools", "serve.py")
GOLDEN = os.path.join(ROOT, "fixtures", "golden")
AGENT = os.path.join(ROOT, "pb", "template", "frame-agent.js")

_failures = []


def check(cond, msg):
    print("  %s %s" % ("✓" if cond else "✗", msg))
    if not cond:
        _failures.append(msg)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


PAGE = b"<!doctype html><html><head><title>app</title></head><body><p>hi</p></body></html>"


class App(BaseHTTPRequestHandler):
    """A stand-in for the app's dev server."""
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True   # a real dev server answers at once; only the proxy is under test
    seen = []

    def log_message(self, *a):
        pass

    def _send(self, status, body, ctype="text/html; charset=utf-8", extra=()):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        App.seen.append({"path": self.path, "host": self.headers.get("Host"), "origin": self.headers.get("Origin"),
                         "accept-encoding": self.headers.get("Accept-Encoding")})
        port = self.server.server_address[1]
        if (self.headers.get("Upgrade") or "").lower() == "websocket":
            self.wfile.write(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n\r\n")
            self.wfile.flush()
            data = self.connection.recv(1024)
            self.connection.sendall(b"echo:" + data)
            self.close_connection = True
            return
        if self.path == "/":
            return self._send(200, PAGE, extra=[("X-Frame-Options", "DENY"),
                                                ("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")])
        if self.path == "/missing":
            return self._send(404, b"<html><head></head><body>not found</body></html>")
        if self.path == "/boom":
            return self._send(500, b"<html><head></head><body>error</body></html>")
        if self.path == "/same":
            return self._send(304, b"")
        if self.path == "/redir":
            return self._send(302, b"", extra=[("Location", "http://localhost:%d/next" % port)])
        if self.path == "/app.js":
            return self._send(200, b"console.log('<head>')", ctype="text/javascript")
        return self._send(200, b"ok", ctype="text/plain")

    do_HEAD = do_GET


def start_app():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), App)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def get(port, path, host=None, method="GET", conn=None):
    c = conn or http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.request(method, path, headers={"Host": host or "localhost:%d" % port})
    r = c.getresponse()
    body = r.read()
    if conn is None:
        c.close()
    return r, body


def test_config():
    print("config:")
    d = tempfile.mkdtemp()
    try:
        check(frame_proxy.load_config(d) is None, "no frame-proxy.json and no flag: the proxy is off")
        check(frame_proxy.load_config(d, "http://localhost:5174") == {"target": "http://localhost:5174", "port": 5180},
              "a --frame-proxy target alone uses port 5180")
        with open(os.path.join(d, "frame-proxy.json"), "w") as fh:
            fh.write('{"target": "http://localhost:5174/", "port": 5199}')
        check(frame_proxy.load_config(d) == {"target": "http://localhost:5174", "port": 5199}, "frame-proxy.json is read")
        for bad in ('{"target": "https://x.test"}', '{"target": "http://localhost:5174/app"}', '{"target": "http://a", "port": "80"}',
                    "[1]", "{not json"):
            with open(os.path.join(d, "frame-proxy.json"), "w") as fh:
                fh.write(bad)
            try:
                frame_proxy.load_config(d)
                check(False, "a bad frame-proxy.json is refused: %s" % bad)
            except ValueError as e:
                check(bool(str(e)), "a bad frame-proxy.json is refused with a sentence: %s" % bad)
    finally:
        shutil.rmtree(d)


def test_inject():
    print("inject:")
    out = frame_proxy.inject(b"<!doctype html><html><head lang=x><meta charset=utf-8></head></html>", "http://127.0.0.1:8805 http://localhost:8805")
    check(out.startswith(b"<!doctype html><html><head lang=x><script src=\"/__pb/frame-agent.js\""), "the tag goes right after <head ...>")
    tag = re.search(rb"<script[^>]*data-pb-frame-agent[^>]*>", out).group(0)
    check(b"async" not in tag and b"defer" not in tag, "the tag is blocking (not async / defer), so it removes itself before hydration")
    check(b'data-pb-parent="http://127.0.0.1:8805 http://localhost:8805"' in tag, "both parent origins ride on the tag")
    check(frame_proxy.inject(out, "x") == out, "a page that has the agent is left alone")
    check(frame_proxy.inject(b"<p>x</p>").startswith(b"<script src="), "a page with no <head> gets it at the top")
    check(frame_proxy.inject(b"<header></header><head></head>").find(b"<script") > b"<header></header><head>".find(b"<head>"),
          "<header> is not mistaken for <head>")
    evil = frame_proxy.inject(b"<head></head>", 'http://a.test" onload="x javascript:alert(1) http://ok.test:1')
    m = re.search(rb'data-pb-parent="([^"]*)"', evil)
    check(b"onload" not in evil and b"javascript" not in evil and m is not None and m.group(1) == b"http://ok.test:1",
          "only plain http(s) origins are written on the tag")
    with open(AGENT, encoding="utf-8") as fh:
        js = fh.read()
    check("removeChild(SELF)" in js and js.index("removeChild(SELF)") < js.index("window.__pbFrameAgent = 1"),
          "the agent removes its own tag first, even in a tab of its own")
    check("pb:hello" in js, "the agent answers pb:hello (the parent's is-anyone-there)")


def test_proxy():
    print("proxy:")
    app, app_port = start_app()
    port = free_port()
    srv, origin = frame_proxy.start({"target": "http://localhost:%d" % app_port, "port": port}, AGENT,
                                    "http://127.0.0.1:8805 http://localhost:8805")
    try:
        r, _ = get(port, "/", host="evil.test:%d" % port)
        check(r.status == 403, "an unknown Host is refused (403)")
        r, body = get(port, "/")
        check(r.status == 200 and b"data-pb-frame-agent" in body, "a page gets the agent")
        check(App.seen[-1]["host"] == "localhost:%d" % app_port, "the app sees its own Host")
        check(App.seen[-1]["accept-encoding"] == "identity", "the app is asked for an uncompressed body")
        check(r.getheader("X-Frame-Options") is None, "X-Frame-Options is dropped")
        csp = r.getheader("Content-Security-Policy") or ""
        check("frame-ancestors" not in csp and "default-src 'self'" in csp, "CSP keeps its directives but frame-ancestors")
        check(r.getheader("Content-Length") == str(len(body)), "Content-Length matches the injected body")
        for path, status in (("/missing", 404), ("/boom", 500)):
            r, body = get(port, path)
            check(r.status == status and b"data-pb-frame-agent" in body, "a %d page gets the agent too (Pick works on it)" % status)
        r, body = get(port, "/app.js")
        check(b"data-pb-frame-agent" not in body, "JavaScript is passed on untouched")
        r, body = get(port, "/same")
        check(r.status == 304 and body == b"", "a 304 is passed on with no body")
        r, body = get(port, "/", method="HEAD")
        check(r.status == 200 and body == b"", "a HEAD gets no body")
        r, _ = get(port, "/redir")
        check(r.getheader("Location") == origin + "/next", "a Location naming the app points back at the proxy")
        r, body = get(port, "/__pb/frame-agent.js")
        check(r.status == 200 and b"pb frame agent" in body, "the proxy serves the agent itself")

        print("speed:")
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        get(port, "/app.js", conn=c)
        times = []
        for _ in range(10):
            t = time.time()
            get(port, "/app.js", conn=c)
            times.append(time.time() - t)
        c.close()
        times.sort()
        check(times[5] < 0.02, "a kept-alive request takes %.1f ms (median; Nagle made it ~40 ms)" % (times[5] * 1000))

        print("websocket:")
        s = socket.create_connection(("127.0.0.1", port), timeout=10)
        s.sendall(("GET /hmr HTTP/1.1\r\nHost: localhost:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                   "Origin: %s\r\n\r\n" % (port, origin)).encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += s.recv(1024)
        check(buf.startswith(b"HTTP/1.1 101"), "the upgrade is answered 101")
        s.sendall(b"ping")
        echo = buf.split(b"\r\n\r\n", 1)[1]
        while len(echo) < 9:
            echo += s.recv(1024)
        s.close()
        check(echo == b"echo:ping", "bytes are tunnelled both ways")
        check(App.seen[-1]["origin"] == "http://localhost:%d" % app_port, "the Origin is rewritten to the app's")

        print("identity:")
        r, body = get(port, "/__pb/frame-proxy.json")
        info = json.loads(body)
        check(info.get("pb") == "frame-proxy" and info.get("target") == "http://localhost:%d" % app_port,
              "/__pb/frame-proxy.json names the app it serves")
        h = frame_proxy.holder(port)
        check(h == {"pb": "frame-proxy", "parent": "http://127.0.0.1:8805", "target": "http://localhost:%d" % app_port},
              "holder() reads who owns a port")
        check(frame_proxy.holder(app_port) is None, "holder() is None for a server that is not a pb frame proxy")
        check(frame_proxy.holder(free_port()) is None, "holder() is None for a closed port")
    finally:
        srv.shutdown()
        app.shutdown()


class Serve:
    def __init__(self, project, port):
        self.project, self.port, self.proc, self.lines = project, port, None, []

    def __enter__(self):
        self.proc = subprocess.Popen([sys.executable, SERVE, os.path.join(self.project, "registry.json"), "--no-open",
                                      "--host", "127.0.0.1", "--port", str(self.port), "--idle-exit", "0"],
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        deadline = time.time() + 20
        while time.time() < deadline:
            line = self.proc.stdout.readline()
            if not line:
                break
            self.lines.append(line)
            if "Ctrl-C to stop" in line:
                return self
        raise RuntimeError("serve.py did not start:\n" + "".join(self.lines))

    def banner(self):
        return "".join(self.lines)

    def __exit__(self, *exc):
        self.proc.terminate()
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill()


def project(target, fp_port):
    d = tempfile.mkdtemp(prefix="pb-fp-")
    shutil.copytree(GOLDEN, os.path.join(d, "p"))
    p = os.path.join(d, "p")
    with open(os.path.join(p, "frame-proxy.json"), "w") as fh:
        json.dump({"target": target, "port": fp_port}, fh)
    return d, p


def preview_api(port, host):
    r, body = get(port, "/", host=host)
    m = re.search(rb"window\.PB_PREVIEW=(\{.*?\});</script>", body)
    return r, (json.loads(m.group(1)) if m else None)


def test_serve():
    print("serve.py:")
    app, app_port = start_app()
    app2, app2_port = start_app()
    fp_port = free_port()
    target = "http://localhost:%d" % app_port
    d1, p1 = project(target, fp_port)
    d2, p2 = project(target, fp_port)
    d3, p3 = project("http://localhost:%d" % app2_port, fp_port)
    try:
        port1 = free_port()
        with Serve(p1, port1) as s1:
            check("served at http://localhost:%d" % fp_port in s1.banner(), "the banner names the proxy")
            check("open the prototype at http://localhost:%d/" % port1 in s1.banner(), "the banner says to open it at localhost")
            r, _ = get(port1, "/?screen=login", host="127.0.0.1:%d" % port1)
            check(r.status == 302 and r.getheader("Location") == "http://localhost:%d/?screen=login" % port1,
                  "the prototype at 127.0.0.1 redirects to localhost, query kept")
            r, api = preview_api(port1, "localhost:%d" % port1)
            check(r.status == 200 and api and api.get("frameProxy") == {"from": target, "to": "http://localhost:%d" % fp_port},
                  "the page learns the proxy (PB_PREVIEW.frameProxy)")
            r, _ = get(port1, "/design-system", host="127.0.0.1:%d" % port1)
            check(r.status == 200, "only the prototype redirects (the design system has no frames)")
            info = frame_proxy.holder(fp_port)
            check(info and info["parent"] == "http://127.0.0.1:%d" % port1, "the proxy names this preview as its owner")

            port2 = free_port()
            with Serve(p2, port2) as s2:
                check("by the pb preview at http://127.0.0.1:%d" % port1 in s2.banner(), "a second preview for the same app says it shares the proxy")
                _, api = preview_api(port2, "localhost:%d" % port2)
                check(api and api.get("frameProxy", {}).get("to") == "http://localhost:%d" % fp_port and "frameProxyError" not in api,
                      "and its frames go through that proxy")
            port3 = free_port()
            with Serve(p3, port3) as s3:
                _, api = preview_api(port3, "127.0.0.1:%d" % port3)
                err = (api or {}).get("frameProxyError") or ""
                check("frameProxy" not in (api or {}) and "the pb preview at http://127.0.0.1:%d" % port1 in err,
                      "a preview for another app is told who holds the port (PB_PREVIEW.frameProxyError)")
                r, _ = get(port3, "/", host="127.0.0.1:%d" % port3)
                check(r.status == 200, "with no proxy of its own it does not redirect")

        stranger = socket.socket()
        stranger.bind(("127.0.0.1", fp_port))
        stranger.listen(1)
        try:
            port4 = free_port()
            with Serve(p1, port4):
                _, api = preview_api(port4, "127.0.0.1:%d" % port4)
                check("another program" in ((api or {}).get("frameProxyError") or ""), "a port held by a stranger is named as such")
        finally:
            stranger.close()
    finally:
        app.shutdown()
        app2.shutdown()
        for d in (d1, d2, d3):
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    test_config()
    test_inject()
    test_proxy()
    test_serve()
    if _failures:
        print("\n✗ %d failed" % len(_failures))
        sys.exit(1)
    print("\n✓ All frame proxy checks passed.")
