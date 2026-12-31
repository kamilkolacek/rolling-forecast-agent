"""Make the rolling forecast agent's synthetic sample data for Northwind Cloud, Inc.

Northwind is the fictional SaaS company of kamilkolacek/cash-forecast-agent. Its ARR bridge, bookings,
commissions and AP spend come from data/northwind_reference_monthly.csv, frozen from that repo's own
simulator (tools/extract_northwind_reference.py), so the two agents tell one company's story. This script
adds what the cash agent doesn't model: departments, a position roster, a budget, a prior rolling forecast,
budget owners' notes and materiality rules.

    python3 tools/make_sample_data.py            # writes data/
Seeded, so every run gives the same files. Standard library only.
"""
from __future__ import annotations

import csv
import os
import random
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(__file__))
from rf_engine import (DEPTS, ENTITIES, MONTHS, PEOPLE_LEVELS, Drivers, add_months, allocate, forecast,  # noqa: E402
                       label, leaf, month_end, months_between, period_range, r)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
rng = random.Random(2611)

ACT_START, ACT_END = (2025, 1), (2026, 11)
ACT_PERIODS = period_range(ACT_START, ACT_END)

# ---------------------------------------------------------------- Northwind facts shared with the cash agent
REF = {}
with open(os.path.join(DATA, "northwind_reference_monthly.csv"), newline="") as f:
    for row in csv.DictReader(f):
        y, m = row["month"].split("-")
        REF[(int(y), int(m))] = {k: (int(v) if k not in ("month", "source") else v) for k, v in row.items()}

ENT_INFO = {"US01": ("Northwind Cloud Inc.", "USD", 0.70, 0.75), "UK01": ("Northwind Cloud Ltd.", "GBP", 0.20, 0.15),
            "CA01": ("Northwind Cloud Canada ULC", "CAD", 0.10, 0.10)}  # name, currency, arr_share, rent split (cash agent)
ENT_SHARE = [(e, ENT_INFO[e][2]) for e in ENTITIES]
REF_E = {}
with open(os.path.join(DATA, "northwind_reference_by_entity.csv"), newline="") as f:
    for row in csv.DictReader(f):
        y, m = row["month"].split("-")
        REF_E[((int(y), int(m)), row["entity"])] = {k: (int(v) if k not in ("month", "entity", "source") else v) for k, v in row.items()}
for e in ("UK01", "CA01"):  # each entity's ARR rolls exactly from one month to the next
    for ym in sorted(REF)[1:]:
        REF_E[(ym, e)]["arr_begin"] = REF_E[(add_months(ym, -1), e)]["arr_end"]
for ym in list(REF):  # entity figures round on their own; US01 takes the residual so entities add to the consolidated figure
    for k, v in REF[ym].items():
        if k in ("month", "source", "customers_end") or k not in REF_E[(ym, "UK01")]:
            continue
        REF_E[(ym, "US01")][k] = v - sum(REF_E[(ym, e)][k] for e in ("UK01", "CA01"))

# ---------------------------------------------------------------- local currency (GBP for UK01, CAD for CA01)
# Rates are USD per unit of local currency, from the cash agent's own daily FX table (northwind_reference_fx.csv).
# Actuals translate at each month's average rate; the FY26 Budget at one budget rate (the Oct-2025 average, set when the
# budget was built); each rolling forecast at the month-end rate of its last actual month, held flat. USD stays the
# reporting currency. Two kinds of line:
#   priced in USD  revenue, hosting, commissions, software, marketing, rent, other spend and depreciation. The cash agent
#                  sets these in USD and converts invoices and bills at the day's rate, so the USD figures tie to it and
#                  the GBP or CAD figure is USD / rate (stored to the cent, so local x rate rounds back exactly).
#   priced locally salaries, employer taxes and bonus in UK01 and CA01: the roster holds GBP and CAD salaries (bands set
#                  at the cash agent's starting rates, GBP 1.27 and CAD 0.74), and USD = local x rate.
# Metric accounts (ARR, headcount) stay in USD at every level.
FXR = {}
with open(os.path.join(DATA, "northwind_reference_fx.csv"), newline="") as fh:
    for row in csv.DictReader(fh):
        y, m = row["month"].split("-")
        FXR[((int(y), int(m)), row["currency"])] = (float(row["rate_average"]), float(row["rate_end"]))
LOCAL_ENT = [e for e in ENTITIES if ENT_INFO[e][1] != "USD"]
CCY = {e: ENT_INFO[e][1] for e in ENTITIES}
PLAN_RATE = {"USD": 1.0, "GBP": 1.27, "CAD": 0.74}  # cash agent config/company.yaml fx.start: salary bands in local currency
LOCAL_PRICED = ("6000", "6010", "6030")


