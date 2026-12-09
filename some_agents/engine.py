"""The generic decision loop: resolve menus, investigate typed values, respond with flows."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

from . import questions as Q
from .core import Context, Flow, Item, Menu, Selector, Skill, Source, TypedMenu
from .embeddings import Embedder
from .store import Store
from .system_one import Answer, SystemOne
from .topics import topic_candidates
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
}

DEFAULT_LIMITS = {"max_calls": 40, "max_search_iterations": 6, "max_pages": 3, "topic_candidates": 6}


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


class Engine:
    def __init__(self, system_one: SystemOne, embedder: Embedder, store: Store, skills: list[Skill],
                 thresholds: dict | None = None, limits: dict | None = None,
                 on_node: Callable[[dict], None] | None = None,
                 confirm: Callable[[str], bool] | None = None,
                 llm_write: Callable[[str, dict], str] | None = None,
                 ask_user: Callable[[str, list[str]], tuple[int, bool]] | None = None):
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

    # ------------------------------------------------------------------ public
    def handle(self, text: str, role: str = "master", now: datetime | None = None) -> str:
        mid = self.store.next_message_id()
        ctx = Context(now=now or datetime.now().astimezone(), message_id=mid, sender_role=role,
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
        ctx.update({k: v for k, v in context.items() if v is not None})
        return {"question": run.question, "context": ctx, "previous_choices": list(run.choices)}

    def _ask(self, run: Run, name: str, questions: dict, state: dict) -> dict[str, Answer]:
        run.calls += 1
        if run.calls > self.limits["max_calls"]:
            raise Reply("Esto requiere más pasos de los que tengo permitidos. ¿Puedes ser más específico?")
        res = self.s1.call(state, questions)
        out = {k: {"probability": round(a.probability, 3), "choice": a.choice,
                   "confidence": a.confidence} for k, a in res.answers.items()}
        self._log(run, "system_one", name, {"state": state, "questions": questions}, out, res.latency_ms, res.usage)
        return res.answers

    def _ask_one(self, run: Run, name: str, question: dict, state: dict) -> Answer:
        return self._ask(run, name, {name.lower(): question}, state)[name.lower()]

    def _record(self, run: Run, menu: str, choice, p: float | None = None) -> None:
        entry = {"menu": menu, "choice": choice}
        run.choices.append(entry)

    # ------------------------------------------------------------------ main loop
    def _run(self, run: Run) -> str:
        if run.ctx.last_turn:
            ans = self._ask_one(run, "REFERS_TO_PREVIOUS", Q.REFERS_TO_PREVIOUS(),
                                self._state(run, message_id=run.ctx.message_id, last_turn=run.ctx.last_turn))
            if ans.probability >= self.thr["REFERS_TO_PREVIOUS"]:
                return self._explain_previous(run)

        skills = {n: s for n, s in self.skills.items() if self._skill_allowed(s, run.ctx.sender_role)}
        options = {n: s.description for n, s in skills.items()}
        options["none"] = "The request is not about any of these skills."
        ans = self._ask_one(run, "PICK_SKILL", Q.PICK_SKILL(options), self._state(run))
        if ans.choice == "none" or ans.probability < self.thr["PICK_SKILL"]:
            raise Reply("No sé ayudarte con eso todavía.")
        self._record(run, "root", ans.choice)
        node = skills[ans.choice].root

        while isinstance(node, (Menu, TypedMenu)):
            node = self._resolve_typed(run, node) if isinstance(node, TypedMenu) else self._resolve_menu(run, node)
        if node is None:
            raise Reply("No sé qué hacer con eso.")
        return self._respond(run, node)

    def _skill_allowed(self, skill: Skill, role: str) -> bool:
        return role == "master" or bool(skill.guest_exposed)

    # ------------------------------------------------------------------ menus
    def _resolve_menu(self, run: Run, menu: Menu, param_store: dict | None = None):
        opts = {o.name: o for o in menu.resolve_options(run.ctx)}
        crit = {n: o.description for n, o in opts.items()}
        skill_menu = param_store is None  # engine trees (dates…) are only entered when ENOUGH_INFO is true
        if skill_menu:
            crit["none"] = "What the user asks for is not among these options."
        ans = self._ask_one(run, "MENU", Q.MENU(menu.instructions, crit),
                            self._state(run, current_menu={"name": menu.name}))
        if ans.choice == "none":
            raise Reply("No puedo hacer eso.")
        if ans.probability < self.thr["MENU"]:
            raise Reply("No estoy seguro de qué quieres hacer. ¿Puedes reformularlo?")
        opt = opts[ans.choice]
        self._record(run, menu.name, opt.name)
        target = run.params if param_store is None else param_store
        if menu.param:
            target[menu.param] = opt.name
        target.update(opt.sets)
        return opt.next

    def _resolve_typed(self, run: Run, tm: TypedMenu):
        tree_fn, resolver = TYPE_TREES[tm.param_type]
        tree = tree_fn()
        current = {"name": tm.param, "param_type": tm.param_type,
                   "options": {o.name: o.description for o in tree.resolve_options(run.ctx)}}
        ans = self._ask_one(run, "ENOUGH_INFO", Q.ENOUGH_INFO(), self._state(run, current_menu=current))
        enough = ans.probability >= self.thr["ENOUGH_INFO"]
        self._record(run, "enough_info", enough)
        if enough:
            tp: dict = {}
            node = tree
            while isinstance(node, Menu):
                node = self._resolve_menu(run, node, param_store=tp)
            self._settle_ambiguity(run, tm.param_type, tp)
            try:
                value = resolver(tp, run.ctx)
            except ValueError:
                raise Reply("Esa fecha no existe.")
            self._log(run, "code", "resolve_value", {"tree_params": tp}, {"value": value})
            run.params[tm.param] = value
        else:
            value, item = self._investigate(run, tm)
            run.params[tm.param] = value
            run.params[f"{tm.param}__item"] = item
        self._record(run, tm.param, str(value))
        return tm.next

    def _settle_ambiguity(self, run: Run, param_type: str, tp: dict) -> None:
        detect = TYPE_AMBIGUITIES.get(param_type)
        amb = detect(tp, run.ctx) if detect else None
        if amb is None:
            return
        values = [v for v, _ in amb.options]
        saved = run.ctx.prefs.get(amb.pref_key)
        if saved in values:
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

    # ------------------------------------------------------------------ investigation
    def _sources_for(self, run: Run, value_type: str) -> dict[str, Source]:
        out = {}
        for s in self.skills.values():
            if not self._skill_allowed(s, run.ctx.sender_role):
                continue
            for src in s.exports:
                if value_type in src.value_types:
                    out[src.id] = src
        return out

    def _investigate(self, run: Run, tm: TypedMenu):
        t = tm.param_type
        current = {"name": tm.param, "param_type": t}

        sel = self._ask_one(run, "PICK_SELECTOR", Q.PICK_SELECTOR(SELECTORS[t]), self._state(run, current_menu=current))
        selector = Selector(sel.choice, t)
        self._record(run, "selector", selector.name)

        topics = topic_candidates(run.question, self.embedder, k=self.limits["topic_candidates"])
        self._log(run, "code", "topic_candidates", {"question": run.question}, {"candidates": topics})
        sources = self._sources_for(run, t)
        used_targets: set[str] = set()
        exhausted: set[str] = set()

        def pick_target() -> str | None:
            left = [x for x in topics if x not in used_targets]
            if not left:
                return None
            a = self._ask_one(run, "PICK_SEARCH_TARGET", Q.PICK_SEARCH_TARGET(selector.name, left),
                              self._state(run, current_menu=current))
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
                a = self._ask_one(run, "PICK_SOURCE", Q.PICK_SOURCE(target, {k: v.description for k, v in left.items()}),
                                  self._state(run, current_menu=current))
                src = left[a.choice]
            self._record(run, "source", src.id)
            return src

        target = pick_target()
        source = pick_source(target) if target else None
        if not target or not source:
            raise Reply("No tengo dónde buscar eso.")
        page = 0
        accepted: list[Item] = []
        seq = 0

        for _ in range(self.limits["max_search_iterations"]):
            items, has_more = source.search(target, selector, page, run.ctx)
            for it in items:
                it.id = f"c{seq}"
                seq += 1
            self._log(run, "code", source.id, {"text": target, "selector": selector.name, "page": page},
                      {"items": {it.id: it.fields for it in items}, "has_more": has_more})
            if items:
                findings = {"source": source.id, "trusted": False, "items": {it.id: it.fields for it in items}}
                qs = {f"is_{it.id}": Q.IS_ABOUT(it.id, target) for it in items}
                ans = self._ask(run, "IS_ABOUT", qs, self._state(run, findings=findings))
                newly = [it for it in items if ans[f"is_{it.id}"].probability >= self.thr["IS_ABOUT"]]
                accepted += newly
                self._record(run, "accepted", [it.id for it in newly])

            valid = {}
            if accepted:
                valid["resolve"] = Q.NEXT_STEP_OPTIONS["resolve"]
            if has_more and page + 1 < self.limits["max_pages"]:
                valid["more_same_source"] = Q.NEXT_STEP_OPTIONS["more_same_source"]
            if any(k not in exhausted | {source.id} for k in sources):
                valid["other_source"] = Q.NEXT_STEP_OPTIONS["other_source"]
            if any(x not in used_targets | {target} for x in topics):
                valid["other_target"] = Q.NEXT_STEP_OPTIONS["other_target"]
            valid["give_up"] = Q.NEXT_STEP_OPTIONS["give_up"]

            if list(valid) == ["give_up"]:
                step = "give_up"
            else:
                accepted_view = {"target": target, "source": source.id,
                                 "accepted": {it.id: it.fields for it in accepted}}
                a = self._ask_one(run, "NEXT_STEP", Q.NEXT_STEP(valid), self._state(run, findings=accepted_view))
                step = a.choice
            self._record(run, "next_step", step)

            if step == "resolve":
                values = [(it.values[t], it) for it in accepted if t in it.values]
                chosen = apply_selector(selector, values, run.ctx.now)
                if chosen:
                    value, item = chosen
                    self._log(run, "code", "resolved",
                              {"selector": selector.name, "candidates": [i.id for _, i in values]},
                              {"param": tm.param, "value": value, "item": item.fields, "source": source.id,
                               "target": target})
                    return value, item
                step = "give_up"
            if step == "more_same_source":
                page += 1
            elif step == "other_source":
                exhausted.add(source.id)
                source = pick_source(target)
                page = 0
            elif step == "other_target":
                used_targets.add(target)
                target = pick_target()
                page = 0
            if step == "give_up" or source is None or target is None:
                break
        raise Reply(f'No encontré "{target}" en las fuentes disponibles.')

    # ------------------------------------------------------------------ respond
    def _respond(self, run: Run, flow: Flow) -> str:
        if run.ctx.sender_role != "master":
            allowed = any(flow.name.endswith(x.split(".")[-1]) for s in self.skills.values() for x in s.guest_exposed)
            if not allowed:
                self._log(run, "code", "permission_denied", {"flow": flow.name, "role": run.ctx.sender_role}, {})
                raise PermissionDenied(f"{run.ctx.sender_role} cannot use {flow.name}")
        if flow.effect == "irreversible" and not self.confirm(f"¿Confirmas {flow.name}?"):
            raise Reply("Acción cancelada.")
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

    # ------------------------------------------------------------------ history (minimal)
    def _explain_previous(self, run: Run) -> str:
        prev = run.ctx.last_turn["message_id"]
        resolved = [n for n in self.store.nodes(prev) if n["name"] == "resolved"]
        self._log(run, "code", "history.explain", {"message_id": prev}, {"resolved": len(resolved)})
        if not resolved:
            return "En el mensaje anterior no busqué nada: respondí con lo que me dijiste directamente."
        parts = []
        for n in resolved:
            o = n["output"]
            title = o["item"].get("title", "?")
            when = str(o["value"])[:10]
            try:
                when = fmt_date_es(datetime.fromisoformat(str(o["value"])).date())
            except ValueError:
                pass
            parts.append(f'tomé «{title}» del {when} (buscando "{o["target"]}" en {o["source"]})')
        return "En el mensaje anterior " + "; ".join(parts) + "."
