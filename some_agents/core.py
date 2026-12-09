"""Core objects: the building blocks every skill uses."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Literal, Union

Effect = Literal["read_only", "reversible", "irreversible"]


@dataclass
class Context:
    """Environment data for one message. Never sent whole to the System One."""

    now: datetime
    message_id: str
    sender_role: str = "master"
    last_turn: dict | None = None
    prefs: dict = field(default_factory=dict)
    services: dict = field(default_factory=dict)  # skill-provided objects (e.g. calendar store)


@dataclass
class Option:
    name: str
    description: str | None = None
    next: Union["Menu", "TypedMenu", "Flow", None] = None
    sets: dict = field(default_factory=dict)


@dataclass
class Menu:
    name: str
    instructions: str
    options: list[Option] | Callable[[Context], list[Option]]
    param: str | None = None  # if set, the chosen option name is stored under this param

    def resolve_options(self, ctx: Context) -> list[Option]:
        return self.options(ctx) if callable(self.options) else self.options


@dataclass
class TypedMenu:
    """A menu that needs a typed value (e.g. a date). Provided by the engine.

    If the question alone is enough, the engine walks the type's menu tree.
    Otherwise it investigates the value in the sources.
    """

    param: str
    param_type: str
    next: Union["Menu", "TypedMenu", "Flow", None] = None

    @property
    def name(self) -> str:
        return self.param


@dataclass
class Response:
    template: str
    empty: str | None = None
    empty_when: str | None = None  # data key that, if falsy, selects the empty template

    def render(self, data: dict) -> str:
        if self.empty and self.empty_when and not data.get(self.empty_when):
            return self.empty.format(**data)
        return self.template.format(**data)


@dataclass
class Flow:
    name: str
    run: Callable[[dict, Context], dict]
    response: Response
    effect: Effect = "read_only"


@dataclass
class Item:
    """A candidate returned by a source. Its fields are untrusted data."""

    id: str
    fields: dict
    values: dict  # typed values the engine can extract: {"date": date(...)}
    score: float = 0.0
    group_size: int = 1
    source_id: str = ""  # stable id inside its source (e.g. the event UID), used to revalidate and exclude


class Source:
    id: str = ""
    description: str = ""
    value_types: set[str] = set()
    filterable: dict[str, str] = {}
    k: int = 10

    def search(self, text: str, selector: "Selector | None", page: int, ctx: Context) -> tuple[list[Item], bool]:
        """Return (items, has_more)."""
        raise NotImplementedError

    def version(self) -> str:
        """Changes whenever the underlying data changes (file mtime, sync token…)."""
        return ""

    def get(self, source_id: str) -> Item | None:
        """The current state of one item, or None if it no longer exists."""
        return None


@dataclass
class Skill:
    name: str
    description: str
    root: Union[Menu, TypedMenu, Flow]
    exports: list[Source] = field(default_factory=list)
    guest_exposed: list[str] = field(default_factory=list)
    services: dict = field(default_factory=dict)


@dataclass
class Selector:
    name: str
    type: str


Node = Union[Menu, TypedMenu, Flow]
Params = dict[str, Any]
