"""The work-date boundary.

Everything that decides what a worker may see lives in this module:

- how known and occurred dates are read and compared,
- how a thread's plan is read as of a work date,
- which rows and which columns are handed to a worker,
- which people are with the company, and what each of them knows,
- which tool versions the company uses,
- which dates may be written in a paper.

Every command and the tests call these functions. No other module compares
dates. If the same rule were written in several places, a single
mismatch would leak the future.
"""

from __future__ import annotations

import calendar
import datetime
import re
from dataclasses import dataclass
from typing import Callable, Iterable, List, Mapping, Optional, Sequence, TypeVar

T = TypeVar("T")

_DATE_RE = re.compile(r"([0-9]{4})(?:-([0-9]{2})(?:-([0-9]{2}))?)?")


@dataclass(frozen=True)
class Period:
    """A date written as YYYY, YYYY-MM or YYYY-MM-DD, as the days it covers."""

    first: datetime.date
    last: datetime.date


def parse_period(text: object) -> Period:
    """Read YYYY, YYYY-MM or YYYY-MM-DD. Raise ValueError otherwise."""
    if not isinstance(text, str):
        raise ValueError(f"expected a date string, got {text!r}")
    match = _DATE_RE.fullmatch(text)
    if match is None:
        raise ValueError(f"expected YYYY, YYYY-MM or YYYY-MM-DD, got {text!r}")
    year = int(match.group(1))
    if year < 1:
        raise ValueError(f"no such year: {text!r}")
    if match.group(2) is None:
        return Period(datetime.date(year, 1, 1), datetime.date(year, 12, 31))
    month = int(match.group(2))
    if not 1 <= month <= 12:
        raise ValueError(f"no such month: {text!r}")
    if match.group(3) is None:
        last_day = calendar.monthrange(year, month)[1]
        return Period(datetime.date(year, month, 1), datetime.date(year, month, last_day))
    try:
        day = datetime.date(year, month, int(match.group(3)))
    except ValueError:
        raise ValueError(f"no such day: {text!r}") from None
    return Period(day, day)


def parse_day(text: object) -> datetime.date:
    """Read a full date YYYY-MM-DD (a work date, or the day a row was verified)."""
    if not (isinstance(text, str) and len(text) == 10):
        raise ValueError(f"expected YYYY-MM-DD, got {text!r}")
    return parse_period(text).first


def known_on(known: str) -> datetime.date:
    """The day a row counts as known.

    A known date given only to the month or the year counts as known on the
    last day of that period, so that nothing from the future slips in.
    """
    return parse_period(known).last


def is_known_by(known: str, work_date: datetime.date) -> bool:
    """A row is visible on a work date when known <= work date."""
    return known_on(known) <= work_date


def in_known_order(items: Iterable[T], known_of: Callable[[T], str]) -> List[T]:
    """Sort by the day each item counts as known. Items known on the same day
    keep their order, so pass them in timeline order (file, then line)."""
    return sorted(items, key=lambda item: known_on(known_of(item)))


def is_in_year(text: str, year: int) -> bool:
    """True when the date falls in the given year (the file a row belongs to)."""
    return parse_period(text).first.year == year


def is_after(earlier: str, later: str) -> bool:
    """True when every day of `later` comes after every day of `earlier`."""
    return parse_period(later).first > parse_period(earlier).last


def is_same_date(a: str, b: str) -> bool:
    """True when both dates name the same day, month or year."""
    return parse_period(a) == parse_period(b)


# Plans -----------------------------------------------------------------

SCHEDULED = "scheduled"  # a planned date is set
UNDECIDED = "undecided"  # the plan stands but its date is not set yet
CANCELLED = "cancelled"  # no plan is in force
DONE = "done"  # it took effect

PLAN_STATES = (SCHEDULED, UNDECIDED, CANCELLED, DONE)


@dataclass(frozen=True)
class Plan:
    """How a thread reads as of a work date."""

    thread: str
    row_id: str
    stage: str
    planned: Optional[str]
    state: str


