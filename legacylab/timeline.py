"""Reading the timeline files, and the words a row may use.

The rules themselves are in docs/timeline-format.md (the Japanese version is
authoritative). Dates are read by legacylab.boundary.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "events"

WORLD = "world"

FIELDS = (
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
    "sources",
    "status",
    "verified",
    "tech",
)
REQUIRED_FIELDS = (
    "id",
    "known",
    "occurred",
    "kind",
    "stage",
    "title",
    "impact",
    "industries",
    "areas",
    "sources",
    "status",
)
KINDS = ("law", "standard", "tech", "society")
STAGES = ("decided", "confirmed", "changed", "effective", "cancelled")
AREAS = (
    "accounting",
    "sales",
    "billing",
    "purchasing",
    "inventory",
    "production",
    "logistics",
    "payroll",
    "hr",
    "platform",
)
STATUSES = ("unverified", "verified")
PRODUCTS = (
    "csharp",
    "vbnet",
    "dotnet-framework",
    "visualstudio",
    "windows",
    "sqlserver",
    "office",
    "crystalreports",
)
MARKER_LANGS = ("cs", "vb", "sln", "proj")

# Files that operating systems leave in folders; they are not timeline files.
IGNORED_NAMES = frozenset({"Thumbs.db", "desktop.ini"})

_TIMELINE_RE = re.compile(r"[a-z]{2}")
_FILE_RE = re.compile(r"([0-9]{4})\.jsonl")

# ISIC Rev.4: the two-digit divisions that belong to each section.
_ISIC_DIVISIONS = {
    "A": (1, 3),
    "B": (5, 9),
    "C": (10, 33),
    "D": (35, 35),
    "E": (36, 39),
    "F": (41, 43),
    "G": (45, 47),
    "H": (49, 53),
    "I": (55, 56),
    "J": (58, 63),
    "K": (64, 66),
    "L": (68, 68),
    "M": (69, 75),
    "N": (77, 82),
    "O": (84, 84),
    "P": (85, 85),
    "Q": (86, 88),
    "R": (90, 93),
    "S": (94, 96),
    "T": (97, 98),
    "U": (99, 99),
}
_ISIC_RE = re.compile(r"([A-U])(?:([0-9]{2})[0-9]{0,2})?")


def is_isic_code(code: object) -> bool:
    """An ISIC Rev.4 section letter, optionally followed by 2 to 4 digits (C, C10)."""
    if not isinstance(code, str):
        return False
    match = _ISIC_RE.fullmatch(code)
    if match is None:
        return False
    if match.group(2) is None:
        return True
    low, high = _ISIC_DIVISIONS[match.group(1)]
    return low <= int(match.group(2)) <= high


def is_country_code(name: object) -> bool:
    return isinstance(name, str) and _TIMELINE_RE.fullmatch(name) is not None


def is_timeline_name(name: str) -> bool:
    return name == WORLD or is_country_code(name)


def display_path(path: Path) -> str:
    """A path for messages: relative to the current folder when possible."""
    try:
        shown = os.path.relpath(path)
    except ValueError:  # another drive on Windows
        shown = str(path)
    return Path(shown).as_posix()


@dataclass(frozen=True)
class Violation:
    file: str
    line: Optional[int]  # None for a file that is not read line by line
    row_id: str
    message: str

    def __str__(self) -> str:
        if self.line is None:
            return f"{self.file}: {self.row_id}: {self.message}"
        return f"{self.file}:{self.line}: {self.row_id}: {self.message}"


@dataclass
class Row:
    """One parsed line of a timeline file, or of the company events."""

    file: str
    line: int
    timeline: str
    year: Optional[int]  # the year of the file; None for the company events
    data: dict

    @property
    def label(self) -> str:
        row_id = self.data.get("id")
        return row_id if isinstance(row_id, str) and row_id else "-"

    def violation(self, message: str) -> Violation:
        return Violation(self.file, self.line, self.label, message)


def read_timelines(
    data_dir: Path, timelines: Optional[Iterable[str]] = None
) -> Tuple[List[Row], List[Violation]]:
    """Read the timeline files under data_dir.

    Returns the rows that parsed as JSON objects, in timeline order (by
    timeline, then year, then line), and the problems found while reading.
    With `timelines`, only those timeline folders are read.
    """
    data_dir = Path(data_dir)
    rows: List[Row] = []
    problems: List[Violation] = []
    if not data_dir.is_dir():
        problems.append(Violation(display_path(data_dir), 0, "-", "timeline folder not found"))
        return rows, problems
    wanted = None if timelines is None else set(timelines)
    for entry in sorted(data_dir.iterdir(), key=lambda p: p.name):
        if _ignored(entry):
            continue
        if wanted is not None and entry.name not in wanted:
            continue
        if not (entry.is_dir() and is_timeline_name(entry.name)):
            problems.append(
                Violation(
                    display_path(entry),
                    0,
                    "-",
                    "not a timeline folder (expected a two-letter country code or 'world')",
                )
            )
            continue
        for path in sorted(entry.iterdir(), key=lambda p: p.name):
            if _ignored(path):
                continue
            match = _FILE_RE.fullmatch(path.name)
            if not (path.is_file() and match):
                problems.append(
                    Violation(
                        display_path(path), 0, "-", "not a timeline file (expected <year>.jsonl)"
                    )
                )
                continue
            read_jsonl(path, entry.name, int(match.group(1)), rows, problems)
    if wanted is not None:
        for name in sorted(wanted):
            if not (data_dir / name).is_dir():
                problems.append(
                    Violation(display_path(data_dir / name), 0, "-", "timeline folder not found")
                )
    return rows, problems


def _ignored(path: Path) -> bool:
    return path.name.startswith(".") or path.name in IGNORED_NAMES


def fingerprint(data_dir: Path, timelines: Iterable[str]) -> str:
    """The SHA-256 of the timeline files. Line endings do not change it, so
    it is the same on every system the repository is checked out on."""
    digest = hashlib.sha256()
    for name in sorted(timelines):
        for path in sorted((Path(data_dir) / name).glob("*.jsonl"), key=lambda p: p.name):
            content = path.read_bytes().replace(b"\r\n", b"\n")
            line = f"{hashlib.sha256(content).hexdigest()}  {name}/{path.name}\n"
            digest.update(line.encode("utf-8"))
    return digest.hexdigest()


def load_json(text: str) -> Tuple[object, List[str]]:
    """Parse JSON. Returns the value and the fields that appear twice in one
    object. Raises ValueError when the text is not JSON."""
    duplicates: List[str] = []

    def keep_pairs(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                duplicates.append(key)
            obj[key] = value
        return obj

    return json.loads(text, object_pairs_hook=keep_pairs), duplicates


def read_jsonl(
    path: Path,
    timeline: str,
    year: Optional[int],
    rows: List[Row],
    problems: List[Violation],
    shown: Optional[str] = None,
) -> None:
    """Read a file with one JSON object per line."""
    if shown is None:
        shown = display_path(path)
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        problems.append(Violation(shown, 1, "-", "file starts with a UTF-8 byte order mark"))
        raw = raw[3:]
    lines = raw.split(b"\n")
    if lines and lines[-1] == b"":
        lines.pop()  # the newline at the end of the file
    for number, line_bytes in enumerate(lines, start=1):
        if line_bytes.endswith(b"\r"):
            line_bytes = line_bytes[:-1]
        try:
            text = line_bytes.decode("utf-8")
        except UnicodeDecodeError:
            problems.append(Violation(shown, number, "-", "line is not valid UTF-8"))
            continue
        if not text.strip():
            problems.append(Violation(shown, number, "-", "empty line"))
            continue
        try:
            data, duplicates = load_json(text)
        except ValueError as error:
            problems.append(Violation(shown, number, "-", f"line is not valid JSON ({error})"))
            continue
        if not isinstance(data, dict):
            problems.append(Violation(shown, number, "-", "line is not a JSON object"))
            continue
        row = Row(shown, number, timeline, year, data)
        for key in duplicates:
            problems.append(row.violation(f"field appears twice: {key!r}"))
        rows.append(row)
