"""Follow-ups as edits of the previous trace: explain, continue (reuse + anchor), correct, and sync."""

from __future__ import annotations

import importlib.util
import os
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from some_agents.embeddings import HashEmbedder
from some_agents.engine import Engine
from some_agents.store import Store
from tests.test_engine import ScriptedSystemOne

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 7, 10, 0)  # Monday

EVENTS = [
    ("fisio", "Fisioterapia rodilla", "20261208T070000", "20261208T080000"),
    ("cardio", "Control cardiología – Dr. Méndez", "20360314T090000", "20360314T100000"),
    ("lunch", "Almuerzo", "20360314T120000", "20360314T130000"),
    ("team", "Reunión de equipo", "20261209T090000", "20261209T093000"),
]


def write_ics(path: Path, events) -> None:
    body = ["BEGIN:VCALENDAR"]
    for uid, t, s, e in events:
        body += ["BEGIN:VEVENT", f"UID:{uid}", f"DTSTART:{s}", f"DTEND:{e}", f"SUMMARY:{t}", "END:VEVENT"]
    body.append("END:VCALENDAR")
    path.write_text("\n".join(body), encoding="utf-8")
    st = path.stat()  # make sure the version changes even within the same second
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))


@pytest.fixture
def env(tmp_path):
    ics = tmp_path / "c.ics"
    write_ics(ics, EVENTS)
    spec = importlib.util.spec_from_file_location("cal_fu", ROOT / "SOMe-Skills" / "calendar" / "skill.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    emb = HashEmbedder()
    skill = mod.build({"ics_path": str(ics), "search": {"k": 5}}, emb, ROOT)
    return ics, emb, Store(tmp_path / "t.db"), skill


def medical(fields):  # the scripted model thinks physiotherapy and cardiology are both medical appointments
    return 0.9 if ("Fisioterapia" in fields["title"] or "cardiología" in fields["title"]) else 0.0


def script(**over):
    base = {"refers_to_previous": 0.0, "pick_skill": "calendar", "menu": "check_availability", "enough_info": 0.05,
            "pick_selector": "next", "pick_search_target": lambda st, q: next(iter(q["criteria"])),
            "next_step": "resolve", "sufficient": 0.9}
    return {**base, **over}


def first_turn(eng):
    reply = eng.handle("¿El día de mi próxima cita médica, a dónde tengo un espacio libre?", now=NOW)
    assert reply.startswith("El 8 de diciembre de 2026")  # physiotherapy is the nearest "medical" event
    return reply


def calls_named(s1, name):
    return [c for c in s1.calls if name in c["questions"]]


def test_trace_is_stored_with_described_decisions(env):
    _, emb, store, skill = env
    eng = Engine(ScriptedSystemOne(script(), medical), emb, store, [skill])
    first_turn(eng)
    trace = next(n for n in store.nodes("msg_000001") if n["name"] == "trace")["output"]
    keys = [d["key"] for d in trace["decisions"]]
    assert keys == ["root", "calendar/action", "calendar/typed:date"]
    d3 = trace["decisions"][2]
    assert d3["how"] == "search" and d3["source_id"] == "fisio" and d3["searched_for"]


def test_continue_reuses_unchanged_decisions_and_anchors_relative_values(env):
    _, emb, store, skill = env
    sc = script()
    s1 = ScriptedSystemOne(sc, medical)
    eng = Engine(s1, emb, store, [skill])
    first_turn(eng)
    n = len(s1.calls)
    sc.update(refers_to_previous=0.95, follow_up="continue", anchor="relative_to_previous", enough_info=1.0,
              menu=lambda st, q: "tomorrow",
              **{"changes_d1": 0.0, "changes_d2": 0.0, "changes_d3": 0.95})
    reply = eng.handle("¿Y al día siguiente?", now=NOW)
    assert reply.startswith("El 9 de diciembre de 2026")       # the day after the 8th, not tomorrow from today
    new = s1.calls[n:]
    asked = [k for c in new for k in c["questions"]]
    assert "pick_skill" not in asked                             # skill reused
    assert not any(c["questions"].get("menu", {}).get("instructions", "").startswith("What does the user want")
                   for c in new)                                  # action reused
    changes = next(c for c in new if "changes_d1" in c["questions"])
    assert set(changes["questions"]) == {"changes_d1", "changes_d2", "changes_d3"}  # one parallel call


def test_continue_changing_the_action_keeps_the_date(env):
    _, emb, store, skill = env
    sc = script()
    s1 = ScriptedSystemOne(sc, medical)
    eng = Engine(s1, emb, store, [skill])
    first_turn(eng)
    sc.update(refers_to_previous=0.95, follow_up="continue", menu="view_events",
              **{"changes_d1": 0.0, "changes_d2": 0.95, "changes_d3": 0.0})
    reply = eng.handle("¿Y qué más tengo ese día?", now=NOW)
    assert reply.startswith("El 8 de diciembre de 2026 tienes 1 eventos")


def test_correct_excludes_the_wrong_item_and_keeps_earlier_decisions(env):
    _, emb, store, skill = env
    sc = script()
    s1 = ScriptedSystemOne(sc, medical)
    eng = Engine(s1, emb, store, [skill])
    first_turn(eng)
    n = len(s1.calls)
    sc.update(refers_to_previous=0.95, follow_up="correct", which_decision="d3")
    reply = eng.handle("No, me refería al cardiólogo", now=NOW)
    assert reply.startswith("El 14 de marzo de 2036")
    new = s1.calls[n:]
    assert not any("pick_skill" in c["questions"] for c in new)
    seen = [t["title"] for c in new if "findings" in c["state"]["context"]
            for t in c["state"]["context"]["findings"].get("items", {}).values()]
    assert "Fisioterapia rodilla" not in seen                      # the model never sees the excluded item
    assert new[-2]["state"]["question"].endswith("— No, me refería al cardiólogo")


def test_correct_a_menu_choice_removes_that_option(env):
    _, emb, store, skill = env
    sc = script()
    s1 = ScriptedSystemOne(sc, medical)
    eng = Engine(s1, emb, store, [skill])
    first_turn(eng)
    n = len(s1.calls)
    sc.update(refers_to_previous=0.95, follow_up="correct", which_decision="d2", menu="view_events")
    eng.handle("No, quería ver qué tengo ese día", now=NOW)
    action_menu = next(c for c in s1.calls[n:] if c["questions"].get("menu", {}).get("instructions", "").startswith("What does the user want"))
    assert "check_availability" not in action_menu["questions"]["menu"]["criteria"]


def test_correct_an_ambiguous_weekday_takes_the_other_reading_and_offers_to_change_the_preference(env):
    _, emb, store, skill = env
    path = {"action": "view_events", "date": "weekday", "weekday": "thursday", "which": "upcoming"}
    sc = script(enough_info=1.0, menu=lambda st, q: path[st["context"]["current_menu"]["name"]])
    asked = []
    s1 = ScriptedSystemOne(sc)
    eng = Engine(s1, emb, store, [skill], ask_user=lambda q, o: (asked.append(q), (1, True) if len(asked) == 1 else (0, False))[1])
    assert eng.handle("¿Qué tengo el próximo jueves?", now=NOW).startswith("El 17 de diciembre")  # remembered "next"
    sc.update(refers_to_previous=0.95, follow_up="correct", which_decision="d3")
    assert eng.handle("No, el de esta semana", now=NOW).startswith("El 10 de diciembre")
    assert asked[1].startswith("Tenías guardada")              # asks about the saved preference
    assert store.prefs()["date.upcoming_weekday"] == "this"    # the user said yes (option 0)


def test_reused_value_is_refreshed_when_the_event_moves(env):
    ics, emb, store, skill = env
    sc = script()
    eng = Engine(ScriptedSystemOne(sc, medical), emb, store, [skill])
    first_turn(eng)
    moved = [("fisio", "Fisioterapia rodilla", "20261211T070000", "20261211T080000")] + EVENTS[1:]
    write_ics(ics, moved)
    sc.update(refers_to_previous=0.95, follow_up="continue", menu="view_events",
              **{"changes_d1": 0.0, "changes_d2": 0.95, "changes_d3": 0.0})
    assert eng.handle("¿Y qué más tengo ese día?", now=NOW).startswith("El 11 de diciembre de 2026")
    assert any(n["name"] == "stale_value" and n["output"]["reason"] == "refreshed" for n in store.nodes("msg_000002"))


def test_reused_value_is_searched_again_when_the_event_is_deleted(env):
    ics, emb, store, skill = env
    sc = script()
    eng = Engine(ScriptedSystemOne(sc, medical), emb, store, [skill])
    first_turn(eng)
    write_ics(ics, EVENTS[1:])  # physiotherapy deleted
    sc.update(refers_to_previous=0.95, follow_up="continue", menu="view_events",
              **{"changes_d1": 0.0, "changes_d2": 0.95, "changes_d3": 0.0})
    assert eng.handle("¿Y qué más tengo ese día?", now=NOW).startswith("El 14 de marzo de 2036")
    assert any(n["name"] == "stale_value" and n["output"]["reason"] == "deleted" for n in store.nodes("msg_000002"))


def test_explain_mentions_when_the_event_changed(env):
    ics, emb, store, skill = env
    sc = script()
    eng = Engine(ScriptedSystemOne(sc, medical), emb, store, [skill])
    first_turn(eng)
    write_ics(ics, EVENTS[1:])
    sc.update(refers_to_previous=0.95, follow_up="explain")
    reply = eng.handle("¿Qué cita tomaste?", now=NOW)
    assert "Fisioterapia rodilla" in reply and "ya no existe" in reply


def test_old_trace_is_not_reused(env):
    _, emb, store, skill = env
    sc = script()
    s1 = ScriptedSystemOne(sc, medical)
    eng = Engine(s1, emb, store, [skill])
    first_turn(eng)
    n = len(s1.calls)
    sc.update(refers_to_previous=0.95, follow_up="continue", menu="view_events", anchor="independent")
    eng.handle("¿Y qué más tengo ese día?", now=NOW + timedelta(hours=2))
    new = s1.calls[n:]
    assert not any("changes_d1" in c["questions"] for c in new)  # no reuse question at all
    assert any("pick_skill" in c["questions"] for c in new)      # everything resolved again
