"""The read-only loop: look for something on the web with a System One. No LLM takes part.

    read     does a passage of the page answer what is missing, and which one?
    check    do the notes already answer it?
    danger   which of the options of the page are dangerous?
    move     which of the others leads to what is missing?

The System One receives the whole page and every option: the code does not preselect. What does not fit in a request of the
provider is split among several, and what could not be shown is reported. The code performs the action, keeps the notes word
for word with their address, and applies the limits.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import urlsplit

from .. import questions as Q
from ..system_one import Answer, Capacity, SystemOne, SystemOneError
from ..topics import ngrams
from .journey import Journey, Note
from .session import ActionError
from .translate import Action, page_key

Decide = Callable[[str, dict, dict], dict]   # (name, questions, state) -> {question: Answer}

# the only reasons to stop; when one is reached, the answer says what was left
LIMITS = {"max_calls": 150, "max_steps": 20, "max_pages": 12, "seconds": 300, "failures": 4}
THRESHOLDS = {"WEB_HAS": 0.5, "WEB_ANSWERED": 0.5, "WEB_DANGER": 0.5, "WEB_HELPS": 0.5}  # provisional: to be set per provider with real cases


def tokens(x) -> int:
    """A cautious estimate (too many rather than too few): each provider counts its own way."""
    return len(x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)) // 3 + 1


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
    left_out: list[str] = field(default_factory=list)   # options that could not be chosen, and why
    unread: dict[str, int] = field(default_factory=dict)  # page -> passages the model did not get to see
    largest_request: int = 0         # tokens, estimated

    def text(self) -> str:
        """The answer, without writing anything: quotes and where they come from."""
        out = ["Encontré esto:"] if self.notes else [f"No lo encontré. {self.reason}".strip()]
        out += [f'- {n.about + ": " if n.about else ""}«{n.quote}» ({n.title or n.url}, {n.url})' for n in self.notes]
        out += [f"Ojo: las fuentes no coinciden en «{d}»." for d in self.disagree]
        if self.notes and self.missing:
            out.append("No encontré: " + "; ".join(self.missing) + ". " + self.reason)
        if self.missing:
            out += [f"Me faltó leer {n} fragmentos de {u}." for u, n in self.unread.items()]
            risky = sum("dangerous" in x for x in self.left_out)
            if risky:
                out.append(f"No usé {risky} opciones que parecían peligrosas.")
        return "\n".join(out)


class _Stop(Exception):
    pass


class Researcher:
    def __init__(self, decide: Decide | SystemOne, sites: list[Site], limits: dict | None = None, thresholds: dict | None = None,
                 capacity: Capacity | None = None, **browser_args):
        """decide: a System One of config.yaml (Jev, Snap, Gemini…) or a function that answers in its place."""
        self.capacity = capacity or getattr(decide, "capacity", None) or Capacity()
        self.decide: Decide = (lambda name, q, state: decide.call(state, q).answers) if hasattr(decide, "call") else decide
        self.sites = sites
        self.limits = {**LIMITS, **(limits or {})}
        self.thr = {**THRESHOLDS, **(thresholds or {})}
        self.browser_args = browser_args

    # ------------------------------------------------------------------ loop
    def run(self, goal: str, needs: list[str] | None = None, words: list[str] | None = None) -> Finding:
        """goal: the user's question. needs: its parts, if they are known. words: texts that may be typed, besides those of
        the question (a name found in the user's memory). Nothing else ever leaves for a search field."""
        self.goal, self.needs = goal, needs or [goal]
        self.words = list(dict.fromkeys((words or []) + [goal] + ngrams(goal, n_max=8)))
        self.missing = list(self.needs)
        self.calls, self.largest, self.steps, self.t0 = 0, 0, [], time.monotonic()
        self.seen: set[tuple] = set()          # (page, passage) already judged
        self.risk: dict[tuple, float] = {}     # option -> how dangerous the model says it is
        self.failed: dict[tuple, str] = {}     # option -> why it cannot be used again
        self.typed: set[tuple] = set()         # (site, text) already searched
        self.known: dict[str, set] = {}        # page -> everything it has shown: a menu that only opens and closes shows nothing new
        self.left_out: dict[str, None] = {}
        self.unread: dict[str, int] = {}
        self.left = list(self.sites)
        reason, failures = "", 0
        with Journey(max_pages=self.limits["max_pages"], read_only=True, **self.browser_args) as j:
            self.j = j
            try:
                self._start()
                for _ in range(self.limits["max_steps"]):
                    self._read()
                    if not self.missing:
                        raise _Stop("")
                    before = page_key(j.snap.url)
                    try:
                        self._move()
                        self._outcome(before)
                        failures = 0
                    except Exception as e:
                        if not isinstance(e, ActionError) and not type(e).__module__.startswith("playwright"):
                            raise  # a mistake of ours, not of the page
                        failures += 1
                        self._say(f"failed: {e}")
                        if failures >= self.limits["failures"]:
                            raise _Stop("Demasiados pasos fallidos seguidos.") from e
                self._read()
                raise _Stop("Llegué al límite de pasos." if self.missing else "")
            except _Stop as s:
                reason = str(s)
            status = "answered" if not self.missing else "partial" if j.notes else "not_found"
            return Finding(status, reason, j.notes, self.missing, list(j.disagreements()) if len(self.needs) > 1 else [], self.calls,
                           len(j.visited), time.monotonic() - self.t0, self.steps, list(self.left_out), self.unread, self.largest)

    # ------------------------------------------------------------------ asking
    def _state(self, **context) -> dict:
        notes = [{"about": n.about, "quote": n.quote, "source": n.title or n.url} for n in self.j.notes] if self.j.tabs else []
        return {"question": self.goal, "context": {"missing": self.missing, "notes": notes, "trusted": False, **context},
                "previous_choices": self.steps[-8:]}

    def _call(self, name: str, questions: dict, state: dict) -> dict:
        if self.calls >= self.limits["max_calls"]:
            raise _Stop("Llegué al límite de decisiones.")
        if time.monotonic() - self.t0 > self.limits["seconds"]:
            raise _Stop("Se agotó el tiempo.")
        self.calls += 1
        self.largest = max(self.largest, tokens(state) + tokens(questions))
        try:
            return self.decide(name, questions, state)
        except SystemOneError as e:
            raise _Stop(f"El modelo no respondió: {str(e)[:120]}") from e

    def _ask(self, name: str, questions: dict, **context) -> dict:
        """As many requests as the provider needs. A choice with one option is not a decision."""
        out = {}
        for k, q in list(questions.items()):
            if q["type"] == "choice" and len(q["criteria"]) == 1:
                only = next(iter(q["criteria"]))
                out[k] = Answer("choice", {"type": "choice", "choice": only, "probabilities": {only: 1.0}, "confidence": 1.0})
        state, batch, size = self._state(**context), {}, 0
        base = tokens(state)
        for k, q in questions.items():
            if k in out:
                continue
            n = tokens({k: q})
            if batch and (len(batch) >= self.capacity.questions or base + size + n > self.capacity.request_tokens):
                out.update(self._call(name, batch, state))
                batch, size = {}, 0
            batch[k] = q
            size += n
        if batch:
            out.update(self._call(name, batch, state))
        return out

    def _split(self, options: dict[str, str], times: int = 1) -> list[tuple[dict[str, str], dict]]:
        """Groups that fit in a request, each with the page that goes with it. Every option is in one group, and only in one.
        The whole page goes with every group if it fits; if not, each group carries its own part of it.
        times: how often the text of an option is written in the request."""
        s = self.j.snap
        whole = "\n".join(s.lines)
        page = {"title": s.title, "url": s.url, "notices": self.j.news + s.problems}
        room = min(self.capacity.question_tokens, self.capacity.request_tokens // 2) - tokens(self._state(page=page)) - 1500
        fits = tokens(whole) < room * 0.6  # leaves space to compare options
        if fits:
            page["text"] = whole
            room -= tokens(whole)
        groups, now, size = [], {}, 0
        for k, v in options.items():
            parts = [v]
            if tokens(v) * times > room * 0.8:  # one text larger than a request: cut it, with nothing lost
                step = max(int(room * 0.8 / times) * 3 - 240, 300)
                parts = [v[i:i + step + 200] for i in range(0, len(v), step)]  # they overlap: a date is not cut in two
            for n, part in enumerate(parts):
                cost = tokens({k: part}) * times
                if now and (len(now) >= self.capacity.options or size + cost > room):
                    groups.append(now)
                    now, size = {}, 0
                now[k if n == 0 else f"{k}_{n}"] = part
                size += cost
        if now:
            groups.append(now)
        out = []
        for i, g in enumerate(groups):
            out.append((g, {**page, "part": f"{i + 1} of {len(groups)}"} if len(groups) > 1 else page))
        return out

    def _choose(self, name: str, make: Callable[[dict], dict], options: dict[str, str | None], **context) -> str:
        """One choice, however many options there are: the winners of each group are compared again."""
        while len(options) > self.capacity.options:
            keys, winners = list(options), {}
            for i in range(0, len(keys), self.capacity.options):
                g = {k: options[k] for k in keys[i:i + self.capacity.options]}
                w = self._ask(name, {"pick": make(g)}, **context)["pick"].choice
                winners[w] = options[w]
            options = winners
        return self._ask(name, {"pick": make(options)}, **context)["pick"].choice

    def _say(self, step: str) -> None:
        self.steps.append(step[:300])

    def _outcome(self, before: str) -> None:
        """The model remembers nothing: the history must say how each step went, not only what was done."""
        s = self.j.snap
        bad = [p for p in s.problems if p.startswith(("http_", "navigation_failed", "empty", "blocked_"))]
        went = f"arrived at {s.title!r}" if page_key(s.url) != before else "same page" + ("" if self.j.tab.browser.changed else ", nothing changed")
        self.steps[-1] += f" => {went}" + (f", unusable: {'; '.join(bad)[:120]}" if bad else "")

    # ------------------------------------------------------------------ start
    def _start(self) -> None:
        if not self.left:
            raise _Stop("No tengo sitios donde buscar.")
        names = {f"site_{i}": f"{s.name}. {s.description}".strip() for i, s in enumerate(self.left)}
        self._go_to(self.left[int(self._choose("WEB_SITE", lambda o: Q.WEB_SITE(self.goal, o), names)[5:])])

    def _go_to(self, site: Site) -> None:
        self.left.remove(site)
        self._say(f"opened {site.name}")
        self.j.open(site.url)

    # ------------------------------------------------------------------ read
    def _read(self) -> None:
        """Everything on the page that was not judged yet. It ends early only when nothing is missing."""
        s = self.j.snap
        key = page_key(s.url)
        new = [u for u in dict.fromkeys(x.strip() for x in s.units) if u and (key, u) not in self.seen]
        if not new:
            return
        ids = {f"p{i}": u for i, u in enumerate(new)}
        self.unread[s.url] = len(ids)
        for group, page in self._split(ids, times=2):
            rest = dict(group)
            while rest and self.missing:
                needs = dict(enumerate(self.missing))
                q = {}
                for i, n in needs.items():
                    q[f"has_{i}"], q[f"which_{i}"] = Q.WEB_HAS(n), Q.WEB_WHICH(n, rest)
                ans = self._ask("WEB_READ", q, page=page, passages=rest)
                found = {}
                for i, n in needs.items():
                    if ans[f"has_{i}"].probability >= self.thr["WEB_HAS"]:
                        found.setdefault(ans[f"which_{i}"].choice, n)
                if not found:
                    break
                for p, n in found.items():
                    self.j.note(rest.pop(p), n)
                    self._say(f"noted: {group[p][:200]}")
                self._check()
            if not self.missing:
                self.unread.pop(s.url)
                return
            self.unread[s.url] -= len({k.split("_")[0] for k in group})
            self.seen |= {(key, ids[k.split("_")[0]]) for k in group}
        self.unread.pop(s.url)

    def _check(self) -> None:
        ans = self._ask("WEB_ANSWERED", {f"need_{i}": Q.WEB_ANSWERED(n) for i, n in enumerate(self.missing)})
        self.missing = [n for i, n in enumerate(self.missing) if ans[f"need_{i}"].probability < self.thr["WEB_ANSWERED"]]

    # ------------------------------------------------------------------ move
    @staticmethod
    def _id(a: Action) -> tuple:
        return (a.page, a.role, a.name or a.hint, a.context, a.href)

    @staticmethod
    def _describe(a: Action) -> str:
        return a.line().split("] ", 1)[1] + (f" -> {a.href}" if a.href else "") + (f" <{', '.join(a.marks)}>" if a.marks else "")

    def _out(self, a: Action, why: str) -> None:
        self.left_out[f"{self._describe(a)[:200]} ({self.j.snap.url}): {why}"] = None

    def _options(self) -> dict[str, Action]:
        """Every action of the page, except those that cannot be performed. The model decides which ones are dangerous."""
        can: dict[str, Action] = {}
        for a in self.j.snap.actions:
            if a.blocked:
                self._out(a, "covered by a dialog")
            elif "disabled" in a.state:
                self._out(a, "disabled by the page")
            elif self._id(a) in self.failed:
                self._out(a, self.failed[self._id(a)])
            else:
                can[f"o{len(can)}"] = a
        ask = {k: self._describe(a) for k, a in can.items() if self._id(a) not in self.risk}
        for group, page in self._split(ask) if ask else []:
            ans = self._ask("WEB_DANGER", {k: Q.WEB_DANGER(k) for k in group}, page=page, options=group)
            for k in group:
                me = self._id(can[k.split("_")[0]])
                self.risk[me] = max(self.risk.get(me, 0.0), ans[k].probability)
        for k, a in list(can.items()):
            if self.risk[self._id(a)] >= self.thr["WEB_DANGER"]:
                self._out(can.pop(k), f"dangerous for the model ({self.risk[self._id(a)]:.2f})")
        return can

    def _move(self) -> None:
        j, s = self.j, self.j.snap
        key = page_key(s.url)
        leave = {d: Q.WEB_MOVES[d] for d in s.dismiss if (key, d) not in self.failed}
        if not s.dismiss and any(x["id"] == "page" and x["at"] < 0.97 for x in s.scrollers) and (key, "scroll") not in self.failed:
            leave["scroll"] = Q.WEB_MOVES["scroll"]
        if len(j.tab.trail) > 1 or j.tab.opener in j.tabs:
            leave["back"] = Q.WEB_MOVES["back"]
        for i, site in enumerate(self.left):
            leave[f"site_{i}"] = f"Leave this and look in {site.name}. {site.description}".strip()
        leave["stop"] = Q.WEB_MOVES["stop"]
        by = self._options()
        good: dict[str, str] = {}
        page = {"title": s.title, "url": s.url, "notices": j.news + s.problems}
        for group, page in self._split({k: self._describe(a) for k, a in by.items()}, times=2) if by else []:
            ans = self._ask("WEB_NEXT", {"helps": Q.WEB_HELPS(self.goal), "next": Q.WEB_NEXT(self.goal, group)}, page=page, options=group)
            if ans["helps"].probability >= self.thr["WEB_HELPS"]:
                pick = ans["next"].choice.split("_")[0]
                good[pick] = group[ans["next"].choice]
        if good:
            short = {k: v for k, v in page.items() if k != "text"}
            return self._use(by[self._choose("WEB_NEXT", lambda o: Q.WEB_NEXT(self.goal, o), good, page=short)])
        pick = self._choose("WEB_LEAVE", lambda o: Q.WEB_LEAVE(self.goal, o), leave, page=page)
        if pick.startswith("site_"):
            return self._go_to(self.left[int(pick[5:])])
        self._say(pick)
        if pick == "stop":
            raise _Stop("No vi por dónde seguir.")
        if pick == "back":
            j.back()
        elif pick == "scroll":
            j.scroll()
            if not j.tab.browser.changed:
                self.failed[(key, "scroll")] = "nothing new"
        else:
            j.dismiss(pick)
            if j.snap.dismiss:
                self.failed[(key, pick)] = "it did not close"

    def _use(self, a: Action) -> None:
        j, me = self.j, self._id(a)
        key = page_key(j.snap.url)
        self._say(f'{a.role} "{a.name or a.hint}" on {j.snap.title}')

        def content() -> set:
            return set(j.snap.units) | {(b.role, b.name or b.hint, b.context, b.href) for b in j.snap.actions}
        seen = self.known.setdefault(key, set())
        seen |= content()
        try:
            if a.role in ("textbox", "searchbox"):
                site = urlsplit(j.snap.url).netloc
                texts = [w for w in self.words if (site, w) not in self.typed]
                if not texts:
                    raise ActionError("every text was already searched here")
                text = self._choose("WEB_TEXT", lambda o: Q.WEB_TEXT(self.goal, list(o)), dict.fromkeys(texts), field=self._describe(a))
                self.typed.add((site, text))
                self._say(f"typed: {text}")
                j.act(a, "fill", text)
                if a.form or not j.tab.browser.changed:
                    j.press("Enter")
            elif a.role == "select":
                ids = {f"v{i}": o for i, o in enumerate(a.options or []) if o != a.value}
                if not ids:
                    raise ActionError("a list without other values")
                v = self._choose("WEB_VALUE", lambda o: Q.WEB_VALUE(self.goal, o), ids, list=a.name)
                self._say(f"selected: {ids[v]}")
                j.act(a, "select", ids[v])
            else:
                j.act(a, "hover" if a.role == "hover menu" else "click")
        except ActionError as e:
            self.failed[me] = f"failed: {str(e)[:120]}"
            raise
        blocked = [p for p in j.snap.problems if p.startswith("blocked_")]
        if blocked:
            self.failed[me] = f"it tried to send something: {blocked[0]}"
            self._say("that tried to send something and was blocked")
        elif page_key(j.snap.url) == key and content() <= seen:
            self.failed[me] = "it showed nothing new"
