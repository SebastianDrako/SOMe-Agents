"""Browser translator: pure tests always run; a few pages run if Chromium is installed (all: scripts/eval_browser.py)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

from some_agents.browser.translate import build

ROOT = Path(__file__).resolve().parent.parent
CASES = {c["id"]: c for f in ("browser_cases", "browser_modal_cases", "browser_image_cases")
         for c in yaml.safe_load((ROOT / f"tests/eval/{f}.yaml").read_text(encoding="utf-8"))}
NO_BUILD = ["v_posters", "v_frame", "v_covered", "v_canvas", "semantic", "div_soup", "traps", "visual_columns", "cookie_wall", "rerender", "dead_button", "closed_shadow",
            "iframes", "canvas_app", "app_shell", "error500", "m_nested", "m_late", "m_outside", "m_iframe", "m_partial", "m_toast"]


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
