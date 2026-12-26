"""Command line: python -m legacylab <command>."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional, TextIO

from .check import check
from .export import export
from .index import build
from .timeline import DEFAULT_DATA_DIR, display_path
from .writing import Refused


def make_console_safe(stream: TextIO) -> None:
    """Never crash on text the console cannot show (such as Japanese titles
    on a console with a Western code page): print an escape instead."""
    reconfigure = getattr(stream, "reconfigure", None)
    if reconfigure is not None:
        try:
            reconfigure(errors="backslashreplace")
        except (ValueError, OSError):
            pass


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m legacylab",
        description="legacy-lab: build era-bounded legacy systems from a timeline.",
    )
    commands = parser.add_subparsers(dest="command", metavar="<command>", required=True)

    p = commands.add_parser("check", help="check that the timeline follows the format")
    p.add_argument(
        "--data",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help="timeline folder (default: data/events of this repository)",
    )

    p = commands.add_parser(
        "index",
        help="build the source SQLite from a country's timeline and the world timeline",
    )
    p.add_argument("--country", required=True, help="two-letter country code, such as jp")
    p.add_argument("--output", type=Path, required=True, help="new SQLite file to write")
    p.add_argument(
        "--data",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help="timeline folder (default: data/events of this repository)",
    )

    p = commands.add_parser(
        "export",
        help="write a worker's SQLite with only what was known on a work date",
    )
    p.add_argument("--source", type=Path, required=True, help="source SQLite written by index")
    p.add_argument("--work-date", required=True, help="work date, YYYY-MM-DD")
    p.add_argument("--output", type=Path, required=True, help="new SQLite file to write")
    p.add_argument(
        "--industry",
        help="the company's ISIC Rev.4 code, such as C or C10 (default: all industries)",
    )
    return parser


def main(
    argv: Optional[List[str]] = None,
    stdout: Optional[TextIO] = None,
    stderr: Optional[TextIO] = None,
) -> int:
    if stdout is None:
        stdout = sys.stdout
        make_console_safe(stdout)
    if stderr is None:
        stderr = sys.stderr
        make_console_safe(stderr)
    args = _parser().parse_args(argv)
    try:
        if args.command == "check":
            return _check(args, stdout)
        if args.command == "index":
            return _index(args, stdout)
        return _export(args, stdout)
    except Refused as error:
        print(f"error: {error}", file=stderr)
        return 1


def _check(args: argparse.Namespace, out: TextIO) -> int:
    result = check(args.data)
    for violation in result.violations:
        print(violation, file=out)
    where = display_path(args.data)
    if result.violations:
        print(f"check: {len(result.violations)} problem(s) in {where}", file=out)
        return 1
    print(f"check: {result.rows} rows in {where}, no problems", file=out)
    return 0


def _index(args: argparse.Namespace, out: TextIO) -> int:
    count = build(args.data, args.country, args.output)
    print(f"index: wrote {count} rows ({args.country} and world) to {args.output}", file=out)
    return 0


def _export(args: argparse.Namespace, out: TextIO) -> int:
    selection = export(args.source, args.work_date, args.output, args.industry)
    for row_id in selection.left_out:
        print(f"left out (unverified): {row_id}", file=out)
    for note in selection.plan_notes:
        if note.plan is None:
            instead = "no plan is written for this thread"
        else:
            instead = f"the plan reads {note.plan.row_id} instead"
        print(
            f"plan affected: thread {note.thread}: the latest known row "
            f"{note.unverified_row_id} is unverified; {instead}",
            file=out,
        )
    print(
        f"export: work date {selection.work_date.isoformat()}: wrote {len(selection.rows)} rows "
        f"and {len(selection.plans)} plans to {args.output}",
        file=out,
    )
    return 0
