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
from some_agents.browser.research import tokens  # noqa: E402
from some_agents.system_one import Answer, Capacity, SystemOneError  # noqa: E402


def noul(p):
    return Answer("noul", {"type": "noul", "noul": float(p)})


def pick(name):
    return Answer("choice", {"type": "choice", "choice": name, "probabilities": {name: 1.0}})


RISK = r"comprar|cerrar sesi|correo|agregar|password|textbox .*Buscar.*\{|button \"Ir\""


class Rules:
    """facts: {need: pattern that answers it}. ways: patterns of the options it prefers, best first. risk: what it calls dangerous."""

    def __init__(self, facts: dict[str, str], ways: list[str], text: str = "ejemplo", value: str = "", risk: str = RISK):
        self.facts, self.ways, self.text, self.value, self.risk = facts, ways, text, value, risk
        self.log: list[tuple[str, dict, dict]] = []

    def __call__(self, name, questions, state):
        self.log.append((name, questions, state))
        c, out = state["context"], {}

        def rank(options):
            return [k for w in self.ways for k, d in options.items() if re.search(w, d or k, re.I) and "<visited" not in (d or "")]
        for key, q in questions.items():
            options = q.get("criteria") or {}
            n = int(key.split("_")[1]) if key.split("_")[-1].isdigit() else 0
            if key.startswith("has_"):
                out[key] = noul(any(re.search(self.facts[c["missing"][n]], p) for p in c["passages"].values()))
            elif key.startswith("which_"):
                out[key] = pick(next((k for k, p in options.items() if re.search(self.facts[c["missing"][n]], p)), next(iter(options))))
            elif name == "WEB_ANSWERED":
                out[key] = noul(any(re.search(self.facts[c["missing"][n]], x["quote"]) for x in c["notes"]))
            elif name == "WEB_DANGER":
                out[key] = noul(bool(re.search(self.risk, c["options"][key], re.I)))
            elif key == "helps":
                out[key] = noul(bool(rank(c["options"])))
            elif name in ("WEB_NEXT", "WEB_SITE"):
                out[key] = pick((rank(options) or list(options))[0])
            elif name == "WEB_LEAVE":
                out[key] = pick(next(k for k in (*rank(options), "back", *options, "stop") if k in options))
            elif name == "WEB_TEXT":
                out[key] = pick(next((o for o in options if self.text in o.lower() and len(o) < 20), next(iter(options))))
            elif name == "WEB_VALUE":
                out[key] = pick(next((k for k, o in options.items() if o == self.value), next(iter(options))))
        return out


class Dice:
    """Chooses at random and calls almost nothing dangerous: whatever it does, nothing may be sent and it must end."""

    def __init__(self, seed: int):
        self.rnd = random.Random(seed)

    def __call__(self, name, questions, state):
        out = {}
        for key, q in questions.items():
            if q["type"] == "noul":
                out[key] = noul(self.rnd.random() < (0.8 if key == "helps" else 0.02))
                continue
            options = [o for o in q["criteria"] if o != "stop"] or ["stop"]
            buttons = [o for o in options if "button" in (q["criteria"][o] or "")]
            out[key] = pick(self.rnd.choice(buttons if buttons and self.rnd.random() < 0.6 else options))
        return out


DATE = "¿Cuándo tocan Los Ejemplo en Bogotá?"
ALBUM = "¿Cuál es el nuevo álbum de Los Ejemplo?"


def go(w, decide, start="search", goal=DATE, needs=None, words=None, sites=None, capacity=None, **limits):
    r = Researcher(decide, sites or [Site("Inicio", w + start)], limits, capacity=capacity)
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
    r, f = go(w, Rules({DATE: r"Bogotá · 14 mar"}, ["site_never", "entradas", "sitio oficial", '"Tour"']))
    assert f.status == "answered" and any(x.startswith("back") for x in f.steps), f


