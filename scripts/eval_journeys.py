"""Journeys through several pages and tabs. No model: a script chooses, and the browser itself is asked where it is.

    python scripts/eval_journeys.py            # local web
    SEED=8 python scripts/eval_journeys.py --live     # random walks on real sites (read only: it only follows links)
"""

from __future__ import annotations

import os
import random
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "browser")]
from server import Site  # noqa: E402

from some_agents.browser import ActionError, Journey  # noqa: E402
from some_agents.browser.translate import page_key  # noqa: E402

FILE = re.compile(r"\.(zip|t?gz|xz|exe|msi|dmg|pkg|deb|rpm|jar|whl|gem|pdf)$", re.I)  # the walk only follows pages


def one(j, *terms, role=None):
    found = j.find(list(terms), role)
    assert found, f"{terms} not on {j.snap.url}"
    return next((a for a in found if a.name == terms[0]), found[0])


def where(j, title):
    assert j.snap.title == title == j.tab.browser.page.title(), f"believes {j.snap.title!r}, is on {j.tab.browser.page.title()!r}, expected {title!r}"


def refused(do, why):
    try:
        do()
    except ActionError as e:
        assert why in str(e), f"refused for another reason: {e}"
        return
    raise AssertionError(f"should have been refused: {why}")


def said(j, text):
    assert any(text in n for n in j.news), f"did not say {text!r}: {j.news}"


# ---------------------------------------------------------------------------------------------------- local web
def research(j, w):
    """The example of the tour: two sources, on two sites, and a dead end in between."""
    j.open(w + "search")
    j.act(one(j, "sitio oficial"))
    j.act(one(j, "Tour"))
    j.note("Bogotá · 14 mar 2027", "fecha en Colombia")
    j.back(), j.back()
    where(j, "Buscador")
    assert "visited" in one(j, "sitio oficial").marks and not one(j, "foro").marks
    j.act(one(j, "entradas"))
    said(j, "http_500")
    j.back()
    assert "visited: http_500" in one(j, "entradas").marks
    j.act(one(j, "gira 2027"))
    where(j, "El periódico")
    j.note("Presentarán el álbum Ruido Blanco en Bogotá.", "álbum")
    j.note("15 mar 2027", "fecha en Colombia")
    refused(lambda: j.note("Vienen también a Cali"), "is not on")
    assert list(j.disagreements()) == ["fecha en Colombia"]
    assert "/band/tour" in j.notes[0].url and "127.0.0.1" in j.notes[1].url and "do not agree" in j.board()


def tabs(j, w):
    j.open(w + "search?tabs=1")
    j.act(one(j, "sitio oficial"))
    said(j, "new tab")
    first = one(j, "Seguir")
    j.switch("t1")
    where(j, "Buscador")
    j.act(one(j, "gira 2027"))
    where(j, "El periódico")
    refused(lambda: j.act(first), "another page")
    assert j.tab.browser.page.evaluate("window.__did") is None
    j.act(one(j, "Seguir"))
    j.switch("t2")
    where(j, "Los Ejemplo")
    assert j.tab.browser.page.evaluate("window.__did") is None, "the click landed on another tab"
    j.back()
    where(j, "Buscador")
    assert set(j.tabs) == {"t1", "t3"}


def stale(j, w):
    j.open(w + "band")
    a = one(j, "Seguir")
    j.act(one(j, "Discos"))
    refused(lambda: j.act(a), "another page")


def slow(j, w):
    j.open(w + "delayed")
    j.act(one(j, "Discos lentos"))
    where(j, "Discos")
    j.back()
    j.act(one(j, "Ir a la banda"))
    where(j, "Los Ejemplo")


def lost_filter(j, w):
    j.open(w + "band/tour")
    j.act(one(j, "Ciudad"), "select", "Bogotá")
    assert not j.find(["Boletas", "Lima"])
    j.act(one(j, "Boletas"))
    where(j, "Boletas Bogotá")
    j.back()
    said(j, "was 'Bogotá' when you left")


def spa(j, w):
    j.open(w.replace("/w/", "/spa_router.html"))
    j.act(one(j, "Tour"))
    j.note("Bogotá 14 mar 2027")
    j.act(one(j, "Discos"))
    assert j.snap.has(["Otra vista"]) and j.snap.url.endswith("/discos")
    j.back()
    assert j.snap.url.endswith("/tour")
    j.back()
    assert j.snap.has(["Inicio"])


def pagination(j, w):
    j.open(w + "list/1")
    for n in range(1, 4):
        for _ in range(3):
            fresh = [a for a in j.find(["Noticia"]) if not a.marks]
            j.act(fresh[0])
            assert j.snap.title == fresh[0].name
            j.back()
            where(j, f"Lista {n}")
        assert not [a for a in j.find(["Noticia"]) if not a.marks]
        if n < 3:
            j.act(one(j, str(n + 1)))
    j.note("Bogotá 14 mar 2027")
    assert len(j.visited) == 12


def loop(j, w):
    j.open(w + "loop/a")

    def forever():
        for _ in range(20):
            j.act(one(j, "Siguiente"))
    refused(forever, "loop")
    assert len(j.visited) == 2


def cart(j, w):
    """What is done in one tab is there in the other."""
    j.open(w + "shop/bogota")
    j.act(one(j, "Agregar"))
    where(j, "Carrito")
    j.open(w + "shop/lima", new_tab=True)
    j.act(one(j, "Agregar"))
    assert j.snap.has(["2 boletas: Bogotá, Lima"])
    j.switch("t1")
    j.open(w + "cart")
    assert j.snap.has(["2 boletas: Bogotá, Lima"])


