"""Reference calculation for the rolling forecast agent's sample data (Northwind Cloud, Inc.).

Reads only data/ and writes the answer keys the agent's tests compare against:
  answer_key_tieouts.csv            every data tie-out, with pass/fail, including the ties to the
                                    cash forecast agent's Northwind data (northwind_reference_monthly.csv)
  answer_key_driver_stats.csv       trailing six-month driver statistics (Jun-2026 to Nov-2026)
  answer_key_drivers_rf_nov26.csv   the reference driver set for RF Nov-26 (Oct drivers + the approved changes)
  answer_key_rf_nov26.csv           RF Nov-26, Dec-2026 to Nov-2027, by level and account
  answer_key_bva_nov26.csv          BvA lines for Nov-2026, YTD and the FY26 outlook, with materiality flags
  answer_key_forecast_walk.csv      RF Oct-26 to RF Nov-26, operating income, 11 shared months
  answer_key_import_gl.csv          the Adaptive-style import rows for the GL standard sheet
  answer_key_import_metrics.csv     the same for the metrics sheet
  answer_key_control_totals.csv     control totals the import manifest must carry, by currency
  answer_key_import_fx_rates.csv    the RF Nov-26 exchange rates the agent loads with the forecast
UK01 and CA01 GL lines also come in GBP and CAD (adaptive_export_*_local.csv, rates in fx_rates.csv).

    python3 tools/reference_calc.py
"""
from __future__ import annotations

import csv
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(__file__))
from rf_engine import (DEPTS, ENTITIES, MONTHS, PEOPLE_LEVELS, Drivers, add_months, forecast, label,  # noqa: E402
                       leaf, months_between, parse_label, period_range, r)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")


def rows(name):
    with open(os.path.join(DATA, name), newline="") as f:
        return list(csv.DictReader(f))


LEVELS = rows("levels.csv")
CODE = {l["level_name"]: l["level_code"] for l in LEVELS}
LEAF_NAME = {l["level_code"]: l["level_name"] for l in LEVELS}
DEPT_OF = {l["level_code"]: l["department"] for l in LEVELS if l["department"]}
LEAF_ORDER = [l["level_code"] for l in LEVELS if l["department"]]
DEPT_NAMES = {"CORP": "Corporate", "SALES": "Sales", "MKT": "Marketing", "CS": "Customer Success", "RND": "R&D", "GA": "G&A"}
NAME = dict(DEPT_NAMES)  # BvA and stats work on departments consolidated across entities
ACCTS = {a["account_code"]: a for a in rows("accounts.csv")}
ACC_ORDER = list(ACCTS)
LEVEL_ORDER = list(DEPTS)


def load_export(name):
    out = {}
    for row in rows(name):
        key = (CODE[row["Level"]], row["Account Code"])
        out[key] = {parse_label(k): int(v) for k, v in row.items() if k not in ("Version", "Level", "Account Code", "Account Name")}
    return out


def cons(d):
    """Consolidate leaf levels (entity-department) to departments."""
    out = {}
    for (lvl, acc), series in d.items():
        tgt = out.setdefault((DEPT_OF[lvl], acc), {})
        for p, v in series.items():
            tgt[p] = tgt.get(p, 0) + v
    return out


ACT_L = load_export("adaptive_export_actuals.csv")
BUD_L = load_export("adaptive_export_budget_fy26.csv")
RFO_L = load_export("adaptive_export_rf_oct26.csv")
ACT, BUD, RFO = cons(ACT_L), cons(BUD_L), cons(RFO_L)


def load_local(name):
    out = {}
    for row in rows(name):
        out[(CODE[row["Level"]], row["Account Code"])] = {parse_label(k): float(v) for k, v in row.items()
                                                         if k not in ("Version", "Level", "Currency", "Account Code", "Account Name")}
    return out


ENT_CCY = {e["entity"]: e["currency"] for e in rows("entities.csv")}
LOCAL_ENT = [e for e in ENTITIES if ENT_CCY[e] != "USD"]
ACT_LC, BUD_LC, RFO_LC = (load_local(f"adaptive_export_{n}_local.csv") for n in ("actuals", "budget_fy26", "rf_oct26"))
FX = {(row["version"], row["currency"], parse_label(row["period"])): (float(row["rate_average"]), float(row["rate_end"]))
      for row in rows("fx_rates.csv")}


def ccy_of(lvl):
    return ENT_CCY[lvl.split("-")[0]]


def is_local_gl(lvl, acc):
    return lvl.split("-")[0] in LOCAL_ENT and not acc.startswith("M_")


LOCAL_PRICED = {a for a, x in ACCTS.items() if x["uk_ca_priced_in"] == "local currency"}  # UK01 and CA01 payroll
NOV = (2026, 11)
YTD = period_range((2026, 1), NOV)
FY = period_range((2026, 1), (2026, 12))
RF_MONTHS = period_range((2026, 12), (2027, 11))
SHARED = period_range((2026, 12), (2027, 10))

tie = []


def check(name, expected, got, note=""):
    tie.append({"check": name, "expected": expected, "got": got, "pass": "yes" if expected == got else "no", "note": note})


