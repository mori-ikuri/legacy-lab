"""`python -m legacylab check-script`: does the script follow the format?

Reads what the Scriptwriter wrote (people, company events, Phases, paper
folders) and checks the writing rules, the links between ids, and the order
of dates. The rules are in docs/run-format.md (the Japanese version is
authoritative). What the company events share with the outside-world timeline
is checked by the same functions as `check`.
"""

from __future__ import annotations

import datetime
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from . import boundary, guard
from .check import SLUG, check_areas, check_event, check_fields, check_ids, check_line
from .index import read_rows
from .timeline import (
    PRODUCTS,
    Row,
    Violation,
    is_country_code,
    is_isic_code,
    load_json,
    read_jsonl,
)
from .writing import Refused

STATE = "control/state.json"
CONDITIONS = "control/conditions.json"
SOURCE = "script/source.sqlite"
PEOPLE = "script/people.json"
EVENTS = "script/events.jsonl"
PHASES = "script/phases.json"
PAPERS = "script/phases"

DEFAULT_QUESTIONS = 5

ROLES = ("developer", "respondent", "other")

CONDITION_FIELDS = ("country", "industry", "language", "from", "to", "scale", "timeline")
PERSON_REQUIRED = ("id", "name", "title", "role")
PERSON_FIELDS = PERSON_REQUIRED + ("areas", "from", "until")
EVENT_REQUIRED = ("id", "known", "occurred", "stage", "title", "impact", "areas", "people")
EVENT_FIELDS = EVENT_REQUIRED + ("thread", "world", "phase", "tool")
PHASE_REQUIRED = ("number", "work_date", "due", "title", "purpose", "includes", "leaves")
PHASE_FIELDS = PHASE_REQUIRED + ("questions", "ahead")


@dataclass(frozen=True)
class Phase:
    number: int
    work_date: datetime.date
    due: str
    questions: int
    ahead: Tuple[str, ...]

    @property
    def folder(self) -> str:
        return phase_folder(self.number)


@dataclass(frozen=True)
class Script:
    """A script that passed every check."""

    conditions: dict
    people: List[dict]
    events: List[dict]  # in timeline order
    phases: List[Phase]
    world: List[dict]  # every row of source.sqlite, in timeline order

    def person(self, person_id: str) -> Optional[dict]:
        return next((p for p in self.people if p["id"] == person_id), None)

    def developer_on(self, day: datetime.date) -> dict:
        return _with_role(self.people, "developer", day)[0]

    def respondents_on(self, day: datetime.date) -> List[dict]:
        return _with_role(self.people, "respondent", day)


@dataclass(frozen=True)
class ScriptCheck:
    violations: List[Violation]
    needs_look: List[str]  # tools whose basis is null
    not_yet: List[str]  # papers still to be written, of Phases not opened yet
    script: Optional[Script]  # None when there are violations


def phase_folder(number: int) -> str:
    return f"{number:02d}"


def _with_role(people: Sequence[dict], role: str, day: datetime.date) -> List[dict]:
    return [p for p in people if p["role"] == role and boundary.is_with_company(p, day)]


def read_state(run: Path) -> dict:
    """The state of a run folder. Raises Refused when there is none."""
    try:
        state = json.loads((Path(run) / STATE).read_text(encoding="utf-8"))
        number, _ = state["phase"], state["status"]
        if not _is_number(number):
            raise ValueError(f"phase is {number!r}")
    except FileNotFoundError:
        raise Refused(f"not a run folder (no {STATE}): {run}") from None
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise Refused(f"cannot read {STATE}: {error!r}") from None
    return state


