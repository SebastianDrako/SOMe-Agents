"""The read-only loop: look for something on the web with a System One. No LLM takes part.

    read     which passages of the page answer what is missing?     (one question per passage, in parallel)
    check    do the notes already answer it?                        (one per need; only when there are new notes)
    move     which option leads to what is missing?                 (one choice)

The System One only chooses. The code selects what to show, performs the action, keeps the notes word for word with their
address, and decides when to stop.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import urlsplit

import numpy as np

from .. import questions as Q
from ..topics import topic_candidates
from .journey import Journey, Note
from .policy import refuse
from ..system_one import SystemOne, SystemOneError
from .session import ActionError
from .translate import Action, Snapshot, page_key

Decide = Callable[[str, dict, dict], dict]   # (name, questions, state) -> {question: Answer}

LIMITS = {"max_calls": 40, "max_steps": 20, "max_pages": 12, "seconds": 120, "passages": 20, "options": 20, "passage_chars": 300,
          "failures": 4}
THRESHOLDS = {"WEB_USEFUL": 0.5, "WEB_ANSWERED": 0.5}


def with_system_one(s1: SystemOne) -> Decide:
    """Jev, Snap or any other System One of config.yaml."""
    return lambda name, questions, state: s1.call(state, questions).answers


@dataclass
class Site:
    name: str
    url: str
    description: str = ""


@dataclass
class Finding:
    status: str                      # answered | partial | not_found
    reason: str                      # why it stopped
    notes: list[Note]
    missing: list[str]
    disagree: list[str]
    calls: int = 0
    pages: int = 0
    seconds: float = 0.0
    steps: list[str] = field(default_factory=list)
    largest_state: int = 0           # characters

    def text(self) -> str:
        """The answer, without writing anything: quotes and where they come from."""
        if not self.notes:
            return f"No lo encontré. {self.reason}"
        out = ["Encontré esto:"]
        out += [f'- {n.about + ": " if n.about else ""}«{n.quote}» ({n.title or n.url}, {n.url})' for n in self.notes]
        out += [f"Ojo: las fuentes no coinciden en «{d}»." for d in self.disagree]
        if self.missing:
            out.append("No encontré: " + "; ".join(self.missing) + ". " + self.reason)
        return "\n".join(out)


# a control is something to use, not something to read (links stay: cards and results are links)
_CONTROL = re.compile(r'^(button|textbox|searchbox|select|checkbox|radio|switch|tab|menuitem|slider|spinbutton|combobox|hover menu|file)\b(?= "| \()')


class _Stop(Exception):
    pass


class Researcher:
    def __init__(self, decide: Decide, embedder, sites: list[Site], limits: dict | None = None, thresholds: dict | None = None,
                 **browser_args):
        self.decide, self.embedder, self.sites = decide, embedder, sites
        self.limits = {**LIMITS, **(limits or {})}
        self.thr = {**THRESHOLDS, **(thresholds or {})}
        self.browser_args = browser_args

    # ------------------------------------------------------------------ loop
    def run(self, goal: str, needs: list[str] | None = None, words: list[str] | None = None) -> Finding:
        """goal: the user's question. needs: its parts, if they are known. words: texts that may be typed, besides those of
        the question (a name found in the user's memory). Nothing else ever leaves for a search field."""
        self.goal, self.needs = goal, needs or [goal]
        self.words = list(dict.fromkeys((words or []) + topic_candidates(goal, self.embedder, k=8)))
        self.missing = list(self.needs)
        self.calls, self.largest, self.steps, self.t0 = 0, 0, [], time.monotonic()
        self.read: set[tuple] = set()      # (page, passage) already judged
        self.tried: set[tuple] = set()     # (page, action) that failed or was blocked
        self.typed: set[tuple] = set()     # (site, text) already searched
        self.known: dict[str, set] = {}    # page -> everything it has shown: a menu that only opens and closes shows nothing new
        self.vectors: dict = {}            # embeddings of what was already compared
        self.left = list(self.sites)
        self.shown = 0                     # how many batches of options of this page were discarded
        self.last = ""
        reason, failures = "", 0
        with Journey(max_pages=self.limits["max_pages"], read_only=True, **self.browser_args) as j:
            self.j = j
            try:
                self._start()
                for _ in range(self.limits["max_steps"]):
                    if self._read() and self._answered():
                        raise _Stop("")
                    before = page_key(j.snap.url)
                    try:
                        self._move()
                        failures = 0
                    except Exception as e:
                        if not isinstance(e, ActionError) and not type(e).__module__.startswith("playwright"):
                            raise  # a mistake of ours, not of the page
                        failures += 1
                        self._say(f"failed: {e}")
                        if failures >= self.limits["failures"]:
                            raise _Stop("Demasiados pasos fallidos seguidos.") from e
                    if page_key(j.snap.url) != before:
                        self.shown = 0
                raise _Stop("Llegué al límite de pasos.")
            except _Stop as s:
                reason = str(s)
            status = "answered" if not self.missing else "partial" if j.notes else "not_found"
            return Finding(status, reason, j.notes, self.missing, list(j.disagreements()) if len(self.needs) > 1 else [], self.calls,
                           len(j.visited), time.monotonic() - self.t0, self.steps, self.largest)

    # ------------------------------------------------------------------ asking
    def _ask(self, name: str, questions: dict, **context) -> dict:
        if self.calls >= self.limits["max_calls"]:
            raise _Stop("Llegué al límite de decisiones.")
        if time.monotonic() - self.t0 > self.limits["seconds"]:
            raise _Stop("Se agotó el tiempo.")
        self.calls += 1
        notes = [{"about": n.about, "quote": n.quote, "source": n.title or n.url} for n in self.j.notes] if self.j.tabs else []
        state = {"question": self.goal, "context": {"missing": self.missing, "notes": notes, "trusted": False, **context}, "previous_choices": self.steps[-6:]}
        self.largest = max(self.largest, len(json.dumps(state, ensure_ascii=False)))
        try:
            return self.decide(name, questions, state)
        except SystemOneError as e:
            raise _Stop(f"El modelo no respondió: {str(e)[:120]}") from e

    def _choose(self, name: str, question: dict, **context) -> str:
        options = list(question["criteria"])
        if len(options) == 1:
            return options[0]
        return self._ask(name, {name.lower(): question}, **context)[name.lower()].choice

    def _say(self, step: str) -> None:
        self.steps.append(step[:200])

    def _page(self) -> dict:
        s = self.j.snap
        out = {"title": s.title, "url": s.url}
        if self.j.news or s.problems:
            out["notices"] = (self.j.news + s.problems)[:6]
        return out

    # ------------------------------------------------------------------ start
    def _start(self) -> None:
        if not self.left:
            raise _Stop("No tengo sitios donde buscar.")
        names = {f"site_{i}": f"{s.name}. {s.description}".strip() for i, s in enumerate(self.left)}
        pick = self._choose("WEB_SITE", Q.WEB_SITE(self.goal, names))
        self._go_to(self.left[int(pick[5:])])

    def _go_to(self, site: Site) -> None:
        self.left.remove(site)
        self.shown = 0
        self._say(f"opened {site.name}")
        self.j.open(site.url)

    # ------------------------------------------------------------------ read
    def _passages(self, s: Snapshot) -> list[str]:
        """The parts of the page worth judging: not read yet, and the closest to what is missing."""
        key, out = page_key(s.url), []
        for u in s.units:
            u = re.sub(r"^(?:[-*•]|#{1,6})\s+", "", u.strip())
            if len(u) < 8 or _CONTROL.match(u) or (u.startswith("<") and u.endswith(">")) or len(u) > 2000 or (key, u) in self.read:
                continue
            out.append(u)
        out = list(dict.fromkeys(out))
        # a line that is wholly inside a card already listed adds nothing
        cards = "\0".join(u for u in out if len(u) <= self.limits["passage_chars"])
        out = [u for u in out if len(u) > self.limits["passage_chars"] or cards.count(u) < 2]
        return self._closest(out, self.limits["passages"], str)

    def _closest(self, things: list, k: int, text: Callable) -> list:
        """The k most related to what is missing (embeddings, no decision). Page order is kept."""
        if len(things) <= k:
            return things
        want = self.embedder.embed(self.missing or [self.goal], "query")
        texts = [text(x)[:500] for x in things]
        new = list(dict.fromkeys(t for t in texts if t not in self.vectors))
        if new:
            self.vectors.update(zip(new, self.embedder.embed(new, "document")))
        score = (np.stack([self.vectors[t] for t in texts]) @ want.T).max(axis=1)
        best = sorted(sorted(range(len(things)), key=lambda i: -score[i])[:k])
        return [things[i] for i in best]

    def _read(self) -> bool:
        s = self.j.snap
        parts = self._passages(s)
        if not parts:
            return False
        key = page_key(s.url)
        self.read |= {(key, p) for p in parts}
        ids = {f"p{i}": p for i, p in enumerate(parts)}
        shown = {k: p[: self.limits["passage_chars"]] for k, p in ids.items()}
        need = self.missing[0] if len(self.missing) == 1 else self.goal
        ans = self._ask("WEB_USEFUL", {k: Q.WEB_USEFUL(k, need) for k in ids}, page={**self._page(), "passages": shown})
        good = [k for k in ids if ans[k].probability >= self.thr["WEB_USEFUL"]]
        if not good:
            return False
        about = {k: self.missing[0] for k in good}
        if len(self.missing) > 1:
            names = {f"need_{i}": n for i, n in enumerate(self.missing)}
            ans = self._ask("WEB_NEED", {k: Q.WEB_NEED(k, names) for k in good}, page={**self._page(), "passages": {k: shown[k] for k in good}})
            about = {k: names[ans[k].choice] for k in good}
        for k in good:
            self.j.note(ids[k], about[k])
            self._say(f"noted: {ids[k][:80]}")
        return True

    def _answered(self) -> bool:
        ans = self._ask("WEB_ANSWERED", {f"need_{i}": Q.WEB_ANSWERED(n) for i, n in enumerate(self.missing)})
        self.missing = [n for i, n in enumerate(self.missing) if ans[f"need_{i}"].probability < self.thr["WEB_ANSWERED"]]
        return not self.missing

    # ------------------------------------------------------------------ move
    def _usable(self, s: Snapshot) -> list[Action]:
        key, out, seen = page_key(s.url), [], set()
        for a in s.actions:
            what = a.href or (a.role, a.name or a.hint, a.context)
            if a.blocked or a.marks or "disabled" in a.state or not (a.name or a.hint) or what in seen or refuse(a) \
                    or (key, a.role, a.name or a.hint, a.context) in self.tried:
                continue
            seen.add(what)
            out.append(a)
        return out

    def _move(self) -> None:
        j, s = self.j, self.j.snap
        todo, n = self._usable(s), self.limits["options"]
        for _ in range(self.shown):   # batches already discarded
            first = self._closest(todo, n, lambda a: f"{a.name or a.hint} {a.context}")
            todo = [a for a in todo if a not in first]
        batch = self._closest(todo, n, lambda a: f"{a.name or a.hint} {a.context}")
        # a way to search is always worth showing
        batch += [a for a in todo if a.search and a not in batch][:1]
        by = {a.ref: a for a in batch}
        crit: dict[str, str | None] = {r: None for r in by}
        if s.dismiss:
            crit.update({d: Q.WEB_MOVES[d] for d in s.dismiss if (page_key(s.url), d) not in self.tried})
        else:
            if len(todo) > len(batch):
                crit["more_options"] = Q.WEB_MOVES["more_options"]
            if any(x["id"] == "page" and x["at"] < 0.97 for x in s.scrollers) and (page_key(s.url), "scroll") not in self.tried:
                crit["scroll"] = Q.WEB_MOVES["scroll"]
        if len(j.tab.trail) > 1 or j.tab.opener in j.tabs:
            crit["back"] = Q.WEB_MOVES["back"]
        for i, site in enumerate(self.left):
            crit[f"site_{i}"] = f"Leave this and look in {site.name}. {site.description}".strip()
        crit["stop"] = Q.WEB_MOVES["stop"]
        pick = self._choose("WEB_NEXT", Q.WEB_NEXT(self.goal, crit), page=self._page(),
                            options={r: a.line().split("] ", 1)[1][:240] for r, a in by.items()})
        if pick in by:
            return self._use(by[pick])
        self._say(pick if not pick.startswith("site_") else "")
        if pick == "stop":
            raise _Stop("No vi por dónde seguir.")
        if pick == "back":
            j.back()
            self.shown = 0
        elif pick == "more_options":
            self.shown += 1
        elif pick == "scroll":
            j.scroll()
            if not j.tab.browser.changed:
                self.tried.add((page_key(s.url), "scroll"))
        elif pick in ("escape", "outside"):
            j.dismiss(pick)
            if j.snap.dismiss:
                self.tried.add((page_key(s.url), pick))
        else:
            self.steps.pop()
            self._go_to(self.left[int(pick[5:])])

    def _use(self, a: Action) -> None:
        j, key = self.j, page_key(self.j.snap.url)
        me = (key, a.role, a.name or a.hint, a.context)
        self._say(f'{a.role} "{a.name or a.hint}" on {j.snap.title}')
        def content() -> set:
            return set(j.snap.units) | {(b.role, b.name or b.hint, b.context, b.href) for b in j.snap.actions}
        seen = self.known.setdefault(key, set())
        seen |= content()
        try:
            if a.role in ("textbox", "searchbox"):
                self.tried.add(me)  # one search per field and page: another text is another page
                site = urlsplit(j.snap.url).netloc
                texts = [w for w in self.words if (site, w) not in self.typed]
                if not texts:
                    raise ActionError("every text was already searched here")
                text = self._choose("WEB_TEXT", Q.WEB_TEXT(self.goal, texts), page=self._page())
                self.typed.add((site, text))
                self._say(f"typed: {text}")
                j.act(a, "fill", text)
                if a.form or not j.tab.browser.changed:
                    j.press("Enter")
            elif a.role == "select":
                ids = {f"v{i}": o for i, o in enumerate((a.options or [])[:60]) if o != a.value}
                if not ids:
                    raise ActionError("a list without other values")
                v = self._choose("WEB_VALUE", Q.WEB_VALUE(self.goal, list(ids)), page=self._page(), list=a.name, options=ids)
                self._say(f"selected: {ids[v]}")
                self.tried.add(me)
                j.act(a, "select", ids[v])
            else:
                j.act(a, "hover" if a.role == "hover menu" else "click")
        except ActionError:
            self.tried.add(me)
            raise
        if page_key(j.snap.url) == key and content() <= seen:
            self.tried.add(me)
        if any(p.startswith("blocked_") for p in j.snap.problems):
            self.tried.add(me)
            self._say("that tried to send something and was blocked")
