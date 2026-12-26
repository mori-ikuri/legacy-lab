import unittest

from legacylab.check import check

from .support import DATA, TempDirTestCase, run_cli, sample, to_json, write_timeline

JP12 = "jp/2012.jsonl"
JP13 = "jp/2013.jsonl"
W03 = "world/2003.jsonl"


def _set(name, index, key, value):
    def change(files):
        files[name][index][key] = value

    return change


def _drop(name, index, key):
    def change(files):
        del files[name][index][key]

    return change


def _edit(fn):
    """Change files with fn(files) and return nothing."""

    def change(files):
        fn(files)

    return change


def _tech(index, key, value):
    return _edit(lambda files: files[W03][index]["tech"].__setitem__(key, value))


def _marker(key, value):
    return _edit(lambda files: files[W03][0]["tech"]["markers"][0].__setitem__(key, value))


def _dup_key_line():
    row = sample()[JP12][0]
    row["id"] = "jp-2012-dup-key"
    return to_json(row).replace('"title":', '"title":"x","title":', 1)


# (name, change, file, line, id, words expected in the message)
CASES = [
    # File
    ("line is not JSON", _edit(lambda f: f[JP12].insert(1, '{"id":"jp-2012-broken",')), JP12, 2, "-", "not valid JSON"),
    ("empty line", _edit(lambda f: f[JP12].insert(1, "")), JP12, 2, "-", "empty line"),
    ("line is not an object", _edit(lambda f: f[JP12].append("[1, 2]")), JP12, 5, "-", "not a JSON object"),
    ("field twice", _edit(lambda f: f[JP12].append(_dup_key_line())), JP12, 5, "jp-2012-dup-key", "appears twice"),
    ("byte order mark", _edit(lambda f: f[JP12].__setitem__(0, "﻿" + to_json(f[JP12][0]))), JP12, 1, "-", "byte order mark"),
    ("file year differs from known", _set(JP13, 0, "known", "2014-10-01"), JP13, 1, "jp-2013-tax-delay", "not in 2013"),
    ("file name", _edit(lambda f: f.__setitem__("jp/2012.json", [f[JP12][0]])), "jp/2012.json", 0, "-", "not a timeline file"),
    ("folder name", _edit(lambda f: f.__setitem__("japan/2012.jsonl", [f[JP12][0]])), "japan", 0, "-", "not a timeline folder"),
    # Fields
    ("missing title", _drop(JP12, 0, "title"), JP12, 1, "jp-2012-tax-law", "missing field 'title'"),
    ("missing occurred key", _drop(JP13, 2, "occurred"), JP13, 3, "jp-2013-plan-law", "missing field 'occurred'"),
    ("unknown field", _set(JP12, 0, "note", "x"), JP12, 1, "jp-2012-tax-law", "unknown field 'note'"),
    ("kind", _set(JP12, 0, "kind", "rule"), JP12, 1, "jp-2012-tax-law", "kind must be"),
    ("stage", _set(JP12, 0, "stage", "planned"), JP12, 1, "jp-2012-tax-law", "stage must be"),
    ("empty title", _set(JP12, 0, "title", "  "), JP12, 1, "jp-2012-tax-law", "title must be a non-empty"),
    ("impact on two lines", _set(JP12, 0, "impact", "a\nb"), JP12, 1, "jp-2012-tax-law", "impact must be one line"),
    ("area", _set(JP12, 0, "areas", ["会計"]), JP12, 1, "jp-2012-tax-law", "not one of the 10 areas"),
    ("no areas", _set(JP12, 0, "areas", []), JP12, 1, "jp-2012-tax-law", "areas must be a non-empty list"),
    ("industry outside its section", _set(JP12, 1, "industries", ["C99"]), JP12, 2, "jp-2012-maker-rule", "ISIC"),
    ("industry in lowercase", _set(JP12, 1, "industries", ["c"]), JP12, 2, "jp-2012-maker-rule", "ISIC"),
    ("thread", _set(JP12, 0, "thread", "JP Tax"), JP12, 1, "jp-2012-tax-law", "thread must be"),
    ("tech row without tech", _drop(W03, 0, "tech"), W03, 1, "world-2003-tool11", "must have tech"),
    ("tech on a law row", _set(JP12, 0, "tech", {"product": "windows", "version": "XP"}), JP12, 1, "jp-2012-tax-law", "only a tech row"),
    ("product", _edit(lambda f: f[W03][1]["tech"].__setitem__("product", "java")), W03, 2, "world-2003-tool11-eos-plan", "tech.product"),
    ("marker lang", _edit(lambda f: f[W03][0]["tech"]["markers"][0].__setitem__("lang", "py")), W03, 1, "world-2003-tool11", "lang must be"),
    (
        "markers on two rows of one version",
        _edit(lambda f: f[W03][1]["tech"].__setitem__("markers", [{"lang": "vb", "name": "n", "pattern": "p"}])),
        W03,
        2,
        "world-2003-tool11-eos-plan",
        "already on world-2003-tool11",
    ),
    ("no industries", _set(JP12, 0, "industries", []), JP12, 1, "jp-2012-tax-law", "industries must be a non-empty list"),
    ("industry twice", _set(JP12, 1, "industries", ["C10", "C10"]), JP12, 2, "jp-2012-maker-rule", "industries: 'C10' appears twice"),
    ("area twice", _set(JP12, 0, "areas", ["sales", "sales"]), JP12, 1, "jp-2012-tax-law", "areas: 'sales' appears twice"),
    ("tech not an object", _set(W03, 1, "tech", "dotnet-framework 1.1"), W03, 2, "world-2003-tool11-eos-plan", "tech must be an object"),
    ("tech with an unknown field", _tech(1, "edition", "x"), W03, 2, "world-2003-tool11-eos-plan", "tech: unknown field 'edition'"),
    ("tech without version", _edit(lambda f: f[W03][1]["tech"].__delitem__("version")), W03, 2, "world-2003-tool11-eos-plan", "tech.version must be"),
    ("empty version", _tech(1, "version", " "), W03, 2, "world-2003-tool11-eos-plan", "tech.version must be"),
    ("empty markers", _tech(1, "markers", []), W03, 2, "world-2003-tool11-eos-plan", "tech.markers must be a non-empty list"),
    ("marker not an object", _tech(0, "markers", ["async"]), W03, 1, "world-2003-tool11", "tech.markers[1] must be an object"),
    ("marker with an unknown field", _marker("note", "x"), W03, 1, "world-2003-tool11", "tech.markers[1]: unknown field 'note'"),
    ("empty marker name", _marker("name", ""), W03, 1, "world-2003-tool11", "tech.markers[1].name must be"),
    ("empty marker pattern", _marker("pattern", ""), W03, 1, "world-2003-tool11", "tech.markers[1].pattern must be"),
    ("marker pattern not a regular expression", _marker("pattern", "\\b(async"), W03, 1, "world-2003-tool11", "tech.markers[1].pattern is not a regular expression"),
    # Dates
    ("known form", _set(JP12, 0, "known", "2012/08/10"), JP12, 1, "jp-2012-tax-law", "known:"),
    ("known no such day", _set(JP12, 0, "known", "2012-02-30"), JP12, 1, "jp-2012-tax-law", "no such day"),
    ("occurred form", _set(JP12, 0, "occurred", "2014-13"), JP12, 1, "jp-2012-tax-law", "occurred:"),
    ("effective with another occurred", _set(JP12, 1, "occurred", "2012-10"), JP12, 2, "jp-2012-maker-rule", "equal to known"),
    ("decided before known", _set(JP12, 0, "occurred", "2012-08-01"), JP12, 1, "jp-2012-tax-law", "after known"),
    ("decided inside the known month", _edit(lambda f: f[JP12][0].update(known="2012-08", occurred="2012-08-20")), JP12, 1, "jp-2012-tax-law", "after known"),
    ("confirmed without occurred", _set(JP13, 2, "stage", "confirmed"), JP13, 3, "jp-2013-plan-law", "must have an occurred"),
    ("cancelled with occurred", _set(JP13, 3, "occurred", "2014-01-01"), JP13, 4, "jp-2013-plan-cancelled", "occurred null"),
    # Id
    ("id form", _set(JP12, 0, "id", "jp2012-tax-law"), JP12, 1, "jp2012-tax-law", "id must look like"),
    ("id of another timeline", _set(W03, 0, "id", "jp-2003-tool11"), W03, 1, "jp-2003-tool11", "id must look like world-"),
    ("id used twice", _set(JP12, 1, "id", "jp-2012-tax-law"), JP12, 2, "jp-2012-tax-law", "already used"),
    # Certainty
    ("no sources", _set(JP12, 0, "sources", []), JP12, 1, "jp-2012-tax-law", "sources must be"),
    ("tracking parameter", _set(JP12, 0, "sources", ["https://example.org/a?utm_source=x"]), JP12, 1, "jp-2012-tax-law", "tracking parameter 'utm_source'"),
    ("source not a URL", _set(JP12, 0, "sources", ["example.org/a"]), JP12, 1, "jp-2012-tax-law", "not an http(s) URL"),
    ("status", _set(JP12, 0, "status", "checked"), JP12, 1, "jp-2012-tax-law", "status must be"),
    ("verified row without verified", _drop(JP12, 0, "verified"), JP12, 1, "jp-2012-tax-law", "must have verified"),
    ("verified without by", _set(JP12, 0, "verified", {"on": "2026-10-30"}), JP12, 1, "jp-2012-tax-law", "missing by"),
    ("verified on a month", _set(JP12, 0, "verified", {"on": "2026-10", "by": "x"}), JP12, 1, "jp-2012-tax-law", "verified.on"),
    ("source twice", _set(JP12, 0, "sources", ["https://example.org/a", "https://example.org/a"]), JP12, 1, "jp-2012-tax-law", "sources: 'https://example.org/a' appears twice"),
    ("verified not an object", _set(JP12, 0, "verified", "2026-10-30"), JP12, 1, "jp-2012-tax-law", "verified must be an object"),
    ("verified with an unknown field", _set(JP12, 0, "verified", {"on": "2026-10-30", "by": "x", "how": "y"}), JP12, 1, "jp-2012-tax-law", "verified: unknown field 'how'"),
    ("verified without on", _set(JP12, 0, "verified", {"by": "x"}), JP12, 1, "jp-2012-tax-law", "missing on"),
    ("empty by", _set(JP12, 0, "verified", {"on": "2026-10-30", "by": " "}), JP12, 1, "jp-2012-tax-law", "verified.by must be"),
    ("unverified row with verified", _set(JP13, 0, "verified", {"on": "2026-10-30", "by": "x"}), JP13, 1, "jp-2013-tax-delay", "must not have verified"),
]


