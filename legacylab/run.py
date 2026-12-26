"""The run folder and the commands that move one system forward:
new, begin, ask, reply, fix, end and cancel.

Each command first works out everything it would write and checks it. Only
then does it write, all at once (legacylab.writing.Change). When a command
stops, the run folder is the same as before. Only cancel writes in
`work/src/`. The format is in docs/run-format.md.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import sqlite3
import tempfile
import unicodedata
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from . import boundary, guard, messages
from .export import write_company_tables, write_tools_table, write_worker_tables
from .index import build
from .script import (
    CONDITIONS,
    PAPERS,
    SOURCE,
    Phase,
    Script,
    check_conditions,
    check_script,
    phase_folder,
)
from .timeline import WORLD, fingerprint
from .writing import Change, Refused, create_database

REPOSITORY = Path(__file__).resolve().parent.parent
INSTRUCTIONS = REPOSITORY / "instructions"

STATE = "control/state.json"
LOG = "control/log.jsonl"
KEPT = "control/kept"
QUESTIONS = "work/notes/questions.md"
DECISIONS = "work/notes/decisions.md"
FIX_REQUEST = "work/notes/fix-request.md"
INBOX = "answer/inbox.md"
OUTBOX = "answer/outbox.md"

SECTIONS = ("control", "script", "work", "answer", "review", "preview", "output")

Lines = List[str]


# Shared -----------------------------------------------------------------


def _json(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _log_line(command: str, phase: Optional[int], **details: object) -> bytes:
    entry = {
        "at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "command": command,
        "phase": phase,
        **details,
    }
    return (json.dumps(entry, ensure_ascii=False) + "\n").encode("utf-8")


def _stop(what: str, reasons: Sequence[object]) -> Refused:
    return Refused(f"{what}\n" + "\n".join(f"  {reason}" for reason in reasons))


class _Run:
    """An existing run folder, its state, and its checked script."""

    def __init__(self, folder: Path) -> None:
        self.folder = Path(folder)
        try:
            self.state = json.loads((self.folder / STATE).read_text(encoding="utf-8"))
            number, status = self.state["phase"], self.state["status"]
        except FileNotFoundError:
            raise Refused(f"not a run folder (no {STATE}): {folder}") from None
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise Refused(f"cannot read {STATE}: {error!r}") from None
        self.number: int = number
        self.is_open: bool = status == "open"
        self._script: Optional[Script] = None

    @property
    def script(self) -> Script:
        if self._script is None:
            result = check_script(self.folder)
            if result.script is None:
                raise _stop("the script does not pass check-script:", result.violations)
            self._script = result.script
        return self._script

    @property
    def phase(self) -> Phase:
        """The open Phase."""
        if not self.is_open:
            raise Refused("no Phase is open; open one with begin")
        phases = [p for p in self.script.phases if p.number == self.number]
        if not phases or (phases[0].work_date.isoformat(), phases[0].due) != (
            self.state["work_date"],
            self.state["due"],
        ):
            raise Refused(
                f"the dates of Phase {self.number} in script/phases.json are not the ones it "
                f"was opened with ({self.state['work_date']} to {self.state['due']})"
            )
        return phases[0]

    def receiver(
        self, phase: Phase, person: Mapping, who: str, sender_id: Optional[str] = None
    ) -> guard.Receiver:
        script = self.script
        return guard.receiver(
            who=who,
            person_id=person["id"],
            work_date=phase.work_date,
            due=phase.due,
            ahead=phase.ahead,
            world=script.world,
            events=script.events,
            country=script.conditions["country"],
            industry=script.conditions["industry"],
            sender_id=sender_id,
        )

    def withheld(self, phase: Phase, answers: str = "") -> guard.Withheld:
        old = guard.OLD_ENCODINGS.get(self.script.conditions["country"])
        return guard.withheld(self.folder, phase.number, old, answers)

    def read_text(self, relative: str) -> str:
        """Read a paper written by one of the roles, with \\n line endings."""
        link = guard.linked_part(self.folder, relative)
        if link is not None:
            raise Refused(f"{link} is a link; only real files can be handed over")
        try:
            data = (self.folder / relative).read_bytes()
        except FileNotFoundError:
            raise Refused(f"file not found: {relative}") from None
        except OSError as error:
            raise Refused(f"cannot read {relative}: {error}") from None
        old = guard.OLD_ENCODINGS.get(self.script.conditions["country"])
        text = guard.read_text(data, old)
        if text is None:
            raise Refused(f"{relative} cannot be read as text; write it in UTF-8")
        return text.lstrip("\ufeff").replace("\r\n", "\n")

    def change(self) -> Change:
        return Change(self.folder, self.folder / "control")

    def save(self, change: Change, state: Mapping, log: bytes) -> None:
        """Add the new state and the record of the command, and write it all."""
        try:
            earlier = (self.folder / LOG).read_bytes()
        except FileNotFoundError:
            earlier = b""
        change.write(STATE, _json(state))
        change.write(LOG, earlier + log)
        change.commit()


def _pass_gate(
    what: str,
    checks: Sequence[Tuple[Sequence[guard.Item], guard.Receiver, guard.Withheld]],
    earlier: Sequence[object] = (),
) -> Lines:
    """Put everything through the gate, and stop if anything is caught.
    Returns the lines to show about files that could not be looked at."""
    problems: List[object] = list(earlier)
    unread: List[str] = []
    for items, to, not_handed_over in checks:
        found, not_read = guard.inspect(items, to, not_handed_over)
        problems.extend(found)
        unread.extend(not_read)
    if problems:
        raise _stop(f"{what}: stopped at the gate, nothing was handed over:", problems)
    return [f"not a text file, dates were not looked at: {name}" for name in unread]


# new --------------------------------------------------------------------


def new(
    folder: Path,
    data_dir: Path,
    country: str,
    industry: str,
    language: str,
    first_year: int,
    last_year: int,
    scale: str,
) -> Lines:
    """Create a run folder outside the repository."""
    folder = Path(folder)
    _refuse_inside_repository(folder)
    if os.path.lexists(folder):
        if not folder.is_dir():
            raise Refused(f"already exists and is not a folder: {folder}")
        if any(folder.iterdir()):
            raise Refused(f"the folder is not empty: {folder}")
    conditions = {
        "country": country,
        "industry": industry,
        "language": language,
        "from": first_year,
        "to": last_year,
        "scale": scale,
        "timeline": fingerprint(data_dir, [country, WORLD]),
    }
    found = check_conditions(conditions)
    if found:
        raise _stop("the conditions cannot be used:", found)

    with tempfile.TemporaryDirectory(prefix="legacylab-") as temporary:
        source = Path(temporary) / "source.sqlite"
        rows = build(data_dir, country, source)
        content = source.read_bytes()

    made = _make_missing(folder)
    try:
        change = Change(folder, folder)
        for section in SECTIONS:
            change.make_folder(section)
        for inside in ("control/kept", "script/world", "script/phases", "work/src"):
            change.make_folder(inside)
        change.write(CONDITIONS, _json(conditions))
        change.write(SOURCE, content)
        change.write(STATE, _json({"phase": 0, "status": "closed"}))
        change.write(LOG, _log_line("new", None))
        change.commit()
    except BaseException:
        for path in reversed(made):
            path.rmdir()
        raise
    return [f"new: created {folder} with {rows} timeline rows ({country} and world)"]


def _refuse_inside_repository(folder: Path) -> None:
    def spelled(path: Path) -> str:
        return os.path.normcase(str(path))

    place = Path(os.path.realpath(folder))
    inside = {spelled(p) for p in (place, *place.parents)}
    if spelled(Path(os.path.realpath(REPOSITORY))) in inside:
        raise Refused(f"the run folder must be outside the repository: {folder}")


def _make_missing(folder: Path) -> List[Path]:
    missing = []
    path = folder
    while not path.exists():
        missing.append(path)
        path = path.parent
    made: List[Path] = []
    try:
        for path in reversed(missing):
            path.mkdir()
            made.append(path)
    except OSError as error:
        for path in reversed(made):
            path.rmdir()
        raise Refused(f"cannot create {folder}: {error}") from None
    return made


# begin ------------------------------------------------------------------


def begin(folder: Path, number: int) -> Lines:
    """Open a Phase: hand over only what belongs to its time."""
    run = _Run(folder)
    if run.is_open:
        raise Refused(f"Phase {run.number} is still open; close it with end")
    if number != run.number + 1:
        raise Refused(f"the next Phase is {run.number + 1}, not {number}")
    script = run.script
    phase = next((p for p in script.phases if p.number == number), None)
    if phase is None:
        raise Refused(f"there is no Phase {number} in script/phases.json")
    _refuse_leftovers(run.folder)

    developer = script.developer_on(phase.work_date)
    respondents = script.respondents_on(phase.work_date)
    source = f"{PAPERS}/{phase.folder}"
    problems: List[object] = []

    papers, found = guard.collect(run.folder, f"{source}/work")
    problems.extend(found)
    if not papers and not found:
        raise Refused(f"there are no papers for Phase {number}: {source}/work")

    selection = boundary.select(script.world, phase.work_date, script.conditions["industry"])
    people_list = _bullets([_introduce(person) for person in respondents], "(nobody)")
    words = {
        "phase": str(number),
        "work_date": phase.work_date.isoformat(),
        "due": phase.due,
        "questions": str(phase.questions),
        "papers": _bullets(sorted(papers), "(none)"),
        "people": people_list,
    }

    # For the Developer.
    work = {f"work/papers/{name}": content for name, content in papers.items()}
    items = [
        guard.Item(f"{source}/work/{name}", name, content) for name, content in papers.items()
    ]
    table = _worker_table(script, phase, developer, selection, for_developer=True)
    start = _start_here("developer.md", words)
    items.append(guard.Item("work/timeline.sqlite", "timeline.sqlite", table, made_by_kit=True))
    items.append(guard.Item("work/START-HERE.md", "START-HERE.md", start, voice_of_kit=True))
    work["work/timeline.sqlite"] = table
    work["work/START-HERE.md"] = start
    work[QUESTIONS] = b""
    work[DECISIONS] = b""
    checks = [
        (
            items,
            run.receiver(phase, developer, "the developer"),
            run.withheld(phase, answers="all"),
        )
    ]

    # For the Respondent, one person at a time.
    kept_back = run.withheld(phase)
    start = _start_here("respondent.md", words)
    work["answer/START-HERE.md"] = start
    work[INBOX] = b""
    work[OUTBOX] = b""
    for person in respondents:
        person_id = person["id"]
        place = f"answer/people/{person_id}"
        files, found = guard.collect(run.folder, f"{source}/answer/{person_id}")
        problems.extend(found)
        for name in ("asked.md", "timeline.sqlite"):
            if name in files:
                problems.append(
                    guard.Problem(
                        f"{source}/answer/{person_id}/{name}", "has a name the kit writes itself"
                    )
                )
        table = _worker_table(
            script,
            phase,
            person,
            boundary.select(
                script.world, phase.work_date, script.conditions["industry"], person["areas"]
            ),
            for_developer=False,
        )
        items = [
            guard.Item(f"{source}/answer/{person_id}/{name}", name, content)
            for name, content in files.items()
        ]
        items.append(
            guard.Item(f"{place}/timeline.sqlite", "timeline.sqlite", table, made_by_kit=True)
        )
        items.append(guard.Item("answer/START-HERE.md", "START-HERE.md", start, voice_of_kit=True))
        checks.append((items, run.receiver(phase, person, person_id), kept_back))
        work.update({f"{place}/{name}": content for name, content in files.items()})
        work[f"{place}/timeline.sqlite"] = table

    notes = _pass_gate(f"begin {number}", checks, problems)

    change = run.change()
    for path, content in work.items():
        change.write(path, content)
    change.make_folder("work/src")
    state = {
        "phase": number,
        "status": "open",
        "work_date": phase.work_date.isoformat(),
        "due": phase.due,
        "fixed": False,
        "asked": [],
    }
    run.save(change, state, _log_line("begin", number, work_date=phase.work_date.isoformat()))

    lines = [f"left out (unverified): {row_id}" for row_id in selection.left_out]
    lines.extend(notes)
    lines.append(
        f"begin: Phase {number} is open (work date {phase.work_date.isoformat()}, due {phase.due}); "
        f"{len(papers)} papers for {developer['id']}, {len(respondents)} people to ask"
    )
    return lines


def _refuse_leftovers(folder: Path) -> None:
    left = []
    for section, expected in (("work", {"src"}), ("answer", set())):
        place = folder / section
        if place.is_dir():
            left.extend(f"{section}/{p.name}" for p in place.iterdir() if p.name not in expected)
    if left:
        raise _stop("these were not put here by the kit; move them away first:", sorted(left))


def _bullets(lines: Sequence[str], if_none: str) -> str:
    return "\n".join(f"- {line}" for line in lines or [if_none])


def _introduce(person: Mapping) -> str:
    return f"{person['id']}: {person['name']} ({person['title']})"


def _start_here(name: str, words: Mapping[str, str]) -> bytes:
    """Fill in the {{...}} of an instruction. Stops if any is left."""
    try:
        text = (INSTRUCTIONS / name).read_bytes().decode("utf-8").replace("\r\n", "\n")
    except (OSError, UnicodeDecodeError) as error:
        raise Refused(f"cannot read instructions/{name}: {error}") from None
    text = re.sub(r"\{\{([a-z_]+)\}\}", lambda m: words.get(m.group(1), m.group(0)), text)
    if "{{" in text:
        left = text[text.index("{{") :].split("\n")[0][:40]
        raise Refused(f"instructions/{name}: something is not filled in: {left}")
    return text.encode("utf-8")


def _worker_table(
    script: Script,
    phase: Phase,
    person: Mapping,
    selection: boundary.Selection,
    for_developer: bool,
) -> bytes:
    """The timeline.sqlite of one person, written fresh."""
    meta = {"work_date": phase.work_date.isoformat(), "due": phase.due}
    company = boundary.select_company(script.events, phase.work_date, person["id"])

    def fill(conn: sqlite3.Connection) -> None:
        write_worker_tables(conn, meta, selection)
        write_company_tables(conn, company)
        if for_developer:
            write_tools_table(conn, boundary.tools_on(script.events, phase.work_date))

    with tempfile.TemporaryDirectory(prefix="legacylab-") as temporary:
        path = Path(temporary) / "timeline.sqlite"
        create_database(path, fill)
        return path.read_bytes()


# ask and reply ----------------------------------------------------------


def _read_questions(run: _Run) -> Tuple[str, List[messages.Question]]:
    text = run.read_text(QUESTIONS)
    questions, problems = messages.read_questions(text)
    keys = {q.key for q in questions}
    problems.extend(
        f"{asked['key']} was already asked, but it is gone"
        for asked in run.state["asked"]
        if asked["key"] not in keys
    )
    if problems:
        raise _stop(f"{QUESTIONS} cannot be read:", problems)
    return text, questions


def ask(folder: Path) -> Lines:
    """Carry the Developer's new questions to the Respondent."""
    run = _Run(folder)
    phase = run.phase
    script = run.script
    _, questions = _read_questions(run)
    asked = {a["key"] for a in run.state["asked"]}
    fresh = [q for q in questions if q.key not in asked]
    if not fresh:
        raise Refused(f"there are no new questions in {QUESTIONS}")

    refusals = []
    for question in fresh:
        reason = _cannot_answer(script, phase, question.to)
        if reason:
            refusals.append(f"{question.key}: {reason}")
    counted = sum(1 for q in questions if messages.is_counted(q.key))
    if counted > phase.questions:
        already = sum(1 for key in asked if messages.is_counted(key))
        refusals.append(
            f"{counted} questions, but this Phase allows {phase.questions} "
            f"({already} already asked)"
        )
    if refusals:
        raise _stop("ask: no question was carried:", refusals)

    developer = script.developer_on(phase.work_date)
    not_handed_over = run.withheld(phase)
    checks = []
    for question in fresh:
        person = script.person(question.to)
        item = guard.Item(f"{QUESTIONS} ({question.key})", "", question.text.encode("utf-8"))
        to = run.receiver(phase, person, person["id"], sender_id=developer["id"])
        checks.append(([item], to, not_handed_over))
    _pass_gate("ask", checks)

    inbox = run.read_text(INBOX) if (run.folder / INBOX).exists() else ""
    entries = ([inbox.strip() + "\n"] if inbox.strip() else []) + [
        messages.inbox_entry(q) for q in fresh
    ]
    change = run.change()
    change.write(INBOX, "\n".join(entries).encode("utf-8"))
    carried = [{"key": q.key, "to": q.to, "answered": False} for q in fresh]
    keys = [q.key for q in fresh]
    state = {**run.state, "asked": run.state["asked"] + carried}
    run.save(change, state, _log_line("ask", phase.number, carried=keys))
    return [
        f"ask: carried {', '.join(keys)}; {phase.questions - counted} of "
        f"{phase.questions} questions left"
    ]