def check_script(run: Path) -> ScriptCheck:
    """Check the script of a run folder. Raises Refused when the state or the
    source database is missing."""
    run = Path(run)
    opened = read_state(run)["phase"]  # the last Phase that was opened
    world = read_rows(run / SOURCE)
    problems: List[Violation] = []
    not_yet: List[str] = []

    conditions = _read_conditions(run, problems)
    people = _read_people(run, problems)
    phases = _read_phases(run, problems)
    rows = _read_events(run, problems)

    # The links below are read only from parts that are well formed, so that
    # one mistake is not reported again as the failure of everything after it.
    people_ok = not _has(problems, PEOPLE)
    phases_ok = not _has(problems, PHASES)
    if phases_ok and not _has(problems, CONDITIONS):
        _check_years(conditions, phases, problems)
    if people_ok and phases_ok:
        _check_developers(people, phases, problems)
        _check_papers(run, people, phases, opened, problems, not_yet)
    _check_event_links(
        rows,
        {p["id"] for p in people} if people_ok else None,
        {p["number"]: p for p in phases} if phases_ok else None,
        {row["id"]: row for row in world},
        problems,
    )

    needs_look = [
        f"{row.data['tool'].get('product')} {row.data['tool'].get('version')} ({row.label}): "
        "no row shows that it was available"
        for row in rows
        if isinstance(row.data.get("tool"), dict)
        and "basis" in row.data["tool"]
        and row.data["tool"]["basis"] is None
    ]
    if problems:
        return ScriptCheck(problems, needs_look, not_yet, None)
    script = Script(
        conditions=conditions,
        people=people,
        events=boundary.in_known_order([row.data for row in rows], lambda e: e["known"]),
        phases=[
            Phase(
                number=p["number"],
                work_date=boundary.parse_day(p["work_date"]),
                due=p["due"],
                questions=p.get("questions", DEFAULT_QUESTIONS),
                ahead=tuple(p.get("ahead", ())),
            )
            for p in phases
        ],
        world=world,
    )
    return ScriptCheck([], needs_look, not_yet, script)


def _has(problems: List[Violation], file: str) -> bool:
    return any(p.file == file for p in problems)


# Reading ----------------------------------------------------------------


def _read_json(run: Path, file: str, problems: List[Violation]) -> object:
    """Parse a JSON file, or report why not and return None."""

    def problem(message: str) -> None:
        problems.append(Violation(file, None, "-", message))

    try:
        raw = (run / file).read_bytes()
    except FileNotFoundError:
        problem("file not found")
        return None
    except OSError as error:
        problem(f"cannot read the file ({error.strerror})")
        return None
    if raw.startswith(b"\xef\xbb\xbf"):
        problem("file starts with a UTF-8 byte order mark")
        raw = raw[3:]
    try:
        value, duplicates = load_json(raw.decode("utf-8"))
    except UnicodeDecodeError:
        problem("file is not valid UTF-8")
        return None
    except (ValueError, RecursionError) as error:
        problem(f"file is not valid JSON ({error})")
        return None
    for key in duplicates:
        problem(f"field appears twice: {key!r}")
    return value


def _read_objects(
    run: Path, file: str, key: str, problems: List[Violation]
) -> List[Tuple[str, dict]]:
    """Read a JSON array of objects. Returns (name for messages, object)."""
    value = _read_json(run, file, problems)
    if value is None:
        if not _has(problems, file):
            problems.append(Violation(file, None, "-", "must be a non-empty array of objects"))
        return []
    if not (isinstance(value, list) and value):
        problems.append(Violation(file, None, "-", "must be a non-empty array of objects"))
        return []
    found = []
    for position, item in enumerate(value, start=1):
        if not isinstance(item, dict):
            problems.append(Violation(file, None, f"item {position}", "must be an object"))
            continue
        name = item.get(key)
        label = str(name) if isinstance(name, (str, int)) and str(name) else f"item {position}"
        found.append((label if key == "id" else f"Phase {label}", item))
    return found


def check_conditions(data: Mapping) -> List[str]:
    """The rules for control/conditions.json. Returns what is wrong."""
    found: List[str] = []
    check_fields(dict(data), CONDITION_FIELDS, CONDITION_FIELDS, found)
    if "country" in data and not is_country_code(data["country"]):
        found.append(f"country must be a two-letter code such as jp, got {data['country']!r}")
    if "industry" in data and not is_isic_code(data["industry"]):
        found.append(
            f"industry must be an ISIC Rev.4 code such as C or C10, got {data['industry']!r}"
        )
    if "language" in data and data["language"] not in PRODUCTS:
        found.append(f"language must be one of {', '.join(PRODUCTS)}, got {data['language']!r}")
    years_ok = True
    for key in ("from", "to"):
        if key in data and not (_is_number(data[key]) and 1000 <= data[key] <= 9999):
            found.append(f"{key} must be a year, got {data[key]!r}")
            years_ok = False
    if years_ok and "from" in data and "to" in data and data["from"] > data["to"]:
        found.append(f"from ({data['from']}) must not be after to ({data['to']})")
    if "scale" in data and not (isinstance(data["scale"], str) and data["scale"].strip()):
        found.append("scale must be a non-empty string")
    if "timeline" in data and not (
        isinstance(data["timeline"], str) and re.fullmatch(r"[0-9a-f]{64}", data["timeline"])
    ):
        found.append("timeline must be a SHA-256")
    return found


