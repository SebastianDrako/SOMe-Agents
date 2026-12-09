"""Typed values: operators (selectors), typed menu trees and their deterministic resolvers."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .core import Context, Menu, Option, Selector

# --- selectors --------------------------------------------------------------

SELECTORS: dict[str, dict[str, str]] = {
    "item": {
        "best": "The one that best matches what the user asks for.",
        "all": "Every matching one.",
    },
    "date": {
        "next": "The nearest one after now.",
        "last": "The most recent one before now.",
        "earliest": "The first one ever.",
        "latest": "The last one ever.",
        "all": "Every matching one.",
    },
}


def _as_dt(v) -> datetime:
    return v if isinstance(v, datetime) else datetime(v.year, v.month, v.day)


def apply_selector(selector: Selector, values: list[tuple], now: datetime):
    """values: list of (value, item). Returns the chosen (value, item), or None."""
    if not values:
        return None
    if selector.type == "item":  # candidates arrive in relevance order
        return values[0]
    if selector.type == "date":
        now = now.replace(tzinfo=None)
        if selector.name == "next":
            future = [v for v in values if _as_dt(v[0]) >= now]
            return min(future, key=lambda v: _as_dt(v[0])) if future else None
        if selector.name == "last":
            past = [v for v in values if _as_dt(v[0]) < now]
            return max(past, key=lambda v: _as_dt(v[0])) if past else None
        if selector.name == "earliest":
            return min(values, key=lambda v: _as_dt(v[0]))
        if selector.name == "latest":
            return max(values, key=lambda v: _as_dt(v[0]))
        if selector.name == "all":
            return min(values, key=lambda v: _as_dt(v[0]))  # single-value menus take the first
    raise ValueError(f"unknown selector {selector}")


# --- date menu tree -----------------------------------------------------------

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september",
          "october", "november", "december"]


def date_tree() -> Menu:
    """The engine's menu tree for a single date. Leaves have next=None; params go to the resolver."""
    which = Menu("which", "Which one of those weekdays?", param="which", options=[
        Option("upcoming", "The next one to come, without saying which week (e.g. 'el próximo jueves', 'el jueves')."),
        Option("this", "The one in the current week, said explicitly (e.g. 'este jueves', 'el jueves de esta semana')."),
        Option("next", "The one in the following week, said explicitly (e.g. 'el jueves de la semana que viene')."),
        Option("last", "The one in the previous week (e.g. 'el jueves pasado')."),
    ])
    weekday = Menu("weekday", "Which day of the week?", param="weekday",
                   options=[Option(d, next=which) for d in WEEKDAYS])
    amount = Menu("amount", "How many units?", param="amount",
                  options=[Option(str(n)) for n in range(1, 32)])
    direction = Menu("direction", "Forward or backward from today?", param="direction", options=[
        Option("ahead", "In the future, from today."), Option("ago", "In the past, before today.")], )
    for o in direction.options:
        o.next = amount
    unit = Menu("unit", "Which unit of time?", param="unit",
                options=[Option(u, next=direction) for u in ["days", "weeks", "months", "years"]])
    day = Menu("day", "Which day of the month?", param="day", options=[Option(str(d)) for d in range(1, 32)])
    month = Menu("month", "Which month?", param="month", options=[Option(m, next=day) for m in MONTHS])
    year = Menu("year", "Which year?", param="year",
                options=lambda ctx: [Option(str(y), next=month) for y in range(ctx.now.year - 2, ctx.now.year + 13)])
    return Menu("date", "Which date does the user mean?", param="kind", options=[
        Option("today", "The current day."),
        Option("tomorrow", "The day after the current day."),
        Option("yesterday", "The day before the current day."),
        Option("weekday", "A day of the week, like 'next Thursday'.", next=weekday),
        Option("offset", "An amount of time from today, like 'in 10 days' or 'two weeks ago'.", next=unit),
        Option("pick_date", "A specific date the user states explicitly (year, month, day).", next=year),
    ])


def _add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    y = d.year + m // 12
    m = m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def resolve_date(p: dict, ctx: Context) -> date:
    today = ctx.now.date()
    kind = p["kind"]
    if kind == "today":
        return today
    if kind == "tomorrow":
        return today + timedelta(days=1)
    if kind == "yesterday":
        return today - timedelta(days=1)
    if kind == "weekday":
        monday = today - timedelta(days=today.weekday())
        which = p["which"]
        if which == "upcoming":  # unambiguous cases only; see date_ambiguity()
            which = "this" if WEEKDAYS.index(p["weekday"]) > today.weekday() else "next"
        week = {"this": 0, "next": 1, "last": -1}[which]
        return monday + timedelta(weeks=week, days=WEEKDAYS.index(p["weekday"]))
    if kind == "offset":
        n = int(p["amount"]) * (1 if p["direction"] == "ahead" else -1)
        unit = p["unit"]
        if unit == "days":
            return today + timedelta(days=n)
        if unit == "weeks":
            return today + timedelta(weeks=n)
        if unit == "months":
            return _add_months(today, n)
        return _add_months(today, 12 * n)
    if kind == "pick_date":
        return date(int(p["year"]), MONTHS.index(p["month"]) + 1, int(p["day"]))  # may raise: invalid date
    raise ValueError(f"unknown date kind {kind}")


@dataclass
class Ambiguity:
    """A reading the language leaves open. The code detects it; the user decides (or a saved preference)."""

    pref_key: str
    question: str
    options: list[tuple[str, str]]  # (value written into the tree params, label for the user)
    param: str


def date_ambiguity(p: dict, ctx: Context) -> Ambiguity | None:
    """'el próximo jueves' said on a day before Thursday: this week's or next week's Thursday?"""
    if p.get("kind") != "weekday" or p.get("which") != "upcoming":
        return None
    today = ctx.now.date()
    wd = WEEKDAYS.index(p["weekday"])
    if wd <= today.weekday():  # this week's has passed (or is today): only next week's is "upcoming"
        return None
    this_week = resolve_date({**p, "which": "this"}, ctx)
    next_week = resolve_date({**p, "which": "next"}, ctx)
    name = DIAS[wd]
    return Ambiguity(
        pref_key="date.upcoming_weekday",
        question=f"¿Te refieres al {name} {this_week.day} o al {name} {next_week.day}?",
        options=[("this", f"{name} {fmt_date_es(this_week)} (esta semana)"),
                 ("next", f"{name} {fmt_date_es(next_week)} (la próxima)")],
        param="which",
    )


TYPE_TREES = {"date": (date_tree, resolve_date)}
TYPE_AMBIGUITIES = {"date": date_ambiguity}


# --- formatting (Spanish) -------------------------------------------------------

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre"]


def fmt_date_es(d: date) -> str:
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def fmt_list_es(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " y " + items[-1]