# ---------------------------------------------------------------- 1. tie-outs
SETS = [("Actuals", ACT, period_range((2025, 1), NOV)), ("FY26 Budget", BUD, FY), ("RF Oct-26", RFO, period_range(NOV, (2027, 10)))]
for name_, dl, per in [("Actuals", ACT_L, SETS[0][2]), ("FY26 Budget", BUD_L, FY), ("RF Oct-26", RFO_L, SETS[2][2])]:
    for e in ENTITIES:
        SETS.append((f"{name_} {e}", {("CORP", a): v for (l, a), v in dl.items() if l == leaf(e, "CORP")}, per))
for label_, d, periods in SETS:
    is_entity = label_.split(" ")[-1] in ENTITIES
    bad_bridge = bad_roll = bad_rev = 0
    for i, p in enumerate(periods):
        g = lambda a: d[("CORP", a)][p]  # noqa: E731
        if g("M_ARR_BEGIN") + g("M_ARR_NEW") + g("M_ARR_EXPANSION") - g("M_ARR_CONTRACTION") - g("M_ARR_CHURN") != g("M_ARR_END"):
            bad_bridge += 1
        if i and d[("CORP", "M_ARR_BEGIN")][p] != d[("CORP", "M_ARR_END")][periods[i - 1]]:
            bad_roll += 1
        if is_entity and r((g("M_ARR_BEGIN") + g("M_ARR_END")) / 24) != g("4000"):
            bad_rev += 1
    check(f"{label_}: ARR bridge adds up every month", 0, bad_bridge)
    check(f"{label_}: beginning ARR = prior month ending ARR", 0, bad_roll)
    if is_entity:  # revenue is calculated per entity; the consolidated figure is their sum
        check(f"{label_}: subscription revenue = average ARR / 12", 0, bad_rev)

check("RF Oct-26 starts from Oct-2026 actual ending ARR", ACT[("CORP", "M_ARR_END")][(2026, 10)], RFO[("CORP", "M_ARR_BEGIN")][NOV])
check("FY26 Budget starts from Dec-2025 actual ending ARR", ACT[("CORP", "M_ARR_END")][(2025, 12)], BUD[("CORP", "M_ARR_BEGIN")][(2026, 1)])

people = rows("adaptive_export_personnel.csv")
active = [p for p in people if p["Status"] == "Active"]
reqs = [p for p in people if p["Status"] == "Open Req"]
on_payroll_nov = active + [p for p in people if p["Status"] == "Terminated" and p["End Date"] >= "2026-11-01"]
people_leaves = [leaf(e, d) for e in ENTITIES for d in PEOPLE_LEVELS]
sal_ok = hc_ok = 0
for lv in people_leaves:
    mine = [p for p in active if CODE[p["Level"]] == lv]
    paid = [p for p in on_payroll_nov if CODE[p["Level"]] == lv]
    if lv.split("-")[0] in LOCAL_ENT:  # salaries in GBP or CAD: local ties to the cent, USD at the November average rate
        sal_lc = round(sum(int(p["Annual Salary"]) for p in paid) / 12, 2)
        sal_ok += ACT_LC[(lv, "6000")][NOV] == sal_lc and \
            ACT_L[(lv, "6000")][NOV] == r(sal_lc * FX[("Actuals", ccy_of(lv), NOV)][0])
    else:
        sal_ok += ACT_L[(lv, "6000")][NOV] == r(sum(int(p["Annual Salary"]) for p in paid) / 12)
    hc_ok += ACT_L[(lv, "M_HC_END")][NOV] == len(mine)
check("Nov-2026 salaries tie to personnel (incl. Nov leavers), every entity-department level", len(people_leaves), sal_ok)
check("Nov-2026 headcount ties to personnel, every entity-department level", len(people_leaves), hc_ok)
check("Every position's entity matches its level, and its salary currency is the entity's", len(people),
      sum(1 for p in people if CODE[p["Level"]].startswith(p["Entity"] + "-") and p["Salary Currency"] == ENT_CCY[p["Entity"]]))
ramped = sum(1 for p in active if p["Role Group"] == "AE"
             and months_between((int(p["Start Date"][:4]), int(p["Start Date"][5:7])), NOV) >= 3)
check("Nov-2026 ramped AEs tie to personnel", ACT[("SALES", "M_RAMPED_AE")][NOV], ramped)
check("Open requisitions all start inside the new forecast window (Dec-2026 or later)", len(reqs), sum(1 for q in reqs if q["Start Date"] >= "2026-12-01"))

# ties to the cash forecast agent's Northwind data, every actual month
REF = {}
for row_ in rows("northwind_reference_monthly.csv"):
    REF[(int(row_["month"][:4]), int(row_["month"][5:]))] = {k: v for k, v in row_.items()}
ACT_MONTHS = period_range((2025, 1), NOV)


def ref(p, k):
    return int(REF[p][k])


def lvl_sum(acc, p):
    return sum(ACT.get((l, acc), {}).get(p, 0) for l in PEOPLE_LEVELS)


