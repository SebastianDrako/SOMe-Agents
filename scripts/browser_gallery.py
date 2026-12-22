"""One HTML page with every fixture: what a person sees next to what the System One would read.

    python scripts/browser_gallery.py data/browser-gallery.html
"""

from __future__ import annotations

import base64
import html
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "browser")]
from server import Site  # noqa: E402

from some_agents.browser import Browser  # noqa: E402

STYLE = """body{font:15px/1.5 system-ui,sans-serif;margin:0 auto;max-width:1200px;padding:24px 16px;color:#1c2330;background:#f6f7f9}
section{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px;background:#fff;border:1px solid #dde1e8;border-radius:8px;padding:16px;margin:16px 0}
h2{grid-column:1/-1;margin:0;font-size:17px}h2 small{font-weight:400;color:#5d6678}img{width:100%;border:1px solid #dde1e8}
pre{margin:0;white-space:pre-wrap;overflow-wrap:anywhere;font-size:12.5px;max-height:420px;overflow:auto;background:#f6f7f9;padding:10px}
@media(max-width:720px){section{grid-template-columns:minmax(0,1fr)}}"""
GROUPS = {"good": "bien hecha", "bad": "mal hecha", "errors": "con errores", "reactive": "reactiva", "embedded": "incrustada o gráfica",
          "pixels": "solo píxeles", "modal": "con algo encima", "images": "elegir qué imagen mirar", "heldout": "escrita después de congelar el traductor"}


def main(out: Path) -> None:
    cases = [c for f in ("browser_cases", "browser_modal_cases", "browser_image_cases", "browser_heldout_cases") for c in yaml.safe_load((ROOT / f"tests/eval/{f}.yaml").read_text(encoding="utf-8"))]
    parts = []
    with Site() as site:
        with Browser(max_wait_ms=3000) as b:
            for c in cases:
                snap = b.open(site.url + c.get("url", f"/{c['id']}.html"))
                h = max(120, min(420, b.page.evaluate("document.body ? Math.ceil(document.body.getBoundingClientRect().bottom) + 16 : 120")))
                if c["group"] in ("modal", "images") or c["id"] in ("cookie_wall", "aggrid", "absolute_scatter", "hub"):
                    h = 420
                img = base64.b64encode(b.page.screenshot(type="jpeg", quality=70, clip={"x": 0, "y": 0, "width": 1280 if c["group"] in ("modal", "images") else 640, "height": h})).decode()
                parts.append(f'<section><h2>{c["id"]} <small>· {GROUPS[c["group"]]}</small></h2><img alt="Captura de {c["id"]}" loading="lazy" '
                             f'src="data:image/jpeg;base64,{img}"><pre>{html.escape(snap.text(4000))}</pre></section>')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f'<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Lo que se ve y lo que se lee</title>'
                   f"<style>{STYLE}</style><h1>Lo que se ve y lo que leería System One</h1><p>{len(parts)} páginas de prueba, tal como quedan al abrirse. "
                   "A la izquierda, la captura; a la derecha, la traducción exacta.</p>" + "".join(parts) + "</html>", encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "data/browser-gallery.html"))
