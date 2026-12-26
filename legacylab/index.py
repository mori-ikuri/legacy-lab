"""`python -m legacylab index`: build the source SQLite from the timelines.

The source database holds every row of one country's timeline and of the
world timeline, with all fields. It belongs to the Scriptwriter: it is
never handed to a worker. Workers get what `export` writes from it.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import List

from . import boundary
from .check import check
from .timeline import WORLD, Row, is_country_code, read_timelines
from .writing import Refused, create_database

SOURCE_SCHEMA = """
CREATE TABLE meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE events (
    seq INTEGER PRIMARY KEY,      -- timeline order: known_on, then file and line
    id TEXT NOT NULL UNIQUE,
    timeline TEXT NOT NULL,       -- country code or 'world'
    file TEXT NOT NULL,           -- <timeline>/<year>.jsonl under data/events
    line INTEGER NOT NULL,
    thread TEXT,
    known TEXT NOT NULL,
    known_on TEXT NOT NULL,       -- the day the row counts as known
    occurred TEXT,
    kind TEXT NOT NULL,
    stage TEXT NOT NULL,
    title TEXT NOT NULL,
    impact TEXT NOT NULL,
    industries TEXT NOT NULL,     -- JSON array
    areas TEXT NOT NULL,          -- JSON array
    sources TEXT NOT NULL,        -- JSON array
    status TEXT NOT NULL,
    verified_on TEXT,
    verified_by TEXT,
    tech_product TEXT,
    tech_version TEXT,
    tech_markers TEXT             -- JSON array
);
CREATE INDEX events_thread ON events (thread);
"""

_COLUMNS = (
    "seq",
    "id",
    "timeline",
    "file",
    "line",
    "thread",
    "known",
    "known_on",
    "occurred",
    "kind",
    "stage",
    "title",
    "impact",
    "industries",
    "areas",
    "sources",
    "status",
    "verified_on",
    "verified_by",
    "tech_product",
    "tech_version",
    "tech_markers",
)


def build(data_dir: Path, country: str, output: Path) -> int:
    """Write the source database for a country. Returns the number of rows.

    Refuses when the timelines do not pass `check`, or when output exists.
    """
    if not is_country_code(country):
        raise Refused(f"country must be a two-letter code such as jp, got {country!r}")
    violations = check(data_dir).violations
    if violations:
        raise Refused(
            "the timelines do not pass check:\n" + "\n".join(str(v) for v in violations)
        )
    if not (Path(data_dir) / country).is_dir():
        raise Refused(f"no timeline for country {country!r} in {data_dir}")
    rows, problems = read_timelines(data_dir, [country, WORLD])
    if problems:
        raise Refused("\n".join(str(p) for p in problems))
    # read_timelines gives timeline, year and line order; keep it within a day.
    ordered = boundary.in_known_order(rows, lambda r: r.data["known"])
    records = [_record(seq, row) for seq, row in enumerate(ordered, start=1)]
    meta = [("country", country), ("timelines", f"{country},{WORLD}")]

    def fill(conn: sqlite3.Connection) -> None:
        conn.executescript(SOURCE_SCHEMA)
        conn.executemany("INSERT INTO meta (key, value) VALUES (?, ?)", meta)
        placeholders = ", ".join("?" for _ in _COLUMNS)
        conn.executemany(
            f"INSERT INTO events ({', '.join(_COLUMNS)}) VALUES ({placeholders})", records
        )

    create_database(output, fill)
    return len(records)


def _record(seq: int, row: Row) -> tuple:
    data = row.data
    tech = data.get("tech") or {}
    verified = data.get("verified") or {}
    markers = tech.get("markers")
    return (
        seq,
        data["id"],
        row.timeline,
        f"{row.timeline}/{row.year}.jsonl",
        row.line,
        data.get("thread"),
        data["known"],
        boundary.known_on(data["known"]).isoformat(),
        data["occurred"],
        data["kind"],
        data["stage"],
        data["title"],
        data["impact"],
        _json(data["industries"]),
        _json(data["areas"]),
        _json(data["sources"]),
        data["status"],
        verified.get("on"),
        verified.get("by"),
        tech.get("product"),
        tech.get("version"),
        None if markers is None else _json(markers),
    )


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def read_rows(source: Path) -> List[dict]:
    """Read the source database back as timeline rows, in timeline order."""
    source = Path(source)
    if not source.is_file():
        raise Refused(f"source database not found: {source}")
    uri = source.resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        conn.row_factory = sqlite3.Row
        try:
            found = {r["name"] for r in conn.execute("PRAGMA table_info(events)")}
        except sqlite3.DatabaseError as error:
            raise Refused(f"cannot read {source}: {error}") from None
        missing = [c for c in _COLUMNS if c not in found]
        if missing:
            raise Refused(
                f"{source} is not a legacylab source database (missing {', '.join(missing)})"
            )
        return [_row(r) for r in conn.execute("SELECT * FROM events ORDER BY seq")]
    finally:
        conn.close()


def _row(record: sqlite3.Row) -> dict:
    row = {
        "id": record["id"],
        "known": record["known"],
        "occurred": record["occurred"],
        "kind": record["kind"],
        "stage": record["stage"],
        "title": record["title"],
        "impact": record["impact"],
        "industries": json.loads(record["industries"]),
        "areas": json.loads(record["areas"]),
        "sources": json.loads(record["sources"]),
        "status": record["status"],
    }
    if record["thread"] is not None:
        row["thread"] = record["thread"]
    if record["verified_on"] is not None or record["verified_by"] is not None:
        row["verified"] = {"on": record["verified_on"], "by": record["verified_by"]}
    if record["tech_product"] is not None:
        tech = {"product": record["tech_product"], "version": record["tech_version"]}
        if record["tech_markers"] is not None:
            tech["markers"] = json.loads(record["tech_markers"])
        row["tech"] = tech
    return row
