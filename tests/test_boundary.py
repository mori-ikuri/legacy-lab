import datetime
import unittest

from legacylab import boundary

D = datetime.date


def row(row_id, known, occurred, stage="decided", thread="t", status="verified", **extra):
    data = {
        "id": row_id,
        "known": known,
        "occurred": occurred,
        "kind": "law",
        "stage": stage,
        "title": row_id,
        "impact": "impact",
        "industries": ["*"],
        "areas": ["sales"],
        "sources": ["https://example.org/" + row_id],
        "status": status,
    }
    if thread is not None:
        data["thread"] = thread
    if status == "verified":
        data["verified"] = {"on": "2026-10-30", "by": "sample-verifier"}
    data.update(extra)
    return data


class ParsePeriodTest(unittest.TestCase):
    def test_year_month_and_day(self):
        self.assertEqual(boundary.parse_period("2003"), boundary.Period(D(2003, 1, 1), D(2003, 12, 31)))
        self.assertEqual(boundary.parse_period("2003-02"), boundary.Period(D(2003, 2, 1), D(2003, 2, 28)))
        self.assertEqual(boundary.parse_period("2004-02").last, D(2004, 2, 29))
        self.assertEqual(boundary.parse_period("2003-01-31"), boundary.Period(D(2003, 1, 31), D(2003, 1, 31)))

    def test_rejects_other_forms(self):
        for text in (
            "2003-1",
            "2003/01/31",
            "20030131",
            "31-01-2003",
            "2003-00",
            "2003-13",
            "2003-02-29",
            "0000",
            "２００３",
            " 2003",
            "",
            None,
            2003,
        ):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    boundary.parse_period(text)

    def test_parse_day_needs_a_full_date(self):
        self.assertEqual(boundary.parse_day("2008-04-01"), D(2008, 4, 1))
        for text in ("2008-04", "2008", "2008-4-1"):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    boundary.parse_day(text)


class KnownByTest(unittest.TestCase):
    def test_month_counts_from_its_last_day(self):
        # Test 1: a row known in 2003-01 is not visible on 2003-01-30, visible on 2003-01-31.
        self.assertEqual(boundary.known_on("2003-01"), D(2003, 1, 31))
        self.assertFalse(boundary.is_known_by("2003-01", D(2003, 1, 30)))
        self.assertTrue(boundary.is_known_by("2003-01", D(2003, 1, 31)))

    def test_year_counts_from_its_last_day(self):
        self.assertFalse(boundary.is_known_by("2013", D(2013, 12, 30)))
        self.assertTrue(boundary.is_known_by("2013", D(2013, 12, 31)))

    def test_same_day_is_visible_and_the_day_before_is_not(self):
        # Test 2.
        self.assertTrue(boundary.is_known_by("2012-08-10", D(2012, 8, 10)))
        self.assertFalse(boundary.is_known_by("2012-08-10", D(2012, 8, 9)))


class CompareTest(unittest.TestCase):
    def test_is_after(self):
        self.assertTrue(boundary.is_after("2012-08-10", "2014-04-01"))
        self.assertFalse(boundary.is_after("2012-08-10", "2012-08-10"))
        self.assertFalse(boundary.is_after("2012-08-10", "2012-08-09"))
        # A month is after a known month only when every day of it is.
        self.assertFalse(boundary.is_after("2012-08", "2012-08-20"))
        self.assertTrue(boundary.is_after("2012-08", "2012-09-01"))
        self.assertTrue(boundary.is_after("2003-01", "2004-12-31"))

    def test_is_same_date(self):
        self.assertTrue(boundary.is_same_date("2003-01", "2003-01"))
        self.assertTrue(boundary.is_same_date("2003-01-31", "2003-01-31"))
        self.assertFalse(boundary.is_same_date("2003-01", "2003-01-31"))

    def test_is_in_year(self):
        self.assertTrue(boundary.is_in_year("2012-08-10", 2012))
        self.assertFalse(boundary.is_in_year("2013-01", 2012))


