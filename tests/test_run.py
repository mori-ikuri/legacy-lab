import json
import os
import shutil
import subprocess
import unittest
from unittest import mock

from legacylab.timeline import fingerprint

from .support import DATA, REPO, RunCase, query, script_files, snapshot, write_script

QUESTIONS = "work/notes/questions.md"


def files_of(run, *folders):
    return sorted(
        path
        for path, content in snapshot(run).items()
        if content is not None and path.split("/")[0] in folders
    )


class RoundTest(RunCase):
    def test_two_phases_from_new_to_the_second_begin(self):
        run = self.new_run()
        script = snapshot(run / "script")
        out = self.ok("check-script", run)
        self.assertIn("needs a look: crystalreports 11 (co-2011-report-tool)", out)

        out = self.ok("begin", run, 1)
        self.assertIn("Phase 1 is open (work date 2012-08-10, due 2012-09-07)", out)
        self.assertIn("answer/sato/documents/得意先一覧.xls", out)  # could not be read as text
        self.assertEqual(
            files_of(run, "work", "answer"),
            [
                "answer/START-HERE.md",
                "answer/inbox.md",
                "answer/outbox.md",
                "answer/people/sato/about.md",
                "answer/people/sato/documents/得意先一覧.xls",
                "answer/people/sato/timeline.sqlite",
                "answer/people/suzuki/about.md",
                "answer/people/suzuki/timeline.sqlite",
                "work/START-HERE.md",
                "work/notes/decisions.md",
                "work/notes/questions.md",
                "work/papers/samples/見積.csv",
                "work/papers/依頼メモ.txt",
                "work/timeline.sqlite",
            ],
        )
        start = self.read(run, "work/START-HERE.md")
        self.assertNotIn("{{", start)
        for words in ("Phase 1", "2012-08-10", "2012-09-07", "**2 questions**", "- 依頼メモ.txt\n", "- samples/見積.csv\n", "- sato: 佐藤さん (営業部 受注係)\n"):
            self.assertIn(words, start)
        self.assertNotIn("mori", start)  # not with the company yet
        self.assertNotIn("ito", start.split("You can ask these people:")[1].split("You have")[0])
        answer_start = self.read(run, "answer/START-HERE.md")
        self.assertNotIn("{{", answer_start)
        self.assertIn("- suzuki: 鈴木さん (製造部 工程係)\n", answer_start)

        self.write(run, "work/src/Main.vb", "' 見積書\r\nModule Main\r\nEnd Module")
        self.write(run, "work/notes/decisions.md", "## 1. 端数は切り捨て\n根拠: 紙\n\n## 2. 画面は1つ\n根拠: 紙\n")
        self.write(run, QUESTIONS, "## Q1 -> sato\n端数は明細ごとですか。\n\n## D1 -> sato\n得意先の一覧はありますか。\n")
        src = snapshot(run / "work/src")

        self.assertIn("carried Q1, D1; 1 of 2 questions left", self.ok("ask", run))
        self.assertEqual(
            self.read(run, "answer/inbox.md"),
            "## Q1 -> sato\n端数は明細ごとですか。\n\n## D1 -> sato\n得意先の一覧はありますか。\n",
        )
        self.write(run, "answer/outbox.md", "## Q1\n月の合計に1回よ。\n\n## D1\nはい、これ。\nhand over: 得意先一覧.xls\n")
        self.assertIn("carried Q1, D1 and 1 documents", self.ok("reply", run))
        self.assertEqual(
            self.read(run, QUESTIONS),
            "## Q1 -> sato\n端数は明細ごとですか。\n\n### A1\n月の合計に1回よ。\n\n"
            "## D1 -> sato\n得意先の一覧はありますか。\n\n### AD1\nはい、これ。\n(papers/handed/得意先一覧.xls)\n",
        )
        self.assertEqual(
            (run / "work/papers/handed/得意先一覧.xls").read_bytes(),
            script["phases/01/answer/sato/documents/得意先一覧.xls"],
        )
        asked = self.read(run, "answer/people/sato/asked.md")
        for words in ("端数は明細ごとですか。", "月の合計に1回よ。", "hand over: 得意先一覧.xls"):
            self.assertIn(words, asked)
        self.assertEqual(self.read(run, "answer/inbox.md") + self.read(run, "answer/outbox.md"), "")

        self.write(run, "review/01/fix-request.md", "取り込みの処理は、ほかの画面と同じ書き方にそろえること。\n")
        self.ok("fix", run)
        self.assertEqual(self.read(run, "work/notes/fix-request.md"), self.read(run, "review/01/fix-request.md"))
        self.assertIn("already handed over", self.stops(run, "fix", run))

        out = self.ok("end", run)
        self.assertIn("src has 1 files and 3 lines; 1 questions, 1 requests for documents, 2 decisions", out)
        self.assertEqual(files_of(run, "work", "answer"), ["work/src/Main.vb"])
        self.assertEqual(os.listdir(run / "answer"), [])
        kept = [p[len("control/kept/01/"):] for p in files_of(run, "control") if p.startswith("control/kept/")]
        self.assertEqual(
            kept,
            [
                "START-HERE.md",
                "answer/START-HERE.md",
                "answer/inbox.md",
                "answer/outbox.md",
                "answer/people/sato/about.md",
                "answer/people/sato/asked.md",
                "answer/people/sato/documents/得意先一覧.xls",
                "answer/people/sato/timeline.sqlite",
                "answer/people/suzuki/about.md",
                "answer/people/suzuki/timeline.sqlite",
                "notes/decisions.md",
                "notes/fix-request.md",
                "notes/questions.md",
                "papers/handed/得意先一覧.xls",
                "papers/samples/見積.csv",
                "papers/依頼メモ.txt",
                "src/Main.vb",
                "timeline.sqlite",
            ],
        )

        self.ok("begin", run, 2)
        self.assertEqual(
            files_of(run, "work"),
            [
                "work/START-HERE.md",
                "work/notes/decisions.md",
                "work/notes/questions.md",
                "work/papers/依頼メモ2.txt",
                "work/src/Main.vb",
                "work/timeline.sqlite",
            ],
        )
        everything = b"".join(c for p, c in snapshot(run).items() if c and p.startswith(("work/", "answer/")))
        for gone in ("端数は切り捨て", "端数は明細ごと", "月の合計に1回よ", "見積書を画面から"):
            self.assertNotIn(gone.encode("utf-8"), everything)
        self.assertIn("**5 questions**", self.read(run, "work/START-HERE.md"))
        self.assertTrue((run / "answer/people/mori/about.md").is_file())
        self.assertEqual(snapshot(run / "work/src"), src)
        self.assertEqual(snapshot(run / "script"), script)

        log = [json.loads(line) for line in self.read(run, "control/log.jsonl").splitlines()]
        self.assertEqual(
            [(e["command"], e["phase"]) for e in log],
            [("new", None), ("begin", 1), ("ask", 1), ("reply", 1), ("fix", 1), ("end", 1), ("begin", 2)],
        )
        counts = {k: log[5][k] for k in ("files", "lines", "questions", "documents", "decisions")}
        self.assertEqual(counts, {"files": 1, "lines": 3, "questions": 1, "documents": 1, "decisions": 2})


