"""Stage 2: the engine, the roll and the walk (scope tests 3, 4 and 5).

Until stage 3's decisions exist, a test could load the reference drivers directly; these tests
also run the engine on data/answer_key_drivers_rf_nov26.csv so stage 2 stands on its own."""
import unittest

from rolling_forecast.data import parse_month
from rolling_forecast.drivers import DriverSet, check_drivers
from rolling_forecast.engine import pl_summary, run, split_whole
from rolling_forecast.plan import RunPlan
from rolling_forecast.roll import roll_drivers
from tests.helpers import answer_key, sample_run
from rolling_forecast.data import DATA_DIR


def reference_forecast():
    plan = RunPlan("2026-11")
    ds = DriverSet.read(DATA_DIR / "answer_key_drivers_rf_nov26.csv")
    return plan, run(plan.model, ds, plan.start_arr, plan.inp.people, plan.window[0], 12, plan.pay_rates)


class TestEngine(unittest.TestCase):
    """Scope test 3: RF Nov-26 to the dollar, local payroll to the cent, and the December backtest."""

    @classmethod
    def setUpClass(cls):
        cls.plan, cls.fc = reference_forecast()
        cls.m = cls.plan.model

    def test_144_lines_by_12_months_to_the_dollar(self):
        key = answer_key("rf_nov26")
        self.assertEqual(len(key), 144)
        self.assertEqual(len(self.fc.usd), 144)
        for row in key:
            k = (self.m.code_of[row["level"]], row["account"])
            for col, v in row.items():
                if col in ("level", "account"):
                    continue
                self.assertEqual(self.fc.usd[k][parse_month(col)], int(v), f"{row['level']} {row['account']} {col}")

    def test_uk_and_canadian_lines_to_the_cent(self):
        n = 0
        for row in answer_key("import_gl"):
            k = (self.m.code_of[row["Level"]], row["Account Code"])
            if not self.m.is_local_gl(*k):
                continue
            for col, v in row.items():
                if col not in ("Level", "Account Code"):
                    self.assertEqual(f"{self.fc.local[k][parse_month(col)]:.2f}", v, f"{row['Level']} {k[1]} {col}")
                    n += 1
        self.assertEqual(n, 62 * 12)

    def test_the_sample_run_gives_the_same_forecast(self):
        fc = sample_run()["forecast"]
        self.assertEqual(fc.usd, self.fc.usd)

    def test_12_month_pl(self):
        pl = pl_summary(self.fc.usd, self.plan.window, self.m.dept_of)
        want = {r["rows"]: int(r["sum_all_cells"]) for r in answer_key("control_totals") if r["file"].startswith("P&L")}
        self.assertEqual(pl, want)

    def test_december_within_half_a_percent_of_northwind(self):
        dec = (2026, 12)
        cons = sum(self.fc.usd[(self.m.leaf(e, "CORP"), "M_ARR_END")][dec] for e in self.m.entities)
        sim = int(self.plan.inp.ref[dec]["arr_end"])
        self.assertLess(abs(cons / sim - 1), 0.005)
        for e in self.m.entities:
            mine = self.fc.usd[(self.m.leaf(e, "CORP"), "M_ARR_END")][dec]
            sim_e = int(self.plan.inp.ref_entity[(dec, e)]["arr_end"])
            with self.subTest(entity=e):
                self.assertLess(abs(mine / sim_e - 1), 0.005)
        for row in answer_key("backtest_dec26"):
            if row["metric"] == "ARR, end of month":
                lvl = "CORP" if row["entity"] == "Consolidated" else self.m.leaf(row["entity"], "CORP")
                got = cons if lvl == "CORP" else self.fc.usd[(lvl, "M_ARR_END")][dec]
                self.assertEqual(got, int(row["rf_nov26_dec_2026"]))

    def test_split_whole_adds_up(self):
        parts = split_whole(1001, [("a", 0.7), ("b", 0.2), ("c", 0.1)])
        self.assertEqual(sum(parts.values()), 1001)
        self.assertEqual(parts, {"a": 701, "b": 200, "c": 100})

    def test_reference_drivers_pass_the_driver_checks(self):
        ds = DriverSet.read(DATA_DIR / "answer_key_drivers_rf_nov26.csv")
        self.assertEqual(check_drivers(ds, self.m.entities, self.m.leaves), [])

    def test_bad_shares_are_caught(self):
        rows = [dict(r) for r in self.plan.inp.drivers_prior]
        for r in rows:
            if r["driver_code"] == "ENTITY_SHARE_SOFTWARE" and r["level"] == "US01":
                r["value"] = "0.8"
        problems = check_drivers(DriverSet(rows), self.m.entities, self.m.leaves)
        self.assertTrue(any("ENTITY_SHARE_SOFTWARE" in p for p in problems))


