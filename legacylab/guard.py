"""The gate.

Everything that reaches the Developer or the Respondent passes `inspect`
first. begin, ask, reply and fix all use it. It looks for six things (see
docs/run-format.md, "The gate"):

1. files that do not come from a place decided for handing over (`collect`),
2. files with the same content as something that is not handed over,
3. rows that are not known yet,
4. company events the receiver does not know of,
5. dates later than the day of handing over,
6. words of today: names of AIs, and words from the kit's side.

Whether a date is later, or a row is known, is decided by legacylab.boundary.
"""

from __future__ import annotations

import datetime
import hashlib
import os
import re
import stat
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, Iterator, List, Mapping, Optional, Sequence, Tuple

from . import boundary
from .writing import Refused

# 6. Upper and lower case are the same. A word that starts or ends with an
# English letter counts only when no English letter or digit touches it there.
WORDS_OF_TODAY = (
    "Claude",
    "ChatGPT",
    "OpenAI",
    "Anthropic",
    "Codex",
    "Copilot",
    "Gemini",
    "LLM",
    "生成AI",
    "legacy-lab",
    "legacylab",
    "START-HERE",
    "脚本家",
    "点検役",
    "担当者のAI",
)

# The character encoding a country's files used before Unicode.
OLD_ENCODINGS = {"jp": "cp932", "us": "cp1252"}
# Those of them that write some characters in two bytes.
_DOUBLE_BYTE = frozenset({"cp932"})

# Countries that write a date as month, day, year.
MONTH_FIRST = frozenset({"us"})


@dataclass(frozen=True)
class Problem:
    file: str
    reason: str

    def __str__(self) -> str:
        return f"{self.file}: {self.reason}"


@dataclass(frozen=True)
class Item:
    """One thing about to be handed over."""

    shown: str  # the name in messages
    name: str  # the name it will have for the receiver
    data: bytes
    voice_of_kit: bool = False  # START-HERE.md: 5 and 6 are not applied
    made_by_kit: bool = False  # a table: known not to be text


@dataclass(frozen=True)
class Hidden:
    """An id or a title the receiver must not see, and why."""

    text: str
    why: str


@dataclass(frozen=True)
class Receiver:
    who: str
    due: datetime.date
    hidden: Tuple[Hidden, ...]
    seen: Tuple[str, ...]  # texts of rows the receiver may see
    visible: Tuple[boundary.Period, ...]  # planned dates that may be written
    ahead: Tuple[boundary.Period, ...]
    old_encoding: Optional[str]
    month_first: bool = False  # dates such as 9/12/2008 are read too


def receiver(
    who: str,
    person_id: str,
    work_date: datetime.date,
    due: str,
    ahead: Iterable[str],
    world: Sequence[Mapping],
    events: Sequence[Mapping],
    country: str,
    industry: str,
    sender_id: Optional[str] = None,
) -> Receiver:
    """Work out what a person may and may not see on a work date.

    With `sender_id` (a question from the Developer), planned dates the sender
    can see may be written too: the sender is not leaking anything by them.
    """
    hidden: List[Hidden] = []
    seen: List[str] = []

    def hide(row: Mapping, why: str) -> None:
        hidden.append(Hidden(row["id"], f"the id of {row['id']}, {why}"))
        hidden.append(Hidden(row["title"], f"the title of {row['id']}, {why}"))

    def show(row: Mapping) -> None:
        seen.extend((row["id"], row["title"], row["impact"]))

    def not_yet(row: Mapping) -> str:
        return f"which is not known until {row['known']} (work date {work_date.isoformat()})"

    for row in world:
        if boundary.is_known_by(row["known"], work_date):
            show(row)
        else:
            hide(row, not_yet(row))
    for event in events:
        if not boundary.is_known_by(event["known"], work_date):
            hide(event, not_yet(event))
        elif boundary.person_knows(event, person_id):
            show(event)
        else:
            hide(event, f"which {who} does not know of")

    dates = [row["occurred"] for row in boundary.select(world, work_date, industry).rows]
    for someone in {person_id, sender_id or person_id}:
        known = boundary.select_company(events, work_date, someone)
        dates.extend(row["occurred"] for row in known.rows)
    return Receiver(
        who=who,
        due=boundary.parse_day(due),
        hidden=tuple(hidden),
        seen=tuple(seen),
        visible=tuple({boundary.parse_period(d) for d in dates if d is not None}),
        ahead=tuple(boundary.parse_period(d) for d in ahead),
        old_encoding=OLD_ENCODINGS.get(country),
        month_first=country in MONTH_FIRST,
    )