def avg_rate(ym, e):
    return 1.0 if e not in LOCAL_ENT else FXR[(ym, CCY[e])][0]
BUDGET_RATE = {ENT_INFO[e][1]: FXR[((2025, 10), ENT_INFO[e][1])][0] for e in LOCAL_ENT}
RFO_RATE = {ENT_INFO[e][1]: FXR[((2026, 10), ENT_INFO[e][1])][1] for e in LOCAL_ENT}
PAYROLL_PCT_ARR, EMPLOYER_LOAD, BONUS_PCT = 0.48, 0.08, 0.06  # cash agent: config/company.yaml, payroll.py
SALARY_PCT_ARR = PAYROLL_PCT_ARR / (1 + EMPLOYER_LOAD)        # gross salaries as a share of ARR
SW_SHARES = [("SALES", 0.15), ("MKT", 0.08), ("CS", 0.12), ("RND", 0.45), ("GA", 0.20)]
OTH_SHARES = [("SALES", 0.25), ("MKT", 0.10), ("CS", 0.15), ("RND", 0.25), ("GA", 0.25)]

DEPT_INFO = {"CORP": ("Corporate", "Revenue and cost of revenue"), "SALES": ("Sales", "Sales and marketing"),
             "MKT": ("Marketing", "Sales and marketing"), "CS": ("Customer Success", "Cost of revenue"),
             "RND": ("R&D", "Research and development"), "GA": ("G&A", "General and administrative")}
LEVELS = [("TOTAL", "Northwind Cloud", "", "", "", "Rollup")]
for e in ENTITIES:
    LEVELS.append((e, f"{ENT_INFO[e][0]} ({e})", "TOTAL", e, "", "Rollup"))
    for d in DEPTS:
        LEVELS.append((leaf(e, d), f"{DEPT_INFO[d][0]} - {e}", e, e, d, DEPT_INFO[d][1]))
LEVEL_NAME = {c: n for c, n, *_ in LEVELS}

ACCOUNTS = [
    # code, name, sheet, type, pl_line, favorable_when, cash agent category
    ("4000", "Subscription revenue", "GL", "Revenue", "Revenue", "higher", "customer collections (billed, not recognized)"),
    ("5000", "Cloud hosting", "GL", "Expense", "Cost of revenue", "lower", "cloud_hosting (Jan commit prepay excluded)"),
    ("6000", "Salaries", "GL", "Expense", "Personnel", "lower", "payroll_net + withholding"),
    ("6010", "Employer taxes and benefits", "GL", "Expense", "Personnel", "lower", "payroll_taxes_benefits (employer share)"),
    ("6020", "Commissions", "GL", "Expense", "Personnel", "lower", "commissions (paid the month after booking)"),
    ("6030", "Bonus", "GL", "Expense", "Personnel", "lower", "payroll bonus run in March"),
    ("6200", "Software and subscriptions", "GL", "Expense", "Non-personnel", "lower", "software_vendors"),
    ("6400", "Marketing programs", "GL", "Expense", "Non-personnel", "lower", "marketing_programs"),
    ("6500", "Rent and facilities", "GL", "Expense", "Non-personnel", "lower", "rent_facilities"),
    ("6700", "Depreciation", "GL", "Expense", "Non-personnel", "lower", "none (capex is the cash side)"),
    ("6900", "Other operating expenses", "GL", "Expense", "Non-personnel", "lower", "other_ap"),
    ("M_ARR_BEGIN", "ARR, beginning of month", "Metrics", "Metric", "ARR bridge", "higher", "arr_monthly"),
    ("M_ARR_NEW", "New logo ARR", "Metrics", "Metric", "ARR bridge", "higher", "contracts"),
    ("M_ARR_EXPANSION", "Expansion ARR", "Metrics", "Metric", "ARR bridge", "higher", "contracts"),
    ("M_ARR_CONTRACTION", "Contraction ARR", "Metrics", "Metric", "ARR bridge", "lower", "contracts"),
    ("M_ARR_CHURN", "Churned ARR", "Metrics", "Metric", "ARR bridge", "lower", "contracts"),
    ("M_ARR_END", "ARR, end of month", "Metrics", "Metric", "ARR bridge", "higher", "arr_monthly"),
    ("M_HC_END", "Headcount, end of month", "Metrics", "Metric", "Headcount", "none", "none"),
    ("M_HIRES", "Hires starting in month", "Metrics", "Metric", "Headcount", "none", "none"),
    ("M_RAMPED_AE", "Ramped account executives", "Metrics", "Metric", "Headcount", "none", "none"),
]
ACC_NAME = {a[0]: a[1] for a in ACCOUNTS}

ROLE_BASE = {"AE": 150000, "SDR": 85000, "SE": 165000, "SALES_OPS": 130000, "MKT": 140000,
             "CS": 100000, "ENG": 180000, "GA": 135000}