class NewTest(RunCase):
    def test_what_new_creates(self):
        run = self.tmp / "created" / "one"
        self.assertEqual(self.new(run)[0], 0)
        self.assertEqual(
            {p.name for p in run.iterdir()},
            {"control", "script", "work", "answer", "review", "preview", "output"},
        )
        conditions = json.loads(self.read(run, "control/conditions.json"))
        self.assertEqual(conditions["timeline"], fingerprint(self.data, ["jp", "world"]))
        self.assertEqual((conditions["from"], conditions["scale"]), (2012, "120人の部品メーカー"))
        self.assertEqual(len(query(run / "script/source.sqlite", "SELECT id FROM events")), 14)

    def test_an_empty_folder_is_used(self):
        run = self.new_dir("empty")
        self.assertEqual(self.new(run)[0], 0)
        self.assertTrue((run / "control/state.json").is_file())

    def test_not_inside_the_repository(self):
        for place in (REPO / "runs" / "one", REPO, self.tmp / ".." / REPO / "x"):
            with self.subTest(place):
                code, _, err = self.new(place)
                self.assertEqual(code, 1)
                self.assertIn("outside the repository", err)
        self.assertFalse((REPO / "runs").exists())

    def test_not_in_a_folder_with_something_in_it(self):
        run = self.new_dir("used")
        (run / "memo.txt").write_text("x", encoding="utf-8")
        before = snapshot(run)
        code, _, err = self.new(run)
        self.assertEqual((code, snapshot(run)), (1, before))
        self.assertIn("not empty", err)
        code, _, err = self.new(run / "memo.txt")
        self.assertEqual((code, snapshot(run)), (1, before))

    def test_bad_conditions_create_nothing(self):
        cases = [
            {"country": "Japan"},
            {"country": "us"},
            {"industry": "Z"},
            {"language": "cobol"},
            {"from": "2017", "to": "2012"},
            {"scale": " "},
        ]
        for number, change in enumerate(cases):
            with self.subTest(change):
                run = self.tmp / "nowhere" / f"bad{number}"
                self.assertEqual(self.new(run, **change)[0], 1)
                self.assertFalse(run.parent.exists())

    def test_the_fingerprint_does_not_depend_on_line_endings(self):
        copy = self.tmp / "crlf"
        shutil.copytree(self.data, copy)
        for path in copy.rglob("*.jsonl"):
            path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
        self.assertEqual(fingerprint(copy, ["jp", "world"]), fingerprint(self.data, ["world", "jp"]))
        self.assertNotEqual(fingerprint(copy, ["jp"]), fingerprint(copy, ["world"]))


