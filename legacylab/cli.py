"""Command line: python -m legacylab <command>."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional, TextIO

from . import run
from .check import check
from .export import export
from .index import build
from .script import check_script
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

    def on_run(name: str, text: str) -> argparse.ArgumentParser:
        p = commands.add_parser(name, help=text)
        p.add_argument("run", type=Path, help="the run folder")
        return p

    p = on_run("new", "create a run folder for one system, outside this repository")
    p.add_argument("--country", required=True, help="two-letter country code, such as jp")
    p.add_argument("--industry", required=True, help="ISIC Rev.4 code, such as C or C10")
    p.add_argument("--language", required=True, help="language to build in, such as vbnet")
    p.add_argument("--from", dest="first", type=int, required=True, help="first year")
    p.add_argument("--to", dest="last", type=int, required=True, help="last year")
    p.add_argument("--scale", required=True, help="size, and a few words about the company")
    p.add_argument(
        "--data",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help="timeline folder (default: data/events of this repository)",
    )
    on_run("check-script", "check that the script follows the format")
    p = on_run("begin", "open a Phase and hand over what belongs to its time")
    p.add_argument("number", type=int, help="number of the Phase")
    on_run("ask", "carry the Developer's new questions to the Respondent")
    on_run("reply", "carry the Respondent's answers to the Developer")
    on_run("fix", "carry the Inspector's fix request to the Developer")
    on_run("end", "close the Phase, leaving only the code")
    on_run("cancel", "give up the open Phase, and put the code back as it was before")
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
        if args.command == "export":
            return _export(args, stdout)
        if args.command == "check-script":
            return _check_script(args, stdout)
        for line in _on_run(args):
            print(line, file=stdout)
        return 0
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


def _check_script(args: argparse.Namespace, out: TextIO) -> int:
    result = check_script(args.run)
    for violation in result.violations:
        print(violation, file=out)
    for tool in result.needs_look:
        print(f"needs a look: {tool}", file=out)
    for paper in result.not_yet:
        print(f"not there yet: {paper}", file=out)
    if result.violations:
        print(f"check-script: {len(result.violations)} problem(s)", file=out)
        return 1
    print("check-script: no problems", file=out)
    return 0


def _on_run(args: argparse.Namespace) -> List[str]:
    if args.command == "new":
        return run.new(
            args.run,
            args.data,
            country=args.country,
            industry=args.industry,
            language=args.language,
            first_year=args.first,
            last_year=args.last,
            scale=args.scale,
        )
    if args.command == "begin":
        return run.begin(args.run, args.number)
    commands = {
        "ask": run.ask,
        "reply": run.reply,
        "fix": run.fix,
        "end": run.end,
        "cancel": run.cancel,
    }
    return commands[args.command](args.run)