def wizard(j, w):
    j.open(w + "wizard/1")
    j.act(one(j, "Nombre"), "fill", "Ana")
    j.act(one(j, "Siguiente"))
    j.act(one(j, "Ciudad"), "fill", "Lima")
    j.back()
    where(j, "Paso 1")
    assert one(j, "Nombre").value == "Ana"
    j.act(one(j, "Siguiente"))
    j.act(one(j, "Ciudad"), "fill", "Quito")
    j.act(one(j, "Siguiente"))
    assert j.snap.has(["Nombre: Ana · Ciudad: Quito"])


def redirect(j, w):
    j.open(w + "account")
    said(j, "landed on")
    where(j, "Entrar")


def window_closes(j, w):
    j.open(w + "selfclose")
    j.act(one(j, "Ver mapa"))
    where(j, "Mapa")
    j.act(one(j, "Cerrar ventana"))
    said(j, "is closed")
    where(j, "Origen")
    j.act(one(j, "Ver mapa"))
    where(j, "Mapa")


def same_page(j, w):
    j.open(w + "news")
    assert "this page" in one(j, "Leer de nuevo").marks
    j.open(w.replace("/w/", "/dead_button.html"))
    j.act(one(j, "Ver más"))
    said(j, "did nothing")
    assert "did nothing" in one(j, "Ver más").marks


def offline(j, w):
    j.open(w + "band")
    j.open("http://localhost:1/")
    said(j, "navigation_failed")
    j.back()
    where(j, "Los Ejemplo")


def limit(j, w):
    j.max_pages = 3
    for n in (1, 2, 3):
        j.open(w + f"item/{n}")
    refused(lambda: j.open(w + "item/4"), "page limit")
    j.back()
    where(j, "Noticia 2")


LOCAL = [research, tabs, stale, slow, lost_filter, spa, pagination, loop, cart, wizard, redirect, window_closes, same_page, offline, limit]


# ---------------------------------------------------------------------------------------------------- real sites
LIVE = ["https://hex.pm/packages", "https://rubygems.org/gems/rails", "https://pub.dev/packages?q=http", "https://nodejs.org/en",
        "https://packagist.org/explore/popular", "https://crates.io/crates/serde", "https://ubuntu.com/", "https://github.com/sveltejs/svelte"]


def walk(url: str, steps: int = 12, seed: int = int(os.environ.get("SEED", 7))) -> tuple[int, int, list[str]]:
    """Follow links and go back at random. After every step the journey and the browser must agree on where they are."""
    rnd, good, bad = random.Random(seed), 0, []
    host = url.split("/")[2]
    with Journey(max_wait_ms=5000) as j:
        j.open(url)
        for i in range(steps):
            here = j.snap
            links = [a for a in here.actions if a.href and a.href.split("/")[2:3] == [host] and not a.blocked and not a.marks and a.name and not FILE.search(a.href)
                     and not any(x in a.href.lower() for x in ("login", "logout", "sign", "download", "/raw/", ".zip", ".gz", ".xml", ".rss", "atom"))]
            go_back = len(j.tab.trail) > 1 and (not links or rnd.random() < 0.35)
            if not go_back and not links:
                break
            what = "back"
            try:
                if go_back:
                    want, had = j.tab.trail[-2].url, None
                    j.back()
                else:
                    a = rnd.choice(links)
                    what, want, had = a.line()[:90], a.href, None
                    j.act(a)
                p = j.tab.browser.page
                assert page_key(p.url) == page_key(j.snap.url) == page_key(j.tab.trail[-1].url), f"believes {j.snap.url}, is on {p.url}"
                assert page_key(p.url) == page_key(want) or any("landed on" in n or "instead of leaving" in n for n in j.news), f"wanted {want}, on {p.url}, said {j.news}"
                assert {a.doc for a in j.snap.actions} <= {j.snap.doc}
                good += 1
            except (AssertionError, ActionError) as e:
                bad.append(f"{what}: {str(e)[:260]}")
                if not go_back:
                    j.refresh()
    return good, good + len(bad), bad


def run(name: str) -> tuple[str, bool, str, float]:
    t0 = time.monotonic()
    try:
        if name.startswith("http"):
            good, n, bad = walk(name)
            return name, not bad, f"{good}/{n} steps" + "".join("\n       " + b for b in bad), time.monotonic() - t0
        with Site() as site, Journey() as j:
            try:
                globals()[name](j, site.url + "/w/")
            except (AssertionError, ActionError) as e:
                return name, False, f"{type(e).__name__}: {e}\n{j.board()}", time.monotonic() - t0
        return name, True, "", time.monotonic() - t0
    except Exception as e:
        return name, False, f"CRASH {type(e).__name__}: {str(e)[:300]}", time.monotonic() - t0


if __name__ == "__main__":
    names = [a for a in sys.argv[1:] if not a.startswith("--")] or (LIVE if "--live" in sys.argv else [f.__name__ for f in LOCAL])
    with ProcessPoolExecutor(4) as pool:
        rows = list(pool.map(run, names))
    for name, ok, why, s in rows:
        print(f"{'ok  ' if ok else 'FAIL'} {name:42} {s:5.1f}s {why}")
    print(f"\n{sum(r[1] for r in rows)}/{len(rows)}")
    sys.exit(not all(r[1] for r in rows))