ROLE_TITLE = {"AE": "Account Executive", "SDR": "Sales Development Rep", "SE": "Solutions Engineer",
              "SALES_OPS": "Sales Operations", "MKT": "Marketing Manager", "CS": "Customer Success Manager",
              "ENG": "Software Engineer", "GA": "G&A Specialist"}
ROLE_LEVEL = {"AE": "SALES", "SDR": "SALES", "SE": "SALES", "SALES_OPS": "SALES", "MKT": "MKT",
              "CS": "CS", "ENG": "RND", "GA": "GA"}
DEPRECIATION = {2025: 140000, 2026: 155000, 2027: 170000}


def new_salary(role, year, entity):
    """Annual salary in the entity's own currency (bands are USD bases at the plan rate)."""
    base = ROLE_BASE[role] * (1.03 if year >= 2026 else 1.0) / PLAN_RATE[CCY[entity]]
    return round(base * rng.gauss(1, 0.08) / 500) * 500


# ---------------------------------------------------------------- roster
class Pos:
    n = 1000

    def __init__(self, role, start, salary, entity, req_id=""):
        Pos.n += 1
        self.id = f"P-{Pos.n}"
        self.entity = entity
        self.role, self.dept = role, ROLE_LEVEL[role]
        self.level = leaf(entity, self.dept)
        self.start, self.end = start, None
        self.hist = [(start, salary)]
        self.req_id = req_id

    def salary_on(self, d):
        s = self.hist[0][1]
        for eff, val in self.hist:
            if eff <= d:
                s = val
        return s

    def active_in(self, ym):
        return self.start <= month_end(ym) and (self.end is None or self.end >= date(ym[0], ym[1], 1))

    def active_at_end(self, ym):
        return self.start <= month_end(ym) and (self.end is None or self.end > month_end(ym))


positions = []
initial = {"AE": 55, "SDR": 30, "SE": 25, "SALES_OPS": 20, "MKT": 45, "CS": 85, "ENG": 240, "GA": 70}
for role, n in initial.items():
    for _ in range(n):
        start = date(rng.randint(2018, 2024), rng.randint(1, 12), 1)
        ent = rng.choices(ENTITIES, [w for _, w in ENT_SHARE])[0]
        positions.append(Pos(role, start, new_salary(role, 2025, ent), ent))

MIX = {2025: {"AE": 0.12, "SDR": 0.06, "SE": 0.05, "SALES_OPS": 0.04, "MKT": 0.07, "CS": 0.14, "ENG": 0.40, "GA": 0.12},
       2026: {"AE": 0.15, "SDR": 0.08, "SE": 0.06, "SALES_OPS": 0.05, "MKT": 0.09, "CS": 0.18, "ENG": 0.25, "GA": 0.14}}
pending_backfills = []


def roster_gross(ym, d, ent):
    """Monthly gross salaries in USD at the plan rate (hiring follows the plan, not the month's exchange rate)."""
    return sum(p.salary_on(d) for p in positions if p.entity == ent and p.active_at_end(ym)) / 12 * PLAN_RATE[CCY[ent]]


for ym in ACT_PERIODS:
    first, mid = date(ym[0], ym[1], 1), date(ym[0], ym[1], 15)
    if ym[1] == 4:  # merit on April 1 for heads who started before Jan 1 of the year
        for p in positions:
            if p.end is None and p.start < date(ym[0], 1, 1):
                p.hist.append((first, round(p.salary_on(first) * 1.035)))
    for b in [b for b in pending_backfills if b[0] == ym]:
        positions.append(Pos(b[1], first, b[2], b[3]))
    pending_backfills = [b for b in pending_backfills if b[0] != ym]
    # leavers at month end, backfilled two months later
    for p in positions:
        if p.end is None and p.start < first and rng.random() < (0.012 if p.role == "AE" else 0.008):
            p.end = month_end(ym)
            pending_backfills.append((add_months(ym, 2), p.role, new_salary(p.role, add_months(ym, 2)[0], p.entity), p.entity))
    # growth hires: headcount follows ARR, as the cash agent's payroll does (48% of ARR, employer load included)
    # (each entity's payroll is its arr_share of company payroll, as in the cash agent's payroll.py)
    roles, weights = zip(*MIX[ym[0]].items())
    eng_cap = 1 if ym == (2026, 11) else 99  # R&D: 1 of 3 planned new roles started in Nov-26 (owner note N-03)
    eng_new = 0
    for ent, share in ENT_SHARE:
        target = REF[ym]["arr_begin"] * SALARY_PCT_ARR / 12 * share
        hires = 0
        while roster_gross(ym, mid, ent) < target and hires < 25:
            role = rng.choices(roles, weights)[0]
            if role == "ENG":
                if eng_new >= eng_cap:
                    continue
                eng_new += 1
            positions.append(Pos(role, first, new_salary(role, ym[0], ent), ent))
            hires += 1