def read_plan(row: Mapping) -> Plan:
    """Read the plan from the row that is the latest known in its thread."""
    stage = row["stage"]
    occurred = row.get("occurred")
    if stage == "cancelled":
        planned, state = None, CANCELLED
    elif stage == "effective":
        planned, state = occurred, DONE
    elif occurred is None:
        planned, state = None, UNDECIDED
    else:
        planned, state = occurred, SCHEDULED
    return Plan(row["thread"], row["id"], stage, planned, state)


def plans_of(rows: Sequence[Mapping]) -> dict:
    """Plans by thread, read from the given rows only.

    In each thread the row with the latest known date is read. If two rows
    of a thread count as known on the same day, the one that comes later in
    `rows` is read, so rows must be passed in timeline order.
    """
    latest: dict = {}
    for position, row in enumerate(rows):
        thread = row.get("thread")
        if thread is None:
            continue
        key = (known_on(row["known"]), position)
        if thread not in latest or key > latest[thread][0]:
            latest[thread] = (key, row)
    return {thread: read_plan(latest[thread][1]) for thread in sorted(latest)}


# What a worker gets ------------------------------------------------------

# Columns of the worker's table. sources, status, verified and tech markers are
# never handed over: the verified date and name are from today, the sources
# are pages written later, and the markers are the answers of the check.
WORKER_COLUMNS = (
    "id",
    "thread",
    "known",
    "occurred",
    "kind",
    "stage",
    "title",
    "impact",
    "industries",
    "areas",
    "tech_product",
    "tech_version",
)


def worker_row(row: Mapping) -> dict:
    """Keep only the columns a worker may see."""
    tech = row.get("tech") or {}
    return {
        "id": row["id"],
        "thread": row.get("thread"),
        "known": row["known"],
        "occurred": row.get("occurred"),
        "kind": row["kind"],
        "stage": row["stage"],
        "title": row["title"],
        "impact": row["impact"],
        "industries": list(row["industries"]),
        "areas": list(row["areas"]),
        "tech_product": tech.get("product"),
        "tech_version": tech.get("version"),
    }


def matches_industry(row_industries: Iterable[str], company: Optional[str]) -> bool:
    """True when a row concerns the company's industry.

    A row matches when it lists `*`, or when one of its codes and the
    company's code starts with the other (company C10 takes rows for C and
    C10 but not C20; company C also takes C10).
    """
    if company is None:
        return True
    for code in row_industries:
        if code == "*" or code.startswith(company) or company.startswith(code):
            return True
    return False


@dataclass(frozen=True)
class PlanNote:
    """A thread whose plan would read differently with the left-out rows."""

    thread: str
    unverified_row_id: str
    plan: Optional[Plan]


@dataclass(frozen=True)
class Selection:
    work_date: datetime.date
    rows: list  # worker rows, in timeline order
    plans: list  # Plan objects, by thread
    left_out: list  # ids of visible rows left out because they are unverified
    plan_notes: list  # PlanNote objects


def select(
    rows: Sequence[Mapping],
    work_date: datetime.date,
    industry: Optional[str] = None,
    areas: Optional[Iterable[str]] = None,
) -> Selection:
    """Choose what a worker may see on a work date.

    Only rows known by the work date, in the company's industry and verified
    are handed over. With `areas`, only rows that touch one of those areas are
    (what one person sees). Visible rows left out because they are unverified are
    reported by id, together with any thread whose plan they would change.
    `rows` must be in timeline order.
    """
    wanted = None if areas is None else set(areas)
    visible = [
        row
        for row in rows
        if is_known_by(row["known"], work_date)
        and matches_industry(row["industries"], industry)
        and (wanted is None or wanted & set(row["areas"]))
    ]
    handed = [row for row in visible if row["status"] == "verified"]
    left_out = [row["id"] for row in visible if row["status"] != "verified"]
    plans = plans_of(handed)
    notes = []
    for thread, plan in plans_of(visible).items():
        if plans.get(thread) != plan:
            notes.append(PlanNote(thread, plan.row_id, plans.get(thread)))
    return Selection(
        work_date=work_date,
        rows=[worker_row(row) for row in handed],
        plans=list(plans.values()),
        left_out=left_out,
        plan_notes=notes,
    )


