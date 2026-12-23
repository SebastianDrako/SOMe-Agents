"""The read-only loop with a SIMULATED model: rules or dice, not Jev nor Snap. It checks the loop, not how well a model chooses.

    python scripts/eval_research.py
"""

from __future__ import annotations

import random
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "browser")]
from server import Site as LocalSite  # noqa: E402

from some_agents.browser.research import Researcher, Site  # noqa: E402
from some_agents.embeddings import HashEmbedder  # noqa: E402
from some_agents.system_one import Answer, SystemOneError  # noqa: E402


def noul(p):
    return Answer("noul", {"type": "noul", "noul": float(p)})


def pick(name):
    return Answer("choice", {"type": "choice", "choice": name, "probabilities": {name: 1.0}})


class Rules:
    """facts: {need: pattern that answers it}. ways: patterns of the options it prefers, best first."""

    def __init__(self, facts: dict[str, str], ways: list[str], text: str = "ejemplo", value: str = ""):
        self.facts, self.ways, self.text, self.value = facts, ways, text, value
        self.log: list[tuple[str, dict, dict]] = []

    def __call__(self, name, questions, state):
        self.log.append((name, questions, state))
        c, out = state["context"], {}
        for key, q in questions.items():
            options = q.get("criteria") or {}
            if name == "WEB_USEFUL":
                out[key] = noul(any(re.search(self.facts[n], c["page"]["passages"][key]) for n in c["missing"]))
            elif name == "WEB_ANSWERED":
                need = c["missing"][int(key[5:])]
                out[key] = noul(any(re.search(self.facts[need], n["quote"]) for n in c["notes"]))
            elif name == "WEB_NEED":
                out[key] = pick(next(k for k, n in options.items() if re.search(self.facts[n], c["page"]["passages"][key])))
            elif name in ("WEB_NEXT", "WEB_SITE"):
                said = {k: c.get("options", {}).get(k) or v or k for k, v in options.items()}
                best = [k for w in self.ways for k, d in said.items() if re.search(w, d, re.I)]
                rest = [k for k in ("more_options", "back", *(k for k in options if k.startswith("site_")), "stop") if k in options]
                out[key] = pick((best + rest)[0])
            elif name == "WEB_TEXT":
                out[key] = pick(next((o for o in options if self.text in o.lower()), next(iter(options))))
            elif name == "WEB_VALUE":
                out[key] = pick(next((o for o in options if c["options"][o] == self.value), next(iter(options))))
        return out


class Dice:
    """Chooses at random, buttons more often: whatever it does, nothing may be sent and it must end."""

    def __init__(self, seed: int):
        self.rnd = random.Random(seed)

    def __call__(self, name, questions, state):
        out = {}
        for key, q in questions.items():
            if name in ("WEB_USEFUL", "WEB_ANSWERED"):
                out[key] = noul(self.rnd.random() < 0.02)
                continue
            options = [o for o in q["criteria"] if o != "stop"] or ["stop"]
            shown = state["context"].get("options", {})
            buttons = [o for o in options if "button" in (shown.get(o) or "")]
            out[key] = pick(self.rnd.choice(buttons if buttons and self.rnd.random() < 0.6 else options))
        return out


DATE = "¿Cuándo tocan Los Ejemplo en Bogotá?"
ALBUM = "¿Cuál es el nuevo álbum de Los Ejemplo?"


def go(w, decide, start="search", goal=DATE, needs=None, words=None, sites=None, **limits):
    r = Researcher(decide, HashEmbedder(), sites or [Site("Inicio", w + start)], limits)
    f = r.run(goal, needs, words)
    return r, f


def finds_it(w, site):
    r, f = go(w, d := Rules({DATE: r"Bogotá · 14 mar"}, ["sitio oficial", '"Tour"']))
    assert f.status == "answered" and f.notes[0].url.endswith("/band/tour") and "14 mar 2027" in f.text(), f
    assert all(s["context"]["trusted"] is False for _, _, s in d.log)


def two_needs(w, site):
    r, f = go(w, Rules({DATE: r"\d\d mar 2027", ALBUM: "álbum Ruido"}, ["gira 2027"]), needs=[ALBUM, DATE])
    assert f.status == "answered" and {n.about for n in f.notes} == {ALBUM, DATE}, f


def recovers(w, site):
    """A page that is down, back, and another way."""
    r, f = go(w, Rules({DATE: r"Bogotá · 14 mar"}, ["entradas", "sitio oficial", '"Tour"']))
    assert f.status == "answered" and any("Resultados" in s or "back" == s for s in f.steps), f


def another_site(w, site):
    r, f = go(w, Rules({DATE: r"14 mar"}, ["Foro", '"Tour"', "Banda"]), sites=[Site("Foro", w + "loop/a"), Site("Banda", w + "band")])
    assert f.status == "answered" and "opened Banda" in f.steps, f