class PlanTest(unittest.TestCase):
    def test_reads_the_latest_known_row_of_each_thread(self):
        rows = [
            row("a1", "2012-08-10", "2015-10-01", thread="a"),
            row("a2", "2015-03", "2017-04-01", stage="changed", thread="a"),
            row("b1", "2013-02-01", None, thread="b"),
        ]
        plans = boundary.plans_of(rows)
        self.assertEqual(plans["a"], boundary.Plan("a", "a2", "changed", "2017-04-01", boundary.SCHEDULED))
        self.assertEqual(plans["b"], boundary.Plan("b", "b1", "decided", None, boundary.UNDECIDED))

    def test_states(self):
        self.assertEqual(boundary.read_plan(row("c", "2013-06-01", None, stage="cancelled")).state, boundary.CANCELLED)
        self.assertIsNone(boundary.read_plan(row("c", "2013-06-01", None, stage="cancelled")).planned)
        done = boundary.read_plan(row("e", "2008-10-14", "2008-10-14", stage="effective"))
        self.assertEqual((done.planned, done.state), ("2008-10-14", boundary.DONE))

    def test_month_known_is_newer_than_a_day_earlier_in_that_month(self):
        rows = [
            row("m", "2016-11", "2019-10-01", stage="confirmed", thread="x"),
            row("d", "2016-11-18", "2019-10-01", stage="changed", thread="x"),
        ]
        self.assertEqual(boundary.plans_of(rows)["x"].row_id, "m")

    def test_rows_known_on_the_same_day_read_the_later_one(self):
        rows = [
            row("first", "2016-11-30", "2019-10-01", stage="changed", thread="x"),
            row("second", "2016-11", "2019-10-01", stage="confirmed", thread="x"),
        ]
        self.assertEqual(boundary.plans_of(rows)["x"].row_id, "second")

    def test_rows_without_thread_have_no_plan(self):
        self.assertEqual(boundary.plans_of([row("s", "2011-03-11", "2011-03-11", stage="effective", thread=None)]), {})


class IndustryTest(unittest.TestCase):
    def test_company_c10(self):
        self.assertTrue(boundary.matches_industry(["C"], "C10"))
        self.assertTrue(boundary.matches_industry(["C10"], "C10"))
        self.assertTrue(boundary.matches_industry(["C101"], "C10"))
        self.assertFalse(boundary.matches_industry(["C20"], "C10"))
        self.assertTrue(boundary.matches_industry(["*"], "C10"))
        self.assertFalse(boundary.matches_industry(["D", "K"], "C10"))
        self.assertTrue(boundary.matches_industry(["D", "C"], "C10"))

    def test_company_c_takes_its_divisions(self):
        self.assertTrue(boundary.matches_industry(["C10"], "C"))
        self.assertTrue(boundary.matches_industry(["C20"], "C"))
        self.assertFalse(boundary.matches_industry(["D"], "C"))

    def test_no_industry_takes_everything(self):
        self.assertTrue(boundary.matches_industry(["K"], None))


class SelectTest(unittest.TestCase):
    def test_worker_row_drops_sources_status_verified_and_markers(self):
        data = row("w", "2003-04-24", "2003-04-24", stage="effective", thread=None, kind="tech")
        data["tech"] = {"product": "vbnet", "version": "7.1", "markers": [{"lang": "vb", "name": "n", "pattern": "p"}]}
        worker = boundary.worker_row(data)
        self.assertEqual(tuple(worker), boundary.WORKER_COLUMNS)
        self.assertEqual((worker["tech_product"], worker["tech_version"]), ("vbnet", "7.1"))
        flat = repr(worker)
        for withheld in ("https://example.org/w", "sample-verifier", "2026-10-30", "verified", "pattern"):
            self.assertNotIn(withheld, flat)

    def test_only_verified_visible_rows_are_handed_over(self):
        rows = [
            row("a1", "2012-08-10", "2015-10-01", thread="a"),
            row("a2", "2015-03-31", "2017-04-01", stage="changed", thread="a", status="unverified"),
            row("future", "2016-01-01", "2017-01-01", thread="f"),
            row("future-unverified", "2016-01-01", "2017-01-01", thread="g", status="unverified"),
        ]
        chosen = boundary.select(rows, D(2015, 3, 31))
        self.assertEqual([r["id"] for r in chosen.rows], ["a1"])
        self.assertEqual(chosen.left_out, ["a2"])
        self.assertEqual(chosen.plans, [boundary.Plan("a", "a1", "decided", "2015-10-01", boundary.SCHEDULED)])
        self.assertEqual(chosen.plan_notes, [boundary.PlanNote("a", "a2", chosen.plans[0])])

    def test_a_thread_with_only_unverified_rows_gets_a_note_and_no_plan(self):
        chosen = boundary.select([row("u", "2004-01-01", "2009-01-01", status="unverified")], D(2005, 1, 1))
        self.assertEqual(chosen.plans, [])
        self.assertEqual(chosen.plan_notes, [boundary.PlanNote("t", "u", None)])

    def test_no_note_when_the_unverified_row_is_not_the_latest(self):
        rows = [
            row("a1", "2004-01-01", "2009-01-01", status="unverified"),
            row("a2", "2006-01-01", "2010-01-01", stage="changed"),
        ]
        chosen = boundary.select(rows, D(2007, 1, 1))
        self.assertEqual(chosen.left_out, ["a1"])
        self.assertEqual(chosen.plan_notes, [])


if __name__ == "__main__":
    unittest.main()