def _read_conditions(run: Path, problems: List[Violation]) -> dict:
    data = _read_json(run, CONDITIONS, problems)
    if not isinstance(data, dict):
        if not _has(problems, CONDITIONS):
            problems.append(Violation(CONDITIONS, None, "-", "must be an object"))
        return {}
    problems.extend(Violation(CONDITIONS, None, "-", m) for m in check_conditions(data))
    return data


def _read_people(run: Path, problems: List[Violation]) -> List[dict]:
    items = _read_objects(run, PEOPLE, "id", problems)
    seen = set()
    for label, person in items:
        found: List[str] = []
        check_fields(person, PERSON_FIELDS, PERSON_REQUIRED, found)
        if "id" in person:
            person_id = person["id"]
            if not (isinstance(person_id, str) and re.fullmatch(SLUG, person_id)):
                found.append(
                    f"id must be lowercase letters, digits and hyphens, got {person_id!r}"
                )
            elif person_id in seen:
                found.append("id is already used")
            else:
                seen.add(person_id)
        for key in ("name", "title"):
            if key in person:
                check_line(key, person[key], found)
        if "role" in person and person["role"] not in ROLES:
            found.append(f"role must be one of {', '.join(ROLES)}, got {person['role']!r}")
        if "areas" in person:
            check_areas(person["areas"], found)
        elif person.get("role") == "respondent":
            found.append("a respondent must have areas")
        days = {key: _check_day(person, key, found) for key in ("from", "until")}
        if all(days.values()) and not boundary.is_in_day_order(person["from"], person["until"]):
            found.append("from must not be after until")
        problems.extend(Violation(PEOPLE, None, label, message) for message in found)
    return [person for _, person in items]


def _read_phases(run: Path, problems: List[Violation]) -> List[dict]:
    items = _read_objects(run, PHASES, "number", problems)
    previous: Optional[dict] = None
    for position, (label, phase) in enumerate(items, start=1):
        found: List[str] = []
        check_fields(phase, PHASE_FIELDS, PHASE_REQUIRED, found)
        if "number" in phase and not (
            _is_number(phase["number"]) and phase["number"] == position
        ):
            found.append(f"number must be {position} here (1, 2, 3, ...), got {phase['number']!r}")
        work_date = _check_day(phase, "work_date", found)
        due = _check_day(phase, "due", found)
        if work_date and due and not boundary.is_in_day_order(phase["work_date"], phase["due"]):
            found.append("due must not be before work_date")
        if (
            work_date
            and previous is not None
            and not boundary.is_in_day_order(previous["due"], phase["work_date"])
        ):
            found.append(
                f"work_date {phase['work_date']} is before {previous['due']}, "
                "the day the previous Phase is handed over"
            )
        previous = phase if due else None
        for key in ("title", "purpose"):
            if key in phase and not (isinstance(phase[key], str) and phase[key].strip()):
                found.append(f"{key} must be a non-empty string")
        if "includes" in phase and not (_is_text_list(phase["includes"]) and phase["includes"]):
            found.append("includes must be a non-empty list of strings")
        if "leaves" in phase and not _is_text_list(phase["leaves"]):
            found.append("leaves must be a list of strings")
        if "questions" in phase and not (
            _is_number(phase["questions"]) and phase["questions"] >= 0
        ):
            found.append(f"questions must be a number, 0 or more, got {phase['questions']!r}")
        if "ahead" in phase:
            if not isinstance(phase["ahead"], list):
                found.append("ahead must be a list of dates")
            else:
                for date in phase["ahead"]:
                    try:
                        boundary.parse_period(date)
                    except ValueError as error:
                        found.append(f"ahead: {error}")
        problems.extend(Violation(PHASES, None, label, message) for message in found)
    return [phase for _, phase in items]


