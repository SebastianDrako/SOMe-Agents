"""Command-line chat with the agent."""

from __future__ import annotations

import argparse
import json
from datetime import datetime

from .app import ROOT, build_engine, load_config

DIM, RESET, CYAN, YELLOW = "\033[2m", "\033[0m", "\033[36m", "\033[33m"


def _short(x, n=110) -> str:
    s = json.dumps(x, ensure_ascii=False, default=str)
    return s if len(s) <= n else s[: n - 1] + "…"


def print_node(node: dict) -> None:
    kind, name, out = node["kind"], node["name"], node["output"]
    if kind == "system_one":
        parts = []
        items = sorted(out.items(), key=lambda kv: -kv[1]["probability"]) if len(out) > 4 else out.items()
        for k, a in items:
            label = a["choice"] if a["choice"] is not None else "noul"
            parts.append(f"{k}={label}:{a['probability']:.2f}")
        ms = f"{node['latency_ms']:.0f} ms" if node.get("latency_ms") else ""
        line = " ".join(parts)
        if len(parts) > 4:
            line = " ".join(parts[:4]) + f" … (+{len(parts) - 4})"
        print(f"{DIM}  [S1] {name:<20} {line}  {ms}{RESET}")
    elif kind in ("code", "flow", "llm"):
        if name in ("reply",):
            return
        print(f"{DIM}  [{kind}] {name:<18} {_short(out)}{RESET}")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="some-agents", description="Chat with a SOMe agent.")
    ap.add_argument("--config", default=str(ROOT / "config.yaml"))
    ap.add_argument("--debug", action="store_true", help="show every decision")
    ap.add_argument("--now", help="pretend the current time is this ISO datetime")
    ap.add_argument("--role", default="master", choices=["master", "guest", "agent"])
    ap.add_argument("-m", "--message", help="send one message and exit")
    args = ap.parse_args(argv)

    cfg = load_config(args.config)
    print(f"{DIM}Cargando…{RESET}", flush=True)
    engine = build_engine(cfg, on_node=print_node if args.debug else None,
                          confirm=lambda msg: input(f"{YELLOW}{msg} [s/N] {RESET}").strip().lower() == "s")
    now = datetime.fromisoformat(args.now).astimezone() if args.now else None

    def ask_user(question: str, options: list[str]) -> tuple[int, bool]:
        print(f"{YELLOW}{question}{RESET}")
        for i, label in enumerate(options, 1):
            print(f"  [{i}] {label}")
        while True:
            raw = input("> ").strip()
            if raw.isdigit() and 1 <= int(raw) <= len(options):
                break
            print(f"  Escribe un número del 1 al {len(options)}.")
        remember = input(f"{DIM}¿Lo recuerdo para la próxima vez? [s/N] {RESET}").strip().lower() == "s"
        return int(raw) - 1, remember

    engine.ask_user = ask_user

    def send(text: str) -> None:
        reply = engine.handle(text, role=args.role, now=now)
        print(f"{CYAN}{reply}{RESET}")

    if args.message:
        send(args.message)
        return
    print(f"{DIM}Listo. Escribe /salir para terminar.{RESET}")
    while True:
        try:
            text = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not text:
            continue
        if text in ("/salir", "/quit", "/exit"):
            break
        send(text)


if __name__ == "__main__":
    main()