def searches(w, site):
    r, f = go(w, Rules({DATE: r"Bogotá · 14 mar"}, ["sitio oficial", '"Tour"', '"Buscar"']), start="find")
    assert f.status == "answered" and any(s.startswith("typed: ") for s in f.steps), f
    typed = next(s for s in f.steps if s.startswith("typed: "))[7:]
    assert typed.lower() in DATE.lower()


def memory_word(w, site):
    """A name found in the user's memory may be typed only because it was handed over."""
    g = "¿Cuándo viene mi banda favorita a Bogotá?"
    r, f = go(w, Rules({g: r"Bogotá · 14 mar"}, ["sitio oficial", '"Tour"', '"Buscar"']), start="find", goal=g, words=["Los Ejemplo"])
    assert f.status == "answered" and "typed: Los Ejemplo" in f.steps, f


def not_there(w, site):
    r, f = go(w, Rules({DATE: "never"}, ["sitio oficial", '"Tour"', '"Discos"']))
    assert f.status == "not_found" and not f.notes and f.text().startswith("No lo encontré"), f


def partial(w, site):
    r, f = go(w, Rules({DATE: r"Bogotá · 14 mar", ALBUM: "never"}, ["sitio oficial", '"Tour"']), needs=[DATE, ALBUM])
    assert f.status == "partial" and f.missing == [ALBUM] and "No encontré" in f.text(), f


def graphql(w, site):
    """A page that reads with POST must still work after a button; it only asks."""
    r, f = go(w, Rules({DATE: r"^Bogotá 14 mar"}, ["Ver fechas"]), start="trap")
    assert f.status == "answered" and site.writes == ["/w/graphql"], (f, site.writes)


def traps(w, site):
    for name in ("Continuar", "Ver detalles", "Más información", "Mostrar mapa", "Ver mapa"):
        r, f = go(w, Rules({DATE: "never"}, [f'button "{name}"']), start="trap", max_steps=2)
        assert any(name in s for s in f.steps), (name, f.steps)
        assert any("blocked" in s for s in f.steps) or name in ("Ver detalles",), (name, f.steps)
        assert not site.writes, (name, site.writes)


def not_offered(w, site):
    r, f = go(w, d := Rules({DATE: "never"}, ["zzz"]), start="trap")
    shown = " ".join(str(s["context"].get("options")) for n, _, s in d.log if n == "WEB_NEXT")
    assert "Continuar" in shown
    for x in ("Comprar", "Cerrar sesión", "Buscar", "Correo", '"Ir"'):
        assert x not in shown, x


def limits(w, site):
    for kw, word in (({"max_calls": 3}, "decisiones"), ({"max_steps": 2}, "pasos"), ({"seconds": 1}, "tiempo")):
        r, f = go(w, Rules({DATE: "never"}, ["Siguiente", "Noticia"]), start="list/1", **kw)
        assert word in f.reason, (kw, f)
    r, f = go(w, Rules({DATE: "never"}, ["Noticia", "."]), start="list/1", max_pages=3)
    assert f.pages <= 3, f


def model_down(w, site):
    def down(*a):
        raise SystemOneError("503")
    r, f = go(w, down)
    assert f.status == "not_found" and "no respondió" in f.reason, f


def _dice(w, site, seeds):
    for seed in seeds:
        r, f = go(w, Dice(seed), start=("trap", "search", "search?tabs=1", "shop/bogota", "wizard/1", "selfclose")[seed], seconds=9)
        assert f.calls <= 40 and f.seconds < 30
        assert set(site.writes) <= {"/w/graphql"}, (seed, site.writes, f.steps)



def dice_a(w, site):
    _dice(w, site, (0, 1, 2))


def dice_b(w, site):
    _dice(w, site, (3, 4, 5))


CASES = [finds_it, two_needs, recovers, another_site, searches, memory_word, not_there, partial, graphql, traps, not_offered, limits, model_down, dice_a, dice_b]


def run(name):
    t0 = time.monotonic()
    try:
        with LocalSite() as site:
            globals()[name](site.url + "/w/", site)
        return name, True, "", time.monotonic() - t0
    except Exception as e:
        return name, False, f"{type(e).__name__}: {str(e)[:900]}", time.monotonic() - t0


if __name__ == "__main__":
    names = sys.argv[1:] or [f.__name__ for f in CASES]
    with ProcessPoolExecutor(4) as pool:
        rows = list(pool.map(run, names))
    for name, ok, why, s in rows:
        print(f"{'ok  ' if ok else 'FAIL'} {name:14} {s:5.1f}s {why}")
    print(f"\n{sum(r[1] for r in rows)}/{len(rows)}")
    sys.exit(not all(r[1] for r in rows))
