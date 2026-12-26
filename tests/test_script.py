import datetime
import shutil
import unittest

from legacylab import boundary

from .support import RunCase, company_event, run_cli

PEOPLE = "script/people.json"
EVENTS = "script/events.jsonl"
PHASES = "script/phases.json"

# Positions in the sample script.
KATO, SATO, SUZUKI, MORI, ITO = range(5)
TOOL11, TOOL40, REPORT, MERGER, TAX, SITE, TOOL45 = range(7)


def _set(part, index, key, value):
    return lambda s: s[part][index].__setitem__(key, value)


def _drop(part, index, key):
    return lambda s: s[part][index].__delitem__(key)


def _tool(index, key, value):
    return lambda s: s["events"][index]["tool"].__setitem__(key, value)


def _paper(name, content="x\n"):
    return lambda s: s["papers"].__setitem__(name, content)


# (name, change, start of the only line that is reported)
CASES = [
    # People
    ("nobody", lambda s: s.__setitem__("people", []), f"{PEOPLE}: -: must be a non-empty array"),
    ("person not an object", lambda s: s["people"].append("sato"), f"{PEOPLE}: item 6: must be an object"),
    ("person without name", _drop("people", SATO, "name"), f"{PEOPLE}: sato: missing field 'name'"),
    ("person with an unknown field", _set("people", SATO, "age", 40), f"{PEOPLE}: sato: unknown field 'age'"),
    ("person id form", _set("people", ITO, "id", "Ito"), f"{PEOPLE}: Ito: id must be lowercase"),
    ("person id twice", _set("people", MORI, "id", "suzuki"), f"{PEOPLE}: suzuki: id is already used"),
    ("empty title of a person", _set("people", SATO, "title", ""), f"{PEOPLE}: sato: title must be a non-empty string"),
    ("role", _set("people", ITO, "role", "boss"), f"{PEOPLE}: ito: role must be one of"),
    ("respondent without areas", _drop("people", SATO, "areas"), f"{PEOPLE}: sato: a respondent must have areas"),
    ("area of a person", _set("people", SATO, "areas", ["営業"]), f"{PEOPLE}: sato: areas: '営業' is not one of"),
    ("from is a month", _set("people", MORI, "from", "2012-09"), f"{PEOPLE}: mori: from: expected YYYY-MM-DD"),
    ("until is not a day", _set("people", SATO, "until", "2012-02-30"), f"{PEOPLE}: sato: until: no such day"),
    ("from after until", _set("people", MORI, "until", "2012-08-31"), f"{PEOPLE}: mori: from must not be after until"),
    ("no developer", _set("people", KATO, "until", "2012-10-14"), f"{PEOPLE}: Phase 2: there must be exactly one developer on 2012-10-15, found nobody"),
    ("two developers", lambda s: s["people"].append({"id": "abe", "name": "阿部", "title": "総務部", "role": "developer", "from": "2012-10-01"}), f"{PEOPLE}: Phase 2: there must be exactly one developer on 2012-10-15, found kato, abe"),
    # Company events: what they share with the timeline
    ("event is not JSON", lambda s: s["events"].insert(1, "{"), f"{EVENTS}:2: -: line is not valid JSON"),
    ("event without occurred", _drop("events", MERGER, "occurred"), f"{EVENTS}:4: co-2012-merger: missing field 'occurred'"),
    ("event with sources", _set("events", MERGER, "sources", ["https://example.org/a"]), f"{EVENTS}:4: co-2012-merger: unknown field 'sources'"),
    ("event id form", _set("events", MERGER, "id", "jp-2012-merger"), f"{EVENTS}:4: jp-2012-merger: id must look like co-"),
    ("event id twice", _set("events", MERGER, "id", "co-2004-tool11"), f"{EVENTS}:4: co-2004-tool11: id is already used"),
    ("event thread", _set("events", SITE, "thread", "Second Site"), f"{EVENTS}:6: co-2012-second-site: thread must be"),
    ("event stage", _set("events", MERGER, "stage", "rumor"), f"{EVENTS}:4: co-2012-merger: stage must be"),
    ("event title", _set("events", MERGER, "title", " "), f"{EVENTS}:4: co-2012-merger: title must be"),
    ("event impact", _set("events", MERGER, "impact", "a\nb"), f"{EVENTS}:4: co-2012-merger: impact must be one line"),
    ("event area", _set("events", MERGER, "areas", []), f"{EVENTS}:4: co-2012-merger: areas must be"),
    ("event known", _set("events", MERGER, "known", "2012/07/01"), f"{EVENTS}:4: co-2012-merger: known:"),
    ("event decided for the past", _set("events", MERGER, "occurred", "2012-06-01"), f"{EVENTS}:4: co-2012-merger: a decided row must have occurred after known"),
    ("event effective on another day", _set("events", TAX, "occurred", "2012-08-11"), f"{EVENTS}:5: co-2012-tax-work: an effective row must have"),
    # Company events: links
    ("nobody knows", _set("events", MERGER, "people", []), f"{EVENTS}:4: co-2012-merger: people must be a non-empty list"),
    ("everyone and someone", _set("events", MERGER, "people", ["*", "ito"]), f'{EVENTS}:4: co-2012-merger: people: "*" must stand alone'),
    ("unknown person", _set("events", MERGER, "people", ["tanaka"]), f"{EVENTS}:4: co-2012-merger: people: 'tanaka' is not in people.json"),
    ("person twice", _set("events", MERGER, "people", ["ito", "ito"]), f"{EVENTS}:4: co-2012-merger: people: the same id appears twice"),
    ("unknown world row", _set("events", TAX, "world", "jp-2012-nothing"), f"{EVENTS}:5: co-2012-tax-work: world: 'jp-2012-nothing' is not a row"),
    ("world row known later", _set("events", TAX, "world", "jp-2012-factory-rule"), f"{EVENTS}:5: co-2012-tax-work: world: jp-2012-factory-rule became known on 2012-10-01, after"),
    ("unknown Phase", _set("events", TAX, "phase", 3), f"{EVENTS}:5: co-2012-tax-work: phase: there is no Phase 3"),
    ("Phase before the event", _set("events", SITE, "phase", 1), f"{EVENTS}:6: co-2012-second-site: phase: the event is known on 2012-09-20, after"),
    # Tools
    ("tool not an object", _set("events", TOOL40, "tool", "4.0"), f"{EVENTS}:2: co-2011-tool40: tool must be an object"),
    ("tool with an unknown field", _tool(TOOL40, "edition", "x"), f"{EVENTS}:2: co-2011-tool40: tool: unknown field 'edition'"),
    ("tool product", _tool(TOOL40, "product", "java"), f"{EVENTS}:2: co-2011-tool40: tool.product must be"),
    ("tool version", _tool(TOOL40, "version", ""), f"{EVENTS}:2: co-2011-tool40: tool.version must be"),
    ("tool without basis", lambda s: s["events"][TOOL40]["tool"].pop("basis"), f"{EVENTS}:2: co-2011-tool40: tool: missing basis"),
    ("tool that is only decided", lambda s: s["events"][TOOL40].update(stage="decided", occurred="2011-05-01"), f"{EVENTS}:2: co-2011-tool40: the adoption of a tool must have stage effective"),
    ("unknown basis", _tool(TOOL40, "basis", "world-2010-nothing"), f"{EVENTS}:2: co-2011-tool40: tool.basis: 'world-2010-nothing' is not a row"),
    ("basis of another version", _tool(TOOL40, "basis", "world-2003-tool11"), f"{EVENTS}:2: co-2011-tool40: tool.basis: world-2003-tool11 is not about dotnet-framework 4.0"),
    ("basis that is a plan", _tool(TOOL11, "basis", "world-2003-tool11-eos-plan"), f"{EVENTS}:1: co-2004-tool11: tool.basis: world-2003-tool11-eos-plan is a decided row"),
    ("unverified basis", lambda s: s["events"][TOOL45]["tool"].update(version="4.6", basis="world-2012-tool46"), f"{EVENTS}:7: co-2012-tool45: tool.basis: world-2012-tool46 is not verified"),
    ("adopted before it was available", lambda s: s["events"][TOOL45].update(known="2012-08-14", occurred="2012-08-14"), f"{EVENTS}:7: co-2012-tool45: tool.basis: world-2012-tool45 happened on 2012-08-15, after"),
    # Phases
    ("no phases", lambda s: s.__setitem__("phases", []), f"{PHASES}: -: must be a non-empty array"),
    ("phase number", _set("phases", 1, "number", 3), f"{PHASES}: Phase 3: number must be 2 here"),
    ("phase without purpose", _drop("phases", 0, "purpose"), f"{PHASES}: Phase 1: missing field 'purpose'"),
    ("phase with an unknown field", _set("phases", 0, "note", "x"), f"{PHASES}: Phase 1: unknown field 'note'"),
    ("work_date is a month", _set("phases", 0, "work_date", "2012-08"), f"{PHASES}: Phase 1: work_date: expected YYYY-MM-DD"),
    ("due is not a day", _set("phases", 0, "due", "2012-09-31"), f"{PHASES}: Phase 1: due: no such day"),
    ("due before work_date", _set("phases", 0, "due", "2012-08-09"), f"{PHASES}: Phase 1: due must not be before work_date"),
    ("due after the next work_date", _set("phases", 0, "due", "2012-10-16"), f"{PHASES}: Phase 2: work_date 2012-10-15 is before 2012-10-16"),
    ("work_date outside the years", lambda s: s["phases"][1].update(work_date="2018-01-04", due="2018-01-31"), f"{PHASES}: Phase 2: work_date 2018-01-04 is not in 2012 to 2017"),
    ("empty phase title", _set("phases", 0, "title", ""), f"{PHASES}: Phase 1: title must be"),
    ("includes", _set("phases", 0, "includes", []), f"{PHASES}: Phase 1: includes must be"),
    ("leaves", _set("phases", 0, "leaves", "受注"), f"{PHASES}: Phase 1: leaves must be"),
    ("questions", _set("phases", 0, "questions", -1), f"{PHASES}: Phase 1: questions must be"),
    ("ahead not a list", _set("phases", 0, "ahead", "2012-12"), f"{PHASES}: Phase 1: ahead must be a list"),
    ("ahead not a date", _set("phases", 0, "ahead", ["12月"]), f"{PHASES}: Phase 1: ahead: expected"),
    # Paper folders
    ("folder of no Phase", _paper("phases/3/work/a.txt"), "script/phases/3: -: there is no such Phase"),
    ("answer of someone who cannot be asked", _paper("phases/01/answer/ito/about.md"), "script/phases/01/answer/ito: -: not the id of a respondent"),
    ("answer of someone not there yet", _paper("phases/01/answer/mori/about.md"), "script/phases/01/answer/mori: -: not the id of a respondent"),
]


