"""The papers the Developer and the Respondent exchange.

Reads questions.md (`## Q1 -> sato`) and outbox.md (`## Q1`), and writes the
pieces that ask and reply add. The format is in docs/run-format.md.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Sequence, Tuple

_HEADING = re.compile(r"##(?!#)(.*)")
_QUESTION = re.compile(r"\s*([QD])([1-9][0-9]*)\s*->\s*(\S+)\s*")
_ANSWER = re.compile(r"\s*([QD])([1-9][0-9]*)\s*")
_HAND_OVER = re.compile(r"\s*hand over:(.*)", re.IGNORECASE)


@dataclass(frozen=True)
class Question:
    key: str  # Q1, D1
    to: str
    text: str
    end: int  # the line after the question and whatever is written under it


@dataclass(frozen=True)
class Answer:
    key: str
    text: str  # what the person says
    documents: Tuple[str, ...]  # names after "hand over:"


def is_counted(key: str) -> bool:
    """Only questions count. Asking to see a document does not."""
    return key.startswith("Q")


def _sections(text: str) -> List[Tuple[int, str, int]]:
    """(line of the heading, what follows ##, line after the section)."""
    lines = text.split("\n")
    starts = [(n, m.group(1)) for n, line in enumerate(lines) if (m := _HEADING.match(line))]
    ends = [n for n, _ in starts[1:]] + [len(lines)]
    return [(n, heading, end) for (n, heading), end in zip(starts, ends)]


def read_questions(text: str) -> Tuple[List[Question], List[str]]:
    """The questions in questions.md, in order, and what is wrong with it."""
    lines = text.split("\n")
    questions: List[Question] = []
    problems: List[str] = []
    count = {"Q": 0, "D": 0}
    for start, heading, end in _sections(text):
        match = _QUESTION.fullmatch(heading)
        if match is None:
            problems.append(
                f"line {start + 1}: expected '## Q1 -> <id>' or '## D1 -> <id>', "
                f"got {lines[start].strip()!r}"
            )
            continue
        kind, number, to = match.groups()
        key = kind + number
        count[kind] += 1
        if int(number) != count[kind]:
            problems.append(f"line {start + 1}: expected {kind}{count[kind]} next, got {key}")
            count[kind] = int(number)
        body = []
        for line in lines[start + 1 : end]:
            if line.startswith("### "):
                break  # the answer, added by reply
            body.append(line)
        said = "\n".join(body).strip()
        if not said:
            problems.append(f"{key}: nothing is written under the heading")
        questions.append(Question(key, to, said, end))
    return questions, problems


def read_answers(text: str) -> Tuple[List[Answer], List[str]]:
    """The answers in outbox.md, and what is wrong with it."""
    lines = text.split("\n")
    answers: List[Answer] = []
    problems: List[str] = []
    sections = _sections(text)
    before = lines[: sections[0][0]] if sections else lines
    if any(line.strip() for line in before):
        problems.append("something is written before the first '## Q1' or '## D1'")
    for start, heading, end in sections:
        match = _ANSWER.fullmatch(heading)
        if match is None:
            problems.append(
                f"line {start + 1}: expected '## Q1' or '## D1', got {lines[start].strip()!r}"
            )
            continue
        key = "".join(match.groups())
        if any(answer.key == key for answer in answers):
            problems.append(f"{key} is answered twice")
            continue
        said, documents, handing_over = [], [], False
        for line in lines[start + 1 : end]:
            hand_over = _HAND_OVER.fullmatch(line)
            if hand_over is not None:
                handing_over = True
                line = hand_over.group(1)
            if not handing_over:
                said.append(line)
            elif line.strip():
                documents.append(re.sub(r"^[-*] ", "", line.strip()))
        if handing_over and not documents:
            problems.append(f"{key}: no file is named after 'hand over:'")
        body = "\n".join(said).strip()
        if not body and not handing_over:
            problems.append(f"{key}: nothing is written under the heading")
        answers.append(Answer(key, body, tuple(documents)))
    return answers, problems


def _answer_block(key: str, text: str, documents: Sequence[str]) -> str:
    heading = "### A" + key[1:] if is_counted(key) else "### A" + key
    parts = [heading]
    if text:
        parts.append(text)
    parts.extend(documents)
    return "\n".join(parts)


def add_answers(
    questions_text: str, questions: Sequence[Question], answers: Dict[str, Tuple[str, List[str]]]
) -> str:
    """Put each answer right under its question. `answers` maps a key to what
    was said and the names of the papers handed over with it."""
    lines = questions_text.split("\n")
    for question in sorted(questions, key=lambda q: q.end, reverse=True):
        if question.key not in answers:
            continue
        said, papers = answers[question.key]
        above = lines[: question.end]
        while above and not above[-1].strip():
            above.pop()
        block = _answer_block(question.key, said, [f"(papers/{paper})" for paper in papers])
        lines = above + ["", *block.split("\n"), ""] + lines[question.end :]
    return "\n".join(lines)


def inbox_entry(question: Question) -> str:
    return f"## {question.key} -> {question.to}\n{question.text}\n"


def asked_entry(question: Question, answer: Answer) -> str:
    """What stays in the person's asked.md."""
    handed = [f"hand over: {name}" for name in answer.documents]
    return (
        f"## {question.key}\n{question.text}\n\n"
        + _answer_block(answer.key, answer.text, handed)
        + "\n"
    )


def count_decisions(text: str) -> int:
    return sum(1 for line in text.split("\n") if re.match(r"##\s*[0-9]+", line))
