#!/usr/bin/env python3
"""
pb-test — the Playwright-backed test runner (v1.5).

Drives the SAME rendered shell the preview serves (booted through serve.py, exactly
like tests/e2e_smoke.py) and verifies prototype behaviour four ways:

  --functional (DEFAULT)  Run every flow.stories[].scenarios[] that carries a `.test`
                          block: navigate from test.start, execute each step, assert
                          each expect item, then write a `lastResult` verdict back into
                          the registry (read by the UX-tab test glyph). The write happens AFTER
                          the run, under the registry lock, on a fresh read of the registry:
                          only the `lastResult` of the scenarios that ran is set, so an edit
                          saved during the run survives.
  --roles                 For each meta.roles entry, drive setProtoRole() and walk the
                          screens: screens/elements gated to OTHER roles must be absent
                          for a non-admin role and present for an admin one. Leaks = ERROR.
                          THEN runs the authored scenarios once per role — visibility
                          sampling cannot tell you whether a role's flow actually works,
                          and a role-gated write control carries no data-roles attribute
                          at all (the render body omits it).
                          DEMO MODEL (v2.5), each only when the project declares it:
                          · meta.permissions — every role x capability x level through pbCan against
                            the matrix computed here in Python (admin true · unnamed capability = the
                            first level · unknown level false), and every [data-can] control on every
                            screen the role can see, as first rendered (hide -> not visible, disable ->
                            disabled, allowed -> neither). Mismatch = T-PERM.
                          · meta.demo.entries — every entry opened through pbApplyEntry (its screen,
                            role, person and seed active, no console error) and ?entry=<id> on a fresh
                            load for the default entry and one other. Mismatch = T-ENTRY. Runs once,
                            inside the roles mode, so `--all` runs it once in the shared browser.
                          A scenario's test.entry / test.persona are applied (before test.start, in the
                          shell's order: entry, role, persona, seed, start) by every mode that runs it.
  --server               Assert server health (GET / == 200, /__pb_events is an SSE
                          stream), render every screen with zero console errors + a live
                          render fn, and statically verify every data-nav / data-go /
                          data-redirect target resolves to a real screen (reachability).
  --explore               Enumerate screens + interactive data-* targets, run the static
                          reachability check, and PRINT a human report of dead-ends and
                          untested transitions. Report-only — never writes.

Playwright is a dev/CI-only dependency (NS4 — never shipped to users, never pip-installed
by the plugin). It is imported lazily; if absent the runner prints the install hint and
exits 3 (cannot run) instead of crashing. --explore needs no browser.

`--attach [URL]` is TRANSPORT, not a mode: it reuses an already-running /pb:preview server
instead of booting a headless one, and composes with every mode. (`--server` remains a MODE —
server health + per-screen render + reachability.) A scenario's `roles` and `seed` are both
honoured: it runs once per declared role, with the role set EXPLICITLY every time rather than
inherited, and `lastResult` records which role produced the verdict.

Transport, by default, REUSES this project's running preview (found through .preview/server.json
and confirmed by its /__pb_health answering to THIS registry); with none running it boots a private
serve.py and stops it at the end. `--isolated` always boots the private one. `--all` is the whole
battery in ONE process — functional, then roles, then server — over one transport and ONE browser
launch (a fresh browser context per mode, so nothing leaks between them), exiting with the worst
code of the three. Every browser launch goes through browser.py, which keeps at most
PB_BROWSER_SLOTS (default 3) headless browsers running on the machine at once.

Findings mirror lint_registry.py exactly — each prints as `<SEVERITY> [<CODE>] <where>: <msg>`;
exit 0 = clean, 1 = warnings only, 2 = any error, 3 = COULD NOT RUN (no browser, no reachable
preview) — so CI can tell "the sandbox is not installed here" from "this prototype is broken";
a clean run prints `✓ <label>: <ok>`.

Usage:
  python3 test_run.py <registry.json> [--functional] [--roles] [--server] [--explore] [--all]
                      [--attach [URL]] [--isolated] [--story <id|title>] [--json <out>]
"""
import argparse
import contextlib
import importlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
SERVE = os.path.join(HERE, "serve.py")
sys.path.insert(0, HERE)
# The registry's write path (advisory lock + atomic write). importlib because `import slice` would
# shadow the builtin of the same name in this module — serve.py does the same.
pbslice = importlib.import_module("slice")
# Every headless browser pb opens goes through here — the machine-wide limit (see browser.py).
import browser as pbbrowser  # noqa: E402

ERROR, WARN = "ERROR", "WARN"

# data-* attributes that declare a navigation target (must resolve to a screen id).
NAV_ATTRS = ("data-nav", "data-go", "data-redirect")
_NAV_RE = {attr: re.compile(attr + r'\s*=\s*"([^"]*)"') for attr in NAV_ATTRS}
# A component-first body cannot write the target itself: only an atom may emit the attribute, so it
# writes  data-nav="' + pbEscape(props.dataNav) + '"  and the screen passes  dataNav: 'account'.
# Read as text, that attribute's "value" is a piece of JavaScript, which is no screen id and is not a
# broken link either. So a computed value is skipped, and the literal a caller passes in the matching
# prop is the target. (The golden fixture's own button reported 3 false T-REACH errors before this.)
_COMPUTED = re.compile(r"""['"+$`{(]""")
_PROP_NAV_RE = {
    attr: re.compile(r"""\b""" + prop + r"""\s*:\s*(['"])([^'"]+)\1""")
    for attr, prop in (("data-nav", "dataNav"), ("data-go", "dataGo"), ("data-redirect", "dataRedirect"))
}
_ACTION_RE = re.compile(r'data-action\s*=\s*"([^"]*)"')


# ─────────────────────────────────────────────────────────────────────────────
# Finding + reporting — copied verbatim in spirit from pb/tools/lint_registry.py so the
# CLI contract (severity line, exit code, clean banner) is identical.
# ─────────────────────────────────────────────────────────────────────────────
class Finding:
    __slots__ = ("severity", "code", "where", "msg")

    def __init__(self, severity, code, where, msg):
        self.severity = severity
        self.code = code
        self.where = where
        self.msg = msg

    def line(self):
        return f"{self.severity} [{self.code}] {self.where}: {self.msg}"


def _findings_json(findings):
    return [{"severity": f.severity, "code": f.code, "where": f.where, "msg": f.msg}
            for f in findings]


def _verdict(findings, label, ok_msg):
    """Print findings and the one-line verdict; return the exit code — 0 clean / 1 warnings / 2 any
    error. A mode returns this so `--all` can run three of them in one process."""
    errors = [f for f in findings if f.severity == ERROR]
    warns = [f for f in findings if f.severity == WARN]
    for f in findings:
        print(f.line())
    if not findings:
        print(f"✓ {label}: {ok_msg}")
        return 0
    print(f"{label}: {len(errors)} error(s), {len(warns)} warning(s)")
    return 2 if errors else 1


def _report(findings, label, ok_msg):
    """Print findings, then exit 0 (clean) / 1 (warnings) / 2 (any error)."""
    sys.exit(_verdict(findings, label, ok_msg))