class CheckScriptTest(RunCase):
    def test_the_sample_passes(self):
        out = self.ok("check-script", self.new_run())
        self.assertEqual(
            out.splitlines(),
            [
                "needs a look: crystalreports 11 (co-2011-report-tool): no row shows that it was available",
                "check-script: no problems",
            ],
        )

    def test_each_broken_rule_is_reported(self):
        for name, change, expected in CASES:
            with self.subTest(name):
                out = self.check(self.new_run(change))
                problems = [line for line in out if not line.startswith("needs a look")]
                self.assertEqual(len(problems), 2, problems)
                self.assertTrue(problems[0].startswith(expected), problems)
                self.assertEqual(problems[1], "check-script: 1 problem(s)")

    def check(self, run):
        code, out, err = run_cli("check-script", str(run))
        self.assertEqual((code, err), (1, ""))
        return out.splitlines()

    def test_files_that_cannot_be_read(self):
        cases = [
            (PEOPLE, None, "file not found"),
            (PEOPLE, b"[", "not valid JSON"),
            (PEOPLE, "[]".encode("utf-16"), "not valid UTF-8"),
            (PEOPLE, b"null", "non-empty array"),
            (PHASES, b"\xef\xbb\xbf[]", "byte order mark"),
            (EVENTS, None, "file not found"),
            ("control/conditions.json", b"{}", "missing field 'country'"),
        ]
        for file, content, reason in cases:
            with self.subTest((file, content)):
                run = self.new_run()
                if content is None:
                    (run / file).unlink()
                else:
                    (run / file).write_bytes(content)
                self.assertIn(reason, "\n".join(self.check(run)))

    def test_papers_that_are_not_written_yet(self):
        """Before a Phase is opened, what is missing is shown and is no problem."""

        def only_the_earlier_program(script):
            script["papers"] = {"phases/01/work/前の仕組み/Main.vb": "Module Main\nEnd Module\n"}

        run = self.new_run(only_the_earlier_program)
        folder = "folder not found (a respondent; about.md goes in it)"
        self.assertEqual(
            self.ok("check-script", run).splitlines()[1:],
            [
                f"not there yet: script/phases/01/answer/sato: {folder}",
                f"not there yet: script/phases/01/answer/suzuki: {folder}",
                "not there yet: script/phases/02: no papers for Phase 2",
                "check-script: no problems",
            ],
        )
        err = self.stops(run, "begin", run, 1)
        self.assertEqual(
            err.splitlines(),
            [
                "error: the papers for Phase 1 are not all there:",
                f"  script/phases/01/answer/sato: {folder}",
                f"  script/phases/01/answer/suzuki: {folder}",
            ],
        )

    def test_one_missing_paper_does_not_open_a_phase(self):
        for missing, line in {
            "work": "script/phases/01/work: no papers",
            "answer/sato/about.md": "script/phases/01/answer/sato/about.md: file not found",
            "answer/suzuki": "script/phases/01/answer/suzuki: folder not found",
        }.items():
            with self.subTest(missing):
                run = self.new_run()
                path = run / "script/phases/01" / missing
                shutil.rmtree(path) if path.is_dir() else path.unlink()
                self.assertIn(f"not there yet: {line}", self.ok("check-script", run))
                err = self.stops(run, "begin", run, 1)
                self.assertEqual(len(err.splitlines()), 2, err)
                self.assertIn(line, err)
        # An empty folder is not a paper.
        run = self.new_run()
        shutil.rmtree(run / "script/phases/01/work")
        (run / "script/phases/01/work/samples").mkdir(parents=True)
        self.assertIn("script/phases/01/work: no papers", self.stops(run, "begin", run, 1))

    def test_papers_missing_from_a_phase_that_was_opened(self):
        for missing, line in {
            "answer/sato/about.md": "script/phases/01/answer/sato/about.md: -: file not found",
            "answer/suzuki": "script/phases/01/answer/suzuki: -: folder not found",
        }.items():
            with self.subTest(missing):
                run = self.new_run()
                self.ok("begin", run, 1)
                path = run / "script/phases/01" / missing
                shutil.rmtree(path) if path.is_dir() else path.unlink()
                self.assertIn(line, "\n".join(self.check(run)))
                self.assertIn(line, self.stops(run, "end", run))
                # Once cancelled, it is a Phase that is not opened yet again.
                self.ok("cancel", run)
                self.assertIn("not there yet: ", self.ok("check-script", run))

    def test_papers_missing_from_a_later_phase_do_not_stop_the_open_one(self):
        run = self.new_run()
        self.ok("begin", run, 1)
        (run / "script/phases/02/answer/mori/about.md").unlink()
        self.ok("end", run)
        self.assertIn("answer/mori/about.md: file not found", self.stops(run, "begin", run, 2))

    def test_a_change_of_developer(self):
        def change(script):
            script["people"][KATO]["until"] = "2012-09-30"
            script["people"].append(
                {"id": "abe", "name": "阿部", "title": "総務部", "role": "developer", "from": "2012-10-01"}
            )

        run = self.new_run(change)
        self.ok("check-script", run)
        self.ok("begin", run, 1)
        self.ok("end", run)
        self.ok("begin", run, 2)
        raw = (run / "work/timeline.sqlite").read_bytes()
        self.assertNotIn("見積書の税の扱い".encode("utf-8"), raw)  # only kato knew
        self.assertIn("第二倉庫".encode("utf-8"), raw)


