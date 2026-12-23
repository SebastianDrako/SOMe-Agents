"""The agent moves by itself through a place whose menus are not known in advance: every page is a menu.

    KEEP_SOMETHING   does this page state something important for the question?   → PICK_TO_KEEP, until nothing else is
    ANSWERS          is what was kept already the answer?                          → PICK_ANSWER → the next node
    IS_DANGEROUS     which options of the page are dangerous?                      (all of them, one question each)
    PAGE_MENU        which of the others leads to it?                              → another page

What the System One carries from one page to the next:
    previous_choices             the path, like any other menu: {"menu": <title of the page>, "choice": <what it chose, as shown>}
    context.findings.accepted    what it chose to keep, word for word, with the page it comes from
The text of a page travels only while the agent is on it (context.current_page).
"""

from __future__ import annotations

import json

from . import questions as Q
from .core import Explore, Page, PlaceError, PlaceOption
from .system_one import Capacity
from .topics import ngrams


def _tokens(x) -> int:
    return len(x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)) // 3 + 1  # too many rather than too few


def _groups(items: dict, count: int, room: int) -> list[dict]:
    """What does not fit in one request goes in several; nothing is dropped."""
    out, now, size = [], {}, 0
    for k, v in items.items():
        cost = _tokens({k: v})
        if now and (len(now) >= count or size + cost > room):
            out.append(now)
            now, size = {}, 0
        now[k] = v
        size += cost
    return out + [now] if now else out


def explore(engine, run, node: Explore):
    from .engine import Reply  # the engine imports this module
    cap = getattr(engine.s1, "capacity", None) or Capacity()
    room = int(min(cap.question_tokens, cap.request_tokens) * 0.7) - 1000
    place = node.open(run.params, run.ctx)
    kept: dict[str, dict] = {}   # what the System One chose to keep: {"c0": {text, section, page, url}}
    read: set = set()            # (url, line) already judged
    risk: dict[tuple, bool] = {}
    typed: set = set()
    titles: list[str] = []
    led: dict[tuple, str] = {}   # (page url, option) already chosen -> title of where it led
    last: tuple | None = None

    def state(**context) -> dict:
        found = {"source": run.skill, "trusted": False, "accepted": kept} if kept else None
        return engine._state(run, findings=found, **context)
    try:
        for step in range(engine.limits["max_page_steps"] + 1):
            page = place.look()
            title = page.title or page.url
            titles.append(title)
            if last:
                led[last] = title if page.url != last[0] else "this same page"
                last = None
            here = {"title": title, "url": page.url, "trusted": False}
            if page.notices:
                here["notices"] = page.notices
            if _keep(engine, run, page, here, kept, read, cap, room, state):
                a = engine._ask_one(run, "ANSWERS", Q.ANSWERS(run.question), state())
                if a.probability >= engine.thr["ANSWERS"]:
                    best = kept[engine._ask_one(run, "PICK_ANSWER", Q.PICK_ANSWER(list(kept)), state()).choice]
                    run.params[node.param] = {"text": best["text"], "section": best.get("section", ""), "title": best["page"],
                                              "url": best["url"], "findings": list(kept.values())}
                    engine._decide(run, {"key": f"{run.skill}/explore:{node.param}", "kind": "menu",
                                         "question": "Which page answered the question?", "chosen": best["page"],
                                         "options": {f["page"]: f["text"][:300] for f in kept.values()}})
                    return node.next
            if step == engine.limits["max_page_steps"]:
                break
            name, option = _choose(engine, run, page, here, risk, led, cap, room, state)
            if name == "none":
                engine._record(run, title, "none")
                break
            value = _value(engine, run, option, typed, here, cap, state) if option.asks else None
            engine._record(run, title, f'{option.name}: "{value}"' if value is not None else option.name)
            if not option.asks and name != "back":
                last = (page.url, option.key)
            try:
                place.choose(option, value)
            except PlaceError as e:
                engine._log(run, "code", "option_failed", {"page": page.url, "option": option.name}, {"error": str(e)})
        text = "No encontré la respuesta. Revisé: " + "; ".join(f"«{t}»" for t in dict.fromkeys(titles)) + "."
        if kept:
            text += " Lo más cercano fue: " + "; ".join(f"«{f['text']}» ({f['page']}, {f['url']})" for f in kept.values()) + "."
        raise Reply(text)
    except Reply as r:  # out of calls in the middle: what was kept is not lost
        if kept and "Lo más cercano" not in r.text:
            r.text += " Hasta ahora encontré: " + "; ".join(f"«{f['text']}» ({f['page']}, {f['url']})" for f in kept.values()) + "."
        raise
    finally:
        place.close()


