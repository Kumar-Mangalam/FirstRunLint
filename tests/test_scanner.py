import io
import json
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from firstrunlint import scan
from firstrunlint.__main__ import main
from firstrunlint.render import annotations, console, html_report


class ProjectTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def put(self, name, text=""):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf8")
        return path

    def notebook(self, *cells):
        data = [{"cell_type": "code", "source": source} for source in cells]
        self.put("example.ipynb", json.dumps({"cells": data}))

    def codes(self, **options):
        return [f.code for f in scan(self.root, **options).findings]

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main([str(self.root), *args])
        return status, out.getvalue(), err.getvalue()

    def test_reproduces_initial_run(self):
        self.put("CA2.py", 'import pandas as pd\nDATA = r"C:/Users/person/downloads/cases.csv"\n'
                 'df = pd.read_csv(DATA)\n')
        self.put("cases.csv")
        self.put("README.md", "python covid_analysis.py\n")
        report = scan(self.root)
        self.assertEqual([f.code for f in report.findings], ["FR101", "FR201"])
        self.assertEqual(report.findings[0].line, 3)
        self.assertIn("line 2", report.findings[0].detail)
        self.assertIn("CA2.py", report.findings[1].fix)
        self.assertNotIn("person", json.dumps(report.as_dict()))

    def test_fixed_input_and_command(self):
        self.put("CA2.py", 'from pathlib import Path\nDATA = Path(__file__).resolve().with_name("cases.csv")\n'
                 'pd.read_csv(DATA)')
        self.put("cases.csv")
        self.put("README.md", "python CA2.py")
        report = scan(self.root)
        self.assertEqual((report.references, report.findings), (2, []))

    def test_does_not_run_target(self):
        marker = self.root / "bad"
        self.put("x.py", f'import pathlib\npathlib.Path({str(marker)!r}).touch()\nraise Exception()')
        self.assertEqual(self.codes(), [])
        self.assertFalse(marker.exists())

    def test_readers_and_aliases(self):
        self.put("x.py", 'from pandas import read_csv as load\nimport numpy as np\n'
                 'load(filepath_or_buffer="one.csv")\nnp.load(file="two.npy")\n'
                 'pd.read_excel(io="x.xlsx")\npd.read_parquet(path="sample.parquet")')
        self.assertEqual(self.codes(), ["FR105"] * 4)

    def test_case_only(self):
        self.put("Data/Trips.csv")
        self.put("app.py", 'open("data/trips.csv")')
        self.assertEqual(self.codes(), ["FR103"])
        self.assertIn("Data/Trips.csv", scan(self.root).findings[0].fix)

    def test_script_relative_resolution(self):
        self.put("src/local.csv")
        self.put("src/a.py", 'from pathlib import Path as P\nbase = P(__file__).resolve().parent\n'
                 'pd.read_csv(base / "local.csv")\n(base / "local.csv").read_text()')
        self.assertEqual(self.codes(), [])
        self.assertEqual(scan(self.root).references, 2)

    def test_root_versus_script(self):
        self.put("src/data.csv")
        self.put("src/app.py", 'open("data.csv")')
        self.assertIn("src/data.csv", scan(self.root).findings[0].fix)

    def test_string_concat_and_os_paths(self):
        self.put("data/a.csv")
        self.put("app.py", 'import os\nbase="data"\nname: str = "a" + ".csv"\n'
                 'p=os.path.join(base,name)\nopen(p)\nopen(base + "/" + name)')
        report = scan(self.root)
        self.assertEqual((report.references, report.errors, report.warnings), (2, 0, 0))

    def test_read_mode_only(self):
        self.put("x.py", 'from pathlib import Path\nopen("out.txt", "w")\nopen("log","a")\n'
                 'Path("x").open("wb")\nopen("y",mode="rb")\nPath("z").read_bytes()')
        self.assertEqual(self.codes(), ["FR105", "FR105"])

    def test_home_and_absolute(self):
        self.put("x.py", 'open("~/a")\nopen("/tmp/file")\nopen("file:///tmp/f")\n'
                 'open(r"\\\\server\\share\\file")\n')
        self.assertEqual(self.codes(), ["FR101"] * 4)

    def test_escape_outside_project(self):
        self.put("app.py", 'open("data/../../outside.csv")')
        self.assertEqual(self.codes(), ["FR102"])

    def test_windows_separators(self):
        self.put("data/file.txt")
        self.put("a.py", r'open(r"data\file.txt")')
        self.assertEqual(self.codes(), ["FR106"])

    def test_escaped_tab_in_windows_string(self):
        self.put("app.py", r'open("data\trips.csv")')
        self.assertEqual(self.codes(), ["FR107"])

    def test_dynamic_and_remote_skipped(self):
        self.put("app.py", 'pd.read_csv("https://example.org/file.csv?token=private")\n'
                 'open(get_path())\nopen(f"{base}/file")')
        report = scan(self.root)
        self.assertEqual((report.unresolved, report.external, report.findings), (2, 1, []))
        self.assertNotIn("token", json.dumps(report.as_dict()))

    def test_reassignment_and_shadowing(self):
        self.put("app.py", 'path="base.txt"\ndef f(path):\n    open(path)\n'
                 'def g():\n    path="nested"\nopen(path)\npath=get_path()\nopen(path)')
        self.put("base.txt")
        r = scan(self.root)
        self.assertEqual((r.references, r.unresolved, r.findings), (1, 2, []))

    def test_notebook_order_and_cell_position(self):
        self.notebook(['p = "data.csv"\n'], '%matplotlib inline\npd.read_csv(p)')
        f = scan(self.root).findings[0]
        self.assertEqual((f.cell, f.line), (2, 2))
        self.assertIn("cell 1", f.detail)

    def test_cell_magic_and_malformed_notebook(self):
        self.notebook("%%bash\nls", "open('x')")
        self.put("bad.ipynb", "[]")
        self.assertEqual(self.codes(), ["FR901", "FR901", "FR105"])

    def test_parse_error_is_visible(self):
        self.put("bad.py", "x = \n")
        self.put("bad.ipynb", "{")
        self.assertEqual(self.codes(), ["FR901", "FR901"])
        self.assertEqual(scan(self.root).incomplete, 2)

    def test_skips_big_and_non_utf8_sources(self):
        self.put("big.py", "#abcdefghi")
        self.put("legacy.py").write_bytes(b"\xff")
        with patch("firstrunlint.audit.SOURCE_LIMIT", 5):
            self.assertEqual(self.codes(), ["FR901", "FR901"])

    def test_markdown_quoted_and_flags(self):
        self.put("entry file.py")
        self.put("README.md", '$ python3.12 -u "entry file.py" --arg\npy -3 x.py\n'
                 'python -m package\npython -c "anything"\npython <example>.py')
        r = scan(self.root)
        self.assertEqual((r.references, r.errors), (2, 1))
        self.assertEqual(r.findings[0].line, 2)

    def test_ignores_environment_and_exclusions(self):
        for d in (".venv", ".git", "junk", "deep/junk"):
            self.put(d + "/example.py", 'open("/a")')
        self.assertEqual(scan(self.root, exclude=["junk"]).files, 0)

    def test_symlinks(self):
        target = self.put("valid.py", "open('/test')")
        try:
            (self.root / "loop").symlink_to(self.root, target_is_directory=True)
            (self.root / "link.py").symlink_to(target)
        except OSError:
            self.skipTest("Symlinks unavailable")
        self.assertEqual(self.codes(), ["FR101"])

    @unittest.skipUnless(shutil.which("git"), "requires Git")
    def test_tracked_untracked_difference(self):
        def git(*args):
            subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, check=True)
        git("init", "-q")
        self.put("x.py", 'open("sample.csv")')
        self.put("sample.csv")
        self.put("scratch.py", 'open("absent.txt")')
        git("add", "x.py")
        self.assertEqual(self.codes(tracked=True), ["FR104"])
        git("add", "sample.csv")
        self.assertEqual(self.codes(tracked=True), [])
        self.assertEqual(self.codes(), ["FR105"])

    def test_invalid_tracked_root(self):
        self.assertEqual(self.cli("--tracked")[0], 2)

    def test_output_formats_and_status_codes(self):
        self.put("a.py", 'open("missing")')
        self.assertEqual(self.cli()[0], 0)
        self.assertEqual(self.cli("--strict")[0], 1)
        result = json.loads(self.cli("--format", "json")[1])
        self.assertEqual((result["schema"], result["warnings"]), (1, 1))
        self.assertIn("::warning file=a.py,line=1", self.cli("--format", "github")[1])
        self.put("a.py", 'open("/data")')
        self.assertEqual(self.cli()[0], 1)

    def test_report_escaping(self):
        self.put("a,b%.py", 'open("<script>alert(1)</script>")')
        report = scan(self.root)
        page = self.root / "report.html"
        html_report(page, report, "A&B")
        contents = page.read_text(encoding="utf8")
        self.assertNotIn("<script>alert", contents)
        self.assertIn("A&amp;B", contents)
        self.assertIn("a%2Cb%25.py", annotations(report))
        self.assertIn("FR105", console(report))

    def test_cannot_overwrite_python_as_report(self):
        path = self.put("target.py", "x=1")
        self.assertEqual(self.cli("--html", str(path))[0], 2)
        self.assertEqual(path.read_text(), "x=1")

    def test_demo_generates_report(self):
        page = self.root / "initial.html"
        output = io.StringIO()
        with redirect_stdout(output):
            status = main(["--demo", "--html", str(page)])
        self.assertEqual(status, 0)
        self.assertIn("3 errors", output.getvalue())
        self.assertIn("0 errors", output.getvalue())
        self.assertIn("FR103", page.read_text(encoding="utf8"))

    def test_empty_project(self):
        r = scan(self.root)
        self.assertEqual((r.files, r.errors, r.references), (0, 0, 0))


if __name__ == "__main__":
    unittest.main()
