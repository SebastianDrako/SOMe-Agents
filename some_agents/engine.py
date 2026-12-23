"""The generic decision loop: resolve menus, investigate typed values, respond with flows."""

from __future__ import annotations

import base64
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import Callable

from . import questions as Q
from .core import Context, Explore, Flow, Item, Menu, Selector, Skill, Source, TypedMenu
from .embeddings import Embedder
from .explore import explore
from .store import Store
from .system_one import Answer, SystemOne
from .topics import fragment_candidates, topic_candidates
from .types import SELECTORS, TYPE_AMBIGUITIES, TYPE_TREES, apply_selector, fmt_date_es

DEFAULT_THRESHOLDS = {
    "REFERS_TO_PREVIOUS": 0.7,
    "PICK_SKILL": 0.6,
    "MENU": 0.5,
    "ENOUGH_INFO": 0.5,
    "PICK_SELECTOR": 0.4,
    "PICK_SEARCH_TARGET": 0.3,
    "PICK_SOURCE": 0.3,
    "IS_ABOUT": 0.5,
    "SUFFICIENT": 0.5,
    "FOLLOW_UP": 0.5,
    "CHANGES_DECISION": 0.5,
    "ANCHOR": 0.5,
    "WHICH_DECISION": 0.5,
    "PICK_CLUE": 0.3,
    "PICK_FRAGMENT_SIZE": 0.3,
    "IS_SAFE": 0.5,
    "IS_CLUE": 0.5,
    "ANSWERS": 0.5,
    "FOLLOW": 0.5,
    "PICK_VALUE": 0.4,
    "PICK_ONE": 0.6,
    "PICK_FRAGMENT": 0.3,
    "KEEP_SOMETHING": 0.5,
    "IS_DANGEROUS": 0.5,
}

DEFAULT_LIMITS = {"max_calls": 50, "max_search_iterations": 6, "max_pages": 3, "topic_candidates": 8,
                  "reuse_ttl_minutes": 30, "max_hops": 3, "fragment_candidates": 8,
                  "max_page_steps": 20, "max_kept_per_page": 5}


def _dump_value(v) -> dict:
    if isinstance(v, datetime):
        return {"value": v.isoformat(), "value_kind": "datetime"}
    if isinstance(v, date):
        return {"value": v.isoformat(), "value_kind": "date"}
    return {"value": str(v), "value_kind": "text"}


def _load_value(d: dict):
    kind = d.get("value_kind")
    if kind == "datetime":
        return datetime.fromisoformat(d["value"])
    if kind == "date":
        return date.fromisoformat(d["value"])
    return d["value"]


def _show_value(v) -> str:
    return fmt_date_es(v) if isinstance(v, date) else f"«{v}»"


class Reply(Exception):
    """Ends the message early with a text for the user."""

    def __init__(self, text: str):
        super().__init__(text)
        self.text = text


class PermissionDenied(Exception):
    pass


@dataclass
class Run:
    """Per-message state."""

    question: str
    ctx: Context
    choices: list[dict] = field(default_factory=list)
    params: dict = field(default_factory=dict)
    node_seq: int = 0
    calls: int = 0
    skill: str | None = None
    trace: list[dict] = field(default_factory=list)      # structured decisions of this message
    # follow-ups: an edit of the previous message's trace
    mode: str = "new"                                    # new | continue | correct
    previous: dict | None = None                         # previous user message and answer (context)
    plan: dict = field(default_factory=dict)             # decision key -> previous decision to reuse
    prev_by_key: dict = field(default_factory=dict)
    exclude_options: dict = field(default_factory=dict)  # decision key -> option names not to offer
    exclude_items: set = field(default_factory=set)      # (source id, item source_id) not to accept
    ambiguity_override: dict = field(default_factory=dict)
    stale: set = field(default_factory=set)              # keys whose previous value no longer exists


