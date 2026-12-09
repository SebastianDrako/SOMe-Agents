"""Run a live evaluation (a YAML of conversations) against the active System One and the configured LLMs.

Usage: python scripts/eval.py [--cases tests/eval/calendar_cases.yaml] [--only id1,id2] [--report path.md]
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from some_agents.app import load_config, load_skills  # noqa: E402
from some_agents.embeddings import CachedEmbedder, GemmaEmbedder  # noqa: E402
from some_agents.engine import Engine  # noqa: E402
from some_agents.store import Store  # noqa: E402
from some_agents.system_one import TypeSafeClient  # noqa: E402
from some_agents.llm import make_llm  # noqa: E402
from some_agents.writer import make_writer  # noqa: E402


def resolved_date(store: Store, mid: str) -> str | None:
    value = None
    for n in store.nodes(mid):
        if n["name"] in ("resolve_value", "resolved", "reused_value"):
            value = str(n["output"]["value"])[:10]
    return value


def skill_none(store: Store, mid: str) -> bool:
    for n in store.nodes(mid):
        if n["name"] == "PICK_SKILL":
            return n["output"]["pick_skill"]["choice"] == "none"
    return False


def title_date(events, title: str, now: datetime, which: str) -> str:
    now = now.replace(tzinfo=None)
    ds = [e["dtstart"] for e in events if e.get("summary") == title]
    pick = min(d for d in ds if d >= now) if which == "next" else max(d for d in ds if d < now)
    return pick.date().isoformat()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=str(ROOT / "tests" / "eval" / "calendar_cases.yaml"))
    ap.add_argument("--only")
    ap.add_argument("--report")
    a = ap.parse_args()

    cfg = load_config(ROOT / "config.yaml")
    s1cfg = cfg["system_one"]
    prov = s1cfg["providers"][s1cfg["active"]]
    client = TypeSafeClient(prov["base_url"], prov["model"], prov.get("api_key_env"))
    cache = Store(ROOT / cfg["storage"]["path"])
    embedder = CachedEmbedder(GemmaEmbedder(), cache)
    skills = load_skills(ROOT / "SOMe-Skills", embedder)
    writer_cfg = cfg.get("llm", {}).get("writer")
    llm_write = make_writer(make_llm(writer_cfg)) if writer_cfg else None
    events = next(s for s in skills if s.name == "calendar").exports[0].data.events

    spec = yaml.safe_load(Path(a.cases).read_text(encoding="utf-8"))
    now = datetime.fromisoformat(spec["now"]).astimezone()  # same form as the CLI: what the user gets is measured
    only = set(a.only.split(",")) if a.only else None
    rows, passed = [], 0
    outbox = ROOT / "data" / "mail" / "outbox"
    created: set = set()

    for case in spec["cases"]:
        if only and case["id"] not in only:
            continue
        store = Store(":memory:")
        engine = Engine(client, embedder, store, skills, thresholds=s1cfg.get("thresholds", {}).get(s1cfg["active"]),
                        limits=cfg.get("limits"), llm_write=llm_write, max_images=int(prov.get("max_images", 0)))
        ok, notes, calls, ms = True, [], 0, 0.0
        asked: list[str] = []
        current: dict = {}
        confirmations: list[str] = []

        def confirm(text):
            confirmations.append(text)
            return bool(current.get("confirm", False))  # nothing irreversible happens unless the case says so

        engine.confirm = confirm

        def ask_user(question, options):
            asked.append(question)
            spec = current.get("ask") or {"choose": 0, "remember": False}
            return spec["choose"], spec.get("remember", False)

        engine.ask_user = ask_user
        for turn in case["turns"]:
            current.clear()
            current.update(turn)
            asked.clear()
            confirmations.clear()
            sent_before = set(outbox.glob("*.eml")) if outbox.exists() else set()
            t0 = time.perf_counter()
            reply = engine.handle(turn["text"], now=now)
            ms += (time.perf_counter() - t0) * 1000
            mid = store.last_message()["message_id"]
            calls += sum(1 for n in store.nodes(mid) if n["kind"] == "system_one")
            llm_calls = sum(1 for n in store.nodes(mid) if n["kind"] == "llm")
            if llm_calls:
                notes.append("✍ LLM")
            got = resolved_date(store, mid)
            exp = turn.get("date")
            if "next_title" in turn:
                exp = title_date(events, turn["next_title"], now, "next")
            if "last_title" in turn:
                exp = title_date(events, turn["last_title"], now, "last")
            checks = []
            if exp:
                checks.append((got == exp, f"date {got} (expected {exp})"))
            if "reply_starts" in turn:
                checks.append((reply.startswith(turn["reply_starts"]), f"reply starts «{turn['reply_starts']}»"))
            if "reply_contains" in turn:
                checks.append((turn["reply_contains"] in reply, f"reply contains «{turn['reply_contains']}»"))
            if "outbox_new" in turn:
                new_files = (set(outbox.glob("*.eml")) if outbox.exists() else set()) - sent_before
                created.update(new_files)
                checks.append((bool(new_files) == turn["outbox_new"], f"outbox_new={bool(new_files)}"))
            if "confirm" in turn:
                checks.append((len(confirmations) == 1, f"asked to confirm ({len(confirmations)})"))
            if "ask" in turn:
                checks.append((len(asked) == 1, f"asked once (asked {len(asked)})"))
            elif asked:
                checks.append((False, f"unexpected question: {asked[0]}"))
            if turn.get("no_action"):
                checks.append((not any(n["kind"] == "flow" for n in store.nodes(mid)), "no action executed"))
            if turn.get("skill_none"):
                checks.append((skill_none(store, mid), "out of scope"))
            for good, note in checks:
                ok &= good
                if not good:
                    notes.append(note)
            notes.append(f"→ {reply[:90]}")
        passed += ok
        mark = "✅" if ok else "❌"
        rows.append((case["id"], mark, calls, ms, " | ".join(notes)))
        print(f"{mark} {case['id']:<24} {calls:>2} calls {ms:>6.0f} ms  {' | '.join(notes)}", flush=True)

    for f in created:  # what the evaluation "sent" is test output, not mail to keep
        f.unlink(missing_ok=True)
    total = len(rows)
    print(f"\n{passed}/{total} passed — model {prov['model']}")
    if a.report:
        lines = [f"# Calendar evaluation — {prov['model']}", "", f"{passed}/{total} passed. now = {spec['now']}.", "",
                 "| Case | Result | S1 calls | Time (ms) | Notes |", "|---|---|---|---|---|"]
        lines += [f"| {r[0]} | {r[1]} | {r[2]} | {r[3]:.0f} | {r[4].replace('|', '/')} |" for r in rows]
        Path(a.report).write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