for name_, fn in (
    ("ARR at the start of each month = cash agent arr_monthly", lambda p: ACT[("CORP", "M_ARR_BEGIN")][p] == ref(p, "arr_begin")),
    ("ARR at the end of each month = cash agent arr_monthly", lambda p: ACT[("CORP", "M_ARR_END")][p] == ref(p, "arr_end")),
    ("New logo, expansion, contraction = cash agent contracts", lambda p: all(ACT[("CORP", a)][p] == ref(p, k) for a, k in (
        ("M_ARR_NEW", "arr_new"), ("M_ARR_EXPANSION", "arr_expansion"), ("M_ARR_CONTRACTION", "arr_contraction")))),
    ("Churn = cash agent contracts, within $2 of rounding", lambda p: abs(ACT[("CORP", "M_ARR_CHURN")][p] - ref(p, "arr_churn")) <= 2),
    ("Cloud hosting = cash agent hosting bills less the January commit prepay", lambda p: ACT[("CORP", "5000")][p] == ref(p, "cloud_hosting_bills") - ref(p, "cloud_commit_prepay")),
    ("Commissions = 10% of cash agent bookings", lambda p: ACT[("SALES", "6020")][p] == ref(p, "commissions_paid_next_month")),
    ("Software, all departments = cash agent software bills", lambda p: lvl_sum("6200", p) == ref(p, "software_bills")),
    ("Marketing programs = cash agent marketing bills", lambda p: ACT[("MKT", "6400")][p] == ref(p, "marketing_bills")),
    ("Other operating expenses, all departments = cash agent other AP bills", lambda p: lvl_sum("6900", p) == ref(p, "other_ap_bills")),
    ("Rent = cash agent rent bills", lambda p: ACT[("GA", "6500")][p] == ref(p, "rent_bills")),
):
    check(f"Northwind: {name_}", len(ACT_MONTHS), sum(1 for p in ACT_MONTHS if fn(p)), "months that tie, of 23")
REF_E = {}
for row_ in rows("northwind_reference_by_entity.csv"):
    REF_E[((int(row_["month"][:4]), int(row_["month"][5:])), row_["entity"])] = row_
for e in ENTITIES:
    c = leaf(e, "CORP")
    check(f"Northwind {e}: ARR at the start and end of each month = cash agent contracts (within $2 of rounding)", len(ACT_MONTHS),
          sum(1 for p in ACT_MONTHS if abs(ACT_L[(c, "M_ARR_BEGIN")][p] - int(REF_E[(p, e)]["arr_begin"])) <= 2
              and abs(ACT_L[(c, "M_ARR_END")][p] - int(REF_E[(p, e)]["arr_end"])) <= 2), "months that tie, of 23")
    check(f"Northwind {e}: rent and marketing = cash agent bills for the entity", len(ACT_MONTHS),
          sum(1 for p in ACT_MONTHS if abs(ACT_L[(leaf(e, "GA"), "6500")][p] - int(REF_E[(p, e)]["rent_bills"])) <= 2
              and abs(ACT_L[(leaf(e, "MKT"), "6400")][p] - int(REF_E[(p, e)]["marketing_bills"])) <= 2), "months that tie, of 23")
pay = sum(lvl_sum("6000", p) + lvl_sum("6010", p) + lvl_sum("6030", p) for p in YTD)
pay_ref = sum(int(REF[p]["arr_begin"]) * 0.48 / 1.08 / 12 * 1.14 for p in YTD)
gap = pay / pay_ref - 1
check("Northwind: FY26 YTD payroll cost within 2% of the cash agent's 48% of ARR (plus 6% bonus)", "yes", "yes" if abs(gap) <= 0.02 else "no",
      f"roster-based payroll {pay:,} vs {r(pay_ref):,} ({gap:+.2%})")

# local currency: rates tie to the cash agent's daily FX table, and local x rate = USD on every UK01 and CA01 GL line
FXREF = {(parse_label(label((int(x["month"][:4]), int(x["month"][5:])))), x["currency"]): (float(x["rate_average"]), float(x["rate_end"]))
         for x in rows("northwind_reference_fx.csv")}
for c in sorted({ENT_CCY[e] for e in LOCAL_ENT}):
    check(f"FX {c}: Actuals average and month-end rates = cash agent daily FX table", len(ACT_MONTHS),
          sum(1 for p in ACT_MONTHS if FX[("Actuals", c, p)] == FXREF[(p, c)]), "months that tie, of 23")
check("FX: FY26 Budget rate = Oct-2025 average rate, held flat all year", 12 * len(LOCAL_ENT),
      sum(1 for e in LOCAL_ENT for p in FY if FX[("FY26 Budget", ENT_CCY[e], p)] == (FXREF[((2025, 10), ENT_CCY[e])][0],) * 2))
check("FX: RF Oct-26 rate = Oct-2026 month-end rate, held flat", 12 * len(LOCAL_ENT),
      sum(1 for e in LOCAL_ENT for p in period_range(NOV, (2027, 10)) if FX[("RF Oct-26", ENT_CCY[e], p)] == (FXREF[((2026, 10), ENT_CCY[e])][1],) * 2))
for vname, usd, loc, per in (("Actuals", ACT_L, ACT_LC, period_range((2025, 1), NOV)), ("FY26 Budget", BUD_L, BUD_LC, FY),
                             ("RF Oct-26", RFO_L, RFO_LC, period_range(NOV, (2027, 10)))):
    keys = [k for k in usd if is_local_gl(*k)]
    ok = sum(1 for k in keys if k in loc for p in per if r(loc[k][p] * FX[(vname, ccy_of(k[0]), p)][0]) == usd[k][p])
    check(f"{vname}: UK01 and CA01 GL lines in GBP and CAD x rate = USD export, every line and month", len(keys) * len(per), ok,
          f"{len(keys)} lines x {len(per)} months")