def _load_json(path):
    """Load a JSON file, failing closed with a one-line R-IO/R-JSON message (no traceback)."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        print(f"ERROR [R-IO] {path}: file not found", file=sys.stderr)
        sys.exit(2)
    except json.JSONDecodeError as e:
        print(f"ERROR [R-JSON] {path}: invalid JSON (line {e.lineno}, column {e.colno}): {e.msg}",
              file=sys.stderr)
        sys.exit(2)


def _write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)


def _scenario_keys(reg):
    """[(key, scenario, test)] for every object scenario with a `.test` block, in registry order. The
    key — (story id or title, which story of that name, scenario text, which scenario of that text) —
    finds the same scenario in a copy of the registry read later, whatever was added or reordered
    around it in the meantime."""
    out, stories_seen = [], {}
    for story in ((reg.get("flow") or {}).get("stories") or []):
        if not isinstance(story, dict):
            continue
        sk = str(story.get("id") or story.get("title") or "")
        stories_seen[sk] = sn = stories_seen.get(sk, 0) + 1
        texts_seen = {}
        for sc in (story.get("scenarios") or []):
            if isinstance(sc, dict) and isinstance(sc.get("test"), dict):
                tk = str(sc.get("text") or "")
                texts_seen[tk] = tn = texts_seen.get(tk, 0) + 1
                out.append(((sk, sn, tk, tn), sc, sc["test"]))
    return out


def _save_verdicts(path, verdicts):
    """Persist `lastResult` verdicts: {scenario key: (the test block that ran, the verdict)}.

    The run took minutes and the registry may have changed under it, so this is NOT "write back the
    registry I loaded": it takes the registry lock, RE-READS the registry inside it, sets only the
    `lastResult` of the scenarios that ran on that fresh copy, and writes atomically. A scenario that
    is gone, renamed, or whose `test` block was edited since the run began is skipped — a verdict is
    evidence about the test that produced it. The lock is never held during the browser run.
    Returns (saved, skipped keys). Raises RegistryLocked if another writer holds the lock."""
    with pbslice.registry_lock(path, "test_run --functional"):
        fresh = _load_json(path)
        live = {key: (sc, test) for key, sc, test in _scenario_keys(fresh)}
        saved, skipped = 0, []
        for key, (ran_test, verdict) in verdicts.items():
            hit = live.get(key)
            if hit is None or hit[1] != ran_test:
                skipped.append(key)
                continue
            hit[0]["lastResult"] = verdict
            saved += 1
        if saved:
            pbslice._write(path, fresh)
    return saved, skipped


def _now_z():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ─────────────────────────────────────────────────────────────────────────────
# Server — boot serve.py on a registry, parse the chosen URL from its stdout.
# (Same pattern as tests/e2e_smoke.py's Server.)
# ─────────────────────────────────────────────────────────────────────────────
def _resolve_attach(value, reg_path):
    """Resolve --attach into a live preview URL, or exit 3. Never boots a server.

    `--attach http://…` is taken as given. Bare `--attach` looks for the project's canonical
    `.claude/launch.json` preview entry, then probes the usual local ports. Reachability is
    checked here so "the preview is not running" surfaces as cannot-run (3), not as a wall of
    failing scenarios (2).
    """
    import urllib.error
    import urllib.request

    def reachable(u):
        try:
            with urllib.request.urlopen(u, timeout=2) as r:
                return 200 <= r.status < 400
        except (urllib.error.URLError, OSError, ValueError):
            return False

    if value:
        url = value if value.endswith("/") else value + "/"
        if not reachable(url):
            _cannot_run(f"--attach {value} is not reachable — start /pb:preview first")
        return url

    cands = []
    lj = os.path.join(os.path.dirname(reg_path), ".claude", "launch.json")
    if os.path.isfile(lj):
        try:
            for entry in (json.load(open(lj, encoding="utf-8")) or {}).get("configurations", []):
                for v in (entry or {}).values():
                    if isinstance(v, str):
                        for m in re.finditer(r"https?://[\w.\-]+:\d+/?", v):
                            cands.append(m.group(0))
        except (OSError, json.JSONDecodeError, AttributeError):
            pass
    cands += [f"http://127.0.0.1:{p}/" for p in (5173, 8000, 8080, 8100, 8200)]
    for u in dict.fromkeys(cands):
        u = u if u.endswith("/") else u + "/"
        if reachable(u):
            print(f"attached to the running preview at {u}")
            return u
    _cannot_run("--attach found no running preview — start /pb:preview, or pass --attach <url>")


class _Attached:
    """A Server-shaped handle over an already-running preview. Starts and stops nothing."""

    def __init__(self, url):
        self.url = url

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _transport(reg_path, attach, isolated=False):
    """The context manager a mode should use. `--attach` is taken as given; `--isolated` always boots
    a private headless preview; otherwise THIS project's running preview is reused (a second
    serve.py on the same registry costs memory and answers nothing the first one does not), and a
    private one is booted only when none is running."""
    if attach:
        return _Attached(attach)
    if not isolated:
        url = pbbrowser.find_preview(reg_path)
        if url:
            print(f"reusing the running preview at {url}")
            return _Attached(url)
    return Server(reg_path)


class Server:
    def __init__(self, registry):
        self.registry = registry
        self.proc = None
        self.url = None
        self._prior = None     # the project's own preview record, put back if this server clobbers it

    def _record_path(self):
        return os.path.join(os.path.dirname(os.path.abspath(self.registry)), ".preview", "server.json")

    def __enter__(self):
        try:                   # explore.SERVER_FILE — read as text, so it can be restored byte for byte
            with open(self._record_path(), encoding="utf-8") as f:
                self._prior = f.read()
        except OSError:
            self._prior = None
        self.proc = subprocess.Popen(
            [sys.executable, SERVE, self.registry, "--no-open", "--host", "127.0.0.1"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
        )
        deadline = time.time() + 15
        while time.time() < deadline:
            line = self.proc.stdout.readline()
            if not line:
                break
            m = re.search(r"(http://127\.0\.0\.1:\d+/)", line)
            if m:
                self.url = m.group(1)
                break
        if not self.url:
            # Boot failed — clean up the orphaned serve.py and report per the 0/1/2 contract
            # instead of raising an uncaught traceback.
            try:
                if self.proc:
                    self.proc.terminate()
            except Exception:
                pass
            print("ERROR [T-SERVE] serve.py: preview server did not report a URL within 15s")
            sys.exit(2)
        return self

    def __exit__(self, *exc):
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
            if self.proc.stdout:
                self.proc.stdout.close()
        self._restore_record()

    def _restore_record(self):
        """serve.py records itself in .preview/server.json and drops the record when it stops — which,
        beside a preview that is already running, would erase THAT preview's record. Put it back
        when the server it names still answers."""
        if not self._prior:
            return
        try:
            prior = json.loads(self._prior)
            cur = None
            try:
                with open(self._record_path(), encoding="utf-8") as f:
                    cur = json.load(f)
            except (OSError, ValueError):
                pass
            if (isinstance(prior, dict) and isinstance(prior.get("url"), str)
                    and (cur is None or (isinstance(cur, dict) and cur.get("pid") == getattr(self.proc, "pid", None)))
                    and pbbrowser.is_loopback_url(prior["url"])):
                import explore
                if explore._ours(prior["url"].rstrip("/"), self.registry):
                    tmp = self._record_path() + ".tmp"
                    with open(tmp, "w", encoding="utf-8") as f:
                        f.write(self._prior)
                    os.replace(tmp, self._record_path())
        except Exception:                                               # noqa: BLE001 — best effort
            pass


# ─────────────────────────────────────────────────────────────────────────────
# Playwright bootstrap — lazy import; degrade gracefully when absent.
# ─────────────────────────────────────────────────────────────────────────────
# Exit codes. 0/1/2 keep their meanings exactly (0 clean, 1 warnings, 2 an error or a failing
# scenario). 3 is new (D-27): "could not run at all". Before it, a missing browser and a genuinely
# failing assertion both exited 2, so a CI step could not tell "the sandbox is not installed here"
# from "this prototype is broken" — and the two want opposite responses.
EXIT_CANNOT_RUN = 3


def _cannot_run(msg):
    """Exit 3 — the runner could not start. Never used for a test that ran and failed."""
    print(f"⚠ cannot run: {msg}")
    sys.exit(EXIT_CANNOT_RUN)


def _require_playwright():
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
    except ImportError:
        _cannot_run("Playwright not installed — pip install playwright && playwright install chromium")
    return sync_playwright


def _launch(p):
    try:
        return pbbrowser.open_browser(p, "test_run")      # the machine-wide limit applies (browser.py)
    except Exception as e:  # browser binary missing / launch failure
        print(f"Could not launch Chromium ({e}). Run: playwright install chromium")
        sys.exit(2)


class _Blocked(Exception):
    """The page could not be asked (it kept navigating, or never loaded): the scenario is `blocked`."""


_NAV_RACE = ("execution context was destroyed", "navigation", "frame was detached")
_NOARG = object()


def _eval(page, expr, arg=_NOARG, retries=3, again=True):
    """page.evaluate that survives a navigation race: on "Execution context was destroyed" (the page
    moved on mid-call) wait for the new document and ask again, up to `retries` times, then raise
    _Blocked with the reason. `again=False` (a step that already ACTED — asking twice would act twice)
    waits for the load and raises _Blocked at once. Any other error propagates unchanged."""
    for i in range(retries + 1):
        try:
            return page.evaluate(expr) if arg is _NOARG else page.evaluate(expr, arg)
        except Exception as e:                                       # noqa: BLE001
            msg = str(e)
            if not any(k in msg.lower() for k in _NAV_RACE):
                raise
            try:
                page.wait_for_load_state("domcontentloaded", timeout=5000)
            except Exception:                                        # noqa: BLE001
                pass
            if not again or i == retries:
                raise _Blocked("page navigated during the check (%s)" % (msg.splitlines()[0][:120] if msg else "navigation"))


def _prep_page(opener, url):
    """Open `url` on a new page of `opener` (a browser or a browser context), wait for the Prototype
    tab, wire an error buffer. Returns (page, console_errors)."""
    page = opener.new_page()
    console_errors = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: console_errors.append(str(e)))
    try:
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_selector("#proto-frame", timeout=10000)
    except Exception as e:                                           # noqa: BLE001 — a clean exit, not a traceback
        _cannot_run("%s did not load (%s)" % (url, (str(e).splitlines() or [type(e).__name__])[0][:160]))
    return page, console_errors


def _open_page(p, url):
    """Launch Chromium, open `url`, wait for the Prototype tab, wire an error buffer.

    Returns (browser, page, console_errors) — console_errors is a live list mutated by
    the console/pageerror handlers; clear it in place (del buf[:]) to scope a check."""
    browser = _launch(p)
    page, console_errors = _prep_page(browser, url)
    return browser, page, console_errors


class _Session:
    """What a mode runs against: `with sess as s:` gives `s.url` (the preview) and `s.open_page()`
    → (closer, page, console_errors); the mode calls `closer.close()` when it is done with the page.
    This default session is the original behaviour — a mode owns its Playwright, its transport and its
    browser. `--all` swaps in _SharedSession so the three modes share ONE of each."""
    url = None

    def __init__(self, reg_path, attach=None, isolated=False):
        self.reg_path, self.attach, self.isolated = reg_path, attach, isolated
        self._stack = None
        self._p = None

    def _start(self):
        sync_playwright = _require_playwright()
        stack = contextlib.ExitStack()
        try:
            self._p = stack.enter_context(sync_playwright())
            self.url = stack.enter_context(_transport(self.reg_path, self.attach, self.isolated)).url
        except BaseException:
            stack.close()
            raise
        self._stack = stack

    def __enter__(self):
        self._start()
        return self

    def __exit__(self, *exc):
        stack, self._stack = self._stack, None
        return stack.__exit__(*exc) if stack else False

    def open_page(self):
        return _open_page(self._p, self.url)


class _SharedSession(_Session):
    """One Playwright, one transport and ONE browser launch for several modes. Started on first use
    (a mode that needs no browser never starts it); every open_page() is a fresh browser context, so
    no cookie, storage or page state leaks from one mode into the next. close() ends it all."""

    def __init__(self, reg_path, attach=None, isolated=False):
        super().__init__(reg_path, attach, isolated)
        self._browser = None

    def _start(self):
        if self._stack is not None:
            return
        super()._start()
        try:
            self._browser = _launch(self._p)
            self._stack.callback(self._browser.close)
        except BaseException:
            self.close()
            raise

    def __exit__(self, *exc):          # a mode finishing is not the session finishing
        return False

    def open_page(self):
        self._start()
        ctx = self._browser.new_context()
        page, cerr = _prep_page(ctx, self.url)
        return ctx, page, cerr

    def close(self):
        stack, self._stack = self._stack, None
        if stack:
            stack.close()


# ─────────────────────────────────────────────────────────────────────────────
# Static helpers — render-body scans (reachability), scenario iteration.
# ─────────────────────────────────────────────────────────────────────────────
def _body_text(item, base_dir):
    """Return an item's render body: renderSrc file (v1.4) or legacy inline `render`."""
    src = item.get("renderSrc")
    if src:
        path = os.path.normpath(os.path.join(base_dir, src))
        try:
            with open(path, encoding="utf-8") as f:
                return f.read()
        except OSError:
            return item.get("render", "") or ""
    return item.get("render", "") or ""


