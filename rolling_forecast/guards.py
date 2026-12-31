"""Sanity checks the code runs on every new forecast, whatever anyone approved.

Any failure stops the run for a person to look at:
  - ending ARR 12 months out grows by less than -10% or more than 40% from the closed month
  - a department's first-month headcount is below its active roster at the close
  - gross margin over the 12 months leaves 60% to 90%
  - a GL line's total over the shared months moves more than 25% from last month's forecast
    with no approved driver change on that account
"""
from .data import by_department
from .engine import pl_summary

ARR_GROWTH = (-0.10, 0.40)
GROSS_MARGIN = (0.60, 0.90)
MAX_MOVE = 0.25


def sanity_checks(plan, forecast, approved):
    m, inp, out = plan.model, plan.inp, []
    rf = by_department(forecast.usd, m)
    start = sum(plan.start_arr.values())
    end = rf[("CORP", "M_ARR_END")][plan.window[-1]]
    growth = end / start - 1
    out.append(("ARR growth over the 12 months is inside -10% to +40%", ARR_GROWTH[0] <= growth <= ARR_GROWTH[1], f"{growth:+.1%}"))
    low = []
    for dept in ("SALES", "MKT", "CS", "RND", "GA"):
        active = sum(1 for p in inp.people if p["status"] == "Active" and m.dept_of[p["level"]] == dept)
        if rf[(dept, "M_HC_END")][plan.window[0]] < active:
            low.append(dept)
    out.append(("No department's headcount falls below its active roster", not low, ", ".join(low) or "all at or above"))
    pl = pl_summary(forecast.usd, plan.window, m.dept_of)
    gm = pl["gross_profit"] / pl["revenue"]
    out.append(("Gross margin over the 12 months is inside 60% to 90%", GROSS_MARGIN[0] <= gm <= GROSS_MARGIN[1], f"{gm:.1%}"))
    changed_accounts = {r["account"] for rows in approved.values() for r in rows}
    moved = []
    for key, values in forecast.usd.items():
        if m.is_metric(key[1]) or key not in inp.prior:
            continue
        new = sum(values[ym] for ym in plan.shared)
        old = sum(inp.prior[key][ym] for ym in plan.shared)
        if old and abs(new / old - 1) > MAX_MOVE and key[1] not in changed_accounts:
            moved.append(f"{m.name_of[key[0]]} {key[1]} {new / old - 1:+.0%}")
    out.append(("No GL line moves more than 25% from last month's forecast without an approved driver",
                not moved, "; ".join(moved) or "none"))
    return [{"check": c, "pass": "yes" if ok else "no", "note": note} for c, ok, note in out]
