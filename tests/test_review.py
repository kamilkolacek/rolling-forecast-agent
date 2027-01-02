"""Stage 3: trailing statistics, Claude's proposals and the approve step (scope tests 2 and 6)."""
import tempfile
import unittest
from pathlib import Path

from rolling_forecast.drivers import DriverSet
from rolling_forecast.plan import RunPlan
from rolling_forecast.review import approve, approved_only, check_decisions, check_proposals, group, read_rows
from rolling_forecast.stats import trailing_stats
from tests.helpers import DECISIONS, SAMPLE, answer_key, read, sample_run

PROPOSALS = SAMPLE / "claude_driver_proposals.csv"


class TestTrailingStats(unittest.TestCase):
    """Scope test 2: statistics match to six decimals, with and without C00101."""

    def test_stats_match_answer_key(self):
        plan = RunPlan("2026-11")
        mine = {r["driver_code"]: r for r in trailing_stats(plan.inp, plan.close, plan.prior_drivers)}
        for want in answer_key("driver_stats"):
            code = want["driver_code"].replace("incl. C00101", "incl. N-01")  # the agent labels one-offs by note
            with self.subTest(driver=code):
                self.assertIn(code, mine)
                self.assertAlmostEqual(mine[code]["trailing_6m"], float(want["trailing_6m"]), places=6)
                self.assertEqual(float(mine[code]["current_value"]), float(want["rf_oct26_value"]))
                if want["reference_value"]:
                    self.assertEqual(float(mine[code]["suggested_value"]), float(want["reference_value"]))

    def test_c00101_is_the_only_one_off(self):
        stats = sample_run()["stats"]
        self.assertEqual([r["one_offs_excluded"] for r in stats if r["one_offs_excluded"]], ["N-01"])


class TestProposals(unittest.TestCase):
    """Scope test 6: four computed changes, three judgment changes, N-02 proposed and rejected, traps unused."""

    @classmethod
    def setUpClass(cls):
        cls.plan = RunPlan("2026-11")
        cls.rows = read_rows(PROPOSALS)
        cls.decided = read_rows(DECISIONS)

    def test_file_passes_the_checks(self):
        problems = check_proposals(self.rows, DriverSet(self.plan.base_rows), self.plan.inp.notes,
                                   self.plan.model.leaves, self.plan.window)
        self.assertEqual(problems, [])

    def test_four_computed_changes_at_the_suggested_values(self):
        suggested = {r["driver_code"]: float(r["suggested_value"]) for r in sample_run()["stats"] if r["suggested_value"] != ""}
        changes = {r["driver_code"]: float(r["new_value"]) for r in self.rows if r["driver_code"] in suggested}
        self.assertEqual(changes, suggested)

    def test_three_judgment_changes_with_note_ids(self):
        by_code = {(r["driver_code"], r["level"], r["account"]): r for r in self.rows}
        self.assertEqual(by_code[("HIRE_DELAY_MONTHS", "RND", "6000")]["note_ids"], "N-03")
        self.assertEqual(by_code[("MKT_WEIGHT_OCT", "", "6400")]["note_ids"], "N-04")
        self.assertEqual(by_code[("MKT_WEIGHT_NOV", "", "6400")]["note_ids"], "N-04")
        reserve = by_code[("FIXED", "US01-GA", "6900")]
        self.assertEqual((reserve["note_ids"], float(reserve["new_value"]), reserve["from_period"], reserve["to_period"]),
                         ("N-06", 364842.0, "Dec-2026", "Dec-2026"))

    def test_n02_is_proposed_but_rejected(self):
        n02 = [r for r in self.decided if "N-02" in r["note_ids"]]
        self.assertTrue(n02)
        self.assertEqual({r["decision"] for r in n02}, {"reject"})
        self.assertEqual(sum(float(r["new_value"]) for r in n02), 477310)

    def test_traps_change_nothing(self):
        used = {n for r in self.rows for n in r["note_ids"].split()}
        self.assertFalse(used & {"N-05", "N-07", "N-08"})

    def test_approved_set_matches_reference_drivers(self):
        mine = sample_run()["drivers"].rows
        want = answer_key("drivers_rf_nov26")
        self.assertEqual(len(mine), len(want))
        for a, b in zip(mine, want):
            with self.subTest(driver=b["driver_code"], level=b["level"]):
                self.assertEqual((a["driver_code"], a["level"], a["account"], a["from_period"], a["to_period"]),
                                 (b["driver_code"], b["level"], b["account"], b["from_period"], b["to_period"]))
                self.assertEqual(float(a["value"]), float(b["value"]))

    def test_every_proposal_has_its_effect(self):
        for pid, items in group(self.rows).items():
            self.assertNotEqual(items[0]["oi_effect_12m"], "", pid)
        self.assertEqual(int(group(self.rows)["P-07"][0]["oi_effect_12m"]), -364842)

    def test_sample_decisions_are_complete(self):
        self.assertEqual(check_decisions(self.decided), [])