def _cannot_answer(script: Script, phase: Phase, person_id: str) -> str:
    person = script.person(person_id)
    if person is None:
        return f"there is nobody called {person_id!r}"
    if not boundary.is_with_company(person, phase.work_date):
        return f"{person_id} is not with the company on {phase.work_date.isoformat()}"
    if person["role"] != "respondent":
        return f"{person_id} cannot answer questions"
    return ""


def reply(folder: Path) -> Lines:
    """Carry the Respondent's answers and documents to the Developer."""
    run = _Run(folder)
    phase = run.phase
    script = run.script
    questions_text, questions = _read_questions(run)
    by_key = {q.key: q for q in questions}
    waiting = {a["key"]: a["to"] for a in run.state["asked"] if not a["answered"]}

    answers, problems = messages.read_answers(run.read_text(OUTBOX))
    for answer in answers:
        if answer.key not in waiting:
            problems.append(f"{answer.key} is not a question waiting for an answer")
    if problems:
        raise _stop(f"{OUTBOX} cannot be carried:", problems)
    if not answers:
        raise Refused(f"there are no answers in {OUTBOX}")

    items: List[guard.Item] = []
    refused: List[object] = []
    papers: Dict[str, bytes] = {}
    under: Dict[str, Tuple[str, List[str]]] = {}
    for answer in answers:
        items.append(guard.Item(f"{OUTBOX} ({answer.key})", "", answer.text.encode("utf-8")))
        under[answer.key] = (answer.text, [])
        if not answer.documents:
            continue
        documents, found = _documents(run, phase, waiting[answer.key])
        refused.extend(found)
        for written in answer.documents:
            name = _match(written, documents)
            if name is None:
                refused.append(
                    guard.Problem(
                        f"{OUTBOX} ({answer.key})",
                        f"{written!r} is not in the documents/ of {waiting[answer.key]}",
                    )
                )
                continue
            shown = f"answer/people/{waiting[answer.key]}/documents/{name}"
            target = f"handed/{name}"
            if _is_taken(run.folder, target, documents[name], papers):
                refused.append(
                    guard.Problem(shown, f"another paper is already at work/papers/{target}")
                )
                continue
            items.append(guard.Item(shown, name, documents[name]))
            papers[target] = documents[name]
            under[answer.key][1].append(target)

    developer = script.developer_on(phase.work_date)
    to = run.receiver(phase, developer, "the developer")
    not_handed_over = run.withheld(phase, answers="about")
    notes = _pass_gate("reply", [(items, to, not_handed_over)], refused)

    change = run.change()
    change.write(
        QUESTIONS, messages.add_answers(questions_text, questions, under).encode("utf-8")
    )
    for target, content in papers.items():
        change.write(f"work/papers/{target}", content)
    entries: Dict[str, List[str]] = {}
    for answer in answers:
        entry = messages.asked_entry(by_key[answer.key], answer)
        entries.setdefault(waiting[answer.key], []).append(entry)
    for person_id, new_entries in entries.items():
        path = f"answer/people/{person_id}/asked.md"
        before = [run.read_text(path)] if (run.folder / path).exists() else []
        change.write(path, "\n".join(before + new_entries).encode("utf-8"))
    still = [by_key[key] for key in waiting if key not in under]
    change.write(INBOX, "\n".join(messages.inbox_entry(q) for q in still).encode("utf-8"))
    change.write(OUTBOX, b"")
    asked = [{**a, "answered": a["answered"] or a["key"] in under} for a in run.state["asked"]]
    log = _log_line("reply", phase.number, carried=list(under), documents=len(papers))
    run.save(change, {**run.state, "asked": asked}, log)

    line = f"reply: carried {', '.join(under)} and {len(papers)} documents"
    if still:
        line += f"; still waiting for {', '.join(q.key for q in still)}"
    return notes + [line]


