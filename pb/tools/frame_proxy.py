"""Frame proxy: the preview serves a project's real app through itself, so Pick and Spacing work in it with no
code in the app.

A screen that frames the project's own front end (a live-route on a dev server, another origin) cannot be
measured from the prototype page. With a frame proxy the preview listens on a second local port, forwards
every request to the app's dev server, and adds one <script> to each HTML page it passes on: pb's frame agent
(template/frame-agent.js), served by the proxy itself at /__pb/frame-agent.js. The prototype page rewrites
its frames from the app's address to the proxy's (window.PB_PREVIEW.frameProxy), and the bar's Pick and
Spacing reach the agent over the usual postMessage relay.

Configure it in frame-proxy.json next to registry.json (or --frame-proxy / --frame-proxy-port):
    {"target": "http://localhost:5174", "port": 5180}
The app is then reached at http://localhost:<port>. That is a new origin for the app: a backend that checks
CORS or a sign-in return address must allow it (for example add http://localhost:5180 to its dev allowlist).

Everything is passed on unchanged except: Host (and Origin / Referer, when they name the proxy) are rewritten
to the target, so the dev server's host check passes; Accept-Encoding asks for identity so HTML can be read;
X-Frame-Options and a CSP frame-ancestors are dropped (the prototype frames the page); a Location that points
at the target is pointed back at the proxy. WebSocket upgrades (Vite's HMR) are tunnelled byte for byte.
Loopback only: the proxy binds 127.0.0.1 and answers only Host localhost / 127.0.0.1 on its own port.

The agent goes on every HTML page with a body, error pages included (a 404 or a 500 from the dev server is a
screen too). It is a blocking, same-origin <script src> that removes its own tag as it runs, so the page the
app hydrates has no node the server did not render (React 18 fails hydration on one) and a CSP that allows
'self' scripts still lets it run. /__pb/frame-proxy.json says which preview owns the proxy, so a second
preview that finds the port taken can name it.
"""
import http.client, json, os, re, select, socket, threading, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CONFIG_FILE = "frame-proxy.json"
AGENT_PATH = "/__pb/frame-agent.js"
INFO_PATH = "/__pb/frame-proxy.json"
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer",
       "transfer-encoding", "upgrade", "content-length", "accept-encoding", "host"}
TIMEOUT = 60