# People -----------------------------------------------------------------


def is_with_company(person: Mapping, day: datetime.date) -> bool:
    """True when the person is with the company on that day. Without `from`
    or `until` there is no limit on that side."""
    first, last = person.get("from"), person.get("until")
    return (first is None or parse_day(first) <= day) and (
        last is None or day <= parse_day(last)
    )


def is_in_day_order(earlier: str, later: str) -> bool:
    """True when two full dates are in order, or the same day."""
    return parse_day(earlier) <= parse_day(later)


def is_day_in_years(day: str, first_year: int, last_year: int) -> bool:
    return first_year <= parse_day(day).year <= last_year


# Company events ---------------------------------------------------------

# Columns of a company event that may be handed over. people, world and phase
# are the Scriptwriter's own notes. The tools go in a table of their own.
COMPANY_COLUMNS = ("id", "thread", "known", "occurred", "stage", "title", "impact", "areas")


def person_knows(event: Mapping, person_id: str) -> bool:
    """True when the person is among those who know of a company event."""
    return "*" in event["people"] or person_id in event["people"]


@dataclass(frozen=True)
class CompanySelection:
    rows: list  # company rows, in timeline order
    plans: list  # Plan objects, by thread


def select_company(
    events: Sequence[Mapping], work_date: datetime.date, person_id: str
) -> CompanySelection:
    """Choose the company events a person knows of on a work date.
    `events` must be in timeline order."""
    handed = [
        event
        for event in events
        if is_known_by(event["known"], work_date) and person_knows(event, person_id)
    ]
    return CompanySelection(
        rows=[{column: event.get(column) for column in COMPANY_COLUMNS} for event in handed],
        plans=list(plans_of(handed).values()),
    )


# Tools ------------------------------------------------------------------


@dataclass(frozen=True)
class Tool:
    product: str
    version: str
    since: str  # the day the company started using it


def is_usable_from(basis_occurred: str, adopted: str) -> bool:
    """True when a version had become available by the day the company started
    using it. A date given to the month or the year counts from its last day."""
    return known_on(basis_occurred) <= known_on(adopted)


def tools_on(events: Sequence[Mapping], work_date: datetime.date) -> List[Tool]:
    """The tools the company uses on a work date, one version per product.

    Only adoptions with a basis count. When a product was adopted more than
    once, the latest adoption is read. `events` must be in timeline order.
    """
    latest: dict = {}
    for position, event in enumerate(events):
        tool = event.get("tool")
        if tool is None or tool["basis"] is None:
            continue
        started = known_on(event["occurred"])
        if started > work_date or not is_known_by(event["known"], work_date):
            continue
        key = (started, position)
        if tool["product"] not in latest or key > latest[tool["product"]][0]:
            latest[tool["product"]] = (
                key,
                Tool(tool["product"], tool["version"], event["occurred"]),
            )
    return [latest[product][1] for product in sorted(latest)]


# Dates written in papers ------------------------------------------------


def _covers(outer: Period, inner: Period) -> bool:
    return outer.first <= inner.first and inner.last <= outer.last


def may_be_written(
    mentioned: Period,
    due: datetime.date,
    visible: Iterable[Period],
    ahead: Iterable[Period],
) -> bool:
    """True when a date may be written in something handed over.

    Everyday papers hold dates a little ahead (delivery dates, meetings), so
    dates up to the day of handing over (`due`) pass. A later one passes only
    when it is
    - a visible planned date (or the month or year such a date falls in), or
    - a date the Scriptwriter listed in `ahead` (or one inside it, or the
      month or year it falls in).
    A month or a year that has begun by the day of handing over is not later.
    """
    if mentioned.first <= due:
        return True
    if any(_covers(mentioned, period) for period in visible):
        return True
    return any(_covers(mentioned, p) or _covers(p, mentioned) for p in ahead)