class Engine:
    def __init__(self, system_one: SystemOne, embedder: Embedder, store: Store, skills: list[Skill],
                 thresholds: dict | None = None, limits: dict | None = None,
                 on_node: Callable[[dict], None] | None = None,
                 confirm: Callable[[str], bool] | None = None,
                 llm_write: Callable[[str, dict], str] | None = None,
                 ask_user: Callable[[str, list[str]], tuple[int, bool]] | None = None,
                 max_images: int = 0):
        self.s1 = system_one
        self.embedder = embedder
        self.store = store
        self.skills = {s.name: s for s in skills}
        self.thr = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
        self.limits = {**DEFAULT_LIMITS, **(limits or {})}
        self.on_node = on_node
        self.confirm = confirm or (lambda _msg: False)
        self.llm_write = llm_write
        self.ask_user = ask_user  # (question, option labels) -> (chosen index, remember?)
        self.max_images = max_images  # images per System One call (0: the provider does not take images)

    # ------------------------------------------------------------------ public
    def handle(self, text: str, role: str = "master", now: datetime | None = None) -> str:
        mid = self.store.next_message_id()
        ctx = Context(now=now or datetime.now().astimezone(), message_id=mid, sender_role=role, question=text,
                      last_turn=self.store.last_message(), prefs=self.store.prefs())
        for s in self.skills.values():
            ctx.services.update(s.services)
        run = Run(text, ctx)
        self._log(run, "user", "message", {"text": text, "role": role}, {})
        try:
            reply = self._run(run)
        except Reply as r:
            reply = r.text
        except PermissionDenied:
            reply = "No tengo permiso para hacer eso."
        self._log(run, "code", "trace", {"mode": run.mode},
                  {"question": run.question, "now": run.ctx.now.isoformat(), "decisions": run.trace})
        self._log(run, "code", "reply", {}, {"text": reply})
        self.store.save_message(mid, role, text, reply)
        return reply

    # ------------------------------------------------------------------ logging / calls
    def _log(self, run: Run, kind: str, name: str, inp: dict, out: dict, latency_ms: float | None = None,
             tokens: dict | None = None) -> None:
        run.node_seq += 1
        node = {"id": f"{run.ctx.message_id}/n{run.node_seq:02d}", "parent": run.ctx.message_id,
                "message_id": run.ctx.message_id, "kind": kind, "name": name, "input": inp, "output": out,
                "latency_ms": latency_ms, "tokens": tokens}
        self.store.save_node(node)
        if self.on_node:
            self.on_node(node)

    def _state(self, run: Run, **context) -> dict:
        ctx = {"now": run.ctx.now.isoformat(timespec="minutes"), "sender_role": run.ctx.sender_role}
        if run.previous:
            ctx["previous"] = run.previous
        ctx.update({k: v for k, v in context.items() if v is not None})
        return {"question": run.question, "context": ctx, "previous_choices": list(run.choices)}

    def _images_for(self, items: list[Item], findings: dict) -> list[dict]:
        """Attach the items' images (as untrusted data) and say in the findings which image belongs to which item."""
        images, owners = [], {}
        for it in items:
            for data, mime in it.images:
                if len(images) >= self.max_images:
                    break
                owners.setdefault(it.id, []).append(len(images))
                images.append({"mediaType": mime, "base64": base64.b64encode(data).decode("ascii")})
        if owners:
            findings["images"] = {k: f"image #{', #'.join(str(i) for i in v)}" for k, v in owners.items()}
        return images

    def _ask(self, run: Run, name: str, questions: dict, state: dict, images: list | None = None) -> dict[str, Answer]:
        # A choice with a single option is not a decision: answer it here, without a call.
        local = {k: q for k, q in questions.items() if q["type"] == "choice" and len(q["criteria"]) == 1}
        if local:
            answers = {}
            for k, q in local.items():
                only = next(iter(q["criteria"]))
                answers[k] = Answer("choice", {"type": "choice", "choice": only, "probabilities": {only: 1.0},
                                               "confidence": 1.0})
            self._log(run, "code", name, {"single_option": True}, {k: {"choice": a.choice} for k, a in answers.items()})
            rest = {k: q for k, q in questions.items() if k not in local}
            if rest:
                answers.update(self._ask(run, name, rest, state))
            return answers
        run.calls += 1
        if run.calls > self.limits["max_calls"]:
            raise Reply("Esto requiere más pasos de los que tengo permitidos. ¿Puedes ser más específico?")
        res = self.s1.call(state, questions, images or None)
        out = {k: {"probability": round(a.probability, 3), "choice": a.choice,
                   "confidence": a.confidence} for k, a in res.answers.items()}
        self._log(run, "system_one", name, {"state": state, "questions": questions, "images": len(images or [])},
                  out, res.latency_ms, res.usage)
        return res.answers

    def _ask_one(self, run: Run, name: str, question: dict, state: dict, images: list | None = None) -> Answer:
        return self._ask(run, name, {name.lower(): question}, state, images)[name.lower()]

    def _record(self, run: Run, menu: str, choice, reused: bool = False) -> None:
        entry = {"menu": menu, "choice": choice}
        if reused:
            entry["reused"] = True
        run.choices.append(entry)

    def _decide(self, run: Run, dec: dict) -> None:
        dec["id"] = f"d{len(run.trace) + 1}"
        run.trace.append(dec)

    def _reusable_choice(self, run: Run, key: str, names) -> str | None:
        dec = run.plan.get(key)
        if dec and dec.get("chosen") in names:
            self._log(run, "code", "reuse", {"key": key}, {"choice": dec["chosen"]})
            return dec["chosen"]
        return None

    # ------------------------------------------------------------------ main loop
    def _run(self, run: Run) -> str:
        if run.ctx.last_turn:
            ans = self._ask_one(run, "REFERS_TO_PREVIOUS", Q.REFERS_TO_PREVIOUS(),
                                self._state(run, message_id=run.ctx.message_id, last_turn=run.ctx.last_turn))
            if ans.probability >= self.thr["REFERS_TO_PREVIOUS"]:
                prev = self._previous_trace(run)
                lt = run.ctx.last_turn
                kind = self._ask_one(run, "FOLLOW_UP", Q.FOLLOW_UP(),
                                     self._state(run, previous={"user": lt["user"], "assistant": lt["assistant"]}))
                self._record(run, "follow_up", kind.choice)
                if kind.choice == "explain":
                    return self._explain_previous(run, prev)
                run.previous = {"user": lt["user"], "assistant": lt["assistant"]}
                if kind.choice == "continue":
                    self._plan_continue(run, prev)
                else:
                    self._plan_correct(run, prev)

        skills = {n: s for n, s in self.skills.items() if self._skill_allowed(s, run.ctx.sender_role)}
        options = {n: s.description for n, s in skills.items()
                   if n not in run.exclude_options.get("root", set())}
        choice = self._reusable_choice(run, "root", options)
        if choice is None:
            options["none"] = "The request is not about any of these skills."
            ans = self._ask_one(run, "PICK_SKILL", Q.PICK_SKILL(options), self._state(run))
            if ans.choice == "none" or ans.probability < self.thr["PICK_SKILL"]:
                raise Reply("No sé ayudarte con eso todavía.")
            choice = ans.choice
        run.skill = choice
        self._record(run, "root", choice, reused=choice == run.plan.get("root", {}).get("chosen"))
        self._decide(run, {"key": "root", "kind": "menu", "question": "Which skill handles the request?",
                           "chosen": choice, "options": {n: d for n, d in options.items() if n != "none"}})
        node = skills[choice].root

        while isinstance(node, (Menu, TypedMenu, Explore)):
            if isinstance(node, Explore):
                node = explore(self, run, node)
            else:
                node = self._resolve_typed(run, node) if isinstance(node, TypedMenu) else self._resolve_menu(run, node)
        if node is None:
            raise Reply("No sé qué hacer con eso.")
        return self._respond(run, node)

    def _skill_allowed(self, skill: Skill, role: str) -> bool:
        return role == "master" or bool(skill.guest_exposed)

    # ------------------------------------------------------------------ menus
    def _resolve_menu(self, run: Run, menu: Menu, param_store: dict | None = None):
        skill_menu = param_store is None  # engine trees (dates…) are only entered when ENOUGH_INFO is true
        key = f"{run.skill}/{menu.name}"
        opts = {o.name: o for o in menu.resolve_options(run.ctx)}
        if skill_menu:
            opts = {n: o for n, o in opts.items() if n not in run.exclude_options.get(key, set())}
        crit = {n: o.description for n, o in opts.items()}
        reused = self._reusable_choice(run, key, opts) if skill_menu else None
        if reused:
            opt = opts[reused]
        else:
            if skill_menu:
                crit["none"] = "What the user asks for is not among these options."
            ans = self._ask_one(run, "MENU", Q.MENU(menu.instructions, crit),
                                self._state(run, current_menu={"name": menu.name}))
            if ans.choice == "none":
                raise Reply("No puedo hacer eso.")
            if ans.probability < self.thr["MENU"]:
                raise Reply("No estoy seguro de qué quieres hacer. ¿Puedes reformularlo?")
            opt = opts[ans.choice]
        self._record(run, menu.name, opt.name, reused=bool(reused))
        if skill_menu:
            self._decide(run, {"key": key, "kind": "menu", "question": menu.instructions, "chosen": opt.name,
                               "options": {n: d for n, d in crit.items() if n != "none"}})
        target = run.params if param_store is None else param_store
        if menu.param:
            target[menu.param] = opt.name
        target.update(opt.sets)
        return opt.next

    def _resolve_typed(self, run: Run, tm: TypedMenu):
        key = f"{run.skill}/typed:{tm.param}"
        base = {"key": key, "kind": "typed", "question": f"Which {tm.param_type}?", "type": tm.param_type,
                "param": tm.param}

        if key in run.plan:  # a follow-up keeps this value: revalidate it against the source first
            restored = self._revalidate(run, run.plan[key])
            if restored is not None:
                value, item, dec = restored
                run.params[tm.param] = value
                run.params[f"{tm.param}__item"] = item
                self._log(run, "code", "reused_value", {"key": key}, {"value": value})
                self._record(run, tm.param, str(value), reused=True)
                self._decide(run, {**dec, "id": None})
                return tm.next

        if tm.param_type not in TYPE_TREES:  # values that can only be found, never stated (an item, a note…)
            return self._resolve_by_search(run, tm, base)
        tree_fn, resolver = TYPE_TREES[tm.param_type]
        ctx, anchored_to = run.ctx, None
        prev = run.prev_by_key.get(key)
        if run.mode == "continue" and prev and prev.get("value") and key not in run.stale:
            a = self._ask_one(run, "ANCHOR", Q.ANCHOR(), self._state(
                run, current_menu={"name": tm.param, "param_type": tm.param_type}, previous_value=prev["value"]))
            if a.choice == "relative_to_previous" and a.probability >= self.thr["ANCHOR"]:
                ref = _load_value(prev)
                ref_dt = ref if isinstance(ref, datetime) else datetime.combine(ref, run.ctx.now.timetz())
                ctx, anchored_to = replace(run.ctx, now=ref_dt), prev["value"]
            self._record(run, "anchor", a.choice)

        tree = tree_fn()
        current = {"name": tm.param, "param_type": tm.param_type,
                   "options": {o.name: o.description for o in tree.resolve_options(ctx)}}
        if tm.describes:
            current["describes"] = tm.describes
        if anchored_to:
            current["reference_value"] = anchored_to  # "today/tomorrow…" are read from this value
        ans = self._ask_one(run, "ENOUGH_INFO", Q.ENOUGH_INFO(), self._state(run, current_menu=current))
        enough = ans.probability >= self.thr["ENOUGH_INFO"]
        self._record(run, "enough_info", enough)
        if enough:
            tp: dict = {}
            node = tree
            while isinstance(node, Menu):
                node = self._resolve_menu(run, node, param_store=tp)
            amb = self._settle_ambiguity(run, tm.param_type, tp, key, ctx)
            try:
                value = resolver(tp, ctx)
            except ValueError:
                raise Reply("Esa fecha no existe.")
            self._log(run, "code", "resolve_value", {"tree_params": tp, "anchored_to": anchored_to}, {"value": value})
            run.params[tm.param] = value
            self._decide(run, {**base, **_dump_value(value), "how": "tree", "tree_params": tp,
                               "ambiguity": amb, "anchored_to": anchored_to})
        else:
            return self._resolve_by_search(run, tm, base)
        self._record(run, tm.param, str(value))
        return tm.next

    def _resolve_by_search(self, run: Run, tm: TypedMenu, base: dict):
        value, item, source, target, chain = self._investigate(run, tm)
        run.params[tm.param] = value
        run.params[f"{tm.param}__item"] = item
        self._decide(run, {**base, **_dump_value(value), "how": "search", "searched_for": target,
                           "source": source.id, "source_id": item.source_id, "source_version": source.version(),
                           "item_fields": item.fields, "chain": chain})
        self._record(run, tm.param, str(value))
        return tm.next

    def _source_by_id(self, source_id: str) -> Source | None:
        for s in self.skills.values():
            for src in s.exports:
                if src.id == source_id:
                    return src
        return None

    def _revalidate(self, run: Run, dec: dict):
        """Reuse a previous value only if its source still says the same. Returns (value, item, decision) or None."""
        value = _load_value(dec)
        if dec.get("how") != "search":
            return value, None, dict(dec)
        src = self._source_by_id(dec["source"])
        if src is None:
            return None
        if src.version() == dec.get("source_version"):
            item = Item(id="", fields=dec["item_fields"], values={dec["type"]: value}, source_id=dec["source_id"])
            return value, item, dict(dec)
        item = src.get(dec["source_id"])
        if item is not None and dec["type"] not in item.values and dec["type"] in src.extract_types:
            return value, item, {**dec, "source_version": src.version()}  # extracted from content that did not go away
        if item is None or dec["type"] not in item.values:
            run.stale.add(dec["key"])
            self._log(run, "code", "stale_value", {"key": dec["key"]}, {"reason": "deleted"})
            return None
        new = item.values[dec["type"]]
        self._log(run, "code", "stale_value", {"key": dec["key"]},
                  {"reason": "refreshed", "old": dec["value"], "new": new})
        return new, item, {**dec, **_dump_value(new), "item_fields": item.fields, "source_version": src.version()}

    def _settle_ambiguity(self, run: Run, param_type: str, tp: dict, key: str, ctx: Context) -> dict | None:
        detect = TYPE_AMBIGUITIES.get(param_type)
        amb = detect(tp, ctx) if detect else None
        if amb is None:
            return None
        values = [v for v, _ in amb.options]
        saved = run.ctx.prefs.get(amb.pref_key)
        override = run.ambiguity_override.get(key)
        if override in values:  # a correction of this very reading
            choice, how = override, "correction"
            if saved is not None and saved != override and self.ask_user:
                idx, _ = self.ask_user("Tenías guardada la otra opción como preferencia. ¿La cambio?",
                                       ["Sí, cámbiala", "No, solo esta vez"])
                if idx == 0:
                    self.store.set_pref(amb.pref_key, override)
                    run.ctx.prefs[amb.pref_key] = override
                    how = "correction+preference"
        elif saved in values:
            choice, how = saved, "preference"
        elif self.ask_user:
            idx, remember = self.ask_user(amb.question, [label for _, label in amb.options])
            choice, how = values[idx], "user"
            if remember:
                self.store.set_pref(amb.pref_key, choice)
                run.ctx.prefs[amb.pref_key] = choice
        else:
            choice, how = values[0], "default"  # nobody to ask: the nearest reading
        tp[amb.param] = choice
        self._log(run, "code", "ambiguity", {"key": amb.pref_key, "options": values},
                  {"choice": choice, "decided_by": how})
        self._record(run, "ambiguity", choice)
        return {"pref_key": amb.pref_key, "options": values, "choice": choice, "decided_by": how}

    # ------------------------------------------------------------------ investigation
    def _sources_for(self, run: Run) -> dict[str, Source]:
        """Every source the sender may read. Those that cannot give the value still give clues."""
        out = {}
        for s in self.skills.values():
            if not self._skill_allowed(s, run.ctx.sender_role):
                continue
            for src in s.exports:
                out[src.id] = src
        return out

    def _investigate(self, run: Run, tm: TypedMenu):
        """Find a typed value in the sources. Findings that name something else can be followed (multi-hop)."""
        t = tm.param_type
        current = {"name": tm.param, "param_type": t}
        if tm.describes:
            current["describes"] = tm.describes

        sel = self._ask_one(run, "PICK_SELECTOR", Q.PICK_SELECTOR(SELECTORS[t]), self._state(run, current_menu=current))
        if sel.probability < self.thr["PICK_SELECTOR"]:
            raise Reply("No estoy seguro de qué buscar. ¿Puedes decirlo de otra forma?")
        selector = Selector(sel.choice, t)
        self._record(run, "selector", selector.name)

        topics = topic_candidates(run.question, self.embedder, k=self.limits["topic_candidates"])
        self._log(run, "code", "topic_candidates", {"question": run.question}, {"candidates": topics})
        sources = self._sources_for(run)
        used_targets: set[str] = set()
        exhausted: set[str] = set()
        chain: list[dict] = []

        followed: set[tuple] = set()  # (source, item) already followed: never followed twice

        def established() -> list[dict]:
            return [{"found": h["fragment"], "in": h["finding"]} for h in chain]

        def provides(src: Source) -> bool:  # as data, or extracted from the content on demand
            return t in src.value_types or t in src.extract_types

        def gives(src: Source) -> str:
            return f"Gives {t} values." if provides(src) else f"Gives only context (no {t} values)."

        def pick_target() -> str | None:
            left = [x for x in topics if x not in used_targets]
            if not left:
                return None
            if used_targets:  # a retry: what is still unknown comes first
                q = Q.PICK_RETRY_TARGET(selector.name, sorted(used_targets), left)
            else:
                q = Q.PICK_SEARCH_TARGET(selector.name, left)
            a = self._ask_one(run, "PICK_SEARCH_TARGET", q, self._state(run, current_menu=current))
            if a.probability < self.thr["PICK_SEARCH_TARGET"]:
                return None
            self._record(run, "search_target", a.choice)
            return a.choice

        def pick_source(target: str) -> Source | None:
            left = {k: v for k, v in sources.items() if k not in exhausted}
            if not left:
                return None
            if len(left) == 1:  # a single option is not a decision
                src = next(iter(left.values()))
                self._log(run, "code", "PICK_SOURCE", {"options": list(left)}, {"choice": src.id, "single": True})
            else:
                crit = {k: f"{v.description} {gives(v)}" for k, v in left.items()}
                a = self._ask_one(run, "PICK_SOURCE", Q.PICK_SOURCE(target, crit),
                                  self._state(run, current_menu=current, established=established() or None))
                if a.probability < self.thr["PICK_SOURCE"]:
                    return None
                src = left[a.choice]
            self._record(run, "source", src.id)
            return src

        target = pick_target()
        goal = target  # what the user's question asks to find; hops change the target, never the goal
        source = pick_source(target) if target else None
        if not target or not source:
            raise Reply("No tengo dónde buscar eso.")
        page, accepted, seq = 0, [], 0
        last_target = target
        iterations = 0  # per hop; the call budget (max_calls) bounds the whole message

        while iterations < self.limits["max_search_iterations"]:
            iterations += 1
            items, has_more = source.search(target, selector, page, run.ctx)
            excluded = [it for it in items if (source.id, it.source_id) in run.exclude_items]
            if excluded:  # a correction said these were wrong
                items = [it for it in items if it not in excluded]
                self._log(run, "code", "excluded", {}, {"items": [it.fields for it in excluded]})
            for it in items:
                it.id = f"c{seq}"
                seq += 1
            self._log(run, "code", source.id, {"text": target, "selector": selector.name, "page": page},
                      {"items": {it.id: it.fields for it in items}, "has_more": has_more})
            if items:
                findings = {"source": source.id, "trusted": False, "items": {it.id: it.fields for it in items}}
                if chain:  # what earlier hops established, so conditions of the question can be checked
                    findings["established"] = [{"found": h["fragment"], "in": h["finding"]} for h in chain]
                # A source that gives the value is asked "is this it?"; one that only gives context, "is this a clue?"
                ask = ("IS_ABOUT", Q.IS_ABOUT) if provides(source) else ("IS_CLUE", Q.IS_CLUE)
                qs = {f"is_{it.id}": ask[1](it.id, target) for it in items}
                imgs = self._images_for(items, findings)
                ans = self._ask(run, ask[0], qs, self._state(run, findings=findings), imgs)
                newly = [it for it in items if ans[f"is_{it.id}"].probability >= self.thr[ask[0]]
                         and (source.id, it.source_id) not in followed]
                for it in newly:
                    it.origin = source.id
                accepted += newly
                self._record(run, "accepted", [it.id for it in newly])

            def can_give(it: Item) -> bool:
                src = sources.get(getattr(it, "origin", source.id), source)
                return t in it.values or t in src.extract_types
            resolvable = [it for it in accepted if can_give(it)]
            view = {"target": target, "source": source.id, "gives": gives(source),
                    "accepted": {it.id: it.fields for it in accepted}}
            if chain:
                view["established"] = established()
            step = None
            # 1. Is one of them already the answer?  2. Does one name the next thing to search?  (separate calls:
            # the second only matters if the first says no)
            if resolvable:
                imgs = self._images_for(resolvable, view)
                a = self._ask_one(run, "ANSWERS", Q.ANSWERS(target), self._state(run, findings=view), imgs)
                if a.probability >= self.thr["ANSWERS"]:
                    step = "resolve"
            if step is None and accepted and len(chain) < self.limits["max_hops"]:
                a = self._ask_one(run, "FOLLOW", Q.FOLLOW(), self._state(run, findings=view))
                if a.probability >= self.thr["FOLLOW"]:
                    step = "follow_finding"
            if step is None:
                # 3. Where to look next
                valid = {}
                if has_more and page + 1 < self.limits["max_pages"]:
                    valid["more_same_source"] = Q.NEXT_STEP_OPTIONS["more_same_source"]
                untried = any(k not in exhausted | {source.id} for k in sources)
                if untried:
                    valid["other_source"] = Q.NEXT_STEP_OPTIONS["other_source"]
                following = bool(chain) and target == chain[-1]["fragment"]
                if any(x not in used_targets | {target} for x in topics) and not (following and untried):
                    # a clue just followed is searched in every source before it is abandoned
                    valid["other_target"] = Q.NEXT_STEP_OPTIONS["other_target"]
                valid["give_up"] = Q.NEXT_STEP_OPTIONS["give_up"]
                if list(valid) == ["give_up"]:
                    step = "give_up"
                else:
                    view["other_sources"] = {k: f"{v.description} {gives(v)}" for k, v in sources.items()
                                             if k not in exhausted | {source.id}}
                    step = self._ask_one(run, "NEXT_STEP", Q.NEXT_STEP(valid), self._state(run, findings=view)).choice
            self._record(run, "next_step", step)

            if step == "resolve":
                values = []
                for it in resolvable:
                    src = sources.get(getattr(it, "origin", source.id), source)
                    values += [(v, it) for v in self._values_of(run, src, it, t, goal)]
                if t == "item" and selector.name == "best" and len({id(i) for _, i in values}) > 1:
                    values = self._pick_one(run, values, goal)
                chosen = apply_selector(selector, values, run.ctx.now)
                if chosen:
                    value, item = chosen
                    src = sources.get(getattr(item, "origin", source.id), source)
                    self._log(run, "code", "resolved",
                              {"selector": selector.name, "candidates": [i.id for _, i in values]},
                              {"param": tm.param, "value": value, "item": item.fields, "source": src.id,
                               "target": target, "chain": chain})
                    return value, item, src, target, chain
                step = "give_up"
            if step == "follow_finding":
                hop = self._follow_finding(run, accepted, goal, used_targets, established())
                if hop is None:
                    step = "give_up"
                else:
                    clue, fragment = hop
                    followed.add((getattr(clue, "origin", source.id), clue.source_id))
                    chain.append({"target": target, "source": getattr(clue, "origin", source.id),
                                  "finding": clue.fields, "source_id": clue.source_id, "fragment": fragment})
                    self._record(run, "follow", fragment)
                    used_targets.update({target, fragment})
                    target, page, accepted, exhausted, iterations = fragment, 0, [], set(), 0
                    source = pick_source(target)
            elif step == "more_same_source":
                page += 1
            elif step == "other_source":
                exhausted.add(source.id)
                source = pick_source(target)
                page = 0
            elif step == "other_target":
                used_targets.add(target)
                target = pick_target()
                goal = target or goal
                page, accepted = 0, []  # findings were judged against the previous phrase
            last_target = target or last_target
            if step == "give_up" or source is None or target is None:
                break
        raise Reply(f'No encontré "{last_target}" en las fuentes disponibles.')

    def _pick_one(self, run: Run, values: list[tuple], goal: str) -> list[tuple]:
        """Several accepted findings for one item: the System One picks; if it is not sure, the user does."""
        by_id = {it.id: (v, it) for v, it in values}
        items = [it for _, it in by_id.values()]
        findings = {"trusted": False, "items": {it.id: it.fields for it in items}}
        imgs = self._images_for(items, findings)
        a = self._ask_one(run, "PICK_ONE", Q.PICK_ONE(goal, list(by_id)), self._state(run, findings=findings), imgs)
        if a.probability >= self.thr["PICK_ONE"]:
            return [by_id[a.choice]]
        if self.ask_user:
            labels = [" · ".join(str(v) for k, v in it.fields.items() if k in ("title", "subject", "from", "text"))[:120]
                      for it in items]
            idx, _ = self.ask_user("Encontré varios. ¿Cuál quieres decir?", labels)
            self._log(run, "code", "pick_one_user", {}, {"choice": items[idx].id})
            return [by_id[items[idx].id]]
        return [by_id[a.choice]]

    def _values_of(self, run: Run, src: Source, item: Item, t: str, goal: str) -> list:
        """The typed value(s) an accepted item gives: from its fields, or extracted from its content on demand."""
        if t in item.values:
            return [item.values[t]]
        try:
            cands = src.extract(item, t, run.ctx)
        except Exception as e:  # extraction is a convenience: a failure means no value, never a crash
            self._log(run, "code", "extract_failed", {"item": item.id}, {"error": str(e)})
            return []
        self._log(run, "code", "extracted", {"item": item.id, "type": t},
                  {"candidates": [{"value": v, "info": info} for v, info in cands]})
        if len(cands) <= 1:
            return [v for v, _ in cands]
        labels = {(v.isoformat() if hasattr(v, "isoformat") else str(v)): (v, info) for v, info in cands}
        a = self._ask_one(run, "PICK_VALUE", Q.PICK_VALUE(t, goal, list(labels)), self._state(
            run, findings={"trusted": False, "item": item.fields,
                           "candidates": {k: info for k, (_, info) in labels.items()}}))
        if a.probability < self.thr["PICK_VALUE"]:
            return []
        return [labels[a.choice][0]]

    def _follow_finding(self, run: Run, accepted: list[Item], goal: str, used: set[str], established: list[dict]):
        """Turn an accepted finding into the next thing to search for. Returns (finding, fragment) or None.

        The fragment comes from untrusted data, so: its size is chosen by the System One within the engine's cap,
        candidates are the n-grams closest to the target, each one must pass IS_SAFE, and it only feeds read-only
        searches.
        """
        pool = list(accepted)
        while pool:
            if len(pool) == 1:
                clue = pool[0]
            else:
                crit = {it.id: None for it in pool}
                a = self._ask_one(run, "PICK_CLUE", Q.PICK_CLUE(goal, crit), self._state(
                    run, findings={"trusted": False, "items": {it.id: it.fields for it in pool}}))
                if a.probability < self.thr["PICK_CLUE"]:
                    return None
                clue = next(it for it in pool if it.id == a.choice)
            pool.remove(clue)
            finding = {"trusted": False, "items": {clue.id: clue.fields}}

            size = self._ask_one(run, "PICK_FRAGMENT_SIZE", Q.PICK_FRAGMENT_SIZE(goal),
                                 self._state(run, findings=finding))
            if size.probability < self.thr["PICK_FRAGMENT_SIZE"]:
                continue
            text = " ".join(str(v) for v in clue.fields.values() if isinstance(v, str))
            # candidates closest to the whole question (not to the last fragment), never something already followed
            frags = [f for f in fragment_candidates(text, run.question, self.embedder, size.choice,
                                                    k=self.limits["fragment_candidates"])
                     if f not in used]
            self._log(run, "code", "fragment_candidates", {"finding": clue.id, "size": size.choice},
                      {"fragments": frags})
            if not frags:
                continue
            ids = {f"f{i}": f for i, f in enumerate(frags)}
            ans = self._ask(run, "IS_SAFE", {f"safe_{k}": Q.IS_SAFE(k) for k in ids},
                            self._state(run, fragments={"trusted": False, "items": ids}))
            safe = [f for k, f in ids.items() if ans[f"safe_{k}"].probability >= self.thr["IS_SAFE"]]
            self._log(run, "code", "safe_fragments", {}, {"safe": safe, "rejected": [f for f in frags if f not in safe]})
            if not safe:
                continue
            pick = self._ask_one(run, "PICK_FRAGMENT", Q.PICK_FRAGMENT(goal, safe),
                                 self._state(run, findings=finding, established=established or None))
            if pick.probability < self.thr["PICK_FRAGMENT"]:
                continue
            return clue, pick.choice
        return None

    # ------------------------------------------------------------------ respond
    def _respond(self, run: Run, flow: Flow) -> str:
        if run.ctx.sender_role != "master":
            allowed = any(flow.name.endswith(x.split(".")[-1]) for s in self.skills.values() for x in s.guest_exposed)
            if not allowed:
                self._log(run, "code", "permission_denied", {"flow": flow.name, "role": run.ctx.sender_role}, {})
                raise PermissionDenied(f"{run.ctx.sender_role} cannot use {flow.name}")
        if flow.prepare:
            prepared = flow.prepare(run.params, run.ctx)
            self._log(run, "flow", f"{flow.name}.prepare", {}, prepared)
            run.params.update(prepared)
        if flow.effect == "irreversible":
            text = (flow.confirm or "¿Confirmas {flow}?").format(flow=flow.name, **run.params)
            ok = self.confirm(text)
            self._log(run, "code", "confirmation", {"flow": flow.name}, {"approved": ok})
            if not ok:
                raise Reply("No lo hice: no lo confirmaste.")
        data = flow.run(run.params, run.ctx)
        text = flow.response.render(data)
        self._log(run, "flow", flow.name, {"params": run.params}, {"data": data, "text": text})

        ans = self._ask_one(run, "SUFFICIENT", Q.SUFFICIENT(), self._state(run, response=text))
        if ans.probability < self.thr["SUFFICIENT"] and self.llm_write:
            payload = {"now": run.ctx.now.isoformat(timespec="minutes"), "static_response": text, "flow_data": data,
                       "resolved_from": {k[: -len("__item")]: v.fields for k, v in run.params.items()
                                         if k.endswith("__item") and v is not None}}
            try:
                t0 = datetime.now()
                written = self.llm_write(run.question, payload)
                ms = (datetime.now() - t0).total_seconds() * 1000
                if written:
                    text = written
                self._log(run, "llm", "write", {"payload": payload}, {"text": written}, ms)
            except Exception as e:  # the static answer is always a valid fallback
                self._log(run, "llm", "write_failed", {}, {"error": str(e)})
        return text

    # ------------------------------------------------------------------ follow-ups
    def _previous_trace(self, run: Run) -> dict | None:
        for n in reversed(self.store.nodes(run.ctx.last_turn["message_id"])):
            if n["name"] == "trace":
                return n["output"]
        return None

    @staticmethod
    def _describe(dec: dict) -> dict:
        """What the System One needs to judge a previous decision: its question, outcome and alternatives."""
        if dec["kind"] == "menu":
            return {"question": dec["question"], "chosen": dec["chosen"], "options": dec["options"]}
        out = {"question": dec["question"], "type": dec["type"], "value": dec["value"]}
        if dec.get("how") == "search":
            out.update(searched_for=dec["searched_for"],
                       found=dec["item_fields"].get("title") or dec["item_fields"].get("text"))
            if dec.get("chain"):
                out["followed"] = [h["fragment"] for h in dec["chain"]]
        else:
            out["from"] = "the user's own words"
        return out

    def _plan_continue(self, run: Run, prev: dict | None) -> None:
        run.mode = "continue"
        decs = (prev or {}).get("decisions") or []
        run.prev_by_key = {d["key"]: d for d in decs}
        if not decs:
            return
        age_min = (run.ctx.now - datetime.fromisoformat(prev["now"])).total_seconds() / 60
        if age_min > self.limits["reuse_ttl_minutes"]:  # too old to trust: resolve everything again
            self._log(run, "code", "reuse_expired", {"age_minutes": round(age_min)}, {})
            return
        described = {d["id"]: self._describe(d) for d in decs}
        state = self._state(run, previous={"user": prev["question"], "decisions": described})
        ans = self._ask(run, "CHANGES_DECISION", {f"changes_{d['id']}": Q.CHANGES_DECISION(d["id"]) for d in decs},
                        state)
        for d in decs:
            if ans[f"changes_{d['id']}"].probability < self.thr["CHANGES_DECISION"]:
                run.plan[d["key"]] = d

    def _plan_correct(self, run: Run, prev: dict | None) -> None:
        run.mode = "correct"
        if not prev:
            return
        decs = prev.get("decisions") or []
        run.question = f"{prev['question']} — {run.question}"  # both are the user's own words
        run.prev_by_key = {d["key"]: d for d in decs}
        if not decs:
            return
        described = {d["id"]: self._describe(d) for d in decs}
        crit = {d["id"]: f"{d['question']} → {d.get('chosen') or d.get('value')}" for d in decs}
        a = self._ask_one(run, "WHICH_DECISION", Q.WHICH_DECISION(crit),
                          self._state(run, previous={"user": prev["question"], "decisions": described}))
        pos = next(i for i, d in enumerate(decs) if d["id"] == a.choice)
        wrong = decs[pos]
        for d in decs[:pos]:  # decisions before the wrong one stay; it and the later ones are redone
            run.plan[d["key"]] = d
        if wrong["kind"] == "menu":
            run.exclude_options.setdefault(wrong["key"], set()).add(wrong["chosen"])
        elif wrong.get("how") == "search":
            run.exclude_items.add((wrong["source"], wrong["source_id"]))
        elif wrong.get("ambiguity"):
            amb = wrong["ambiguity"]
            others = [v for v in amb["options"] if v != amb["choice"]]
            if others:
                run.ambiguity_override[wrong["key"]] = others[0]
        self._log(run, "code", "correction_plan", {"wrong": wrong["key"]},
                  {"kept": [d["key"] for d in decs[:pos]]})

    def _explain_previous(self, run: Run, prev: dict | None) -> str:
        searched = [d for d in (prev or {}).get("decisions", []) if d.get("how") == "search"]
        self._log(run, "code", "history.explain", {"message_id": run.ctx.last_turn["message_id"]},
                  {"searched": len(searched)})
        explored = [d for d in (prev or {}).get("decisions", []) if "/explore:" in d["key"]]
        if explored:
            return "En el mensaje anterior navegué y me quedé con esto: " + "; ".join(
                f"«{text}» ({page})" for d in explored for page, text in d["options"].items()) + "."
        if not searched:
            return "En el mensaje anterior no busqué nada: respondí con lo que me dijiste directamente."
        parts = []
        for d in searched:
            fields = d["item_fields"]
            title = fields.get("title") or fields.get("subject") or fields.get("text", "?")
            part = f'tomé «{title}» ({_show_value(_load_value(d))}) buscando "{d["searched_for"]}" en {d["source"]}'
            for hop in d.get("chain") or []:
                part += f', a partir de "{hop["fragment"]}" que encontré en {hop["source"]}'
            src = self._source_by_id(d["source"])
            if src is not None and src.version() != d.get("source_version"):  # history, but say if it changed
                now_item = src.get(d["source_id"])
                if now_item is None:
                    part += "; ese evento ya no existe"
                elif now_item.values.get(d["type"]) != _load_value(d):
                    part += f"; desde entonces cambió a {_show_value(now_item.values[d['type']])}"
            parts.append(part)
        return "En el mensaje anterior " + "; ".join(parts) + "."