class OrderTest(RunCase):
    def test_phases_open_in_order(self):
        run = self.new_run()
        self.assertIn("the next Phase is 1", self.stops(run, "begin", run, 2))
        for command in ("ask", "reply", "fix", "end", "cancel"):
            self.assertIn("no Phase is open", self.stops(run, command, run))
        self.ok("begin", run, 1)
        self.assertIn("still open", self.stops(run, "begin", run, 2))
        self.assertIn("still open", self.stops(run, "begin", run, 1))
        self.ok("end", run)
        self.assertIn("the next Phase is 2", self.stops(run, "begin", run, 1))
        self.ok("begin", run, 2)
        self.ok("end", run)
        self.assertIn("there is no Phase 3", self.stops(run, "begin", run, 3))

    def test_a_phase_without_papers_does_not_open(self):
        def change(script):
            script["papers"] = {k: v for k, v in script["papers"].items() if not k.startswith("phases/")}

        run = self.new_run(change)
        self.assertIn("not there yet: script/phases/01: no papers for Phase 1", self.ok("check-script", run))
        self.assertIn("script/phases/01/work: no papers", self.stops(run, "begin", run, 1))

    def test_a_broken_script_does_not_open(self):
        run = self.new_run(lambda s: s["events"][0].pop("impact"))
        err = self.stops(run, "begin", run, 1)
        self.assertIn("script/events.jsonl:1: co-2004-tool11: missing field 'impact'", err)

    def test_something_left_in_work_or_answer(self):
        run = self.new_run()
        self.write(run, "work/memo.txt", "x")
        self.write(run, "answer/memo.txt", "x")
        err = self.stops(run, "begin", run, 1)
        self.assertIn("work/memo.txt", err)
        self.assertIn("answer/memo.txt", err)

    def test_the_dates_of_an_open_phase_cannot_change(self):
        run = self.new_run()
        self.ok("begin", run, 1)
        text = self.read(run, "script/phases.json")
        self.write(run, "script/phases.json", text.replace("2012-09-07", "2012-09-30"))
        self.assertIn("not the ones it was opened with", self.stops(run, "end", run))

    def test_not_a_run_folder(self):
        folder = self.new_dir("not-a-run")
        self.assertIn("not a run folder", self.stops(folder, "begin", folder, 1))

    def test_an_instruction_with_something_unknown_in_it(self):
        run = self.new_run()
        instructions = self.new_dir("instructions")
        for name in ("developer.md", "respondent.md"):
            shutil.copy(REPO / "instructions" / name, instructions)
        with open(instructions / "respondent.md", "a", encoding="utf-8") as f:
            f.write("{{someone}}\n")
        with mock.patch("legacylab.run.INSTRUCTIONS", instructions):
            self.assertIn("{{someone}}", self.stops(run, "begin", run, 1))

    def test_a_failed_write_is_taken_back(self):
        run = self.new_run()
        self.ok("begin", run, 1)
        self.write(run, "work/src/a.vb", "x\n")
        rename = os.rename
        for fail_at in (1, 4, 9):
            calls = []

            def failing(source, target):
                calls.append(source)
                if len(calls) == fail_at:
                    raise PermissionError("in use")
                rename(source, target)

            with self.subTest(fail_at), mock.patch("legacylab.writing.os.rename", failing):
                self.assertIn("nothing was changed", self.stops(run, "end", run))
        self.ok("end", run)


