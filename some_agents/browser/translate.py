"""Turns the raw tree of a page into what the System One reads: lines of text and actions with their context."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

MAX_CONTEXT = 160


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().casefold()


@dataclass
class Action:
    ref: str                 # "e12", or "f1.e3" inside a frame
    role: str
    name: str
    context: str = ""        # the card, row or heading it belongs to
    state: list[str] = field(default_factory=list)
    value: str | None = None
    options: list[str] | None = None
    href: str | None = None
    hint: str = ""           # probable name of an unnamed control (class, file, id): a guess
    also: str = ""           # an accessible label that contradicts the visible text
    via: str | None = None   # the visible label to click when the control itself is invisible
    blocked: bool = False    # something covers it
    box: list[int] = field(default_factory=list)
    page: str = ""           # the page it was read on: refs start again on every page
    doc: str = ""
    form: dict | None = None  # {post, private, submit}: what the form it belongs to would do
    type: str = ""           # of an <input>
    search: bool = False     # a field to search or filter
    download: bool = False
    marks: list[str] = field(default_factory=list)  # what the journey knows about it: visited, did nothing…

    def line(self) -> str:
        label = f'"{self.name}"' + (f" (icon: {self.hint})" if self.hint else "") if self.name else (f"(icon: {self.hint})" if self.hint else "(unnamed)")
        out = f"[{self.ref}] {self.role} {label}"
        if self.also:
            out += f' (labelled "{self.also}")'
        if self.value:
            out += f" = {self.value}"
        if self.context:
            out += f" — {self.context}"
        if self.options:
            out += f" (options: {', '.join(self.options[:20])}{'…' if len(self.options) > 20 else ''})"
        return out + (f" {{{', '.join(self.state)}}}" if self.state else "")

    def key(self) -> tuple[str, str]:
        return self.role, self.name or self.hint


@dataclass
class View:
    """Something drawn that can be looked at. The System One chooses which one; the code takes the picture."""
    ref: str
    kind: str                # image | background image | drawing | canvas | video
    name: str
    width: int
    height: int
    context: str = ""        # what it is next to
    hint: str = ""
    blocked: bool = False
    box: list[int] = field(default_factory=list)

    def line(self) -> str:
        what = f' "{self.name}"' if self.name else f" (file: {self.hint})" if self.hint else ""
        return f"[{self.ref}] view {self.kind}{what} {self.width}x{self.height}" + (f" — next to: {self.context}" if self.context else "")


@dataclass
class Snapshot:
    url: str
    title: str
    lines: list[str]                     # the page, readable from top to bottom
    units: list[str]                     # lines plus whole cards: what belongs together
    actions: list[Action]
    problems: list[str]
    opaque: list[str]
    scrollers: list[dict]
    data: list[dict]                     # JSON-LD
    stats: dict
    dismiss: list[str] = field(default_factory=list)   # ways to try to close the dialog on top: "escape", "outside"
    outside: list[float] | None = None                 # where to click for "outside"
    views: list[View] = field(default_factory=list)
    doc: str = ""
    plain: list[str] = field(default_factory=list)     # lines without the marks of the journey, to compare pages

    def text(self, max_chars: int | None = None) -> str:
        head = [f"PAGE {self.title!r} {self.url}"] + [f"! {p}" for p in self.problems]
        tail = [f"[scroll:{s['id']}] {s['name']} seen up to {s['at']:.0%}" for s in self.scrollers if s["at"] < 0.99]
        ways = {"escape": "[key:escape] try to close the dialog with Escape", "outside": "[click:outside] try to close it by clicking outside"}
        out = "\n".join(head + self.lines + [ways[d] for d in self.dismiss] + tail)
        return out if max_chars is None or len(out) <= max_chars else out[:max_chars] + "\n… (cut)"

    def find(self, terms: list[str], role: str | None = None) -> list[Action]:
        want = [_norm(t) for t in terms]
        return [a for a in self.actions if not a.blocked and (role is None or a.role == role)
                and all(w in _norm(a.line().split("] ", 1)[1]) for w in want)]

    def find_views(self, terms: list[str]) -> list[View]:
        want = [_norm(t) for t in terms]
        return [v for v in self.views if not v.blocked and all(w in _norm(v.line().split("] ", 1)[1]) for w in want)]

    def has(self, terms: list[str]) -> bool:
        want = [_norm(t) for t in terms]
        return any(all(w in _norm(u) for w in want) for u in self.units)


def _merge(kids: list[dict]) -> list[dict]:
    """Join the pieces of a line: text runs until something breaks it."""
    out: list[dict] = []
    for k in kids:
        if k["t"] == "text" and out and out[-1]["t"] == "text":
            out[-1] = {"t": "text", "s": out[-1]["s"] + " " + k["s"]}
        else:
            out.append(k)
    return [k for k in out if k["t"] != "br"]


class _Builder:
    def __init__(self):
        self.lines: list[str] = []
        self.units: list[str] = []
        self.actions: list[Action] = []
        self.opaque: list[str] = []
        self.views: list[View] = []

    @staticmethod
    def _texts(kids: list[dict]) -> list[str]:
        out = []
        for k in kids:
            if k["t"] == "text":
                out.append(k["s"])
            elif k["t"] in ("item", "heading", "zone"):
                out += _Builder._texts(_merge(k["kids"]))
        return out

    @staticmethod
    def _acts(kids: list[dict]) -> list[dict]:
        return [y for k in kids for y in ([k] if k["t"] == "act" else _Builder._acts(k.get("kids", [])))]

    @staticmethod
    def _rest(kids: list[dict]) -> list[dict]:
        """What is still to be written after the texts of a block were joined in one line: everything but text."""
        return [y for k in kids for y in ([k] if k["t"] in ("act", "opaque", "page", "view") else _Builder._rest(k.get("kids", [])))]

    def add(self, kids: list[dict], depth: int, around: list[str], prefix: str) -> None:
        pad = "  " * depth
        heading = ""
        recent: list[str] = []      # texts since the last action, for flat pages without cards
        for k in _merge(kids):
            t = k["t"]
            if t == "text":
                self._emit(pad, k["s"])
                recent.append(k["s"])
            elif t == "heading":
                s = " ".join(self._texts(_merge(k["kids"])))
                if s:
                    self._emit(pad, "# " + s)
                    heading, recent = s, [s]
                self.add(self._rest(k["kids"]), depth, around, prefix)
            elif t == "opaque":
                note = f"[{k['kind']} {k['w']}x{k['h']}: drawn, its content cannot be read{'; ' + k['alt'] if k.get('alt') else ''}]"
                self.opaque.append(k["kind"])
                self._emit(pad, note)
            elif t == "view":
                v = View(prefix + k["id"], k["kind"], k["name"], k["w"], k["h"], self._context(k, around), k["hint"], k["blocked"], k["box"])
                self.views.append(v)
                self.lines.append(v)
            elif t == "act":
                ctx = ([k["col"]] if k.get("col") else []) + around + ([] if around else (recent[-3:] or ([heading] if heading else [])))
                a = Action(ref=prefix + k["id"], role=k["role"], name=k["name"], context=self._context(k, ctx),
                           state=k.get("state") or [], value=k.get("value"), options=k.get("options"), href=k.get("href"),
                           form=k.get("form"), type=k.get("type", ""), search=k.get("search", False), download=k.get("download", False),
                           hint=k.get("hint", ""), also=k.get("also", ""), blocked=k.get("blocked", False),
                           via=prefix + k["via"] if k.get("via") else None, box=k["box"])
                self.actions.append(a)
                k["_action"], k["_pad"], k["_at"] = a, pad, len(self.lines)
                self.lines.append(a)  # rendered at the end, when repeated names have been told apart
                if not k.get("card"):
                    recent = recent if a.role in ("textbox",) else recent[-1:] if a.role == "clickable?" else []
            elif t == "zone":
                label = k["kind"] + (f' "{k["label"]}"' if k["label"] else "")
                self._emit(pad, f"<{label}>")
                self.add(k["kids"], depth + 1, ([k["label"]] if k["label"] else []) + [], prefix)
            elif t == "item":
                inner = _merge(k["kids"])
                own = self._texts(inner)
                if not own:  # rows made only of clickable cells (grids): the cells are the text
                    own = [x["name"] for x in self._acts(inner) if x["role"].startswith("clickable") and x["name"]]
                flat = " · ".join(own)
                acts = " · ".join(x["name"] or x.get("hint", "") for x in self._acts(inner))
                if flat and len(flat) <= 300:
                    self.units.append(flat + (" · " + acts if acts else ""))
                if len(flat) <= MAX_CONTEXT and all(x["t"] in ("text", "act", "heading") for x in inner):
                    if flat:
                        self._emit(pad, "- " + flat)
                    self.add(self._rest(inner), depth + 1, own + around, prefix)
                elif len(flat) > MAX_CONTEXT or (len(flat) > 60 and len(self._acts(inner)) > 3):
                    self._emit(pad, "-")
                    self.add(inner, depth + 1, self._title(inner, own) + around[:1], prefix)
                else:
                    # A block that holds several actions with the same name is a list, not the card of one of them
                    names = [x["name"] or x.get("hint", "") for x in self._acts(inner)]
                    card = len(set(names)) == len(names)
                    self.add(inner, depth + (1 if flat else 0), own + around if card else around, prefix)
            elif t == "page":
                self._emit(pad, "<frame>")
                n, m = len(self.actions), len(self.views)
                self.add(k["kids"], depth + 1, [], k["prefix"])
                if k.get("blocked"):  # a page inside does not know what its parent put on top
                    for a in self.actions[n:]:
                        a.blocked = True
                    for v in self.views[m:]:
                        v.blocked = True

    def _title(self, inner: list[dict], own: list[str]) -> list[str]:
        """What identifies a long card: its heading or its first link. Nothing if it is really a list of cards."""
        def items(kids):
            return [y for k in kids for y in ([k] if k["t"] == "item" else items(k.get("kids", [])))]
        if sum(len(" ".join(self._texts(_merge(i["kids"])))) > 40 for i in items(inner)) > 1:
            return []
        head = next((x for x in inner if x["t"] == "heading"), None)
        if head:
            title = " ".join(self._texts(_merge(head["kids"])) + [x["name"] for x in self._acts([head])])
        else:
            def own_acts(kids):  # a link inside a smaller card names that card, not this one
                return [y for k in kids if k["t"] != "item" for y in ([k] if k["t"] == "act" else own_acts(k.get("kids", [])))]
            title = next((x["name"] for x in own_acts(inner) if x["role"] == "link" and x["name"]), "")
            if not title and len(items(inner)) > 1:
                return []
        return [title[:80]] if title else own[:1]

    @staticmethod
    def _context(k: dict, texts: list[str]) -> str:
        out, seen = [], {_norm(k["name"])}
        for s in texts:
            if s and _norm(s) not in seen and len(" · ".join(out + [s])) <= MAX_CONTEXT:
                out.append(s)
                seen.add(_norm(s))
        return " · ".join(out)

    def _emit(self, pad: str, s: str) -> None:
        self.lines.append(pad + s)
        if s.strip("- "):
            self.units.append(s)

    def place(self, texts_of) -> None:
        """Pictures outside a card are described by the texts drawn nearest to them."""
        for v in self.views:
            if v.context:
                continue
            x, y, w, h = v.box
            near = []
            for s, b in texts_of(v.ref):
                dx, dy = max(b[0] - x - w, x - b[0] - b[2], 0), max(b[1] - y - h, y - b[1] - b[3], 0)
                if dx + dy < 150:
                    near.append((dx + dy, s))
            near.sort(key=lambda p: p[0])
            v.context = self._context({"name": v.name}, [s for d, s in near if d <= near[0][0] + 40][:3])  # not the caption of its neighbour

    def tell_apart(self, texts_of) -> None:
        """Actions that read the same get the texts drawn on their own row (columns, free layouts)."""
        bands: dict[tuple, list[int]] = {}   # texts by strips of 100 px: big pages have thousands of both

        def beside(ref: str, y: float, h: float) -> list:
            texts, pre = texts_of(ref), ref[: ref.rfind("/") + 1]
            if (pre,) not in bands:
                bands[(pre,)] = []
                for i, (_, b) in enumerate(texts):
                    for n in range(int(b[1] // 100), int((b[1] + b[3]) // 100) + 1):
                        bands.setdefault((pre, n), []).append(i)
            found = {i for n in range(int(y // 100), int((y + h) // 100) + 1) for i in bands.get((pre, n), [])}
            return [texts[i] for i in sorted(found)]
        groups: dict[str, list[Action]] = {}
        for a in self.actions:
            groups.setdefault(a.line().split("] ", 1)[1], []).append(a)
        for same in groups.values():
            if len(same) < 2 or len({tuple(a.box) for a in same}) < 2:
                continue
            for a in same:
                x, y, w, h = a.box
                row = [(abs(b[0] - x), s) for s, b in beside(a.ref, y, h)
                       if b[1] < y + h * 0.75 and b[1] + b[3] > y + h * 0.25 and _norm(s) != _norm(a.name)]
                near = [s for _, s in sorted(row, key=lambda p: p[0])[:4]]
                if near:
                    a.context = self._context({"name": a.name}, near)
        for a in self.actions:  # drawn things with no card (a bar of a chart): what is written in their column
            if a.context or not a.role.startswith("clickable") or a.box[2] > 120:
                continue
            x, y, w, h = a.box
            col = [(abs(b[1] - y), s) for s, b in texts_of(a.ref) if b[0] + b[2] / 2 > x and b[0] + b[2] / 2 < x + w and _norm(s) != _norm(a.name)]
            a.context = self._context({"name": a.name}, [s for _, s in sorted(col, key=lambda p: p[0])[:2]])


def _json_ld(data: list, out: list[str]) -> list[dict]:
    flat = []
    for d in data:
        for x in (d if isinstance(d, list) else d.get("@graph", [d]) if isinstance(d, dict) else []):
            if isinstance(x, dict):
                flat.append(x)
                out.append("DATA " + json.dumps(x, ensure_ascii=False)[:600])
    return flat


def page_key(url: str) -> str:
    """The same page under different addresses: no tracking parameters, no anchors (except #/routes)."""
    u = urlsplit(url)
    q = sorted((k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if not re.match(r"utm_|gclid$|fbclid$|msclkid$|mc_[ce]id$", k))
    frag = u.fragment if re.match(r"!?/", u.fragment) else ""
    return urlunsplit((u.scheme, u.netloc.lower(), u.path.rstrip("/") or "/", urlencode(q), frag))


def build(raw: dict, problems: list[str], annotate=None) -> Snapshot:
    """raw: the result of snapshot.js, with every {"t": "frame"} already replaced by a {"t": "page"} node."""
    b = _Builder()
    b.add(raw["tree"], 0, [], "")
    if len(b.actions) != len(b._acts(raw["tree"])):  # losing something silently is the worst thing a translator can do
        problems.append(f"translation_incomplete: {len(b._acts(raw['tree'])) - len(b.actions)} actions were read but not written")
    texts = {"": raw.get("texts", []), **raw.get("frame_texts", {})}  # each frame has its own coordinates

    def texts_of(ref: str) -> list:
        return texts.get(ref[: ref.rfind("/") + 1], [])
    b.tell_apart(texts_of)
    b.place(texts_of)
    for a in b.actions:
        a.page, a.doc = page_key(raw["url"]), raw.get("doc", "")
        a.marks = annotate(a) if annotate else []
    lines, plain, hidden = [], [], 0
    for x in b.lines:
        if isinstance(x, (Action, View)):
            if x.blocked:
                hidden += isinstance(x, Action)
                continue
            plain.append("    " + x.line())
            lines.append(plain[-1] + (f" <{', '.join(x.marks)}>" if isinstance(x, Action) and x.marks else ""))
            b.units.append(x.line().split("] ", 1)[1])
        else:
            lines.append(x)
            plain.append(x)
    if hidden:
        lines.append(f"({hidden} actions are covered by something on top and cannot be used yet)")
    for f in raw.get("flashes", []):
        lines.append(f'(message that already disappeared: "{f}")')
        plain.append(lines[-1])
        b.units.append(lines[-1])
    n = len(lines)
    data = _json_ld(raw.get("data", []), lines)
    b.units += lines[n:]
    dialog = raw.get("dialog")
    outside = dialog["outside"] if dialog else None
    return Snapshot(raw["url"], raw["title"], lines, b.units, b.actions, problems, b.opaque, raw["scrollers"], data, raw["stats"],
                    (["escape"] + (["outside"] if outside else [])) if dialog else [], outside, b.views, raw.get("doc", ""), plain)