# ---------------------------------------------------------------- 2. trailing driver stats
TRAIL = period_range((2026, 6), NOV)
ONE_OFF_CHURN = {NOV: 1046917}  # owner note N-01, customer C00101
OCT_DRIVERS = Drivers.from_csv(os.path.join(DATA, "drivers_rf_oct26.csv"))
stats = []


def rate(acc, p, adj=0):
    return (ACT[("CORP", acc)][p] - adj) / ACT[("CORP", "M_ARR_BEGIN")][p]


def seas(p):
    return OCT_DRIVERS.get(f"SEAS_{MONTHS[p[1] - 1].upper()}")


trail = {
    "CHURN_RATE": sum(rate("M_ARR_CHURN", p, ONE_OFF_CHURN.get(p, 0)) for p in TRAIL) / 6,
    "CHURN_RATE incl. C00101": sum(rate("M_ARR_CHURN", p) for p in TRAIL) / 6,
    "EXPANSION_RATE": sum(rate("M_ARR_EXPANSION", p) for p in TRAIL) / 6,
    "CONTRACTION_RATE": sum(rate("M_ARR_CONTRACTION", p) for p in TRAIL) / 6,
    "NEW_ARR_PER_RAMPED_AE": sum(ACT[("CORP", "M_ARR_NEW")][p] / (ACT[("SALES", "M_RAMPED_AE")][p] * seas(p)) for p in TRAIL) / 6,
}
proposed = {"CHURN_RATE": round(trail["CHURN_RATE"], 4), "EXPANSION_RATE": round(trail["EXPANSION_RATE"], 4),
            "CONTRACTION_RATE": round(trail["CONTRACTION_RATE"], 4),
            "NEW_ARR_PER_RAMPED_AE": round(trail["NEW_ARR_PER_RAMPED_AE"] / 1000) * 1000}
for k, v in trail.items():
    base = k.split(" ")[0]
    stats.append({"driver_code": k, "trailing_6m": round(v, 6), "rf_oct26_value": OCT_DRIVERS.get(base),
                  "reference_value": proposed.get(k, ""), "rule": "mean of Jun-Nov 2026 monthly values; rates to 0.01 pt, productivity to $1,000, seasonality-adjusted"})

# ---------------------------------------------------------------- 3. reference driver set RF Nov-26
nov_rows = []
for row in OCT_DRIVERS.rows:
    row = dict(row)
    if row["driver_code"] in proposed:
        row["value"] = str(proposed[row["driver_code"]])
        row["note"] = "updated to trailing six months (Jun-Nov 2026)" + (", C00101 excluded (N-01)" if row["driver_code"] == "CHURN_RATE" else "")
    if row["driver_code"] == "HIRE_DELAY_MONTHS" and row["level"] == "RND":
        row["value"], row["note"] = "1", "eng reqs start a month after roster dates (N-03)"
    if row["driver_code"] in ("MKT_WEIGHT_OCT", "MKT_WEIGHT_NOV"):
        oct_ = row["driver_code"] == "MKT_WEIGHT_OCT"
        row["value"], row["note"] = ("2", "event month: fall event stays in October (N-04)") if oct_ else ("1", "")
    if row["driver_code"] == "FIXED":
        f, t = parse_label(row["from_period"]), parse_label(row["to_period"])
        if t == NOV:
            continue  # Nov-26 is now actual
        if f == NOV:
            row["from_period"] = "Dec-2026"
        if t == (2027, 10):
            row["to_period"] = "Nov-2027"  # roll: extend running lines into the new 12th month
    nov_rows.append(row)
nov_rows.append({"driver_code": "FIXED", "level": "US01-GA", "account": "6900", "value": "364842", "unit": "USD a month",
                 "from_period": "Dec-2026", "to_period": "Dec-2026", "note": "bad debt reserve for C00327 (N-06)"})
NOV_DRIVERS = Drivers(nov_rows)

# ---------------------------------------------------------------- 4. RF Nov-26


def state_from_personnel():
    ents = {}
    for e in ENTITIES:
        pos = [{"dept": DEPT_OF[CODE[p["Level"]]], "role": p["Role Group"], "salary": int(p["Annual Salary"]),
                "start": date.fromisoformat(p["Start Date"])} for p in active if p["Entity"] == e]
        rq = [{"dept": DEPT_OF[CODE[p["Level"]]], "role": p["Role Group"], "salary": int(p["Annual Salary"]),
               "planned_start": date.fromisoformat(p["Start Date"])} for p in reqs if p["Entity"] == e]
        ents[e] = {"begin_arr": ACT_L[(leaf(e, "CORP"), "M_ARR_END")][NOV], "positions": pos, "reqs": rq}
    return {"entities": ents}


