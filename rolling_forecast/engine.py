"""Stage 2: the driver engine.

Given the approved drivers, each entity's ending ARR for the closed month and the people
(active positions and open reqs), it works out every forecast line, month by month:

  ARR bridge    new logo = ramped AEs x productivity x seasonality (+ any approved overlay)
                expansion, contraction, churn = beginning ARR x rate
                ending ARR = beginning + new + expansion - contraction - churn
  Revenue       (beginning + ending ARR) / 2 / 12, per entity
  Company spend hosting, software, marketing and other spend are shares of consolidated
                beginning ARR (marketing weights event months double), split to entities by the
                ENTITY_SHARE_* drivers and to departments by ALLOC_*; commissions are a share of
                new logo + expansion ARR
  People        salaries = active positions and reqs (from their start month, after any hire
                delay) / 12, with merit from April for anyone who started before January;
                taxes and bonus are shares of salaries. UK01 and CA01 salaries are in GBP and
                CAD: worked out to the cent in local currency, then translated at the rate.
  Fixed lines   rent, depreciation and approved one-offs come from FIXED rows

Every amount is rounded to whole dollars where it is calculated, and every total is a sum of
rounded lines, so everything ties. This file is written separately from tools/rf_engine.py,
which built the answer keys, so the tests compare two independent calculations.
"""
from .data import MONTHS, PEOPLE_DEPTS, gap, round_dollars, shift


def split_whole(total, shares):
    """Split whole dollars by share; the last key takes the rounding so the parts add up."""
    parts, used = {}, 0
    for i, (key, share) in enumerate(shares):
        if i == len(shares) - 1:
            parts[key] = total - used
        else:
            parts[key] = round_dollars(total * share)
            used += parts[key]
    return parts


def build_heads(model, people, drivers):
    """Active positions, then open reqs, in personnel-sheet order, entity by entity.

    Each head: entity, dept, role, annual salary (in the entity's currency), start month and
    whether it is a req. A req starts HIRE_DELAY_MONTHS (for its department) after its date."""
    heads = []
    for e in model.entities:
        for status in ("Active", "Open Req"):
            for p in people:
                if p["entity"] != e or p["status"] != status:
                    continue
                dept = model.dept_of[p["level"]]
                start = (int(p["start"][:4]), int(p["start"][5:7]))
                is_req = status == "Open Req"
                if is_req:
                    start = shift(start, int(drivers.value("HIRE_DELAY_MONTHS", dept, 0)))
                heads.append({"entity": e, "dept": dept, "role": p["role"], "salary": float(p["salary"]),
                              "start": start, "req": is_req})
    return heads


# Lines where a FIXED row is added to the formula's amount instead of standing alone
FORMULA_LINES = {("CORP", "5000"), ("CORP", "M_ARR_NEW"), ("MKT", "6400")}
FORMULA_ACCOUNTS = {"6200", "6900"}


class Forecast:
    """USD amounts by (leaf level, account) and month, plus GBP/CAD amounts for UK01 and CA01 GL lines."""

    def __init__(self, usd, local, months_):
        self.usd, self.local, self.months = usd, local, months_

    def put(self, level, account, ym, value):
        self.usd.setdefault((level, account), {})[ym] = value