def _extract_targets(body):
    """List of (attr, value) navigation targets declared in a render body."""
    out = []
    for attr, rx in _NAV_RE.items():
        for val in rx.findall(body or ""):
            if _COMPUTED.search(val):
                continue          # computed at render time: the caller's prop carries the target
            out.append((attr, val))
    for attr, rx in _PROP_NAV_RE.items():
        for _quote, val in rx.findall(body or ""):
            out.append((attr, val))
    return out


def _extract_actions(body):
    return list(dict.fromkeys(_ACTION_RE.findall(body or "")))


def _screen_ids(reg):
    return {s.get("id") for s in (reg.get("screens") or []) if isinstance(s, dict)}


def reachability_findings(reg, base_dir):
    """ERROR for every data-nav / data-go / data-redirect target that names no screen."""
    findings = []
    sids = _screen_ids(reg)
    for kind in ("screens", "components"):
        for item in reg.get(kind, []) or []:
            if not isinstance(item, dict):
                continue
            cid = item.get("id", "")
            body = _body_text(item, base_dir)
            for attr, val in _extract_targets(body):
                if val and val not in sids:
                    findings.append(Finding(
                        ERROR, "T-REACH", f"{kind[:-1]} {cid!r} {attr}={val!r}",
                        f"navigation target {val!r} resolves to no screen id"))
    return findings


def _iter_test_scenarios(reg, story_filter=None):
    """Yield (story, scenario_dict, test_dict) for object scenarios with a `.test` block."""
    flow = reg.get("flow") or {}
    for story in (flow.get("stories") or []):
        if not isinstance(story, dict):
            continue
        if story_filter:
            title = str(story.get("title") or "")
            sid = str(story.get("id") or "")
            if story_filter not in (title, sid) and story_filter.lower() not in title.lower():
                continue
        for sc in (story.get("scenarios") or []):
            if isinstance(sc, dict) and isinstance(sc.get("test"), dict):
                yield (story, sc, sc["test"])


# ─────────────────────────────────────────────────────────────────────────────
# In-page JS — step execution, gating audit, per-screen info, error/expect probes.
# ─────────────────────────────────────────────────────────────────────────────
_STEP_JS = r"""(step) => {
  const frame = document.getElementById('proto-frame');
  if (!frame) return { ok:false, detail:'no #proto-frame' };
  function byData(root, val) {
    const all = Array.from(root.querySelectorAll('*'));
    for (const el of all) {
      for (const a of Array.from(el.attributes)) {
        if (a.name.indexOf('data-') === 0 && a.value === val) return el;
      }
    }
    return null;
  }
  function resolveEl(target) {
    if (!target) return null;
    try { const el = frame.querySelector(target); if (el) return el; } catch (e) {}
    return byData(frame, target);
  }
  function resolveInput(target) {
    if (!target) return frame.querySelector('.field__input');
    const labels = Array.from(frame.querySelectorAll('.field__label, label'));
    for (const lb of labels) {
      const t = (lb.textContent || '').trim();
      if (t === target || (target && t.indexOf(target) !== -1)) {
        const field = lb.closest('.field') || lb.parentElement;
        const inp = field && field.querySelector('.field__input, input, textarea, select');
        if (inp) return inp;
      }
    }
    try { const el = frame.querySelector(target); if (el) return el; } catch (e) {}
    return byData(frame, target);
  }
  const d = step.do;
  if (d === 'fill') {
    const inp = resolveInput(step.target);
    if (!inp) return { ok:false, detail:'fill: no input for ' + JSON.stringify(step.target) };
    inp.value = step.value == null ? '' : String(step.value);
    inp.dispatchEvent(new Event('input', { bubbles:true }));
    inp.dispatchEvent(new Event('change', { bubbles:true }));
    return { ok:true };
  }
  if (d === 'back') {
    if (typeof protoBack === 'function') { protoBack(); return { ok:true }; }
    return { ok:false, detail:'back: no protoBack()' };
  }
  let target = step.target;
  if (!target && d === 'submit') target = '[data-action="submit"]';
  if (!target && d === 'toggle-password') target = '[data-action="toggle-password"]';
  let el = resolveEl(target);
  if (!el && d === 'nav' && step.target && typeof setProtoScreen === 'function') {
    setProtoScreen(step.target);
    return { ok:true };
  }
  if (!el) return { ok:false, detail: d + ': no element for ' + JSON.stringify(step.target) };
  el.click();
  return { ok:true };
}"""

_GATE_JS = r"""(arg) => {
  const rid = arg.rid, admin = arg.admin;
  const frame = document.getElementById('proto-frame');
  if (!frame) return { total:0, leaks:0, hiddenForAdmin:0 };
  function boxVisible(n){
    const s = getComputedStyle(n);
    if (s.display === 'none' || s.visibility === 'hidden' || s.visibility === 'collapse') return false;
    if (parseFloat(s.opacity || '1') === 0) return false;
    const r = n.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  }
  // Effectively visible = the element OR any descendant renders a non-hidden box. Checking
  // descendants closes the display:contents (no own box, visible children) and
  // visibility:hidden-parent + visible-child blind spots a plain offsetParent/display check misses.
  // (A properly gated element gets display:none, which removes its whole subtree from layout, so
  // descendants report zero-size boxes and it is correctly NOT counted as visible.)
  function effVisible(el){
    if (boxVisible(el)) return true;
    const kids = el.querySelectorAll('*');
    for (let i = 0; i < kids.length; i++) if (boxVisible(kids[i])) return true;
    // A display:contents host whose only content is a TEXT node has no element box to measure —
    // measure the rendered text via a Range, then confirm no ancestor (up to #proto-frame) hides it.
    try {
      const es = getComputedStyle(el);
      if (es.display !== 'none' && es.visibility !== 'hidden' && parseFloat(es.opacity || '1') !== 0) {
        const rng = document.createRange(); rng.selectNodeContents(el);
        const rr = rng.getBoundingClientRect();
        if (rr.width > 0 && rr.height > 0) {
          let a = el.parentElement, ok = true;
          while (a && a.id !== 'proto-frame' && a !== document.body) {
            const as = getComputedStyle(a);
            if (as.display === 'none' || as.visibility === 'hidden' || parseFloat(as.opacity || '1') === 0) { ok = false; break; }
            a = a.parentElement;
          }
          if (ok) return true;
        }
      }
    } catch (e) {}
    return false;
  }
  const els = Array.from(frame.querySelectorAll('[data-roles]'));
  let leaks = 0, hiddenForAdmin = 0;
  els.forEach(function (el) {
    const set = (el.getAttribute('data-roles') || '').split(/\s+/).filter(Boolean);
    const allowed = set.length === 0 || set.indexOf(rid) !== -1;
    const visible = effVisible(el);
    if (admin) { if (!visible) hiddenForAdmin++; }
    else if (!allowed && visible) leaks++;
  });
  return { total: els.length, leaks: leaks, hiddenForAdmin: hiddenForAdmin };
}"""

_SCREEN_INFO_JS = r"""(arg) => {
  const fn = arg.fn;
  const frame = document.getElementById('proto-frame');
  return {
    cur: (typeof state !== 'undefined' && state) ? state.protoScreenId : null,
    hasFn: !!fn && typeof window[fn] === 'function',
    hasFrame: !!frame,
    empty: !frame || (frame.textContent || '').trim().length === 0
  };
}"""

_COUNT_ERR_JS = r"""() => {
  const f = document.getElementById('proto-frame');
  if (!f) return 0;
  return Array.from(f.querySelectorAll('.field__error')).filter(function (e) {
    const cs = getComputedStyle(e);
    return e.offsetParent !== null && cs.display !== 'none' && cs.visibility !== 'hidden';
  }).length;
}"""

_TOAST_OBS_JS = r"""() => {
  window.__pbToasts = window.__pbToasts || [];
  if (!window.__pbToastObs) {
    window.__pbToastObs = new MutationObserver(function (muts) {
      muts.forEach(function (m) {
        m.addedNodes.forEach(function (n) {
          if (n.nodeType === 1 && n.classList && n.classList.contains('proto-toast')) {
            window.__pbToasts.push(n.textContent || '');
          }
        });
      });
    });
    window.__pbToastObs.observe(document.body, { childList:true, subtree:true });
  }
}"""


def _check_expect(page, exp, console_errors):
    """Return (ok, detail) for a single expect item (one of the contract's shapes)."""
    if not isinstance(exp, dict):
        return (False, f"malformed expect: {exp!r}")
    if "screen" in exp:
        cur = _eval(page, "() => (typeof state!=='undefined' && state) ? state.protoScreenId : null")
        return (cur == exp["screen"], f"protoScreenId={cur!r}, expected {exp['screen']!r}")
    if "text" in exp:
        txt = _eval(page, "() => { const f=document.getElementById('proto-frame'); return f ? f.textContent : ''; }")
        return (exp["text"] in (txt or ""), f"text {exp['text']!r} not found in #proto-frame")
    if "errors" in exp:
        n = _eval(page, _COUNT_ERR_JS)
        spec = exp["errors"] or {}
        if "count" in spec:
            return (n == spec["count"], f"visible error count {n} != {spec['count']}")
        if "min" in spec:
            return (n >= spec["min"], f"visible error count {n} < min {spec['min']}")
        return (False, "errors expect needs 'min' or 'count'")
    if "toast" in exp:
        toasts = _eval(page, "() => window.__pbToasts || []") or []
        want = exp["toast"]
        hit = any(want in (t or "") for t in toasts)
        return (hit, f"toast {want!r} not observed (saw {toasts})")
    if "no-console-error" in exp:
        if exp.get("no-console-error"):
            return (len(console_errors) == 0, f"console error(s): {console_errors[:5]}")
        return (True, "")
    # present / absent — PRESENCE, not visibility (D-27).
    #
    # A role-gated write control is omitted from the HTML string entirely by the render body when
    # the resolved bucket lacks the capability, so `querySelector` is the honest question. A
    # control that is merely CSS-hidden PASSES `present` and should: hiding is the `:has()` reveal
    # mechanism, a different concern with its own checks. Conflating the two is what makes a
    # visibility-based role audit noisy enough to be ignored.
    for key in ("present", "absent"):
        if key in exp:
            sel = exp[key]
            try:
                n = _eval(page,
                    "(s) => { const f=document.getElementById('proto-frame');"
                    " if (!f) return -1; try { return f.querySelectorAll(s).length; }"
                    " catch (e) { return -2; } }", sel)
            except _Blocked:
                raise
            except Exception as e:                                    # noqa: BLE001
                return (False, f"{key} {sel!r}: page evaluate failed: {e}")
            if n == -1:
                return (False, f"{key} {sel!r}: no #proto-frame on the page")
            if n == -2:
                return (False, f"{key} {sel!r}: not a valid CSS selector")
            if key == "present":
                return (n > 0, f"{sel!r} not present in #proto-frame (matched 0)")
            return (n == 0, f"{sel!r} present in #proto-frame (matched {n}) but expected absent")
    return (False, f"unknown expect key(s): {list(exp.keys())}")