# open requisitions at Nov 30 2026 (Nov view) and what the Oct-26 forecast assumed (Oct view)
reqs, rq = [], 2600


def add_req(role, nov_planned, oct_planned, salary=None, entity=None):
    global rq
    rq += 1
    ent = entity or rng.choices(ENTITIES, [w for _, w in ENT_SHARE])[0]
    reqs.append({"id": f"REQ-{rq}", "role": role, "entity": ent, "dept": ROLE_LEVEL[role], "level": leaf(ent, ROLE_LEVEL[role]),
                 "salary": salary or new_salary(role, 2026, ent), "nov": nov_planned, "oct": oct_planned})


for i in range(6):  # Dec-26 .. May-27
    m = add_months((2026, 12), i)
    add_req("AE", m, m)
    add_req("CS", m, m)
for role, mlist in (("SDR", [(2027, 1), (2027, 3), (2027, 5)]), ("SE", [(2027, 2), (2027, 4)]), ("SALES_OPS", [(2027, 3)]),
                    ("MKT", [(2027, 1), (2027, 3), (2027, 5)]), ("GA", [(2027, 1), (2027, 2), (2027, 4)])):
    for m in mlist:
        add_req(role, m, m if m != (2027, 5) else None)
eng_moves = [((2027, 1), (2026, 11)), ((2027, 1), (2026, 11)), ((2027, 1), (2026, 12)), ((2027, 2), (2026, 12)),
             ((2027, 2), (2026, 12)), ((2027, 2), (2027, 1)), ((2027, 3), (2027, 1)), ((2027, 3), (2027, 2)),
             ((2027, 4), (2027, 2)), ((2027, 4), (2027, 3)), ((2027, 5), (2027, 3)), ((2027, 5), (2027, 4))]
for nov_m, oct_m in eng_moves:
    add_req("ENG", nov_m, oct_m)
for b in pending_backfills:
    add_req(b[1], b[0], b[0] if b[0] == (2026, 12) else None, b[2], b[3])
for p in [p for p in positions if (p.start.year, p.start.month) == (2026, 11)]:
    rq += 1
    p.req_id = f"REQ-{rq}"
    reqs.append({"id": p.req_id, "role": p.role, "entity": p.entity, "dept": p.dept, "level": p.level,
                 "salary": p.hist[0][1], "nov": None, "oct": (2026, 11)})

# ---------------------------------------------------------------- actual P&L and metrics
actual = {}
actual_lc = {}  # UK01 and CA01 salaries, taxes and bonus in GBP and CAD, to the cent


def put(level, account, ym, v):
    actual.setdefault((level, account), {})[ym] = v


DEP_SPLIT = [(e, ENT_INFO[e][3]) for e in ENTITIES]
for ym in ACT_PERIODS:
    y, m = ym
    mid = date(y, m, 15)
    dep = allocate(DEPRECIATION[y], DEP_SPLIT)
    for e in ENTITIES:
        f = REF_E[(ym, e)]
        c = leaf(e, "CORP")
        begin, end = f["arr_begin"], f["arr_end"]
        new, exp, con = f["arr_new"], f["arr_expansion"], f["arr_contraction"]
        churn = begin + new + exp - con - end  # the reference's churn, give or take $2 of rounding, so the bridge ties
        for a, v in (("M_ARR_BEGIN", begin), ("M_ARR_NEW", new), ("M_ARR_EXPANSION", exp), ("M_ARR_CONTRACTION", con),
                     ("M_ARR_CHURN", churn), ("M_ARR_END", end), ("4000", r((begin + end) / 24))):
            put(c, a, ym, v)
        put(c, "5000", ym, f["cloud_hosting_bills"] - f["cloud_commit_prepay"])
        put(leaf(e, "SALES"), "6020", ym, f["commissions_paid_next_month"])
        put(leaf(e, "MKT"), "6400", ym, f["marketing_bills"])
        put(leaf(e, "GA"), "6500", ym, f["rent_bills"])
        put(leaf(e, "GA"), "6700", ym, dep[e])
        sw, oth = allocate(f["software_bills"], SW_SHARES), allocate(f["other_ap_bills"], OTH_SHARES)
        put(leaf(e, "SALES"), "M_RAMPED_AE", ym, sum(1 for p in positions if p.entity == e and p.role == "AE" and p.active_at_end(ym)
                                                      and months_between((p.start.year, p.start.month), ym) >= 3))
        for d in PEOPLE_LEVELS:
            lv = leaf(e, d)
            on = [p for p in positions if p.level == lv and p.active_in(ym)]
            if e in LOCAL_ENT:
                sal_lc = round(sum(p.salary_on(mid) for p in on) / 12, 2)
                for acc_, v in (("6000", sal_lc), ("6010", round(sal_lc * EMPLOYER_LOAD, 2)), ("6030", round(sal_lc * BONUS_PCT, 2))):
                    actual_lc.setdefault((lv, acc_), {})[ym] = v
                    put(lv, acc_, ym, r(v * avg_rate(ym, e)))
            else:
                sal = r(sum(p.salary_on(mid) for p in on) / 12)
                put(lv, "6000", ym, sal)
                put(lv, "6010", ym, r(sal * EMPLOYER_LOAD))
                put(lv, "6030", ym, r(sal * BONUS_PCT))
            put(lv, "6200", ym, sw[d])
            put(lv, "6900", ym, oth[d])
            put(lv, "M_HC_END", ym, sum(1 for p in positions if p.level == lv and p.active_at_end(ym)))
            put(lv, "M_HIRES", ym, sum(1 for p in positions if p.level == lv and (p.start.year, p.start.month) == ym))

