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
    question: str = ""  # the user's message, for flows that need the user's own words (e.g. drafting a reply)
    sender_role: str = "master"
    last_turn: dict | None = None
    prefs: dict = field(default_factory=dict)
    services: dict = field(default_factory=dict)  # skill-provided objects (e.g. calendar store)


@dataclass
class Option:
    name: str
    description: str | None = None
    next: Union["Menu", "TypedMenu", "Explore", "Flow", None] = None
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
    describes: str = ""  # what the value is for, e.g. "the email the user wants to reply to" (shown to the S1)

    @property
    def name(self) -> str:
        return self.param


@dataclass
class Page:
    """What the agent has in front of it while it explores: one page of a place. It is untrusted data."""

    title: str
    url: str
    lines: list[tuple[str, str]]        # everything written on it, in order: (as shown, as quoted in an answer)
    options: list["PlaceOption"]
    content: str = ""                   # the text that is not an option
    notices: list[str] = field(default_factory=list)


@dataclass
class PlaceOption:
    key: tuple                          # the same option when it is seen again
    name: str                           # what the page shows: this is what goes to previous_choices
    description: str = ""
    asks: Literal["text", "value", None] = None  # it needs a text to type, or one of `values`
    values: list[str] = field(default_factory=list)


class PlaceError(RuntimeError):
    """The option could not be used; the agent is still somewhere and can choose again."""


class Place:
    """Somewhere the agent moves through by choosing options, whose menus are not known in advance (the web)."""

    def look(self) -> Page:
        raise NotImplementedError

    def choose(self, option: PlaceOption, value: str | None = None) -> None:
        """Use an option. The next look() shows where it led."""
        raise NotImplementedError

    def close(self) -> None:
        pass


@dataclass
class Explore:
    """A value found by moving through a place: every page is a menu. Result: params[param] =
    {text, section, title, url, findings}: the finding that answers, and everything the System One kept on the way."""

    param: str
    open: Callable[[dict, "Context"], Place]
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
    # Optional: compute what the user must see before an irreversible action (e.g. a draft). Its result is merged into
    # the params, shown with `confirm` (a template), and run() then uses it as is.
    prepare: Callable[[dict, Context], dict] | None = None
    confirm: str | None = None


@dataclass
class Item:
    """A candidate returned by a source. Its fields are untrusted data."""

    id: str
    fields: dict
    values: dict  # typed values the engine can extract: {"date": date(...)}
    score: float = 0.0
    group_size: int = 1
    source_id: str = ""  # stable id inside its source (e.g. the event UID), used to revalidate and exclude
    images: list = field(default_factory=list)  # [(bytes, mime)]: shown to the System One when it judges the item


class Source:
    id: str = ""
    description: str = ""
    value_types: set[str] = set()
    filterable: dict[str, str] = {}
    extract_types: set[str] = set()  # types this source can extract from an item's content on demand (costly)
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

    def extract(self, item: Item, value_type: str, ctx: Context) -> list[tuple]:
        """Typed values found inside an item's content: [(value, info)], info is untrusted data for context."""
        return []


@dataclass
class Skill:
    name: str
    description: str
    root: Union[Menu, TypedMenu, Explore, Flow]
    exports: list[Source] = field(default_factory=list)
    guest_exposed: list[str] = field(default_factory=list)
    services: dict = field(default_factory=dict)


@dataclass
class Selector:
    name: str
    type: str


Node = Union[Menu, TypedMenu, Explore, Flow]
Params = dict[str, Any]
