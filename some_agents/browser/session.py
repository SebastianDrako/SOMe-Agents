"""Opens pages, waits for them to settle, translates them and performs the chosen action (Playwright, Chromium)."""

from __future__ import annotations

import difflib
import io
import os
import re
import time
from pathlib import Path

from .policy import ReadOnlyGuard
from .translate import Action, Snapshot, View, _norm, build, page_key

HERE = Path(__file__).resolve().parent
INIT = (HERE / "init.js").read_text(encoding="utf-8")
SNAPSHOT = (HERE / "snapshot.js").read_text(encoding="utf-8")
BUSY = """() => { const S = window.__some; if (!S || !document.body) return {ready: false, quiet: 0, pending: 0, loading: true};
  const empty = !document.body.innerText.trim() && !document.querySelector('canvas,embed,object,iframe,img,svg,input,button') && !document.querySelector('body *')?.shadowRoot;
  const load = [...document.querySelectorAll('[aria-busy=true],[class*=spinner i],[class*=skeleton i],[class*=loading i],progress:not([value])')]
    .some(e => e.checkVisibility({visibilityProperty: true, opacityProperty: true}) && e.localName !== 'html' && e.localName !== 'body'
      && (e.getBoundingClientRect().height > 0 || e.className.toString().match(/spinner/i)) && e.innerText?.length < 60);
  return {ready: document.readyState === 'complete', quiet: performance.now() - S.lastChange, pending: S.pending, loading: load || empty}; }"""


class ActionError(RuntimeError):
    """The action could not be performed; nothing is known to have changed."""


