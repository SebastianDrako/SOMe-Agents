"""Calendar skill: a local .ics file, searchable by meaning, with free-slot lookup."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np

from some_agents.core import Context, Flow, Item, Menu, Option, Response, Selector, Skill, Source, TypedMenu
from some_agents.types import fmt_date_es, fmt_list_es


# --- data -------------------------------------------------------------------

def _parse_dt(v: str) -> datetime:
    v = v.strip().rstrip("Z")
    return datetime.strptime(v, "%Y%m%dT%H%M%S") if "T" in v else datetime.strptime(v, "%Y%m%d")


def parse_ics(path: Path) -> list[dict]:
    events, cur = [], None
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.rstrip("\r")
        if line == "BEGIN:VEVENT":
            cur = {}
        elif line == "END:VEVENT" and cur is not None:
            events.append(cur)
            cur = None
        elif cur is not None and ":" in line:
            key, val = line.split(":", 1)
            key = key.split(";", 1)[0]
            val = val.replace("\\,", ",").replace("\\;", ";").replace("\\n", "\n")
            if key in ("DTSTART", "DTEND"):
                cur[key.lower()] = _parse_dt(val)
            elif key in ("SUMMARY", "LOCATION", "UID"):
                cur[key.lower()] = val
    return events


class CalendarData:
    """The .ics file in memory. Reloads itself when the file changes (another app, a sync…)."""

    def __init__(self, ics_path: Path, embedder):
        self.path = Path(ics_path)
        self.embedder = embedder
        self._stamp = None
        self.refresh()

    def _file_stamp(self) -> str:
        st = self.path.stat()
        return f"{st.st_mtime_ns}:{st.st_size}"

    def refresh(self) -> None:
        stamp = self._file_stamp()
        if stamp == self._stamp:
            return
        self.events = sorted(parse_ics(self.path), key=lambda e: e["dtstart"])
        self.by_uid = {e["uid"]: e for e in self.events if e.get("uid")}
        self.starts = np.array([e["dtstart"] for e in self.events], dtype="datetime64[m]")
        texts = [self._text(e) for e in self.events]
        self.unique_texts = list(dict.fromkeys(texts))
        index = {t: i for i, t in enumerate(self.unique_texts)}
        self.text_idx = np.array([index[t] for t in texts], dtype=int)
        self.text_vecs = (self.embedder.embed(self.unique_texts, "document") if self.unique_texts
                          else np.zeros((0, getattr(self.embedder, "dim", 1)), np.float32))
        self._stamp = stamp

    @property
    def version(self) -> str:
        self.refresh()
        return self._stamp

    @staticmethod
    def _text(e: dict) -> str:
        loc = e.get("location") or ""
        return f"{e.get('summary', '')} — {loc}" if loc else e.get("summary", "")

    def events_overlapping(self, lo: datetime, hi: datetime) -> list[dict]:
        """Events that overlap [lo, hi), including ones that started the day before."""
        self.refresh()
        j = int(np.searchsorted(self.starts, np.datetime64(hi, "m")))
        i = int(np.searchsorted(self.starts, np.datetime64(lo, "m") - np.timedelta64(2, "D")))
        return [e for e in self.events[i:j] if e.get("dtend", e["dtstart"]) > lo]

    def on_day(self, d: date) -> list[dict]:
        self.refresh()
        lo = np.datetime64(datetime(d.year, d.month, d.day), "m")
        hi = lo + np.timedelta64(1, "D")
        i, j = np.searchsorted(self.starts, lo), np.searchsorted(self.starts, hi)
        return self.events[i:j]


# --- search source ------------------------------------------------------------

class CalendarSearch(Source):
    id = "calendar.search"
    description = "Search the user's calendar events by meaning."
    value_types = {"date"}
    filterable = {"start": "date"}

    def __init__(self, data: CalendarData, k: int):
        self.data = data
        self.k = k

    def version(self) -> str:
        return self.data.version

    @staticmethod
    def _item(e: dict) -> Item:
        fields = {"title": e.get("summary"), "start": e["dtstart"].isoformat(timespec="minutes"),
                  "location": e.get("location", "")}
        return Item(id="", fields=fields, values={"date": e["dtstart"]}, source_id=e.get("uid", ""))

    def get(self, source_id: str) -> Item | None:
        self.data.refresh()
        e = self.data.by_uid.get(source_id)
        return self._item(e) if e else None

    def search(self, text: str, selector: Selector | None, page: int, ctx: Context):
        self.data.refresh()
        d = self.data
        now = np.datetime64(ctx.now.replace(tzinfo=None), "m")
        mask = np.ones(len(d.events), bool)
        if selector and selector.type == "date":           # typed filter before the vector
            if selector.name == "next":
                mask = d.starts >= now
            elif selector.name == "last":
                mask = d.starts < now
        idx = np.nonzero(mask)[0]
        if not len(idx):
            return [], False
        q = self.data.embedder.embed([text], "query")[0]
        text_scores = d.text_vecs @ q
        # Group events sharing the same text; keep the representative the selector prefers.
        pick_last = selector is not None and selector.name in ("last", "latest")
        reps: dict[int, int] = {}
        counts: dict[int, int] = {}
        for i in idx:
            t = int(d.text_idx[i])
            counts[t] = counts.get(t, 0) + 1
            if t not in reps or pick_last:
                reps[t] = int(i)
        ranked = sorted(reps, key=lambda t: -text_scores[t])
        chunk = ranked[page * self.k:(page + 1) * self.k]
        items = []
        for t in chunk:
            it = self._item(d.events[reps[t]])
            if counts[t] > 1:
                it.fields["similar_events"] = counts[t]
            it.score, it.group_size = float(text_scores[t]), counts[t]
            items.append(it)
        return items, (page + 1) * self.k < len(ranked)


# --- flows --------------------------------------------------------------------

def _day(params: dict) -> date:
    v = params["date"]
    return v.date() if isinstance(v, datetime) else v


def make_flows(data: CalendarData, cfg: dict):
    start_h, end_h = cfg.get("work_hours", [8, 19])
    min_free = timedelta(minutes=cfg.get("min_free_minutes", 30))

    def free_slots(params: dict, ctx: Context) -> dict:
        d = _day(params)
        day_start = datetime(d.year, d.month, d.day, start_h)
        day_end = datetime(d.year, d.month, d.day, end_h)
        # Busy intervals clipped to working hours; zero-length events do not block time.
        busy = sorted((max(e["dtstart"], day_start), min(e.get("dtend", e["dtstart"]), day_end))
                      for e in data.events_overlapping(day_start, day_end))
        slots, cursor = [], day_start
        for s, f in busy:
            if f <= s:
                continue
            if s - cursor >= min_free:
                slots.append(f"{cursor:%H:%M}–{s:%H:%M}")
            cursor = max(cursor, f)
        if day_end - cursor >= min_free:
            slots.append(f"{cursor:%H:%M}–{day_end:%H:%M}")
        return {"date": fmt_date_es(d), "slots": fmt_list_es(slots), "has_slots": bool(slots),
                "start": f"{start_h:02d}:00", "end": f"{end_h:02d}:00"}

    def list_events(params: dict, ctx: Context) -> dict:
        d = _day(params)
        evs = data.on_day(d)
        lines = [f"{e['dtstart']:%H:%M} {e.get('summary', '')}" for e in evs]
        return {"date": fmt_date_es(d), "count": len(evs), "events": "; ".join(lines)}

    def find_event(params: dict, ctx: Context) -> dict:
        item = params.get("date__item")
        if item is None:  # the user gave the date directly: show that day
            return {**list_events(params, ctx), "found": False}
        start = datetime.fromisoformat(item.fields["start"])
        return {"found": True, "title": item.fields["title"], "date": fmt_date_es(start.date()),
                "time": f"{start:%H:%M}", "location": item.fields.get("location") or ""}

    find = Flow("find_event", run=find_event, effect="read_only", response=Response(
        "«{title}» es el {date} a las {time}.",
        empty="El {date} tienes {count} eventos: {events}.", empty_when="found"))
    check = Flow("check_availability", run=free_slots, effect="read_only", response=Response(
        "El {date} tienes libre: {slots}.",
        empty="El {date} no tienes espacios libres entre las {start} y las {end}.", empty_when="has_slots"))
    view = Flow("view_events", run=list_events, effect="read_only", response=Response(
        "El {date} tienes {count} eventos: {events}.", empty="El {date} no tienes eventos.", empty_when="count"))
    return check, view, find


# --- skill --------------------------------------------------------------------

def build(cfg: dict, embedder, root_dir: Path) -> Skill:
    data = CalendarData(root_dir / cfg["ics_path"], embedder)
    check, view, find = make_flows(data, cfg)
    action = Menu("action", "What does the user want to do with the calendar?", options=[
        Option("view_events", "Questions about the events of one day: list them, count them or check what the user has, had or will have that day.", next=TypedMenu("date", "date", next=view)),
        Option("check_availability", "Find the free time on one day.", next=TypedMenu("date", "date", next=check)),
        Option("find_event", "Find the date and time of one specific event the user names (when is or was it).",
               next=TypedMenu("date", "date", next=find)),
    ])
    description = (root_dir / "SOMe-Skills" / "calendar" / "SKILL.md").read_text(encoding="utf-8").strip()
    return Skill(name="calendar", description=description, root=action,
                 exports=[CalendarSearch(data, k=cfg.get("search", {}).get("k", 10))],
                 guest_exposed=["calendar.check_availability"])
