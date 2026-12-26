import os
import subprocess
import unittest

from legacylab import guard

from .support import RunCase

WORK = "phases/01/work/"
FUTURE_TITLE = "製造業の見本の届出が始まる"  # jp-2012-factory-rule, known 2012-10-01
XLS = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1\x00\x00\x01\x02"


class GateTest(RunCase):
    """Each of the six things stops begin, and nothing is handed over."""

    def begin(self, name=None, content="x\n", change=None):
        def both(script):
            if name is not None:
                script["papers"][name] = content
            if change is not None:
                change(script)

        run = self.new_run(both)
        return run

    def caught(self, name, content, reason, change=None):
        run = self.begin(name, content, change)
        err = self.stops(run, "begin", run, 1)
        self.assertIn("begin 1: stopped at the gate, nothing was handed over:", err)
        self.assertIn(f"script/{name}: ", err)
        self.assertIn(reason, err)
        return err

    def passes(self, name, content, change=None):
        run = self.begin(name, content, change)
        return self.ok("begin", run, 1)

    # 1. Origin

    def test_a_name_that_starts_with_a_dot(self):
        self.caught(WORK + ".memo.txt", "x\n", "has a name that starts with '.'")
        run = self.begin("phases/01/answer/sato/.old/a.txt")
        self.assertIn("answer/sato/.old: has a name", self.stops(run, "begin", run, 1))

    def test_a_symbolic_link(self):
        run = self.begin()
        target = run / "script/world/company.md"
        try:
            os.symlink(target, run / "script/phases/01/work/会社.md")
        except OSError as error:
            self.skipTest(f"links cannot be made here: {error}")
        self.assertIn("会社.md: is a link", self.stops(run, "begin", run, 1))

    @unittest.skipUnless(os.name == "nt", "junctions are for Windows")
    def test_a_junction(self):
        for place in ("script/phases/01/work/world", "script/phases/01/work"):
            with self.subTest(place):
                run = self.begin()
                link = run / place
                if link.exists():
                    link.rename(run / "elsewhere")
                subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(link), str(run / "script/world")],
                    check=True,
                    capture_output=True,
                )
                try:
                    self.assertIn(f"{place}: is a link", self.stops(run, "begin", run, 1))
                finally:
                    os.rmdir(link)

    # 2. Same content

    def test_the_same_content_as_something_not_handed_over(self):
        def same_as(name):
            def change(script):
                script["papers"][WORK + "写し.txt"] = script["papers"][name]

            return change

        for name in (
            "world/company.md",
            "phases/01/notes.md",
            "phases/01/answer/sato/about.md",
            "phases/01/answer/sato/documents/得意先一覧.xls",
            "phases/02/work/依頼メモ2.txt",
            "phases/02/answer/mori/about.md",
        ):
            with self.subTest(name):
                reason = f"has the same content as script/{name}, which is not handed over"
                self.caught(WORK + "写し.txt", "", reason, same_as(name))

    def test_the_same_content_as_the_script_itself(self):
        run = self.new_run()
        for name in ("people.json", "events.jsonl", "phases.json", "source.sqlite"):
            with self.subTest(name):
                copy = run / "script" / WORK / "写し"
                copy.write_bytes((run / "script" / name).read_bytes())
                self.assertIn(f"same content as script/{name}", self.stops(run, "begin", run, 1))

    def test_a_person_gets_nothing_from_the_world_either(self):
        def change(script):
            script["papers"]["phases/01/answer/sato/documents/a.md"] = script["papers"]["world/company.md"]

        run = self.new_run(change)
        self.assertIn("documents/a.md: has the same content", self.stops(run, "begin", run, 1))

    def test_a_paper_of_a_closed_phase_can_be_handed_over_again(self):
        def change(script):
            script["papers"]["phases/02/work/見積の決まり.txt"] = "端数は切り捨て。\n"

        run = self.new_run(change)
        self.assertEqual(self.read(run, "script/phases/02/work/見積の決まり.txt"), "端数は切り捨て。\n")
        self.ok("begin", run, 1)
        self.ok("end", run)
        self.write(run, "script/phases/02/work/依頼メモ.txt", self.read(run, "script/phases/01/work/依頼メモ.txt"))
        self.ok("begin", run, 2)
        self.assertTrue((run / "work/papers/依頼メモ.txt").is_file())

    def test_a_copy_with_other_line_endings_or_spaces_at_the_ends(self):
        original = "会社の決まり\n\n  端数は切り捨て\n"
        copies = {
            "CRLF": "会社の決まり\r\n\r\n  端数は切り捨て\r\n",
            "CR": "会社の決まり\r\r  端数は切り捨て\r",
            "spaces at the ends": "会社の決まり \t\n\u3000\n  端数は切り捨て  \n",
            "no line ending at the end": "会社の決まり\n\n  端数は切り捨て",
        }

        def change(script):
            script["papers"]["world/決まり.md"] = original
            script["papers"]["phases/02/notes.md"] = original.replace("\n", "\r\n") + "x\r\n"

        reason = "has the same content as script/world/決まり.md, which is not handed over"
        for name, content in copies.items():
            with self.subTest(name):
                self.caught(WORK + "写し.txt", content, reason, change)
        self.caught(WORK + "写し.txt", original + "x\n", "same content as script/phases/02/notes.md", change)
        # Spaces inside a line are a difference.
        self.passes(WORK + "写し.txt", original.replace("  端数", "端数"), change)

    def test_one_long_line_of_the_notes(self):
        line = "答え: 佐藤さんの思いこみで、税は明細ごとに丸めるのが正しい"

        def noted_in(phase):
            def change(script):
                script["papers"][f"phases/{phase}/notes.md"] = f"# メモ\r\n\r\n  {line}  \r\n短い行\r\n"

            return change

        for phase in ("01", "02"):
            reason = f"holds a line of script/phases/{phase}/notes.md, which is not handed over"
            for name, content in {
                "alone": line + "\n",
                "inside a line": f"見積の控え\n・{line}。\n以上\n",
                "CP932": f"控え\r\n{line}\r\n".encode("cp932"),
                "spreadsheet": XLS + line.encode("utf-16-le") + b"\x00\x01",
            }.items():
                with self.subTest(phase=phase, name=name):
                    self.caught(WORK + "a", content, reason, noted_in(phase))
        self.caught("phases/01/answer/sato/about.md", f"税のこと。\n{line}\n", "holds a line of", noted_in("01"))
        self.passes(WORK + "a.txt", "# メモ\n短い行\n", noted_in("01"))

    def test_how_long_a_line_of_the_notes_has_to_be(self):
        def noted(line):
            def change(script):
                script["papers"]["phases/01/notes.md"] = f"{line}\nほかの行\n"

            return change

        nineteen, twenty = "あいうえおかきくけこさしすせそたちつて", "あいうえおかきくけこさしすせそたちつてと"
        self.passes(WORK + "a.txt", f"控え\n{nineteen}\n", noted(nineteen))
        self.caught(WORK + "a.txt", f"控え\n{twenty}\n", "holds a line of", noted(twenty))
        # Spaces are not counted.
        spaced = " \u3000".join(nineteen)
        self.passes(WORK + "a.txt", f"控え\n{spaced}\n", noted(spaced))

    def test_one_line_of_the_world_passes(self):
        line = "部品を作る会社で、社員は百二十人、工場は町のはずれに一つだけある。"

        def change(script):
            script["papers"]["world/company.md"] = f"# 会社\n{line}\n"

        self.passes(WORK + "a.txt", f"会社の案内\n{line}\n", change)

    # 3. What is not known yet

    def test_a_future_title_in_any_encoding(self):
        text = f"うわさでは、{FUTURE_TITLE}らしい。"
        reason = "holds the title of jp-2012-factory-rule, which is not known until 2012-10-01 (work date 2012-08-10)"
        contents = {
            "UTF-8": text.encode("utf-8"),
            "CP932": text.encode("cp932"),
            "UTF-16 with a mark": text.encode("utf-16"),
            "UTF-16 LE": (text + "\r\n").encode("utf-16-le"),
            "UTF-16 BE": (text + "\r\n").encode("utf-16-be"),
            "spreadsheet, UTF-16": XLS + text.encode("utf-16-le") + b"\x00\x01",
            "spreadsheet, CP932": XLS + text.encode("cp932") + b"\x00\x01",
            "spreadsheet, UTF-8": XLS + text.encode("utf-8") + b"\x00\x01",
        }
        for name, content in contents.items():
            with self.subTest(name):
                self.caught(WORK + "表", content, reason)

    def test_future_ids_and_names(self):
        self.caught(WORK + "a.txt", "co-2012-second-site\n", "holds the id of co-2012-second-site")
        self.caught(WORK + "world-2012-tool45.txt", "x\n", "holds the id of world-2012-tool45")
        self.caught(WORK + f"{FUTURE_TITLE}.txt", "x\n", "holds the title of jp-2012-factory-rule")

    def test_a_title_known_today_that_holds_a_later_one(self):
        # "見積書の税" becomes known later, but the text at hand is an older title.
        def change(script):
            script["events"].append({**script["events"][5], "id": "co-2012-later", "title": "見積書の税", "people": ["*"]})
            del script["events"][-1]["thread"]

        self.passes(WORK + "a.txt", "見積書の税の扱いを相談される\n", change)
        self.caught(WORK + "a.txt", "見積書の税が変わる\n", "the title of co-2012-later", change)

    def test_a_title_broken_by_line_breaks_and_spaces(self):
        reason = "holds the title of jp-2012-factory-rule"
        for broken in ("製造業の見本の\n届出が始まる", "製造業の見本の\r\n\u3000\u3000届出が始まる", "製造業の 見本の\t届出 が始まる"):
            with self.subTest(broken):
                self.caught(WORK + "a.txt", f"うわさでは、{broken}らしい。\n", reason)
                self.caught(WORK + "a.txt", f"{broken}\r\n".encode("cp932"), reason)
        self.caught(WORK + "a.txt", "隣町の工場を\n買い取る話がまとまる\n", "holds the title of co-2012-merger, which the developer")
        self.caught(WORK + "a.txt", "Sample Framework 4.5\nbecomes generally\navailable\n", "the title of world-2012-tool45")

    def test_a_title_known_today_can_be_broken_too(self):
        def change(script):
            script["events"].append({**script["events"][5], "id": "co-2012-later", "title": "見積書の税", "people": ["*"]})
            del script["events"][-1]["thread"]

        self.passes(WORK + "a.txt", "見積書の税の扱いを\n相談される\n", change)
        self.caught(WORK + "a.txt", "見積書の\n税が変わる\n", "the title of co-2012-later", change)

    def test_a_wave_dash_written_the_old_way(self):
        def change(script):
            script["events"][5]["title"] = "受注〜出荷を見直す"

        for content in ("受注～出荷を見直す".encode("cp932"), XLS + "受注～出荷を見直す".encode("cp932")):
            self.caught(WORK + "a.txt", content, "the title of co-2012-second-site", change)

    # 4. What the person does not know

    def test_an_event_the_person_does_not_know_of(self):
        self.caught(WORK + "a.txt", "隣町の工場を買い取る話がまとまる\n", "holds the title of co-2012-merger, which the developer does not know of")
        name = "phases/01/answer/suzuki/about.md"
        self.caught(name, "見積書の税の扱いを相談される\n", "holds the title of co-2012-tax-work, which suzuki does not know of")
        self.passes("phases/01/answer/sato/about.md", "見積書の税の扱いを相談される\n")

    # 5. Dates ahead

    def test_dates_later_than_the_day_of_handing_over(self):
        for date in (
            "2012-09-08", "2012/9/8", "2012.9.8", "2012年9月8日", "2012年10月", "2013年", "20120908",
            "2012-10", "2012/10", "2013/4", "2013-04",
            "平成24年9月8日", "平成24年10月", "平成25年", "H24.9.8", "２０１３年４月１日", "2014年4月2日", "2013-01-01",
            "令和2年4月1日", "令和2年4月", "令和2年", "R2.4.1", "平成 25 年 4 月",
        ):
            with self.subTest(date):
                err = self.caught(WORK + "a.txt", f"予定は{date}です。\n", "later than the day of handing over 2012-09-07")
                self.assertEqual(len(err.splitlines()), 2, err)  # one date, one reason

    def test_numbers_that_only_look_like_dates(self):
        for number in ("3305-1", "3305-2", "2050-10", "30001101", "2101/5", "2050-01-01", "2050.1.1", "20500101", "1899-12"):
            with self.subTest(number):
                self.passes(WORK + "a.txt", f"品番は{number}です。\n")
        self.passes(WORK + "部品3305-1.txt", "x\n")
        for date in ("2026-12-26", "2049-12", "20261226", "2049/12/31", "2026.12.26", "3305年1月", "2050年"):
            with self.subTest(date):
                self.caught(WORK + "a.txt", f"予定は{date}です。\n", f"has the date {date},")

    def test_the_first_year_of_an_era(self):
        for date in ("令和元年", "令和元年5月", "令和元年5月1日", "令和 元 年 5 月"):
            with self.subTest(date):
                err = self.caught(WORK + "a.txt", f"予定は{date}です。\n", f"has the date {date},")
                self.assertEqual(len(err.splitlines()), 2, err)
        for date in ("平成元年", "平成元年4月1日"):
            with self.subTest(date):
                self.passes(WORK + "a.txt", f"創業は{date}です。\n")

    def test_a_range_of_months(self):
        err = self.caught(WORK + "a.txt", "2012-10-2013-03\n", "has the date 2012-10,")
        self.assertIn("has the date 2013-03,", err)

    def test_dates_from_the_work_date_to_the_day_of_handing_over(self):
        # An order file as it really is: eight-digit delivery dates.
        orders = "受注番号,受注日,納期,数量\r\n0001,20120809,{},100\r\n"
        for day in ("20120810", "20120811", "20120907"):
            with self.subTest(day):
                self.passes(WORK + "受注.csv", orders.format(day).encode("cp932"))
        self.caught(WORK + "受注.csv", orders.format("20120908").encode("cp932"), "has the date 20120908, later than the day of handing over 2012-09-07")
        self.caught(WORK + "a.txt", "予定は2013年4月。\n".encode("cp932"), "has the date 2013年4月")
        self.caught(WORK + "予定20130401.txt", "x\n", "has the date 20130401")

    def test_dates_that_pass(self):
        for date in (
            "2012-08-10", "2012年8月", "2012年", "2008-04-08", "平成24年8月10日",
            "2014-04-01", "2014年4月", "2014年", "H26.4.1",  # a planned date that is known
            "2012-09-07", "2012年9月7日", "2012年9月",  # the day of handing over
            "2012-08-11", "2012/9/1", "H24.8.11", "平成24年8月11日", "2012-09", "2012/9", "平成24年9月", "平成24年",
            "2014-04", "2014/4", "平成26年4月", "平成26年",  # the month and year of a planned date
            "H35.6", "R2.4", "H20.4", "35.6",  # sizes and part numbers
            "2012年12月", "2012/12/28",  # in `ahead`
            "20121399", "99999999", "0120130401", "4月1日", "3.2012.9",  # not dates
        ):
            with self.subTest(date):
                self.passes(WORK + "a.txt", f"予定は{date}です。\n")

    def test_dates_only_another_person_can_see(self):
        # The president's plan is not a visible date for the Developer.
        self.caught(WORK + "a.txt", "2013-04-01\n", "has the date 2013-04-01")

    def test_files_that_are_not_text_are_named(self):
        out = self.passes(WORK + "表.xls", XLS + b"2013-04-01")
        self.assertIn("not a text file, dates were not looked at: script/phases/01/work/表.xls", out)

    # 6. Words of today

    def test_words_of_today(self):
        for word in guard.WORDS_OF_TODAY:
            with self.subTest(word):
                for text in (f"これは{word}です。\n", f"これは{word.upper()}です。\n"):
                    self.caught(WORK + "a.txt", text, f"has the word '{word}'")
        for encoding in ("cp932", "utf-16-le", "utf-16-be", "utf-8"):
            with self.subTest(encoding):
                self.caught(WORK + "a.xls", XLS + "アclaude ".encode(encoding), "has the word 'Claude'")
        self.caught(WORK + "ＣｈａｔＧＰＴ.txt", "x\n", "has the word 'ChatGPT'")

    def test_words_that_only_look_like_them(self):
        for text in ("CLLM12", "Codex2", "geminis", "ProLLM", "AI", "担当者"):
            with self.subTest(text):
                self.passes(WORK + "a.txt", f"{text}\n")
                self.passes(WORK + "a.xls", XLS + text.encode("utf-16-le") + b"\x01")

    # All of it

    def test_every_reason_is_listed(self):
        def change(script):
            script["papers"][WORK + "b.txt"] = "Codexと2013年\n"
            script["papers"]["phases/01/answer/suzuki/about.md"] = "START-HERE\n"

        err = self.caught(WORK + ".a.txt", "x\n", "starts with '.'", change)
        self.assertEqual(len(err.splitlines()), 5, err)


if __name__ == "__main__":
    unittest.main()