# 1. Origin --------------------------------------------------------------


def is_link(path: Path) -> bool:
    """True for a symbolic link, and for a junction on Windows."""
    try:
        found = os.lstat(path)
    except OSError:
        return False
    if stat.S_ISLNK(found.st_mode):
        return True
    return getattr(found, "st_reparse_tag", 0) in (
        getattr(stat, "IO_REPARSE_TAG_SYMLINK", -1),
        getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", -1),
    )


def linked_part(run: Path, relative: str) -> Optional[str]:
    """The first part of a path inside the run folder that is a link."""
    path, shown = Path(run), []
    for part in relative.split("/"):
        path = path / part
        shown.append(part)
        if is_link(path):
            return "/".join(shown)
    return None


def links_under(run: Path, relative: str) -> List[str]:
    """Every link in a folder of the run folder, or the link that leads to it.
    What a link points at is not looked into."""
    link = linked_part(run, relative)
    if link is not None:
        return [link]
    links: List[str] = []

    def walk(folder: Path, shown: str) -> None:
        for entry in sorted(folder.iterdir(), key=lambda p: p.name):
            if is_link(entry):
                links.append(f"{shown}/{entry.name}")
            elif entry.is_dir():
                walk(entry, f"{shown}/{entry.name}")

    base = Path(run) / relative
    try:
        if base.is_dir():
            walk(base, relative)
    except OSError as error:
        raise Refused(f"cannot read {relative}: {error}") from None
    return links


def collect(run: Path, relative: str) -> Tuple[Dict[str, bytes], List[Problem]]:
    """Read every file under a folder that is handed over.

    Returns the contents by path relative to the folder, and the files that
    may not leave it: links lead out of the folder, and names that start with
    '.' are hidden from the people who look at it.
    """
    files: Dict[str, bytes] = {}
    problems: List[Problem] = []
    link = linked_part(run, relative)
    if link is not None:
        return files, [Problem(link, "is a link; only real files can be handed over")]

    def walk(folder: Path, prefix: str) -> None:
        for entry in sorted(folder.iterdir(), key=lambda p: p.name):
            inside = prefix + entry.name
            shown = f"{relative}/{inside}"
            if is_link(entry):
                problems.append(Problem(shown, "is a link; only real files can be handed over"))
            elif entry.name.startswith("."):
                problems.append(Problem(shown, "has a name that starts with '.'"))
            elif entry.is_dir():
                walk(entry, inside + "/")
            elif entry.is_file():
                files[inside] = entry.read_bytes()
            else:
                problems.append(Problem(shown, "is not a file"))

    base = Path(run) / relative
    try:
        if base.is_dir():
            walk(base, "")
    except OSError as error:
        raise Refused(f"cannot read {relative}: {error}") from None
    return files, problems


# 2. Same content --------------------------------------------------------


def _files_under(base: Path) -> Iterator[Path]:
    for folder, _, names in os.walk(base):
        for name in names:
            path = Path(folder) / name
            if path.is_file():
                yield path


@dataclass(frozen=True)
class Withheld:
    """The contents that must not be handed over, with the file names."""

    contents: Mapping[str, str]  # SHA-256 of the bytes
    texts: Mapping[str, str]  # SHA-256 of the text, for files that are text
    lines: Mapping[str, str]  # long lines of notes.md


# A line of notes.md this long (not counting spaces) is not there by chance.
LONG_LINE = 20
# In English, 20 letters are about four words, and a heading has as many.
_LONG_LINES = {"us": 40}


def long_line(country: str) -> int:
    """How long a line of notes.md has to be to count, in a country."""
    return _LONG_LINES.get(country, LONG_LINE)


