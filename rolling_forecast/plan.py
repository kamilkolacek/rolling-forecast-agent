"""The monthly run's set-up: which versions, which months, which rates, which drivers.

For a close of Nov-2026 (python3 -m rolling_forecast 2026-11):
  closed month      Nov-2026, the Actuals version's actuals-through month
  budget            FY26 Budget
  prior forecast    the locked forecast whose actuals run to the month before (RF Oct-26)
  new forecast      the writable forecast whose actuals run to the closed month (RF Nov-26)
  window            the 12 months after the close (Dec-2026 to Nov-2027)
  shared months     the months both forecasts cover (Dec-2026 to Oct-2027), for the walk
  rates             the closed month's month-end GBP and CAD rates, held flat
"""
from .data import Inputs, month_label, months, parse_month, shift
from .drivers import DriverSet, check_drivers
from .engine import pl_summary, run
from .fx import forecast_rates
from .review import apply_proposals
from .roll import roll_drivers, starting_arr


class RunPlan:
    def __init__(self, close_text, inp=None):
        self.inp = inp or Inputs()
        m = self.model = self.inp.model
        self.close = parse_month(close_text)
        act = self.inp.version("Actuals")
        if parse_month(act["actuals_through"]) != self.close:
            raise ValueError(f"the actuals run to {act['actuals_through']}, not {month_label(self.close)}")
        forecasts = [v for v in m.versions.values() if v["version_type"] == "Forecast"]
        self.prior = next(v for v in forecasts if v["actuals_through"] and parse_month(v["actuals_through"]) == shift(self.close, -1))
        self.new = next(v for v in forecasts if v["actuals_through"] and parse_month(v["actuals_through"]) == self.close)
        self.budget = next(v for v in m.versions.values() if v["version_type"] == "Plan")
        self.window = months(parse_month(self.new["first_period"]), parse_month(self.new["last_period"]))
        prior_months = months(parse_month(self.prior["first_period"]), parse_month(self.prior["last_period"]))
        self.prior_last = prior_months[-1]
        self.shared = [ym for ym in self.window if ym in prior_months]
        self.year = months((self.close[0], 1), (self.close[0], 12))
        self.ytd = months((self.close[0], 1), self.close)
        self.rates = forecast_rates(self.inp.fx, sorted({m.currency[e] for e in m.local_entities}), self.close)
        self.pay_rates = {e: self.rates[m.currency[e]] for e in m.local_entities}
        self.prior_drivers = DriverSet(self.inp.drivers_prior)
        self.base_rows = roll_drivers(self.inp.drivers_prior, self.close, self.prior_last)
        self.start_arr = starting_arr(self.inp, self.close)

    @property
    def label(self):
        return f"{self.close[0]}-{self.close[1]:02d}"

    def drivers(self, approved):
        """The rolled driver set with the approved proposals applied, checked."""
        ds = DriverSet(apply_proposals(self.base_rows, approved))
        problems = check_drivers(ds, self.model.entities, self.model.leaves)
        if problems:
            raise ValueError("driver set problems: " + "; ".join(problems))
        return ds

    def forecast(self, approved):
        return run(self.model, self.drivers(approved), self.start_arr, self.inp.people,
                   self.window[0], len(self.window), self.pay_rates)

    def operating_income(self, approved):
        fc = self.forecast(approved)
        return pl_summary(fc.usd, self.window, self.model.dept_of)["operating_income"]
