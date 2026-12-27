/* pb frame agent (v3.5.2) — Pick and Spacing inside an app a pb prototype FRAMES.

   A project whose screens frame its real front end (an iframe on the app's dev server, another origin)
   cannot be measured from the prototype page: the browser keeps the two documents apart. This script runs
   INSIDE the framed app and does the measuring there. The prototype's bar still owns the buttons; the two
   talk through the same postMessage protocol pb uses for its own embedded shells (prototype.html, "Pick and
   Spacing across an embedded shell"), version 1:
     parent -> here   { source:'pb', v:1, type:'pb:tool', tool:'pick'|'spacing', on:bool }
     here -> parent   { source:'pb-embed', v:1, type:'pb:tool-state', tool, on }
                      { source:'pb-embed', v:1, type:'pb:ready' }   as soon as it runs, again on load, and in answer to
     parent -> here   { source:'pb', v:1, type:'pb:hello' }         (sent after every load of the frame), so a
                      reloaded app gets the tools back and the parent can tell a frame that has no agent
   Only messages from window.parent are read. The payload is a tool name and a boolean, nothing else.

   Served by the preview's frame proxy it arrives as a blocking <script src> at the top of <head> and removes its
   own tag at once: the page React hydrates then has no node the server did not render.

   Load it in the app, dev builds only, when the page is framed. The preview serves it at
   /__pb/frame-agent.js on its own origin, which the app reads from location.ancestorOrigins (Chrome,
   Safari) or, failing that, the referrer:
     if (import.meta.env.DEV && window.parent !== window) {
       const pb = (location.ancestorOrigins && location.ancestorOrigins[0]) || document.referrer;
       if (pb) {
         const s = document.createElement('script');
         s.src = new URL('/__pb/frame-agent.js', pb).href;
         document.head.appendChild(s);
       }
     }
   The preview sends Referrer-Policy: no-referrer, so for the referrer fallback the iframe needs
   referrerpolicy="origin". It also needs allow="clipboard-write" for Pick's copy.

   Pick names what is under the pointer the way the app's code does: the React component chain (dev builds
   keep component names on the fiber), then data-testid / data-part, then tag.class. A click copies
   "<route> › Component › Component (tag.class)" and does nothing else; Alt-click goes to the app.
   Spacing draws margin, padding, flex/grid gap and the free space alignment leaves (hatched), as pb does.
   I toggles Pick, M toggles Spacing, Esc turns both off — never while typing in a field. */
