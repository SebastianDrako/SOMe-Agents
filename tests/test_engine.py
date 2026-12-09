"""Engine tests with a scripted System One and the hash embedder (offline, no credits)."""

from __future__ import annotations

import importlib.util
import sys
from datetime import date, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from some_agents.core import Context, Selector  # noqa: E402
from some_agents.embeddings import HashEmbedder  # noqa: E402
from some_agents.engine import Engine  # noqa: E402
from some_agents.store import Store  # noqa: E402
from some_agents.system_one import Answer, CallResult  # noqa: E402
from some_agents.topics import ngrams  # noqa: E402
from some_agents.types import apply_selector, resolve_date  # noqa: E402

NOW = datetime(2026, 12, 7, 10, 0)  # Monday


class ScriptedSystemOne:
    """Answers by question name. `script` maps a question key to a choice name or a noul value;
    IS_ABOUT questions are answered with `about(item_fields)`."""

    model = "scripted"

    def __init__(self, script: dict, about=None):
        self.script = script
        self.about = about or (lambda fields: 0.0)
        self.calls: list[dict] = []

    def call(self, state, questions, images=None):
        self.calls.append({"state": state, "questions": questions})
        answers = {}
        for key, q in questions.items():
            if key.startswith("is_"):
                item = state["context"]["findings"]["items"][key[3:]]
                answers[key] = Answer("noul", {"type": "noul", "noul": self.about(item)})
                continue
            if key in ("answers", "follow") and key not in self.script:
                # scripts written for the old single NEXT_STEP: "resolve" means "it answers"; no hops
                ns = self.script.get("next_step")
                if key == "follow":
                    value = 0.0
                elif callable(ns):
                    value = 1.0 if ns(state, {"criteria": {"resolve": None, "give_up": None}}) == "resolve" else 0.0
                else:
                    value = 1.0 if ns == "resolve" else 0.0
                answers[key] = Answer("noul", {"type": "noul", "noul": value})
                continue
            value = self.script[key] if not callable(self.script.get(key)) else self.script[key](state, q)
            if q["type"] == "noul":
                answers[key] = Answer("noul", {"type": "noul", "noul": value})
            else:
                assert value in q["criteria"], f"{key}: {value} not in {list(q['criteria'])}"
                probs = {o: (1.0 if o == value else 0.0) for o in q["criteria"]}
                answers[key] = Answer("choice", {"type": "choice", "choice": value, "probabilities": probs,
                                                 "confidence": 1.0})
        return CallResult(answers, {}, 1.0)