class Browser:
    def __init__(self, settle_ms: int = 350, max_wait_ms: int = 6000, headless: bool = True, executable: str | None = None,
                 read_only: bool = False, share: "Browser | None" = None, page=None):
        """share, page: a second tab of the same browser (same cookies), driven on its own.
        read_only: the network itself refuses to send anything (see policy.py)."""
        self.settle_ms, self.max_wait_ms = settle_ms, max_wait_ms
        if share:
            self._pw = self._browser = None
            self._ctx = share._ctx
            self._guard = share._guard
        else:
            from playwright.sync_api import sync_playwright
            self._pw = sync_playwright().start()
            exe = executable or os.environ.get("SOME_CHROMIUM")
            self._browser = self._pw.chromium.launch(headless=headless, executable_path=exe)
            extra = {"service_workers": "block", "accept_downloads": False} if read_only else {}
            self._ctx = self._browser.new_context(viewport={"width": 1280, "height": 900}, locale="es-CO", **extra)
            self._guard = ReadOnlyGuard() if read_only else None
            if self._guard:
                self._ctx.route("**/*", self._guard.handle)
                self._ctx.route_web_socket(re.compile(".*"), lambda ws: None)  # never connected: it could carry anything
            self._ctx.add_init_script(INIT)
        self.follow_tabs = True      # a journey keeps every tab itself
        self.annotate = None         # what a journey knows about each action
        self._code: set = set()
        self.page = None
        self._events: list[str] = []
        self._status: int | None = None
        self._timed_out = False
        self._moved = False
        self.last: Snapshot | None = None
        self.added: list[str] = []
        self.removed: list[str] = []
        if page is not None:
            self._attach(page)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self) -> None:
        if self._browser:
            self._browser.close()
            self._pw.stop()
        elif not self.page.is_closed():
            self.page.close()

    # ------------------------------------------------------------------ pages
    def _attach(self, page) -> None:
        self.page = page
        page.on("pageerror", lambda e: self._events.append(f"js_error: {str(e)[:120]}"))
        page.on("dialog", self._on_dialog)
        page.on("response", self._on_response)
        self._code = set()  # what is on its way: scripts that load more scripts, and the next page itself
        page.on("request", lambda r: self._code.add(r) if r.resource_type in ("script", "stylesheet") or self._is_next_page(r) else None)
        page.on("requestfinished", lambda r: self._code.discard(r))
        page.on("requestfailed", lambda r: self._code.discard(r))

    def _is_next_page(self, r) -> bool:
        if not r.is_navigation_request():
            return False
        try:
            return r.frame == self.page.main_frame
        except Exception:  # a navigation that has no frame yet
            return True

    def _on_dialog(self, d) -> None:
        self._events.append(f'dialog: {d.type} "{d.message[:200]}" (dismissed)')  # never accepted without being asked
        d.dismiss()

    def _on_response(self, r) -> None:
        try:
            if r.request.is_navigation_request() and r.frame == self.page.main_frame:
                self._status = r.status
                if self._guard and not 300 <= r.status < 400:
                    self._guard.arrived()
        except Exception:
            pass

    def open(self, url: str) -> Snapshot:
        self._events, self._status = [], None
        if self._guard:
            self._guard.opened(url)
        if self.page is None:
            self._attach(self._ctx.new_page())
        try:
            self.page.goto(url, wait_until="commit", timeout=20000)
        except Exception as e:
            self._events.append(f"navigation_failed: {str(e).splitlines()[0][:160]}")
        return self._look()

    def back(self) -> Snapshot:
        self._events, self._status = [], None
        self.page.go_back(wait_until="commit")
        return self._look()

    # ------------------------------------------------------------------ settle and translate
    def settle(self) -> None:
        """Wait until the page is quiet: no changes, no requests, no loading signs. With a limit: some never are."""
        end = time.monotonic() + self.max_wait_ms / 1000
        self._timed_out = False
        calm = 0.0  # since when everything but a loading sign is quiet: some signs are decoration
        while time.monotonic() < end:
            try:
                s = self.page.evaluate(BUSY)
                if s["ready"] and s["quiet"] >= self.settle_ms and not s["pending"] and not self._code:
                    if not s["loading"]:
                        return
                    calm = calm or time.monotonic()
                    if time.monotonic() - calm > 2.5:
                        break
                else:
                    calm = 0.0
            except Exception:
                pass  # navigating
            if self.page.is_closed():
                return
            self.page.wait_for_timeout(50)
        self._timed_out = True

    def _raw(self, frame, prefix: str, depth: int = 0) -> dict:
        raw = frame.evaluate(SNAPSHOT)
        raw["frame_texts"] = {}

        def fill(kids: list[dict]) -> None:
            for i, k in enumerate(kids):
                if k["t"] == "frame" and depth < 4:
                    kids[i] = {"t": "page", "kids": [], "prefix": prefix}
                    try:
                        child = self._element(prefix + k["id"]).content_frame()
                        p = f"{prefix}{k['id']}/"
                        sub = self._raw(child, p, depth + 1)
                        raw["frame_texts"].update({p: sub["texts"], **sub["frame_texts"]})
                        kids[i] = {"t": "page", "kids": sub["tree"], "prefix": p, "blocked": k.get("blocked")}
                    except Exception as e:
                        kids[i] = {"t": "opaque", "kind": "iframe", "w": 0, "h": 0, "alt": str(e).splitlines()[0][:80]}
                elif "kids" in k:
                    fill(k["kids"])
        fill(raw["tree"])
        return raw

    def snapshot(self) -> Snapshot:
        if self._guard and self._guard.strays(self.page.url):
            self.page.goto("about:blank")
        for attempt in range(3):
            try:
                raw = self._raw(self.page.main_frame, "")
                break
            except Exception:  # the page navigated while being read
                if attempt == 2:
                    raise
                self.settle()
        if self._guard:
            self._events += self._guard.take()
        problems = list(self._events)
        if self._status and self._status >= 400:
            problems.append(f"http_{self._status}")
        if self._timed_out:
            problems.append("still_loading: the page never became quiet")
        snap = build(raw, problems, self.annotate)
        if not snap.units and not snap.actions:
            snap.problems.append("empty: nothing visible on the page")
        return snap

    def _look(self) -> Snapshot:
        self.settle()
        self.last = self.snapshot()
        return self.last

    # ------------------------------------------------------------------ act
    def _element(self, ref: str):
        frame = self.page.main_frame
        *frames, eid = ref.split("/")
        js = "id => window.__some.els.get(id)?.deref() ?? null"
        for f in frames:
            frame = frame.evaluate_handle(js, f).as_element().content_frame()
        return frame.evaluate_handle(js, eid).as_element()

    def _relocate(self, a: Action) -> Action:
        """The page may have redrawn since it was read: the same element can now mean something else."""
        now = self.last = self.snapshot()
        if a.doc and a.doc != now.doc and a.page != page_key(now.url):
            raise ActionError(f"{a.line()} belongs to another page ({a.page}); this is {now.url}")

        def score(b: Action) -> float:
            if b.role != a.role or b.blocked:
                return 0.0
            return difflib.SequenceMatcher(None, _norm(f"{a.name or a.hint} {a.context}"), _norm(f"{b.name or b.hint} {b.context}")).ratio()
        same = next((b for b in now.actions if b.ref == a.ref), None)
        if same and same.blocked:
            raise ActionError(f"{a.line()} is covered by a dialog now")
        if same and score(same) > 0.999:
            return same
        ranked = sorted(now.actions, key=lambda b: (score(b), b.ref == a.ref), reverse=True)
        if not ranked or score(ranked[0]) < 0.6:
            raise ActionError(f"{a.line()} is no longer on the page")
        if len(ranked) > 1 and ranked[0].ref != a.ref and score(ranked[1]) == score(ranked[0]):
            raise ActionError(f"{a.line()} changed and several actions look like it now")
        return ranked[0]

    def act(self, a: Action, kind: str = "click", value: str | None = None) -> Snapshot:
        before = self.last or self.snapshot()
        a = self._relocate(a)
        for _ in range(10):  # server-rendered pages show buttons before their JavaScript arrives
            if "no handler" not in a.state:
                break
            self.page.wait_for_timeout(200)
            a = self._relocate(a)
        if "disabled" in a.state:
            raise ActionError(f"{a.line()} is disabled")
        self._events = []
        self._forget()
        el = self._element(a.ref)
        if el is None:
            raise ActionError(f"{a.line()} is gone")
        tabs = len(self._ctx.pages)
        try:
            if self._guard:
                self._guard.acting(a, kind)
            if kind == "click":
                (self._element(a.via) if a.via else el).click(timeout=4000)
            elif kind == "hover":
                el.hover(timeout=4000)
            elif kind == "select":
                el.select_option(label=value, timeout=4000)
            elif kind == "fill":
                if a.role == "slider":
                    el.evaluate("""(e, v) => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(e, v);
                        e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new Event('change', {bubbles: true})); }""", value)
                else:
                    el.fill("", timeout=4000)
                    el.type(value, delay=15)
            else:
                raise ValueError(kind)
        except ValueError:
            raise
        except Exception as e:
            if self.page.is_closed():  # the action closed its own window: that is what it does, not a failure
                return self._after_closing(before)
            self.last = self.snapshot()  # whoever decides next must see why
            now = next((b for b in self.last.actions if b.ref == a.ref), None)
            why = "covered by a dialog" if now and now.blocked else next((s for s in now.state if s.startswith("covered by")), "") if now else "it is gone"
            raise ActionError(f"{kind} on {a.line()} failed: {why or str(e).splitlines()[0][:160]}") from e
        self._touch()
        if self.page.is_closed():
            return self._after_closing(before)
        if "new tab" in a.state:
            self._wait_until(lambda: len(self._ctx.pages) > tabs, 3000)
        now = self._after(before)
        if kind == "click" and not self.changed and len(self._ctx.pages) == tabs and not self.page.is_closed():
            # nothing yet: some pages act a moment later (a timer, an animation). Do not call it dead too soon
            self._wait_until(lambda: len(self._ctx.pages) > tabs or self._code or self.page.url != before.url, 900)
            now = self._after(before)
        if self.follow_tabs and len(self._ctx.pages) > tabs:
            self._attach(self._ctx.pages[-1])
            now = self._after(before)
        return now

    def _after_closing(self, before: Snapshot) -> Snapshot:
        if not self.follow_tabs or not self._ctx.pages:
            return before
        self.page = self._ctx.pages[-1]
        return self._after(before)

    def _wait_until(self, done, ms: int) -> None:
        end = time.monotonic() + ms / 1000
        while time.monotonic() < end and not self.page.is_closed() and not done():
            self.page.wait_for_timeout(50)

    def press(self, key: str) -> Snapshot:
        """A key on the focused field (Enter to search)."""
        before = self.last or self.snapshot()
        self._events = []
        self.page.keyboard.press(key)
        self._touch()
        return self._after(before)

    def view(self, v: View, max_side: int = 1024) -> tuple[bytes, str]:
        """The picture the System One chose to look at: (JPEG bytes, mime), as the engine attaches images."""
        el = self._element(v.ref)
        if el is None:
            raise ActionError(f"{v.line()} is gone")
        try:
            el.scroll_into_view_if_needed(timeout=3000)
            el.evaluate("""e => e.localName !== 'img' || (e.complete && e.naturalWidth) ? null
                : new Promise(r => { e.addEventListener('load', r); e.addEventListener('error', r); setTimeout(r, 3000); })""")
            data = el.screenshot(type="jpeg", quality=80, timeout=5000)
        except Exception as e:
            raise ActionError(f"could not look at {v.line()}: {str(e).splitlines()[0][:160]}") from e
        from PIL import Image  # only needed here
        im = Image.open(io.BytesIO(data))
        if all(hi - lo < 8 for lo, hi in im.convert("RGB").getextrema()):  # an empty picture only invites to invent
            raise ActionError(f"{v.line()} is blank: nothing was drawn")
        if max(im.size) > max_side:
            im.thumbnail((max_side, max_side))
            out = io.BytesIO()
            im.save(out, "JPEG", quality=80)
            data = out.getvalue()
        return data, "image/jpeg"

    def dismiss(self, how: str) -> Snapshot:
        """Try to close the dialog on top. It may do nothing (see `changed`)."""
        before = self.last or self.snapshot()
        self._events = []
        self._forget()
        if self._guard:
            self._guard.watching = True
        if how == "escape":
            self.page.keyboard.press("Escape")
        elif how == "outside" and before.outside:
            self.page.mouse.click(*before.outside)
        else:
            raise ActionError(f"there is no way to dismiss with {how}")
        self._touch()
        return self._after(before)

    def _forget(self) -> None:
        self.page.evaluate("() => window.__some?.flashes.clear()")

    def _touch(self) -> None:
        """The quiet period starts at the action, not at the last change before it."""
        try:
            self.page.wait_for_timeout(60)
            self.page.evaluate("() => { if (window.__some) window.__some.lastChange = performance.now() }")
        except Exception:
            pass  # navigating, or the page closed itself

    def scroll(self, sid: str = "page", amount: float = 0.8) -> Snapshot:
        before = self.last or self.snapshot()
        if sid == "page":
            self.page.evaluate("k => window.scrollBy(0, innerHeight * k)", amount)
        else:
            self._element(sid).evaluate("(e, k) => e.scrollBy(0, e.clientHeight * k)", amount)
        self._touch()
        return self._after(before)

    def _after(self, before: Snapshot) -> Snapshot:
        if self.page.is_closed():
            return before
        now = self._look()
        strip = lambda s: re.sub(r"\[[\w/]+\] ", "", s.strip())  # noqa: E731
        old, new = [strip(x) for x in before.plain], [strip(x) for x in now.plain]
        self.added = [x for x in new if x not in old]
        self.removed = [x for x in old if x not in new]
        self._moved = page_key(before.url) != page_key(now.url)
        return now

    @property
    def changed(self) -> bool:
        return bool(self.added or self.removed or self._moved)
