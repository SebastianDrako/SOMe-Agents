"""The web as a place to explore: each page becomes a Page with its text and its options (see some_agents/explore.py)."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from ..core import Page, Place, PlaceError, PlaceOption
from .journey import Journey
from .session import ActionError
from .translate import Action, page_key

_REF = re.compile(r"^\s*\[[\w/]+\] ")
_NAME = 100  # characters of the name of an option; the rest goes in its description


class WebPlace(Place):
    def __init__(self, start: str, sites: dict[str, str] | None = None, **browser_args):
        """sites: {name: address}, others where the agent may go from any page."""
        self.j = Journey(read_only=True, **browser_args)
        self.sites = {n: u for n, u in (sites or {}).items() if u != start}
        self.used: dict[tuple, str] = {}     # options that failed or showed nothing new
        self.known: dict[str, set] = {}
        self.error = ""
        try:
            self.j.open(start)
        except Exception:
            self.close()
            raise

    def close(self) -> None:
        self.j.__exit__()

    # ------------------------------------------------------------------ look
    @staticmethod
    def _key(a: Action) -> tuple:
        return (a.role, a.name or a.hint, a.href or (a.page, a.context))

    def look(self) -> Page:
        for wait in (1500, 3000):  # a slow page can still be blank: look again before calling it empty
            if not any(p.startswith("empty") for p in self.j.snap.problems):
                break
            self.j.tab.browser.page.wait_for_timeout(wait)
            self.j.refresh()
        s = self.j.snap
        self.by: dict[tuple, Action | str] = {}
        options: list[PlaceOption] = []

        def add(key: tuple, target, name: str, description: str, **more) -> None:
            if key not in self.by and (page_key(s.url), key) not in self.used:
                self.by[key] = target
                options.append(PlaceOption(key, name, description, **more))
        for how in s.dismiss:
            add(("dismiss", how), how, f"Close the dialog ({how})", "Close the dialog that covers the page.")
        for a in s.actions:
            if a.blocked or "disabled" in a.state:
                continue  # the page itself does not let it be used
            full = " ".join((a.name or a.hint or "unnamed").split())
            path = urlsplit(a.href) if a.href else None
            where = "" if not path else f" to {path.path or '/'}{'?' + path.query if path.query else ''}" + (f" on {path.netloc}" if path.netloc != urlsplit(s.url).netloc else "")
            about = f"{a.role}{where}" + (f' "{full}"' if len(full) > _NAME else "") + (f" = {a.value}" if a.value else "") + (f" — {a.context}" if a.context else "")
            about += f" ({', '.join(a.state + a.marks)})" if a.state or a.marks else ""
            if a.role in ("textbox", "searchbox"):
                about = ("Search field: type words and see the results. " if a.search else "Field to type in. ") + about
            elif a.role == "select":
                about = f"List to choose from: {', '.join(a.options or [])}. " + about
            asks = "text" if a.role in ("textbox", "searchbox") else "value" if a.role == "select" else None
            add(self._key(a), a, full[:_NAME], about, asks=asks, values=[o for o in (a.options or []) if o != a.value] if asks == "value" else [])
        if not s.dismiss and any(x["id"] == "page" and x["at"] < 0.97 for x in s.scrollers):
            add(("scroll",), "scroll", "Scroll down", "Load more of this same page, which continues further down.")
        if len(self.j.tab.trail) > 1 or self.j.tab.opener in self.j.tabs:
            back = self.j.tab.trail[-2].title if len(self.j.tab.trail) > 1 else self.j.tabs[self.j.tab.opener].trail[-1].title
            add(("back",), "back", "back", f'Go back to the previous page ("{back}").')
        for n, u in self.sites.items():
            add(("site", n), ("site", u), f"Go to {n}", "Leave this site and look in that one.")

        lines, content, seen = [], [], set()
        names = {a.ref: a for a in s.actions}
        for raw in s.lines:
            m = _REF.match(raw)
            a = names.get(m.group().strip(" []")) if m and " view " not in raw[: m.end() + 5] else None
            shown = _REF.sub("", raw).strip()
            if not a:
                content.append(_REF.sub("", raw))
            bare = re.sub(r"^(?:-|#+)\s*|^-$", "", shown).strip("- ")
            if bare and not re.fullmatch(r"<[\w ]+>", shown) and shown not in seen:
                seen.add(shown)
                lines.append((shown, (a.name or a.hint) + (f" — {a.context}" if a.context else "") if a else bare.lstrip("# ")))
        bad = [p for p in s.problems if p.startswith(("http_", "navigation_failed", "empty", "blocked_", "dialog"))]
        notices, self.error = ([self.error] if self.error else []) + bad, ""
        title = "A page that could not be opened" if s.url.startswith("chrome-error:") else s.title
        return Page(title, s.url, lines, options, "\n".join(content), notices)

    # ------------------------------------------------------------------ choose
    def choose(self, option: PlaceOption, value: str | None = None) -> None:
        j, target = self.j, self.by[option.key]
        key = page_key(j.snap.url)

        def content() -> set:
            return set(j.snap.units) | {self._key(a) for a in j.snap.actions}
        seen = self.known.setdefault(key, set())
        seen |= content()
        try:
            if target == "back":
                j.back()
            elif target == "scroll":
                j.scroll()
            elif isinstance(target, str):
                j.dismiss(target)
            elif isinstance(target, tuple):
                j.open(target[1])
            elif option.asks == "text":
                j.act(target, "fill", value)
                if target.form or not j.tab.browser.changed:
                    j.press("Enter")
            elif option.asks == "value":
                j.act(target, "select", value)
            else:
                j.act(target, "hover" if target.role == "hover menu" else "click")
        except Exception as e:
            if not isinstance(e, ActionError) and not type(e).__module__.startswith("playwright"):
                raise
            self.used[(key, option.key)] = str(e)[:200]
            self.error = f'"{option.name}" could not be used: {str(e)[:200]}'
            raise PlaceError(str(e)) from e
        if page_key(j.snap.url) == key and target != "back" and not option.asks and content() <= seen:
            self.used[(key, option.key)] = "it showed nothing new"
            self.error = f'"{option.name}" showed nothing new'