def _load_calendar_skill(tmp_path: Path, embedder):
    ics = tmp_path / "calendar.ics"
    ev = [("Control médico general", "20261015T070000", "20261015T073000"),
          ("Reunión: proyecto app médica", "20261209T100000", "20261209T103000"),
          ("Control cardiología – Dr. Méndez", "20360314T090000", "20360314T100000"),
          ("Reunión de equipo", "20360314T080000", "20360314T083000"),
          ("Almuerzo", "20360314T120000", "20360314T130000"),
          ("Reunión de equipo", "20261208T090000", "20261208T093000")]
    body = ["BEGIN:VCALENDAR"]
    for i, (t, s, e) in enumerate(ev):
        body += ["BEGIN:VEVENT", f"UID:{i}", f"DTSTART:{s}", f"DTEND:{e}", f"SUMMARY:{t}", "END:VEVENT"]
    body.append("END:VCALENDAR")
    ics.write_text("\n".join(body), encoding="utf-8")
    spec = importlib.util.spec_from_file_location("cal_skill", ROOT / "SOMe-Skills" / "calendar" / "skill.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.build({"ics_path": str(ics), "search": {"k": 5}, "work_hours": [8, 19]}, embedder, ROOT)


@pytest.fixture
def setup(tmp_path):
    emb = HashEmbedder()
    store = Store(tmp_path / "t.db")
    skill = _load_calendar_skill(tmp_path, emb)
    return emb, store, skill


def test_search_flow_finds_far_future_appointment(setup):
    emb, store, skill = setup
    s1 = ScriptedSystemOne({
        "pick_skill": "calendar", "menu": "check_availability", "enough_info": 0.05,
        "pick_selector": "next", "pick_search_target": lambda st, q: "cita médica" if "cita médica" in q["criteria"] else next(iter(q["criteria"])),
        "next_step": "resolve", "sufficient": 0.9,
    }, about=lambda f: 0.95 if "cardiología" in f["title"] else 0.02)
    eng = Engine(s1, emb, store, [skill])
    reply = eng.handle("¿El día de mi próxima cita médica, a dónde tengo un espacio libre?", now=NOW)
    assert reply == "El 14 de marzo de 2036 tienes libre: 08:30–09:00, 10:00–12:00 y 13:00–19:00."


def test_selector_filters_past_events_before_vector(setup):
    emb, store, skill = setup
    src = skill.exports[0]
    ctx = Context(now=NOW, message_id="m")
    items, _ = src.search("control médico", Selector("next", "date"), 0, ctx)
    assert all(datetime.fromisoformat(i.fields["start"]) >= NOW for i in items)


def test_refers_to_previous_explains_last_resolution(setup):
    emb, store, skill = setup
    script = {"pick_skill": "calendar", "menu": "check_availability", "enough_info": 0.05, "pick_selector": "next",
              "pick_search_target": lambda st, q: next(iter(q["criteria"])), "next_step": "resolve",
              "sufficient": 0.9, "refers_to_previous": 0.95, "follow_up": "explain"}
    s1 = ScriptedSystemOne(script, about=lambda f: 0.95 if "cardiología" in f["title"] else 0.02)
    eng = Engine(s1, emb, store, [skill])
    script["refers_to_previous"] = 0.0
    eng.handle("¿El día de mi próxima cita médica, a dónde tengo un espacio libre?", now=NOW)
    script["refers_to_previous"] = 0.95
    reply = eng.handle("¿Qué cita tomaste?", now=NOW)
    assert "Control cardiología" in reply and "14 de marzo de 2036" in reply


def test_dependent_questions_are_never_grouped(setup):
    """Rule 2: ENOUGH_INFO and PICK_SEARCH_TARGET must be in separate calls."""
    emb, store, skill = setup
    s1 = ScriptedSystemOne({"pick_skill": "calendar", "menu": "check_availability", "enough_info": 0.05,
                            "pick_selector": "next", "pick_search_target": lambda st, q: next(iter(q["criteria"])),
                            "next_step": "give_up", "sufficient": 0.9}, about=lambda f: 0.0)
    Engine(s1, emb, store, [skill]).handle("¿Mi próxima cita médica?", now=NOW)
    for c in s1.calls:
        keys = set(c["questions"])
        assert not ({"enough_info", "pick_search_target"} <= keys)


def test_not_found_is_a_valid_answer(setup):
    emb, store, skill = setup
    s1 = ScriptedSystemOne({"pick_skill": "calendar", "menu": "check_availability", "enough_info": 0.05,
                            "pick_selector": "next", "pick_search_target": lambda st, q: next(iter(q["criteria"])),
                            "next_step": "give_up", "sufficient": 0.9}, about=lambda f: 0.0)
    reply = Engine(s1, emb, store, [skill]).handle("¿Mi próxima cita con el veterinario?", now=NOW)
    assert reply.startswith("No encontré")


def test_unknown_request(setup):
    emb, store, skill = setup
    s1 = ScriptedSystemOne({"pick_skill": "none"})
    assert Engine(s1, emb, store, [skill]).handle("¿Cómo está el clima?", now=NOW) == "No sé ayudarte con eso todavía."


@pytest.mark.parametrize("params,expected", [
    ({"kind": "tomorrow"}, date(2026, 12, 8)),
    ({"kind": "weekday", "weekday": "thursday", "which": "this"}, date(2026, 12, 10)),
    ({"kind": "weekday", "weekday": "thursday", "which": "next"}, date(2026, 12, 17)),
    ({"kind": "offset", "unit": "weeks", "direction": "ago", "amount": "2"}, date(2026, 11, 23)),
    ({"kind": "offset", "unit": "months", "direction": "ahead", "amount": "3"}, date(2027, 3, 7)),
    ({"kind": "pick_date", "year": "2036", "month": "march", "day": "14"}, date(2036, 3, 14)),
])
def test_date_resolvers(params, expected):
    assert resolve_date(params, Context(now=NOW, message_id="m")) == expected


def test_invalid_date_raises():
    with pytest.raises(ValueError):
        resolve_date({"kind": "pick_date", "year": "2027", "month": "february", "day": "31"},
                     Context(now=NOW, message_id="m"))


def test_selectors():
    vals = [(datetime(2025, 1, 1), "a"), (datetime(2036, 3, 14), "b"), (datetime(2037, 6, 2), "c")]
    assert apply_selector(Selector("next", "date"), vals, NOW)[1] == "b"
    assert apply_selector(Selector("last", "date"), vals, NOW)[1] == "a"
    assert apply_selector(Selector("latest", "date"), vals, NOW)[1] == "c"


def test_ngrams_skip_stopword_edges():
    g = ngrams("¿El día de mi próxima cita médica?")
    assert "próxima cita médica" in g and "cita médica" in g
    assert not any(x.startswith("de ") or x.endswith(" mi") for x in g)


BASE = {"refers_to_previous": 0.0, "pick_skill": "calendar", "menu": "check_availability", "enough_info": 0.05, "pick_selector": "next",
        "pick_search_target": lambda st, q: next(iter(q["criteria"])), "sufficient": 0.9}


def _many_traps(tmp_path, embedder):
    """Cardiology appointment far in the future, behind many similar-looking events."""
    ics = tmp_path / "many.ics"
    body = ["BEGIN:VCALENDAR"]
    titles = [f"Cita médica falsa {i}" for i in range(12)] + ["Control cardiología – Dr. Méndez"]
    for i, t in enumerate(titles):
        y = 2027 if i < 12 else 2036
        body += ["BEGIN:VEVENT", f"UID:{i}", f"DTSTART:{y}0{(i % 9) + 1}10T090000", f"DTEND:{y}0{(i % 9) + 1}10T100000",
                 f"SUMMARY:{t}", "END:VEVENT"]
    body.append("END:VCALENDAR")
    ics.write_text("\n".join(body), encoding="utf-8")
    spec = importlib.util.spec_from_file_location("cal_skill2", ROOT / "SOMe-Skills" / "calendar" / "skill.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.build({"ics_path": str(ics), "search": {"k": 4}}, embedder, ROOT)


def test_more_pages_until_found(tmp_path):
    emb = HashEmbedder()
    skill = _many_traps(tmp_path, emb)
    steps = []

    def next_step(state, q):
        accepted = state["context"]["findings"]["accepted"]
        step = "resolve" if accepted else "more_same_source"
        steps.append(step)
        return step

    s1 = ScriptedSystemOne({**BASE, "next_step": next_step},
                           about=lambda f: 0.9 if "cardiología" in f["title"] else 0.0)
    eng = Engine(s1, emb, Store(tmp_path / "t.db"), [skill], limits={"max_pages": 5, "max_search_iterations": 6})
    reply = eng.handle("¿Mi próxima cita médica?", now=NOW)
    assert "2036" in reply
    assert steps[-1] == "resolve" and "more_same_source" in steps


def test_more_same_source_not_offered_after_last_page(tmp_path):
    emb = HashEmbedder()
    skill = _many_traps(tmp_path, emb)
    offered = []

    def next_step(state, q):
        offered.append(set(q["criteria"]))
        return "more_same_source" if "more_same_source" in q["criteria"] else "give_up"

    s1 = ScriptedSystemOne({**BASE, "next_step": next_step}, about=lambda f: 0.0)
    eng = Engine(s1, emb, Store(tmp_path / "t.db"), [skill], limits={"max_pages": 2})
    assert eng.handle("¿Mi próxima cita médica?", now=NOW).startswith("No encontré")
    assert "more_same_source" in offered[0] and "more_same_source" not in offered[1]


def test_other_target_switches_search_phrase(tmp_path, setup):
    emb, store, skill = setup
    targets = []

    def pick_target(state, q):
        opts = list(q["criteria"])
        choice = opts[0]
        targets.append(choice)
        return choice

    s1 = ScriptedSystemOne({**BASE, "pick_search_target": pick_target,
                            "next_step": lambda st, q: "other_target" if "other_target" in q["criteria"] else "give_up"},
                           about=lambda f: 0.0)
    Engine(s1, emb, store, [skill]).handle("¿Mi próxima cita médica?", now=NOW)
    assert len(targets) >= 2 and len(set(targets)) == len(targets)  # never repeats a phrase


def test_threshold_is_inclusive_and_hard(setup):
    emb, store, skill = setup
    s1 = ScriptedSystemOne({**BASE, "next_step": lambda st, q: "resolve" if "resolve" in q["criteria"] else "give_up"},
                           about=lambda f: 0.5 if "cardiología" in f["title"] else 0.4999)
    reply = Engine(s1, emb, store, [skill]).handle("¿Mi próxima cita médica?", now=NOW)
    assert "14 de marzo de 2036" in reply


def test_call_budget_stops_the_loop(setup):
    emb, store, skill = setup
    s1 = ScriptedSystemOne({**BASE, "next_step": lambda st, q: "more_same_source" if "more_same_source" in q["criteria"]
                            else "other_target" if "other_target" in q["criteria"] else "give_up"},
                           about=lambda f: 0.0)
    eng = Engine(s1, emb, store, [skill], limits={"max_calls": 6})
    reply = eng.handle("¿Mi próxima cita médica?", now=NOW)
    assert "pasos" in reply and len(s1.calls) == 6


def test_low_confidence_skill_is_rejected(setup):
    emb, store, skill = setup

    class Unsure(ScriptedSystemOne):
        def call(self, state, questions, images=None):
            res = super().call(state, questions, images)
            for a in res.answers.values():
                if a.type == "choice":
                    a.raw["probabilities"] = {k: (0.55 if k == a.raw["choice"] else 0.45 / (len(a.raw["probabilities"]) - 1))
                                              for k in a.raw["probabilities"]}
            return res

    reply = Engine(Unsure({"pick_skill": "calendar"}), emb, store, [skill]).handle("algo del calendario", now=NOW)
    assert reply == "No sé ayudarte con eso todavía."


def test_impossible_date_answers_gracefully(setup):
    emb, store, skill = setup
    menu = {"action": "check_availability", "date": "pick_date", "year": "2027", "month": "february", "day": "30"}
    s1 = ScriptedSystemOne({**BASE, "enough_info": 1.0,
                            "menu": lambda st, q: menu[st["context"]["current_menu"]["name"]]})
    assert Engine(s1, emb, store, [skill]).handle("¿Qué tengo el 30 de febrero de 2027?", now=NOW) == "Esa fecha no existe."


def test_guest_cannot_view_events_but_can_check_availability(setup):
    emb, store, skill = setup
    s1 = ScriptedSystemOne({**BASE, "enough_info": 1.0,
                            "menu": lambda st, q: {"action": "view_events", "date": "tomorrow"}[st["context"]["current_menu"]["name"]]})
    reply = Engine(s1, emb, store, [skill]).handle("¿Qué tiene mañana?", role="guest", now=NOW)
    assert reply == "No tengo permiso para hacer eso."
    s1 = ScriptedSystemOne({**BASE, "enough_info": 1.0,
                            "menu": lambda st, q: {"action": "check_availability", "date": "tomorrow"}[st["context"]["current_menu"]["name"]]})
    reply = Engine(s1, emb, store, [skill]).handle("¿Tiene libre mañana?", role="guest", now=NOW)
    assert reply.startswith("El 8 de diciembre de 2026 tienes libre")


def test_guest_never_sees_findings_of_restricted_skills(setup):
    """Options offered to a guest's PICK_SKILL only include skills that expose something."""
    emb, store, skill = setup
    s1 = ScriptedSystemOne({"pick_skill": "none"})
    Engine(s1, emb, store, [skill]).handle("muéstrame sus correos", role="guest", now=NOW)
    assert set(s1.calls[0]["questions"]["pick_skill"]["criteria"]) == {"calendar", "none"}


def test_every_call_is_logged_in_the_tree(setup):
    emb, store, skill = setup
    s1 = ScriptedSystemOne({**BASE, "next_step": "resolve"},
                           about=lambda f: 0.95 if "cardiología" in f["title"] else 0.0)
    eng = Engine(s1, emb, store, [skill])
    eng.handle("¿Mi próxima cita médica?", now=NOW)
    nodes = store.nodes("msg_000001")
    assert sum(1 for n in nodes if n["kind"] == "system_one") == len(s1.calls)
    assert nodes[0]["name"] == "message" and nodes[-1]["name"] == "reply"
    assert all(n["id"].startswith("msg_000001/n") for n in nodes)


def test_every_skill_menu_offers_none(setup):
    emb, store, skill = setup
    s1 = ScriptedSystemOne({**BASE, "menu": "none"})
    reply = Engine(s1, emb, store, [skill]).handle("Borra todo mi calendario", now=NOW)
    assert reply == "No puedo hacer eso."
    assert "none" in s1.calls[-1]["questions"]["menu"]["criteria"]
    assert not any(n["kind"] == "flow" for n in store.nodes("msg_000001"))


def test_writer_only_when_template_is_not_sufficient_and_failures_fall_back(setup):
    emb, store, skill = setup
    payloads = []

    def writer(q, data):
        payloads.append(data)
        return "Tu control de cardiología es el 14 de marzo de 2036 a las 09:00."

    script = {**BASE, "next_step": "resolve", "sufficient": 0.9}
    about = lambda f: 0.95 if "cardiología" in f["title"] else 0.0  # noqa: E731
    eng = Engine(ScriptedSystemOne(script, about), emb, store, [skill], llm_write=writer)
    eng.handle("¿Mi próxima cita médica?", now=NOW)
    assert payloads == []  # sufficient → no LLM

    script["sufficient"] = 0.1
    reply = eng.handle("¿Mi próxima cita médica?", now=NOW)
    assert reply.startswith("Tu control de cardiología")
    assert payloads[0]["resolved_from"]["date"]["title"] == "Control cardiología – Dr. Méndez"

    def broken(q, data):
        raise RuntimeError("down")

    eng = Engine(ScriptedSystemOne(script, about), emb, store, [skill], llm_write=broken)
    assert eng.handle("¿Mi próxima cita médica?", now=NOW).startswith("El 14 de marzo de 2036 tienes libre")


WED = datetime(2026, 12, 9, 10, 0)


def _weekday_script(which):
    path = {"action": "view_events", "date": "weekday", "weekday": "thursday", "which": which}
    return {**BASE, "enough_info": 1.0, "menu": lambda st, q: path[st["context"]["current_menu"]["name"]]}


def test_ambiguous_weekday_asks_and_remembers(setup):
    emb, store, skill = setup
    asked = []

    def ask_user(question, options):
        asked.append((question, options))
        return 1, True  # next week, remember

    eng = Engine(ScriptedSystemOne(_weekday_script("upcoming")), emb, store, [skill], ask_user=ask_user)
    assert eng.handle("¿Qué tengo el próximo jueves?", now=WED).startswith("El 17 de diciembre")
    assert asked[0][0] == "¿Te refieres al jueves 10 o al jueves 17?"
    assert store.prefs() == {"date.upcoming_weekday": "next"}

    assert eng.handle("¿Qué tengo el próximo jueves?", now=WED).startswith("El 17 de diciembre")
    assert len(asked) == 1  # the saved preference answered the second time


def test_ambiguous_weekday_without_remember_asks_again(setup):
    emb, store, skill = setup
    asked = []
    eng = Engine(ScriptedSystemOne(_weekday_script("upcoming")), emb, store, [skill],
                 ask_user=lambda q, o: (asked.append(q), (0, False))[1])
    assert eng.handle("¿Qué tengo el próximo jueves?", now=WED).startswith("El 10 de diciembre")
    eng.handle("¿Qué tengo el próximo jueves?", now=WED)
    assert len(asked) == 2 and store.prefs() == {}


def test_explicit_week_does_not_ask(setup):
    emb, store, skill = setup
    eng = Engine(ScriptedSystemOne(_weekday_script("next")), emb, store, [skill],
                 ask_user=lambda q, o: pytest.fail("should not ask"))
    assert eng.handle("¿Qué tengo el jueves de la semana que viene?", now=WED).startswith("El 17 de diciembre")


def test_nobody_to_ask_takes_the_nearest(setup):
    emb, store, skill = setup
    eng = Engine(ScriptedSystemOne(_weekday_script("upcoming")), emb, store, [skill])
    assert eng.handle("¿Qué tengo el próximo jueves?", now=WED).startswith("El 10 de diciembre")
    assert any(n["name"] == "ambiguity" and n["output"]["decided_by"] == "default" for n in store.nodes("msg_000001"))


def test_search_questions_below_threshold_stop_the_search(setup):
    emb, store, skill = setup

    class LowSelector(ScriptedSystemOne):
        def call(self, state, questions, images=None):
            res = super().call(state, questions, images)
            if "pick_selector" in res.answers:
                a = res.answers["pick_selector"].raw
                a["probabilities"] = {k: (0.3 if k == a["choice"] else 0.7 / (len(a["probabilities"]) - 1))
                                      for k in a["probabilities"]}
            return res

    reply = Engine(LowSelector({**BASE, "next_step": "resolve"}), emb, store, [skill]).handle("¿Mi cita?", now=NOW)
    assert reply.startswith("No estoy seguro de qué buscar")


def test_single_option_choice_is_answered_without_a_call(setup):
    emb, store, skill = setup
    s1 = ScriptedSystemOne({})
    eng = Engine(s1, emb, store, [skill])
    from some_agents import questions as Q
    from some_agents.engine import Run
    from some_agents.core import Context
    run = Run("x", Context(now=NOW, message_id="m1"))
    ans = eng._ask(run, "PICK_FRAGMENT", {"pick": Q.PICK_FRAGMENT("t", ["solo"])}, {})
    assert ans["pick"].choice == "solo" and ans["pick"].probability == 1.0 and s1.calls == []
