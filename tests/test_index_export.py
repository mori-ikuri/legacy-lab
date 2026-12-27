import json
import shutil
import tempfile
import unittest
from pathlib import Path

from legacylab import boundary
from legacylab.index import read_rows

from .support import DATA, TempDirTestCase, query, run_cli, sample, write_timeline

REPORT_WORK_DATES = (
    "2003-01-30",
    "2003-01-31",
    "2008-04-01",
    "2012-08-09",
    "2012-08-10",
    "2015-03-30",
    "2015-03-31",
    "2016-11-17",
    "2016-11-18",
    "2017-12-31",
)


class ExportCase(TempDirTestCase):
    """Builds a source database once per class and exports from it."""

    data = DATA

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.source = cls.tmp / "source.sqlite"
        code, out, err = run_cli("index", "--country", "jp", "--data", str(cls.data), "--output", str(cls.source))
        if code != 0:
            raise AssertionError(f"index failed: {out}{err}")
        cls.count = 0

    def export(self, work_date, industry=None):
        """Export to a new file. Returns (path, stdout)."""
        type(self).count += 1
        output = self.tmp / f"worker-{self.count}.sqlite"
        argv = ["export", "--source", str(self.source), "--work-date", work_date, "--output", str(output)]
        if industry:
            argv += ["--industry", industry]
        code, out, err = run_cli(*argv)
        self.assertEqual(code, 0, err)
        return output, out

    def ids(self, path):
        return [r[0] for r in query(path, "SELECT id FROM events")]

    def plans(self, path):
        return {r[0]: r[1:] for r in query(path, "SELECT thread, row_id, stage, planned, state FROM plans")}


