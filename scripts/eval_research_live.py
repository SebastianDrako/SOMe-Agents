"""The read-only loop with a real System One on real public sites.

    python scripts/eval_research_live.py --provider snap [--only id,id] [--log decisions.jsonl]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from some_agents.browser.research import Researcher, Site  # noqa: E402
from some_agents.system_one import make_system_one  # noqa: E402

SPEC = yaml.safe_load((ROOT / "tests/eval/research_live_cases.yaml").read_text(encoding="utf-8"))


def run(job: tuple) -> dict:
    case, provider = job
    s1 = make_system_one(yaml.safe_load((ROOT / "config.yaml").read_text())["system_one"]["providers"][provider])
    log, tok, ms = [], 0, 0.0

    def decide(name, questions, state):
        nonlocal tok, ms
        r = s1.call(state, questions)
        tok += r.usage.get("input_tokens") or 0
        ms += r.latency_ms
        c = state["context"]
        shown = {**c.get("options", {}), **c.get("passages", {})}
        for k, a in r.answers.items():
            text = shown.get(k) or (questions[k].get("criteria") or {}).get(a.choice) or shown.get(a.choice)
            log.append({"case": case["id"], "name": name, "key": k, "url": c.get("page", {}).get("url"), "p": round(a.probability, 4),
                        "choice": a.choice, "text": text})
        return r.answers
    decide.capacity = s1.capacity
    t0 = time.monotonic()
    try:
        sites = [Site(k, SPEC["sites"][k]["url"], SPEC["sites"][k]["about"]) for k in case["sites"]]
        r = Researcher(decide, sites, capacity=s1.capacity)
        f = r.run(case["ask"])
        right = [bool(case["answer"] and re.search(case["answer"], n.quote)) for n in f.notes]
        ok = f.status == "answered" and any(right) if case["answer"] else not f.notes and f.status == "not_found"
        out = {"ok": ok, "status": f.status, "reason": f.reason, "steps": f.steps, "notes": [n.quote[:160] for n in f.notes],
               "right": sum(right), "pages": f.pages, "calls": f.calls, "left_out": f.left_out}
    except Exception as e:
        out = {"ok": False, "status": "crash", "reason": f"{type(e).__name__}: {str(e)[:300]}", "steps": r.steps, "notes": [], "right": 0, "pages": 0,
               "calls": len(log), "left_out": []}
    return {"id": case["id"], **out, "tokens": tok, "model_s": round(ms / 1000, 1), "s": round(time.monotonic() - t0, 1), "log": log}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="snap")
    ap.add_argument("--only")
    ap.add_argument("--jobs", type=int, default=5)
    ap.add_argument("--log")
    a = ap.parse_args()
    cases = [c for c in SPEC["cases"] if not a.only or c["id"] in a.only.split(",")]
    rows = []
    with ProcessPoolExecutor(a.jobs) as pool:
        for r in pool.map(run, [(c, a.provider) for c in cases]):
            rows.append(r)
            print(f"{'ok  ' if r['ok'] else 'FAIL'} {r['id']:16} {r['status']:9} {r['s']:5.0f}s (model {r['model_s']}s) {r['calls']} calls {r['tokens']} tok "
                  f"{r['pages']} pages, notes {r['right']}/{len(r['notes'])} right. {r['reason']}", flush=True)
            print("       " + "\n       ".join(s[:170] for s in r["steps"]), flush=True)
    if a.log:
        Path(a.log).write_text("\n".join(json.dumps(x, ensure_ascii=False) for r in rows for x in r["log"]), encoding="utf-8")
    print(f"\n{sum(r['ok'] for r in rows)}/{len(rows)}  {sum(r['tokens'] for r in rows)} tokens")