class TableTest(RunCase):
    def tables(self, run, path):
        ids = [r[0] for r in query(run / path, "SELECT id FROM events ORDER BY rowid")]
        company = [r[0] for r in query(run / path, "SELECT id FROM company_events ORDER BY rowid")]
        return ids, company

    def test_what_each_person_gets(self):
        run = self.new_run()
        self.ok("begin", run, 1)
        ids, company = self.tables(run, "work/timeline.sqlite")
        self.assertEqual(ids, ["world-2003-tool11", "world-2003-tool11-eos-plan", "world-2008-tool11-eos", "world-2010-tool40", "jp-2012-tax-law"])
        self.assertEqual(company, ["co-2004-tool11", "co-2011-tool40", "co-2011-report-tool", "co-2012-tax-work"])
        self.assertEqual(
            query(run / "work/timeline.sqlite", "SELECT key, value FROM meta ORDER BY key"),
            [("due", "2012-09-07"), ("work_date", "2012-08-10")],
        )
        columns = [r[1] for r in query(run / "work/timeline.sqlite", "PRAGMA table_info(company_events)")]
        self.assertEqual(columns, ["id", "thread", "known", "occurred", "stage", "title", "impact", "areas"])

        ids, company = self.tables(run, "answer/people/sato/timeline.sqlite")
        self.assertEqual((ids, "co-2012-tax-work" in company), (["jp-2012-tax-law"], True))
        ids, company = self.tables(run, "answer/people/suzuki/timeline.sqlite")
        self.assertEqual((ids, "co-2012-tax-work" in company), ([], False))
        tables = {r[0] for r in query(run / "answer/people/suzuki/timeline.sqlite", "SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertEqual(tables, {"meta", "events", "plans", "company_events", "company_plans"})

    def test_what_the_developer_does_not_know_is_not_even_in_the_bytes(self):
        run = self.new_run()
        self.ok("begin", run, 1)
        raw = (run / "work/timeline.sqlite").read_bytes()
        for text in ("co-2012-merger", "隣町の工場を買い取る", "co-2012-second-site", "第二倉庫", "world-2003-tool11\"", "basis"):
            self.assertNotIn(text.encode("utf-8"), raw)

    def test_tools_are_the_versions_in_use_on_the_work_date(self):
        run = self.new_run()
        self.ok("begin", run, 1)
        select = "SELECT product, version, since FROM tools"
        self.assertEqual(query(run / "work/timeline.sqlite", select), [("dotnet-framework", "4.0", "2011-04-01")])
        self.ok("end", run)
        self.ok("begin", run, 2)
        self.assertEqual(query(run / "work/timeline.sqlite", select), [("dotnet-framework", "4.5", "2012-10-01")])
        rows = query(run / "work/timeline.sqlite", "SELECT thread, row_id, state FROM company_plans")
        self.assertEqual(rows, [("second-site", "co-2012-second-site", "undecided")])


class AskTest(RunCase):
    def opened(self, questions):
        run = self.new_run()
        self.ok("begin", run, 1)
        self.write(run, QUESTIONS, questions)
        return run

    def test_no_more_than_the_set_number(self):
        run = self.opened("## Q1 -> sato\nあ\n\n## Q2 -> suzuki\nい\n\n## Q3 -> sato\nう\n")
        self.assertIn("3 questions, but this Phase allows 2 (0 already asked)", self.stops(run, "ask", run))
        self.write(run, QUESTIONS, "## Q1 -> sato\nあ\n\n## Q2 -> suzuki\nい\n")
        self.ok("ask", run)
        self.write(run, QUESTIONS, "## Q1 -> sato\nあ\n\n## Q2 -> suzuki\nい\n\n## Q3 -> sato\nう\n")
        self.assertIn("(2 already asked)", self.stops(run, "ask", run))

    def test_asking_for_a_document_does_not_count(self):
        many = "".join(f"## D{n} -> sato\nあ\n\n" for n in range(1, 7))
        run = self.opened("## Q1 -> sato\nあ\n\n## Q2 -> sato\nい\n\n" + many)
        self.assertIn("0 of 2 questions left", self.ok("ask", run))

    def test_people_who_cannot_be_asked(self):
        cases = {
            "tanaka": "there is nobody called 'tanaka'",
            "mori": "mori is not with the company on 2012-08-10",
            "ito": "ito cannot answer questions",
            "kato": "kato cannot answer questions",
        }
        for person, reason in cases.items():
            with self.subTest(person):
                run = self.opened(f"## Q1 -> sato\nあ\n\n## Q2 -> {person}\nい\n")
                self.assertIn(f"Q2: {reason}", self.stops(run, "ask", run))

    def test_questions_that_cannot_be_read(self):
        cases = {
            "## Q1 sato\nあ\n": "line 1: expected '## Q1 -> <id>'",
            "## Q2 -> sato\nあ\n": "expected Q1 next, got Q2",
            "## Q1 -> sato\n\n": "Q1: nothing is written",
            "": "no new questions",
        }
        for text, reason in cases.items():
            with self.subTest(text):
                self.assertIn(reason, self.stops_on_ask(text))

    def stops_on_ask(self, text):
        run = self.opened(text)
        return self.stops(run, "ask", run)

    def test_a_question_that_was_asked_must_stay(self):
        run = self.opened("## Q1 -> sato\nあ\n")
        self.ok("ask", run)
        self.write(run, QUESTIONS, "")
        self.assertIn("Q1 was already asked, but it is gone", self.stops(run, "end", run))

    def test_a_question_passes_the_gate(self):
        run = self.opened("## Q1 -> suzuki\n見積書の税の扱いを相談される件は知っていますか。\n")
        self.assertIn("which suzuki does not know of", self.stops(run, "ask", run))
        run = self.opened("## Q1 -> suzuki\n2012年11月に何かありますか。\n")
        self.assertIn("has the date 2012年11月", self.stops(run, "ask", run))
        # The Developer can see this planned date, so asking about it is fine.
        self.ok("ask", self.opened("## Q1 -> suzuki\n2014年4月から税が変わりますか。\n"))


class ReplyTest(RunCase):
    def waiting(self, questions="## Q1 -> sato\nあ\n\n## D1 -> sato\nい\n", change=None):
        run = self.new_run(change)
        self.ok("begin", run, 1)
        self.write(run, QUESTIONS, questions)
        self.ok("ask", run)
        return run

    def test_answers_can_come_one_at_a_time(self):
        run = self.waiting()
        self.write(run, "answer/outbox.md", "## D1\nはい。\n")
        self.assertIn("still waiting for Q1", self.ok("reply", run))
        self.assertEqual(self.read(run, "answer/inbox.md"), "## Q1 -> sato\nあ\n")
        self.assertIn("no answer yet: Q1", self.stops(run, "end", run))
        self.write(run, "answer/outbox.md", "## Q1\nそう。\n")
        self.ok("reply", run)
        self.assertEqual(self.read(run, QUESTIONS), "## Q1 -> sato\nあ\n\n### A1\nそう。\n\n## D1 -> sato\nい\n\n### AD1\nはい。\n")
        self.assertEqual(self.read(run, "answer/people/sato/asked.md"), "## D1\nい\n\n### AD1\nはい。\n\n## Q1\nあ\n\n### A1\nそう。\n")
        self.ok("end", run)

    def test_answers_from_the_future_do_not_arrive(self):
        cases = {
            "2012年10月から変わるわよ。": "has the date 2012年10月",
            "もうすぐ第二倉庫を借りることになるのよ。": "the title of co-2012-second-site, which is not known until 2012-09-20",
            "製造業の見本の届出が始まるのよ。": "the title of jp-2012-factory-rule",
            "隣町の工場を買い取る話がまとまるの。": "which the developer does not know of",
            "AIのClaudeに聞いて。": "has the word 'Claude'",
        }
        for text, reason in cases.items():
            with self.subTest(text):
                run = self.waiting()
                self.write(run, "answer/outbox.md", f"## Q1\n{text}\n")
                self.assertIn(reason, self.stops(run, "reply", run))

    def test_only_documents_the_person_has(self):
        run = self.waiting()
        for name in ("ない.xls", "../about.md", "about.md", "../../suzuki/about.md"):
            with self.subTest(name):
                self.write(run, "answer/outbox.md", f"## D1\nはい。\nhand over: {name}\n")
                self.assertIn("is not in the documents/ of sato", self.stops(run, "reply", run))
        self.write(run, "answer/people/sato/documents/作った.txt", "作った\n")
        self.write(run, "answer/outbox.md", "## D1\nはい。\nhand over: 作った.txt\n")
        self.assertIn("is not a document the script gave", self.stops(run, "reply", run))

    def test_documents_pass_the_gate_too(self):
        def change(script):
            place = "phases/01/answer/sato/documents/"
            script["papers"][place + "予定.csv"] = "20130401,移転\n"
            script["papers"][place + "控え.md"] = script["papers"]["phases/01/answer/suzuki/about.md"]

        # A date ahead stops begin already, because the person gets the file.
        run = self.new_run(change)
        self.assertIn("予定.csv: has the date 20130401", self.stops(run, "begin", run, 1))

        def change2(script):
            change(script)
            del script["papers"]["phases/01/answer/sato/documents/予定.csv"]

        run = self.waiting(change=change2)
        self.write(run, "answer/outbox.md", "## D1\nはい。\nhand over: 控え.md\n")
        self.assertIn("has the same content as script/phases/01/answer/suzuki/about.md", self.stops(run, "reply", run))

    def test_several_documents(self):
        def change(script):
            for name in ("a.txt", "古い/b.txt"):
                script["papers"]["phases/01/answer/sato/documents/" + name] = f"中身 {name}\n"

        run = self.waiting(change=change)
        self.write(run, "answer/outbox.md", "## Q1\nこれ見て。\nhand over: a.txt\n\n## D1\nhand over:\n- a.txt\n- 古い/b.txt\n")
        self.assertIn("and 2 documents", self.ok("reply", run))
        self.assertEqual(files_of(run, "work")[3:5], ["work/papers/handed/a.txt", "work/papers/handed/古い/b.txt"])

    def test_another_paper_with_the_same_name_is_not_replaced(self):
        def change(script):
            script["papers"]["phases/01/answer/suzuki/documents/得意先一覧.xls"] = "別の一覧\n"

        run = self.waiting("## D1 -> sato\nあ\n\n## D2 -> suzuki\nい\n", change)
        self.write(run, "answer/outbox.md", "## D1\nhand over: 得意先一覧.xls\n\n## D2\nhand over: 得意先一覧.xls\n")
        self.assertIn("another paper is already at", self.stops(run, "reply", run))

    def test_an_outbox_that_cannot_be_read(self):
        cases = {
            "": "no answers",
            "## Q2\nあ\n": "Q2 is not a question waiting",
            "## Q1\n\n": "nothing is written",
            "## Q1\nあ\n## Q1\nい\n": "answered twice",
            "はい\n## Q1\nあ\n": "before the first",
            "## D1\nはい\nhand over:\n": "no file is named",
            "## 答え\nあ\n": "expected '## Q1'",
        }
        run = self.waiting()
        for text, reason in cases.items():
            with self.subTest(text):
                self.write(run, "answer/outbox.md", text)
                self.assertIn(reason, self.stops(run, "reply", run))


class FixAndEndTest(RunCase):
    def test_a_fix_request_passes_the_gate(self):
        run = self.new_run()
        self.ok("begin", run, 1)
        self.assertIn("file not found: review/01/fix-request.md", self.stops(run, "fix", run))
        for text, reason in {
            "2013年の規則に合わせること。\n": "has the date 2013年",
            "点検役より。\n": "has the word '点検役'",
            "佐藤さんは月の合計だと思っている。\n": "has the same content as script/phases/01/notes.md",
            "\n": "is empty",
        }.items():
            with self.subTest(text):
                self.write(run, "review/01/fix-request.md", text)
                self.assertIn(reason, self.stops(run, "fix", run))

    def test_end_stops_on_a_question_that_was_not_carried(self):
        run = self.new_run()
        self.ok("begin", run, 1)
        self.write(run, QUESTIONS, "## Q1 -> sato\nあ\n")
        self.assertIn("no answer yet: Q1", self.stops(run, "end", run))
        self.ok("ask", run)
        self.assertIn("no answer yet: Q1", self.stops(run, "end", run))


class LinkTest(RunCase):
    """A link in src/ stops end. cancel works, and leaves its target alone."""

    def check(self, make_link):
        run, outside = self.new_run(), self.new_dir(f"outside{self.count}")
        self.write(outside, "sub/a.vb", "x\n")
        self.ok("begin", run, 1)
        self.write(run, "work/src/Main.vb", "x\n")
        (run / "work/src/deep").mkdir()
        links = [run / "work/src/deep/one", run / "work/src/two"]
        for link in links:
            make_link(link, outside / "sub")
        try:
            before, target = snapshot(run), snapshot(outside)
            err = self.stops(run, "end", run)
            self.assertEqual(
                err.splitlines(),
                [
                    "error: these are links; only real files can be kept as the code:",
                    "  work/src/deep/one",
                    "  work/src/two",
                ],
            )
            self.ok("cancel", run)
            kept = run / "control/kept/01-cancelled-1/work/src"
            links = [kept / "deep/one", kept / "two"]
            self.assertTrue(all(link.exists() for link in links))
            self.assertEqual(snapshot(outside), target)
            self.assertEqual((kept / "Main.vb").read_bytes(), before["work/src/Main.vb"])
            self.assertEqual(snapshot(run / "work"), {"src": None})
        finally:
            for link in links:
                if os.path.lexists(link):
                    os.unlink(link) if os.path.islink(link) else os.rmdir(link)
        self.assertEqual(snapshot(outside), target)

    @unittest.skipUnless(os.name == "nt", "junctions are for Windows")
    def test_junctions(self):
        def junction(link, target):
            subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)

        self.check(junction)

    def test_symbolic_links(self):
        try:
            os.symlink(self.tmp, self.tmp / "try", target_is_directory=True)
        except OSError as error:
            self.skipTest(f"links cannot be made here: {error}")
        os.unlink(self.tmp / "try")
        self.check(lambda link, target: os.symlink(target, link, target_is_directory=True))


class CancelTest(RunCase):
    def work_on(self, run, number, text):
        """Leave something in every place a Phase uses."""
        self.write(run, "work/src/Main.vb", text)
        self.write(run, f"work/src/sub/New{number}.vb", "new\n")
        self.write(run, "work/notes/decisions.md", "## 1. 端数は切り捨て\n")
        self.write(run, QUESTIONS, "## Q1 -> sato\nあ\n")
        self.ok("ask", run)
        self.write(run, "answer/outbox.md", "## Q1\n途中\n")
        self.write(run, f"review/{number:02d}/report.md", "矛盾がある。\n")

    def assert_kept(self, run, before, kept):
        """Everything in the three places is in `kept`, and nothing else is."""
        number = kept.split("/")[-1].split("-")[0]
        expected = {}
        for path, content in before.items():
            for place, new in (("work/", "work/"), ("answer/", "answer/"), (f"review/{number}", "review")):
                if path.startswith(place):
                    expected[new + path[len(place):]] = content
        found = snapshot(run / kept)
        self.assertEqual({p: c for p, c in found.items() if p not in ("work", "answer")}, expected)

    def test_the_first_phase(self):
        run = self.new_run()
        script = snapshot(run / "script")
        self.ok("begin", run, 1)
        opened = {p: c for p, c in snapshot(run).items() if p.startswith(("work", "answer", "review"))}
        self.work_on(run, 1, "途中\r\n")
        before = snapshot(run)
        out = self.ok("cancel", run)
        self.assertIn("Phase 1 is cancelled and kept in control/kept/01-cancelled-1", out)
        self.assert_kept(run, before, "control/kept/01-cancelled-1")
        self.assertEqual(snapshot(run / "work"), {"src": None})
        self.assertEqual((snapshot(run / "answer"), snapshot(run / "review")), ({}, {}))
        self.assertEqual(snapshot(run / "script"), script)
        self.assertIn("no Phase is open", self.stops(run, "cancel", run))

        # The same number opens again as if for the first time.
        self.assertIn("the next Phase is 1", self.stops(run, "begin", run, 2))
        self.ok("begin", run, 1)
        again = {p: c for p, c in snapshot(run).items() if p.startswith(("work", "answer", "review"))}
        self.assertEqual(set(again), set(opened))
        self.assertEqual(json.loads(self.read(run, "control/state.json"))["asked"], [])
        first = snapshot(run / "control/kept/01-cancelled-1")
        self.assertIn("control/kept/01-cancelled-2", self.ok("cancel", run))
        self.assertEqual(snapshot(run / "control/kept/01-cancelled-1"), first)

        log = [json.loads(line) for line in self.read(run, "control/log.jsonl").splitlines()]
        self.assertEqual(
            [(e["command"], e["phase"]) for e in log],
            [("new", None), ("begin", 1), ("ask", 1), ("cancel", 1), ("begin", 1), ("cancel", 1)],
        )
        self.ok("begin", run, 1)
        self.ok("end", run)
        self.ok("begin", run, 2)

    def second_phase(self):
        run = self.new_run()
        self.ok("begin", run, 1)
        self.write(run, "work/src/Main.vb", "' 見積書\r\nModule Main\r\n")
        self.write(run, "work/src/bin/a.dll", "\x00\x01")
        self.write(run, "work/src/old/Gone.vb", "x\n")
        (run / "work/src/empty").mkdir()
        self.ok("end", run)
        return run

    def test_a_later_phase(self):
        run = self.second_phase()
        src, closed = snapshot(run / "work/src"), snapshot(run / "control/kept/01")
        self.ok("begin", run, 2)
        self.work_on(run, 2, "' 直しかけ\n")
        (run / "work/src/old/Gone.vb").unlink()
        before = snapshot(run)
        self.ok("cancel", run)
        self.assertEqual(snapshot(run / "work"), {"src": None, **{f"src/{p}": c for p, c in src.items()}})
        self.assert_kept(run, before, "control/kept/02-cancelled-1")
        self.assertEqual(snapshot(run / "control/kept/01"), closed)
        self.ok("begin", run, 2)
        self.assertEqual(snapshot(run / "work/src"), src)
        self.ok("end", run)
        self.assertTrue((run / "control/kept/02").is_dir())

    def test_a_script_that_is_already_being_changed_does_not_matter(self):
        run = self.new_run()
        self.ok("begin", run, 1)
        phases = self.read(run, "script/phases.json")
        self.write(run, "script/phases.json", phases.replace("2012-09-07", "2012-09-14"))
        self.write(run, "script/events.jsonl", "まだ途中\n")
        self.ok("cancel", run)
        write_script(run, {**script_files(), "phases": json.loads(self.read(run, "script/phases.json"))})
        self.assertIn("due 2012-09-14", self.ok("begin", run, 1))

    def test_without_the_copy_of_the_code_it_stops(self):
        run = self.second_phase()
        self.ok("begin", run, 2)
        shutil.rmtree(run / "control/kept/01/src")
        self.assertIn("control/kept/01/src is gone", self.stops(run, "cancel", run))

    def test_a_failed_write_is_taken_back(self):
        run = self.second_phase()
        self.ok("begin", run, 2)
        self.work_on(run, 2, "' 直しかけ\n")
        rename, calls = os.rename, []

        def counting(source, target):
            calls.append(source)
            rename(source, target)

        spare = self.tmp / "spare"
        shutil.copytree(run, spare)
        with mock.patch("legacylab.writing.os.rename", counting):
            self.ok("cancel", spare)
        steps = len(calls)
        self.assertGreater(steps, 9)
        for fail_at in range(1, steps + 1):
            calls = []

            def failing(source, target):
                calls.append(source)
                if len(calls) == fail_at:
                    raise PermissionError("in use")
                rename(source, target)

            with self.subTest(fail_at), mock.patch("legacylab.writing.os.rename", failing):
                self.assertIn("nothing was changed", self.stops(run, "cancel", run))
        self.ok("cancel", run)


class RealTimelineTest(RunCase):
    """The tables made from the timeline of this repository pass the gate."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.data = DATA

    def test_every_year(self):
        for year in range(2003, 2018):
            day = f"{year}-04-01"

            def change(script):
                script["events"] = []
                script["phases"] = [{**script["phases"][0], "work_date": day, "due": day}]
                script["people"] = script["people"][:3]
                script["papers"] = {
                    "phases/01/work/memo.txt": "見積書を画面から出したい。\n",
                    "phases/01/answer/sato/about.md": "受注のことは分かる。\n",
                    "phases/01/answer/suzuki/about.md": "工程のことは分かる。\n",
                }

            with self.subTest(year):
                run = self.new_run(change)
                conditions = self.read(run, "control/conditions.json")
                self.write(run, "control/conditions.json", conditions.replace("2012", "2002"))
                self.ok("begin", run, 1)


if __name__ == "__main__":
    unittest.main()