class RealTimelineTest(ExportCase):
    def test_index_keeps_every_row_of_the_country_and_world(self):
        for country in ("jp", "us"):
            with self.subTest(country):
                output = self.tmp / f"index-{country}.sqlite"
                code, _, err = run_cli("index", "--country", country, "--data", str(DATA), "--output", str(output))
                self.assertEqual(code, 0, err)
                expected = sum(
                    1
                    for timeline in (country, "world")
                    for path in (DATA / timeline).glob("*.jsonl")
                    for line in path.read_text(encoding="utf-8").splitlines()
                    if line.strip()
                )
                self.assertEqual(len(read_rows(output)), expected)
                timelines = {r[0] for r in query(output, "SELECT DISTINCT timeline FROM events")}
                self.assertEqual(timelines, {country, "world"})

    def test_source_rows_are_in_known_order(self):
        rows = query(self.source, "SELECT known_on, file FROM events ORDER BY seq")
        self.assertEqual([r[0] for r in rows], sorted(r[0] for r in rows))
        for _, file in rows:
            self.assertRegex(file, r"^(jp|world)/[0-9]{4}\.jsonl$")
        self.assertEqual(
            query(self.source, "SELECT known_on FROM events WHERE id = 'world-2003-winnt4-server-eos-extended'"),
            [("2003-01-31",)],
        )

    def test_a_month_known_row_appears_on_the_last_day_of_the_month(self):
        # Test 1: world-2003-winnt4-server-eos-extended is known "2003-01".
        before, _ = self.export("2003-01-30")
        on, _ = self.export("2003-01-31")
        self.assertNotIn("world-2003-winnt4-server-eos-extended", self.ids(before))
        self.assertIn("world-2003-winnt4-server-eos-extended", self.ids(on))

    def test_a_row_is_visible_on_its_known_day_and_not_the_day_before(self):
        # Test 2: jp-2012-ctax10-law is known 2012-08-10.
        before, _ = self.export("2012-08-09")
        on, _ = self.export("2012-08-10")
        self.assertNotIn("jp-2012-ctax10-law", self.ids(before))
        self.assertIn("jp-2012-ctax10-law", self.ids(on))

    def test_a_delayed_plan_reads_the_date_planned_at_each_work_date(self):
        # Test 3: the consumption tax 10% thread.
        expected = {
            "2012-08-09": None,
            "2012-08-10": ("jp-2012-ctax10-law", "decided", "2015-10-01", "scheduled"),
            "2015-03-30": ("jp-2012-ctax10-law", "decided", "2015-10-01", "scheduled"),
            "2015-03-31": ("jp-2015-ctax10-delay-law", "changed", "2017-04-01", "scheduled"),
            "2016-11-17": ("jp-2015-ctax10-delay-law", "changed", "2017-04-01", "scheduled"),
            "2016-11-18": ("jp-2016-ctax10-delay2-law", "changed", "2019-10-01", "scheduled"),
        }
        for work_date, plan in expected.items():
            with self.subTest(work_date):
                path, _ = self.export(work_date)
                self.assertEqual(self.plans(path).get("jp-ctax10"), plan)

    def test_the_file_holds_nothing_from_after_the_work_date(self):
        # Test 4: read the file as bytes, not as SQLite.
        rows = read_rows(self.source)
        urls = {url for row in rows for url in row["sources"]}
        names = {row["verified"]["by"] for row in rows if "verified" in row}
        self.assertTrue(urls and names)
        for work_date in REPORT_WORK_DATES:
            with self.subTest(work_date):
                path, _ = self.export(work_date)
                raw = path.read_bytes()
                day = boundary.parse_day(work_date)
                future = [row for row in rows if not boundary.is_known_by(row["known"], day)]
                for row in future:
                    self.assertNotIn(row["title"].encode("utf-8"), raw, row["id"])
                for url in urls:
                    self.assertNotIn(url.encode("utf-8"), raw)
                for name in names:
                    self.assertNotIn(name.encode("utf-8"), raw)

    def test_unverified_rows_are_left_out_and_shown_on_screen(self):
        # Test 5: world-2003-vbnet71 is unverified and known 2003-04-24.
        path, out = self.export("2003-12-31")
        self.assertNotIn("world-2003-vbnet71", self.ids(path))
        self.assertIn("left out (unverified): world-2003-vbnet71", out.splitlines())
        self.assertNotIn(b"world-2003-vbnet71", path.read_bytes())
        statuses = {row["id"]: row["status"] for row in read_rows(self.source)}
        self.assertTrue(all(statuses[i] == "verified" for i in self.ids(path)))

    def test_meta_holds_only_the_work_date(self):
        path, _ = self.export("2008-04-01", "C")
        self.assertEqual(query(path, "SELECT key, value FROM meta"), [("work_date", "2008-04-01")])

    def test_tables_and_columns(self):
        path, _ = self.export("2008-04-01")
        tables = {r[0] for r in query(path, "SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.assertEqual(tables, {"meta", "events", "plans"})
        columns = tuple(r[1] for r in query(path, "PRAGMA table_info(events)"))
        self.assertEqual(columns, boundary.WORKER_COLUMNS)
        plan_columns = tuple(r[1] for r in query(path, "PRAGMA table_info(plans)"))
        self.assertEqual(plan_columns, ("thread", "row_id", "stage", "planned", "state"))

    def test_existing_output_is_not_overwritten(self):
        path, _ = self.export("2008-04-01")
        before = path.read_bytes()
        code, _, err = run_cli("export", "--source", str(self.source), "--work-date", "2017-12-31", "--output", str(path))
        self.assertEqual(code, 1)
        self.assertIn("already exists", err)
        self.assertEqual(path.read_bytes(), before)

    def test_existing_index_output_is_not_overwritten(self):
        before = self.source.read_bytes()
        code, _, err = run_cli("index", "--country", "jp", "--data", str(DATA), "--output", str(self.source))
        self.assertEqual(code, 1)
        self.assertIn("already exists", err)
        self.assertEqual(self.source.read_bytes(), before)

    def test_bad_work_date_and_industry_are_refused(self):
        for argv in (["--work-date", "2008-04"], ["--work-date", "2008-04-01", "--industry", "Z"]):
            with self.subTest(argv):
                output = self.tmp / "refused.sqlite"
                code, _, err = run_cli("export", "--source", str(self.source), "--output", str(output), *argv)
                self.assertEqual(code, 1)
                self.assertTrue(err.startswith("error: "))
                self.assertFalse(output.exists())


class SampleTimelineTest(ExportCase):
    @classmethod
    def setUpClass(cls):
        cls.sample_dir = Path(tempfile.mkdtemp(prefix="legacylab-sample-"))
        cls.data = write_timeline(cls.sample_dir, sample())
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.sample_dir, ignore_errors=True)

    def test_industry_filter(self):
        everyone = {"jp-2012-tax-law", "jp-2013-plan-law", "jp-2013-plan-cancelled", "world-2003-tool11", "world-2003-tool11-eos-plan", "world-2008-tool11-eos"}
        expected = {
            None: everyone | {"jp-2012-maker-rule", "jp-2012-factory-rule", "jp-2012-chemical-rule", "jp-2013-energy-rule"},
            "C10": everyone | {"jp-2012-maker-rule", "jp-2012-factory-rule"},
            "C": everyone | {"jp-2012-maker-rule", "jp-2012-factory-rule", "jp-2012-chemical-rule"},
            "D": everyone | {"jp-2013-energy-rule"},
        }
        for industry, ids in expected.items():
            with self.subTest(industry=industry):
                path, _ = self.export("2014-12-31", industry)
                self.assertEqual(set(self.ids(path)), ids)

    def test_plan_note_for_a_left_out_row(self):
        path, out = self.export("2014-01-01")
        lines = out.splitlines()
        self.assertIn("left out (unverified): jp-2013-tax-delay", lines)
        self.assertIn(
            "plan affected: thread jp-tax: the latest known row jp-2013-tax-delay is unverified; "
            "the plan reads jp-2012-tax-law instead",
            lines,
        )
        self.assertEqual(self.plans(path)["jp-tax"], ("jp-2012-tax-law", "decided", "2014-04-01", "scheduled"))

    def test_rows_not_yet_known_are_not_listed_on_screen(self):
        _, out = self.export("2013-09-30")
        self.assertNotIn("jp-2013-tax-delay", out)

    def test_plan_states(self):
        cases = {
            "2013-03-01": ("jp-plan", ("jp-2013-plan-law", "decided", None, "undecided")),
            "2013-06-01": ("jp-plan", ("jp-2013-plan-cancelled", "cancelled", None, "cancelled")),
            "2008-10-13": ("world-tool11-eos", ("world-2003-tool11-eos-plan", "decided", "2008-10-14", "scheduled")),
            "2008-10-14": ("world-tool11-eos", ("world-2008-tool11-eos", "effective", "2008-10-14", "done")),
        }
        for work_date, (thread, plan) in cases.items():
            with self.subTest(work_date):
                path, _ = self.export(work_date)
                self.assertEqual(self.plans(path)[thread], plan)

    def test_year_known_row_appears_on_the_last_day_of_the_year(self):
        before, _ = self.export("2013-12-30")
        on, _ = self.export("2013-12-31")
        self.assertNotIn("jp-2013-energy-rule", self.ids(before))
        self.assertIn("jp-2013-energy-rule", self.ids(on))

    def test_missing_output_folders_are_created(self):
        output = self.tmp / "run" / "work" / "timeline.sqlite"
        code, _, err = run_cli("export", "--source", str(self.source), "--work-date", "2008-04-01", "--output", str(output))
        self.assertEqual(code, 0, err)
        self.assertTrue(output.is_file())

    def test_lists_are_json(self):
        path, _ = self.export("2003-12-31")
        industries, areas = query(path, "SELECT industries, areas FROM events WHERE id = 'world-2003-tool11'")[0]
        self.assertEqual((json.loads(industries), json.loads(areas)), (["*"], ["platform"]))

    def test_index_refuses_a_timeline_that_fails_check(self):
        files = sample()
        files["jp/2012.jsonl"][0]["kind"] = "rule"
        data = write_timeline(self.new_dir("broken"), files)
        output = self.tmp / "broken.sqlite"
        code, _, err = run_cli("index", "--country", "jp", "--data", str(data), "--output", str(output))
        self.assertEqual(code, 1)
        self.assertIn("do not pass check", err)
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
