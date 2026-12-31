"""Stage 1: check the data before anything is forecast.

Four groups of checks, each a row with what was expected and what the data gives:
  1. ARR bridges add up, roll month to month, and revenue = average ARR / 12, for every
     version, consolidated and by entity.
  2. The November actuals tie to the personnel sheet (salaries, headcount, ramped AEs).
  3. The actuals tie to the cash forecast agent's Northwind data (northwind_reference_*.csv).
  4. Currency: rates tie to the cash agent's daily table, and GBP or CAD x rate = USD on
     every UK01 and CA01 GL line.
The run stops if any check fails. Results go to output/<month>/tieout.md.
"""
from .data import by_department, gap, month_label, months, round_dollars, shift


def _check(rows, name, expected, got, note=""):
    rows.append({"check": name, "expected": expected, "got": got,
                 "pass": "yes" if expected == got else "no", "note": note})


def bridge_checks(rows, label, series, periods, corp, revenue_too):
    """ARR bridge, roll-forward and (per entity) revenue checks for one version."""
    def g(acc, ym):
        return series[(corp, acc)][ym]
    bad_bridge = bad_roll = bad_rev = 0
    for i, ym in enumerate(periods):
        end = g("M_ARR_BEGIN", ym) + g("M_ARR_NEW", ym) + g("M_ARR_EXPANSION", ym) \
            - g("M_ARR_CONTRACTION", ym) - g("M_ARR_CHURN", ym)
        bad_bridge += end != g("M_ARR_END", ym)
        if i:
            bad_roll += g("M_ARR_BEGIN", ym) != g("M_ARR_END", periods[i - 1])
        if revenue_too:
            bad_rev += round_dollars((g("M_ARR_BEGIN", ym) + g("M_ARR_END", ym)) / 24) != g("4000", ym)
    _check(rows, f"{label}: ARR bridge adds up every month", 0, bad_bridge)
    _check(rows, f"{label}: beginning ARR = prior month ending ARR", 0, bad_roll)
    if revenue_too:
        _check(rows, f"{label}: subscription revenue = average ARR / 12", 0, bad_rev)


