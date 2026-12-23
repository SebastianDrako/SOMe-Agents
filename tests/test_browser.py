"""Browser translator: pure tests always run; a few pages run if Chromium is installed (all: scripts/eval_browser.py, scripts/eval_journeys.py)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

from some_agents.browser.translate import build

ROOT = Path(__file__).resolve().parent.parent
CASES = {c["id"]: c for f in ("browser_cases", "browser_modal_cases", "browser_image_cases")
         for c in yaml.safe_load((ROOT / f"tests/eval/{f}.yaml").read_text(encoding="utf-8"))}
NO_BUILD = ["v_posters", "div_soup", "traps", "visual_columns", "rerender", "closed_shadow", "iframes", "app_shell", "error500",
            "m_nested", "m_late", "m_partial", "m_toast"]


def act(i, name, **k):
    return {"t": "act", "id": f"e{i}", "role": "link", "name": name, "state": [], "box": [0, i * 50, 10, 10], **k}


def text(s):
    return {"t": "text", "s": s}


def raw(tree):
    return {"url": "u", "title": "t", "tree": tree, "scrollers": [], "stats": {}, "data": [], "texts": []}


def test_actions_inside_headings_are_not_lost():
    s = build(raw([{"t": "item", "kids": [{"t": "heading", "kids": [act(1, "psr/log")]}, text("Common interface")]}]), [])
    assert [a.name for a in s.actions] == ["psr/log"] and not s.problems
    assert s.has(["psr/log", "Common interface"])


def test_same_name_is_told_apart_by_its_card():
    s = build(raw([{"t": "item", "kids": [text(c), act(i, "Comprar")]} for i, c in enumerate(("Bogotá", "Lima"))]), [])
    assert [a.ref for a in s.find(["Comprar", "Lima"])] == ["e1"]


def test_the_first_card_does_not_name_the_others():
    cards = [{"t": "item", "kids": [act(i, n), text(f"{n}: a description long enough to fill the block")]}
             for i, n in enumerate(("Support", "Announcements", "Summit", "Rocks"))]
    s = build(raw([{"t": "item", "kids": cards}]), [])
    assert not any("Support" in a.context for a in s.actions[1:])


def test_covered_actions_are_announced_but_not_offered():
    s = build(raw([act(1, "Comprar", blocked=True)]), [])
    assert not s.find(["Comprar"]) and "covered" in s.text()


@pytest.fixture(scope="module")
def site():
    sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests" / "browser")]
    import eval_browser
    from some_agents.browser import Browser
    try:
        Browser().close()
    except Exception as e:
        pytest.skip(f"no browser: {str(e).splitlines()[0]}")
    with eval_browser.Site() as s:
        yield eval_browser, s


@pytest.mark.parametrize("case", NO_BUILD)
def test_page(site, case):
    ev, s = site
    ok, why, _ = ev.run_case({}, s, CASES[case])
    assert ok, why


@pytest.mark.parametrize("name", ["research", "tabs", "lost_filter", "window_closes"])
def test_journey(site, name):
    import eval_journeys
    from some_agents.browser import Journey
    with Journey() as j:
        getattr(eval_journeys, name)(j, site[1].url + "/w/")


def test_the_same_page_has_one_key():
    from some_agents.browser.translate import page_key
    assert page_key("https://A.co/x/?b=2&a=1&utm_source=z#top") == page_key("https://a.co/x?a=1&b=2")
    assert page_key("https://a.co/#/tour") != page_key("https://a.co/#/discos")
    assert page_key("https://a.co/x?page=1") != page_key("https://a.co/x?page=2")


@pytest.mark.parametrize("name", ["finds_it", "memory_word", "traps", "not_offered", "model_down"])
def test_research(site, name):
    import eval_research
    site[1].writes.clear()
    getattr(eval_research, name)(site[1].url + "/w/", site[1])


def test_read_only_refuses_what_is_not_reading():
    from some_agents.browser.policy import refuse
    from some_agents.browser.translate import Action
    ok = [Action("e1", "link", "Tour", href="https://a.co/tour"), Action("e1", "button", "Ver más"), Action("e1", "link", "Comprar boletas", href="https://a.co/t"),
          Action("e1", "searchbox", "Buscar", search=True), Action("e1", "select", "Ciudad")]
    no = [Action("e1", "link", "Salir", href="https://a.co/logout"), Action("e1", "button", "Comprar"), Action("e1", "textbox", "Correo"),
          Action("e1", "link", "Escribir", href="mailto:a@a.co"), Action("e1", "button", "Ir", form={"post": True, "submit": True}),
          Action("e1", "textbox", "q", search=True, type="password"), Action("e1", "link", "Instalar", href="https://a.co/x.pkg"), Action("e1", "link", "PDF", href="https://a.co/f", download=True)]
    assert [a.name for a in ok if refuse(a)] == [] and [a.name for a in no if not refuse(a)] == []


def test_a_public_site_cannot_lead_home():
    from some_agents.browser.policy import ReadOnlyGuard, is_private_host
    assert all(is_private_host(u) for u in ("http://192.168.1.1/", "http://localhost:80/", "http://router/", "http://[::1]/", "http://169.254.169.254/"))
    assert not is_private_host("https://example.com/") and not is_private_host("http://8.8.8.8/")
    g = ReadOnlyGuard()
    g.opened("https://example.com/")
    assert g.strays("http://192.168.1.1/admin") and g.take() and not g.strays("https://example.org/")
