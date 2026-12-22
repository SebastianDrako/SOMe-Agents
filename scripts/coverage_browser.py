"""How much of a real page survives the translation, measured against the browser itself (no hand-written expectations).

words:   different words of document.body.innerText that are also in the translation
actions: visible native controls (links, buttons, fields) that are also in the translation

    python scripts/coverage_browser.py https://pub.dev https://hex.pm
"""

from __future__ import annotations

import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from some_agents.browser import Browser  # noqa: E402

CONTROLS = """() => [...document.querySelectorAll('a[href],button,input:not([type=hidden]),select,textarea,summary')]
  .filter(e => { const r = e.getBoundingClientRect(); return e.checkVisibility({opacityProperty: true, visibilityProperty: true}) && r.width > 2 && r.height > 2
     && r.right > 0 && r.bottom + scrollY > 0 && !e.parentElement.closest('a,button'); })
  .map(e => [window.__some.ids.get(e) || '', (e.innerText || e.getAttribute('aria-label') || e.outerHTML).trim().slice(0, 60)])"""


def measure(url: str) -> dict:
    with Browser(max_wait_ms=10000) as b:
        try:
            s = b.open(url)
            if any(a.blocked for a in s.actions):
                return {"url": url, "error": f"covered by a dialog ({sum(a.blocked for a in s.actions)} actions): correctly announced, not measured"}
            words = lambda t: set(re.findall(r"\w+", t.casefold()))  # noqa: E731
            text = s.text() + " ".join(o for a in s.actions for o in a.options or [])
            page = words(b.page.evaluate("document.body.innerText"))
            lost = page - words(text)
            refs = {a.ref for a in s.actions}
            controls = b.page.evaluate(CONTROLS)
            missing = [n for i, n in controls if i not in refs]
            return {"url": url, "words": len(page), "lost": sorted(lost), "controls": len(controls), "missing": missing,
                    "chars": len(text), "html": len(b.page.content()), "problems": [p[:60] for p in s.problems]}
        except Exception as e:
            return {"url": url, "error": f"{type(e).__name__}: {str(e).splitlines()[0][:120]}"}


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as pool:
        for r in pool.map(measure, sys.argv[1:]):
            if "error" in r or not r["words"]:
                print(f"{r['url'][:52]:52} {r.get('error') or r['problems']}")
                continue
            c = r["controls"] or 1
            print(f"{r['url'][:52]:52} words {1 - len(r['lost']) / r['words']:6.1%} of {r['words']:4}  actions {1 - len(r['missing']) / c:6.1%} of {r['controls']:4}"
                  f"  html/{r['html'] // max(r['chars'], 1)}  lost {r['lost'][:6]} {r['missing'][:3]} {r['problems'][:2]}", flush=True)