def _keep(engine, run, page: Page, here: dict, kept: dict, read: set, cap: Capacity, room: int, state) -> bool:
    """The System One chooses what is worth keeping of this page. True if it kept something."""
    if all((page.url, shown) in read for shown, _ in page.lines):
        return False
    read |= {(page.url, shown) for shown, _ in page.lines}
    ids = {f"p{i}": shown for i, (shown, _) in enumerate(page.lines)}
    new = 0
    for group in _groups(ids, cap.options, room):
        left = dict(group)
        while left and new < engine.limits["max_kept_per_page"]:
            a = engine._ask_one(run, "KEEP_SOMETHING", Q.KEEP_SOMETHING(), state(current_page={**here, "text": "\n".join(left.values())}))
            if a.probability < engine.thr["KEEP_SOMETHING"]:
                break
            w = engine._ask_one(run, "PICK_TO_KEEP", Q.PICK_TO_KEEP(left), state(current_page=here)).choice
            del left[w]
            n = int(w[1:])
            section = next((q for s, q in reversed(page.lines[:n]) if s.lstrip("- ").startswith("# ")), "")
            item = {"text": page.lines[n][1], "page": here["title"], "url": page.url}
            if section:
                item["section"] = section
            kept[f"c{len(kept)}"] = item
            new += 1
    return new > 0


def _choose(engine, run, page: Page, here: dict, risk: dict, led: dict, cap: Capacity, room: int, state) -> tuple[str, PlaceOption | None]:
    by: dict[str, PlaceOption] = {}
    for o in page.options:
        name, n = o.name, 2
        while name in by or name == "none":  # two options that read the same
            name, n = f"{o.name} ({n})", n + 1
        by[name] = o
    shown = {n: o.description for n, o in by.items()}
    new = {n: d for n, d in shown.items() if by[n].key not in risk}
    for g in _groups(new, cap.questions, room // 6):
        # by id: the names come from the page and must not end up inside the instructions
        qs = {f"danger_{i}": Q.IS_DANGEROUS(f"o{i}") for i in range(len(g))}
        ans = engine._ask(run, "IS_DANGEROUS", qs, engine._state(
            run, current_page=here, options={f"o{i}": {"name": n, "about": d} for i, (n, d) in enumerate(g.items())}))
        for i, n in enumerate(g):
            risk[by[n].key] = ans[f"danger_{i}"].probability >= engine.thr["IS_DANGEROUS"]
    safe = {n: d for n, d in shown.items() if not risk[by[n].key]}
    if len(safe) < len(shown):
        engine._log(run, "code", "dangerous", {"page": page.url}, {"not_offered": [n for n in shown if n not in safe]})
    # previous_choices says it too, but the System One tends to repeat a choice unless the option itself says so
    for n in safe:
        if (page.url, by[n].key) in led:
            safe[n] = f'ALREADY CHOSEN from this page: it led to "{led[page.url, by[n].key]}", without the answer. {safe[n]}'
    extra = {"none": Q.PAGE_OPTIONS["none"]}
    text = {"text": page.content} if _tokens(page.content) < room // 2 else {}  # already read in full by KEEP_SOMETHING
    now = state(current_page={**here, **text})
    while True:
        groups = _groups(safe, cap.options - 1, room - _tokens(text))
        picks = [_pick(engine._ask_one(run, "PAGE_MENU", Q.PAGE_MENU({**g, **extra}), now)) for g in groups]
        good = [p for p in picks if p != "none"]
        if len(good) <= 1:
            return (good[0], by[good[0]]) if good else ("none", None)
        safe = {p: safe[p] for p in good}


def _pick(answer) -> str:
    """Several good options share the votes: "none" only wins if it has more than all of them together."""
    probs = {k: v for k, v in (answer.raw.get("probabilities") or {}).items() if k != "none"}
    if answer.choice != "none" or answer.probability >= 0.5 or not probs:
        return answer.choice
    return max(probs, key=probs.get)


def _value(engine, run, option: PlaceOption, typed: set, here: dict, cap: Capacity, state) -> str:
    """What to type (only words of the user's question) or which value of a list."""
    if option.asks == "text":
        texts = dict.fromkeys(t for t in [run.question] + ngrams(run.question, n_max=8) if (option.key, t) not in typed)
        make = lambda g: Q.WEB_TEXT(run.question, list(g))  # noqa: E731
    else:
        texts = dict.fromkeys(option.values)
        make = lambda g: Q.WEB_VALUE(run.question, g)  # noqa: E731
    now = state(current_page={**here, "field": option.name})
    while True:
        picks = [engine._ask_one(run, "PICK_TEXT", make(g), now).choice for g in _groups(texts, cap.options, 10**9)]
        if len(picks) <= 1:
            break
        texts = dict.fromkeys(picks)
    value = picks[0] if picks else run.question
    typed.add((option.key, value))
    return value
