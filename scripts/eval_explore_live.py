"""The main agent looks things up on real sites with its browser skill (real System One: costs credits).

    python scripts/eval_explore_live.py [--provider snap] [--only id,id] [--log calls.json]
    python scripts/eval_explore_live.py --ask "¿...?" --url https://example.com/ [--log calls.json]     # any question, one site

The other skills are only their descriptions, so that choosing the browser is a real choice. No personal data is sent.
"""

import argparse
import importlib.util
import json
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from some_agents.app import load_config  # noqa: E402
from some_agents.core import Flow, Response, Skill  # noqa: E402
from some_agents.embeddings import HashEmbedder  # noqa: E402
from some_agents.engine import Engine  # noqa: E402
from some_agents.store import Store  # noqa: E402
from some_agents.system_one import make_system_one  # noqa: E402


def run(case: dict, provider: str) -> dict:
    cfg = load_config(ROOT / "config.yaml")
    s1, calls, emb = make_system_one(cfg["system_one"]["providers"][provider]), [], HashEmbedder()
    real = s1.call

    def call(state, questions, images=None):
        r = real(state, questions, images)
        calls.append(json.loads(json.dumps({"request": s1._body(state, questions, images), "response": {k: a.raw for k, a in r.answers.items()},
                                            "usage": r.usage}, default=str)))
        return r
    s1.call = call
    folder = ROOT / "SOMe-Skills" / "browser"
    spec = importlib.util.spec_from_file_location("browser_skill", folder / "skill.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    skill_cfg = yaml.safe_load((folder / "config.yaml").read_text(encoding="utf-8"))
    skill_cfg["sites"]["svelte"] = {"url": "https://github.com/sveltejs/svelte", "about": "Repository of Svelte on GitHub."}
    if case.get("url"):
        skill_cfg["sites"] = {"site": {"url": case["url"], "about": "The site the user wants to look in, whatever the question is about."}}
    stub = Flow("stub", run=lambda p, ctx: {}, response=Response("(otra skill)"))
    skills = [Skill(f.name, (f / "SKILL.md").read_text(encoding="utf-8").strip(), stub)
              for f in sorted(folder.parent.iterdir()) if (f / "SKILL.md").exists() and f.name != "browser"]
    browser = mod.build(skill_cfg, emb, ROOT)
    if case.get("url"):  # the person already said where: there is no site to choose
        look_up = browser.root.options[0]
        look_up.next, look_up.sets = look_up.next.options[0].next, {"site": "site"}
    engine = Engine(s1, emb, Store(":memory:"), [*skills, browser],
                    thresholds=cfg["system_one"].get("thresholds", {}).get(provider), limits=cfg["limits"])
    t = time.time()
    try:
        reply = engine.handle(case["ask"])
    except Exception as e:
        reply = f"CRASH {type(e).__name__}: {e}"
    said = re.split(r" Revisé:| Hasta ahora", reply)[0]
    ok = bool(re.search(case["answer"], said)) if case["answer"] else bool(re.match(r"No (encontré|sé|puedo)", reply))
    path = calls[-1]["request"]["state"]["previous_choices"] if calls else []
    return {"id": case["id"], "ok": ok, "reply": reply, "seconds": round(time.time() - t), "path": path, "calls": calls,
            "tokens": sum(c["usage"].get("input_tokens", 0) for c in calls)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="snap")
    ap.add_argument("--only", default="")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--log")
    ap.add_argument("--ask", help="a question of your own (it goes to the System One provider); needs --url")
    ap.add_argument("--url", help="where to start")
    a = ap.parse_args()
    cases = yaml.safe_load((ROOT / "tests/eval/research_live_cases.yaml").read_text(encoding="utf-8"))["cases"]
    cases = [c for c in cases if not a.only or c["id"] in a.only.split(",")]
    if bool(a.ask) != bool(a.url):
        ap.error("--ask and --url go together")
    if a.ask:
        cases = [{"id": "ask", "ask": a.ask, "url": a.url, "answer": "."}]  # nothing to compare with
    with ProcessPoolExecutor(a.jobs) as pool:
        results = list(pool.map(run, cases, [a.provider] * len(cases)))
    for r in results:
        print(f"{'    ' if a.ask else 'ok  ' if r['ok'] else 'FAIL'} {r['id']:16} {r['seconds']:3}s {len(r['calls'])} calls {r['tokens']} tokens\n     {r['reply'][:300]}")
        print("     " + " | ".join(f"{p['menu'][:40]} → {str(p['choice'])[:60]}" for p in r["path"]))
    if not a.ask:
        print(f"\n{sum(r['ok'] for r in results)}/{len(results)}  {sum(r['tokens'] for r in results)} tokens")
    if a.log:
        Path(a.log).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