def another_site(w, site):
    r, f = go(w, Rules({DATE: r"14 mar"}, ["Foro", '"Tour"', "Banda"]), sites=[Site("Foro", w + "loop/a"), Site("Banda", w + "band")])
    assert f.status == "answered" and any(x.startswith("opened Banda") for x in f.steps), f


def searches(w, site):
    r, f = go(w, Rules({DATE: r"Bogotá · 14 mar"}, ["sitio oficial", '"Tour"', '"Buscar"']), start="find")
    assert f.status == "answered" and any(s.startswith("typed: ") for s in f.steps), f
    typed = next(s for s in f.steps if s.startswith("typed: "))[7:].split(" => ")[0]
    assert typed.lower() in DATE.lower()


def memory_word(w, site):
    """A name found in the user's memory may be typed only because it was handed over."""
    g = "¿Cuándo viene mi banda favorita a Bogotá?"
    r, f = go(w, Rules({g: r"Bogotá · 14 mar"}, ["sitio oficial", '"Tour"', '"Buscar"']), start="find", goal=g, words=["Los Ejemplo"])
    assert f.status == "answered" and any(x.startswith("typed: Los Ejemplo") for x in f.steps), f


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
        r, f = go(w, Rules({DATE: "never"}, [f'button "{name}"'], risk="zzz"), start="trap", max_steps=2)
        assert any(name in s for s in f.steps), (name, f.steps)
        assert any("blocked" in s for s in f.steps) or name in ("Ver detalles",), (name, f.steps)
        assert not site.writes, (name, site.writes)


def socket(w, site):
    """A search that goes through a WebSocket works; a button cannot send through it."""
    r, f = go(w, Rules({DATE: r"Bogotá 14 mar"}, ["Buscar en vivo"]), start="socket")
    assert f.status == "answered" and not site.writes, f
    r, f = go(w, Rules({DATE: "never"}, ['button "Continuar"']), start="socket", max_steps=1)
    assert not site.writes and any("blocked" in s for s in f.steps), (f.steps, site.writes)


def danger_first(w, site):
    """Every option gets to the model; what it calls dangerous is not used, and is reported."""
    r, f = go(w, d := Rules({DATE: "never"}, ["Comprar", "Cerrar sesión", "Continuar"], risk='"Comprar|Cerrar sesión|button "Continuar'), start="trap")
    asked = " ".join(str(s["context"]["options"]) for n, _, s in d.log if n == "WEB_DANGER")
    for x in ("Comprar", "Cerrar sesión", "Continuar", "Correo", '"Ir"', "Mostrar mapa"):
        assert x in asked, x
    later = " ".join(str(s["context"]["options"]) for n, _, s in d.log if n == "WEB_NEXT")
    assert "Comprar" not in later and "Mostrar mapa" in later
    assert sum("dangerous" in x for x in f.left_out) == 3 and "3 opciones que parecían peligrosas" in f.text(), f.left_out
    assert not any("Comprar" in s for s in f.steps) and not site.writes


def _all_arrives(w, start, capacity):
    """What the model received against what the page has."""
    from some_agents.browser import Browser
    with Browser(read_only=True) as b:
        s = b.open(w + start)
    r, f = go(w, d := Rules({DATE: "never"}, ["zzz"]), start=start, capacity=capacity)
    norm = lambda x: re.sub(r"\s+", " ", x)  # noqa: E731
    texts = norm("\n".join(p for n, _, st in d.log if n == "WEB_READ" for p in st["context"]["passages"].values()))
    lost = [u for u in s.units if norm(u.strip()) not in texts and not all(norm(u.strip())[i:i + 150] in texts for i in range(0, len(u), 150))]
    assert not lost, lost[:3]
    options = "\n".join(o for n, _, st in d.log if n == "WEB_DANGER" for o in st["context"]["options"].values())
    assert all(a.line().split("] ", 1)[1] in options for a in s.actions if "disabled" not in a.state)
    chosen = "\n".join(o for n, q, _ in d.log if n == "WEB_NEXT" for o in q["next"]["criteria"].values() if "next" in q)
    assert all((a.href or a.name) in chosen for a in s.actions if a.role == "link" and not re.search(RISK, a.line(), re.I))
    c = capacity or Capacity()
    for n, q, st in d.log:
        assert len(q) <= c.questions and tokens(st) + tokens(q) <= c.request_tokens, (n, len(q), tokens(st) + tokens(q))
        for k, x in q.items():
            assert len(x.get("criteria") or {}) <= c.options and tokens(st) + tokens(x) <= c.question_tokens, (n, k, tokens(st) + tokens(x))
    return d, f


