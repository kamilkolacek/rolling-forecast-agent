"""Stage 5: import files, guardrails, CSV safety and the saved sample run (scope tests 9 and 10)."""
import csv
import tempfile
import unittest
from pathlib import Path

from rolling_forecast.import_file import ImportRefused, check_target, verify
from rolling_forecast.safe_csv import safe_cell
from tests.helpers import SAMPLE, answer_key, read, sample_run


class TestImportFiles(unittest.TestCase):
    """Scope test 9: the files, rates and control totals match; leaf levels only; bad writes refused."""

    @classmethod
    def setUpClass(cls):
        r = sample_run()
        cls.out, cls.plan, cls.manifest = r["out"], r["plan"], r["manifest"]

    def test_gl_and_metrics_match_answer_keys(self):
        for name, key in (("import_rf_nov26_gl.csv", "import_gl"), ("import_rf_nov26_metrics.csv", "import_metrics")):
            with self.subTest(file=name):
                self.assertEqual(read(self.out / name), answer_key(key))

    def test_fx_rates_match(self):
        mine = read(self.out / "import_rf_nov26_fx_rates.csv")
        want = answer_key("import_fx_rates")
        self.assertEqual([(r["Currency"], r["Period"], float(r["Rate Average"]), float(r["Rate End"])) for r in mine],
                         [(r["Currency"], r["Period"], float(r["Rate Average"]), float(r["Rate End"])) for r in want])

    def test_control_totals_by_currency(self):
        mine = {(c["file"], str(c["rows"])): c for c in self.manifest["control_totals"]}
        for want in answer_key("control_totals"):
            with self.subTest(file=want["file"], rows=want["rows"]):
                got = mine[(want["file"], want["rows"])]
                self.assertAlmostEqual(float(got["sum_all_cells"]), float(want["sum_all_cells"]), places=6)

    def test_manifest_contents(self):
        m = self.manifest
        self.assertEqual((m["target_version"], m["actuals_through"]), ("RF Nov-26", "Nov-2026"))
        self.assertEqual(m["periods"][0], "Dec-2026")
        self.assertEqual(m["periods"][-1], "Nov-2027")
        self.assertEqual(m["row_counts"]["import_rf_nov26_gl.csv"], 93)
        self.assertEqual(m["row_counts"]["import_rf_nov26_metrics.csv"], 51)
        self.assertEqual(len(m["sha256"]), 4)
        self.assertEqual(len(m["approval_ids"]), 8 + 11)
        self.assertFalse(m["loaded_by_agent"])

    def test_every_row_is_a_leaf_level(self):
        leaves = {self.plan.model.name_of[l] for l in self.plan.model.leaves}
        for name in ("import_rf_nov26_gl.csv", "import_rf_nov26_metrics.csv"):
            for r in read(self.out / name):
                self.assertIn(r["Level"], leaves)

    def test_locked_version_refused(self):
        with self.assertRaises(ImportRefused):
            check_target(self.plan.prior, self.plan.window)

    def test_actual_months_refused(self):
        with self.assertRaises(ImportRefused):
            check_target(self.plan.new, [(2026, 11)] + self.plan.window)

    def test_round_trip_passes_on_the_same_files(self):
        files = [self.out / "import_rf_nov26_gl.csv", self.out / "import_rf_nov26_metrics.csv"]
        self.assertEqual(verify(self.manifest, files, self.plan.model), [])

    def test_round_trip_fails_on_a_changed_cell(self):
        tmp = Path(tempfile.mkdtemp())
        rows = read(self.out / "import_rf_nov26_gl.csv")
        rows[0]["Dec-2026"] = str(int(rows[0]["Dec-2026"]) + 1)
        with open(tmp / "gl.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        diffs = verify(self.manifest, [tmp / "gl.csv", self.out / "import_rf_nov26_metrics.csv"], self.plan.model)
        self.assertTrue(any("GL USD" in d for d in diffs))


class TestCsvSafety(unittest.TestCase):
    """Scope test 10: every CSV cell that starts with =, +, - or @ is escaped."""

    def test_formulas_are_escaped(self):
        for text in ("=HYPERLINK(\"x\")", "+1+1", "-cmd", "@SUM(A1)", "\u22121"):
            self.assertTrue(safe_cell(text).startswith("'"), text)

    def test_numbers_stay_numbers(self):
        self.assertEqual(safe_cell("-525443"), "-525443")
        self.assertEqual(safe_cell(-525443), -525443)

    def test_no_output_csv_has_an_unescaped_formula(self):
        for path in sample_run()["out"].glob("*.csv"):
            with open(path, newline="", encoding="utf-8") as f:
                for row in csv.reader(f):
                    for cell in row:
                        if cell[:1] in ("=", "+", "-", "@", "\u2212"):
                            float(cell)  # only a number may start that way

    def test_a_hostile_note_is_escaped_in_the_output(self):
        from rolling_forecast.review import write_rows
        tmp = Path(tempfile.mkdtemp())
        write_rows(tmp / "x.csv", [{"note": "=HYPERLINK(\"http://example.com\")"}], ["note"])
        self.assertTrue(read(tmp / "x.csv")[0]["note"].startswith("'="))


class TestSavedSampleRun(unittest.TestCase):
    """The committed examples/sample-run/2026-11/ matches a fresh run (run_log has times, so it is skipped)."""

    def test_saved_files_match_a_fresh_run(self):
        fresh, saved = sample_run()["out"], SAMPLE / "2026-11"
        names = sorted(p.name for p in saved.iterdir())
        self.assertEqual(names, sorted(p.name for p in fresh.iterdir()))
        for name in names:
            if name == "run_log.csv":
                continue
            with self.subTest(file=name):
                self.assertEqual((saved / name).read_text(encoding="utf-8"), (fresh / name).read_text(encoding="utf-8"))

    def test_memo_has_the_headline(self):
        memo = (sample_run()["out"] / "forecast_memo.md").read_text(encoding="utf-8")
        self.assertIn("revenue $276.69M, operating income $50.17M, ending ARR $296.84M", memo)
        self.assertIn("-$215,868", memo)


if __name__ == "__main__":
    unittest.main()
