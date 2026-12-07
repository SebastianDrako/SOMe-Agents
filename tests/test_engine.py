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
              "sufficient": 0.9, "refers_to_previous": 0.95}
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