def _apply_role(page, role_id):
    """Drive the shell's setProtoRole seam. Returns (ok, detail).

    Set EXPLICITLY before every scenario, never inherited. The shell's pbResetSandbox() clears
    the screen, history, inputs and toasts but NOT state.activeRole, so a scenario that follows a
    role switch would otherwise silently run as the previous role — the order-dependence this
    whole change exists to remove. Setting it every time is correct both before and after the
    shell learns to reset it.
    """
    if role_id is None:
        return (True, "")
    if _eval(page, "() => typeof setProtoRole") != "function":
        return (False, "setProtoRole seam not found — cannot run per-role")
    _eval(page, "(id) => setProtoRole(id)", role_id)
    page.wait_for_timeout(60)
    return (True, "")


def _apply_seed(page, seed):
    """Apply a scenario's `seed` through the shell's scenario seam. Returns (ok, detail).

    A seed names a data scenario the project authored. It is reported when it cannot be applied
    rather than ignored: the real project authors `seed` on every test block, and a silently
    discarded authored field is exactly the defect this change exists to fix.
    """
    if not seed:
        return (True, "")
    # A seed the project DECLARED (meta.demo.seeds) goes through the shell's own setter, as the Run
    # section does. pbSetSeed answers false for any other id, which falls through to the project's seam.
    if _eval(page, "(s) => (typeof pbSetSeed === 'function') ? pbSetSeed(s) === true : false", seed):
        page.wait_for_timeout(120)
        return (True, "")
    fn = _eval(page,
        "() => (typeof pbScenarioSwitch === 'function') ? 'pbScenarioSwitch'"
        " : (typeof pbApplyScenario === 'function') ? 'pbApplyScenario' : null")
    if not fn:
        return (False, f"seed {seed!r} declared but the shell exposes no scenario seam "
                       f"(pbScenarioSwitch / pbApplyScenario) — seed NOT applied")
    _eval(page, "([f, s]) => window[f](s)", [fn, seed])
    page.wait_for_timeout(120)
    return (True, "")


def _first_line(exc):
    return (str(exc).splitlines() or [type(exc).__name__])[0][:200]


def _apply_entry(page, entry):
    """Start the scenario from a declared entry point (`test.entry`) through the shell's pbApplyEntry.
    Returns (ok, detail); an entry the project doesn't declare is a reason, never a crash."""
    if not entry:
        return (True, "")
    if _eval(page, "() => typeof pbApplyEntry") != "function":
        return (False, f"entry {entry!r} declared but the shell has no pbApplyEntry — entry NOT applied")
    if _eval(page, "(id) => pbApplyEntry(id)", entry) is not True:
        return (False, f"unknown entry {entry!r} — not in meta.demo.entries")
    page.wait_for_timeout(60)
    return (True, "")


def _apply_persona(page, persona):
    """Sign in as a person (`test.persona`) through pbSetPersona. Returns (ok, detail)."""
    if not persona:
        return (True, "")
    if _eval(page, "() => typeof pbSetPersona") != "function":
        return (False, f"persona {persona!r} declared but the shell has no pbSetPersona — persona NOT applied")
    if _eval(page, "(id) => pbSetPersona(id)", persona) is not True:
        return (False, f"unknown persona {persona!r} — not in meta.personas")
    page.wait_for_timeout(60)
    return (True, "")


def _run_scenario(page, console_errors, test, role_id=None):
    """Drive one scenario's test block; return (status, detail). A page that keeps navigating under the
    check, or will not answer, is `blocked` with the reason — the run goes on to the next scenario."""
    try:
        return _run_scenario_body(page, console_errors, test, role_id)
    except _Blocked as e:
        return ("blocked", str(e))
    except Exception as e:                                           # noqa: BLE001
        if type(e).__name__ == "TimeoutError":
            return ("blocked", "timed out: " + (str(e).splitlines() or ["timeout"])[0][:160])
        raise


def _run_scenario_body(page, console_errors, test, role_id=None):
    del console_errors[:]
    # Fresh sandbox + toast buffer before each scenario.
    reset_js = "() => { if (typeof pbResetSandbox === 'function') pbResetSandbox(); window.__pbToasts = []; }"
    try:
        _eval(page, reset_js)
    except Exception as e:                                           # noqa: BLE001
        if isinstance(e, _Blocked) or type(e).__name__ == "TimeoutError":
            raise
        # The previous scenario left the page on an entry whose screen throws, and Reset returns to the
        # active entry. Drop it so Reset goes to the default one, instead of failing every scenario after.
        try:
            _eval(page, "() => { if (typeof state !== 'undefined' && state) state.activeEntry = null; }")
            _eval(page, reset_js)
        except Exception as e2:                                      # noqa: BLE001
            if isinstance(e2, _Blocked) or type(e2).__name__ == "TimeoutError":
                raise
            return ("fail", "the sandbox could not be reset: " + _first_line(e2))
    # The order the shell's Run section uses: entry, role, persona, seed, start.
    try:
        ok, detail = _apply_entry(page, test.get("entry"))
    except Exception as e:                                           # noqa: BLE001
        if isinstance(e, _Blocked) or type(e).__name__ == "TimeoutError":
            raise
        return ("fail", f"starting from entry {test.get('entry')!r} threw: " + _first_line(e))
    if not ok:
        return ("blocked", detail)
    ok, detail = _apply_role(page, role_id)
    if not ok:
        return ("skip", detail)
    try:
        ok, detail = _apply_persona(page, test.get("persona"))
    except Exception as e:                                           # noqa: BLE001
        if isinstance(e, _Blocked) or type(e).__name__ == "TimeoutError":
            raise
        return ("fail", f"signing in as {test.get('persona')!r} threw: " + _first_line(e))
    if not ok:
        return ("blocked", detail)
    ok, detail = _apply_seed(page, test.get("seed"))
    if not ok:
        return ("fail", detail)
    start = test.get("start")
    if start:
        _eval(page, "(id) => { if (typeof setProtoScreen === 'function') setProtoScreen(id); }", start)
        page.wait_for_timeout(60)
    for step in (test.get("steps") or []):
        if not isinstance(step, dict) or not step.get("do"):
            return ("fail", f"malformed step: {step!r}")
        res = _eval(page, _STEP_JS, step, again=False)
        if not res.get("ok"):
            return ("fail", f"step {step!r} failed: {res.get('detail')}")
        page.wait_for_timeout(120)
    page.wait_for_timeout(200)  # settle redirect timers / toast animation
    for exp in (test.get("expect") or []):
        ok, detail = _check_expect(page, exp, console_errors)
        if not ok:
            return ("fail", f"expect {exp!r} failed: {detail}")
    return ("pass", "all expectations met")


# ─────────────────────────────────────────────────────────────────────────────
# Modes
# ─────────────────────────────────────────────────────────────────────────────
def _scenario_screens(test):
    """Every screen a scenario actually exercises: where it starts, where it navigates, and
    every screen it asserts on. That set — not the whole project — is what its verdict depends
    on, so an edit elsewhere must not mark it stale."""
    out = set()
    if isinstance(test.get("start"), str):
        out.add(test["start"])
    for step in (test.get("steps") or []):
        if isinstance(step, dict) and step.get("do") in ("nav", "go") and isinstance(step.get("target"), str):
            out.add(step["target"])
    for exp in (test.get("expect") or []):
        if isinstance(exp, dict) and isinstance(exp.get("screen"), str):
            out.add(exp["screen"])
    return sorted(out)


