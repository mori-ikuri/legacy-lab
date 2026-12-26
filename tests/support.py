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
from typing import Callable, Dict, List, Optional, Union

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


# A small script for the sample timeline ------------------------------------


def _tool_row(year: int, row_id: str, day: str, version: str, status: str = "verified") -> dict:
    row = {
        "id": row_id,
        "known": day,
        "occurred": day,
        "kind": "tech",
        "stage": "effective",
        "title": f"Sample Framework {version} becomes generally available",
        "impact": f"Apps can target {version}",
        "industries": ["*"],
        "areas": ["platform"],
        "tech": {"product": "dotnet-framework", "version": version},
        "sources": [f"https://example.org/sample/{row_id}"],
        "status": status,
    }
    if status == "verified":
        row["verified"] = VERIFIED
    return row


def run_timeline() -> Dict[str, List[Line]]:
    """The sample timeline, with a few more versions of one tool."""
    files = sample()
    files["world/2010.jsonl"] = [_tool_row(2010, "world-2010-tool40", "2010-04-12", "4.0")]
    files["world/2012.jsonl"] = [
        _tool_row(2012, "world-2012-tool45", "2012-08-15", "4.5"),
        _tool_row(2012, "world-2012-tool46", "2012-09-10", "4.6", status="unverified"),
    ]
    return files


def company_event(event_id: str, known: str, title: str, people: List[str], **more) -> dict:
    event = {
        "id": event_id,
        "known": known,
        "occurred": known,
        "stage": "effective",
        "title": title,
        "impact": f"{title}ので、見直しが要る",
        "areas": ["sales"],
        "people": people,
    }
    event.update(more)
    return event


def script_files() -> dict:
    """The script as data: people, events, phases, and papers by path."""
    return copy.deepcopy(_SCRIPT)


_SCRIPT = {
    "people": [
        {"id": "kato", "name": "加藤", "title": "総務部 システム担当", "role": "developer"},
        {"id": "sato", "name": "佐藤さん", "title": "営業部 受注係", "role": "respondent", "areas": ["sales", "accounting"]},
        {"id": "suzuki", "name": "鈴木さん", "title": "製造部 工程係", "role": "respondent", "areas": ["production"]},
        {"id": "mori", "name": "森さん", "title": "総務部 給与係", "role": "respondent", "areas": ["payroll"], "from": "2012-09-01"},
        {"id": "ito", "name": "伊藤社長", "title": "社長", "role": "other"},
    ],
    "events": [
        company_event("co-2004-tool11", "2004-04-01", "受注の仕組みを1.1で作る", ["*"], areas=["platform"], tool={"product": "dotnet-framework", "version": "1.1", "basis": "world-2003-tool11"}),
        company_event("co-2011-tool40", "2011-04-01", "開発の道具を4.0に入れ替える", ["*"], areas=["platform"], tool={"product": "dotnet-framework", "version": "4.0", "basis": "world-2010-tool40"}),
        company_event("co-2011-report-tool", "2011-05-10", "帳票の道具を入れる", ["*"], areas=["platform"], tool={"product": "crystalreports", "version": "11", "basis": None}),
        company_event("co-2012-merger", "2012-07-01", "隣町の工場を買い取る話がまとまる", ["ito"], stage="decided", occurred="2013-04-01"),
        company_event("co-2012-tax-work", "2012-08-10", "見積書の税の扱いを相談される", ["kato", "sato"], world="jp-2012-tax-law", phase=1),
        company_event("co-2012-second-site", "2012-09-20", "第二倉庫を借りることになる", ["*"], stage="decided", occurred=None, thread="second-site", phase=2),
        company_event("co-2012-tool45", "2012-10-01", "開発の道具を4.5に入れ替える", ["kato"], areas=["platform"], tool={"product": "dotnet-framework", "version": "4.5", "basis": "world-2012-tool45"}),
    ],
    "phases": [
        {
            "number": 1,
            "work_date": "2012-08-10",
            "due": "2012-09-07",
            "title": "見積書",
            "purpose": "見積書を画面から出す",
            "includes": ["見積書の印刷"],
            "leaves": ["受注の画面"],
            "questions": 2,
            "ahead": ["2012-12"],
        },
        {
            "number": 2,
            "work_date": "2012-10-15",
            "due": "2012-11-30",
            "title": "倉庫",
            "purpose": "倉庫ごとに在庫を見る",
            "includes": ["倉庫の区分"],
            "leaves": ["見積書"],
        },
    ],
    "papers": {
        "world/company.md": "部品を作る会社。社長は買収を考えている。\n",
        "phases/01/notes.md": "佐藤さんは月の合計だと思っている。\n",
        "phases/01/work/依頼メモ.txt": "見積書を画面から出したい。2014年4月1日から税が変わるらしい。\n",
        "phases/01/work/samples/見積.csv": "0001,20120801,ねじ,100\n".encode("cp932"),
        "phases/01/answer/sato/about.md": "受注のことは分かる。税の計算は月の合計に1回だと思っている。\n",
        "phases/01/answer/sato/documents/得意先一覧.xls": b"\xd0\xcf\x11\xe0\x00\x01" + "山田商店".encode("utf-16-le"),
        "phases/01/answer/suzuki/about.md": "工程のことは分かる。\n",
        "phases/02/work/依頼メモ2.txt": "倉庫が二つになるので、分けて見たい。\n",
        "phases/02/answer/sato/about.md": "倉庫のことは少し分かる。\n",
        "phases/02/answer/suzuki/about.md": "倉庫のことは分かる。\n",
        "phases/02/answer/mori/about.md": "給与のことは分かる。\n",
    },
}


