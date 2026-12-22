"""Evaluates the browser translator without any model: a perfect decider that only reads the translated text.

    python scripts/eval_browser.py                  # all cases
    python scripts/eval_browser.py --only react mui --show
    python scripts/eval_browser.py --report docs/eval-browser.md
"""

from __future__ import annotations

import argparse
import io
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import yaml
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "browser")]

from server import Site  # noqa: E402

from some_agents.browser import ActionError, Browser  # noqa: E402

CASES = ROOT / "tests" / "eval" / "browser_cases.yaml"


class Failed(Exception):
    pass


def the_action(b: Browser, terms: list[str], role: str | None):
    found = b.last.find(terms, role)
    exact = [a for a in found if (a.name or a.hint).casefold() == terms[0].casefold()]
    found = exact if len(found) > 1 and len(exact) == 1 else found
    if len(found) > 1 and found[0].href and len({(a.href, a.name) for a in found}) == 1:
        found = found[:1]  # the same link twice is not a doubt
    if len(found) != 1:
        raise Failed(f"{len(found)} actions fit {terms}" + (": " + " | ".join(a.line() for a in found[:4]) if found else ""))
    return found[0]


def run_step(b: Browser, st: dict) -> None:
    snap = b.last
    kind = next(iter(st))
    arg = st[kind]
    if kind == "see" and not snap.has(arg):
        raise Failed(f"not together in the translation: {arg}")
    elif kind == "absent" and snap.has(arg):
        raise Failed(f"should not be readable: {arg}")
    elif kind == "changed" and not any(all(t.casefold() in x.casefold() for t in arg) for x in b.added):
        raise Failed(f"the last action did not report {arg}; added: {b.added[:4]}")
    elif kind == "unchanged" and b.changed:
        raise Failed(f"reported changes: +{b.added[:3]} -{b.removed[:3]}")
    elif kind == "blocked":
        if snap.find(arg) or not any(a.blocked and a.name == arg[0] for a in snap.actions):
            raise Failed(f"{arg} should be reported as covered")
    elif kind == "problem" and not any(arg in p for p in snap.problems):
        raise Failed(f"problem {arg!r} not reported: {snap.problems}")
    elif kind == "opaque" and arg not in snap.opaque:
        raise Failed(f"did not admit it cannot read {arg}: {snap.opaque}")
    elif kind == "truth" and not b.page.evaluate("x => { try { return !!eval(x) } catch (e) { return false } }", arg):
        raise Failed(f"the page says otherwise: {arg} (window.__did = {b.page.evaluate('window.__did')!r})")
    elif kind == "fails":
        a = next((x for x in b.last.actions if x.name == arg[0]), None)
        if a is None:
            raise Failed(f"{arg} is not in the translation")
        if st.get("before"):
            b.page.evaluate(st["before"])
        try:
            b.act(a, "click")
        except ActionError as e:
            if st["because"].casefold() not in str(e).casefold():
                raise Failed(f"refused without the real reason: {e}")
            return
        raise Failed(f"{arg} should have been refused")
    elif kind == "blank":
        try:
            b.view(snap.find_views(arg)[0])
        except ActionError as e:
            if "blank" in str(e):
                return
        raise Failed(f"{arg} is blank and it was not said")
    elif kind == "no_view" and snap.find_views(arg):
        raise Failed(f"offered to look at {arg}")
    elif kind == "view":
        found = snap.find_views(arg)
        if len(found) != 1:
            raise Failed(f"{len(found)} images fit {arg}: {[v.line() for v in snap.views][:4]}")
        im = Image.open(io.BytesIO(b.view(found[0])[0])).convert("RGB")
        rgb = im.getpixel((im.width // 2, im.height // 2))
        want = {"red": 0, "green": 1, "blue": 2}.get(st["colour"])
        if want is None and len(im.getcolors(1 << 24)) < 20:
            raise Failed("the picture came back blank")
        if want is not None and not (rgb[want] > 200 and sum(rgb) - rgb[want] < 80):
            raise Failed(f"expected {st['colour']}, the picture shows {rgb}")
    elif kind == "dismiss":
        if arg not in b.last.dismiss:
            raise Failed(f"closing with {arg} is not offered")
        b.dismiss(arg)
    elif kind == "enabled":
        for _ in range(40):
            found = b.last.find(arg)
            if found and "disabled" not in found[0].state:
                return
            b.scroll(b.last.scrollers[-1]["id"])
        raise Failed(f"{arg} never became usable")
    elif kind == "press":
        b.press(arg)
    elif kind == "back":
        b.back()
    elif kind in ("click", "hover", "fill", "select"):
        a = the_action(b, arg, st.get("role"))
        if st.get("before"):
            b.page.evaluate(st["before"])
        b.act(a, kind, st.get("value"))
    elif kind == "scroll":
        for _ in range(40):
            if b.last.has(st["until"]):
                return
            left = [s for s in b.last.scrollers if s["at"] < 0.995]
            if not left:
                break
            b.scroll(left[-1]["id"])
        raise Failed(f"never found {st['until']} by scrolling")


def run_case(browser_args: dict, site: Site, case: dict, show: bool = False) -> tuple[bool, str, float]:
    t0 = time.monotonic()
    with Browser(**browser_args) as b:
        try:
            b.open(case["url"] if case.get("url", "").startswith("http") else site.url + case.get("url", f"/{case['id']}.html"))
            for i, st in enumerate(case["steps"]):
                try:
                    run_step(b, st)
                except (Failed, ActionError) as e:
                    if show:
                        print(b.last.text())
                    return False, f"step {i + 1}: {e}", time.monotonic() - t0
            if show:
                print(b.last.text())
            return True, "", time.monotonic() - t0
        except Exception as e:
            return False, f"CRASH {type(e).__name__}: {str(e).splitlines()[0][:300]}", time.monotonic() - t0


def run_group(cases: list[dict], show: bool) -> list[tuple[dict, bool, str, float]]:
    with Site() as site:  # one site per process: the failing API keeps state
        return [(c, *run_case({}, site, c, show)) for c in cases]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=str(CASES))
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 2)
    ap.add_argument("--report")
    args = ap.parse_args()
    cases = [c for c in yaml.safe_load(Path(args.cases).read_text(encoding="utf-8")) if not args.only or c["id"] in args.only]
    jobs = 1 if args.show else max(1, min(args.jobs, len(cases)))
    if jobs == 1:
        rows = run_group(cases, args.show)
    else:
        with ProcessPoolExecutor(jobs) as pool:
            rows = [r for part in pool.map(run_group, [cases[i::jobs] for i in range(jobs)], [False] * jobs) for r in part]
        rows.sort(key=lambda r: cases.index(r[0]))
    for c, ok, why, s in rows:
        print(f"{'ok  ' if ok else 'FAIL'} {c['group']:9} {c['id']:18} {s:5.1f}s {why}")
    passed = sum(ok for _, ok, _, _ in rows)
    print(f"\n{passed}/{len(rows)}")
    if args.report:
        out = ["# Browser translator evaluation", "", f"{passed}/{len(rows)} passed. No model involved: a perfect decider reads "
               "only the translation. Group `pixels` passes by admitting that the content cannot be read.", "",
               "| Group | Case | Result | Time (s) | Notes |", "|---|---|---|---|---|"]
        out += [f"| {c['group']} | {c['id']} | {'✅' if ok else '❌'} | {s:.1f} | {why.replace('|', '/')} |" for c, ok, why, s in rows]
        Path(args.report).write_text("\n".join(out) + "\n", encoding="utf-8")
    sys.exit(passed != len(rows))


if __name__ == "__main__":
    main()