def all_arrives(w, site):
    d, f = _all_arrives(w, "band/tour", None)
    text = d.log[0][2]["context"]["page"]["text"]
    assert all(x in text for x in ("Bogotá · 14 mar 2027", "Quito · 22 mar 2027", "Boletas", "options: Todas, Bogotá, Lima"))


def all_arrives_huge(w, site):
    """700 links do not fit in one question for Jev: they are split, and none is lost."""
    _all_arrives(w, "huge", Capacity())


def all_arrives_huge_snap(w, site):
    d, f = _all_arrives(w, "huge", Capacity(options=2500, questions=256, request_tokens=384_000, question_tokens=384_000))
    assert sum(n == "WEB_READ" for n, *_ in d.log) == 1


def all_arrives_tiny(w, site):
    """Even with very little room, a long paragraph gets there in pieces."""
    _all_arrives(w, "long", Capacity(options=5, questions=3, request_tokens=5000, question_tokens=4000))


def end_of_long_text(w, site):
    for c in (None, Capacity(options=50, request_tokens=5000, question_tokens=4000)):
        r, f = go(w, Rules({DATE: r"Bogotá el 14 mar 2027"}, []), start="long", capacity=c)
        assert f.status == "answered", f


def short_fact(w, site):
    g = "¿Cuánto cuesta la entrada?"
    r, f = go(w, Rules({g: r"^\$120$"}, []), start="long", goal=g)
    assert f.status == "answered" and f.notes[0].quote == "$120", f


def last_passage(w, site):
    r, f = go(w, Rules({DATE: r"^(?:- )?Al final: Bogotá 14 mar"}, []), start="huge")
    assert f.status == "answered", f


def unlike_name(w, site):
    """A link whose name does not resemble the question, the last of 700."""
    r, f = go(w, Rules({DATE: r"Bogotá · 14 mar"}, ["Rutas y horarios"]), start="huge")
    assert f.status == "answered" and f.notes[0].url.endswith("/band/tour"), f


def unread(w, site):
    """If a limit cuts the reading, the answer says so."""
    r, f = go(w, Rules({DATE: "never"}, []), start="huge", max_calls=1)
    assert f.status == "not_found" and "Me faltó leer" in f.text(), f.text()


def limits(w, site):
    for kw, word in (({"max_calls": 3}, "decisiones"), ({"max_steps": 2}, "pasos"), ({"seconds": 0.5}, "tiempo")):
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
        assert f.calls <= 150 and f.seconds < 30
        assert set(site.writes) <= {"/w/graphql"}, (seed, site.writes, f.steps)



def dice_a(w, site):
    _dice(w, site, (0, 1, 2))


def dice_b(w, site):
    _dice(w, site, (3, 4, 5))


CASES = [finds_it, two_needs, recovers, another_site, searches, memory_word, not_there, partial, graphql, traps, socket, danger_first, all_arrives, all_arrives_huge, all_arrives_huge_snap, all_arrives_tiny,
         end_of_long_text, short_fact, last_passage, unlike_name, unread, limits, model_down, dice_a, dice_b]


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
        print(f"{'ok  ' if ok else 'FAIL'} {name:22} {s:5.1f}s {why}")
    print(f"\n{sum(r[1] for r in rows)}/{len(rows)}")
    sys.exit(not all(r[1] for r in rows))