# ---------------------------------------------------------------- driver files
SEAS = [0.83] * 9 + [1.52] * 3  # Northwind books 38% of new logo ARR in Q4 (cash agent: q4_bookings_weight)


def driver_rows(rates, fixed, events, delays=None, merit=0.035):
    rows = []

    def add(code, value, unit, level="", account="", f="", t="", note=""):
        rows.append({"driver_code": code, "level": level, "account": account, "value": value, "unit": unit,
                     "from_period": f, "to_period": t, "note": note})

    add("NEW_ARR_PER_RAMPED_AE", rates["prod"], "USD ARR a month", "", "M_ARR_NEW")
    add("AE_RAMP_MONTHS", 3, "months", "", "M_RAMPED_AE", note="ramped from the 4th month after start")
    for i, s in enumerate(SEAS):
        add(f"SEAS_{MONTHS[i].upper()}", s, "index", "", "M_ARR_NEW", note="Q4 carries 38% of new logo ARR")
    add("EXPANSION_RATE", rates["exp"], "share of beginning ARR a month", "", "M_ARR_EXPANSION")
    add("CONTRACTION_RATE", rates["con"], "share of beginning ARR a month", "", "M_ARR_CONTRACTION")
    add("CHURN_RATE", rates["churn"], "share of beginning ARR a month", "", "M_ARR_CHURN")
    add("HOSTING_PCT_ARR", 0.01, "share of beginning ARR a month (12% a year)", "", "5000")
    add("SOFTWARE_PCT_ARR", round(0.05 / 12, 8), "share of beginning ARR a month (5% a year)", "", "6200")
    add("MKT_PCT_ARR", round(0.07 / 12, 8), "share of beginning ARR a month (7% a year)", "", "6400")
    for code, acc, shares, note in (("ENTITY_SHARE_HOSTING", "5000", {"US01": 1, "UK01": 0, "CA01": 0}, "all hosting is billed to US01"),
                                    ("ENTITY_SHARE_MARKETING", "6400", dict(ENT_SHARE), "arr_share"),
                                    ("ENTITY_SHARE_SOFTWARE", "6200", dict(ENT_SHARE), "arr_share"),
                                    ("ENTITY_SHARE_OTHER", "6900", dict(ENT_SHARE), "arr_share"),
                                    ("ENTITY_SHARE_COMMISSION", "6020", {"US01": 1, "UK01": 0, "CA01": 0}, "commissions are paid by US01")):
        for e in ENTITIES:
            add(code, shares[e], "share of company total", e, acc, note=note)
    for i in range(12):
        add(f"MKT_WEIGHT_{MONTHS[i].upper()}", 2 if i + 1 in events else 1, "weight", "", "6400",
            note="event month" if i + 1 in events else "")
    add("OTHER_PCT_ARR", round(0.04 / 12, 8), "share of beginning ARR a month (4% a year)", "", "6900")
    for lvl, s in SW_SHARES:
        add("ALLOC_SOFTWARE", s, "share of company software", lvl, "6200")
    for lvl, s in OTH_SHARES:
        add("ALLOC_OTHER", s, "share of company other operating expenses", lvl, "6900")
    add("TAX_BEN_PCT", EMPLOYER_LOAD, "share of salaries", "", "6010")
    add("BONUS_PCT", BONUS_PCT, "share of salaries, accrued monthly, paid in March", "", "6030")
    add("COMMISSION_PCT", 0.10, "share of new logo + expansion ARR", "", "6020")
    add("MERIT_PCT", merit, "salary increase on Apr 1", "", "6000")
    for lvl in PEOPLE_LEVELS:
        add("HIRE_DELAY_MONTHS", (delays or {}).get(lvl, 0), "months after planned start", lvl, "6000")
    for (lvl, acc_, amt, f, t, note) in fixed:
        add("FIXED", amt, "USD a month", lvl, acc_, label(f), label(t), note)
    return rows