def write_script(run: Path, script: dict) -> None:
    """Write the script into a run folder."""
    base = Path(run) / "script"
    for name in ("people", "phases"):
        (base / f"{name}.json").write_bytes(json.dumps(script[name], ensure_ascii=False).encode("utf-8"))
    lines = [e if isinstance(e, str) else to_json(e) for e in script["events"]]
    (base / "events.jsonl").write_bytes("".join(line + "\n" for line in lines).encode("utf-8"))
    for name, content in script["papers"].items():
        path = base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)


def snapshot(folder: Path) -> Dict[str, Optional[bytes]]:
    """Every file (with its bytes) and folder (None) under a folder."""
    return {
        path.relative_to(folder).as_posix(): path.read_bytes() if path.is_file() else None
        for path in sorted(Path(folder).rglob("*"))
    }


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


class RunCase(TempDirTestCase):
    """Makes run folders that hold the sample script."""

    timeline: Callable[[], Dict[str, List[Line]]] = staticmethod(run_timeline)

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.data = write_timeline(cls.tmp / "data", cls.timeline())
        cls.count = 0
        cls.fresh = None  # an untouched run folder, made once and copied

    def new_run(self, change: Optional[Callable[[dict], object]] = None) -> Path:
        """A new run folder with the sample script, after change(script)."""
        type(self).count += 1
        run = self.tmp / f"run{self.count}"
        if self.fresh is None:
            type(self).fresh = self.tmp / "fresh"
            code, _, err = self.new(self.fresh)
            self.assertEqual(code, 0, err)
        shutil.copytree(self.fresh, run)
        script = script_files()
        if change is not None:
            change(script)
        write_script(run, script)
        return run

    def new(self, run: Path, **changes: str):
        options = {"country": "jp", "industry": "C", "language": "vbnet", "from": "2012", "to": "2017", "scale": "120人の部品メーカー"}
        options.update(changes)
        argv = [part for key, value in options.items() for part in (f"--{key}", value)]
        return run_cli("new", str(run), "--data", str(self.data), *argv)

    def ok(self, *argv) -> str:
        code, out, err = run_cli(*map(str, argv))
        self.assertEqual(code, 0, out + err)
        return out

    def stops(self, run: Path, *argv) -> str:
        """The command must stop and leave the run folder as it was."""
        before = snapshot(run)
        code, _, err = run_cli(*map(str, argv))
        self.assertEqual(code, 1, "the command did not stop")
        self.assertEqual(snapshot(run), before, "the run folder changed")
        return err

    def write(self, run: Path, name: str, text: str) -> None:
        path = run / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))

    def read(self, run: Path, name: str) -> str:
        return (run / name).read_bytes().decode("utf-8")
