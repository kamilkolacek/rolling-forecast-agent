"""Stage 4: budget vs actuals, with materiality and the FX part of each variance.

Three comparisons against the FY26 Budget, by department across all three entities:
  month       the closed month
  ytd         January to the closed month (ending ARR is a balance, so month only)
  full_year   the FY26 outlook: actuals to the close plus the new forecast's first month, as
              each department's net cost (revenue counts negative)
A line is flagged only when it passes both the dollar and the percent threshold in
materiality.csv. Positive variance means actual above budget; favorable comes from accounts.csv.

FX: UK01 and CA01 payroll is set in GBP and CAD, so part of its USD variance is the rate.
  FX part              = actual local amount x (actual rate - budget rate)
  at budget rates      = variance - FX part
Lines priced in USD (revenue, hosting, vendor bills, rent) have no FX part in USD.
Each entity's operating income is shown for context in USD and local currency, with its FX part.
"""
from .data import DEPT_NAMES, DEPTS, by_department, round_dollars
from .engine import pl_summary

SKIP = {"M_ARR_BEGIN", "M_HC_END", "M_HIRES", "M_RAMPED_AE"}
COLUMNS = ["scope", "level", "account", "account_name", "actual", "budget", "variance", "variance_pct",
           "variance_at_budget_rate", "variance_fx", "direction", "flagged", "currency", "actual_local",
           "budget_local", "variance_local", "variance_local_fx"]


def group_of(account):
    return "Revenue and ARR" if account.startswith("4") or account.startswith("M_ARR") else "Expense"


def passes(materiality, scope, group, variance, base):
    m = materiality[(scope, group)]
    pct = abs(variance) / abs(base) if base else 1.0
    return abs(variance) >= float(m["abs_threshold_usd"]) and pct >= float(m["pct_threshold"])


