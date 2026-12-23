// Runs before any script of the page: remembers what the DOM does not tell (listeners, closed shadow roots, activity).
(() => {
  if (window.__some) return;
  const S = { closed: new WeakMap(), clicks: new WeakSet(), presses: new WeakSet(), hovers: new WeakSet(), pending: 0, lastChange: performance.now(),
              ids: new WeakMap(), els: new Map(), seq: 0, noise: new WeakMap(), flashes: new Set(),
              doc: Math.random().toString(36).slice(2) };  // tells this document from the next one
  Object.defineProperty(window, "__some", { value: S, enumerable: false });
  const PRESS = new Set(["mousedown", "mouseup", "pointerdown", "pointerup", "touchstart"]);
  const HOVER = new Set(["mouseenter", "mouseover", "pointerenter", "pointerover"]);
  const add = EventTarget.prototype.addEventListener;
  EventTarget.prototype.addEventListener = function (type, ...rest) {
    if (this instanceof Element) { if (type === "click") S.clicks.add(this); else if (PRESS.has(type)) S.presses.add(this); else if (HOVER.has(type)) S.hovers.add(this); }
    else if (type === "click" && (this === document || (this === window && rest[1]?.passive !== false))) S.docClicks = true;  // (Playwright itself uses passive: false)
    return add.call(this, type, ...rest);
  };
  // Short messages on top of the page (toasts, alerts) may be gone before the page is read: remember them
  const flash = el => {
    const text = (el?.textContent || "").replace(/\s+/g, " ").trim();
    if (text.length < 3 || text.length > 200 || S.flashes.size > 20 || !el.checkVisibility?.({ visibilityProperty: true })) return;
    let floats = false;
    for (let e = el, n = 0; e && n < 6 && !floats; e = e.parentElement, n++)
      floats = /^(alert|status)$/.test(e.getAttribute("role")) || e.hasAttribute("aria-live") || getComputedStyle(e).position === "fixed";
    if (floats) S.flashes.add(text);
  };
  const seen = new MutationObserver(list => {
    for (const m of list.slice(0, 200)) {
      if (m.type === "childList") m.addedNodes.forEach(n => flash(n.nodeType === 1 ? n : n.parentElement));
      else flash(m.type === "characterData" ? m.target.parentElement : m.target);
    }
    for (const m of list) {  // a clock or a ticker changes the same node forever: that is not "still loading"
      const n = (S.noise.get(m.target) || 0) + 1;
      S.noise.set(m.target, n);
      if (n <= 12) S.lastChange = performance.now();
    }
  });
  const opts = { subtree: true, childList: true, characterData: true, attributes: true };
  seen.observe(document, opts);
  const attach = Element.prototype.attachShadow;
  Element.prototype.attachShadow = function (init) {
    const r = attach.call(this, init);
    if (init.mode === "closed") S.closed.set(this, r);
    seen.observe(r, opts);
    return r;
  };
  const done = () => { S.pending--; S.lastChange = performance.now(); };
  const f = window.fetch;
  if (f) window.fetch = function (...a) { S.pending++; const p = f.apply(this, a); p.then(done, done); return p; };
  const send = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function (...a) { S.pending++; add.call(this, "loadend", done, { once: true }); return send.apply(this, a); };
})();
