// Translates what the browser drew into a tree of text and actions. Returns {url, title, tree, data, blocker, stats}.
// Signals, cheapest first: native semantics and ARIA, listeners, style, geometry. None of them is required.
() => {
  const S = window.__some, VW = innerWidth, VH = innerHeight;
  const clean = s => (s || "").replace(/[\u200b\ufeff\ue000-\uf8ff]/g, "").replace(/\s+/g, " ").trim();
  const cssCache = new Map();
  const css = el => { let c = cssCache.get(el); if (!c) cssCache.set(el, c = getComputedStyle(el)); return c; };
  const box = el => el.getBoundingClientRect();
  const parentOf = el => el.assignedSlot || el.parentElement || (el.getRootNode() instanceof ShadowRoot ? el.getRootNode().host : null);
  const contains = (a, b) => { for (let e = b; e; e = parentOf(e)) if (e === a) return true; return false; };
  const VIEW = 6400;  // px² from which a picture is worth looking at (80x80); smaller ones are icons
  const pictures = [];
  function view(el, kind, r, out, name) {
    if (pictures.includes(el)) return;
    pictures.push(el);
    out.push({ t: "view", id: idOf(el), kind, name: name || "", hint: name ? "" : hintOf(el), w: Math.round(r.width), h: Math.round(r.height),
      blocked: !!covered(el)?.all, box: [r.left + scrollX, r.top + scrollY, r.width, r.height].map(Math.round) });
  }
  const kids = el => {
    const root = el.shadowRoot || S?.closed.get(el);
    if (root) return [...root.childNodes];
    if (el.localName === "slot") { const a = el.assignedNodes(); if (a.length) return a; }
    return [...el.childNodes];
  };
  const idOf = el => { let i = S.ids.get(el); if (!i) { S.ids.set(el, i = "e" + ++S.seq); S.els.set(i, new WeakRef(el)); } return i; };
  const words = el => clean(typeof el.className === "string" ? el.className : el.getAttribute?.("class") || "");

  // ---------------------------------------------------------------- visibility
  const NONE = new Set(["script", "style", "template", "noscript", "head", "link", "meta", "title", "datalist", "defs", "symbol"]);
  const rgb = c => (c.match(/[\d.]+/g) || []).map(Number);
  function camouflaged(el) {  // text painted in the colour of its background
    const t = rgb(css(el).color);
    if (t[3] === 0) return true;
    for (let e = el; e; e = parentOf(e)) {
      const c = css(e), b = rgb(c.backgroundColor);
      if (c.backgroundImage !== "none") return false;
      if (b.length === 3 || b[3] === 1) return t[0] === b[0] && t[1] === b[1] && t[2] === b[2];
      if (c.position === "absolute" || c.position === "fixed") return false;
    }
    return false;
  }
  const pageX = r => r.right + scrollX > 0 && r.bottom + scrollY > 0;
  const inside = (r, clip) => !clip || (r.right > clip.l + 1 && r.left < clip.r - 1 && r.bottom > clip.t + 1 && r.top < clip.b - 1);
  const seen = (el, r, clip) => r.width > 0 && r.height > 0 && css(el).visibility === "visible" && pageX(r) && inside(r, clip);

  // ---------------------------------------------------------------- what can be used
  const ROLES = new Set(["button", "link", "tab", "menuitem", "menuitemcheckbox", "menuitemradio", "checkbox", "radio", "switch",
    "option", "combobox", "textbox", "searchbox", "slider", "spinbutton", "treeitem"]);
  const FIELD = new Set(["textbox", "searchbox", "spinbutton", "slider"]);
  function nativeRole(el) {
    switch (el.localName) {
      case "a": case "area": return el.hasAttribute("href") ? "link" : null;
      case "button": case "summary": return "button";
      case "select": return "select";
      case "textarea": return "textbox";
      case "input": {
        const t = el.type;
        if (t === "hidden") return null;
        return { checkbox: "checkbox", radio: "radio", range: "slider", number: "spinbutton", submit: "button", button: "button",
          reset: "button", image: "button", file: "file" }[t] || "textbox";
      }
    }
    return el.isContentEditable && !parentOf(el)?.isContentEditable ? "textbox" : null;
  }
  function frameworkClick(el) {  // frameworks that listen at the root and keep the handler on the element
    for (const k in el) if (k.startsWith("__reactProps$")) { const p = el[k]; return !!(p.onClick || p.onMouseDown || p.onPointerDown); }
    if (el.$$click || el.__click || el.__mousedown) return true;
    return Object.getOwnPropertySymbols(el).some(k => { const v = el[k]; return v && typeof v === "object" && ["click", "mousedown", "pointerdown"].some(t => typeof v[t] === "function" || Array.isArray(v[t])); });
  }
  const jq = window.jQuery;
  const delegated = [];  // [container, selector] of jQuery delegated listeners
  if (jq?._data) for (const el of document.querySelectorAll("*")) {
    const h = jq._data(el, "events");
    for (const t of ["click", "mousedown"]) for (const e of h?.[t] || []) if (e.selector) delegated.push([el, e.selector]);
  }
  const delegates = new Set(delegated.map(d => d[0]));
  const matches = (el, s) => { try { return el.matches(s); } catch { return false; } };
  const isRoot = el => Object.keys(el).some(k => k.startsWith("__reactContainer$") || k.startsWith("_reactListening"));
  function listens(el) {
    if (isRoot(el)) return false;
    if (el.onclick || el.onmousedown || el.onpointerdown || el.hasAttribute("onclick")) return true;
    if (delegated.some(([c, s]) => c !== el && c.contains(el) && matches(el, s))) return true;
    if (frameworkClick(el)) return true;
    return (S.clicks.has(el) || (S.presses.has(el) && el.querySelectorAll("*").length <= 2)) && !delegates.has(el);
  }
  const pointer = el => css(el).cursor === "pointer" && (!parentOf(el) || css(parentOf(el)).cursor !== "pointer");
  const ownActions = new Map();
  function role(el) {
    if (ownActions.has(el)) return ownActions.get(el);
    let r = el.getAttribute("role");
    r = ROLES.has(r) ? r : nativeRole(el);
    if (r === "combobox" && el.localName === "input") r = "textbox";
    if (!r && el !== document.body && el !== document.documentElement && el.localName !== "label") {
      if (listens(el)) r = "clickable"; else if (pointer(el)) r = "clickable?";
    }
    ownActions.set(el, r);
    return r;
  }
  function inner(el, test) { for (const k of kids(el)) if (k.nodeType === 1 && (test(k) || inner(k, test))) return true; return false; }
  function countInner(el, test) { let n = 0; for (const k of kids(el)) if (k.nodeType === 1 && !NONE.has(k.localName)) n += test(k) ? 1 : countInner(k, test); return n; }

  function ownText(el) {  // text of a container that is not inside one of its actions
    let s = "";
    for (const k of kids(el)) if (k.nodeType === 3) s += k.data; else if (k.nodeType === 1 && !NONE.has(k.localName) && css(k).display !== "none" && css(k).visibility === "visible" && +css(k).opacity > 0 && !role(k) && k.localName !== "label") s += ownText(k);
    return clean(s);
  }

  // Event delegation without a library: the container listens, the children look inert. Repeated leaves are offered.
  const leafTargets = new Set();
  function expandDelegation(el) {
    const all = [...el.querySelectorAll("*")].filter(e => !NONE.has(e.localName));
    if (all.some(e => role(e))) return;
    const hint = all.filter(e => Object.keys(e.dataset || {}).length || e.id);
    const texts = all.filter(e => ![...e.children].length && clean(e.textContent));
    const count = {};
    texts.forEach(e => count[clean(e.textContent)] = (count[clean(e.textContent)] || 0) + 1);
    const pick = hint.length ? hint : texts.filter(e => count[clean(e.textContent)] > 1);
    (pick.length ? pick : texts).forEach(e => leafTargets.add(e));
  }

  // ---------------------------------------------------------------- names
  function pseudo(el, which) {
    const c = getComputedStyle(el, which).content;
    return c && /^["']/.test(c) ? clean(c.replace(/^["']|["']$/g, "")) : "";
  }
  function textOf(el, clip) {  // visible text, including what CSS adds
    let out = pseudo(el, "::before");
    for (const k of kids(el)) {
      if (k.nodeType === 3) out += " " + k.data;
      else if (k.nodeType === 1 && !NONE.has(k.localName) && css(k).display !== "none" && css(k).visibility === "visible" && +css(k).opacity > 0) {
        if (k.localName === "img") out += " " + (k.alt || "");
        else if (!["select", "input", "textarea"].includes(k.localName)) out += " " + textOf(k);
      }
    }
    return clean(out + " " + pseudo(el, "::after"));
  }
  const JUNK = /^(icon|icons|ico|btn|button|svg|img|image|fa|fas|far|fab|bi|mi|css|js|is|has|the|a|div|span|link|item|wrapper|container|outline|solid|gif|png|jpg|jpeg|webp|material|symbols?|[a-z]?\d+|.)$/i;
  function hintOf(el) {  // a probable name from what developers leave around
    const got = [];
    const push = s => { for (const w of (s || "").split(/[^\p{L}\p{N}]+|(?<=\p{Ll})(?=\p{Lu})/u)) if (w && !JUNK.test(w) && !/\d{3,}/.test(w) && !(w.length > 6 && /\d/.test(w) && /\p{L}/u.test(w)) && !got.includes(w.toLowerCase())) got.push(w.toLowerCase()); };
    const file = u => /^(data|blob):/.test(u || "") || push((u || "").split(/[?#]/)[0].split("/").pop());
    const raw = s => { s = clean(s); if (s && s.length < 40 && !got.includes(s)) got.push(s); };
    const look = e => {
      push(e.getAttribute("title")); if (/^(input|select|textarea)$/.test(e.localName)) raw(e.getAttribute("name")); else push(e.getAttribute("name")); push(e.id);
      for (const [k, v] of Object.entries(e.dataset || {})) if (!/^(v|reactid|bs|x)/.test(k)) raw(v);
      if (e.localName === "img" || e.type === "image") file(e.getAttribute("src"));
      if (e.localName === "use") push((e.getAttribute("href") || e.getAttribute("xlink:href") || "").split("#").pop());
      push(words(e));
    };
    look(el); el.querySelectorAll("*").forEach(look);
    if (el.localName === "a" && !/^javascript:/.test(el.getAttribute("href") || "")) file(el.getAttribute("href")?.replace(/^#/, "/"));
    return got.slice(0, 4).join(" ");
  }
  const texts = [];  // every visible text with its box, for geometric fallbacks
  function nearLabel(el) {  // the text just left of a field, or just above it
    const r = box(el); let best = null;
    for (const t of texts) {
      if (!t.s || t.act) continue;
      const left = t.r.right <= r.left + 4 && t.r.top < r.bottom && t.r.bottom > r.top ? r.left - t.r.right : 1e9;
      const above = t.r.bottom <= r.top + 4 && t.r.left < r.right && t.r.right > r.left ? (r.top - t.r.bottom) + 20 : 1e9;
      const d = Math.min(left, above);
      if (d < 160 && (!best || d < best.d)) best = { d, s: t.s };
    }
    return best ? best.s.slice(0, 60) : "";
  }
  function nameOf(el, r) {
    const by = (el.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean)
      .map(i => el.getRootNode().getElementById?.(i)).filter(x => x && x !== el).map(textOf).join(" ");
    const aria = clean(by || el.getAttribute("aria-label"));
    const isField = r !== "button" && (FIELD.has(r) || r === "select" || r === "file" || el.localName === "input");
    const label = el.labels?.length ? clean([...el.labels].map(textOf).join(" ")) : "";
    const visible = el.localName === "input" ? (["submit", "button", "reset"].includes(el.type) ? el.value || el.type : el.alt || "")
      : isField ? "" : textOf(el);
    if (visible && aria && !JUNK.test(aria) && !visible.toLowerCase().includes(aria.toLowerCase()))
      return { name: aria.toLowerCase().includes(visible.toLowerCase()) ? aria : visible, also: aria.toLowerCase().includes(visible.toLowerCase()) ? "" : aria };
    const ph = clean(el.placeholder || el.getAttribute("aria-placeholder") || el.dataset?.placeholder || el.dataset?.ph);
    const sr = !visible && !isField ? clean([...el.querySelectorAll("*")].filter(e => !e.children.length && !NONE.has(e.localName)).map(e => e.textContent).join(" ")) : "";
    const svg = clean(el.querySelector("title")?.textContent || (el.localName !== "a" && el.closest?.("svg") ? el.querySelector(":scope > title")?.textContent : ""));
    const name = visible || aria || label || ph || svg || clean(el.title || el.getAttribute("alt")) || sr;
    if (name) return { name: name.slice(0, 160), hint: /[\p{L}\p{N}]/u.test(name) ? "" : hintOf(el) };  // "+", "›": the symbol and what it is called
    if (isField) { const n = nearLabel(el); if (n) return { name: n }; }
    return { name: "", hint: hintOf(el) };
  }

  // ---------------------------------------------------------------- state
  const STATE = /^(?:is-|has-|js-)?(active|selected|checked|disabled|current|open|opened|expanded|collapsed|sel|on|off|taken|free|available|unavailable|sold-?out|agotado|error|favorited|liked)$/i;
  function stateOf(el, r) {
    const s = new Set(), a = n => el.getAttribute(n);
    if (el.disabled || a("aria-disabled") === "true" || el.matches(":disabled")) s.add("disabled");
    if (css(el).pointerEvents === "none") s.add("disabled");
    if (el.type === "checkbox" || el.type === "radio") { if (el.checked) s.add("checked"); }
    else if (a("aria-checked") === "true") s.add("checked");
    if (a("aria-selected") === "true") s.add("selected");
    if (a("aria-pressed") === "true") s.add("pressed");
    if (a("aria-current") && a("aria-current") !== "false") s.add("current");
    const ex = a("aria-expanded") ?? (el.localName === "summary" ? String(!!el.parentElement?.open) : null);
    if (ex === "true") s.add("expanded"); if (ex === "false") s.add("collapsed");
    if (el.required) s.add("required");
    if (el.matches(":user-invalid") || a("aria-invalid") === "true") s.add("invalid");
    for (const w of words(el).split(" ")) { const m = STATE.exec(w); if (m) s.add(m[1].toLowerCase()); }
    if (inert(el, r)) s.add("no handler");
    if (hoverHosts.has(el) || (a("aria-haspopup") && a("aria-haspopup") !== "false")) s.add("opens more");
    return [...s];
  }
  function inert(el, r) {  // a plain button that nothing listens to: dead, or its JavaScript has not arrived yet
    if (el.localName !== "button" || r !== "button" || el.disabled || (el.form && el.type !== "button")) return false;
    if (el.hasAttribute("popovertarget") || el.hasAttribute("commandfor") || S.docClicks) return false;
    for (let e = el; e; e = parentOf(e)) if (S.clicks.has(e) || listens(e)) return false;
    return true;
  }
  function colourName(c) {
    const [r, g, b, a] = rgb(c); if (a === 0) return "";
    const mx = Math.max(r, g, b), mn = Math.min(r, g, b);
    if (mx - mn < 40) return mx > 200 ? "" : mx < 60 ? "black" : "gray";
    if (r === mx) return g > r * .75 ? "yellow" : g > r * .45 ? "orange" : "red";
    return g === mx ? "green" : "blue";
  }

  // ---------------------------------------------------------------- hover menus written only in CSS
  const hoverHosts = new Set();
  function scanHover(rules, root) {
    for (const rule of rules) {
      if (rule.cssRules?.length && !rule.selectorText) { scanHover(rule.cssRules, root); continue; }
      const sel = rule.selectorText;
      if (!sel?.includes(":hover") || !/display|visibility|opacity|max-height|clip/.test(rule.style?.cssText || "")) continue;
      for (const part of sel.split(",")) {
        const m = /^(.*?):hover(?=.*[\s>+~])/.exec(part.trim());
        if (!m) continue;
        try { root.querySelectorAll(m[1] || "*").forEach(e => hoverHosts.add(e)); } catch { /* selector we cannot evaluate */ }
      }
    }
  }
  for (const sh of document.styleSheets) { try { scanHover(sh.cssRules, document); } catch { /* other origin */ } }

  const opensMore = h => [...h.querySelectorAll("a,button,[role=menuitem]")].some(e => !e.checkVisibility({ visibilityProperty: true, opacityProperty: true }));
  for (const h of [...hoverHosts]) if (!opensMore(h)) hoverHosts.delete(h);

  // ---------------------------------------------------------------- something on top of everything
  let blocker = null;
  const pts = [[.5, .5], [.1, .1], [.9, .1], [.1, .9], [.9, .9]].map(([x, y]) => document.elementFromPoint(VW * x, VH * y));
  for (const p of pts) for (let e = p; e && !blocker; e = parentOf(e)) {
    const r = box(e);
    const modal = matches(e, ":modal");
    if (modal || (css(e).position === "fixed" && r.width >= VW * .9 && r.height >= VH * .9 && pts.filter(q => q && contains(e, q)).length >= 4)) blocker = e;
  }
  function topAt(x, y) {
    let top = document.elementFromPoint(x, y);
    while (top) { const sh = top.shadowRoot || S.closed.get(top); const n = sh?.elementFromPoint(x, y); if (!n || n === top) break; top = n; }
    return top;
  }
  const related = (el, top) => contains(el, top) || contains(top, el) || [...(el.labels || [])].some(l => contains(l, top));
  function covered(el) {  // {by, all}: what is on top; all = the whole page is behind it, scrolling will not help
    const r = box(el), x = r.left + r.width / 2, y = r.top + r.height / 2;
    if (x < 0 || y < 0 || x > VW || y > VH) {
      if (!blocker || contains(blocker, el)) return null;
      for (let e = parentOf(el); e && !contains(e, blocker); e = parentOf(e)) {  // further down a panel that is itself on top
        const p = box(e), l = Math.max(p.left, 0), t = Math.max(p.top, 0), px = (l + Math.min(p.right, VW)) / 2, py = (t + Math.min(p.bottom, VH)) / 2;
        if (p.right < 0 || p.bottom < 0 || l > VW || t > VH || !p.width) continue;
        const top = topAt(px, py);
        return top && contains(e, top) ? null : { by: blocker, all: true };
      }
      return { by: blocker, all: true };
    }
    const top = topAt(x, y);
    if (!top || related(el, top)) return null;
    if (blocker && !contains(blocker, el) && contains(blocker, top)) return { by: blocker, all: true };
    if (css(el).pointerEvents === "none") return null;
    let by = top;  // name the whole floating thing, not the piece under the point
    for (let e = top; e && !contains(e, el); e = parentOf(e)) if (/fixed|absolute|sticky/.test(css(e).position)) by = e;
    return { by, all: false };
  }
  function outsidePoint() {  // where to click to be outside the dialog: on its backdrop
    if (!blocker) return null;
    const modal = matches(blocker, ":modal"), b = box(blocker);
    for (const [x, y] of [[8, 8], [VW - 8, 8], [8, VH - 8], [VW - 8, VH - 8], [8, VH / 2], [VW - 8, VH / 2]]) {
      const top = document.elementFromPoint(x, y);
      if (!top || top.localName === "iframe") continue;
      if (modal ? top === blocker && (x < b.left || x > b.right || y < b.top || y > b.bottom)
        : contains(blocker, top) && box(top).width >= VW * .8 && box(top).height >= VH * .8) return [x, y];
    }
    return null;
  }

  // ---------------------------------------------------------------- walk
  const ZONE = { nav: "navigation", header: "header", footer: "footer", aside: "aside", main: "main", dialog: "dialog", form: "form", fieldset: "group" };
  const RZONE = { navigation: "navigation", banner: "header", contentinfo: "footer", complementary: "aside", main: "main", dialog: "dialog",
    alertdialog: "dialog", form: "form", search: "search", tablist: "tabs", menu: "menu", listbox: "options", alert: "alert", status: "status", radiogroup: "group", group: "group" };
  const zoneOf = el => { const r = el.getAttribute("role"); return RZONE[r] || ((!r || el.localName !== "table") && ZONE[el.localName]) || null; };
  const stats = { elements: 0, actions: 0, hidden: 0, unnamed: 0 };
  const sig = el => el.localName + "." + words(el).split(" ")[0] + "|" + (el.getAttribute("role") || "");
  const ITEM_OK = new Set(["li", "tr", "article", "div", "section", "a", "dl", "p", "td", "g"]);

  function visualOrder(el, list) {  // DOM order, unless style puts the children elsewhere
    const es = list.filter(n => n.nodeType === 1 && !NONE.has(n.localName));
    if (es.length < 2) return list;
    const c = css(el), free = es.filter(e => css(e).position === "absolute" || +css(e).order !== 0).length;
    if (!free && !/reverse/.test(c.flexDirection)) return list;
    const at = new Map(es.map(e => [e, box(e)]));
    return list.filter(n => n.nodeType !== 1 || !at.has(n)).concat(es.sort((a, b) => {
      const p = at.get(a), q = at.get(b);
      return Math.abs(p.top - q.top) > Math.min(p.height, q.height) / 2 ? p.top - q.top : p.left - q.left;
    }));
  }
  function rows(el, list) {  // free-floating children that share a line are read as one item
    const es = list.filter(n => n.nodeType === 1 && css(n).position === "absolute" && box(n).width);
    if (es.length < 4 || es.length < list.filter(n => n.nodeType === 1 && !NONE.has(n.localName)).length * .6) return null;
    const out = [];
    for (const e of es) { const r = box(e), last = out.at(-1);
      if (last && Math.abs(last.top - r.top) < r.height / 2) last.es.push(e); else out.push({ top: r.top, es: [e] }); }
    return out.some(o => o.es.length > 1) ? out : null;
  }

  function pushText(out, s, node, el) {
    s = clean(s); if (!s) return;
    const range = document.createRange(); let r;
    if (node) { range.selectNodeContents(node); r = range.getBoundingClientRect(); } else r = box(el);
    texts.push({ s, r });
    out.push({ t: "text", s });
  }

  function walk(el, out, clip, inAct) {
    if (NONE.has(el.localName)) return;
    const c = css(el);
    if (c.display === "none") { stats.hidden++; return; }
    stats.elements++;
    const r0 = el.localName === "slot" || c.display === "contents" ? null : box(el);
    const r = role(el);
    if (+c.opacity === 0 || c.contentVisibility === "hidden") {  // an invisible control under a drawn label is still a control
      const lab = el.labels?.[0];
      if (!(lab && lab !== el && box(lab).width && r)) { stats.hidden++; return; }
    }
    // --- frames and pixels
    if (el.localName === "iframe" || el.localName === "frame") {
      if (r0.width > 20 && r0.height > 20 && seen(el, r0, clip)) out.push({ t: "frame", id: idOf(el), blocked: !!covered(el)?.all });
      return;
    }
    if (["canvas", "embed", "object", "video"].includes(el.localName)) {
      if (seen(el, r0, clip) && r0.width * r0.height > 2500) {
        const alt = clean(el.getAttribute("aria-label") || el.textContent);
        out.push({ t: "opaque", kind: el.localName, w: Math.round(r0.width), h: Math.round(r0.height), alt });
        if (el.localName !== "embed" && el.localName !== "object") view(el, el.localName, r0, out, alt);  // the PDF viewer draws nothing here
        if (r) action(el, r, out, clip);
      }
      return;
    }
    if (el.localName === "img" && !r) {
      if (seen(el, r0, clip)) {
        const failed = el.complete && !el.naturalWidth && el.getAttribute("src");
        if (failed && (el.alt || r0.width * r0.height > VIEW)) out.push({ t: "text", s: `[image that did not load: ${clean(el.alt) || hintOf(el)}]` });
        else if (r0.width * r0.height > VIEW) view(el, "image", r0, out, clean(el.alt));
        else if (el.alt) out.push({ t: "text", s: `[image: ${clean(el.alt)}]` });
        else if (r0.width * r0.height < 4000 && hintOf(el)) out.push({ t: "text", s: `[icon: ${hintOf(el)}]` });
      }
      return;
    }
    if (el.localName === "svg" && !r && seen(el, r0, clip)) {  // a drawing with a name says something (a tick, a flag)
      const label = clean(el.getAttribute("aria-label") || el.querySelector(":scope > title")?.textContent);
      if (r0.width * r0.height > VIEW) view(el, "drawing", r0, out, label);
      else if (label) out.push({ t: "text", s: `[image: ${label}]` });
    }
    // --- actions
    if (r && !inAct) {
      const plain = r === "clickable" || r === "clickable?";
      if (S.clicks.has(el) && plain && !el.onclick && !pointer(el) && !frameworkClick(el)
          && !delegated.some(([k, s]) => matches(el, s)) && !inner(el, e => !!role(e)) && el.querySelectorAll("*").length > 5) {
        expandDelegation(el);
      } else if (plain && countInner(el, e => !!role(e) && css(e).display !== "none") >= 1) {
        // a clickable card with buttons inside: read it as a container, keep the card itself as one more action
        if (countInner(el, e => !!role(e)) <= 6 && textOf(el).length < 300 && listens(el) && ownText(el)) action(el, "clickable card", out, clip, true);
      } else { action(el, r, out, clip); return; }
    }
    if (leafTargets.has(el) && !inAct) { action(el, "clickable?", out, clip); return; }

    // --- containers
    let nclip = clip;
    if (r0 && el !== document.body && el !== document.documentElement && c.display !== "inline") {
      const scrolls = /auto|scroll/.test(c.overflowY) && el.scrollHeight > el.clientHeight + 1 && r0.height > 2;
      if (scrolls && inside(r0, clip)) nclip = null;  // what is further down a visible panel can be reached
      else if (/hidden|clip/.test(c.overflowX + c.overflowY) || ((r0.width < 2 || r0.height < 2) && c.overflow !== "visible"))
        nclip = { l: Math.max(r0.left, clip?.l ?? -1e9), r: Math.min(r0.right, clip?.r ?? 1e9), t: Math.max(r0.top, clip?.t ?? -1e9), b: Math.min(r0.bottom, clip?.b ?? 1e9) };
      if (c.position === "fixed") nclip = null;
    }
    const inline = /^(inline|contents)/.test(c.display) && el.localName !== "slot";
    const zone = zoneOf(el), heading = /^h[1-6]$/.test(el.localName) || el.getAttribute("role") === "heading";
    let target = out, node = null;
    if (zone) { node = { t: "zone", kind: zone, label: clean(el.getAttribute("aria-label") || (el.localName === "fieldset" ? textOf(el.querySelector("legend") || el).slice(0, 80) : "")), kids: [] }; target = node.kids; }
    else if (heading) { node = { t: "heading", kids: [] }; target = node.kids; }
    if (!inline) target.push({ t: "br" });
    if (r0 && r0.width * r0.height > VIEW && el !== document.body && el !== document.documentElement && /url\(/.test(c.backgroundImage)
        && c.backgroundRepeat !== "repeat-x" && c.backgroundRepeat !== "repeat-y" && seen(el, r0, clip)) view(el, "background image", r0, target, "");

    if (r0 && !el.childNodes.length && !words(el).match(/spinner/) && r0.width > 4 && r0.width < 40 && r0.height < 40 && seen(el, r0, clip)) {
      const col = colourName(c.backgroundColor); if (col) target.push({ t: "text", s: `[${col} mark]` });
    }
    if (r0 && seen(el, r0, clip)) pushText(target, pseudo(el, "::before"), null, el);

    let list = kids(el);
    if (el.localName === "details" && !el.open) list = list.filter(k => k.localName === "summary");
    list = visualOrder(el, list);
    const es = list.filter(n => n.nodeType === 1 && !NONE.has(n.localName) && css(n).display !== "none");
    const lines = rows(el, list);
    const headers = el.localName === "tr" ? columnHeaders(el) : null;
    const count = {}; es.forEach(e => count[sig(e)] = (count[sig(e)] || 0) + 1);
    if (lines) for (const l of lines) { const it = { t: "item", kids: [] }; l.es.forEach(e => { it.kids.push({ t: "br" }); walk(e, it.kids, nclip, inAct); }); target.push(it); }
    else for (const n of list) {
      if (n.nodeType === 3) {
        if (!clean(n.data) || camouflaged(el) || parseFloat(c.fontSize) < 1) continue;
        const range = document.createRange(); range.selectNodeContents(n);
        const tr = range.getBoundingClientRect();
        if (tr.width > 0 && c.visibility === "visible" && pageX(tr) && inside(tr, nclip)) pushText(target, n.data, n, el); else stats.hidden++;
      } else if (n.nodeType === 1) {
        const repeated = count[sig(n)] > 1 && ITEM_OK.has(n.localName) && !/^inline$/.test(css(n).display) && !role(n);
        const h = headers?.[es.indexOf(n)];
        if (headers) {
          const cell = [];
          walk(n, cell, nclip, inAct);
          if (h) prefix(cell, h);
          target.push({ t: "br" }, ...cell);
          continue;
        }
        const isItem = n.localName === "li" || n.localName === "tr" || n.localName === "article" || repeated;
        if (isItem && !NONE.has(n.localName)) {
          const it = { t: "item", kids: [] };
          walk(n, it.kids, nclip, inAct);
          target.push(it);
        } else { walk(n, target, nclip, inAct); }
      }
    }
    if (r0 && seen(el, r0, clip)) pushText(target, pseudo(el, "::after"), null, el);
    if (node && node.kids.some(k => k.t !== "br")) out.push(node);
    if (!inline) out.push({ t: "br" });
  }
  function prefix(list, h) {
    const t = list.find(k => k.t === "text"); if (t) { t.s = `${h}: ${t.s}`; return; }
    (function mark(l) { for (const k of l) if (k.t === "act") k.col = h; else if (k.kids) mark(k.kids); })(list);
  }
  function columnHeaders(tr) {
    const table = tr.closest("table"); if (!table || tr.closest("thead")) return null;
    const head = table.tHead?.rows[0] || ([...(table.rows[0]?.cells || [])].every(c => c.localName === "th") ? table.rows[0] : null);
    if (!head || head === tr) return null;
    return [...head.cells].map(textOf);
  }
  function action(el, r, out, clip, card) {
    let rect = box(el), shown = seen(el, rect, clip) && +css(el).opacity > 0;
    let via = null;
    if (!shown && el.labels?.length) { via = el.labels[0]; shown = seen(via, box(via), clip); }
    if (!shown && rect.width === 0) { const k = [...el.children].find(k => seen(k, box(k), clip)); if (k) { rect = box(k); shown = true; } }  // a link around floats
    if (!shown) { stats.hidden++; return; }
    stats.actions++;
    out.push({ t: "act", el, via, r, rect, card: !!card });
    if (!card && !el.closest("svg")) for (const p of el.querySelectorAll("img,canvas,svg")) {  // the picture inside a link
      const b = box(p);
      if (b.width * b.height > VIEW && seen(p, b, clip) && !(p.localName === "img" && p.complete && !p.naturalWidth)) view(p, { img: "image", svg: "drawing" }[p.localName] || p.localName, b, out, clean(p.alt || ""));
    }
    if (!card) { const s = textOf(el); if (s) texts.push({ s, r: rect, act: true }); }
  }

  const tree = [];
  if (document.body) walk(document.body, tree, null, false);

  // ---------------------------------------------------------------- name the actions once every text is known
  (function name(list) {
    for (const n of list) {
      if (n.kids) name(n.kids);
      if (n.t !== "act") continue;
      const el = n.el, nm = nameOf(el, n.r);
      const a = { t: "act", id: idOf(el), role: n.r, name: nm.name, state: stateOf(el, n.r), box: [n.rect.left + scrollX, n.rect.top + scrollY, n.rect.width, n.rect.height].map(Math.round) };
      if (nm.also) a.also = nm.also;
      if (nm.hint) a.hint = nm.hint;
      if (!nm.name && !nm.hint) { a.unnamed = true; stats.unnamed++; }
      if (n.via) a.via = idOf(n.via);
      if (n.card) a.card = true;
      if (el.localName === "select") { a.value = clean(el.selectedOptions[0]?.text); a.options = [...el.options].slice(0, 60).map(o => clean(o.text)); }
      else if (FIELD.has(n.r) && el.type !== "password") a.value = el.value ?? clean(el.innerText);
      if (el.localName === "a") { const h = el.getAttribute("href") || ""; if (!/^(#|javascript:|$)/.test(h)) { a.href = el.href; if (el.target === "_blank") a.state.push("new tab"); } }
      const form = el.form || el.closest?.("form");
      if (form) a.form = { post: form.method === "post", private: !!form.querySelector("input[type=password],[autocomplete^=cc-]"),
        submit: (el.localName === "button" && el.type === "submit") || ["submit", "image"].includes(el.type) };
      if (el.localName === "input") a.type = el.type;
      if (FIELD.has(n.r) && (el.type === "search" || el.getAttribute("role") === "searchbox" || el.closest?.("[role=search],search")
          || /(^|[^a-z])(q|s|query|search|buscar|buscador|filter|filtrar|filtro|find)([^a-z]|$)/i.test([el.name, el.id, el.placeholder, nm.name].join(" ")))) a.search = true;
      if (el.hasAttribute("download")) a.download = true;
      const cov = covered(n.via || el);
      if (cov?.all) a.blocked = true;
      else if (cov) a.state.push(`covered by "${(textOf(cov.by) || hintOf(cov.by) || cov.by.localName).slice(0, 40)}"`);
      if (n.r === "clickable" || n.r === "clickable?") { const col = !nm.name && el.closest("svg") ? colourName(css(el).fill) : ""; if (col) a.state.push(col); }
      if (n.col) a.col = n.col;
      for (const k in n) delete n[k];
      Object.assign(n, a);
    }
  })(tree);

  // Hover-only menus: the host is an action even though nothing listens to it
  const known = new Set();
  (function ids(l) { for (const n of l) { if (n.t === "act") known.add(n.id); if (n.kids) ids(n.kids); } })(tree);
  const hoverActs = [];
  for (const h of new Set([...hoverHosts])) {
    if (known.has(idOf(h)) || !box(h).width) continue;
    hoverActs.push({ t: "act", id: idOf(h), role: "hover menu", name: textOf(h).slice(0, 80), state: ["opens more"], box: [0, 0, 0, 0] });
  }
  if (hoverActs.length) tree.push({ t: "zone", kind: "hover menus", label: "", kids: hoverActs });

  // ---------------------------------------------------------------- scrolling
  const scrollers = [];
  const de = document.scrollingElement || document.documentElement;
  if (de.scrollHeight > VH + 20 && css(document.documentElement).overflowY !== "hidden") scrollers.push({ id: "page", name: "page", at: (scrollY + VH) / de.scrollHeight });
  (function find(root) {
    for (const el of root.querySelectorAll("*")) {
      const sh = el.shadowRoot || S.closed.get(el); if (sh) find(sh);
      if (el !== de && el !== document.body && el.scrollHeight > el.clientHeight + 20 && el.clientHeight > 80 && /auto|scroll/.test(css(el).overflowY) && el.localName !== "textarea")
        scrollers.push({ id: idOf(el), name: "area", at: (el.scrollTop + el.clientHeight) / el.scrollHeight });
    }
  })(document);

  // ---------------------------------------------------------------- data the page publishes for machines
  const data = [];
  for (const s of document.querySelectorAll('script[type="application/ld+json"]')) { try { data.push(JSON.parse(s.textContent)); } catch { /* malformed */ } }
  return { doc: S.doc, url: location.href, title: document.title, tree, data, scrollers, dialog: blocker ? { outside: outsidePoint() } : null, stats,
    flashes: [...S.flashes].filter(f => !clean(document.body?.innerText).includes(f)),
    texts: texts.map(t => [t.s, [t.r.left + scrollX, t.r.top + scrollY, t.r.width, t.r.height].map(Math.round)]) };
}