class BvA:
    def __init__(self, plan, forecast):
        self.plan, self.fc = plan, forecast
        inp, m = plan.inp, plan.model
        self.act, self.bud = by_department(inp.actuals, m), by_department(inp.budget, m)
        self.rf = by_department(forecast.usd, m)
        self.first_fc = [plan.window[0]]
        cur = sorted(m.currency[e] for e in m.local_entities)
        self.budget_rate = {c: inp.fx[(plan.budget["version"], c, plan.year[0])][0] for c in cur}
        self.fx_check_misses = []

    # ---- the FX part of one department line
    def fx_part(self, dept, account, periods, with_forecast=False):
        """(FX part, the same worked month by month) for UK01 + CA01 payroll on a department line."""
        m, inp = self.plan.model, self.plan.inp
        if account not in m.local_priced:
            return 0, 0
        usd = at_budget = by_month = 0.0
        sources = [(inp.actuals_lc, inp.actuals, periods, lambda c, ym: inp.fx[("Actuals", c, ym)][0])]
        if with_forecast:
            sources.append((self.fc.local, self.fc.usd, self.first_fc, lambda c, ym: self.plan.rates[c]))
        for e in m.local_entities:
            key, c = (m.leaf(e, dept), account), m.currency[e]
            br = self.budget_rate[c]
            for local, usd_series, per, rate in sources:
                for ym in per:
                    lc = local.get(key, {}).get(ym, 0.0)
                    usd += usd_series.get(key, {}).get(ym, 0)
                    at_budget += lc * br
                    by_month += lc * (rate(c, ym) - br)
        return round_dollars(usd - at_budget), round_dollars(by_month)

    def rows(self):
        p, m, mat = self.plan, self.plan.model, self.plan.inp.materiality
        out = []
        keys = sorted(set(self.bud) | set(self.act), key=lambda k: (DEPTS.index(k[0]), m.account_order.index(k[1])))
        for dept, account in keys:
            if account in SKIP or (dept, account) not in self.bud:
                continue
            fav_when = m.accounts[account]["favorable_when"]
            for scope, periods in (("month", [p.close]), ("ytd", p.ytd)):
                if account == "M_ARR_END" and scope == "ytd":
                    continue
                a = sum(self.act.get((dept, account), {}).get(ym, 0) for ym in periods)
                b = sum(self.bud[(dept, account)].get(ym, 0) for ym in periods)
                var = a - b
                fx, fx_monthly = self.fx_part(dept, account, periods)
                if abs(fx - fx_monthly) > len(periods):
                    self.fx_check_misses.append((scope, dept, account))
                out.append({"scope": scope, "level": DEPT_NAMES[dept], "account": account,
                            "account_name": m.accounts[account]["account_name"], "actual": a, "budget": b,
                            "variance": var, "variance_pct": round(var / b, 4) if b else "",
                            "variance_at_budget_rate": var - fx, "variance_fx": fx,
                            "direction": ("favorable" if (var > 0) == (fav_when == "higher") else "unfavorable") if var else "",
                            "flagged": "yes" if passes(mat, scope, group_of(account), var, b) else "no"})
        out += self.department_outlook()
        out += self.entity_outlook()
        return out

    def department_outlook(self):
        p, mat, out = self.plan, self.plan.inp.materiality, []
        for dept in DEPTS:
            def net(series, periods):
                return sum((-1 if a.startswith("4") else 1) * sum(v.get(ym, 0) for ym in periods)
                           for (d, a), v in series.items() if d == dept and not a.startswith("M_"))
            a = net(self.act, p.ytd) + net(self.rf, self.first_fc)
            b = net(self.bud, p.year)
            var, fx = a - b, 0
            for account in {acc for (d, acc) in self.act if d == dept and not acc.startswith("M_")}:
                part, monthly = self.fx_part(dept, account, p.ytd, with_forecast=True)
                if abs(part - monthly) > len(p.ytd) + 1:
                    self.fx_check_misses.append(("full_year", dept, account))
                fx += (-1 if account.startswith("4") else 1) * part
            out.append({"scope": "full_year", "level": DEPT_NAMES[dept], "account": "NET",
                        "account_name": "Department net cost (revenue negative)", "actual": a, "budget": b,
                        "variance": var, "variance_pct": round(var / abs(b), 4) if b else "",
                        "variance_at_budget_rate": var - fx, "variance_fx": fx,
                        "direction": "favorable" if var < 0 else "unfavorable",
                        "flagged": "yes" if passes(mat, "full_year", "Department total", var, b) else "no"})
        return out

    def entity_outlook(self):
        """Each entity's FY outlook operating income in USD and local currency (context, no threshold)."""
        p, m, inp, out = self.plan, self.plan.model, self.plan.inp, []
        first = self.first_fc
        for e in m.entities:
            def mine(series):
                return {k: v for k, v in series.items() if m.entity_of[k[0]] == e}

            def oi(series, periods):
                return pl_summary(mine(series), periods, m.dept_of)["operating_income"]
            a = oi(inp.actuals, p.ytd) + oi(self.fc.usd, first)
            b = oi(inp.budget, p.year)
            row = {"scope": "full_year_entity", "level": e, "account": "OPERATING_INCOME", "account_name": "Operating income",
                   "actual": a, "budget": b, "variance": a - b, "variance_pct": round((a - b) / abs(b), 4) if b else "",
                   "variance_at_budget_rate": a - b, "variance_fx": 0, "direction": "favorable" if a > b else "unfavorable",
                   "flagged": "context", "currency": "USD", "actual_local": a, "budget_local": b,
                   "variance_local": a - b, "variance_local_fx": 0}
            if e in m.local_entities:
                c = m.currency[e]
                br = self.budget_rate[c]
                la = oi(inp.actuals_lc, p.ytd) + oi(self.fc.local, first)
                lb = oi(inp.budget_lc, p.year)

                def at_budget_rate(usd, local, periods, to_usd):
                    # payroll from its GBP/CAD amount, every other line from its USD amount, all at the budget rate
                    mixed = {}
                    for k, values in mine(usd).items():
                        if k[1].startswith("M_"):
                            continue
                        if k[1] in m.local_priced:
                            mixed[k] = {ym: local[k][ym] * (br if to_usd else 1) for ym in periods}
                        else:
                            mixed[k] = {ym: values[ym] / (1 if to_usd else br) for ym in periods}
                    return pl_summary(mixed, periods, m.dept_of)["operating_income"]
                a_br = at_budget_rate(inp.actuals, inp.actuals_lc, p.ytd, True) + at_budget_rate(self.fc.usd, self.fc.local, first, True)
                la_br = at_budget_rate(inp.actuals, inp.actuals_lc, p.ytd, False) + at_budget_rate(self.fc.usd, self.fc.local, first, False)
                fx = round_dollars(a - a_br)
                row.update({"variance_at_budget_rate": a - b - fx, "variance_fx": fx, "currency": c,
                            "actual_local": round(la), "budget_local": round(lb), "variance_local": round(la - lb),
                            "variance_local_fx": round(la - la_br)})
            out.append(row)
        return out


def fx_check_row(misses):
    """The tie-out row for the FX split, added to tieout.md."""
    return {"check": "BvA: FX part of every payroll line = UK01 and CA01 actual GBP and CAD x (actual rate - budget rate), within $1 a month",
            "expected": 0, "got": len(misses), "pass": "yes" if not misses else "no", "note": ""}