def load_config(base_dir, target=None, port=None):
    """{target, port} from the flags, else frame-proxy.json next to the registry; None when neither names a
    target. Raises ValueError with a sentence when the file or the values are wrong."""
    cfg = {}
    path = os.path.join(base_dir, CONFIG_FILE)
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                cfg = json.load(fh)
        except (OSError, ValueError) as e:
            raise ValueError("%s: not valid JSON (%s)" % (CONFIG_FILE, e))
        if not isinstance(cfg, dict):
            raise ValueError("%s: must be an object like {\"target\": \"http://localhost:5174\", \"port\": 5180}" % CONFIG_FILE)
    target = target or cfg.get("target")
    if not target:
        return None
    u = urllib.parse.urlsplit(str(target))
    if u.scheme != "http" or not u.hostname or u.path not in ("", "/") or u.query or u.fragment:
        raise ValueError("frame proxy target must be a plain http origin such as http://localhost:5174, got %r" % target)
    port = port if port is not None else cfg.get("port", 5180)
    if not isinstance(port, int) or not (1 <= port <= 65535):
        raise ValueError("frame proxy port must be a number 1-65535, got %r" % port)
    return {"target": "http://%s" % u.netloc, "port": port}


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    target = None        # urlsplit of the app's origin
    origin = None        # "http://localhost:<port>", the proxy's own origin
    agent_file = None
    parent = ""          # the prototype's origin(s), written on the script tag (the agent posts only there)
    # The response is written in several small pieces (status, headers, body). With Nagle's algorithm on, the
    # second piece waits for the browser's delayed ACK of the first: about 40 ms per request on a kept-alive
    # connection, which turned a 0.4 s Vite page into 4.7 s. Off, as every dev server has it.
    disable_nagle_algorithm = True

    def log_message(self, *a):   # quiet: the dev server logs its own requests
        pass

    def _host_ok(self):
        h = (self.headers.get("Host") or "").lower()
        port = str(self.server.server_address[1])
        return h in ("localhost:" + port, "127.0.0.1:" + port)

    def _plain(self, status, text):
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _out_headers(self):
        out = []
        for k, v in self.headers.items():
            lk = k.lower()
            if lk in HOP:
                continue
            if lk in ("origin", "referer") and v.startswith(self.origin):
                v = self.target.scheme + "://" + self.target.netloc + v[len(self.origin):]
            out.append((k, v))
        out.append(("Host", self.target.netloc))
        out.append(("Accept-Encoding", "identity"))
        return out

    def _handle(self):
        if not self._host_ok():
            return self._plain(403, "pb frame proxy: unknown Host")
        if self.path.split("?", 1)[0] == INFO_PATH:
            body = json.dumps({"pb": "frame-proxy", "parent": self.parent, "target": "%s://%s" % (self.target.scheme, self.target.netloc)}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return self.wfile.write(body)
        if self.path.split("?", 1)[0] == AGENT_PATH:
            try:
                with open(self.agent_file, "rb") as fh:
                    data = fh.read()
            except OSError:
                return self._plain(404, "frame agent not found")
            self.send_response(200)
            self.send_header("Content-Type", "text/javascript; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return self.wfile.write(data)
        if (self.headers.get("Upgrade") or "").lower() == "websocket":
            return self._tunnel()
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n > 0 else None
        try:
            up = http.client.HTTPConnection(self.target.hostname, self.target.port or 80, timeout=TIMEOUT)
            up.putrequest(self.command, self.path, skip_host=True, skip_accept_encoding=True)
            for k, v in self._out_headers():
                up.putheader(k, v)
            if body is not None:
                up.putheader("Content-Length", str(len(body)))
            up.endheaders(body)
            res = up.getresponse()
        except OSError as e:
            return self._plain(502, "pb frame proxy: the app at %s://%s did not answer (%s). Is its dev server running?"
                               % (self.target.scheme, self.target.netloc, e))
        try:
            self._relay(res)
        finally:
            up.close()

    def _relay(self, res):
        ctype = (res.getheader("Content-Type") or "").lower()
        html = ctype.startswith("text/html")
        stream = not html and res.getheader("Content-Length") is None and "event-stream" in ctype
        self.send_response(res.status, res.reason)
        for k, v in res.getheaders():
            lk = k.lower()
            if lk in HOP or lk == "x-frame-options":
                continue
            if lk == "content-security-policy":
                v = re.sub(r"(^|;)\s*frame-ancestors[^;]*", r"\1", v).strip("; ")
                if not v:
                    continue
            if lk == "location":
                tgt = self.target.scheme + "://" + self.target.netloc
                if v.startswith(tgt):
                    v = self.origin + v[len(tgt):]
            self.send_header(_clean(k), _clean(v))
        if stream:   # a long-lived stream: pass it on as it comes, then hang up
            self.send_header("Connection", "close")
            self.close_connection = True
            self.end_headers()
            while True:
                chunk = res.read1(65536) if hasattr(res, "read1") else res.read(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
            return
        data = res.read()
        if html and data and res.status >= 200 and res.status not in (204, 304) and self.command != "HEAD":
            data = inject(data, self.parent)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _tunnel(self):
        try:
            up = socket.create_connection((self.target.hostname, self.target.port or 80), timeout=TIMEOUT)
        except OSError:
            return self._plain(502, "pb frame proxy: the app's dev server did not answer")
        lines = ["%s %s HTTP/1.1" % (self.command, self.path)]
        for k, v in self.headers.items():
            lk = k.lower()
            if lk == "host":
                continue
            if lk == "origin" and v.startswith(self.origin):
                v = self.target.scheme + "://" + self.target.netloc + v[len(self.origin):]
            lines.append("%s: %s" % (k, v))
        lines.append("Host: %s" % self.target.netloc)
        up.sendall(("\r\n".join(lines) + "\r\n\r\n").encode("latin-1"))
        self.close_connection = True
        a, b = self.connection, up
        a.settimeout(None); b.settimeout(None)
        try:
            while True:
                r, _, _ = select.select([a, b], [], [], 300)
                if not r:
                    break
                for s in r:
                    chunk = s.recv(65536)
                    if not chunk:
                        return
                    (b if s is a else a).sendall(chunk)
        except OSError:
            pass
        finally:
            try:
                up.close()
            except OSError:
                pass

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = do_HEAD = _handle


def _clean(s):
    """A header name or value with no CR / LF: the app's headers are passed on, never a way to add one."""
    return str(s).replace("\r", "").replace("\n", "")


def _head_end(html):
    """The index just after the first <head> or <head ...> tag, else -1. A plain scan, linear in the page."""
    low = html.lower()
    i = low.find(b"<head")
    while i != -1:
        nxt = low[i + 5:i + 6]
        if nxt == b">" or nxt in (b" ", b"\t", b"\n", b"\r", b"\f"):
            j = low.find(b">", i + 5)
            return j + 1 if j != -1 else -1
        i = low.find(b"<head", i + 5)
    return -1


_SAFE_ORIGIN = re.compile(r"^https?://[A-Za-z0-9.\-\[\]:]+$")


def inject(html, parent=""):
    """The agent's <script> right after <head>, or at the top when the page has none; once. `parent` (the
    prototype's origin, or several separated by spaces) goes on the tag, for browsers that do not give the frame
    its ancestor's origin. Not async: it runs while the page is parsed and removes its own tag (see the module
    docstring), before any module script hydrates."""
    if b"data-pb-frame-agent" in html:
        return html
    ok = [o for o in str(parent or "").split() if _SAFE_ORIGIN.match(o)]
    attr = b' data-pb-parent="' + " ".join(ok).encode() + b'"' if ok else b""
    tag = b'<script src="' + AGENT_PATH.encode() + b'" data-pb-frame-agent' + attr + b'></script>'
    at = _head_end(html)
    return html[:at] + tag + html[at:] if at != -1 else tag + html


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def server_bind(self):   # no reverse-DNS lookup (see serve.PreviewServer)
        import socketserver
        socketserver.TCPServer.server_bind(self)

    def handle_error(self, request, client_address):
        pass   # a browser dropping a connection mid-request is normal churn


def holder(port, timeout=1.5):
    """What a pb frame proxy already on `port` says about itself ({pb, parent, target}), or None when nothing
    answers there or what answers is not one. Lets a second preview say who holds the port, or share it."""
    try:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
        c.request("GET", INFO_PATH, headers={"Host": "localhost:%d" % port})
        r = c.getresponse()
        body = r.read(4096)
        c.close()
        if r.status != 200:
            return None
        info = json.loads(body.decode("utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(info, dict) or info.get("pb") != "frame-proxy":
        return None
    parent = str(info.get("parent") or "").split()
    return {"pb": "frame-proxy", "parent": parent[0] if parent else "", "target": str(info.get("target") or "")}


def start(cfg, agent_file, parent=""):
    """Start the proxy on a daemon thread; returns (server, origin). Raises OSError when the port is busy."""
    target = urllib.parse.urlsplit(cfg["target"])
    origin = "http://localhost:%d" % cfg["port"]
    handler = type("FrameProxyHandler", (_Handler,), {"target": target, "origin": origin, "agent_file": agent_file, "parent": parent})
    srv = _Server(("127.0.0.1", cfg["port"]), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, origin