STATE = state_from_personnel()
NOV_RATE = {c: FX[("Actuals", c, NOV)][1] for c in {ENT_CCY[e] for e in LOCAL_ENT}}  # Nov-30 month-end, held flat
PAY_NOV = {e: NOV_RATE[ENT_CCY[e]] for e in LOCAL_ENT}
RFN_PAY_LC = {}
RFN_L = forecast(STATE, NOV_DRIVERS, (2026, 12), 12, pay_rate=PAY_NOV, local_out=RFN_PAY_LC)
RFN = cons(RFN_L)
RFN_LC = {k: (RFN_PAY_LC[k] if k[1] in LOCAL_PRICED else {p: round(v / NOV_RATE[ccy_of(k[0])], 2) for p, v in s_.items()})
          for k, s_ in RFN_L.items() if is_local_gl(*k)}
fx_import = [{"Version": "RF Nov-26", "Currency": c, "Period": label(p), "Rate Average": NOV_RATE[c], "Rate End": NOV_RATE[c]}
             for c in sorted(NOV_RATE) for p in RF_MONTHS]


def pl(d, periods):
    """Revenue, cost of revenue, opex, operating income over periods."""
    rev = sum(v.get(p, 0) for (l, a), v in d.items() if a[0] == "4" for p in periods)
    cor = sum(v.get(p, 0) for (l, a), v in d.items() if (a[0] == "5" or (l == "CS" and a[0] == "6")) for p in periods)
    opx = sum(v.get(p, 0) for (l, a), v in d.items() if a[0] == "6" and l != "CS" for p in periods)
    return {"revenue": rev, "cost_of_revenue": cor, "gross_profit": rev - cor, "opex": opx, "operating_income": rev - cor - opx}


# ---------------------------------------------------------------- 5. BvA
MAT = {(m["scope"], m["account_group"]): m for m in rows("materiality.csv")}


def flagged(scope, group, var, base):
    m = MAT[(scope, group)]
    pct = abs(var) / abs(base) if base else 1.0
    return abs(var) >= float(m["abs_threshold_usd"]) and pct >= float(m["pct_threshold"]), pct


# expected cause for each flagged line: (evidence, classification); numbers come from the data
ram_a, ram_b = ACT[("SALES", "M_RAMPED_AE")][NOV], BUD[("SALES", "M_RAMPED_AE")][NOV]
hc = {l: (ACT[(l, "M_HC_END")][NOV], BUD[(l, "M_HC_END")][NOV]) for l in PEOPLE_LEVELS}
CAUSE = {
    ("CORP", "4000"): ("ARR behind budget: new logo below plan and churn above it, partly offset by expansion", "volume"),
    ("CORP", "M_ARR_END"): ("new logo and churn behind budget all year; C00101 (N-01) is $1.05M of it", "volume"),
    ("CORP", "M_ARR_NEW"): (f"{ram_a} ramped AEs vs {ram_b} budgeted, and productivity below the budget rate", "volume"),
    ("CORP", "M_ARR_CHURN", "month"): ("C00101 did not renew, $1,046,917 (N-01)", "one-off"),
    ("CORP", "M_ARR_CHURN", "ytd"): ("churn above the 0.52% budget rate all year, plus C00101 in Nov (N-01)", "run-rate"),
    ("CORP", "M_ARR_EXPANSION", "month"): ("renewal uplifts land on renewal dates; November had more of them", "timing"),
    ("CORP", "M_ARR_EXPANSION", "ytd"): ("expansion running above the budget rate", "run-rate"),
    ("MKT", "6400"): ("fall customer event ran in October, budgeted in November (N-04)", "timing"),
    ("RND", "6000"): (f"engineering hiring behind plan (N-03): {hc['RND'][0]} heads vs {hc['RND'][1]} budgeted", "timing"),
    ("GA", "6000"): (f"G&A at {hc['GA'][0]} heads vs {hc['GA'][1]} budgeted", "timing"),
    ("MKT", "6000"): (f"Marketing at {hc['MKT'][0]} heads vs {hc['MKT'][1]} budgeted", "timing"),
    ("SALES", "6000"): (f"Sales at {hc['SALES'][0]} heads vs {hc['SALES'][1]} budgeted", "timing"),
    ("SALES", "6020"): ("commissions follow new logo and expansion ARR", "volume"),
}


def cause_for(lvl, acc, scope):
    return CAUSE.get((lvl, acc, scope)) or CAUSE.get((lvl, acc)) or ("", "")


bva = []


def fx_split(lvl, acc, periods, bud_periods, extra=None):
    """FX part of a department line's USD variance: UK01 and CA01 actual local amounts at actual rates less the same at
    the budget rate. extra = forecast months (dict, rate) added to the actual side, as in the FY26 outlook."""
    if acc not in LOCAL_PRICED:
        return 0, 0  # priced in USD: a rate move changes the GBP or CAD figure, not the USD one
    a_usd = a_bud_rate = check_sum = 0.0
    for e in LOCAL_ENT:
        k, c = (leaf(e, lvl), acc), ENT_CCY[e]
        br = FX[("FY26 Budget", c, FY[0])][0]
        for p in periods:
            lc = ACT_LC.get(k, {}).get(p, 0.0)
            a_usd += ACT_L.get(k, {}).get(p, 0)
            a_bud_rate += lc * br
            check_sum += lc * (FX[("Actuals", c, p)][0] - br)
        for d_lc, d_usd, p, rt in (extra or []):
            lc = d_lc.get(k, {}).get(p, 0.0)
            a_usd += d_usd.get(k, {}).get(p, 0)
            a_bud_rate += lc * br
            check_sum += lc * (rt[c] - br)
    return r(a_usd - a_bud_rate), r(check_sum)


