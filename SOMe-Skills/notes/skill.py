"""Notes skill: a local text file, one note per paragraph, searchable by meaning."""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np

from some_agents.core import Context, Flow, Item, Menu, Option, Response, Selector, Skill, Source, TypedMenu


class NotesData:
    """The notes file in memory. Reloads itself when the file changes."""

    def __init__(self, path: Path, embedder):
        self.path = Path(path)
        self.embedder = embedder
        self._stamp = None
        self.refresh()

    def refresh(self) -> None:
        st = self.path.stat()
        stamp = f"{st.st_mtime_ns}:{st.st_size}"
        if stamp == self._stamp:
            return
        text = self.path.read_text(encoding="utf-8")
        self.notes = [" ".join(p.split()) for p in text.split("\n\n") if p.strip()]
        self.ids = [hashlib.sha1(n.encode()).hexdigest()[:12] for n in self.notes]  # stable while the text is
        self.by_id = dict(zip(self.ids, self.notes))
        self.vecs = (self.embedder.embed(self.notes, "document") if self.notes
                     else np.zeros((0, getattr(self.embedder, "dim", 1)), np.float32))
        self._stamp = stamp

    @property
    def version(self) -> str:
        self.refresh()
        return self._stamp


class NotesSearch(Source):
    id = "notes.search"
    description = "Search the user's personal notes by meaning."
    value_types = {"item"}
    filterable: dict = {}

    def __init__(self, data: NotesData, k: int):
        self.data = data
        self.k = k

    def version(self) -> str:
        return self.data.version

    @staticmethod
    def _item(note_id: str, text: str) -> Item:
        return Item(id="", fields={"text": text}, values={"item": text}, source_id=note_id)

    def get(self, source_id: str) -> Item | None:
        self.data.refresh()
        text = self.data.by_id.get(source_id)
        return self._item(source_id, text) if text else None

    def search(self, text: str, selector: Selector | None, page: int, ctx: Context):
        self.data.refresh()
        d = self.data
        if not d.notes:
            return [], False
        scores = d.vecs @ self.data.embedder.embed([text], "query")[0]
        order = list(np.argsort(-scores))
        chunk = order[page * self.k:(page + 1) * self.k]
        items = []
        for i in chunk:
            it = self._item(d.ids[i], d.notes[i])
            it.score = float(scores[i])
            items.append(it)
        return items, (page + 1) * self.k < len(order)


def build(cfg: dict, embedder, root_dir: Path) -> Skill:
    path = Path(cfg["notes_path"])
    data = NotesData(path if path.is_absolute() else root_dir / path, embedder)
    show = Flow("read_note", run=lambda params, ctx: {"text": params["note"]}, effect="read_only",
                response=Response("Tu nota dice: «{text}»"))
    action = Menu("action", "What does the user want to do with their notes?", options=[
        Option("read_note", "Find what a note says about something.", next=TypedMenu("note", "item", next=show)),
    ])
    description = (root_dir / "SOMe-Skills" / "notes" / "SKILL.md").read_text(encoding="utf-8").strip()
    return Skill(name="notes", description=description, root=action,
                 exports=[NotesSearch(data, k=cfg.get("search", {}).get("k", 8))])