def _documents(
    run: _Run, phase: Phase, person_id: str
) -> Tuple[Dict[str, bytes], List[guard.Problem]]:
    """What a person can hand over: the files the script gave them."""
    given, problems = guard.collect(
        run.folder, f"{PAPERS}/{phase.folder}/answer/{person_id}/documents"
    )
    place = f"answer/people/{person_id}/documents"
    held, found = guard.collect(run.folder, place)
    problems.extend(found)
    for name, content in held.items():
        if given.get(name) != content:
            problems.append(
                guard.Problem(f"{place}/{name}", "is not a document the script gave this person")
            )
    return held, problems


def _match(written: str, documents: Mapping[str, bytes]) -> Optional[str]:
    """Find a document by the name written after `hand over:`."""

    def same(name: str) -> str:
        return unicodedata.normalize("NFC", name.replace("\\", "/"))

    return next((name for name in documents if same(name) == same(written)), None)


def _is_taken(
    folder: Path, target: str, content: bytes, papers: Mapping[str, bytes]
) -> bool:
    """True when a different paper already has this name."""
    if target in papers:
        return papers[target] != content
    path = folder / "work/papers" / target
    if not os.path.lexists(path):
        return False
    return not path.is_file() or path.read_bytes() != content


# fix --------------------------------------------------------------------