def _body_hashes(reg_path):
    """{item id: digest} from logic_extract — the same derivation the shell is handed, so the
    two cannot disagree about what "changed" means. Fails OPEN: no extractor, no digests, and
    the verdict is written exactly as it was before this existed."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import logic_extract
        return logic_extract.extract(os.path.dirname(os.path.abspath(reg_path)) or ".").get("itemHash") or {}
    except Exception as exc:                                        # noqa: BLE001
        print("test_run: input digests skipped (%s: %s)" % (type(exc).__name__, exc))
        return {}


def _scenario_inputs(test, body_hash):
    return {sid: body_hash[sid] for sid in _scenario_screens(test) if sid in body_hash}


def _scenario_is_stale(sc, test, body_hash):
    """True when the scenario has no result, its last result failed or was blocked (unchanged inputs
    do not make that verdict current: it is the thing to re-run), or its recorded input digests
    differ from the current ones for any screen it touches (the same test report.py and the shell
    apply). With no digests available nothing can be compared, so only a missing, failed or blocked
    result counts."""
    lr = sc.get("lastResult")
    if not isinstance(lr, dict):
        return True
    if str(lr.get("status") or lr.get("result") or "").strip().lower() in ("fail", "blocked"):
        return True
    if not body_hash:
        return False
    now = _scenario_inputs(test, body_hash)
    recorded = lr.get("inputs")
    if not isinstance(recorded, dict) or not recorded:
        return bool(now)                        # verdict predates input digests: re-run records them
    return any(now.get(k) not in (None, v) for k, v in recorded.items()) or any(k not in recorded for k in now)


def select_scenarios(reg, body_hash, story_filter=None, stale=False, screen=None):
    """Pure selection for --functional: [(story, scenario, test)] after --story, --screen <id>
    (scenarios touching that screen) and --stale (no result, last result fail or blocked, or an
    input digest changed)."""
    out = []
    for (story, sc, test) in _iter_test_scenarios(reg, story_filter):
        if screen and screen not in _scenario_screens(test):
            continue
        if stale and not _scenario_is_stale(sc, test, body_hash):
            continue
        out.append((story, sc, test))
    return out


def run_functional(reg_path, story_filter, json_out, attach=None, isolated=False, stale=False, screen=None):
    code, payload = _functional(reg_path, story_filter, _Session(reg_path, attach, isolated),
                                stale=stale, screen=screen)
    if json_out:
        _write_json(json_out, payload)
    sys.exit(code)


def _functional(reg_path, story_filter, sess, stale=False, screen=None):
    """--functional as a function: (exit code, the JSON this mode writes). `sess` is the _Session
    that supplies the page — its own, or the one `--all` shares."""
    reg = _load_json(reg_path)
    body_hash = _body_hashes(reg_path)
    tests = select_scenarios(reg, body_hash, story_filter, stale, screen)
    if not tests and (stale or screen) and list(_iter_test_scenarios(reg, story_filter)):
        note = "0 scenarios selected (nothing stale)"       # no browser is launched
        print(note)
        return 0, {"mode": "functional", "scenarios": [], "summary": note}
    if not tests:
        note = ("no scenarios match --story %r" % story_filter) if story_filter else "no functional test blocks"
        return (_verdict([], "test_run.py --functional", f"{note} — {reg_path}"),
                {"mode": "functional", "scenarios": [], "summary": note})

    findings, results = [], []
    key_of = {id(sc): key for key, sc, _t in _scenario_keys(reg)}
    verdicts = {}                       # scenario key -> (test that ran, lastResult); saved after the run
    with sess as srv:
        browser, page, cerr = srv.open_page()
        _eval(page, _TOAST_OBS_JS)
        roles = (reg.get("meta") or {}).get("roles") or []
        fallback = _default_role_id(reg, roles)
        for (story, sc, test) in tests:
            title = sc.get("text") or story.get("title") or "(scenario)"
            # D-27: honour test.roles — run the scenario once per declared role. The field is
            # already authored on real projects and was being discarded, so every scenario ran
            # as whatever role happened to be active and reported `pass` for an unknown one.
            want = [r for r in (test.get("roles") or []) if isinstance(r, str)]
            if not want:
                # A scenario that starts from an entry runs AS that entry's role: the default role set on
                # top of it would undo the entry. (`None` = set no role; the label below names the one in force.)
                want = [None] if test.get("entry") else [fallback]
            per_role = []
            for want_rid in want:
                rid = want_rid if want_rid is not None else _demo_role_label(reg, test, fallback)
                status, detail = _run_scenario(page, cerr, test, role_id=want_rid)
                per_role.append({"role": rid, "status": status, "detail": detail})
                results.append({"story": story.get("title"), "scenario": title,
                                "role": rid, "status": status, "detail": detail})
                if status == "fail":
                    findings.append(Finding(
                        ERROR, "T-FUNC",
                        f"flow.stories[{story.get('title')!r}] scenario {title!r} "
                        f"as role {rid!r}", detail))
                elif status == "blocked":
                    findings.append(Finding(
                        WARN, "T-FUNC",
                        f"flow.stories[{story.get('title')!r}] scenario {title!r} "
                        f"as role {rid!r}", "blocked: " + detail))
            # lastResult records WHICH role produced the verdict; a scenario is only `pass`
            # when every declared role passes.
            worst = ("fail" if any(r["status"] == "fail" for r in per_role)
                     else "blocked" if any(r["status"] == "blocked" for r in per_role)
                     else "skip" if any(r["status"] == "skip" for r in per_role) else "pass")
            verdicts[key_of[id(sc)]] = (test, {
                "status": worst, "ranAt": _now_z(),
                "detail": "; ".join(f"{r['role']}: {r['status']}" for r in per_role),
                "roles": per_role,
                # WHAT THIS VERDICT WAS COMPUTED FROM. Without it a `pass` is undated
                # evidence: on the reference project three scenarios read "passing" after
                # 141 of 141 render bodies had changed underneath them. The shell compares
                # these against the live digests and shows a stale verdict as stale.
                "inputs": _scenario_inputs(test, body_hash),
            })
        browser.close()

    # Persist the verdicts (read by the UX-tab glyph) — now, after the run, under the registry lock.
    try:
        saved, skipped = _save_verdicts(reg_path, verdicts)
        if skipped:
            findings.append(Finding(
                WARN, "T-WRITE", reg_path,
                f"{len(skipped)} verdict(s) not saved — the scenario or its test block changed while the "
                f"run was in progress; re-run to record it"))
    except pbslice.RegistryLocked as e:
        findings.append(Finding(WARN, "T-WRITE", reg_path, f"lastResult verdicts NOT saved — {e}"))
    passed = sum(1 for r in results if r["status"] == "pass")
    code = _verdict(findings, "test_run.py --functional",
                    f"{passed}/{len(results)} scenario(s) passed — {reg_path}")
    return code, {"mode": "functional", "passed": passed, "total": len(results),
                  "scenarios": results, "findings": _findings_json(findings)}


def _demo_role_label(reg, test, fallback=None):
    """The role a scenario runs as when it sets none itself: the role of the entry it starts from, else of
    the person it signs in as, else `fallback`. Only a label for the verdict — the shell decides the role."""
    meta = reg.get("meta") or {}
    ent = next((e for e in ((meta.get("demo") or {}).get("entries") or [])
                if isinstance(e, dict) and e.get("id") == test.get("entry")), None) if test.get("entry") else None
    if ent and ent.get("role"):
        return ent["role"]
    per = next((p for p in (meta.get("personas") or [])
                if isinstance(p, dict) and p.get("id") == test.get("persona")), None) if test.get("persona") else None
    if per and per.get("role"):
        return per["role"]
    return fallback


def _default_role_id(reg, roles):
    m = reg.get("meta") or {}
    dr = m.get("defaultRole")
    if dr and any(r.get("id") == dr for r in roles):
        return dr
    non_admin = next((r for r in roles if not r.get("isAdmin")), None)
    if non_admin:
        return non_admin.get("id")
    return roles[0].get("id") if roles else None


# ─────────────────────────────────────────────────────────────────────────────
# Demo model (v2.5) — the permission matrix, data-can controls and entry points.
# Contract: prototype-builder.md -> "Demo model". Every check below runs only when the project
# declares the thing it checks (meta.permissions · meta.demo.entries); a project without them
# gets no new check, no new finding and no new line of output.
# ─────────────────────────────────────────────────────────────────────────────
_UNNAMED_CAP = "__pb_unnamed_capability__"      # no matrix row names it: the first level, by the contract
_UNKNOWN_LEVEL = "__pb_unknown_level__"
_PERM_MAX_FINDINGS = 25                          # per role and kind; the rest are counted, not listed


def _perm_expected(reg, role_id, cap, min_level):
    """What pbCan(cap, min_level) must answer for `role_id`, computed from the matrix in Python per the
    contract: true with no permissions / roles / levels declared and for an isAdmin role; `min_level`
    omitted (None) = the lowest level above the first; an unknown `min_level` is false; a capability a
    role's row doesn't name is at the first level."""
    meta = reg.get("meta") or {}
    perms, roles = meta.get("permissions"), meta.get("roles") or []
    levels = perms.get("levels") if isinstance(perms, dict) else None
    if not isinstance(levels, list) or not levels or not roles:
        return True
    role = next((r for r in roles if isinstance(r, dict) and r.get("id") == role_id), None)
    if role and role.get("isAdmin"):
        return True
    if min_level is None or min_level == "":
        need = 1
    else:
        need = levels.index(min_level) if min_level in levels else -1
    if need < 0 or need >= len(levels):
        return False
    row = (perms.get("matrix") or {}).get(role_id)
    have = levels.index(row[cap]) if isinstance(row, dict) and cap in row and row[cap] in levels else 0
    return have >= need


def _perm_capabilities(reg):
    """Every capability some matrix row names, in first-seen order."""
    out = []
    matrix = ((reg.get("meta") or {}).get("permissions") or {}).get("matrix") or {}
    for row in (matrix.values() if isinstance(matrix, dict) else []):
        for cap in (row.keys() if isinstance(row, dict) else []):
            if cap not in out:
                out.append(cap)
    return out


def _split_can(raw, levels):
    """data-can="<capability>[:<level>]" -> (capability, level or None), split the way the shell splits it:
    on the LAST colon, and only when what follows is a declared level."""
    k = raw.rfind(":")
    if k > 0 and raw[k + 1:] in levels:
        return raw[:k], raw[k + 1:]
    return raw, None


_PERM_PROBE_JS = r"""(arg) => {
  const out = [];
  arg.caps.forEach(function (cap) {
    out.push([cap, null, pbCan(cap)]);
    arg.levels.concat([arg.unknown]).forEach(function (lv) { out.push([cap, lv, pbCan(cap, lv)]); });
  });
  return out;
}"""

_CAN_CONTROLS_JS = r"""() => {
  const out = [];
  document.querySelectorAll('.proto-screen [data-can]').forEach(function (el) {
    const cs = getComputedStyle(el);
    const roles = el.getAttribute('data-roles');
    out.push({
      raw: el.getAttribute('data-can') || '',
      mode: el.getAttribute('data-can-mode') === 'disable' ? 'disable' : 'hide',
      mark: el.getAttribute('data-pb-can'),
      testid: el.getAttribute('data-testid'),
      tag: el.tagName.toLowerCase(),
      // not visible: no box at all, or hidden by any ancestor, or visibility:hidden
      hidden: cs.display === 'none' || cs.visibility === 'hidden' || el.getClientRects().length === 0,
      ownNone: cs.display === 'none',
      disabled: el.hasAttribute('disabled') || el.getAttribute('aria-disabled') === 'true',
      roles: roles === null ? null : roles.split(/\s+/).filter(Boolean)
    });
  });
  return out;
}"""

_ENTRY_STATE_JS = r"""() => ({
  screen: (typeof state !== 'undefined' && state) ? state.protoScreenId : null,
  role: typeof pbRole === 'function' ? pbRole() : null,
  person: (typeof pbPersona === 'function' && pbPersona()) ? pbPersona().id : null,
  seed: typeof pbSeed === 'function' ? pbSeed() : null,
  entry: (typeof pbEntry === 'function' && pbEntry()) ? pbEntry().id : null,
  empty: !document.getElementById('proto-frame') || !(document.getElementById('proto-frame').textContent || '').trim()
})"""


def _real_errors(errs):
    """Console errors that are the page's own. The one message forgiven is the integrity refusal of the
    Mermaid CDN script when a test stubs the CDN with an empty body (tests/e2e_smoke.py:
    real_console_error) — the stub's doing. With the live CDN it never occurs."""
    return [e for e in errs if not ("integrity" in e and "mermaid" in e)]