def write_drivers(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["driver_code", "level", "account", "value", "unit", "from_period", "to_period", "note"])
        w.writeheader()
        w.writerows(rows)


def fixed_lines(start, end):
    rows = []
    for e, amt in allocate(583333, [(e, ENT_INFO[e][3]) for e in ENTITIES]).items():
        rows.append((leaf(e, "GA"), "6500", amt, start, end, "office leases ($7.0M a year in all)"))
    for y in sorted(DEPRECIATION):
        f, t = max(start, (y, 1)), min(end, (y, 12))
        if months_between(f, t) >= 0:
            for e, amt in allocate(DEPRECIATION[y], [(e, ENT_INFO[e][3]) for e in ENTITIES]).items():
                rows.append((leaf(e, "GA"), "6700", amt, f, t, "depreciation schedule"))
    return rows


# Budget FY2026 (built Nov 2025): fall customer event planned for November
bud_rates = dict(prod=22000, exp=0.0135, con=0.0002, churn=0.0052)
bud_drivers = Drivers([{k: str(v) for k, v in row.items()}
                       for row in driver_rows(bud_rates, fixed_lines((2026, 1), (2026, 12)), {3, 6, 11}, merit=0.04)])
dec25 = (2025, 12)
BUD_GROWTH = {"AE": 1.5, "SDR": 0.7, "SE": 0.5, "SALES_OPS": 0.4, "MKT": 0.8, "CS": 1.6, "ENG": 4.0, "GA": 1.2}
bacc = {(e, k): 0.0 for e in ENTITIES for k in BUD_GROWTH}
bud_state = {"entities": {}}
for e, share in ENT_SHARE:
    reqs_e = []
    for ym in period_range((2026, 1), (2026, 12)):
        for role, rate in BUD_GROWTH.items():
            bacc[(e, role)] += rate * share
            n = int(bacc[(e, role)] + 1e-9)
            bacc[(e, role)] -= n
            reqs_e += [{"dept": ROLE_LEVEL[role], "role": role, "salary": ROLE_BASE[role] * 1.03 / PLAN_RATE[CCY[e]],
                        "planned_start": date(ym[0], ym[1], 1)}] * n
    bud_state["entities"][e] = {
        "begin_arr": actual[(leaf(e, "CORP"), "M_ARR_END")][dec25],
        "positions": [{"dept": p.dept, "role": p.role, "salary": p.salary_on(date(2025, 12, 31)), "start": p.start}
                      for p in positions if p.entity == e and p.active_at_end(dec25)],
        "reqs": reqs_e}
budget_lc = {}
budget = forecast(bud_state, bud_drivers, (2026, 1), 12, pay_rate={e: BUDGET_RATE[CCY[e]] for e in LOCAL_ENT}, local_out=budget_lc)

# RF Oct-26 (built after the Oct close): Nov-2026 .. Oct-2027, still on the budget's event calendar
oct_rates = dict(prod=15000, exp=0.0130, con=0.0001, churn=0.0060)
oct_rows = driver_rows(oct_rates, fixed_lines((2026, 11), (2027, 10)), {3, 6, 11})
oct_drivers = Drivers([{k: str(v) for k, v in row.items()} for row in oct_rows])
oct31 = date(2026, 10, 31)
oct_state = {"entities": {e: {
    "begin_arr": actual[(leaf(e, "CORP"), "M_ARR_END")][(2026, 10)],
    "positions": [{"dept": p.dept, "role": p.role, "salary": p.salary_on(oct31), "start": p.start}
                  for p in positions if p.entity == e and p.active_at_end((2026, 10))],
    "reqs": [{"dept": q["dept"], "role": q["role"], "salary": q["salary"], "planned_start": date(q["oct"][0], q["oct"][1], 1)}
             for q in reqs if q["entity"] == e and q["oct"] is not None]} for e in ENTITIES}}
rf_oct_lc = {}
rf_oct = forecast(oct_state, oct_drivers, (2026, 11), 12, pay_rate={e: RFO_RATE[CCY[e]] for e in LOCAL_ENT}, local_out=rf_oct_lc)

# ---------------------------------------------------------------- write files


