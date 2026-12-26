"""`python -m legacylab check`: does the timeline follow the format?

Covers the file, field, date, id and certainty checks of the automatic pull
request checks in docs/design.md. Not covered yet: rows whose fact fields
changed while verified (needs the state before the pull request) and the
commit check.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple
from urllib.parse import parse_qsl, urlsplit

from . import boundary
from .timeline import (
    AREAS,
    FIELDS,
    KINDS,
    MARKER_LANGS,
    PRODUCTS,
    REQUIRED_FIELDS,
    STAGES,
    STATUSES,
    Row,
    Violation,
    is_isic_code,
    read_timelines,
)

# Query parameters that only track where a visitor came from.
TRACKING_PARAMETERS = frozenset(
    {
        "fbclid",
        "gclid",
        "dclid",
        "gbraid",
        "wbraid",
        "msclkid",
        "mc_cid",
        "mc_eid",
        "igshid",
        "yclid",
        "ocid",
        "_ga",
        "_gl",
    }
)

SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"


@dataclass(frozen=True)
class CheckResult:
    rows: int  # lines read as JSON objects
    violations: List[Violation]


def check(data_dir: Path) -> CheckResult:
    """Check every timeline file under data_dir."""
    rows, violations = read_timelines(data_dir)
    for row in rows:
        violations.extend(check_row(row))
    violations.extend(check_ids(rows))
    violations.extend(_check_markers(rows))
    return CheckResult(len(rows), sorted(violations, key=lambda v: (v.file, v.line)))


def check_row(row: Row) -> List[Violation]:
    found: List[str] = []
    check_event(row, FIELDS, REQUIRED_FIELDS, found)
    _check_certainty(row.data, found)
    _check_tech(row.data, found)
    return [row.violation(message) for message in found]


def check_event(
    row: Row, fields: Sequence[str], required: Sequence[str], found: List[str]
) -> None:
    """The rules that the outside world and the company events share."""
    data = row.data
    check_fields(data, fields, required, found)
    _check_id(row, found)
    _check_thread(data, found)
    _check_words(data, found)
    _check_dates(row, found)
    _check_where(data, found)


def check_fields(
    data: dict, fields: Sequence[str], required: Sequence[str], found: List[str]
) -> None:
    for key in data:
        if key not in fields:
            found.append(f"unknown field {key!r}")
    for key in required:
        if key not in data:
            hint = " (write null for an empty date)" if key == "occurred" else ""
            found.append(f"missing field {key!r}{hint}")


def _check_id(row: Row, found: List[str]) -> None:
    row_id = row.data.get("id")
    if "id" not in row.data:
        return
    pattern = re.escape(row.timeline) + r"-[0-9]{4}-" + SLUG
    if not (isinstance(row_id, str) and re.fullmatch(pattern, row_id)):
        found.append(f"id must look like {row.timeline}-<year>-<short-name>, got {row_id!r}")


def _check_thread(data: dict, found: List[str]) -> None:
    if "thread" in data:
        thread = data["thread"]
        if not (isinstance(thread, str) and re.fullmatch(SLUG, thread)):
            found.append(f"thread must be lowercase words joined by '-', got {thread!r}")


def _check_words(data: dict, found: List[str]) -> None:
    if "kind" in data and data["kind"] not in KINDS:
        found.append(f"kind must be one of {', '.join(KINDS)}, got {data['kind']!r}")
    if "stage" in data and data["stage"] not in STAGES:
        found.append(f"stage must be one of {', '.join(STAGES)}, got {data['stage']!r}")
    for key in ("title", "impact"):
        if key in data:
            check_line(key, data[key], found)


def check_line(name: str, value: object, found: List[str]) -> None:
    """A text of one line that is not empty."""
    if not (isinstance(value, str) and value.strip()):
        found.append(f"{name} must be a non-empty string")
    elif "\n" in value or "\r" in value:
        found.append(f"{name} must be one line")


def _check_dates(row: Row, found: List[str]) -> None:
    data = row.data
    known = data.get("known")
    known_ok = False
    if "known" in data:
        try:
            boundary.parse_period(known)
            known_ok = True
        except ValueError as error:
            found.append(f"known: {error}")
    if known_ok and row.year is not None and not boundary.is_in_year(known, row.year):
        found.append(f"known {known} is not in {row.year}, the year of the file")

    if "occurred" not in data:
        return
    occurred = data["occurred"]
    occurred_ok = occurred is None
    if occurred is not None:
        try:
            boundary.parse_period(occurred)
            occurred_ok = True
        except ValueError as error:
            found.append(f"occurred: {error}")

    stage = data.get("stage")
    if not (known_ok and occurred_ok and stage in STAGES):
        return
    if stage == "cancelled":
        if occurred is not None:
            found.append("a cancelled row must have occurred null")
    elif stage == "effective":
        if occurred is None or not boundary.is_same_date(known, occurred):
            found.append("an effective row must have occurred equal to known")
    elif occurred is None:
        if stage == "confirmed":
            found.append("a confirmed row must have an occurred date")
    elif not boundary.is_after(known, occurred):
        found.append(f"a {stage} row must have occurred after known")


def _check_where(data: dict, found: List[str]) -> None:
    if "industries" in data:
        industries = data["industries"]
        if not (isinstance(industries, list) and industries):
            found.append("industries must be a non-empty list")
        else:
            for code in industries:
                if code != "*" and not is_isic_code(code):
                    found.append(f"industries: {code!r} is not '*' or an ISIC Rev.4 code")
            check_no_repeats("industries", industries, found)
    if "areas" in data:
        check_areas(data["areas"], found)


def check_areas(areas: object, found: List[str]) -> None:
    if not (isinstance(areas, list) and areas):
        found.append("areas must be a non-empty list")
        return
    for area in areas:
        if area not in AREAS:
            found.append(f"areas: {area!r} is not one of the 10 areas")
    check_no_repeats("areas", areas, found)


def _check_certainty(data: dict, found: List[str]) -> None:
    if "sources" in data:
        sources = data["sources"]
        if not (isinstance(sources, list) and sources):
            found.append("sources must be a non-empty list of URLs")
        else:
            for url in sources:
                problem = _source_problem(url)
                if problem:
                    found.append(f"sources: {problem}")
            check_no_repeats("sources", sources, found)

    status = data.get("status")
    if "status" in data and status not in STATUSES:
        found.append(f"status must be one of {', '.join(STATUSES)}, got {status!r}")
    if status == "verified":
        if "verified" not in data:
            found.append("a verified row must have verified (on and by)")
        else:
            _check_verified(data["verified"], found)
    elif status == "unverified" and "verified" in data:
        found.append("an unverified row must not have verified")


def _check_verified(verified: object, found: List[str]) -> None:
    if not isinstance(verified, dict):
        found.append("verified must be an object with on and by")
        return
    for key in verified:
        if key not in ("on", "by"):
            found.append(f"verified: unknown field {key!r}")
    if "on" not in verified:
        found.append("verified: missing on")
    else:
        try:
            boundary.parse_day(verified["on"])
        except ValueError as error:
            found.append(f"verified.on: {error}")
    by = verified.get("by")
    if "by" not in verified:
        found.append("verified: missing by")
    elif not (isinstance(by, str) and by.strip()):
        found.append("verified.by must be a non-empty string")


def _source_problem(url: object) -> str:
    if not isinstance(url, str) or not re.match(r"https?://[^\s/]+", url):
        return f"{url!r} is not an http(s) URL"
    if any(ch.isspace() for ch in url):
        return f"{url!r} contains whitespace"
    query = urlsplit(url).query
    for name, _ in parse_qsl(query, keep_blank_values=True):
        lowered = name.lower()
        if lowered.startswith("utm_") or lowered in TRACKING_PARAMETERS:
            return f"{url!r} has the tracking parameter {name!r}"
    return ""


def _check_tech(data: dict, found: List[str]) -> None:
    kind = data.get("kind")
    if "tech" not in data:
        if kind == "tech":
            found.append("a tech row must have tech (product and version)")
        return
    if kind != "tech":
        found.append("only a tech row may have tech")
    tech = data["tech"]
    if not isinstance(tech, dict):
        found.append("tech must be an object")
        return
    for key in tech:
        if key not in ("product", "version", "markers"):
            found.append(f"tech: unknown field {key!r}")
    if tech.get("product") not in PRODUCTS:
        found.append(f"tech.product must be one of {', '.join(PRODUCTS)}, got {tech.get('product')!r}")
    version = tech.get("version")
    if not (isinstance(version, str) and version.strip()):
        found.append("tech.version must be a non-empty string")
    if "markers" in tech:
        markers = tech["markers"]
        if not (isinstance(markers, list) and markers):
            found.append("tech.markers must be a non-empty list (leave it out when there are none)")
            return
        for number, marker in enumerate(markers, start=1):
            _check_marker(number, marker, found)


def _check_marker(number: int, marker: object, found: List[str]) -> None:
    where = f"tech.markers[{number}]"
    if not isinstance(marker, dict):
        found.append(f"{where} must be an object")
        return
    for key in marker:
        if key not in ("lang", "name", "pattern"):
            found.append(f"{where}: unknown field {key!r}")
    if marker.get("lang") not in MARKER_LANGS:
        found.append(f"{where}.lang must be one of {', '.join(MARKER_LANGS)}, got {marker.get('lang')!r}")
    for key in ("name", "pattern"):
        value = marker.get(key)
        if not (isinstance(value, str) and value.strip()):
            found.append(f"{where}.{key} must be a non-empty string")
        elif key == "pattern":
            try:
                re.compile(value)
            except (re.error, OverflowError, RecursionError) as error:
                found.append(f"{where}.pattern is not a regular expression ({error})")


def check_no_repeats(field: str, values: list, found: List[str]) -> None:
    seen = set()
    for value in values:
        if isinstance(value, str):
            if value in seen:
                found.append(f"{field}: {value!r} appears twice")
            seen.add(value)


def check_ids(rows: List[Row]) -> List[Violation]:
    """No id is used twice."""
    first: Dict[str, Row] = {}
    found = []
    for row in rows:
        row_id = row.data.get("id")
        if not isinstance(row_id, str):
            continue
        if row_id in first:
            other = first[row_id]
            found.append(row.violation(f"id is already used at {other.file}:{other.line}"))
        else:
            first[row_id] = row
    return found


def _check_markers(rows: List[Row]) -> List[Violation]:
    """Markers for one product version go on one row only."""
    first: Dict[Tuple[str, str], Row] = {}
    found = []
    for row in rows:
        tech = row.data.get("tech")
        if not (isinstance(tech, dict) and tech.get("markers")):
            continue
        key = (tech.get("product"), tech.get("version"))
        if not all(isinstance(part, str) for part in key):
            continue
        if key in first:
            other = first[key]
            found.append(
                row.violation(
                    f"markers for {key[0]} {key[1]} are already on {other.label} "
                    f"({other.file}:{other.line})"
                )
            )
        else:
            first[key] = row
    return found