def _read_events(run: Path, problems: List[Violation]) -> List[Row]:
    rows: List[Row] = []
    if not (run / EVENTS).is_file():
        problems.append(Violation(EVENTS, None, "-", "file not found"))
        return rows
    found: List[Violation] = []
    read_jsonl(run / EVENTS, "co", None, rows, found, shown=EVENTS)
    for row in rows:
        messages: List[str] = []
        check_event(row, EVENT_FIELDS, EVENT_REQUIRED, messages)
        found.extend(row.violation(message) for message in messages)
    found.extend(check_ids(rows))
    problems.extend(sorted(found, key=lambda v: v.line or 0))
    return rows


def _check_day(data: Mapping, key: str, found: List[str]) -> bool:
    if key not in data:
        return False
    try:
        boundary.parse_day(data[key])
    except ValueError as error:
        found.append(f"{key}: {error}")
        return False
    return True


def _is_number(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_text_list(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) and v.strip() for v in value)


# Links ------------------------------------------------------------------


def _check_years(conditions: dict, phases: List[dict], problems: List[Violation]) -> None:
    first, last = conditions["from"], conditions["to"]
    for phase in phases:
        if not boundary.is_day_in_years(phase["work_date"], first, last):
            problems.append(
                Violation(
                    PHASES,
                    None,
                    f"Phase {phase['number']}",
                    f"work_date {phase['work_date']} is not in {first} to {last}, "
                    "the years in the conditions",
                )
            )


def _check_developers(
    people: List[dict], phases: List[dict], problems: List[Violation]
) -> None:
    for phase in phases:
        present = _with_role(people, "developer", boundary.parse_day(phase["work_date"]))
        if len(present) != 1:
            who = ", ".join(p["id"] for p in present) or "nobody"
            problems.append(
                Violation(
                    PEOPLE,
                    None,
                    f"Phase {phase['number']}",
                    f"there must be exactly one developer on {phase['work_date']}, found {who}",
                )
            )


def _check_event_links(
    rows: List[Row],
    people: Optional[set],
    phases: Optional[Dict[int, dict]],
    world: Dict[str, dict],
    problems: List[Violation],
) -> None:
    for row in rows:
        found: List[str] = []
        data = row.data
        if "people" in data:
            _check_event_people(data["people"], people, found)
        if "world" in data:
            _check_event_world(data, world, found)
        if "phase" in data and phases is not None:
            _check_event_phase(data, phases, found)
        if "tool" in data:
            _check_event_tool(data, world, found)
        problems.extend(row.violation(message) for message in found)


def _check_event_people(value: object, people: Optional[set], found: List[str]) -> None:
    if not (isinstance(value, list) and value and all(isinstance(v, str) for v in value)):
        found.append('people must be a non-empty list of ids, or ["*"]')
        return
    if "*" in value:
        if len(value) > 1:
            found.append('people: "*" must stand alone')
        return
    for person_id in value:
        if people is not None and person_id not in people:
            found.append(f"people: {person_id!r} is not in people.json")
    if len(set(value)) != len(value):
        found.append("people: the same id appears twice")


def _dates_ok(data: Mapping, *keys: str) -> bool:
    try:
        for key in keys:
            boundary.parse_period(data.get(key))
    except ValueError:
        return False
    return True


def _check_event_world(data: dict, world: Dict[str, dict], found: List[str]) -> None:
    row = world.get(data["world"]) if isinstance(data["world"], str) else None
    if row is None:
        found.append(f"world: {data['world']!r} is not a row of the outside-world timeline")
    elif _dates_ok(data, "known") and boundary.is_after(data["known"], row["known"]):
        found.append(
            f"world: {row['id']} became known on {row['known']}, after this event ({data['known']})"
        )


def _check_event_phase(data: dict, phases: Dict[int, dict], found: List[str]) -> None:
    phase = phases.get(data["phase"]) if _is_number(data["phase"]) else None
    if phase is None:
        found.append(f"phase: there is no Phase {data['phase']!r}")
    elif _dates_ok(data, "known") and not boundary.is_known_by(
        data["known"], boundary.parse_day(phase["work_date"])
    ):
        found.append(
            f"phase: the event is known on {data['known']}, after the work date of "
            f"Phase {data['phase']} ({phase['work_date']})"
        )


