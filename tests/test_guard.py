import calendar
import os
import subprocess
import unittest

from legacylab import boundary, guard

from .support import VERIFIED, RunCase, run_timeline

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


# What counts as a date where the month is written first, and what does not.
US_DATES = {
    "9/12/2008": "2008-09-12",
    "09-12-2008": "2008-09-12",
    "09.12.2008": "2008-09-12",
    "9/12/08": "2008-09-12",
    "09/12/08": "2008-09-12",
    "Sept. 12, 2008": "2008-09-12",
    "SEP 12 2008": "2008-09-12",
    "September 12th, 2008": "2008-09-12",
    "September 12, 2008": "2008-09-12",
    "12-Sep-08": "2008-09-12",
    "12 September 2008": "2008-09-12",
    "September 2008": "2008-09",
    "SEPTEMBER 2008": "2008-09",
    "10/2012": "2012-10",
    "in 2012": "2012",
    "by 2012": "2012",
    "since 2012": "2012",
    "until 2012": "2012",
    "during 2012": "2012",
    "before 2012": "2012",
    "after 2012": "2012",
    "early 2012": "2012",
    "late 2012": "2012",
    "mid 2012": "2012",
    "mid-2012": "2012",
    "end of 2012": "2012",
    "year 2012": "2012",
    "FY2012": "2012",
    "FY 2012": "2012",
    "CY2012": "2012",
    "By 2012": "2012",
    "through 2012": "2012",
    "thru 2012": "2012",
    "copyright 2012": "2012",
    "Copyright 2012": "2012",
    "(c) 2012": "2012",
    "(C)2012": "2012",
    "\u00a9 2012": "2012",
    "\u00a92012": "2012",
    # The name of a month and a year of two digits.
    "Sep-08": "2008-09",
    "SEP-08": "2008-09",
    "Sep '08": "2008-09",
    "Sep \u201908": "2008-09",
    "Dec. '12": "2012-12",
    "September of 2008": "2008-09",
    # The last day or year of a range.
    "Sept. 12-14, 2008": "2008-09-14",
    "September 12 - 14, 2008": "2008-09-14",
    "September 12\u201314, 2008": "2008-09-14",
    "2012-2013": "2013",
    "2012 - 2013": "2013",
    "2012\u20132013": "2013",
    "2012 to 2013": "2013",
    "FY2012-2013": "2013",
    # The forms every country has are read as before.
    "2008-09-12": "2008-09-12",
    "20080912": "2008-09-12",
}
US_NOT_DATES = (
    "10-12-08",
    "9/12",
    "1/4-20 x 3/4",
    "3/8 x 1 1/2",
    "3/8 x 1½",
    "13/45/2008",
    "24/7/365",
    "(614) 555-2012",
    "614-555-2012",
    "Columbus, OH 43215-2012",
    "2012 pcs",
    "a run of 2012 pcs",
    "PO 4500012012",
    "Q4 2012",
    "February 30, 2050",
    "9/12/1899",
    "9/12/2050",
    "within 2012 ft",
    "Sep 08",
    "Sep-08-12",
    "Sep-12th",
    "09122008",
    "MY2012",
    "MY 2012",
    "2012 model year",
    "2012 model-year",
    "model year 2012",
    "Model Year 2012",
    "model\nyear 2012",
    "model years 2012-2013",
    "model years 2012 to 2013",
    "2012-2013 model years",
    "MY2012-2013",
    "2013-2012",
    "2012-2012",
    "2012 to 2050",
    "1800-1950",
    "555-2012-2013",
    "2012-2013-4567",
    "September 12-45, 2008",
)


