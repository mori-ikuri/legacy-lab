"""`python -m legacylab export`: write a worker's table for one work date.

The worker's SQLite is written fresh, row by row, with only what
legacylab.boundary lets through. The source database is never copied and
trimmed, because deleted text can stay inside an SQLite file.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Optional

from . import boundary
from .index import read_rows
from .timeline import is_isic_code
from .writing import Refused, create_database

WORKER_SCHEMA = """
CREATE TABLE meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE events (
    id TEXT PRIMARY KEY,
    thread TEXT,
    known TEXT NOT NULL,
    occurred TEXT,
    kind TEXT NOT NULL,
    stage TEXT NOT NULL,
    title TEXT NOT NULL,
    impact TEXT NOT NULL,
    industries TEXT NOT NULL,
    areas TEXT NOT NULL,
    tech_product TEXT,
    tech_version TEXT
);
CREATE TABLE plans (
    thread TEXT PRIMARY KEY,
    row_id TEXT NOT NULL REFERENCES events (id),
    stage TEXT NOT NULL,
    planned TEXT,
    state TEXT NOT NULL
);
"""

_PLAN_COLUMNS = ("thread", "row_id", "stage", "planned", "state")


def export(
    source: Path, work_date: str, output: Path, industry: Optional[str] = None
) -> boundary.Selection:
    """Write the worker's table for a work date. Returns what was selected.

    Refuses when output already exists.
    """
    try:
        day = boundary.parse_day(work_date)
    except ValueError as error:
        raise Refused(f"work date: {error}") from None
    if industry is not None and not is_isic_code(industry):
        raise Refused(f"industry must be an ISIC Rev.4 code such as C or C10, got {industry!r}")
    if Path(output).exists():
        raise Refused(f"output already exists, not overwriting: {output}")
    selection = boundary.select(read_rows(source), day, industry)

    def fill(conn: sqlite3.Connection) -> None:
        conn.executescript(WORKER_SCHEMA)
        conn.execute("INSERT INTO meta (key, value) VALUES ('work_date', ?)", (day.isoformat(),))
        columns = boundary.WORKER_COLUMNS
        conn.executemany(
            f"INSERT INTO events ({', '.join(columns)}) "
            f"VALUES ({', '.join('?' for _ in columns)})",
            [tuple(_cell(row[c]) for c in columns) for row in selection.rows],
        )
        conn.executemany(
            f"INSERT INTO plans ({', '.join(_PLAN_COLUMNS)}) VALUES (?, ?, ?, ?, ?)",
            [(p.thread, p.row_id, p.stage, p.planned, p.state) for p in selection.plans],
        )

    create_database(output, fill)
    return selection


def _cell(value: object) -> object:
    if isinstance(value, list):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return value