class TestRoll(unittest.TestCase):
    """Scope test 4: rent and depreciation extend to Nov-2027 in every entity; November-only lines drop."""

    def setUp(self):
        self.plan = RunPlan("2026-11")
        self.rows = roll_drivers(self.plan.inp.drivers_prior, (2026, 11), (2027, 10))

    def test_rent_and_depreciation_reach_nov_2027_in_every_entity(self):
        ds = DriverSet(self.rows)
        for e in ("US01", "UK01", "CA01"):
            for account in ("6500", "6700"):
                with self.subTest(entity=e, account=account):
                    self.assertGreater(ds.scheduled(f"{e}-GA", account, (2027, 11)), 0)
                    self.assertEqual(ds.scheduled(f"{e}-GA", account, (2027, 11)), ds.scheduled(f"{e}-GA", account, (2027, 10)))

    def test_nothing_starts_before_the_window(self):
        for r in self.rows:
            if r["driver_code"] == "FIXED":
                self.assertGreaterEqual(parse_month(r["from_period"]), (2026, 12))

    def test_november_only_lines_drop(self):
        prior = self.plan.inp.drivers_prior + [{"driver_code": "FIXED", "level": "US01-GA", "account": "6900", "value": "1000",
                                                "unit": "USD a month", "from_period": "Nov-2026", "to_period": "Nov-2026", "note": "x"}]
        rolled = roll_drivers(prior, (2026, 11), (2027, 10))
        self.assertFalse(any(r["account"] == "6900" and r["driver_code"] == "FIXED" for r in rolled))

    def test_rolled_fixed_rows_match_the_reference(self):
        want = [(r["level"], r["account"], r["value"], r["from_period"], r["to_period"])
                for r in answer_key("drivers_rf_nov26") if r["driver_code"] == "FIXED" and r["account"] in ("6500", "6700")]
        got = [(r["level"], r["account"], r["value"], r["from_period"], r["to_period"])
               for r in self.rows if r["driver_code"] == "FIXED"]
        self.assertEqual(got, want)


class TestWalk(unittest.TestCase):
    """Scope test 5: the walk matches step by step, FX first, and closes to RF Nov-26."""

    def test_walk_matches_answer_key(self):
        walk = sample_run()["walk"]
        key = answer_key("forecast_walk")
        self.assertEqual(len(walk), len(key))
        for mine, want in zip(walk, key):
            with self.subTest(step=want["step"]):
                for col in ("revenue", "cost_of_revenue", "gross_profit", "opex", "operating_income"):
                    self.assertEqual(mine[col], int(want[col]))
                self.assertEqual(str(mine["change_in_operating_income"]), want["change_in_operating_income"])

    def test_fx_comes_first_and_the_walk_closes(self):
        walk = sample_run()["walk"]
        self.assertTrue(walk[1]["label"].startswith("FX"))
        self.assertEqual(walk[-1]["operating_income"], walk[-2]["operating_income"])
        steps = sum(w["change_in_operating_income"] for w in walk[1:-1])
        self.assertEqual(steps, walk[-1]["change_in_operating_income"])


if __name__ == "__main__":
    unittest.main()
