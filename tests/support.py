"""Shared helpers for the tests: a small sample timeline and temp folders."""

from __future__ import annotations

import copy
import io
import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from typing import Dict, List, Union

from legacylab import cli

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "data" / "events"

VERIFIED = {"on": "2026-10-30", "by": "sample-verifier"}

# A small timeline that passes check. Lines are dicts (written as JSON) or
# raw strings (written as they are).
Line = Union[dict, str]

_SAMPLE: Dict[str, List[Line]] = {
    "jp/2012.jsonl": [
        {
            "id": "jp-2012-tax-law",
            "thread": "jp-tax",
            "known": "2012-08-10",
            "occurred": "2014-04-01",
            "kind": "law",
            "stage": "decided",
            "title": "見本の税率の引き上げが法律で決まる",
            "impact": "税率を施行日で切り替える改修が要る",
            "industries": ["*"],
            "areas": ["sales", "accounting"],
            "sources": ["https://example.org/sample/tax-law"],
            "status": "verified",
            "verified": VERIFIED,
        },
        {
            "id": "jp-2012-maker-rule",
            "known": "2012-09",
            "occurred": "2012-09",
            "kind": "standard",
            "stage": "effective",
            "title": "食品製造の見本の規格が決まる",
            "impact": "製品の表示を作る仕組みに項目が増える",
            "industries": ["C10"],
            "areas": ["production"],
            "sources": ["https://example.org/sample/maker-rule"],
            "status": "verified",
            "verified": VERIFIED,
        },
        {
            "id": "jp-2012-factory-rule",
            "known": "2012-10-01",
            "occurred": "2012-10-01",
            "kind": "law",
            "stage": "effective",
            "title": "製造業の見本の届出が始まる",
            "impact": "工場ごとの届出を出す仕組みが要る",
            "industries": ["C"],
            "areas": ["production"],
            "sources": ["https://example.org/sample/factory-rule"],
            "status": "verified",
            "verified": VERIFIED,
        },
        {
            "id": "jp-2012-chemical-rule",
            "known": "2012-11-01",
            "occurred": "2012-11-01",
            "kind": "law",
            "stage": "effective",
            "title": "化学品の見本の届出が始まる",
            "impact": "化学品の工場の届出を出す仕組みが要る",
            "industries": ["C20"],
            "areas": ["production"],
            "sources": ["https://example.org/sample/chemical-rule"],
            "status": "verified",
            "verified": VERIFIED,
        },
    ],
    "jp/2013.jsonl": [
        {
            "id": "jp-2013-tax-delay",
            "thread": "jp-tax",
            "known": "2013-10-01",
            "occurred": "2015-10-01",
            "kind": "law",
            "stage": "changed",
            "title": "見本の税率の引き上げが延期される",
            "impact": "切り替えの日を延ばす改修が要る",
            "industries": ["*"],
            "areas": ["sales", "accounting"],
            "sources": ["https://example.org/sample/tax-delay"],
            "status": "unverified",
        },
        {
            "id": "jp-2013-energy-rule",
            "known": "2013",
            "occurred": "2013",
            "kind": "standard",
            "stage": "effective",
            "title": "電力の見本の規格が決まる",
            "impact": "検針の記録の持ち方が変わる",
            "industries": ["D"],
            "areas": ["billing"],
            "sources": ["https://example.org/sample/energy-rule"],
            "status": "verified",
            "verified": VERIFIED,
        },
        {
            "id": "jp-2013-plan-law",
            "thread": "jp-plan",
            "known": "2013-02-01",
            "occurred": None,
            "kind": "law",
            "stage": "decided",
            "title": "見本の制度を始めることが決まる(日付は未定)",
            "impact": "新しい区分を持つ改修が要る",
            "industries": ["*"],
            "areas": ["payroll"],
            "sources": ["https://example.org/sample/plan-law"],
            "status": "verified",
            "verified": VERIFIED,
        },
        {
            "id": "jp-2013-plan-cancelled",
            "thread": "jp-plan",
            "known": "2013-06-01",
            "occurred": None,
            "kind": "law",
            "stage": "cancelled",
            "title": "見本の制度が取りやめになる",
            "impact": "用意した区分は使わなくなる",
            "industries": ["*"],
            "areas": ["payroll"],
            "sources": ["https://example.org/sample/plan-cancelled"],
            "status": "verified",
            "verified": VERIFIED,
        },
    ],
    "world/2003.jsonl": [
        {
            "id": "world-2003-tool11",
            "known": "2003-04-24",
            "occurred": "2003-04-24",
            "kind": "tech",
            "stage": "effective",
            "title": "Sample Framework 1.1 becomes generally available",
            "impact": "Apps can target 1.1",
            "industries": ["*"],
            "areas": ["platform"],
            "tech": {
                "product": "dotnet-framework",
                "version": "1.1",
                "markers": [{"lang": "cs", "name": "sample", "pattern": "\\bSample\\b"}],
            },
            "sources": ["https://example.org/sample/tool11"],
            "status": "verified",
            "verified": VERIFIED,
        },
        {
            "id": "world-2003-tool11-eos-plan",
            "thread": "world-tool11-eos",
            "known": "2003-04-24",
            "occurred": "2008-10-14",
            "kind": "tech",
            "stage": "decided",
            "title": "Sample Framework 1.1 support is set to end on 2008-10-14",
            "impact": "Apps on 1.1 need a move before the end of support",
            "industries": ["*"],
            "areas": ["platform"],
            "tech": {"product": "dotnet-framework", "version": "1.1"},
            "sources": ["https://example.org/sample/tool11-lifecycle"],
            "status": "verified",
            "verified": VERIFIED,
        },
    ],
    "world/2008.jsonl": [
        {
            "id": "world-2008-tool11-eos",
            "thread": "world-tool11-eos",
            "known": "2008-10-14",
            "occurred": "2008-10-14",
            "kind": "tech",
            "stage": "effective",
            "title": "Sample Framework 1.1 support ends",
            "impact": "No more fixes for 1.1",
            "industries": ["*"],
            "areas": ["platform"],
            "tech": {"product": "dotnet-framework", "version": "1.1"},
            "sources": ["https://example.org/sample/tool11-end"],
            "status": "verified",
            "verified": VERIFIED,
        },
    ],
}


def sample() -> Dict[str, List[Line]]:
    """A fresh copy of the sample timeline."""
    return copy.deepcopy(_SAMPLE)


def write_timeline(root: Path, files: Dict[str, List[Line]]) -> Path:
    """Write files under root/events and return that folder."""
    events = Path(root) / "events"
    for name, lines in files.items():
        path = events / name
        path.parent.mkdir(parents=True, exist_ok=True)
        text = "".join(
            (line if isinstance(line, str) else to_json(line)) + "\n" for line in lines
        )
        path.write_bytes(text.encode("utf-8"))
    return events


def to_json(row: dict) -> str:
    return json.dumps(row, ensure_ascii=False, separators=(",", ":"))


def run_cli(*argv: str):
    """Run the command line in-process. Returns (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    code = cli.main(list(argv), stdout=out, stderr=err)
    return code, out.getvalue(), err.getvalue()


def query(path: Path, sql: str, *params):
    with closing(sqlite3.connect(str(path))) as conn:
        return conn.execute(sql, params).fetchall()


class TempDirTestCase(unittest.TestCase):
    """Gives each test class a temp folder that is removed afterwards."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tmp = Path(tempfile.mkdtemp(prefix="legacylab-test-"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)
        super().tearDownClass()

    def new_dir(self, name: str) -> Path:
        path = self.tmp / name
        path.mkdir(parents=True)
        return path