def withheld(
    run: Path,
    phase: int,
    old_encoding: Optional[str],
    answers: str = "",
    long_line: int = LONG_LINE,
) -> Withheld:
    """Collect the contents that must not be handed over.

    Everything in script/ counts, except the papers (`work/` and `answer/`) of
    Phases already opened. `answers` adds the current Phase's `answer/`:
    - "all" when papers are handed to the Developer,
    - "about" when a document is handed over after being asked for. Documents
      are then what may be handed over, and the rest of `answer/` is not.
    `long_line` is how long a line of notes.md has to be to count on its own.
    Empty files say nothing, so they are not compared.
    """
    run = Path(run)
    base = run / "script"
    contents: Dict[str, str] = {}
    texts: Dict[str, str] = {}
    lines: Dict[str, str] = {}
    try:
        for path in _files_under(base):
            parts = path.relative_to(base).parts
            if len(parts) >= 4 and parts[0] == "phases" and parts[2] in ("work", "answer"):
                opened = re.fullmatch("[0-9]+", parts[1]) is not None and int(parts[1]) <= phase
                current = opened and int(parts[1]) == phase
                is_document = len(parts) >= 6 and parts[4] == "documents"
                if opened and not (
                    current
                    and parts[2] == "answer"
                    and (answers == "all" or (answers == "about" and not is_document))
                ):
                    continue
            content = path.read_bytes()
            if not content:
                continue
            name = path.relative_to(run).as_posix()
            contents.setdefault(_digest(content), name)
            text = read_text(content, old_encoding)
            if text is None:
                continue
            same = _text_digest(text)
            if same is not None:
                texts.setdefault(same, name)
            if len(parts) == 3 and parts[0] == "phases" and parts[2] == "notes.md":
                for line in _lines(text):
                    if len(_squeeze(line)) >= long_line:
                        lines.setdefault(line.strip(), name)
    except OSError as error:
        raise Refused(f"cannot read the script: {error}") from None
    return Withheld(contents, texts, lines)


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _lines(text: str) -> List[str]:
    """The lines of a text, without the spaces at their ends."""
    return [line.rstrip() for line in re.split("\r\n|\r|\n", text)]


def _text_digest(text: str) -> Optional[str]:
    """The same for texts that differ only in the kind of line ending and in
    spaces at the ends of lines. None when nothing is written in the text."""
    plain = "\n".join(_lines(text)).rstrip("\n")
    return _digest(plain.encode("utf-8", "surrogatepass")) if plain else None


def _find_withheld(
    item: Item, content: Optional[str], to: Receiver, not_handed_over: Withheld
) -> List[str]:
    if not item.data:
        return []
    same = not_handed_over.contents.get(_digest(item.data))
    if same is None and content is not None:
        digest = _text_digest(content)
        same = not_handed_over.texts.get(digest) if digest is not None else None
    if same is not None:
        return [f"has the same content as {same}, which is not handed over"]
    if item.voice_of_kit or item.made_by_kit:
        return []  # the kit writes only what the receiver may see
    folded = None if content is None else _fold(content)
    names = [
        name
        for line, name in not_handed_over.lines.items()
        if (folded is not None and _fold(line) in folded)
        or any(form in item.data for form in _byte_forms(line, to.old_encoding))
    ]
    return [
        f"holds a line of {name}, which is not handed over" for name in dict.fromkeys(names)
    ]


# Reading as text --------------------------------------------------------

_CONTROL = re.compile("[\x00-\x08\x0e-\x19\x1b-\x1f\x7f]")  # \x1a ends old DOS files