def run_tieout(inp, close):
    """All data checks for the month that just closed, e.g. close = (2026, 11)."""
    m, rows = inp.model, []
    act, bud, pri = inp.actuals, inp.budget, inp.prior
    act_d, bud_d, pri_d = (by_department(x, m) for x in (act, bud, pri))
    act_months = months(min(next(iter(act.values()))), close)
    year = months((close[0], 1), (close[0], 12))
    pri_months = sorted(next(iter(pri.values())))

    # ---- 1. ARR bridges, consolidated then by entity
    versions = [("Actuals", act, act_d, act_months), ("FY26 Budget", bud, bud_d, year), ("RF Oct-26", pri, pri_d, pri_months)]
    for label, _leaf, dept, per in versions:
        bridge_checks(rows, label, dept, per, "CORP", revenue_too=False)
    for label, leaf, _dept, per in versions:
        for e in m.entities:
            bridge_checks(rows, f"{label} {e}", leaf, per, m.leaf(e, "CORP"), revenue_too=True)
    prior_close = shift(pri_months[0], -1)
    _check(rows, f"RF Oct-26 starts from {month_label(prior_close)} actual ending ARR",
           act_d[("CORP", "M_ARR_END")][prior_close], pri_d[("CORP", "M_ARR_BEGIN")][pri_months[0]])
    _check(rows, f"FY26 Budget starts from {month_label(shift(year[0], -1))} actual ending ARR",
           act_d[("CORP", "M_ARR_END")][shift(year[0], -1)], bud_d[("CORP", "M_ARR_BEGIN")][year[0]])

    # ---- 2. personnel
    first_day = f"{close[0]}-{close[1]:02d}-01"
    next_first = "%d-%02d-01" % shift(close, 1)
    active = [p for p in inp.people if p["status"] == "Active"]
    reqs = [p for p in inp.people if p["status"] == "Open Req"]
    paid = active + [p for p in inp.people if p["status"] == "Terminated" and p["end"] >= first_day]
    people_leaves = [m.leaf(e, d) for e in m.entities for d in ("SALES", "MKT", "CS", "RND", "GA")]
    sal_ok = hc_ok = 0
    for lv in people_leaves:
        annual = sum(p["salary"] for p in paid if p["level"] == lv)
        if m.is_local_gl(lv, "6000"):  # GBP or CAD to the cent; USD at the month's average rate
            local = round(annual / 12, 2)
            rate = inp.fx[("Actuals", m.currency_of(lv), close)][0]
            sal_ok += inp.actuals_lc[(lv, "6000")][close] == local and act[(lv, "6000")][close] == round_dollars(local * rate)
        else:
            sal_ok += act[(lv, "6000")][close] == round_dollars(annual / 12)
        hc_ok += act[(lv, "M_HC_END")][close] == sum(1 for p in active if p["level"] == lv)
    mon = month_label(close)
    _check(rows, f"{mon} salaries tie to personnel (incl. {mon[:3]} leavers), every entity-department level", len(people_leaves), sal_ok)
    _check(rows, f"{mon} headcount ties to personnel, every entity-department level", len(people_leaves), hc_ok)
    _check(rows, "Every position's entity matches its level, and its salary currency is the entity's", len(inp.people),
           sum(1 for p in inp.people if p["level"].startswith(p["entity"] + "-") and p["currency"] == m.currency[p["entity"]]))
    ramped = sum(1 for p in active if p["role"] == "AE" and gap((int(p["start"][:4]), int(p["start"][5:7])), close) >= 3)
    _check(rows, f"{mon} ramped AEs tie to personnel", act_d[("SALES", "M_RAMPED_AE")][close], ramped)
    _check(rows, f"Open requisitions all start inside the new forecast window ({month_label(shift(close, 1))} or later)",
           len(reqs), sum(1 for q in reqs if q["start"] >= next_first))

    # ---- 3. the cash forecast agent's Northwind data
    ref, n = inp.ref, len(act_months)

    def refv(ym, key):
        return int(ref[ym][key])

    def people_sum(acc, ym):
        return sum(act_d.get((d, acc), {}).get(ym, 0) for d in ("SALES", "MKT", "CS", "RND", "GA"))

    cash_ties = [
        ("ARR at the start of each month = cash agent arr_monthly", lambda ym: act_d[("CORP", "M_ARR_BEGIN")][ym] == refv(ym, "arr_begin")),
        ("ARR at the end of each month = cash agent arr_monthly", lambda ym: act_d[("CORP", "M_ARR_END")][ym] == refv(ym, "arr_end")),
        ("New logo, expansion, contraction = cash agent contracts", lambda ym: all(
            act_d[("CORP", a)][ym] == refv(ym, k) for a, k in (("M_ARR_NEW", "arr_new"), ("M_ARR_EXPANSION", "arr_expansion"),
                                                               ("M_ARR_CONTRACTION", "arr_contraction")))),
        ("Churn = cash agent contracts, within $2 of rounding", lambda ym: abs(act_d[("CORP", "M_ARR_CHURN")][ym] - refv(ym, "arr_churn")) <= 2),
        ("Cloud hosting = cash agent hosting bills less the January commit prepay",
         lambda ym: act_d[("CORP", "5000")][ym] == refv(ym, "cloud_hosting_bills") - refv(ym, "cloud_commit_prepay")),
        ("Commissions = 10% of cash agent bookings", lambda ym: act_d[("SALES", "6020")][ym] == refv(ym, "commissions_paid_next_month")),
        ("Software, all departments = cash agent software bills", lambda ym: people_sum("6200", ym) == refv(ym, "software_bills")),
        ("Marketing programs = cash agent marketing bills", lambda ym: act_d[("MKT", "6400")][ym] == refv(ym, "marketing_bills")),
        ("Other operating expenses, all departments = cash agent other AP bills", lambda ym: people_sum("6900", ym) == refv(ym, "other_ap_bills")),
        ("Rent = cash agent rent bills", lambda ym: act_d[("GA", "6500")][ym] == refv(ym, "rent_bills")),
    ]
    for name, ok in cash_ties:
        _check(rows, f"Northwind: {name}", n, sum(1 for ym in act_months if ok(ym)), f"months that tie, of {n}")
    for e in m.entities:
        c, ga, mk = m.leaf(e, "CORP"), m.leaf(e, "GA"), m.leaf(e, "MKT")

        def near(series_key, ym, field):
            return abs(act[series_key][ym] - int(inp.ref_entity[(ym, e)][field])) <= 2
        _check(rows, f"Northwind {e}: ARR at the start and end of each month = cash agent contracts (within $2 of rounding)", n,
               sum(1 for ym in act_months if near((c, "M_ARR_BEGIN"), ym, "arr_begin") and near((c, "M_ARR_END"), ym, "arr_end")),
               f"months that tie, of {n}")
        _check(rows, f"Northwind {e}: rent and marketing = cash agent bills for the entity", n,
               sum(1 for ym in act_months if near((ga, "6500"), ym, "rent_bills") and near((mk, "6400"), ym, "marketing_bills")),
               f"months that tie, of {n}")
    # payroll: the cash agent sets payroll at 48% of ARR including 8% taxes; this sample adds a 6% bonus
    ytd = months((close[0], 1), close)
    payroll = sum(people_sum(a, ym) for a in ("6000", "6010", "6030") for ym in ytd)
    cash_payroll = sum(refv(ym, "arr_begin") * 0.48 / 1.08 / 12 * 1.14 for ym in ytd)
    diff = payroll / cash_payroll - 1
    _check(rows, "Northwind: FY26 YTD payroll cost within 2% of the cash agent's 48% of ARR (plus 6% bonus)", "yes",
           "yes" if abs(diff) <= 0.02 else "no",
           f"roster-based payroll {payroll:,} vs {round_dollars(cash_payroll):,} ({diff:+.2%})")

    # ---- 4. currency
    for cur in sorted({m.currency[e] for e in m.local_entities}):
        _check(rows, f"FX {cur}: Actuals average and month-end rates = cash agent daily FX table", n,
               sum(1 for ym in act_months if inp.fx[("Actuals", cur, ym)] == inp.ref_fx[(ym, cur)]), f"months that tie, of {n}")
    local_curs = [m.currency[e] for e in m.local_entities]
    budget_set = (shift(year[0], -3))  # the budget rate is the average for October of the year before
    _check(rows, "FX: FY26 Budget rate = Oct-2025 average rate, held flat all year", 12 * len(local_curs),
           sum(1 for c in local_curs for ym in year
               if inp.fx[("FY26 Budget", c, ym)] == (inp.ref_fx[(budget_set, c)][0],) * 2))
    _check(rows, "FX: RF Oct-26 rate = Oct-2026 month-end rate, held flat", 12 * len(local_curs),
           sum(1 for c in local_curs for ym in pri_months
               if inp.fx[("RF Oct-26", c, ym)] == (inp.ref_fx[(prior_close, c)][1],) * 2))
    for label, usd, local, per in (("Actuals", act, inp.actuals_lc, act_months), ("FY26 Budget", bud, inp.budget_lc, year),
                                   ("RF Oct-26", pri, inp.prior_lc, pri_months)):
        lines = [k for k in usd if m.is_local_gl(*k)]
        ok = sum(1 for k in lines if k in local for ym in per
                 if round_dollars(local[k][ym] * inp.fx[(label, m.currency_of(k[0]), ym)][0]) == usd[k][ym])
        _check(rows, f"{label}: UK01 and CA01 GL lines in GBP and CAD x rate = USD export, every line and month",
               len(lines) * len(per), ok, f"{len(lines)} lines x {len(per)} months")
    return rows


def failures(rows):
    return [r for r in rows if r["pass"] != "yes"]


def tieout_markdown(rows, title):
    lines = [f"# {title}", "", f"{len(rows) - len(failures(rows))} of {len(rows)} checks pass.", "",
             "| Check | Expected | Got | Result | Note |", "|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['check']} | {r['expected']} | {r['got']} | {'PASS' if r['pass'] == 'yes' else 'FAIL'} | {r['note']} |")
    return "\n".join(lines) + "\n"
