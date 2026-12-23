"""Browser skill: the agent itself moves through web pages, choosing among the options of each one, and brings back what it read."""

from __future__ import annotations

from pathlib import Path

from some_agents.core import Context, Explore, Flow, Menu, Option, Response, Skill


def build(cfg: dict, embedder, root_dir: Path) -> Skill:
    sites = cfg["sites"]

    def open_site(params: dict, ctx: Context):
        from some_agents.browser.place import WebPlace  # Playwright is only needed when the web is used
        return WebPlace(sites[params["site"]]["url"], {n: s["url"] for n, s in sites.items()}, max_wait_ms=cfg.get("max_wait_ms", 6000))

    def tell(params: dict, ctx: Context) -> dict:
        a = params["answer"]
        return {**a, "said": f"{a['section']}: {a['text']}" if a["section"] and a["section"] not in a["text"] else a["text"]}

    read = Flow("tell_what_the_page_says", run=tell, effect="read_only", response=Response("Según «{title}» ({url}): «{said}»"))
    site = Menu("site", "On which site should the agent start looking?", param="site",
                options=[Option(n, s["about"], next=Explore("answer", open_site, next=read)) for n, s in sites.items()])
    action = Menu("action", "What does the user want from the web?", options=[
        Option("look_up", "Look something up: open pages and read them until finding it.", next=site),
    ])
    description = (Path(__file__).resolve().parent / "SKILL.md").read_text(encoding="utf-8").strip()
    return Skill(name="browser", description=description, root=action)