fx_bad = []


def group_of(acc):
    return "Revenue and ARR" if (acc[0] == "4" or acc.startswith("M_ARR")) else "Expense"


for (lvl, acc) in sorted(set(BUD) | set(ACT), key=lambda k: (LEVEL_ORDER.index(k[0]), ACC_ORDER.index(k[1]))):
    if acc in ("M_ARR_BEGIN", "M_HC_END", "M_HIRES", "M_RAMPED_AE") or (lvl, acc) not in BUD:
        continue
    fav_when = ACCTS[acc]["favorable_when"]
    for scope, periods in (("month", [NOV]), ("ytd", YTD)):
        if acc == "M_ARR_END" and scope == "ytd":
            continue  # a balance, not a flow
        a = sum(ACT.get((lvl, acc), {}).get(p, 0) for p in periods)
        b = sum(BUD[(lvl, acc)].get(p, 0) for p in periods)
        var = a - b
        flag, pct = flagged(scope, group_of(acc), var, b)
        fav = "favorable" if (var > 0) == (fav_when == "higher") else "unfavorable"
        cause, cls = cause_for(lvl, acc, scope) if flag else ("", "")
        fxv, fx_chk = fx_split(lvl, acc, periods, periods)
        if abs(fxv - fx_chk) > len(periods):  # each month's USD figure is rounded to the dollar
            fx_bad.append((scope, lvl, acc))
        bva.append({"scope": scope, "level": NAME[lvl], "account": acc, "account_name": ACCTS[acc]["account_name"],
                    "actual": a, "budget": b, "variance": var, "variance_pct": round(var / b, 4) if b else "",
                    "variance_at_budget_rate": var - fxv, "variance_fx": fxv,
                    "direction": fav if var else "", "flagged": "yes" if flag else "no",
                    "expected_cause": cause, "expected_class": cls})

# FY26 outlook by department total: Jan-Nov actual + Dec RF Nov-26 vs budget
outlook = {}
for lvl in ["CORP", "SALES", "MKT", "CS", "RND", "GA"]:
    def dept_net(d, periods):
        tot = 0
        for (l, a), v in d.items():
            if l != lvl or a.startswith("M_"):
                continue
            sign = -1 if a[0] == "4" else 1  # net cost: expenses less revenue
            tot += sign * sum(v.get(p, 0) for p in periods)
        return tot
    fa = dept_net(ACT, YTD) + dept_net(RFN, [(2026, 12)])
    fb = dept_net(BUD, FY)
    var = fa - fb
    flag, pct = flagged("full_year", "Department total", var, fb)
    outlook[lvl] = (fa, fb, var)
    fxv = 0
    for acc in {a for (l, a) in ACT if l == lvl and not a.startswith("M_")}:
        f_, chk_ = fx_split(lvl, acc, YTD, FY, [(RFN_LC, RFN_L, (2026, 12), NOV_RATE)])
        if abs(f_ - chk_) > 13:
            fx_bad.append(("full_year", lvl, acc))
        fxv += (-1 if acc[0] == "4" else 1) * f_
    bva.append({"scope": "full_year", "level": NAME[lvl], "account": "NET", "account_name": "Department net cost (revenue negative)",
                "actual": fa, "budget": fb, "variance": var, "variance_pct": round(var / abs(fb), 4) if fb else "",
                "variance_at_budget_rate": var - fxv, "variance_fx": fxv,
                "direction": "favorable" if var < 0 else "unfavorable", "flagged": "yes" if flag else "no",
                "expected_cause": "", "expected_class": ""})

# FY26 outlook by entity: operating income, Jan-Nov actual + Dec RF Nov-26 vs budget (no threshold; context for the memo)
for e in ENTITIES:
    sub = lambda d: {("CS" if l.endswith("-CS") else l, a): v for (l, a), v in d.items() if l.startswith(e + "-")}  # noqa: E731
    fa = pl(sub(ACT_L), YTD)["operating_income"] + pl(sub(RFN_L), [(2026, 12)])["operating_income"]
    fb = pl(sub(BUD_L), FY)["operating_income"]
    loc = {}
    if e in LOCAL_ENT:
        br = FX[("FY26 Budget", ENT_CCY[e], FY[0])][0]
        la = pl(sub(ACT_LC), YTD)["operating_income"] + pl(sub(RFN_LC), [(2026, 12)])["operating_income"]
        lb = pl(sub(BUD_LC), FY)["operating_income"]

        def at_budget_rate(usd, lc, periods, to_usd):
            """Operating income with every line at the budget rate: payroll from its GBP or CAD amount, the rest from USD."""
            mix = {}
            for k, s_ in usd.items():
                if not k[0].startswith(e + "-") or k[1].startswith("M_"):
                    continue
                if k[1] in LOCAL_PRICED:
                    mix[k] = {p: lc[k][p] * (br if to_usd else 1) for p in periods}
                else:
                    mix[k] = {p: s_[p] / (1 if to_usd else br) for p in periods}
            return pl(sub(mix), periods)["operating_income"]
        fa_br = at_budget_rate(ACT_L, ACT_LC, YTD, True) + at_budget_rate(RFN_L, RFN_LC, [(2026, 12)], True)
        la_br = at_budget_rate(ACT_L, ACT_LC, YTD, False) + at_budget_rate(RFN_L, RFN_LC, [(2026, 12)], False)
        fxv, fx_lc = r(fa - fa_br), round(la - la_br)
        loc = {"currency": ENT_CCY[e], "actual_local": round(la), "budget_local": round(lb), "variance_local": round(la - lb),
               "variance_local_fx": fx_lc, "variance_at_budget_rate": fa - fb - fxv, "variance_fx": fxv}
    bva.append({"scope": "full_year_entity", "level": e, "account": "OPERATING_INCOME", "account_name": "Operating income",
                "actual": fa, "budget": fb, "variance": fa - fb, "variance_pct": round((fa - fb) / abs(fb), 4) if fb else "",
                "variance_at_budget_rate": loc.get("variance_at_budget_rate", fa - fb), "variance_fx": loc.get("variance_fx", 0),
                "direction": "favorable" if fa > fb else "unfavorable", "flagged": "context", "expected_cause": "", "expected_class": "",
                "currency": loc.get("currency", "USD"), "actual_local": loc.get("actual_local", fa),
                "budget_local": loc.get("budget_local", fb), "variance_local": loc.get("variance_local", fa - fb),
                "variance_local_fx": loc.get("variance_local_fx", 0)})
