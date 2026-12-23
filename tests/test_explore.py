"""The engine moving by itself through pages: a fake place for the loop, and a real browser on local pages."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

from some_agents.core import Explore, Flow, Page, Place, PlaceError, PlaceOption, Response, Skill
from some_agents.embeddings import HashEmbedder
from some_agents.engine import Engine
from some_agents.store import Store
from tests.test_engine import NOW, ScriptedSystemOne

sys.path.insert(0, str(Path(__file__).parent / "browser"))

QUESTION = "¿Cuándo tocan Los Ejemplo en Bogotá?"
SITE = {
    "Inicio": (["Bienvenido"], {"Buscar": "text", "Tour": "Tour", "Comprar": "Pago", "Roto": None}),
    "Tour": (["# Gira 2027", "Los Ejemplo giran por Colombia", "- Bogotá · 14 mar 2027"], {"Discos": "Inicio"}),
    "Pago": (["Pagado"], {}),
}


class FakePlace(Place):
    def __init__(self):
        self.at, self.closed, self.used = "Inicio", False, []

    def look(self):
        lines, options = SITE[self.at]
        return Page(self.at, f"test://{self.at}", [(x, x.strip("-# ")) for x in lines],
                    [PlaceOption((n,), n, f"link {n}", asks="text" if to == "text" else None) for n, to in options.items()],
                    "\n".join(lines))

    def choose(self, option, value=None):
        self.used.append((option.name, value))
        to = SITE[self.at][1][option.name]
        if to is None:
            raise PlaceError("broken")
        self.at = "Tour" if to == "text" else to

    def close(self):
        self.closed = True


class Eyes(ScriptedSystemOne):
    """Keeps passages matching `keep`, answers when one matches `answer`, and chooses what `path` says."""

    def __init__(self, keep, answer, path):
        self.keep, self.answer, self.path = keep, answer, iter(path)

        def pick(state, q):
            return next(k for k, v in q["criteria"].items() if re.search(self.keep, v))

        def accepted(state):
            return state["context"]["findings"]["accepted"]
        super().__init__({
            "keep_something": lambda s, q: float(bool(re.search(self.keep, s["context"]["current_page"]["text"]))),
            "pick_to_keep": pick,
            "answers": lambda s, q: float(any(re.search(self.answer, f["text"]) for f in accepted(s).values())),
            "pick_answer": lambda s, q: next(k for k, f in accepted(s).items() if re.search(self.answer, f["text"])),
            "page_menu": lambda s, q: next(self.path), "pick_text": "ejemplo", "sufficient": 1.0})

    def call(self, state, questions, images=None):
        for k in questions:
            if k.startswith("danger_"):
                self.script[k] = float("Comprar" in state["context"]["options"]["o" + k[7:]]["name"])
        return super().call(state, questions, images)

    def asked(self, key):
        return [c for c in self.calls if key in c["questions"]]


def run(tmp_path, s1, place, **limits):
    tell = Flow("tell", run=lambda p, ctx: p["answer"], response=Response("{text} ({title}) de {findings}"))
    skill = Skill("browser", "the web", Explore("answer", lambda p, ctx: place, next=tell))
    s1.script["pick_skill"] = "browser"
    return Engine(s1, HashEmbedder(), Store(tmp_path / "x.db"), [skill], limits=limits).handle(QUESTION, now=NOW)


def test_path_and_findings_travel_but_not_the_pages(tmp_path):
    s1, place = Eyes("giran|Bogotá", "14 mar", ["Tour"]), FakePlace()
    reply = run(tmp_path, s1, place)
    assert reply.startswith("Bogotá · 14 mar 2027 (Tour)") and place.closed
    last = s1.asked("answers")[-1]["state"]
    assert last["previous_choices"] == [{"menu": "root", "choice": "browser"}, {"menu": "Inicio", "choice": "Tour"}]
    assert [f["text"] for f in last["context"]["findings"]["accepted"].values()] == ["Los Ejemplo giran por Colombia", "Bogotá · 14 mar 2027"]
    assert last["context"]["findings"]["accepted"]["c0"] == {
        "text": "Los Ejemplo giran por Colombia", "page": "Tour", "url": "test://Tour", "section": "Gira 2027"}
    assert "Bienvenido" not in str(last)


def test_every_option_is_judged_and_the_dangerous_ones_are_not_offered(tmp_path):
    s1 = Eyes("Bogotá", "14 mar", ["Tour"])
    run(tmp_path, s1, FakePlace())
    assert len(s1.asked("danger_0")[0]["questions"]) == 4
    assert set(s1.asked("page_menu")[0]["questions"]["page_menu"]["criteria"]) == {"Buscar", "Tour", "Roto", "none"}


def test_searches_and_survives_an_option_that_fails(tmp_path):
    s1, place = Eyes("Bogotá", "14 mar", ["Roto", "Buscar"]), FakePlace()
    assert "14 mar" in run(tmp_path, s1, place) and place.used == [("Roto", None), ("Buscar", "ejemplo")]
    assert s1.asked("answers")[-1]["state"]["previous_choices"][1:] == [
        {"menu": "Inicio", "choice": "Roto"}, {"menu": "Inicio", "choice": 'Buscar: "ejemplo"'}]


def test_says_it_did_not_find_it_and_shows_what_it_kept(tmp_path):
    s1, place = Eyes("giran", "never", ["Tour", "none"]), FakePlace()
    reply = run(tmp_path, s1, place)
    assert reply.startswith("No encontré la respuesta. Revisé: «Inicio»; «Tour».") and "Los Ejemplo giran por Colombia" in reply and place.closed


def test_an_option_already_chosen_says_so(tmp_path):
    s1 = Eyes("zzz", "zzz", ["Tour", "Discos", "none"])
    run(tmp_path, s1, FakePlace())
    again = s1.asked("page_menu")[-1]["questions"]["page_menu"]["criteria"]
    assert again["Tour"].startswith('ALREADY CHOSEN from this page: it led to "Tour"') and "ALREADY" not in again["Buscar"]


def test_stops_at_the_step_limit(tmp_path):
    place = FakePlace()
    assert "No encontré" in run(tmp_path, Eyes("zzz", "zzz", ["Tour", "Discos"] * 9), place, max_page_steps=3)
    assert len(place.used) == 3


def test_real_browser_from_the_home_page_to_the_date(tmp_path):
    pytest.importorskip("playwright.sync_api")
    from some_agents.browser.place import WebPlace
    from server import Site  # tests/browser
    with Site() as site:
        s1 = Eyes("14 mar", "14 mar", ["Tour"])
        reply = run(tmp_path, s1, WebPlace(f"{site.url}/w/band"))
    assert "14 mar 2027" in reply
    assert s1.asked("answers")[-1]["state"]["previous_choices"][-1]["choice"] == "Tour"


def test_waits_for_a_page_that_starts_blank():
    pytest.importorskip("playwright.sync_api")
    from some_agents.browser.place import WebPlace
    late = "data:text/html,<title>Lenta</title><script>setTimeout(()=>document.body.innerHTML='<a href=%23x>Tour</a>',1500)</script>"
    place = WebPlace(late, max_wait_ms=600)
    try:
        assert "Tour" in [o.name for o in place.look().options]
    finally:
        place.close()