def write_csv(name, header, rows):
    with open(os.path.join(DATA, name), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


write_csv("levels.csv", ["level_code", "level_name", "parent_code", "entity", "department", "pl_function"], LEVELS)
write_csv("entities.csv", ["entity", "legal_name", "currency", "arr_share", "rent_share"],
          [(e, *ENT_INFO[e]) for e in ENTITIES])
write_csv("accounts.csv", ["account_code", "account_name", "sheet", "account_type", "pl_line", "favorable_when",
                           "cash_agent_category", "uk_ca_priced_in"],
          [(*a, "local currency" if a[0] in LOCAL_PRICED else "USD") for a in ACCOUNTS])
write_csv("versions.csv", ["version", "version_type", "first_period", "last_period", "actuals_through", "locked", "agent_may_write"], [
    ("Actuals", "Actuals", "Jan-2025", "Nov-2026", "Nov-2026", "yes", "no"),
    ("FY26 Budget", "Plan", "Jan-2026", "Dec-2026", "", "yes", "no"),
    ("RF Oct-26", "Forecast", "Nov-2026", "Oct-2027", "Oct-2026", "yes", "no"),
    ("RF Nov-26", "Forecast", "Dec-2026", "Nov-2027", "Nov-2026", "no", "yes"),
])
ORDER_L = [l for l, *_ in LEVELS]
ORDER_A = [a[0] for a in ACCOUNTS]


def export(name, version, data, periods):
    rows = []
    for (lvl, a) in sorted(data, key=lambda k: (ORDER_L.index(k[0]), ORDER_A.index(k[1]))):
        rows.append([version, LEVEL_NAME[lvl], a, ACC_NAME[a]] + [data[(lvl, a)].get(p, 0) for p in periods])
    write_csv(name, ["Version", "Level", "Account Code", "Account Name"] + [label(p) for p in periods], rows)


export("adaptive_export_actuals.csv", "Actuals", actual, ACT_PERIODS)
export("adaptive_export_budget_fy26.csv", "FY26 Budget", budget, period_range((2026, 1), (2026, 12)))
export("adaptive_export_rf_oct26.csv", "RF Oct-26", rf_oct, period_range((2026, 11), (2027, 10)))
write_drivers(os.path.join(DATA, "drivers_rf_oct26.csv"), oct_rows)

prow = []
for p in sorted(positions, key=lambda p: p.id):
    if p.end is not None and p.end < date(2026, 1, 1):
        continue
    prow.append([p.id, LEVEL_NAME[p.level], p.entity, ROLE_TITLE[p.role], p.role, "Active" if p.end is None else "Terminated",
                 p.start.isoformat(), p.end.isoformat() if p.end else "", round(p.salary_on(date(2026, 11, 30))), CCY[p.entity], p.req_id, ""])
for q in reqs:
    if q["nov"] is None:
        continue
    prow.append([q["id"], LEVEL_NAME[q["level"]], q["entity"], ROLE_TITLE[q["role"]], q["role"], "Open Req",
                 date(q["nov"][0], q["nov"][1], 1).isoformat(), "", round(q["salary"]), CCY[q["entity"]], "",
                 date(q["oct"][0], q["oct"][1], 1).isoformat() if q["oct"] else ""])
write_csv("adaptive_export_personnel.csv", ["Position ID", "Level", "Entity", "Job Title", "Role Group", "Status", "Start Date",
                                            "End Date", "Annual Salary", "Salary Currency", "Filled Req", "Planned Start in RF Oct-26"], prow)

fx_rows = []
for e in LOCAL_ENT:
    c = ENT_INFO[e][1]
    fx_rows += [("Actuals", c, label(p), *FXR[(p, c)]) for p in ACT_PERIODS]
    fx_rows += [("FY26 Budget", c, label(p), BUDGET_RATE[c], BUDGET_RATE[c]) for p in period_range((2026, 1), (2026, 12))]
    fx_rows += [("RF Oct-26", c, label(p), RFO_RATE[c], RFO_RATE[c]) for p in period_range((2026, 11), (2027, 10))]
write_csv("fx_rates.csv", ["version", "currency", "period", "rate_average", "rate_end"], fx_rows)


def export_local(name, version, data, periods, rate_of, native):
    rows = []
    for (lvl, a) in sorted(data, key=lambda k: (ORDER_L.index(k[0]), ORDER_A.index(k[1]))):
        e = lvl.split("-")[0]
        if e not in LOCAL_ENT or a.startswith("M_"):
            continue
        c = ENT_INFO[e][1]
        if a in LOCAL_PRICED:
            vals = [f"{native[(lvl, a)].get(p, 0):.2f}" for p in periods]
        else:
            vals = [f"{data[(lvl, a)].get(p, 0) / rate_of(p, c):.2f}" for p in periods]
        rows.append([version, LEVEL_NAME[lvl], c, a, ACC_NAME[a]] + vals)
    write_csv(name, ["Version", "Level", "Currency", "Account Code", "Account Name"] + [label(p) for p in periods], rows)


export_local("adaptive_export_actuals_local.csv", "Actuals", actual, ACT_PERIODS, lambda p, c: FXR[(p, c)][0], actual_lc)
export_local("adaptive_export_budget_fy26_local.csv", "FY26 Budget", budget, period_range((2026, 1), (2026, 12)),
             lambda p, c: BUDGET_RATE[c], budget_lc)
export_local("adaptive_export_rf_oct26_local.csv", "RF Oct-26", rf_oct, period_range((2026, 11), (2027, 10)),
             lambda p, c: RFO_RATE[c], rf_oct_lc)

with open(os.path.join(DATA, "northwind_pipeline_2026-11-30.csv"), newline="") as fh:
    pipe = list(csv.DictReader(fh))
dec_pipe = sum(int(p["arr_usd"]) for p in pipe if p["expected_close"].startswith("2026-12") and int(p["stage"]) >= 3)
write_csv("owner_notes.csv", ["note_id", "date", "level", "account", "author_role", "note"], [
    ("N-01", "2026-11-30", "Corporate - US01", "M_ARR_CHURN", "VP Customer Success",
     "Customer C00101 did not renew when its term ended Nov 29; $1,046,917 of ARR churned. It was acquired and moved to the buyer's platform, so it is a one-off, not a trend."),
    ("N-02", "2026-12-02", "Sales - all entities", "M_ARR_NEW", "CRO",
     f"Please add the December stage 3+ pipeline (${dec_pipe:,} of ARR in the CRM export) to the December forecast on top of the normal run rate."),
    ("N-03", "2026-12-01", "R&D - all entities", "6000", "VP Engineering",
     "Engineering hiring keeps landing about a month later than planned. Only 1 of the 3 new November roles started (backfills landed on time), and the rest moved out. Recruiting expects the open reqs to start roughly one month after the dates now in the roster."),
    ("N-04", "2026-11-05", "Marketing - all entities", "6400", "VP Marketing",
     "The fall customer event ran in October, as in prior years; the budget had it in November. From 2027 the calendar stays March, June and October."),
    ("N-05", "2026-11-24", "Corporate - US01", "4000", "Treasurer",
     "Customer C00005 paid its $4,037,049 invoice due Aug 14 on Nov 23. Cash timing only; revenue was recognized as normal."),
    ("N-06", "2026-11-27", "G&A - US01", "6900", "Controller",
     "Customer C00327 has defaulted on two invoices totalling $364,842. We will book a full bad debt reserve in December."),
    ("N-07", "2026-11-15", "Corporate - US01", "5000", "VP Infrastructure",
     "The annual cloud commit prepayment (15% of a year's hosting) is due in January again. It is a prepayment drawn down through the year, not extra hosting expense."),
    ("N-08", "2026-10-22", "G&A - US01", "6900", "Controller",
     "Vendor bill B002581 ($190,328) was paid twice, on Oct 16 and Oct 20. Recovery requested; no expense impact."),
])
write_csv("materiality.csv", ["scope", "account_group", "abs_threshold_usd", "pct_threshold", "rule", "note"], [
    ("month", "Revenue and ARR", 250000, 0.02, "both", "account at Corporate level, current month vs budget"),
    ("month", "Expense", 150000, 0.10, "both", "account by department, current month vs budget"),
    ("ytd", "Revenue and ARR", 500000, 0.01, "both", "year to date vs budget"),
    ("ytd", "Expense", 400000, 0.03, "both", "account by department, year to date vs budget"),
    ("full_year", "Department total", 750000, 0.02, "both", "FY26 outlook (11 actual + 1 forecast) vs budget, every department total"),
    ("forecast_change", "Operating income", 500000, 0.0, "abs", "RF Nov-26 vs RF Oct-26 for the 11 shared months, explain each step of the walk"),
])

print("budget rate", BUDGET_RATE, "RF Oct-26 rate", RFO_RATE)
print("ARR Nov-26 by entity", {e: actual[(leaf(e, "CORP"), "M_ARR_END")][(2026, 11)] for e in ENTITIES})
print("positions", len(prow), "open reqs", sum(1 for q in reqs if q["nov"]), "Dec stage 3+ pipeline", dec_pipe)
for ym in [(2025, 1), (2025, 12), (2026, 6), (2026, 11)]:
    g = sum(actual[(leaf(e, d), "6000")][ym] for e in ENTITIES for d in PEOPLE_LEVELS)
    t = REF[ym]["arr_begin"] * SALARY_PCT_ARR / 12
    by_e = {e: sum(actual[(leaf(e, d), "6000")][ym] for d in PEOPLE_LEVELS) / (t * ENT_INFO[e][2]) - 1 for e in ENTITIES}
    print(label(ym), "salaries", g, f"{g / t - 1:+.2%}", {e: f"{v:+.1%}" for e, v in by_e.items()},
          "HC", sum(actual[(leaf(e, d), "M_HC_END")][ym] for e in ENTITIES for d in PEOPLE_LEVELS))
