"""Stage 4: BvA and commentary (scope tests 7 and 8)."""
import unittest

from rolling_forecast.commentary_check import check_comment, check_commentary, figures_in
from rolling_forecast.review import check_comments, line_id, read_rows
from tests.helpers import COMMENTARY, SAMPLE, answer_key, sample_run

NUMERIC = ("actual", "budget", "variance", "variance_at_budget_rate", "variance_fx",
           "actual_local", "budget_local", "variance_local", "variance_local_fx")


class TestBvA(unittest.TestCase):
    """Scope test 7: 77 lines checked, the same 11 flagged, variances and FX parts to the dollar,
    plus each entity's operating income in USD and local currency."""

    @classmethod
    def setUpClass(cls):
        cls.rows = sample_run()["bva"]
        cls.key = answer_key("bva_nov26")

    def test_77_lines_checked_and_11_flagged(self):
        checked = [r for r in self.rows if r["scope"] != "full_year_entity"]
        self.assertEqual(len(checked), 77)
        self.assertEqual(sum(1 for r in self.rows if r["flagged"] == "yes"), 11)

    def test_every_line_matches_to_the_dollar(self):
        mine = {line_id(r): r for r in self.rows}
        self.assertEqual(len(mine), len(self.key))
        for want in self.key:
            got = mine[line_id(want)]
            with self.subTest(line=line_id(want)):
                for col in NUMERIC:
                    if want.get(col, "") != "":
                        self.assertEqual(float(got[col]), float(want[col]), col)
                if want["variance_pct"] != "":
                    self.assertEqual(float(got["variance_pct"]), float(want["variance_pct"]))
                self.assertEqual((got["direction"], got["flagged"]), (want["direction"], want["flagged"]))

    def test_entity_lines_in_local_currency(self):
        mine = {r["level"]: r for r in self.rows if r["scope"] == "full_year_entity"}
        self.assertEqual(mine["UK01"]["currency"], "GBP")
        self.assertEqual(mine["CA01"]["currency"], "CAD")
        self.assertEqual(mine["UK01"]["variance"], mine["UK01"]["variance_at_budget_rate"] + mine["UK01"]["variance_fx"])


class TestCommentary(unittest.TestCase):
    """Scope test 8: the checker fails a wrong figure and passes the approved sample."""

    @classmethod
    def setUpClass(cls):
        r = sample_run()
        cls.bva, cls.walk = r["bva"], r["walk"]
        cls.facts = read_rows(r["out"] / "facts.csv")
        cls.plan = r["plan"]
        cls.comments = read_rows(COMMENTARY)

    def test_approved_sample_passes(self):
        self.assertEqual(check_commentary(self.comments, self.bva, self.walk, self.facts), [])
        self.assertEqual(check_comments(self.comments, self.bva, [], self.plan.inp.notes), [])
        self.assertEqual({c["status"] for c in self.comments}, {"Approved"})

    def test_a_wrong_figure_fails(self):
        bad = [dict(c) for c in self.comments]
        bad[0]["comment"] = bad[0]["comment"].replace("$525,443", "$525,444")
        failed = check_commentary(bad, self.bva, self.walk, self.facts)
        self.assertEqual(failed, [("month:Corporate:4000", ["$525,444"])])

    def test_a_wrong_rounded_figure_fails(self):
        amounts = {1046917.0}
        self.assertEqual(check_comment("C00101 left, $1.05M of ARR", amounts, set()), [])
        self.assertEqual(check_comment("C00101 left, $1.06M of ARR", amounts, set()), ["$1.06M"])

    def test_ids_and_dates_are_not_figures(self):
        figs = figures_in("C00101 (N-01) in US01, Nov-2026, during 2026")
        self.assertEqual(figs, [])

    def test_same_class_as_the_answer_key(self):
        classes = {c["line_id"]: c["class"] for c in self.comments}
        for want in answer_key("bva_nov26"):
            if want["flagged"] == "yes" and want["expected_class"]:
                with self.subTest(line=line_id(want)):
                    self.assertEqual(classes[line_id(want)], want["expected_class"])

    def test_one_comment_per_flagged_line(self):
        missing = [dict(c) for c in self.comments][1:]
        problems = check_comments(missing, self.bva, [], self.plan.inp.notes)
        self.assertTrue(any("needs exactly one comment" in p for p in problems))

    def test_fx_part_stated_on_payroll_lines(self):
        for c in self.comments:
            if c["account"] == "6000":
                self.assertIn(f"${abs(int(c['variance_fx'])):,}", c["comment"])

    def test_drafts_never_reach_the_memo(self):
        memo = (sample_run()["out"] / "forecast_memo.md").read_text(encoding="utf-8")
        self.assertIn("Approved by Demo Reviewer", memo)
        draft = read_rows(SAMPLE / "claude_commentary_draft.csv")
        self.assertEqual({c["status"] for c in draft}, {"Draft"})


if __name__ == "__main__":
    unittest.main()