def _cap_findings(findings, where_prefix, role_id, kind_findings):
    """Append kind_findings to findings, at most _PERM_MAX_FINDINGS, and say how many were left out."""
    findings.extend(kind_findings[:_PERM_MAX_FINDINGS])
    extra = len(kind_findings) - _PERM_MAX_FINDINGS
    if extra > 0:
        findings.append(Finding(ERROR, "T-PERM", f"role {role_id!r} {where_prefix}",
                                f"…and {extra} more mismatch(es) of the same kind not listed"))


def _perm_probe_findings(page, reg, rid):
    """pbCan against the matrix for one role (already active): every capability in the matrix, plus one
    nothing names, at every level, with the level omitted and with an unknown one.
    Returns (probe count, [Finding])."""
    perms = (reg.get("meta") or {}).get("permissions") or {}
    levels = [lv for lv in (perms.get("levels") or []) if isinstance(lv, str)]
    caps = [c for c in _perm_capabilities(reg) if isinstance(c, str)] + [_UNNAMED_CAP]
    got = _eval(page, _PERM_PROBE_JS, {"caps": caps, "levels": levels, "unknown": _UNKNOWN_LEVEL})
    bad = []
    for cap, lv, answer in got:
        exp = _perm_expected(reg, rid, cap, lv)
        if answer is not exp:
            shown_cap = "(a capability no row names)" if cap == _UNNAMED_CAP else cap
            shown_lv = "(omitted)" if lv is None else ("(unknown level)" if lv == _UNKNOWN_LEVEL else lv)
            bad.append(Finding(ERROR, "T-PERM",
                               f"role {rid!r} capability {shown_cap!r} level {shown_lv!r}",
                               f"pbCan returned {answer!r}, the matrix says {exp!r} (expected {exp!r}, got {answer!r})"))
    out = []
    _cap_findings(out, "pbCan", rid, bad)
    return len(got), out


def _perm_control_findings(page, reg, rid, sid):
    """Every [data-can] control on the screen as first rendered, against the matrix, for the active role.
    not allowed + hide -> not visible · not allowed + disable -> disabled · allowed -> neither (what the
    shell took leaves a data-pb-can mark; a hide that data-roles explains is not counted).
    Returns (control count, [Finding])."""
    meta = reg.get("meta") or {}
    levels = [lv for lv in ((meta.get("permissions") or {}).get("levels") or []) if isinstance(lv, str)]
    admin = any(isinstance(r, dict) and r.get("id") == rid and r.get("isAdmin") for r in (meta.get("roles") or []))
    controls = _eval(page, _CAN_CONTROLS_JS)
    bad = []
    for c in controls:
        cap, lv = _split_can(c["raw"], levels)
        allowed = _perm_expected(reg, rid, cap, lv)
        name = "%s[%s]" % (c["tag"], c["testid"] and "data-testid=" + c["testid"] or "data-can=" + c["raw"])
        want = got = None
        if not allowed and c["mode"] == "hide":
            if not c["hidden"]:
                want, got = "not visible", "visible"
        elif not allowed:
            if not c["disabled"]:
                want, got = "disabled", "enabled"
        else:
            by_roles = bool(c["roles"]) and not admin and rid not in c["roles"]
            if c["mark"] == "hid" or (c["mode"] == "hide" and c["ownNone"] and not by_roles):
                want, got = "neither hidden nor disabled", "hidden"
            elif c["mark"] == "off":
                want, got = "neither hidden nor disabled", "disabled"
        if want:
            bad.append(Finding(ERROR, "T-PERM", f"role {rid!r} screen {sid!r} control {name}",
                               f"data-can={c['raw']!r} ({c['mode']} mode): the matrix gives {rid!r} "
                               f"{'access' if allowed else 'no access'} to {cap!r}"
                               f"{' at ' + repr(lv) if lv else ''}, so the control should be {want}, "
                               f"but it is {got} (expected {want}, got {got})"))
    out = []
    _cap_findings(out, f"screen {sid!r} controls", rid, bad)
    return len(controls), out


def _entry_state_findings(entry, state, reg, where, via):
    """Compare the shell's state with what an entry declares. `via` names how it was opened."""
    meta = reg.get("meta") or {}
    out = []

    def bad(msg):
        out.append(Finding(ERROR, "T-ENTRY", where, msg))
    if state.get("entry") != entry.get("id"):
        bad(f"{via}: the active entry is {state.get('entry')!r}, expected {entry.get('id')!r}")
    want_screen = entry.get("screen")
    if state.get("screen") != want_screen:
        scr = next((s for s in (reg.get("screens") or []) if isinstance(s, dict) and s.get("id") == want_screen), None)
        role = entry.get("role")
        why = ""
        if scr is None:
            why = f" — screen {want_screen!r} is not in the registry"
        elif scr.get("roles") and role not in scr["roles"]:
            admin = any(isinstance(r, dict) and r.get("id") == role and r.get("isAdmin") for r in (meta.get("roles") or []))
            if not admin:
                why = (f" — role {role!r} cannot see {want_screen!r}, so the shell fell back to the permitted "
                       f"screen (lint R-ENTRY should have caught this)")
        bad(f"{via}: opened on screen {state.get('screen')!r}, expected {want_screen!r}{why}")
    if entry.get("role") and (meta.get("roles") or []) and state.get("role") != entry["role"]:
        bad(f"{via}: role {state.get('role')!r} is active, expected {entry['role']!r}")
    if entry.get("persona") and state.get("person") != entry["persona"]:
        bad(f"{via}: person {state.get('person')!r} is active, expected {entry['persona']!r}")
    if entry.get("seed") and state.get("seed") != entry["seed"]:
        bad(f"{via}: seed {state.get('seed')!r} is active, expected {entry['seed']!r}")
    if state.get("empty"):
        bad(f"{via}: the screen rendered nothing")
    return out


def _entry_findings(page, cerr, browser, base_url, reg):
    """Open every declared entry through pbApplyEntry on `page`, then load `?entry=<id>` fresh for the
    default entry and one other. Returns ([Finding], the JSON block for the entries check)."""
    import urllib.parse
    entries, seen = [], set()
    for e in (((reg.get("meta") or {}).get("demo") or {}).get("entries") or []):
        if isinstance(e, dict) and e.get("id") is not None and e.get("id") not in seen:
            seen.add(e["id"])                       # the shell keeps the first of a duplicate id
            entries.append(e)
    findings, applied, fresh = [], [], []
    dflt = next((e for e in entries if e.get("default")), entries[0] if entries else None)

    for e in entries:
        where = f"entry {e['id']!r}"
        # pbApplyEntry sets screen, role, person, seed and a clean history itself, so an entry opened after
        # another (or after a broken one) starts from the same state as one opened first: no reset between.
        try:
            del cerr[:]
            ok = _eval(page, "(id) => (typeof pbApplyEntry === 'function') ? pbApplyEntry(id) : null", e["id"])
        except Exception as exc:                                    # noqa: BLE001 — a body that throws on this entry
            findings.append(Finding(ERROR, "T-ENTRY", where,
                                    "opening the entry threw: " + (str(exc).splitlines() or [type(exc).__name__])[0][:200]))
            applied.append({"id": e["id"], "ok": False})
            continue
        page.wait_for_timeout(80)
        if ok is not True:
            findings.append(Finding(ERROR, "T-ENTRY", where,
                                    "pbApplyEntry is missing in the shell" if ok is None
                                    else "pbApplyEntry refused a declared entry (returned false)"))
            applied.append({"id": e["id"], "ok": False})
            continue
        n0 = len(findings)
        findings.extend(_entry_state_findings(e, _eval(page, _ENTRY_STATE_JS), reg, where, "opened by pbApplyEntry"))
        errs = _real_errors(cerr)
        if errs:
            findings.append(Finding(ERROR, "T-ENTRY", where, f"console error(s) opening the entry: {errs[:3]}"))
        applied.append({"id": e["id"], "ok": len(findings) == n0})

    loads = []
    if dflt is not None:
        loads.append(dflt)
        other = next((e for e in entries if e is not dflt), None)
        if other is not None:
            loads.append(other)
    for e in loads:
        where = f"entry {e['id']!r}"
        # Not _prep_page: a page that will not load with THIS entry is a finding about the entry, not "cannot run".
        page2, cerr2 = browser.new_page(), []
        page2.on("console", lambda m, buf=cerr2: buf.append(m.text) if m.type == "error" else None)
        page2.on("pageerror", lambda x, buf=cerr2: buf.append(str(x)))
        try:
            try:
                page2.goto(base_url + "?entry=" + urllib.parse.quote(str(e["id"]), safe=""), wait_until="domcontentloaded")
                page2.wait_for_selector("#proto-frame", timeout=10000)
            except Exception as exc:                                # noqa: BLE001
                findings.append(Finding(ERROR, "T-ENTRY", where,
                                        "?entry= on a fresh load: the page did not load (%s); console error(s): %s"
                                        % (_first_line(exc), _real_errors(cerr2)[:3])))
                fresh.append({"id": e["id"], "default": e is dflt, "ok": False})
                continue
            page2.wait_for_timeout(120)
            n0 = len(findings)
            findings.extend(_entry_state_findings(e, _eval(page2, _ENTRY_STATE_JS), reg, where, "?entry= on a fresh load"))
            errs = _real_errors(cerr2)
            if errs:
                findings.append(Finding(ERROR, "T-ENTRY", where, f"console error(s) loading ?entry=: {errs[:3]}"))
            fresh.append({"id": e["id"], "default": e is dflt, "ok": len(findings) == n0})
        finally:
            page2.close()
    return findings, {"entries": len(entries), "opened": applied, "freshLoads": fresh}


def run_roles(reg_path, json_out, attach=None, isolated=False):
    code, payload = _roles(reg_path, _Session(reg_path, attach, isolated))
    if json_out:
        _write_json(json_out, payload)
    sys.exit(code)