class MonthFirstTest(unittest.TestCase):
    """Dates of a country that writes the month first."""

    def test_what_is_read_as_a_date(self):
        for written, day in US_DATES.items():
            for text in (written, f"Ship {written}, dock 4.", f"({written})", f"a_{written}_b" if written[0].isdigit() else f"\t{written}\r\n"):
                with self.subTest(text):
                    self.assertEqual(
                        guard.dates_in(text, month_first=True), [(written, boundary.parse_period(day))]
                    )

    def test_what_is_not_read_as_a_date(self):
        for text in US_NOT_DATES:
            with self.subTest(text):
                self.assertEqual(guard.dates_in(text, month_first=True), [])
                self.assertEqual(guard.dates_in(f"See {text}, dock 4.", month_first=True), [])

    def test_the_century_of_a_year_of_two_digits(self):
        for written, day in {"1/2/00": "2000-01-02", "1/2/49": "2049-01-02", "1/2/50": "1950-01-02", "2-Jan-99": "1999-01-02"}.items():
            with self.subTest(written):
                self.assertEqual(guard.dates_in(written, month_first=True), [(written, boundary.parse_period(day))])

    def test_every_month_by_its_long_and_short_name(self):
        for number in range(1, 13):
            long = calendar.month_name[number]
            for name in (long, long[:3], long[:3] + ".", long.upper(), long[:3].upper()):
                with self.subTest(name):
                    self.assertEqual(
                        guard.dates_in(f"{name} 3, 2008", month_first=True),
                        [(f"{name} 3, 2008", boundary.parse_period(f"2008-{number:02d}-03"))],
                    )
        for text in ("Marched 2008", "Octane 2008", "Mayor 12, 2008", "Dismay 2008"):
            with self.subTest(text):
                self.assertEqual(guard.dates_in(text, month_first=True), [])

    def test_a_date_broken_over_two_lines(self):
        for text, written, day in (
            ("due September\r\n  12, 2008", "September 12, 2008", "2008-09-12"),
            ("before the end of\n2012.", "end of 2012", "2012"),
        ):
            with self.subTest(text):
                self.assertEqual(guard.dates_in(text, month_first=True), [(written, boundary.parse_period(day))])

    def test_dates_next_to_each_other(self):
        # The form 2008-9 is read here too. One more date does no harm.
        for text, written in {
            "9/12/2008-9/30/2008": ["2008-9", "9/12/2008", "9/30/2008"],
            "9/12/08-9/30/08": ["9/12/08", "9/30/08"],
            "9/2012-1/2013": ["2012-1", "9/2012", "1/2013"],
            "9/12/2008-10": ["2008-10", "9/12/2008"],
            "7-Sep-12\nSeptember 2012": ["7-Sep-12", "September 2012"],
            "9/7/12 September 2012": ["9/7/12", "September 2012"],
            "FY2012-13": ["FY2012"],
            "Sep-08 - Dec-08": ["Sep-08", "Dec-08"],
            "Sept. 28-Oct. 3, 2008": ["Oct. 3, 2008"],
            "September 2012-2013": ["2012-2013", "September 2012"],
            "from 2012 to 2013": ["2012 to 2013"],
            "in 2013-2012": ["in 2013"],
            "Copyright (c) 2008-2012": ["2008-2012"],
            "Copyright(c) 2012": ["(c) 2012"],
            "model year 2012 parts, due by 2013": ["by 2013"],
            "model year 2012, year 2013": ["year 2013"],
        }.items():
            with self.subTest(text):
                self.assertEqual([shown for shown, _ in guard.dates_in(text, month_first=True)], written)

    def test_other_countries_do_not_read_them(self):
        for written in US_DATES:
            if not written.startswith("2008"):
                with self.subTest(written):
                    self.assertEqual(guard.dates_in(written), [])


US_TITLE = "Ohio's sample minimum wage goes up"


def us_timeline():
    files = run_timeline()
    row = {
        "id": "us-2012-plan-law",
        "thread": "us-plan",
        "known": "2012-08-01",
        "occurred": "2013-01-31",
        "kind": "law",
        "stage": "decided",
        "title": "A sample form is set to start",
        "impact": "The sample form has to be printed",
        "industries": ["*"],
        "areas": ["payroll"],
        "sources": ["https://example.org/sample/us-plan"],
        "status": "verified",
        "verified": VERIFIED,
    }
    wage = {**row, "id": "us-2012-wage", "known": "2012-10-01", "occurred": "2012-10-01", "stage": "effective", "title": US_TITLE}
    del wage["thread"]
    files["us/2012.jsonl"] = [row, wage]
    return files