def _check_event_tool(data: dict, world: Dict[str, dict], found: List[str]) -> None:
    tool = data["tool"]
    if not isinstance(tool, dict):
        found.append("tool must be an object")
        return
    before = len(found)
    for key in tool:
        if key not in ("product", "version", "basis"):
            found.append(f"tool: unknown field {key!r}")
    if tool.get("product") not in PRODUCTS:
        found.append(
            f"tool.product must be one of {', '.join(PRODUCTS)}, got {tool.get('product')!r}"
        )
    version = tool.get("version")
    if not (isinstance(version, str) and version.strip()):
        found.append("tool.version must be a non-empty string")
    if "basis" not in tool:
        found.append("tool: missing basis (write null when no row shows it was available)")
    if data.get("stage") != "effective":
        found.append("the adoption of a tool must have stage effective")
    if len(found) > before or tool["basis"] is None:
        return

    basis = tool["basis"]
    row = world.get(basis) if isinstance(basis, str) else None
    if row is None:
        found.append(f"tool.basis: {basis!r} is not a row of the outside-world timeline")
        return
    row_tool = row.get("tech") or {}
    if (row_tool.get("product"), row_tool.get("version")) != (tool["product"], version):
        found.append(f"tool.basis: {basis} is not about {tool['product']} {version}")
        return
    if row["stage"] != "effective":
        found.append(f"tool.basis: {basis} is a {row['stage']} row, not an effective one")
        return
    if row["status"] != "verified":
        found.append(f"tool.basis: {basis} is not verified")
    if _dates_ok(data, "occurred") and not boundary.is_usable_from(
        row["occurred"], data["occurred"]
    ):
        found.append(
            f"tool.basis: {basis} happened on {row['occurred']}, "
            f"after the company started using it ({data['occurred']})"
        )


# Papers -----------------------------------------------------------------


def _respondent_ids(people: Sequence[dict], day: datetime.date) -> List[str]:
    return sorted(p["id"] for p in _with_role(people, "respondent", day))


def _missing_answers(
    run: Path, people: Sequence[dict], number: int, day: datetime.date
) -> List[Violation]:
    """The folders and about.md that respondents do not have yet."""
    found = []
    for person_id in _respondent_ids(people, day):
        place = f"{PAPERS}/{phase_folder(number)}/answer/{person_id}"
        if not (run / place).exists():
            message = "folder not found (a respondent; about.md goes in it)"
            found.append(Violation(place, None, "-", message))
        elif not (run / place / "about.md").is_file():
            found.append(Violation(f"{place}/about.md", None, "-", "file not found"))
    return found


def missing_papers(
    run: Path, people: Sequence[dict], number: int, day: datetime.date
) -> List[str]:
    """Everything a Phase still needs before it can be opened."""
    work = f"{PAPERS}/{phase_folder(number)}/work"
    papers, not_handed_over = guard.collect(run, work)
    lines = [] if papers or not_handed_over else [f"{work}: no papers"]
    return lines + [f"{v.file}: {v.message}" for v in _missing_answers(run, people, number, day)]


def _check_papers(
    run: Path,
    people: List[dict],
    phases: List[dict],
    opened: int,
    problems: List[Violation],
    not_yet: List[str],
) -> None:
    """The paper folders. What is missing is a problem only in a Phase that
    was opened; the papers of later Phases are still to be written."""
    base = run / PAPERS
    folders = {phase_folder(p["number"]) for p in phases}
    for entry in sorted(base.iterdir(), key=lambda p: p.name) if base.is_dir() else ():
        if entry.is_dir() and entry.name not in folders:  # a stray file is never handed over
            problems.append(
                Violation(
                    f"{PAPERS}/{entry.name}",
                    None,
                    "-",
                    "there is no such Phase (folders are 01, 02, ...)",
                )
            )
    for phase in phases:
        number, day = phase["number"], boundary.parse_day(phase["work_date"])
        shown = f"{PAPERS}/{phase_folder(number)}"
        answers = run / shown / "answer"
        if not ((run / shown / "work").exists() or answers.exists()):
            if number > opened:
                not_yet.append(f"{shown}: no papers for Phase {number}")
            continue
        expected = _respondent_ids(people, day)
        for name in sorted(p.name for p in answers.iterdir()) if answers.is_dir() else ():
            if name not in expected:
                problems.append(
                    Violation(
                        f"{shown}/answer/{name}",
                        None,
                        "-",
                        f"not the id of a respondent who is with the company on {day}",
                    )
                )
        if number > opened:
            not_yet.extend(missing_papers(run, people, number, day))
        else:
            problems.extend(_missing_answers(run, people, number, day))