def _roles(reg_path, sess):
    """--roles as a function: (exit code, the JSON this mode writes)."""
    reg = _load_json(reg_path)
    meta = reg.get("meta") or {}
    roles = meta.get("roles") or []
    # The demo-model checks (v2.5) apply only to a project that declares the thing they check.
    perms = meta.get("permissions")
    has_perms = (isinstance(perms, dict) and isinstance(perms.get("matrix"), dict) and bool(roles)
                 and isinstance(perms.get("levels"), list) and bool(perms.get("levels")))
    has_entries = any(isinstance(e, dict) and e.get("id") is not None
                      for e in ((meta.get("demo") or {}).get("entries") or []))
    if not roles and not has_entries:
        return (_verdict([], "test_run.py --roles", f"no meta.roles — role gating not applicable — {reg_path}"),
                {"mode": "roles", "note": "no meta.roles"})

    screens = reg.get("screens") or []
    findings, checked, ran = [], [], []
    perm_stats, entry_block = None, None
    with sess as srv:
        browser, page, cerr = srv.open_page()
        if page.evaluate("() => typeof setProtoRole") != "function":
            findings.append(Finding(
                WARN, "T-ROLE-SEAM", "shell",
                "setProtoRole seam not found — cannot verify role gating"))
        else:
            can_seam = has_perms and page.evaluate("() => typeof pbCan") == "function"
            if has_perms and not can_seam:
                findings.append(Finding(WARN, "T-PERM", "shell",
                                        "pbCan seam not found — cannot verify the permission matrix"))
            if can_seam:
                perm_stats = {"roles": len(roles), "capabilities": len(_perm_capabilities(reg)),
                              "levels": len(perms["levels"]), "probes": 0, "controls": 0, "views": 0,
                              "mismatches": 0, "ms": 0}
            perm_secs = 0.0                  # time spent in the added checks only, not in the navigation they share
            for role in roles:
                rid = role.get("id")
                admin = bool(role.get("isAdmin"))
                if can_seam:
                    # the same start for every role: nothing the previous role did carries over
                    page.evaluate("() => { if (typeof pbResetSandbox === 'function') pbResetSandbox(); }")
                page.evaluate("(id) => setProtoRole(id)", rid)
                page.wait_for_timeout(60)
                if can_seam:
                    t0 = time.perf_counter()
                    try:
                        n, pf = _perm_probe_findings(page, reg, rid)
                        perm_stats["probes"] += n
                        findings.extend(pf)
                    except Exception as exc:                        # noqa: BLE001 — a pbCan that throws
                        findings.append(Finding(ERROR, "T-PERM", f"role {rid!r} pbCan",
                                                "pbCan could not be asked: " + (str(exc).splitlines() or [type(exc).__name__])[0][:200]))
                    perm_secs += time.perf_counter() - t0
                for s in screens:
                    if not isinstance(s, dict):
                        continue
                    sid = s.get("id")
                    sroles = s.get("roles")
                    permitted = admin or not sroles or (rid in sroles)
                    page.evaluate("(id) => { if (typeof setProtoScreen==='function') setProtoScreen(id); }", sid)
                    page.wait_for_timeout(40)
                    cur = page.evaluate("() => (typeof state!=='undefined' && state) ? state.protoScreenId : null")
                    shown = (cur == sid)
                    if permitted and not shown:
                        findings.append(Finding(
                            ERROR, "T-ROLE-SCREEN", f"role {rid!r} screen {sid!r}",
                            f"role should see this screen but navigation fell back to {cur!r}"))
                    if (not permitted) and shown:
                        findings.append(Finding(
                            ERROR, "T-ROLE-SCREEN", f"role {rid!r} screen {sid!r}",
                            "screen gated to other roles is reachable (leak)"))
                    if shown and can_seam:
                        t0 = time.perf_counter()
                        try:
                            n, cf = _perm_control_findings(page, reg, rid, sid)
                            perm_stats["controls"] += n
                            perm_stats["views"] += 1
                            findings.extend(cf)
                        except Exception as exc:                    # noqa: BLE001
                            findings.append(Finding(ERROR, "T-PERM", f"role {rid!r} screen {sid!r}",
                                                    "data-can controls could not be read: "
                                                    + (str(exc).splitlines() or [type(exc).__name__])[0][:200]))
                        perm_secs += time.perf_counter() - t0
                    if shown:
                        g = page.evaluate(_GATE_JS, {"rid": rid, "admin": admin})
                        if (not admin) and g["leaks"] > 0:
                            findings.append(Finding(
                                ERROR, "T-ROLE-EL", f"role {rid!r} screen {sid!r}",
                                f"{g['leaks']} element(s) gated to other roles are visible (leak)"))
                        if admin and g["hiddenForAdmin"] > 0:
                            findings.append(Finding(
                                ERROR, "T-ROLE-EL", f"role {rid!r} screen {sid!r}",
                                f"{g['hiddenForAdmin']} data-roles element(s) hidden despite admin bypass"))
                        checked.append({"role": rid, "screen": sid, "gatedEls": g["total"]})

            # D-27: --roles RUNS the authored scenarios per role. Visibility sampling above
            # answers "is a data-roles element hidden"; it cannot answer "does this role's
            # flow work", and a role-gated write control carries no data-roles attribute at
            # all — the render body omits it. Running the scenarios is the only way to see
            # that. `present`/`absent` expects are what a scenario uses to assert it.
            for (story, sc, test) in _iter_test_scenarios(reg, None):
                title = sc.get("text") or story.get("title") or "(scenario)"
                want = [r for r in (test.get("roles") or []) if isinstance(r, str)]
                if not want:
                    # A scenario that names its own start (an entry, a person) runs once, as that role;
                    # once per role would set the role over the very thing it starts from.
                    want = [None] if (test.get("entry") or test.get("persona")) else [r.get("id") for r in roles]
                for want_rid in want:
                    rid = want_rid if want_rid is not None else _demo_role_label(reg, test)
                    status, detail = _run_scenario(page, cerr, test, role_id=want_rid)
                    ran.append({"scenario": title, "role": rid, "status": status})
                    if status == "fail":
                        findings.append(Finding(
                            ERROR, "T-ROLE-FUNC",
                            f"scenario {title!r} as role {rid!r}", detail))
                    elif status == "blocked" and (test.get("entry") or test.get("persona")):
                        findings.append(Finding(
                            WARN, "T-ROLE-FUNC",
                            f"scenario {title!r} as role {rid!r}", "blocked: " + detail))

            if can_seam:
                perm_stats["mismatches"] = sum(1 for f in findings if f.code == "T-PERM")
                perm_stats["ms"] = int(perm_secs * 1000)
            if has_entries:
                t0 = time.perf_counter()
                ent_findings, entry_block = _entry_findings(page, cerr, browser, srv.url, reg)
                findings.extend(ent_findings)
                entry_block["mismatches"] = len(ent_findings)
                entry_block["ms"] = int((time.perf_counter() - t0) * 1000)
        browser.close()

    # One summary line for each new check, printed only when it ran.
    if perm_stats is not None:
        print("permissions: %d role(s) x %d capability(ies) x %d level(s) = %d pbCan answer(s), "
              "%d data-can control(s) on %d screen view(s) checked against the matrix — %d mismatch(es)"
              % (perm_stats["roles"], perm_stats["capabilities"], perm_stats["levels"], perm_stats["probes"],
                 perm_stats["controls"], perm_stats["views"], perm_stats["mismatches"]))
    if entry_block is not None:
        print("entries: %d entry(ies) opened, %d fresh ?entry= load(s) — %d mismatch(es)"
              % (entry_block["entries"], len(entry_block["freshLoads"]), entry_block["mismatches"]))

    code = _verdict(findings, "test_run.py --roles",
                    f"role gating verified across {len(roles)} role(s); "
                    f"{len(ran)} scenario run(s) — {reg_path}")
    payload = {"mode": "roles", "roles": len(roles), "checked": checked,
               "scenarios": ran, "findings": _findings_json(findings)}
    if perm_stats is not None:                      # additive: present only when the check ran
        payload["permissions"] = perm_stats
    if entry_block is not None:
        payload["entries"] = entry_block
    return code, payload


def _check_health(url):
    """(ok, detail): GET / == 200 and /__pb_events opens a text/event-stream."""
    try:
        with urllib.request.urlopen(url, timeout=8) as r:
            if r.status != 200:
                return (False, f"GET / returned {r.status}")
    except Exception as e:
        return (False, f"GET / failed: {e}")
    ev = url.rstrip("/") + "/__pb_events"
    try:
        resp = urllib.request.urlopen(ev, timeout=8)
        try:
            status = resp.status
            ctype = resp.headers.get_content_type()
        finally:
            resp.close()
        if status != 200:
            return (False, f"/__pb_events returned {status}")
        if ctype != "text/event-stream":
            return (False, f"/__pb_events content-type {ctype!r} is not text/event-stream")
    except Exception as e:
        return (False, f"/__pb_events failed: {e}")
    return (True, "server healthy (GET / 200, /__pb_events SSE)")


def run_server(reg_path, json_out, attach=None, isolated=False):
    code, payload = _server(reg_path, _Session(reg_path, attach, isolated))
    if json_out:
        _write_json(json_out, payload)
    sys.exit(code)


