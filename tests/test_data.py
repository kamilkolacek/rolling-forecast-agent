"""Stage 1: loading and the tie-out (scope test 1), plus the package never reading answer keys."""
import unittest
from pathlib import Path

from rolling_forecast.data import Inputs, month_label, parse_month, round_dollars
from rolling_forecast.tieout import failures, run_tieout
from tests.helpers import answer_key, sample_run

PACKAGE = Path(__file__).resolve().parent.parent / "rolling_forecast"


class TestLoading(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inp = Inputs()

    def test_18_leaf_levels_in_3_entities(self):
        m = self.inp.model
        self.assertEqual(len(m.leaves), 18)
        self.assertEqual(m.entities, ["US01", "UK01", "CA01"])
        self.assertEqual(m.currency, {"US01": "USD", "UK01": "GBP", "CA01": "CAD"})

    def test_exports_have_144_leaf_lines(self):
        for series in (self.inp.actuals, self.inp.budget, self.inp.prior):
            self.assertEqual(len(series), 144)
        for series in (self.inp.actuals_lc, self.inp.budget_lc, self.inp.prior_lc):
            self.assertEqual(len(series), 62)

    def test_personnel_counts(self):
        statuses = [p["status"] for p in self.inp.people]
        self.assertEqual((statuses.count("Active"), statuses.count("Open Req"), statuses.count("Terminated")), (730, 49, 67))

    def test_month_helpers(self):
        self.assertEqual(parse_month("Dec-2026"), (2026, 12))
        self.assertEqual(parse_month("2026-12"), (2026, 12))
        self.assertEqual(month_label((2027, 1)), "Jan-2027")

    def test_rounding_is_half_away_from_zero(self):
        self.assertEqual(round_dollars(2.5), 3)
        self.assertEqual(round_dollars(-2.5), -3)
        self.assertEqual(round_dollars(1.49), 1)


class TestTieout(unittest.TestCase):
    """Scope test 1: all 66 tie-outs pass and match the answer key, check by check."""

    def test_data_checks_match_answer_key(self):
        rows = run_tieout(Inputs(), (2026, 11))
        self.assertEqual(failures(rows), [])
        key = {k["check"]: k for k in answer_key("tieouts")}
        for r in rows:
            with self.subTest(check=r["check"]):
                self.assertIn(r["check"], key)
                self.assertEqual((str(r["expected"]), str(r["got"]), r["note"]),
                                 (key[r["check"]]["expected"], key[r["check"]]["got"], key[r["check"]]["note"]))

    def test_all_66_including_bva_fx_and_walk(self):
        rows = sample_run()["tieout"]
        self.assertEqual(len(rows), 66)
        self.assertEqual(failures(rows), [])
        self.assertEqual({r["check"] for r in rows}, {k["check"] for k in answer_key("tieouts")})

    def test_17_ties_to_the_cash_agent(self):
        rows = [r for r in sample_run()["tieout"] if r["check"].startswith("Northwind")]
        self.assertEqual(len(rows), 17)

    def test_8_currency_checks(self):
        rows = [r for r in sample_run()["tieout"] if r["check"].startswith(("FX", "BvA: FX")) or "GBP and CAD x rate" in r["check"]]
        self.assertEqual(len(rows), 8)

    def test_a_broken_bridge_fails(self):
        inp = Inputs()
        inp.actuals[("UK01-CORP", "M_ARR_NEW")][(2026, 6)] += 1
        names = [r["check"] for r in failures(run_tieout(inp, (2026, 11)))]
        self.assertIn("Actuals UK01: ARR bridge adds up every month", names)


class TestPackageBoundaries(unittest.TestCase):
    def test_package_never_reads_answer_keys(self):
        for path in PACKAGE.glob("*.py"):
            with self.subTest(file=path.name):
                text = path.read_text(encoding="utf-8")
                self.assertNotIn('"answer_key_', text)  # no path to an answer key file
                self.assertNotIn("'answer_key_", text)

    def test_package_never_imports_the_reference_engine(self):
        for path in PACKAGE.glob("*.py"):
            text = path.read_text(encoding="utf-8")
            with self.subTest(file=path.name):
                self.assertNotIn("import rf_engine", text)
                self.assertNotIn("from rf_engine", text)
                self.assertNotIn("tools", [line.split()[1].split(".")[0] for line in text.splitlines()
                                           if line.startswith(("import ", "from "))])


if __name__ == "__main__":
    unittest.main()