def fix(folder: Path) -> Lines:
    """Carry the Inspector's fix request to the Developer, once per Phase."""
    run = _Run(folder)
    phase = run.phase
    source = f"review/{phase.folder}/fix-request.md"
    if run.state["fixed"]:
        raise Refused(f"a fix request was already handed over in Phase {phase.number}")
    text = run.read_text(source)
    if not text.strip():
        raise Refused(f"{source} is empty")
    content = (run.folder / source).read_bytes()
    developer = run.script.developer_on(phase.work_date)
    _pass_gate(
        "fix",
        [
            (
                [guard.Item(source, "", content)],
                run.receiver(phase, developer, "the developer"),
                run.withheld(phase, answers="all"),
            )
        ],
    )
    change = run.change()
    change.write(FIX_REQUEST, content)
    run.save(change, {**run.state, "fixed": True}, _log_line("fix", phase.number))
    return [f"fix: handed over {source}"]


# end --------------------------------------------------------------------


def end(folder: Path) -> Lines:
    """Close the Phase. Only src/ stays with the Developer."""
    run = _Run(folder)
    phase = run.phase
    _, questions = _read_questions(run)
    answered = {a["key"] for a in run.state["asked"] if a["answered"]}
    waiting = [q.key for q in questions if q.key not in answered]
    if waiting:
        raise Refused(f"these questions have no answer yet: {', '.join(waiting)}")
    if run.read_text(OUTBOX).strip():
        raise Refused(f"{OUTBOX} holds something that was not carried")
    has_decisions = (run.folder / DECISIONS).exists()
    decisions = messages.count_decisions(run.read_text(DECISIONS)) if has_decisions else 0
    files, code_lines = _count_code(run.folder / "work/src")

    kept = f"{KEPT}/{phase_folder(phase.number)}"
    if os.path.lexists(run.folder / kept):
        raise Refused(f"already exists: {kept}")
    change = run.change()
    try:
        for path in sorted((run.folder / "work").iterdir()):
            if path.name != "src":
                change.move(f"work/{path.name}", f"{kept}/{path.name}")
        for path in sorted((run.folder / "answer").iterdir()):
            change.move(f"answer/{path.name}", f"{kept}/answer/{path.name}")
    except OSError as error:
        raise Refused(f"cannot read the run folder: {error}") from None
    change.copy_tree("work/src", f"{kept}/src")
    counts = {
        "files": files,
        "lines": code_lines,
        "questions": sum(1 for q in questions if messages.is_counted(q.key)),
        "documents": sum(1 for q in questions if not messages.is_counted(q.key)),
        "decisions": decisions,
    }
    state = {key: run.state[key] for key in ("phase", "work_date", "due")}
    run.save(change, {**state, "status": "closed"}, _log_line("end", phase.number, **counts))
    return [
        f"end: Phase {phase.number} is closed; src has {files} files and {code_lines} lines; "
        f"{counts['questions']} questions, {counts['documents']} requests for documents, "
        f"{decisions} decisions"
    ]