(function () {
  'use strict';
  var SELF = document.currentScript;
  // The prototype's origin(s), from the tag the frame proxy wrote; then the tag goes (see above), also when
  // the app is open in a tab of its own, where the agent does nothing else.
  var PARENTS = ((SELF && SELF.getAttribute('data-pb-parent')) || '').split(/\s+/).filter(Boolean);
  if (SELF && SELF.hasAttribute('data-pb-frame-agent') && SELF.parentNode) SELF.parentNode.removeChild(SELF);
  if (window.__pbFrameAgent || window.parent === window) return;
  window.__pbFrameAgent = 1;

  var on = { pick: false, spacing: false };
  var hot = null, raf = 0, notice = null, noticeT = 0, ptr = { x: 0, y: 0 };
  var NS = 'pbfa';

  /* ---- overlay ------------------------------------------------------------------------------ */
  var css = [
    '.' + NS + '{all:initial;position:fixed;pointer-events:none;box-sizing:border-box;z-index:2147483646}',
    '.' + NS + '-box{border:2px solid #c026d3;border-radius:4px;background:rgba(192,38,211,.08)}',
    '.' + NS + '-cmp{border:1px dashed #c026d3;border-radius:4px;z-index:2147483645}',
    '.' + NS + '-label{z-index:2147483647;max-width:min(40rem,calc(100vw - 8px));background:#c026d3;color:#fff;',
    'border-radius:8px;box-shadow:0 4px 16px rgba(0,0,0,.18);padding:4px 12px;font:700 12px/1.4 system-ui,-apple-system,sans-serif;',
    'white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
    '.' + NS + '-label i{font-style:normal;font-weight:400;margin-left:8px;color:rgba(255,255,255,.78)}',
    '.' + NS + '-label i.m{font-family:ui-monospace,SFMono-Regular,Menlo,monospace}',
    '.' + NS + '-z{z-index:2147483644}',
    '.' + NS + '-z.margin{background:rgba(194,65,12,.22)}',
    '.' + NS + '-z.padding{background:rgba(21,128,61,.22)}',
    '.' + NS + '-z.gap{background:rgba(109,40,217,.26)}',
    '.' + NS + '-z.free{background:repeating-linear-gradient(135deg,rgba(14,116,144,.55) 0 2px,transparent 2px 5px),rgba(14,116,144,.14)}',
    '.' + NS + '-chip{z-index:2147483646;padding:0 4px;border-radius:3px;font:500 10px/14px ui-monospace,SFMono-Regular,Menlo,monospace;color:#fff;white-space:nowrap}',
    '.' + NS + '-chip.margin{background:#c2410c}.' + NS + '-chip.padding{background:#15803d}',
    '.' + NS + '-chip.gap{background:#6d28d9}.' + NS + '-chip.free{background:#0e7490}',
    'html.' + NS + '-picking,html.' + NS + '-picking *{cursor:copy!important}',
    'html.' + NS + '-spacing body *:not(.' + NS + '){outline:.5px dashed rgba(0,0,0,.3)!important;outline-offset:0!important}'
  ].join('');
  var layer = null, sheet = null;
  function root() {
    // Each is put back on its own: a framework that re-renders <head> (or a whole document after a failed
    // hydration) can take one and leave the other.
    if (!sheet || !sheet.isConnected) {
      sheet = document.createElement('style'); sheet.setAttribute('data-pb-frame-agent', ''); sheet.textContent = css;
      (document.head || document.documentElement).appendChild(sheet);
    }
    if (layer && layer.isConnected) return layer;
    layer = document.createElement('div'); layer.setAttribute('data-pb-frame-agent', ''); layer.setAttribute('aria-hidden', 'true');
    layer.style.cssText = 'position:fixed;left:0;top:0;width:0;height:0;pointer-events:none;z-index:2147483647';
    document.documentElement.appendChild(layer);
    return layer;
  }
  function mine(el) { return !!(el && el.closest && el.closest('[data-pb-frame-agent]')); }
  function div(cls, q) {
    var d = document.createElement('div'); d.className = NS + ' ' + cls;
    if (q) d.style.cssText = 'left:' + q.left + 'px;top:' + q.top + 'px;width:' + q.width + 'px;height:' + q.height + 'px';
    root().appendChild(d); return d;
  }

  /* ---- naming (Pick) ------------------------------------------------------------------------ */
  // React keeps the fiber on the DOM node (__reactFiber$<id>); walking .return gives the components
  // around it, innermost first. Host nodes (type is a string) and anonymous wrappers are skipped.
  var SKIP = /^(Fragment|StrictMode|Suspense|Provider|Consumer|Context|ForwardRef|Memo|Anonymous|_c\d*)$|Provider$|Context$|^With(ComponentProps|HydrateFallbackProps|ErrorBoundaryProps)\d*$|^(Router|Routes|Route|RenderedRoute|Outlet|DataRouter.*|RouterProvider|Navigate|Link|NavLink|HydratedRouter|ServerRouter|ErrorBoundary|RenderErrorBoundary|DefaultErrorComponent)$/;
  function fiberOf(el) {
    for (var k in el) if (k.indexOf('__reactFiber$') === 0 || k.indexOf('__reactInternalInstance$') === 0) return el[k];
    return null;
  }
  function typeName(t) {
    if (!t || typeof t === 'string') return '';
    var n = t.displayName || t.name || '';
    if (!n && t.render) n = t.render.displayName || t.render.name || '';   // forwardRef
    if (!n && t.type) n = typeName(t.type);                                  // memo
    return n;
  }
  function components(el) {
    var out = [], f = null, n = el;
    while (n && n.nodeType === 1 && !(f = fiberOf(n))) n = n.parentElement;
    for (var hops = 0; f && hops < 400; f = f.return, hops++) {
      var nm = typeName(f.type);
      if (nm && !SKIP.test(nm) && out[0] !== nm) out.unshift(nm);
    }
    return out;   // outermost first
  }
  function componentRoot(el) {
    // the outermost DOM node the innermost named component renders: walk up while the fiber chain's
    // nearest named component stays the same
    var want = components(el).slice(-1)[0], best = el;
    if (!want) return null;
    for (var p = el.parentElement; p && p !== document.body; p = p.parentElement) {
      if (components(p).slice(-1)[0] !== want) break;
      best = p;
    }
    return best;
  }
  function describe(el) {
    var comps = components(el);
    var mark = el.closest('[data-testid],[data-part],[data-cmp]');
    var tag = mark && (mark.getAttribute('data-testid') || mark.getAttribute('data-part') || mark.getAttribute('data-cmp'));
    var cls = typeof el.className === 'string' ? el.className.trim().split(/\s+/).filter(Boolean).slice(0, 2) : [];
    var desc = el.tagName.toLowerCase() + cls.map(function (c) { return '.' + c; }).join('');
    var names = comps.slice(-3);
    if (tag && names.indexOf(tag) < 0) names.push(tag);
    var path = names.length ? (comps.length > 3 ? '… › ' : '') + names.join(' › ') : desc;
    var route = location.pathname + (location.hash || '');
    return { path: path, desc: names.length ? desc : '', hint: comps.length ? '' : 'no component',
             copy: copyText([route].concat(comps.slice(-4)).concat(tag && comps.indexOf(tag) < 0 ? [tag] : []), desc) };
  }
  // Plain clipboard text, never markup: "route › Comp › Comp (tag.class)".
  function copyText(names, desc) {
    return names.join(' › ') + ' ' + ['(', desc, ')'].join('');
  }

  /* ---- spacing (after pb's pbSpacingMeasure; one document, so no scale factor) ---------------- */
  function measure(el) {
    var cs = getComputedStyle(el), r = el.getBoundingClientRect();
    var px = function (p) { return Math.max(0, parseFloat(cs.getPropertyValue(p)) || 0); };
    var four = function (pre, post) { return ['top', 'right', 'bottom', 'left'].map(function (s) { return px(pre + s + (post || '')); }); };
    var m = four('margin-'), b = four('border-', '-width'), p = four('padding-');
    var sides = function (o, t, rt, bt, l) {
      var mid = o.height - t - bt;
      return [[{ left: o.left, top: o.top, width: o.width, height: t }, t, 'top'],
              [{ left: o.left, top: o.top + o.height - bt, width: o.width, height: bt }, bt, 'bottom'],
              [{ left: o.left, top: o.top + t, width: l, height: mid }, l, 'left'],
              [{ left: o.left + o.width - rt, top: o.top + t, width: rt, height: mid }, rt, 'right']];
    };
    var mBox = { left: r.left - m[3], top: r.top - m[0], width: r.width + m[3] + m[1], height: r.height + m[0] + m[2] };
    var pBox = { left: r.left + b[3], top: r.top + b[0], width: r.width - b[3] - b[1], height: r.height - b[0] - b[2] };
    var out = sides(mBox, m[0], m[1], m[2], m[3]).map(function (s) { return ['margin'].concat(s); })
      .concat(sides(pBox, p[0], p[1], p[2], p[3]).map(function (s) { return ['padding'].concat(s); }));
    if (/flex|grid/.test(cs.display)) {
      var col = cs.display.indexOf('flex') >= 0 && cs.flexDirection.indexOf('column') === 0;
      var mainGap = px(col ? 'row-gap' : 'column-gap'), crossGap = px(col ? 'column-gap' : 'row-gap');
      var seg = function (q) { return col ? { m0: q.top, m1: q.bottom, c0: q.left, c1: q.right } : { m0: q.left, m1: q.right, c0: q.top, c1: q.bottom }; };
      var rect = function (s) { return col ? { left: s.c0, top: s.m0, width: s.c1 - s.c0, height: s.m1 - s.m0 } : { left: s.m0, top: s.c0, width: s.m1 - s.m0, height: s.c1 - s.c0 }; };
      var flow = Array.prototype.filter.call(el.children, function (c) { var s = getComputedStyle(c); return s.display !== 'none' && s.position !== 'absolute' && s.position !== 'fixed'; });
      var items = flow.map(function (c) { return c.getBoundingClientRect(); }).filter(function (q) { return q.width > 0 || q.height > 0; }).map(seg);
      var lines = [];
      items.forEach(function (it) {
        var line = lines[lines.length - 1];
        var c1 = line ? Math.max.apply(null, line.map(function (s) { return s.c1; })) : 0;
        if (line && it.c0 < c1 - 0.5) line.push(it); else lines.push([it]);
      });
      var box = seg(r), s0 = col ? 'top' : 'left', s1 = col ? 'bottom' : 'right';
      var inner = { m0: box.m0 + px('border-' + s0 + '-width') + px('padding-' + s0), m1: box.m1 - px('border-' + s1 + '-width') - px('padding-' + s1) };
      var gaps = [];
      lines.forEach(function (line, i) {
        var c0 = Math.min.apply(null, line.map(function (s) { return s.c0; })), c1 = Math.max.apply(null, line.map(function (s) { return s.c1; }));
        if (mainGap) {
          var sorted = line.slice().sort(function (a, z) { return a.m0 - z.m0; });
          for (var k = 1; k < sorted.length; k++) {
            var d = sorted[k].m0 - sorted[k - 1].m1;
            if (d > 0.5) gaps.push(['gap', rect({ m0: sorted[k - 1].m1, m1: sorted[k].m0, c0: c0, c1: c1 }), d]);
          }
        }
        var next = lines[i + 1];
        if (crossGap && next) {
          var n0 = Math.min.apply(null, next.map(function (s) { return s.c0; }));
          if (n0 - c1 > 0.5) gaps.push(['gap', rect({ m0: inner.m0, m1: inner.m1, c0: c1, c1: n0 }), n0 - c1]);
        }
      });
      var kids = flow.map(function (c) {
        var s = getComputedStyle(c), q = c.getBoundingClientRect(), mv = function (p) { return parseFloat(s.getPropertyValue(p)) || 0; };
        return { l: q.left - mv('margin-left'), t: q.top - mv('margin-top'), r: q.right + mv('margin-right'), b: q.bottom + mv('margin-bottom'), w: q.width, h: q.height };
      }).filter(function (q) { return q.w > 0 || q.h > 0; });
      if (kids.length) {
        var cB = { l: pBox.left + p[3], t: pBox.top + p[0], r: pBox.left + pBox.width - p[1], b: pBox.top + pBox.height - p[2] };
        var u = { l: Math.min.apply(null, kids.map(function (q) { return q.l; })), t: Math.min.apply(null, kids.map(function (q) { return q.t; })),
                  r: Math.max.apply(null, kids.map(function (q) { return q.r; })), b: Math.max.apply(null, kids.map(function (q) { return q.b; })) };
        var fT = u.t - cB.t, fB = cB.b - u.b, fL = u.l - cB.l, fR = cB.r - u.r, midT = cB.t + Math.max(0, fT), midH = (cB.b - Math.max(0, fB)) - midT;
        var free = [];
        if (fT > 0.5) free.push(['free', { left: cB.l, top: cB.t, width: cB.r - cB.l, height: fT }, fT, 'top']);
        if (fB > 0.5) free.push(['free', { left: cB.l, top: u.b, width: cB.r - cB.l, height: fB }, fB, 'bottom']);
        if (fL > 0.5) free.push(['free', { left: cB.l, top: midT, width: fL, height: midH }, fL, 'left']);
        if (fR > 0.5) free.push(['free', { left: u.r, top: midT, width: fR, height: midH }, fR, 'right']);
        out = free.concat(out);
      }
      out = gaps.concat(out);
    }
    return out;
  }

  /* ---- drawing ------------------------------------------------------------------------------ */
  function place(label, r) {
    var G = 2, M = 4, vw = window.innerWidth, vh = window.innerHeight;
    label.style.left = '0px'; label.style.top = '0px';
    var lr = label.getBoundingClientRect(), w = lr.width, h = lr.height;
    var cx = function (x) { return Math.min(Math.max(M, x), vw - w - M); }, cy = function (y) { return Math.min(Math.max(M, y), vh - h - M); };
    var spots = [[r.top - G - h >= M, cx(r.left), r.top - G - h], [r.bottom + G + h <= vh - M, cx(r.left), r.bottom + G],
                 [r.right + G + w <= vw - M, r.right + G, cy(r.top)], [r.left - G - w >= M, r.left - G - w, cy(r.top)]];
    var s = spots.filter(function (q) { return q[0]; })[0];
    label.style.left = (s ? s[1] : cx(ptr.x + 12)) + 'px'; label.style.top = (s ? s[2] : cy(ptr.y + 12)) + 'px';
  }
  function draw() {
    cancelAnimationFrame(raf); clearTimeout(rafT); raf = 0;
    var l = root(); l.replaceChildren();
    if (hot && !hot.isConnected) hot = null;
    if (!hot || (!on.pick && !on.spacing)) return;
    if (on.spacing) {
      var bands = measure(hot);
      bands.forEach(function (bd) {
        var q = bd[1], v = bd[2];
        if (!(v > 0) || q.width <= 0 || q.height <= 0) return;
        div(NS + '-z ' + bd[0], q);
        var c = div(NS + '-chip ' + bd[0]);
        c.textContent = String(Math.round(v * 100) / 100);
        c.style.left = (q.left + q.width / 2) + 'px'; c.style.top = (q.top + q.height / 2) + 'px'; c.style.transform = 'translate(-50%,-50%)';
      });
    }
    if (on.pick) {
      var r = hot.getBoundingClientRect(), d = describe(hot);
      div(NS + '-box', { left: r.left, top: r.top, width: r.width, height: r.height });
      var cr = componentRoot(hot);
      if (cr && cr !== hot) { var q = cr.getBoundingClientRect(); div(NS + '-cmp', { left: q.left, top: q.top, width: q.width, height: q.height }); }
      var lab = div(NS + '-label');
      var b = document.createElement('span'); b.textContent = notice || d.path; lab.appendChild(b);
      if (!notice && d.desc) { var e = document.createElement('i'); e.className = 'm'; e.textContent = d.desc; lab.appendChild(e); }
      if (!notice && d.hint) { var h = document.createElement('i'); h.textContent = d.hint; lab.appendChild(h); }
      place(lab, r);
    }
  }
  // A frame the browser treats as hidden may not run animation frames: the timer draws anyway.
  var rafT = 0;
  function redraw() { if (!raf) { raf = requestAnimationFrame(draw); rafT = setTimeout(draw, 60); } }

  /* ---- state and messages ------------------------------------------------------------------- */
  // Messages go to the prototype's origin only: the frame's ancestor (Chrome, Safari), else the ones the
  // preview's frame proxy wrote on this script tag (the page may be open as 127.0.0.1 or localhost; a message
  // to the wrong one is dropped by the browser), else the referrer. Unknown: nothing is sent.
  function parentOrigins() {
    if (location.ancestorOrigins && location.ancestorOrigins.length) return [location.ancestorOrigins[0]];
    if (PARENTS.length) return PARENTS;
    try { return document.referrer ? [new URL(document.referrer).origin] : []; } catch (e) { return []; }
  }
  function tell(m) {
    parentOrigins().forEach(function (to) {
      if (!to || to === 'null') return;
      try { window.parent.postMessage(m, to); } catch (e) { /* parent gone */ }
    });
  }
  function set(tool, val, report) {
    val = !!val;
    if (on[tool] === val) return;
    on[tool] = val;
    document.documentElement.classList.toggle(NS + '-picking', on.pick);
    document.documentElement.classList.toggle(NS + '-spacing', on.spacing);
    if (!on.pick && !on.spacing) hot = null;
    redraw();
    if (report) tell({ source: 'pb-embed', v: 1, type: 'pb:tool-state', tool: tool, on: val });
  }
  window.addEventListener('message', function (ev) {
    var m = ev && ev.data;
    if (ev.source !== window.parent || !m || typeof m !== 'object' || m.v !== 1 || m.source !== 'pb') return;
    if (m.type === 'pb:hello') return ready();
    if (m.type !== 'pb:tool') return;
    if (m.tool !== 'pick' && m.tool !== 'spacing') {
      if (typeof m.tool === 'string' && m.tool.length <= 32) tell({ source: 'pb-embed', v: 1, type: 'pb:tool-state', tool: m.tool, on: false, supported: false });
      return;
    }
    set(m.tool, m.on === true, false);
  });

  /* ---- input -------------------------------------------------------------------------------- */
  function track(e) {
    ptr.x = e.clientX; ptr.y = e.clientY;
    if (!on.pick && !on.spacing) return;
    var t = e.target;
    if (!t || t.nodeType !== 1 || mine(t) || t === document.documentElement || t === document.body) { if (hot) { hot = null; redraw(); } return; }
    if (t !== hot) { hot = t; notice = null; redraw(); }
  }
  // both: some drivers send mouse events without the pointer events a real mouse also fires
  document.addEventListener('pointermove', track, true);
  document.addEventListener('mousemove', track, true);
  document.addEventListener('mouseover', track, true);
  document.addEventListener('pointerleave', function () { hot = null; redraw(); });
  window.addEventListener('scroll', redraw, true);
  window.addEventListener('resize', redraw);

  function copy(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) return navigator.clipboard.writeText(text).catch(function () { return legacy(text); });
    return legacy(text);
  }
  function legacy(text) {
    var ta = document.createElement('textarea'); ta.value = text; ta.setAttribute('data-pb-frame-agent', '');
    ta.style.cssText = 'position:fixed;left:-9999px;top:0;opacity:0';
    document.body.appendChild(ta); ta.select();
    var ok = false; try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
    ta.remove();
    return ok ? Promise.resolve() : Promise.reject(new Error('copy failed'));
  }
  // While picking, the app is not operated: capture on the window runs before React's root listener,
  // so a click copies and does nothing else. Alt-click operates the app: routers ignore a click with a modifier
  // (and Chrome saves a link on Alt-click), so it is replayed as a plain click on the same element.
  var passing = false;
  function swallow(e) {
    if (!on.pick || passing || mine(e.target)) return;
    if (e.altKey) {
      if (e.type !== 'click') return;
      var at = e.target && e.target.nodeType === 1 ? e.target : null;
      e.preventDefault(); e.stopImmediatePropagation();
      if (!at) return;
      passing = true;
      try { at.click(); } finally { passing = false; }
      return;
    }
    e.preventDefault(); e.stopImmediatePropagation();
    if (e.type !== 'click') return;
    var el = e.target && e.target.nodeType === 1 ? e.target : hot;
    if (!el) return;
    hot = el;
    var say = function (m) { notice = m; redraw(); clearTimeout(noticeT); noticeT = setTimeout(function () { notice = null; redraw(); }, 1200); };
    copy(describe(el).copy).then(function () { say('Copied'); }, function () { say('Copy failed'); });
  }
  ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click', 'dblclick', 'auxclick'].forEach(function (t) { window.addEventListener(t, swallow, true); });

  document.addEventListener('keydown', function (e) {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    var t = e.target, typing = t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
    if (e.key === 'Escape' && (on.pick || on.spacing)) { set('pick', false, true); set('spacing', false, true); return; }
    if (typing) return;
    var k = (e.key || '').toLowerCase();
    if (k === 'i') { e.preventDefault(); set('pick', !on.pick, true); }
    else if (k === 'm') { e.preventDefault(); set('spacing', !on.spacing, true); }
  }, true);

  // At once (the parent can reach the tools while a slow page still loads), and again on load in case the
  // parent was not listening yet; it answers each with the tools that are on, which is harmless twice.
  function ready() { tell({ source: 'pb-embed', v: 1, type: 'pb:ready' }); }
  ready();
  if (document.readyState !== 'complete') window.addEventListener('load', ready);
})();