def read_text(data: bytes, old_encoding: Optional[str]) -> Optional[str]:
    """The text of a file, or None when it is not a text file."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        candidates = ["utf-16"]
    elif b"\x00" in data:
        # UTF-16 without a mark: in one byte order the zeros come second.
        second = data[1::2].count(0) >= data[0::2].count(0)
        candidates = ["utf-16-le" if second else "utf-16-be"]
    else:
        candidates = ["utf-8-sig"] + ([old_encoding] if old_encoding else [])
    for encoding in candidates:
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        if not _CONTROL.search(text):
            return text
    return None


# Characters that look the same but have two codes, depending on the system
# that wrote them: wave dash, minus, dash and parallel.
_TWINS = {"\u301c": "\uff5e", "\u2212": "\uff0d", "\u2014": "\u2015", "\u2016": "\u2225"}
_TO_OLD = str.maketrans(_TWINS)
_TO_NEW = str.maketrans({old: new for new, old in _TWINS.items()})

# Where files are in CP1252, a word processor writes curved quotation marks
# where a title has straight ones.
_CURVED = "cp1252"
_TO_STRAIGHT = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"'})


def _fold(text: str) -> str:
    """Write full-width and half-width characters the same way."""
    return unicodedata.normalize("NFKC", text.translate(_TO_OLD))


def _squeeze(text: str) -> str:
    """Take out every space and line break."""
    return "".join(text.split())


def _byte_forms(text: str, old_encoding: Optional[str]) -> List[bytes]:
    """How a text may look inside a file that cannot be read as text."""
    forms = []
    variants = [text, text.translate(_TO_OLD), text.translate(_TO_NEW)]
    if old_encoding == _CURVED:
        variants += [text.replace("'", "\u2019"), text.replace("\u2019", "'")]
    for variant in dict.fromkeys(variants):
        for encoding in ("utf-8", "utf-16-le", "utf-16-be", old_encoding):
            if encoding:
                try:
                    forms.append(variant.encode(encoding))
                except UnicodeEncodeError:
                    pass
    return list(dict.fromkeys(forms))


# 3 and 4. Rows the receiver must not see --------------------------------


def _appears(where, what, longer: Sequence) -> bool:
    """True when `what` is in `where` other than as a part of one of the
    `longer` texts, which the receiver may see. Works on str and bytes."""
    start = where.find(what)
    while start != -1:
        if not any(_is_part(where, start, what, text) for text in longer):
            return True
        start = where.find(what, start + 1)
    return False


def _is_part(where, start: int, what, text) -> bool:
    offset = text.find(what)
    while offset != -1:
        begin = start - offset
        if begin >= 0 and where[begin : begin + len(text)] == text:
            return True
        offset = text.find(what, offset + 1)
    return False


def _find_hidden(
    item: Item, content: Optional[str], texts: Sequence[str], to: Receiver
) -> List[str]:
    """Texts are compared without spaces and line breaks, so that a title
    broken over two lines is found too."""
    reasons = []

    def to_plain(text: str) -> str:
        text = _squeeze(_fold(text))
        return text.translate(_TO_STRAIGHT) if to.old_encoding == _CURVED else text

    plain = [to_plain(text) for text in texts]
    plain_content = "" if content is None else to_plain(content)
    seen_plain = [to_plain(text) for text in to.seen]
    for hidden in to.hidden:
        what = to_plain(hidden.text)
        longer = [text for text in seen_plain if what in text]
        found = any(_appears(text, what, longer) for text in plain)
        # The bytes are searched unless the text was read and settles it.
        if not found and what not in plain_content:
            for form in _byte_forms(hidden.text, to.old_encoding):
                if form not in item.data:
                    continue
                longer_forms = [
                    b
                    for text in to.seen
                    if hidden.text in text
                    for b in _byte_forms(text, to.old_encoding)
                ]
                if _appears(item.data, form, longer_forms):
                    found = True
                    break
        if found:
            reasons.append(f"holds {hidden.why}")
    return reasons


# 5. Dates ahead ---------------------------------------------------------

# Short forms such as H20.4 cannot be told from a size or a part number, so they
# are not looked at.
#
# Forms that are only digits may be a part number (3305-1), so they count as a
# date only in these years. The last year is not taken from the conditions of
# the run: today's date, written by mistake, must always stop.
_YEARS_IN_DIGITS = range(1900, 2050)
_DIGIT_FORMS = (
    # 2008-04-08, 2008/4/8, 2008.4.8
    re.compile(r"(?<![0-9])([0-9]{4})([-/.])([0-9]{1,2})\2([0-9]{1,2})(?![0-9])"),
    # 2008-04, 2008/4, when it is not the start of a full date
    re.compile(
        r"(?<![0-9])([0-9]{4})([-/])([0-9]{1,2})()(?![0-9])(?!\2[0-9]{1,2}(?![0-9]))"
    ),
    # 20080408
    re.compile(r"(?<![0-9])([0-9]{4})()([0-9]{2})([0-9]{2})(?![0-9])"),
)
# 2008年4月8日, 2008年4月, 2008年
_YEAR_FORM = re.compile(
    r"(?<![0-9])([0-9]{4})[ \t]*年(?:[ \t]*([0-9]{1,2})[ \t]*月(?:[ \t]*([0-9]{1,2})[ \t]*日)?)?"
)
_ERA_FORMS = (
    # 平成20年4月8日, 平成20年4月, 平成20年, and 平成元年 for the first year
    re.compile(
        r"(平成|令和)[ \t]*([0-9]{1,2}|元)[ \t]*年"
        r"(?:[ \t]*([0-9]{1,2})[ \t]*月(?:[ \t]*([0-9]{1,2})[ \t]*日)?)?"
    ),
    # H20.4.8
    re.compile(r"(?<![0-9A-Za-z])([HR])([0-9]{1,2})\.([0-9]{1,2})\.([0-9]{1,2})(?![0-9])"),
)
# The year before the first year of each era: Heisei 1 is 1989, Reiwa 1 is 2019.
_ERAS = {"平成": 1988, "H": 1988, "令和": 2018, "R": 2018}

# Forms read only for a country that writes the month first.
_GAP = r"(?:[ \t]*\r?\n[ \t]*|[ \t]+)"  # spaces, or the end of a line
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTH = (
    r"(?P<name>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?"
    r"|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?![a-z])\.?"
)
_DAY = r"(?P<day>[0-9]{1,2})(?:st|nd|rd|th)?"
_YEAR = r"(?P<year>[0-9]{4})(?![0-9])"
_SHORT_YEAR = r"(?P<year>[0-9]{2})(?![0-9])"
_DASH = rf"{_GAP}?[-\u2013]{_GAP}?"  # a word processor writes the long one
# 2012-2013, 2012 to 2013, when it is not a part of a longer number
_YEARS = (
    rf"(?<![0-9][-/.])(?P<first>[0-9]{{4}})(?:{_DASH}|{_GAP}to{_GAP})"
    rf"{_YEAR}(?![-/.][0-9])"
)
# Dates down to the day come first, so that a month or a year inside one of them
# is not counted again.
_MONTH_FIRST_FORMS = tuple(
    re.compile(form, re.IGNORECASE)
    for form in (
        # 9/12/2008, 09-12-2008, 09.12.2008
        rf"(?<![0-9])(?P<month>[0-9]{{1,2}})(?P<sep>[-/.])(?P<day>[0-9]{{1,2}})(?P=sep){_YEAR}",
        # 9/12/08. With - or . it may well be a part number (10-12-08).
        rf"(?<![0-9])(?<![0-9]/)(?P<month>[0-9]{{1,2}})/(?P<day>[0-9]{{1,2}})/{_SHORT_YEAR}(?!/[0-9])",
        # Sept. 12, 2008, SEP 12 2008, September 12th, 2008
        rf"(?<![a-z]){_MONTH}(?:{_GAP}|[-/])?{_DAY}(?:,?{_GAP}|[-/,]){_YEAR}",
        # 12 September 2008, 12-Sep-2008, when the 12 is not the end of a date
        rf"(?<![0-9])(?<![0-9]/)(?<![a-z][-/]){_DAY}(?:{_GAP}|[-/])?{_MONTH}(?:,?{_GAP}|[-/])?{_YEAR}",
        # 12-Sep-08
        rf"(?<![0-9]){_DAY}(?P<sep>[-/]){_MONTH}(?P=sep){_SHORT_YEAR}",
        # Sept. 12-14, 2008: the last day counts
        rf"(?<![a-z]){_MONTH}(?:{_GAP}|[-/])?[0-9]{{1,2}}(?:st|nd|rd|th)?{_DASH}{_DAY}"
        rf"(?:,?{_GAP}|,){_YEAR}",
        # 2012-2013, 2012 to 2013, FY2012-2013: the last year counts
        rf"(?<![0-9a-z])(?:(?:FY|CY)(?:{_GAP}|-)?)?{_YEARS}",
        # September 2008, September of 2008
        rf"(?<![a-z]){_MONTH}(?:,?{_GAP}|{_GAP}of{_GAP}|[-/,]){_YEAR}",
        # Sep-08, Sep '08. Sep 08 may well be a day, so it is not read.
        rf"(?<![a-z]){_MONTH}(?:-|{_GAP}?['\u2018\u2019])(?P<year>[0-9]{{2}})(?![0-9a-z]|[-/][0-9])",
        # 10/2012, when it is not the end of three numbers
        rf"(?<![0-9])(?<![0-9]/)(?P<month>[0-9]{{1,2}})/{_YEAR}",
        # in 2012, FY2012: four digits are a year only after a word that says so
        rf"(?<![0-9a-z])(?:(?:in|by|since|until|through|thru|during|before|after|end{_GAP}of"
        rf"|year|copyright){_GAP}|(?:early|late|mid)(?:{_GAP}|-)|(?:FY|CY)(?:{_GAP}|-)?){_YEAR}",
        # (c) 2012, \u00a9 2012
        rf"(?:(?<![0-9])\(c\)|\u00a9){_GAP}?{_YEAR}",
    )
)
# model year 2012, 2012 model year, MY 2012, and the same with two years. Car
# makers speak of the cars of later years all the time, so the year of a model
# is not a date.
_MODEL_YEAR = re.compile(
    rf"(?<![0-9a-z])(?:model(?:{_GAP}|-)years?|MY){_GAP}(?:{_YEARS}|[0-9]{{4}}(?![0-9]))"
    rf"|(?<![0-9])(?:[0-9]{{4}}(?:{_DASH}|{_GAP}to{_GAP}))?[0-9]{{4}}{_GAP}model(?:{_GAP}|-)years?(?![a-z])",
    re.IGNORECASE,
)


def _dates_month_first(
    text: str, taken: List[Tuple[int, int]]
) -> List[Tuple[str, boundary.Period]]:
    """The dates in a text of a country that writes the month first. Left out,
    as a part of another date: a month inside a day found here, and a year
    inside anything found here or before (`taken`, as places in the text).
    The year of a model is left out too."""
    found = []
    days: List[Tuple[int, int]] = []
    models = [match.span() for match in _MODEL_YEAR.finditer(text)]
    for form in _MONTH_FIRST_FORMS:
        for match in form.finditer(text):
            parts = match.groupdict()
            month = parts.get("month") or parts.get("name")
            if parts.get("day") is None and any(
                match.start() < end and start < match.end()
                for start, end in (days if month else taken + models)
            ):
                continue
            year = int(parts["year"])
            if len(parts["year"]) == 2:
                year += 2000 if year < 50 else 1900
            if year not in _YEARS_IN_DIGITS:
                continue
            if parts.get("first") and not _YEARS_IN_DIGITS[0] <= int(parts["first"]) < year:
                continue
            if parts.get("name"):
                month = _MONTHS.index(parts["name"][:3].lower()) + 1
            numbers = [f"{year:04d}"] + [f"{int(p):02d}" for p in (month, parts.get("day")) if p]
            try:
                period = boundary.parse_period("-".join(numbers))
            except ValueError:
                continue
            taken.append(match.span())
            if parts.get("day"):
                days.append(match.span())
            found.append((" ".join(match.group(0).split()), period))
    return found


def dates_in(text: str, month_first: bool = False) -> List[Tuple[str, boundary.Period]]:
    """The dates written in a text, as (what is written, the days it covers).
    Numbers that are not a real date are left out."""
    text = _fold(text)
    found = []
    taken = []

    def add(match, year: int, month: Optional[str], day: Optional[str]) -> None:
        parts = [f"{year:04d}"] + [f"{int(p):02d}" for p in (month, day) if p]
        try:
            found.append((match.group(0), boundary.parse_period("-".join(parts))))
            taken.append(match.span())
        except ValueError:
            pass

    for form in _DIGIT_FORMS:
        for match in form.finditer(text):
            if int(match.group(1)) in _YEARS_IN_DIGITS:
                add(match, int(match.group(1)), match.group(3), match.group(4))
    for match in _YEAR_FORM.finditer(text):
        add(match, int(match.group(1)), match.group(2), match.group(3))
    for form in _ERA_FORMS:
        for match in form.finditer(text):
            era, year, month, day = match.groups()
            add(match, _ERAS[era] + (1 if year == "元" else int(year)), month, day)
    if month_first:
        found.extend(_dates_month_first(text, taken))
    return found


def _find_dates_ahead(texts: Sequence[str], to: Receiver) -> List[str]:
    written = []
    for text in texts:
        for shown, period in dates_in(text, to.month_first):
            if not boundary.may_be_written(period, to.due, to.visible, to.ahead):
                written.append(shown)
    return [
        f"has the date {shown}, later than the day of handing over {to.due.isoformat()}"
        for shown in dict.fromkeys(written)
    ]


# 6. Words of today ------------------------------------------------------

_ALNUM = "0-9A-Za-z"


def _word_patterns(word: str, old_encoding: Optional[str]):
    """One pattern for text, and for bytes in each encoding the word in
    lowercase (a quick look, before the pattern) with its pattern."""
    head = re.match(f"[{_ALNUM}]", word) is not None
    tail = re.search(f"[{_ALNUM}]$", word) is not None
    text = re.compile(
        (f"(?<![{_ALNUM}])" if head else "")
        + re.escape(word)
        + (f"(?![{_ALNUM}])" if tail else ""),
        re.IGNORECASE,
    )
    one = f"[{_ALNUM}]".encode("ascii")
    # What must not come before and after, by encoding. In an old double-byte
    # encoding the second byte of a character can look like a letter.
    edges = {
        "utf-8": (b"(?<!" + one + b")", b"(?!" + one + b")"),
        "utf-16-le": (b"(?<!" + one + rb"\x00)", b"(?!" + one + rb"\x00)"),
        "utf-16-be": (rb"(?<!\x00" + one + b")", rb"(?!\x00" + one + b")"),
    }
    if old_encoding in _DOUBLE_BYTE:
        edges[old_encoding] = (
            b"(?:(?<!" + one + rb")|(?<=[\x81-\x9f\xe0-\xfc]" + one + b"))",
            b"(?!" + one + b")",
        )
    forms = []
    for encoding, (before, after) in edges.items():
        body = re.escape(word.encode(encoding))
        pattern = (before if head else b"") + body + (after if tail else b"")
        forms.append((word.encode(encoding).lower(), re.compile(pattern, re.IGNORECASE)))
    return text, forms


def _find_words(item: Item, texts: Sequence[str], to: Receiver) -> List[str]:
    folded = [_fold(text) for text in texts]
    lowered = item.data.lower()
    reasons = []
    for word in WORDS_OF_TODAY:
        in_text, in_bytes = _word_patterns(word, to.old_encoding)
        if any(in_text.search(text) for text in folded) or any(
            quick in lowered and form.search(item.data) for quick, form in in_bytes
        ):
            reasons.append(f"has the word {word!r}")
    return reasons


# The gate ---------------------------------------------------------------


def inspect(
    items: Sequence[Item], to: Receiver, not_handed_over: Withheld
) -> Tuple[List[Problem], List[str]]:
    """Look at everything about to be handed to one receiver.

    Returns what must stop it, and the names of the files whose dates could
    not be looked at because they are not text.
    """
    problems: List[Problem] = []
    unread: List[str] = []
    for item in items:
        content = read_text(item.data, to.old_encoding)
        reasons = _find_withheld(item, content, to, not_handed_over)
        texts = [item.name] if content is None else [item.name, content]
        if content is None and not item.made_by_kit:
            unread.append(item.shown)
        reasons.extend(_find_hidden(item, content, texts, to))
        if not item.voice_of_kit:
            reasons.extend(_find_dates_ahead(texts, to))
            reasons.extend(_find_words(item, texts, to))
        problems.extend(Problem(item.shown, reason) for reason in reasons)
    return problems, unread