def run(model, drivers, begin_arr, people, first, n_months, pay_rates):
    """Forecast n_months from first. begin_arr: {entity: ARR at the start}. pay_rates: {entity: USD per unit}
    for entities that pay in local currency."""
    months_ = [shift(first, i) for i in range(n_months)]
    fc = Forecast({}, {}, months_)
    payroll_lc = {}
    heads = build_heads(model, people, drivers)
    arr = dict(begin_arr)
    d = drivers.value
    weights = [d(f"MKT_WEIGHT_{m.upper()}") for m in MONTHS]
    software_split, other_split = drivers.split("ALLOC_SOFTWARE", PEOPLE_DEPTS), drivers.split("ALLOC_OTHER", PEOPLE_DEPTS)

    def fixed(level, account, ym):
        return round_dollars(drivers.scheduled(level, account, ym))

    for ym in months_:
        on_payroll = [h for h in heads if gap(h["start"], ym) >= 0]
        merit_applies = ym[1] >= 4 and gap(first, (ym[0], 4)) >= 0  # April falls inside the forecast

        def annual_salary(h):
            if merit_applies and gap(h["start"], (ym[0], 1)) > 0:  # started before January 1
                return h["salary"] * (1 + d("MERIT_PCT"))
            return h["salary"]

        # ---- ARR bridge, entity by entity
        company_begin = sum(arr.values())
        bookings = 0
        for e in model.entities:
            corp = model.leaf(e, "CORP")
            ramped = sum(1 for h in on_payroll if h["entity"] == e and h["role"] == "AE"
                         and gap(h["start"], ym) >= d("AE_RAMP_MONTHS"))
            new = round_dollars(ramped * d("NEW_ARR_PER_RAMPED_AE") * d(f"SEAS_{MONTHS[ym[1] - 1].upper()}")) \
                + fixed(corp, "M_ARR_NEW", ym)
            begin = arr[e]
            exp = round_dollars(begin * d("EXPANSION_RATE"))
            con = round_dollars(begin * d("CONTRACTION_RATE"))
            churn = round_dollars(begin * d("CHURN_RATE"))
            end = begin + new + exp - con - churn
            for account, v in (("M_ARR_BEGIN", begin), ("M_ARR_NEW", new), ("M_ARR_EXPANSION", exp),
                               ("M_ARR_CONTRACTION", con), ("M_ARR_CHURN", churn), ("M_ARR_END", end)):
                fc.put(corp, account, ym, v)
            fc.put(corp, "4000", ym, round_dollars((begin + end) / 2 / 12))
            fc.put(model.leaf(e, "SALES"), "M_RAMPED_AE", ym, ramped)
            bookings += new + exp
            arr[e] = end

        # ---- company-wide spend, split to entities
        def to_entities(total, code):
            return split_whole(total, drivers.split(code, model.entities))
        event_scale = 12 / sum(weights)
        hosting = to_entities(round_dollars(company_begin * d("HOSTING_PCT_ARR")), "ENTITY_SHARE_HOSTING")
        marketing = to_entities(round_dollars(company_begin * d("MKT_PCT_ARR") * event_scale
                                              * d(f"MKT_WEIGHT_{MONTHS[ym[1] - 1].upper()}")), "ENTITY_SHARE_MARKETING")
        software = to_entities(round_dollars(company_begin * d("SOFTWARE_PCT_ARR")), "ENTITY_SHARE_SOFTWARE")
        other = to_entities(round_dollars(company_begin * d("OTHER_PCT_ARR")), "ENTITY_SHARE_OTHER")
        commissions = to_entities(round_dollars(bookings * d("COMMISSION_PCT")), "ENTITY_SHARE_COMMISSION")

        for e in model.entities:
            fc.put(model.leaf(e, "CORP"), "5000", ym, hosting[e] + fixed(model.leaf(e, "CORP"), "5000", ym))
            fc.put(model.leaf(e, "MKT"), "6400", ym, marketing[e] + fixed(model.leaf(e, "MKT"), "6400", ym))
            fc.put(model.leaf(e, "SALES"), "6020", ym, commissions[e])
            sw_by_dept, other_by_dept = split_whole(software[e], software_split), split_whole(other[e], other_split)
            for dept in PEOPLE_DEPTS:
                level = model.leaf(e, dept)
                mine = [h for h in on_payroll if h["entity"] == e and h["dept"] == dept]
                if e in pay_rates:  # salaries in GBP or CAD
                    sal = round(sum(annual_salary(h) for h in mine) / 12, 2)
                    local = {"6000": sal, "6010": round(sal * d("TAX_BEN_PCT"), 2), "6030": round(sal * d("BONUS_PCT"), 2)}
                    for account, v in local.items():
                        payroll_lc.setdefault((level, account), {})[ym] = v
                        fc.put(level, account, ym, round_dollars(v * pay_rates[e]))
                else:
                    sal = round_dollars(sum(annual_salary(h) for h in mine) / 12)
                    fc.put(level, "6000", ym, sal)
                    fc.put(level, "6010", ym, round_dollars(sal * d("TAX_BEN_PCT")))
                    fc.put(level, "6030", ym, round_dollars(sal * d("BONUS_PCT")))
                fc.put(level, "6200", ym, sw_by_dept[dept] + fixed(level, "6200", ym))
                fc.put(level, "6900", ym, other_by_dept[dept] + fixed(level, "6900", ym))
                fc.put(level, "M_HC_END", ym, len(mine))
                fc.put(level, "M_HIRES", ym, sum(1 for h in mine if h["req"] and h["start"] == ym))

        # ---- FIXED rows that stand alone (rent, depreciation, other scheduled lines)
        for level, account in drivers.scheduled_lines():
            dept = model.dept_of[level]
            if (dept, account) in FORMULA_LINES or (account in FORMULA_ACCOUNTS and dept in PEOPLE_DEPTS):
                continue
            current = fc.usd.get((level, account), {}).get(ym, 0)
            fc.put(level, account, ym, current + fixed(level, account, ym))

    # ---- GBP and CAD for every UK01 and CA01 GL line
    for key, values in fc.usd.items():
        level, account = key
        if not model.is_local_gl(level, account):
            continue
        rate = pay_rates[model.entity_of[level]]
        if account in model.local_priced:
            fc.local[key] = payroll_lc[key]
        else:  # priced in USD: the GBP or CAD figure is USD / rate
            fc.local[key] = {ym: round(v / rate, 2) for ym, v in values.items()}
    return fc


def pl_summary(series, months_, dept_of=None):
    """Revenue, cost of revenue (hosting + Customer Success), gross profit, opex and operating income.

    series is keyed by (level, account); dept_of maps a leaf level to its department (leave it out
    for series already by department)."""
    rev = cor = opx = 0
    for (level, account), values in series.items():
        dept = dept_of[level] if dept_of else level
        amount = sum(values.get(ym, 0) for ym in months_)
        if account.startswith("4"):
            rev += amount
        elif account.startswith("5") or (account.startswith("6") and dept == "CS"):
            cor += amount
        elif account.startswith("6"):
            opx += amount
    return {"revenue": rev, "cost_of_revenue": cor, "gross_profit": rev - cor, "opex": opx,
            "operating_income": rev - cor - opx}