class CheckTest(TempDirTestCase):
    def test_the_timeline_in_this_repository_passes(self):
        result = check(DATA)
        self.assertEqual([str(v) for v in result.violations], [])
        self.assertGreater(result.rows, 0)

    def test_the_sample_passes(self):
        result = check(write_timeline(self.new_dir("valid"), sample()))
        self.assertEqual([str(v) for v in result.violations], [])
        self.assertEqual(result.rows, 11)

    def test_each_broken_rule_is_reported(self):
        for number, (name, change, file, line, row_id, words) in enumerate(CASES):
            with self.subTest(name):
                files = sample()
                change(files)
                result = check(write_timeline(self.new_dir(f"case{number}"), files))
                messages = [str(v) for v in result.violations]
                self.assertEqual(len(messages), 1, messages)
                found = result.violations[0]
                self.assertTrue(found.file.endswith(file), messages)
                self.assertEqual((found.line, found.row_id), (line, row_id), messages)
                self.assertIn(words, found.message)
                self.assertEqual(messages[0], f"{found.file}:{line}: {row_id}: {found.message}")

    def test_all_violations_are_listed_and_the_exit_code_is_1(self):
        files = sample()
        files[JP12][0]["kind"] = "rule"
        files[W03][0]["status"] = "checked"
        data = write_timeline(self.new_dir("two"), files)
        code, out, _ = run_cli("check", "--data", str(data))
        self.assertEqual(code, 1)
        lines = out.splitlines()
        self.assertEqual(len(lines), 3, out)
        self.assertTrue(lines[0].endswith(": jp-2012-tax-law: kind must be one of law, standard, tech, society, got 'rule'"))
        self.assertIn(":1: world-2003-tool11: status must be", lines[1])
        self.assertEqual(lines[2].split(" in ")[0], "check: 2 problem(s)")

    def test_exit_code_0_when_clean(self):
        code, out, _ = run_cli("check", "--data", str(DATA))
        self.assertEqual(code, 0)
        self.assertIn("no problems", out)

    def test_id_year_is_not_compared_with_known(self):
        files = sample()
        files[JP13][0]["id"] = "jp-2012-tax-delay"
        self.assertEqual(check(write_timeline(self.new_dir("id-year"), files)).violations, [])

    def test_a_thread_with_one_row_is_allowed(self):
        files = sample()
        del files["world/2008.jsonl"]
        self.assertEqual(check(write_timeline(self.new_dir("one-row-thread"), files)).violations, [])

    def test_os_files_are_ignored(self):
        data = write_timeline(self.new_dir("os-files"), sample())
        (data / "jp" / ".DS_Store").write_bytes(b"x")
        (data / "jp" / "Thumbs.db").write_bytes(b"x")
        self.assertEqual(check(data).violations, [])

    def test_crlf_line_endings_are_accepted(self):
        data = write_timeline(self.new_dir("crlf"), sample())
        path = data / "jp" / "2012.jsonl"
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
        self.assertEqual(check(data).violations, [])


if __name__ == "__main__":
    unittest.main()