check("BvA: FX part of every payroll line = UK01 and CA01 actual GBP and CAD x (actual rate - budget rate), within $1 a month", 0, len(fx_bad))

# ---------------------------------------------------------------- 6. forecast walk RF Oct-26 -> RF Nov-26
walk = []
prev = pl(RFO, SHARED)
walk.append({"step": 0, "label": "RF Oct-26, Dec-2026 to Oct-2027", **prev, "change_in_operating_income": ""})
# FX: RF Oct-26's GBP and CAD amounts unchanged, translated at the Nov-30 rate instead of the Oct-31 rate
retrans = {k: ({p: r(v * NOV_RATE[ccy_of(k[0])]) for p, v in RFO_LC[k].items()} if is_local_gl(*k) and k[1] in LOCAL_PRICED else s_)
           for k, s_ in RFO_L.items()}
fx_pl = pl(cons(retrans), SHARED)
walk.append({"step": 1, "label": "FX: UK01 and CA01 payroll at the Nov-30 rate instead of Oct-31 (GBP and CAD amounts unchanged)", **fx_pl,
             "change_in_operating_income": fx_pl["operating_income"] - prev["operating_income"]})
prev = fx_pl
# step 1: Nov actuals and the Nov roster, on the Oct drivers (running lines extended, Nov-only lines dropped)
d1 = Drivers([dict(r_) for r_ in OCT_DRIVERS.rows])
cur = cons(forecast(STATE, d1, (2026, 12), 11, pay_rate=PAY_NOV))
steps = [("Nov actuals, roster and requisition dates (Oct drivers)", None)]
changes = [
    ("Churn, expansion, contraction and AE productivity to trailing six months, C00101 excluded (N-01)", lambda row: row["driver_code"] in proposed),
    ("R&D hires start one month later (N-03)", lambda row: row["driver_code"] == "HIRE_DELAY_MONTHS"),
    ("Fall customer event moves from November to October (N-04)", lambda row: row["driver_code"].startswith("MKT_WEIGHT")),
    ("Bad debt reserve for C00327 in December (N-06)", lambda row: row["driver_code"] == "FIXED" and row["account"] == "6900"),
]
cur_pl = pl(cur, SHARED)
walk.append({"step": 2, "label": steps[0][0], **cur_pl, "change_in_operating_income": cur_pl["operating_income"] - prev["operating_income"]})
prev = cur_pl
applied = []
oct_by_key = {}
for i, (lab, match) in enumerate(changes, 3):
    applied.append(match)
    mix = [row for row in OCT_DRIVERS.rows if not any(m(row) for m in applied)] + \
          [row for row in nov_rows if any(m(row) for m in applied)]
    cur_pl = pl(cons(forecast(STATE, Drivers(mix), (2026, 12), 11, pay_rate=PAY_NOV)), SHARED)
    walk.append({"step": i, "label": lab, **cur_pl, "change_in_operating_income": cur_pl["operating_income"] - prev["operating_income"]})
    prev = cur_pl
final = pl(RFN, SHARED)
walk.append({"step": len(walk), "label": "RF Nov-26, same 11 months", **final,
             "change_in_operating_income": final["operating_income"] - walk[0]["operating_income"]})
check("Forecast walk closes to RF Nov-26", final["operating_income"], prev["operating_income"])

# ---------------------------------------------------------------- 7. import rows and control totals
gl_rows, met_rows = [], []
for (lvl, acc) in sorted(RFN_L, key=lambda k: (LEAF_ORDER.index(k[0]), ACC_ORDER.index(k[1]))):
    src = RFN_LC if is_local_gl(lvl, acc) else RFN_L  # UK01 and CA01 GL rows load in GBP and CAD, as each level's currency
    row = {"Account Code": acc, "Level": LEAF_NAME[lvl],
           **{label(p): (f"{src[(lvl, acc)][p]:.2f}" if src is RFN_LC else src[(lvl, acc)][p]) for p in RF_MONTHS}}
    (met_rows if acc.startswith("M_") else gl_rows).append(row)