class TestApproveStep(unittest.TestCase):
    def setUp(self):
        self.plan = RunPlan("2026-11")
        self.tmp = Path(tempfile.mkdtemp())
        self.rows = read_rows(PROPOSALS)

    def problems(self, rows):
        return check_proposals(rows, DriverSet(self.plan.base_rows), self.plan.inp.notes, self.plan.model.leaves, self.plan.window)

    def test_refuses_without_a_name(self):
        for r in self.rows:
            r["decision"] = "approve"
        with self.assertRaises(ValueError):
            approve(self.rows, [], "  ", "", self.tmp / "d.csv", self.tmp / "log.csv")

    def test_refuses_an_undecided_proposal(self):
        with self.assertRaises(ValueError):
            approve(self.rows, [], "Demo Reviewer", "", self.tmp / "d.csv", self.tmp / "log.csv")

    def test_refuses_a_stale_old_value(self):
        self.rows[0]["old_value"] = "0.007"
        self.assertTrue(any("doesn't match" in p for p in self.problems(self.rows)))

    def test_refuses_an_unknown_note(self):
        self.rows[0]["note_ids"] = "N-99"
        self.assertTrue(any("N-99" in p for p in self.problems(self.rows)))

    def test_logs_every_decision_and_only_approved_reach_the_engine(self):
        for r in self.rows:
            r["decision"] = r["claude_recommends"]
        yes, no = approve(self.rows, [], "Demo Reviewer", "test", self.tmp / "d.csv", self.tmp / "log.csv")
        self.assertEqual((yes, no), (7, 1))
        log = read(self.tmp / "log.csv")
        self.assertEqual(len(log), 8)
        self.assertEqual({x["approved_by"] for x in log}, {"Demo Reviewer"})
        approved = approved_only(read_rows(self.tmp / "d.csv"))
        self.assertNotIn("P-08", approved)
        ds = self.plan.drivers(approved)
        self.assertFalse(any(f["account"] == "M_ARR_NEW" for f in ds.fixed))

    def test_rejecting_everything_leaves_the_rolled_drivers(self):
        for r in self.rows:
            r["decision"] = "reject"
        approve(self.rows, [], "Demo Reviewer", "", self.tmp / "d.csv", self.tmp / "log.csv")
        ds = self.plan.drivers(approved_only(read_rows(self.tmp / "d.csv")))
        self.assertEqual(ds.value("CHURN_RATE"), 0.006)

    def test_decisions_file_needs_a_reviewer(self):
        rows = read_rows(DECISIONS)
        rows[0]["decided_by"] = ""
        self.assertTrue(check_decisions(rows))


class TestFirstRunStops(unittest.TestCase):
    def test_no_decisions_means_stats_only(self):
        from rolling_forecast.__main__ import monthly_run
        tmp = Path(tempfile.mkdtemp())
        code, result = monthly_run("2026-11", tmp, tmp / "none.csv", tmp / "none.csv", quiet=True)
        self.assertEqual(code, 1)
        written = sorted(p.name for p in (tmp / "2026-11").iterdir())
        self.assertEqual(written, ["driver_stats.csv", "tieout.md"])


class TestTieoutCountMatches(unittest.TestCase):
    def test_printed_count_is_the_tieout_file_count(self):
        """The command line and tieout.md report the same tie-out count (66 on the sample)."""
        import contextlib
        import io
        import re
        from rolling_forecast.__main__ import monthly_run
        from tests.helpers import COMMENTARY
        tmp = Path(tempfile.mkdtemp())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code, _ = monthly_run("2026-11", tmp, DECISIONS, COMMENTARY)
        self.assertEqual(code, 0)
        printed = re.search(r"Tie-out: (\d+) of (\d+) checks pass", buf.getvalue())
        in_file = re.search(r"(\d+) of (\d+) checks pass", (tmp / "2026-11" / "tieout.md").read_text())
        self.assertIsNotNone(printed)
        self.assertEqual(printed.groups(), in_file.groups())
        self.assertEqual(printed.groups(), ("66", "66"))
        self.assertEqual(buf.getvalue().count("Tie-out:"), 1)


if __name__ == "__main__":
    unittest.main()
