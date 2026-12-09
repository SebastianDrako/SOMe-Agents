"""Edge cases for the calendar skill: .ics parsing, free slots, search, selectors and dates."""

from __future__ import annotations

import importlib.util
from datetime import date, datetime
from pathlib import Path

import pytest

from some_agents.core import Context, Selector
from some_agents.embeddings import HashEmbedder
from some_agents.types import resolve_date

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 7, 10, 0)  # Monday


def load_module():
    spec = importlib.util.spec_from_file_location("cal_skill_mod", ROOT / "SOMe-Skills" / "calendar" / "skill.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CAL = load_module()


def write_ics(path: Path, events: list[tuple], crlf: bool = False) -> Path:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0"]
    for i, ev in enumerate(events):
        title, start, end = ev[:3]
        lines += ["BEGIN:VEVENT", f"UID:e{i}", f"DTSTART:{start}"]
        if end:
            lines.append(f"DTEND:{end}")
        lines.append(f"SUMMARY:{title}")
        if len(ev) > 3 and ev[3]:
            lines.append(f"LOCATION:{ev[3]}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    sep = "\r\n" if crlf else "\n"
    path.write_text(sep.join(lines), encoding="utf-8")
    return path


def make(tmp_path, events, **cfg):
    ics = write_ics(tmp_path / "c.ics", events)
    skill = CAL.build({"ics_path": str(ics), "search": {"k": cfg.pop("k", 5)}, **cfg}, HashEmbedder(), ROOT)
    return skill


def slots(skill, d: date) -> dict:
    flow = skill.root.options[1].next.next  # check_availability flow
    return flow.run({"date": d}, Context(now=NOW, message_id="m"))


# --- .ics parsing -----------------------------------------------------------

def test_parse_crlf_escapes_and_params(tmp_path):
    p = tmp_path / "x.ics"
    p.write_text("\r\n".join([
        "BEGIN:VCALENDAR", "BEGIN:VEVENT", "UID:1",
        "DTSTART;TZID=America/Bogota:20261208T090000", "DTEND;TZID=America/Bogota:20261208T100000",
        "SUMMARY:Reunión\\, con Ana\\; y Luis", "LOCATION:Calle 45 # 12-30\\, Bogotá", "END:VEVENT",
        "BEGIN:VEVENT", "UID:2", "DTSTART;VALUE=DATE:20261224", "SUMMARY:Nochebuena", "END:VEVENT",
        "END:VCALENDAR"]), encoding="utf-8")
    evs = CAL.parse_ics(p)
    assert evs[0]["summary"] == "Reunión, con Ana; y Luis"
    assert evs[0]["location"] == "Calle 45 # 12-30, Bogotá"
    assert evs[0]["dtstart"] == datetime(2026, 12, 8, 9, 0)
    assert evs[1]["dtstart"] == datetime(2026, 12, 24)  # all-day event


def test_empty_calendar(tmp_path):
    skill = make(tmp_path, [])
    r = slots(skill, date(2026, 12, 8))
    assert r["slots"] == "08:00–19:00"
    items, more = skill.exports[0].search("cita", Selector("next", "date"), 0, Context(now=NOW, message_id="m"))
    assert items == [] and more is False


# --- free slots ---------------------------------------------------------------

D = "20261208"


@pytest.mark.parametrize("events,expected", [
    ([], "08:00–19:00"),
    ([("a", f"{D}T070000", f"{D}T083000")], "08:30–19:00"),                     # starts before work hours
    ([("a", f"{D}T183000", f"{D}T200000")], "08:00–18:30"),                     # ends after work hours
    ([("a", f"{D}T090000", f"{D}T110000"), ("b", f"{D}T100000", f"{D}T103000")],  # contained overlap
     "08:00–09:00 y 11:00–19:00"),
    ([("a", f"{D}T090000", f"{D}T100000"), ("b", f"{D}T093000", f"{D}T120000")],  # partial overlap
     "08:00–09:00 y 12:00–19:00"),
    ([("a", f"{D}T080000", f"{D}T120000"), ("b", f"{D}T123000", f"{D}T190000")],  # exactly 30 min gap
     "12:00–12:30"),
    ([("a", f"{D}T080000", f"{D}T120000"), ("b", f"{D}T122900", f"{D}T190000")],  # 29 min gap: not free
     None),
    ([("a", f"{D}T080000", f"{D}T184500"), ("b", f"{D}T193000", f"{D}T200000")],  # 15 min before end: not free
     None),
    ([("a", f"{D}T100000", None)], "08:00–19:00"),                              # no DTEND: zero length
])
def test_free_slots(tmp_path, events, expected):
    r = slots(make(tmp_path, events), date(2026, 12, 8))
    if expected is None:
        assert r["has_slots"] is False
    else:
        assert r["slots"] == expected


def test_full_day_uses_empty_template(tmp_path):
    skill = make(tmp_path, [("todo", f"{D}T060000", f"{D}T220000")])
    flow = skill.root.options[1].next.next
    data = flow.run({"date": date(2026, 12, 8)}, Context(now=NOW, message_id="m"))
    assert flow.response.render(data) == "El 8 de diciembre de 2026 no tienes espacios libres entre las 08:00 y las 19:00."


def test_events_of_other_days_do_not_leak(tmp_path):
    skill = make(tmp_path, [("antes", "20261207T230000", "20261208T010000"), ("después", "20261209T000000", "20261209T010000")])
    view = skill.root.options[0].next.next
    data = view.run({"date": date(2026, 12, 8)}, Context(now=NOW, message_id="m"))
    assert data["count"] == 0


def test_datetime_param_is_accepted(tmp_path):
    r = slots(make(tmp_path, []), datetime(2026, 12, 8, 15, 0))
    assert r["date"] == "8 de diciembre de 2026"


# --- search ---------------------------------------------------------------------

RECURRING = [("Control médico", f"2026{m:02d}15T070000", f"2026{m:02d}15T073000") for m in range(1, 13)] + \
            [("Control médico", f"2027{m:02d}15T070000", f"2027{m:02d}15T073000") for m in range(1, 13)]


def _search(skill, text, sel, page=0, now=NOW):
    return skill.exports[0].search(text, Selector(sel, "date") if sel else None, page, Context(now=now, message_id="m"))


def test_group_representative_follows_selector(tmp_path):
    skill = make(tmp_path, RECURRING)
    nxt, _ = _search(skill, "control médico", "next")
    lst, _ = _search(skill, "control médico", "last")
    earliest, _ = _search(skill, "control médico", "earliest")
    latest, _ = _search(skill, "control médico", "latest")
    assert nxt[0].fields["start"] == "2026-12-15T07:00"
    assert lst[0].fields["start"] == "2026-11-15T07:00"
    assert earliest[0].fields["start"] == "2026-01-15T07:00"
    assert latest[0].fields["start"] == "2027-12-15T07:00"
    assert nxt[0].fields["similar_events"] == 13  # Dec 2026 + 12 in 2027


def test_next_ignores_past_and_last_ignores_future(tmp_path):
    skill = make(tmp_path, [("Cita pasada", "20250101T090000", "20250101T100000"),
                            ("Cita futura", "20300101T090000", "20300101T100000")])
    assert [i.fields["title"] for i in _search(skill, "cita", "next")[0]] == ["Cita futura"]
    assert [i.fields["title"] for i in _search(skill, "cita", "last")[0]] == ["Cita pasada"]


def test_pagination_is_disjoint_and_complete(tmp_path):
    events = [(f"Evento número {i}", f"2027{(i % 12) + 1:02d}{(i % 27) + 1:02d}T100000", None) for i in range(23)]
    skill = make(tmp_path, events, k=5)
    seen, page, more = [], 0, True
    while more:
        items, more = _search(skill, "evento", "next", page)
        seen += [i.fields["title"] for i in items]
        page += 1
    assert len(seen) == 23 and len(set(seen)) == 23 and page == 5


def test_far_future_event_is_found_among_many(tmp_path):
    events = [("Pagar seguro médico", f"2027{m:02d}01T090000", None) for m in range(1, 13)]
    events += [(f"Reunión {i}", f"2027{(i % 12) + 1:02d}10T1{i % 10}0000", None) for i in range(200)]
    events.append(("Control cardiología – Dr. Méndez", "20360314T090000", "20360314T100000"))
    skill = make(tmp_path, events, k=10)
    titles = [i.fields["title"] for i in _search(skill, "cita médica", "next")[0]]
    assert "Control cardiología – Dr. Méndez" in titles


# --- dates ------------------------------------------------------------------------

def ctx(now):
    return Context(now=now, message_id="m")


@pytest.mark.parametrize("now,params,expected", [
    (datetime(2027, 1, 31), {"kind": "offset", "unit": "months", "direction": "ahead", "amount": "1"}, date(2027, 2, 28)),
    (datetime(2028, 1, 31), {"kind": "offset", "unit": "months", "direction": "ahead", "amount": "1"}, date(2028, 2, 29)),
    (datetime(2028, 2, 29), {"kind": "offset", "unit": "years", "direction": "ahead", "amount": "1"}, date(2029, 2, 28)),
    (datetime(2026, 12, 31), {"kind": "tomorrow"}, date(2027, 1, 1)),
    (datetime(2027, 1, 1), {"kind": "yesterday"}, date(2026, 12, 31)),
    (datetime(2026, 12, 13), {"kind": "weekday", "weekday": "monday", "which": "next"}, date(2026, 12, 14)),  # Sunday
    (datetime(2026, 12, 13), {"kind": "weekday", "weekday": "thursday", "which": "this"}, date(2026, 12, 10)),
    (datetime(2026, 12, 7), {"kind": "weekday", "weekday": "friday", "which": "last"}, date(2026, 12, 4)),
    (datetime(2026, 12, 7), {"kind": "offset", "unit": "days", "direction": "ahead", "amount": "31"}, date(2027, 1, 7)),
])
def test_date_edges(now, params, expected):
    assert resolve_date(params, ctx(now)) == expected


@pytest.mark.parametrize("year,month,day", [("2027", "february", "29"), ("2026", "april", "31"), ("2026", "june", "31")])
def test_impossible_dates(year, month, day):
    with pytest.raises(ValueError):
        resolve_date({"kind": "pick_date", "year": year, "month": month, "day": day}, ctx(NOW))


def test_overnight_event_from_previous_day_blocks_morning(tmp_path):
    r = slots(make(tmp_path, [("Turno de noche", "20261207T230000", "20261208T093000")]), date(2026, 12, 8))
    assert r["slots"] == "09:30–19:00"


# --- "el próximo jueves" ----------------------------------------------------------

from some_agents.types import date_ambiguity  # noqa: E402

WED = datetime(2026, 12, 9, 10, 0)   # Wednesday
THU = datetime(2026, 12, 10, 10, 0)  # Thursday


@pytest.mark.parametrize("now,weekday,ambiguous,resolved", [
    (WED, "thursday", True, None),            # tomorrow or next week: ask
    (WED, "friday", True, None),
    (WED, "tuesday", False, date(2026, 12, 15)),   # this week's already passed: only next week's
    (WED, "wednesday", False, date(2026, 12, 16)),  # today is not "upcoming"
    (THU, "thursday", False, date(2026, 12, 17)),
    (datetime(2026, 12, 13), "monday", False, date(2026, 12, 14)),  # Sunday → tomorrow is next week
])
def test_upcoming_weekday_ambiguity_rule(now, weekday, ambiguous, resolved):
    p = {"kind": "weekday", "weekday": weekday, "which": "upcoming"}
    amb = date_ambiguity(p, ctx(now))
    assert (amb is not None) == ambiguous
    if ambiguous:
        assert [v for v, _ in amb.options] == ["this", "next"]
        assert "esta semana" in amb.options[0][1] and "la próxima" in amb.options[1][1]
    else:
        assert resolve_date(p, ctx(now)) == resolved


@pytest.mark.parametrize("which", ["this", "next", "last"])
def test_explicit_week_is_never_ambiguous(which):
    assert date_ambiguity({"kind": "weekday", "weekday": "thursday", "which": which}, ctx(WED)) is None