def _server(reg_path, sess):
    """--server as a function: (exit code, the JSON this mode writes)."""
    reg = _load_json(reg_path)
    base_dir = os.path.dirname(os.path.abspath(reg_path))
    screens = reg.get("screens") or []
    roles = ((reg.get("meta") or {}).get("roles")) or []
    admin = next((r for r in roles if r.get("isAdmin")), None)
    default_role = _default_role_id(reg, roles)

    findings = list(reachability_findings(reg, base_dir))  # static, browserless
    health = {}
    with sess as srv:
        ok, detail = _check_health(srv.url)
        health = {"ok": ok, "detail": detail}
        if not ok:
            findings.append(Finding(ERROR, "T-SERVE", "server", detail))

        browser, page, cerr = srv.open_page()
        has_role_seam = page.evaluate("() => typeof setProtoRole") == "function"
        if admin and has_role_seam:
            page.evaluate("(id) => setProtoRole(id)", admin.get("id"))  # admin bypasses gating
        for s in screens:
            if not isinstance(s, dict):
                continue
            sid = s.get("id")
            fn = s.get("renderFn")
            # Ensure the active role can see this screen so it actually renders.
            if roles and not admin and has_role_seam:
                sroles = s.get("roles")
                rid = (sroles[0] if sroles else default_role)
                page.evaluate("(id) => setProtoRole(id)", rid)
            del cerr[:]
            page.evaluate("(id) => { if (typeof setProtoScreen==='function') setProtoScreen(id); }", sid)
            page.wait_for_timeout(80)
            info = page.evaluate(_SCREEN_INFO_JS, {"fn": fn})
            where = f"screen {sid!r}"
            if not info["hasFn"]:
                findings.append(Finding(ERROR, "T-RENDERFN", where,
                                        f"render fn {fn!r} is not defined on window"))
            if not info["hasFrame"]:
                findings.append(Finding(ERROR, "T-FRAME", where,
                                        "no #proto-frame after navigation"))
            elif info["cur"] != sid:
                findings.append(Finding(ERROR, "T-FRAME", where,
                                        f"screen did not render (active screen is {info['cur']!r})"))
            if cerr:
                findings.append(Finding(ERROR, "T-CONSOLE", where,
                                        f"console error(s): {cerr[:3]}"))
        browser.close()

    code = _verdict(findings, "test_run.py --server",
                    f"server + {len(screens)} screen(s) healthy, reachability clean — {reg_path}")
    return code, {"mode": "server", "health": health,
                  "screens": len(screens), "findings": _findings_json(findings)}


def run_explore(reg_path, json_out, attach=None):
    reg = _load_json(reg_path)
    base_dir = os.path.dirname(os.path.abspath(reg_path))
    screens = [s for s in (reg.get("screens") or []) if isinstance(s, dict)]
    sids = [s.get("id") for s in screens]
    sid_set = set(sids)

    per_screen = {}   # sid -> [(attr, target)]
    actions = {}      # sid -> [data-action, ...]
    edges = []        # (src, attr, target)
    for s in screens:
        sid = s.get("id")
        body = _body_text(s, base_dir)
        tgts = _extract_targets(body)
        per_screen[sid] = tgts
        actions[sid] = _extract_actions(body)
        for attr, val in tgts:
            edges.append((sid, attr, val))

    comp_edges = []   # (component-id, attr, target)
    for c in (reg.get("components") or []):
        if not isinstance(c, dict):
            continue
        for attr, val in _extract_targets(_body_text(c, base_dir)):
            comp_edges.append((c.get("id"), attr, val))

    all_edges = edges + comp_edges
    broken = [(src, attr, val) for (src, attr, val) in all_edges if val and val not in sid_set]
    dead_ends = [sid for sid in sids if not per_screen.get(sid)]
    targeted = {val for (_, _, val) in all_edges if val in sid_set}
    first = sids[0] if sids else None
    unreachable = [sid for sid in sids if sid != first and sid not in targeted]

    tested_dest = set()
    for _story, _sc, test in _iter_test_scenarios(reg):
        for exp in (test.get("expect") or []):
            if isinstance(exp, dict) and "screen" in exp:
                tested_dest.add(exp["screen"])
        for step in (test.get("steps") or []):
            if isinstance(step, dict) and step.get("do") == "nav" and step.get("target"):
                tested_dest.add(step["target"])
    untested = [(src, attr, val) for (src, attr, val) in edges
                if val in sid_set and val not in tested_dest]

    # ── human report ──────────────────────────────────────────────────────────
    print(f"pb-test · explore — {reg_path}")
    print(f"  screens ({len(sids)}): {', '.join(sids) if sids else '(none)'}")
    print("  interactive targets:")
    for sid in sids:
        tgts = per_screen.get(sid) or []
        acts = actions.get(sid) or []
        bits = [f"{a}→{v}" for a, v in tgts] + [f"action:{a}" for a in acts]
        print(f"    {sid}: {', '.join(bits) if bits else '(none — dead-end)'}")
    if broken:
        print("  ⚠ broken links (target is not a screen):")
        for src, attr, val in broken:
            print(f"    {src}: {attr}=\"{val}\" → no such screen")
    else:
        print("  reachability: all navigation targets resolve to a screen ✓")
    print(f"  dead-ends (no outgoing navigation): {', '.join(dead_ends) if dead_ends else '(none)'}")
    print(f"  unreachable (never a navigation target): {', '.join(unreachable) if unreachable else '(none)'}")
    if untested:
        print("  untested transitions (no functional test lands on the target):")
        for src, attr, val in untested:
            print(f"    {src} --{attr}--> {val}")
    else:
        print("  untested transitions: (none — every reachable target has a test, or no tests defined)")

    if json_out:
        _write_json(json_out, {
            "mode": "explore",
            "screens": sids,
            "transitions": [{"from": s, "attr": a, "to": v} for (s, a, v) in edges],
            "componentTransitions": [{"component": s, "attr": a, "to": v} for (s, a, v) in comp_edges],
            "brokenLinks": [{"from": s, "attr": a, "to": v} for (s, a, v) in broken],
            "deadEnds": dead_ends,
            "unreachable": unreachable,
            "untestedTransitions": [{"from": s, "attr": a, "to": v} for (s, a, v) in untested],
        })
    sys.exit(0)  # explore is report-only


# ─────────────────────────────────────────────────────────────────────────────
# Entry
# ─────────────────────────────────────────────────────────────────────────────
def run_all(reg_path, story_filter, json_out, attach=None, isolated=False, stale=False, screen=None):
    """--all: functional, then roles, then server — in ONE process, over one transport and ONE
    browser launch (a fresh browser context per mode, so no state leaks from one into the next).
    Each mode prints its findings under its own header and keeps its own exit code; the run exits
    with the worst of them, and with 3 the moment one cannot run at all."""
    sess = _SharedSession(reg_path, attach, isolated)
    modes = (("functional", lambda: _functional(reg_path, story_filter, sess, stale, screen)),
             ("roles", lambda: _roles(reg_path, sess)),
             ("server", lambda: _server(reg_path, sess)))
    codes, payloads = {}, {}
    try:
        for name, mode in modes:
            print(f"── test_run.py --all · {name} ──")
            try:
                codes[name], payloads[name] = mode()
            except SystemExit as e:          # could not run (3) / a boot or I/O failure (2): no point going on
                codes[name] = e.code if isinstance(e.code, int) else 2
                break
    finally:
        sess.close()
    code = max(codes.values())
    print("test_run.py --all: " + " · ".join(f"{n} exit {c}" for n, c in codes.items()))
    if json_out:
        _write_json(json_out, {"mode": "all", "modes": payloads})
    sys.exit(code)


def run(argv=None):
    ap = argparse.ArgumentParser(
        prog="test_run.py",
        description="Playwright-backed prototype test runner (functional / roles / server / explore).")
    ap.add_argument("registry", help="path to registry.json")
    ap.add_argument("--functional", action="store_true", help="run scenario .test blocks (default)")
    ap.add_argument("--roles", action="store_true", help="verify meta.roles screen/element gating")
    ap.add_argument("--server", action="store_true", help="server health + per-screen render + reachability")
    ap.add_argument("--explore", action="store_true", help="print a reachability / dead-end / untested report")
    ap.add_argument("--all", action="store_true", dest="all_modes",
                    help="functional + roles + server in one process: one transport, one browser "
                         "launch, a fresh browser context per mode; exits with the worst code")
    ap.add_argument("--story", default=None, help="limit --functional to one story (id or title)")
    ap.add_argument("--stale", action="store_true",
                    help="limit --functional to scenarios with no result, whose last result failed or was "
                         "blocked, or whose recorded input digests differ from the current ones; "
                         "none selected -> exit 0, no browser")
    ap.add_argument("--screen", default=None, metavar="ID",
                    help="limit --functional to scenarios that touch this screen id "
                         "(an id that is no screen in the registry -> exit 2)")
    ap.add_argument("--json", dest="json_out", default=None, help="write a machine-readable result JSON")
    # TRANSPORT, not a mode (D-27). `--server` is and stays a MODE (server health + per-screen
    # render + reachability); repurposing it into a transport flag would be a repurpose-in-place,
    # which AGENTS.md forbids. `--attach` is the transport the docs were really describing: it
    # composes with every mode instead of replacing one, and it never boots a second preview.
    ap.add_argument("--attach", nargs="?", const="", default=None, metavar="URL",
                    help="reuse an already-running /pb:preview server instead of booting a headless "
                         "one; bare --attach discovers it from .claude/launch.json or 127.0.0.1")
    ap.add_argument("--isolated", action="store_true",
                    help="always boot a private preview for this run. Without --attach or --isolated "
                         "this project's running preview is reused, and a private one is booted only "
                         "when none is running")
    args = ap.parse_args(argv)
    if args.all_modes and (args.functional or args.roles or args.server or args.explore):
        ap.error("--all runs functional, roles and server together — do not combine it with a mode flag")
    if (args.stale or args.screen) and (args.roles or args.server or args.explore):
        ap.error("--stale and --screen narrow --functional (or --all's functional part) only")
    if args.isolated and args.attach is not None:
        ap.error("--isolated and --attach are opposites: one boots a private preview, the other reuses a running one")

    reg_path = os.path.abspath(args.registry)
    if args.screen:                     # a typo is a usage error, not "nothing stale" — checked before any browser
        try:
            known = _screen_ids(_load_json(reg_path))
        except Exception:               # noqa: BLE001 — an unreadable registry is reported by the mode itself
            known = None
        if known is not None and args.screen not in known:
            print("unknown screen: %s" % args.screen)
            sys.exit(2)
    # Mode and transport are independent: any mode may be combined with --attach.
    attach = _resolve_attach(args.attach, reg_path) if args.attach is not None else None

    # Mode precedence: all > explore > server > roles > functional (the default).
    if args.all_modes:
        run_all(reg_path, args.story, args.json_out, attach=attach, isolated=args.isolated,
                stale=args.stale, screen=args.screen)
    elif args.explore:
        run_explore(reg_path, args.json_out, attach=attach)
    elif args.server:
        run_server(reg_path, args.json_out, attach=attach, isolated=args.isolated)
    elif args.roles:
        run_roles(reg_path, args.json_out, attach=attach, isolated=args.isolated)
    else:
        run_functional(reg_path, args.story, args.json_out, attach=attach, isolated=args.isolated,
                       stale=args.stale, screen=args.screen)


if __name__ == "__main__":
    run()