class BoundaryTest(unittest.TestCase):
    day = boundary.parse_day("2012-08-10")

    def test_with_the_company(self):
        person = {"from": "2012-08-10", "until": "2012-08-10"}
        self.assertTrue(boundary.is_with_company(person, self.day))
        self.assertFalse(boundary.is_with_company({"from": "2012-08-11"}, self.day))
        self.assertFalse(boundary.is_with_company({"until": "2012-08-09"}, self.day))
        self.assertTrue(boundary.is_with_company({}, self.day))

    def test_tools(self):
        def adopt(day, version, basis="row"):
            tool = {"product": "vbnet", "version": version, "basis": basis}
            return company_event(f"co-{version}", day, version, ["*"], tool=tool)

        def version(*events):
            return [t.version for t in boundary.tools_on(events, self.day)]

        self.assertEqual(version(adopt("2010-04-01", "9.0"), adopt("2012-08-10", "10.0")), ["10.0"])
        self.assertEqual(version(adopt("2010-04-01", "9.0"), adopt("2012-08-11", "10.0")), ["9.0"])
        self.assertEqual(version(adopt("2010-04-01", "9.0"), adopt("2011-04-01", "10.0", None)), ["9.0"])
        self.assertEqual(version(adopt("2012-08", "9.0")), [])  # counts from the last day of the month
        self.assertEqual(version(adopt("2011-04-01", "10.0"), adopt("2010-04-01", "9.0")), ["10.0"])

    def test_dates_that_may_be_written(self):
        period = boundary.parse_period
        due = datetime.date(2012, 9, 7)
        visible, ahead = [period("2014-04-01")], [period("2012-12")]
        cases = {
            "2012-08-10": True,
            "2012-08": True,
            "2012": True,
            "2012-09-07": True,
            "2012-09": True,  # has begun by the day of handing over
            "2012-09-08": False,
            "2012-10": False,
            "2013": False,
            "2014-04-01": True,
            "2014-04": True,
            "2014": True,
            "2014-04-02": False,
            "2014-05": False,
            "2012-12": True,
            "2012-12-28": True,
            "2013-01": False,
        }
        for text, expected in cases.items():
            with self.subTest(text):
                self.assertEqual(boundary.may_be_written(period(text), due, visible, ahead), expected)


if __name__ == "__main__":
    unittest.main()