class UsGateTest(RunCase):
    """The gate for a run in the United States. Handed over on 2012-09-07."""

    timeline = staticmethod(us_timeline)

    def new(self, run, **changes):
        return super().new(run, **{"country": "us", **changes})

    def with_paper(self, content, name=WORK + "a.txt"):
        def change(script):
            script["papers"][WORK + "依頼メモ.txt"] = "Print the quote from the screen.\n"
            script["papers"][name] = content
            for event in script["events"]:
                event.pop("world", None)

        return self.new_run(change)

    def test_dates_later_than_the_day_of_handing_over(self):
        dates = (
            "9/8/2012", "09-08-2012", "09.08.2012", "9/8/12", "09/08/12", "Sept. 8, 2012", "SEP 8 2012",
            "September 8th, 2012", "8-Sep-12", "8 September 2012", "October 2012", "10/2012", "in 2014",
            "FY2014", "4/8/2026", "2012-09-08", "Oct-12", "Nov '12", "Sept. 6-8, 2012", "November of 2012",
            "2012-2014", "2012 to 2015", "through 2015", "(c) 2026",
        )
        run = self.with_paper("".join(f"Ship {date}, dock 4.\r\n" for date in dates))
        err = self.stops(run, "begin", run, 1)
        for date in dates:
            self.assertIn(f"has the date {date}, later than the day of handing over 2012-09-07", err)
        self.assertEqual(len(err.splitlines()), 1 + len(dates), err)
        run = self.with_paper("x\n", WORK + "schedule 10-1-2012.txt")
        self.assertIn("has the date 10-1-2012,", self.stops(run, "begin", run, 1))

    def test_what_passes(self):
        dates = ("9/7/2012", "9/7/12", "Sept. 7, 2012", "7-Sep-12", "September 2012", "in 2012",
                 "Sep-12", "Sep '12", "Sept. 5-7, 2012", "September of 2012", "2011-2012", "(c) 2012")
        planned = ("1/31/2013", "January 31, 2013", "January 2013", "1/2013", "by 2013", "Jan-13", "2012-2013")
        listed = ("12/28/12", "December 2012")  # in `ahead`
        cars = ("model year 2014", "2014 model year", "MY2014")
        run = self.with_paper("\n".join(dates + planned + listed + cars + US_NOT_DATES))
        self.ok("begin", run, 1)

    def test_how_long_a_line_of_the_notes_has_to_be(self):
        line = "Quote rounding rule: each line first, then the total of the page"
        forty = "".join(line.split())[:40]
        for noted, stops in ((forty[:39], False), (" ".join(forty[:39]), False), (forty, True), (" ".join(forty), True)):
            with self.subTest(noted):
                run = self.with_paper(f"Notes\n{noted}\n")
                self.write(run, "script/phases/01/notes.md", f"{noted}\nanother line\n")
                if stops:
                    self.assertIn("a.txt: holds a line of", self.stops(run, "begin", run, 1))
                else:
                    self.ok("begin", run, 1)

    def test_papers_in_the_old_encoding(self):
        text = "Bob\u2019s note \u2013 \u201chold at 350\u00b0\u201d, 1\u00bd in. bar\r\n"
        run = self.with_paper(text.encode("cp1252"))
        self.assertNotIn("work/a.txt", self.ok("begin", run, 1))
        reason = "holds the title of us-2012-wage, which is not known until 2012-10-01"
        for title in (US_TITLE, US_TITLE.replace("'", "\u2019")):
            for encoding in ("cp1252", "utf-8", "utf-16"):
                for start in (b"", XLS):
                    with self.subTest(title=title, encoding=encoding, start=start):
                        run = self.with_paper(start + (text + title + "\r\n").encode(encoding))
                        self.assertIn(reason, self.stops(run, "begin", run, 1))
        run = self.with_paper((text + "Ship 9/8/12\r\n").encode("cp1252"))
        self.assertIn("has the date 9/8/12,", self.stops(run, "begin", run, 1))


if __name__ == "__main__":
    unittest.main()