# cancel -----------------------------------------------------------------


def cancel(folder: Path) -> Lines:
    """Give up the open Phase, keep all of it, and put src/ back as it was.

    The script is not looked at: this is for when it has to be changed, and it
    may already have been.
    """
    run = _Run(folder)
    if not run.is_open:
        raise Refused("no Phase is open; there is nothing to cancel")
    name = phase_folder(run.number)
    before = f"{KEPT}/{phase_folder(run.number - 1)}/src" if run.number > 1 else None
    if before is not None and not (run.folder / before).is_dir():
        raise Refused(f"{before} is gone; src/ cannot be put back")

    change = run.change()
    review = f"review/{name}"
    try:
        kept = f"{KEPT}/{name}-cancelled-{_times_cancelled(run.folder, name) + 1}"
        for section in ("work", "answer"):
            for path in sorted((run.folder / section).iterdir()):
                change.move(f"{section}/{path.name}", f"{kept}/{section}/{path.name}")
    except OSError as error:
        raise Refused(f"cannot read the run folder: {error}") from None
    if os.path.lexists(run.folder / review):
        change.move(review, f"{kept}/review")
    if before is None:
        change.make_folder("work/src")
    else:
        change.copy_tree(before, "work/src")
    run.save(
        change,
        {"phase": run.number - 1, "status": "closed"},
        _log_line("cancel", run.number, kept=kept),
    )
    return [
        f"cancel: Phase {run.number} is cancelled and kept in {kept}; "
        f"src is as it was before; open it again with begin {run.number}"
    ]


def _times_cancelled(folder: Path, name: str) -> int:
    """The highest number among the kept folders of a Phase that was cancelled."""
    form = re.compile(re.escape(name) + "-cancelled-([0-9]+)")
    found = [form.fullmatch(path.name) for path in (folder / KEPT).iterdir()]
    return max((int(match.group(1)) for match in found if match), default=0)


def _count_code(source: Path) -> Tuple[int, int]:
    """Files in src/, and the lines of those that are text."""
    if not source.is_dir():
        raise Refused("work/src is gone")
    files = lines = 0
    try:
        for folder, _, names in os.walk(source):
            for name in names:
                files += 1
                content = (Path(folder) / name).read_bytes()
                if b"\x00" in content and not content.startswith((b"\xff\xfe", b"\xfe\xff")):
                    continue  # a built file or an image
                text = content.replace(b"\x00", b"")
                lines += text.count(b"\n") + (1 if text and not text.endswith(b"\n") else 0)
    except OSError as error:
        raise Refused(f"cannot read work/src: {error}") from None
    return files, lines