ctl = []
for name_, rs in [(f"GL {c}", [x for x in gl_rows if ccy_of(CODE[x["Level"]]) == c]) for c in ("USD", "GBP", "CAD")] + [("Metrics USD", met_rows)]:
    ctl.append({"file": name_, "rows": len(rs), "periods": 12,
                "sum_all_cells": round(sum(float(v) for row in rs for k, v in row.items() if k not in ("Account Code", "Level")), 2)})
for c_ in ctl:
    if isinstance(c_["sum_all_cells"], float) and c_["sum_all_cells"].is_integer():
        c_["sum_all_cells"] = int(c_["sum_all_cells"])
ctl.append({"file": "FX rates", "rows": len(fx_import), "periods": 12, "sum_all_cells": round(sum(x["Rate Average"] for x in fx_import), 6)})
fy27 = pl(RFN, RF_MONTHS)
for k, v in fy27.items():
    ctl.append({"file": "P&L Dec-2026 to Nov-2027", "rows": k, "periods": 12, "sum_all_cells": v})


# ---------------------------------------------------------------- write
def write(name, data, header=None):
    header = header or list(data[0].keys())
    with open(os.path.join(DATA, name), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=header, restval="")
        w.writeheader()
        w.writerows(data)


REF_DEC = (2026, 12)
back = [{"entity": "Consolidated", "metric": k, "rf_nov26_dec_2026": RFN[("CORP", a)][REF_DEC], "northwind_simulated_dec_2026": int(REF[REF_DEC][c]),
         "error_pct": round(RFN[("CORP", a)][REF_DEC] / int(REF[REF_DEC][c]) - 1, 4)}
        for k, a, c in (("ARR, end of month", "M_ARR_END", "arr_end"), ("New logo ARR", "M_ARR_NEW", "arr_new"),
                        ("Expansion ARR", "M_ARR_EXPANSION", "arr_expansion"), ("Churned ARR", "M_ARR_CHURN", "arr_churn"))]
back += [{"entity": e, "metric": "ARR, end of month", "rf_nov26_dec_2026": RFN_L[(leaf(e, "CORP"), "M_ARR_END")][REF_DEC],
          "northwind_simulated_dec_2026": int(REF_E[(REF_DEC, e)]["arr_end"]),
          "error_pct": round(RFN_L[(leaf(e, "CORP"), "M_ARR_END")][REF_DEC] / int(REF_E[(REF_DEC, e)]["arr_end"]) - 1, 4)} for e in ENTITIES]
write("answer_key_backtest_dec26.csv", back)
write("answer_key_tieouts.csv", tie)
write("answer_key_driver_stats.csv", stats)
write("answer_key_drivers_rf_nov26.csv", nov_rows, ["driver_code", "level", "account", "value", "unit", "from_period", "to_period", "note"])
rf_rows = [{"level": LEAF_NAME[l], "account": a, **{label(p): RFN_L[(l, a)][p] for p in RF_MONTHS}}
           for (l, a) in sorted(RFN_L, key=lambda k: (LEAF_ORDER.index(k[0]), ACC_ORDER.index(k[1])))]
write("answer_key_rf_nov26.csv", rf_rows)
write("answer_key_bva_nov26.csv", bva, list(bva[-1].keys()))
write("answer_key_forecast_walk.csv", walk)
write("answer_key_import_gl.csv", gl_rows)
write("answer_key_import_metrics.csv", met_rows)
write("answer_key_control_totals.csv", ctl)
write("answer_key_import_fx_rates.csv", fx_import)

fails = [t for t in tie if t["pass"] != "yes"]
print(f"tie-outs: {len(tie) - len(fails)} of {len(tie)} pass")
for t in fails:
    print("  FAIL", t)
print("trailing:", {k: round(v, 5) for k, v in trail.items()}, "->", proposed)
print("rates: budget", {c: FX[("FY26 Budget", c, FY[0])][0] for c in NOV_RATE}, "Nov-30", NOV_RATE)
for b in bva:
    if b["flagged"] == "yes" or b["scope"].startswith("full_year"):
        print("  FX", b["scope"], b["level"], b["account"], b["variance"], "at budget rate", b["variance_at_budget_rate"], "fx", b["variance_fx"],
              b.get("actual_local", ""), b.get("budget_local", ""))
print("flagged BvA lines:", sum(1 for b in bva if b["flagged"] == "yes"))
for b in bva:
    if b["flagged"] == "yes":
        print(f"  {b['expected_class']:17} {b['scope']:9} {b['level']:16} {b['account']:18} {b['variance']:>12,} {b['variance_pct']:>8} {b['direction']}")
print("walk:")
for w in walk:
    print(f"  {w['step']} {w['label'][:60]:60} OI {w['operating_income']:>13,} chg {w['change_in_operating_income']}")
print("RF Nov-26 12 months:", fy27)
print("backtest Dec-26:", back)
print("RF Oct-26 shared:", pl(RFO, SHARED))
print("ARR Nov-27:", RFN[("CORP", "M_ARR_END")][(2027, 11)], "HC Nov-27:", {l: RFN[(l, "M_HC_END")][(2027, 11)] for l in PEOPLE_LEVELS})
