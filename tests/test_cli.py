import io
import os
import subprocess
import sys
import unittest

from legacylab.cli import make_console_safe

from .support import REPO, TempDirTestCase, sample, write_timeline


class ConsoleTest(TempDirTestCase):
    def test_japanese_text_on_a_western_code_page_does_not_crash(self):
        raw = io.BytesIO()
        stream = io.TextIOWrapper(raw, encoding="cp1252")
        make_console_safe(stream)
        print("消費税率8%への引き上げ", file=stream)
        stream.flush()
        self.assertIn(b"\\u6d88", raw.getvalue())

    def test_command_with_japanese_in_its_output_on_a_narrow_console(self):
        files = sample()
        files["jp/2012.jsonl"][0]["areas"] = ["会計"]
        data = write_timeline(self.new_dir("narrow"), files)
        for encoding in ("cp1252", "ascii", "cp932"):
            with self.subTest(encoding):
                env = dict(os.environ, PYTHONIOENCODING=encoding)
                env.pop("PYTHONUTF8", None)
                done = subprocess.run(
                    [sys.executable, "-m", "legacylab", "check", "--data", str(data)],
                    cwd=str(REPO),
                    env=env,
                    capture_output=True,
                )
                self.assertEqual(done.returncode, 1, done.stderr)
                self.assertNotIn(b"Traceback", done.stderr)
                self.assertIn(b"jp-2012-tax-law: areas:", done.stdout)

    def test_help(self):
        done = subprocess.run(
            [sys.executable, "-m", "legacylab", "--help"], cwd=str(REPO), capture_output=True, text=True
        )
        self.assertEqual(done.returncode, 0)
        for command in ("check", "index", "export"):
            self.assertIn(command, done.stdout)


if __name__ == "__main__":
    unittest.main()
