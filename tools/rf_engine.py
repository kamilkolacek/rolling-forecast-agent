"""Reference driver engine for the rolling forecast agent's sample data (Northwind Cloud, Inc.).

Used by make_sample_data.py (budget and the prior forecast) and reference_calc.py (the new
forecast and the answer keys). Standard library only. Every amount is rounded to whole dollars
at the line where it is calculated, and totals are sums of rounded lines, so everything ties.

The spend ratios are the ones the cash forecast agent's simulator uses for Northwind
(kamilkolacek/cash-forecast-agent, config/company.yaml), so the two agents describe one company.
"""
from __future__ import annotations

import calendar
import csv
from collections import defaultdict
from datetime import date

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
ENTITIES = ["US01", "UK01", "CA01"]
DEPTS = ["CORP", "SALES", "MKT", "CS", "RND", "GA"]
PEOPLE_LEVELS = ["SALES", "MKT", "CS", "RND", "GA"]  # departments with people


def leaf(entity, dept):
    return f"{entity}-{dept}"


LEAF_LEVELS = [leaf(e, d) for e in ENTITIES for d in DEPTS]


# ---------------------------------------------------------------- periods
def label(ym):
    y, m = ym
    return f"{MONTHS[m - 1]}-{y}"


def parse_label(s):
    mon, y = s.split("-")
    return (int(y), MONTHS.index(mon) + 1)


def add_months(ym, n):
    y, m = ym
    k = y * 12 + (m - 1) + n
    return (k // 12, k % 12 + 1)


def months_between(a, b):
    """Whole months from a to b (b - a)."""
    return (b[0] * 12 + b[1]) - (a[0] * 12 + a[1])


def period_range(start, end):
    out, p = [], start
    while months_between(p, end) >= 0:
        out.append(p)
        p = add_months(p, 1)
    return out


def ym_of(d: date):
    return (d.year, d.month)


def month_end(ym):
    return date(ym[0], ym[1], calendar.monthrange(ym[0], ym[1])[1])


def r(x):
    """Round half away from zero to whole dollars."""
    return int(x + 0.5) if x >= 0 else -int(-x + 0.5)


def allocate(total, shares):
    """Split a whole-dollar total across levels by share; the last level takes the rounding."""
    out, used = {}, 0
    for i, (lvl, s) in enumerate(shares):
        if i == len(shares) - 1:
            out[lvl] = total - used
        else:
            out[lvl] = r(total * s)
            used += out[lvl]
    return out


# ---------------------------------------------------------------- drivers
class Drivers:
    """Driver set read from a drivers CSV (driver_code, level, account, value, unit, from_period, to_period, note)."""

    def __init__(self, rows):
        self.rows = rows
        self.scalar = {}
        self.by_level = defaultdict(dict)
        self.fixed = []  # (level, account, amount, from_ym, to_ym)
        for row in rows:
            code, lvl, val = row["driver_code"], row["level"], float(row["value"])
            if code == "FIXED":
                self.fixed.append((lvl, row["account"], val, parse_label(row["from_period"]), parse_label(row["to_period"])))
            elif lvl in ("", "ALL"):
                self.scalar[code] = val
            else:
                self.by_level[code][lvl] = val

    @classmethod
    def from_csv(cls, path):
        with open(path, newline="") as f:
            return cls(list(csv.DictReader(f)))

    def get(self, code, level=None, default=None):
        if level is not None and level in self.by_level.get(code, {}):
            return self.by_level[code][level]
        if code in self.scalar:
            return self.scalar[code]
        if default is not None:
            return default
        raise KeyError(f"driver {code} level {level} missing")

    def shares(self, code, keys=PEOPLE_LEVELS):
        return [(k, self.by_level[code][k]) for k in keys]

    def fixed_amount(self, level, account, ym):
        return sum(a for (l, acc, a, f, t) in self.fixed
                   if l == level and acc == account and months_between(f, ym) >= 0 and months_between(ym, t) >= 0)

    def fixed_keys(self):
        return sorted({(l, acc) for (l, acc, *_rest) in self.fixed})


def month_code(prefix, ym):
    return f"{prefix}_{MONTHS[ym[1] - 1].upper()}"


def marketing_total(drivers, begin, ym):
    """Northwind's marketing rule: a share of ARR, with event months weighted double."""
    weights = [drivers.get(f"MKT_WEIGHT_{m.upper()}") for m in MONTHS]
    scale = 12 / sum(weights)
    return r(begin * drivers.get("MKT_PCT_ARR") * scale * drivers.get(month_code("MKT_WEIGHT", ym)))


# ---------------------------------------------------------------- the engine
def owned(lvl, acc):
    """Accounts the formulas own; FIXED rows on them are added to the formula, not written alone."""
    dept = lvl.split("-")[1]
    return (dept, acc) in {("CORP", "5000"), ("CORP", "M_ARR_NEW"), ("MKT", "6400")} or acc in ("6200", "6900")


def forecast(state, drivers, start, n_months, merit_month=4, pay_rate=None, local_out=None):
    """Run the driver forecast, entity by entity.

    state: {"entities": {entity: {"begin_arr", "positions", "reqs"}}}
      positions  list of dicts: dept, role, salary (current annual), start (date)
      reqs       list of dicts: dept, role, salary, planned_start (date, first of month)
    Company-wide spend (hosting, software, marketing, other) is a share of consolidated ARR, as in the cash
    agent, split across entities by the ENTITY_SHARE_* drivers and across departments by ALLOC_*.
    Returns {(leaf level, account): {ym: amount}} for GL and metric accounts, in USD.
    pay_rate: {entity: USD per unit} for entities that pay salaries in local currency (UK01 GBP, CA01 CAD). Their roster
      salaries are local amounts; salaries, employer taxes and bonus are worked out in local currency to the cent and
      translated at this rate. If local_out is a dict, those local amounts are written into it.
    """
    pay_rate = pay_rate or {}
    out = defaultdict(dict)
    months = [add_months(start, i) for i in range(n_months)]
    begin = {e: state["entities"][e]["begin_arr"] for e in ENTITIES}
    heads = []
    for e in ENTITIES:
        for p in state["entities"][e]["positions"]:
            heads.append({"entity": e, "dept": p["dept"], "role": p["role"], "salary": float(p["salary"]),
                          "start": ym_of(p["start"]), "req": False})
        for q in state["entities"][e]["reqs"]:
            delay = int(drivers.get("HIRE_DELAY_MONTHS", q["dept"], 0))
            heads.append({"entity": e, "dept": q["dept"], "role": q["role"], "salary": float(q["salary"]),
                          "start": add_months(ym_of(q["planned_start"]), delay), "req": True})
    merit = drivers.get("MERIT_PCT")
    sw_dept, oth_dept = drivers.shares("ALLOC_SOFTWARE"), drivers.shares("ALLOC_OTHER")
    for ym in months:
        active = [h for h in heads if months_between(h["start"], ym) >= 0]

        def salary_now(h):
            s = h["salary"]
            if ym[1] >= merit_month and months_between(start, (ym[0], merit_month)) >= 0 \
                    and months_between(h["start"], (ym[0], 1)) > 0:
                s *= 1 + merit
            return s

        total_begin = sum(begin.values())
        bookings = 0
        for e in ENTITIES:
            c = leaf(e, "CORP")
            ramped = sum(1 for h in active if h["entity"] == e and h["role"] == "AE"
                         and months_between(h["start"], ym) >= drivers.get("AE_RAMP_MONTHS"))
            new = r(ramped * drivers.get("NEW_ARR_PER_RAMPED_AE") * drivers.get(month_code("SEAS", ym))) \
                + r(drivers.fixed_amount(c, "M_ARR_NEW", ym))  # approved overlay for known deals
            b = begin[e]
            exp = r(b * drivers.get("EXPANSION_RATE"))
            con = r(b * drivers.get("CONTRACTION_RATE"))
            churn = r(b * drivers.get("CHURN_RATE"))
            end = b + new + exp - con - churn
            for acc, v in (("M_ARR_BEGIN", b), ("M_ARR_NEW", new), ("M_ARR_EXPANSION", exp),
                           ("M_ARR_CONTRACTION", con), ("M_ARR_CHURN", churn), ("M_ARR_END", end),
                           ("4000", r((b + end) / 2 / 12))):
                out[(c, acc)][ym] = v
            out[(leaf(e, "SALES"), "M_RAMPED_AE")][ym] = ramped
            bookings += new + exp
            begin[e] = end
        ent = lambda code: drivers.shares(code, ENTITIES)  # noqa: E731
        host = allocate(r(total_begin * drivers.get("HOSTING_PCT_ARR")), ent("ENTITY_SHARE_HOSTING"))
        mkt = allocate(marketing_total(drivers, total_begin, ym), ent("ENTITY_SHARE_MARKETING"))
        sw = allocate(r(total_begin * drivers.get("SOFTWARE_PCT_ARR")), ent("ENTITY_SHARE_SOFTWARE"))
        oth = allocate(r(total_begin * drivers.get("OTHER_PCT_ARR")), ent("ENTITY_SHARE_OTHER"))
        comm = allocate(r(bookings * drivers.get("COMMISSION_PCT")), ent("ENTITY_SHARE_COMMISSION"))
        for e in ENTITIES:
            out[(leaf(e, "CORP"), "5000")][ym] = host[e] + r(drivers.fixed_amount(leaf(e, "CORP"), "5000", ym))
            out[(leaf(e, "MKT"), "6400")][ym] = mkt[e] + r(drivers.fixed_amount(leaf(e, "MKT"), "6400", ym))
            out[(leaf(e, "SALES"), "6020")][ym] = comm[e]
            swd, othd = allocate(sw[e], sw_dept), allocate(oth[e], oth_dept)
            for d in PEOPLE_LEVELS:
                lv = leaf(e, d)
                mine = [h for h in active if h["entity"] == e and h["dept"] == d]
                if e in pay_rate:  # salaries set in local currency
                    sal_lc = round(sum(salary_now(h) for h in mine) / 12, 2)
                    lc = {"6000": sal_lc, "6010": round(sal_lc * drivers.get("TAX_BEN_PCT"), 2),
                          "6030": round(sal_lc * drivers.get("BONUS_PCT"), 2)}
                    for acc, v in lc.items():
                        out[(lv, acc)][ym] = r(v * pay_rate[e])
                        if local_out is not None:
                            local_out.setdefault((lv, acc), {})[ym] = v
                else:
                    sal = r(sum(salary_now(h) for h in mine) / 12)
                    out[(lv, "6000")][ym] = sal
                    out[(lv, "6010")][ym] = r(sal * drivers.get("TAX_BEN_PCT"))
                    out[(lv, "6030")][ym] = r(sal * drivers.get("BONUS_PCT"))
                out[(lv, "6200")][ym] = swd[d] + r(drivers.fixed_amount(lv, "6200", ym))
                out[(lv, "6900")][ym] = othd[d] + r(drivers.fixed_amount(lv, "6900", ym))
                out[(lv, "M_HC_END")][ym] = len(mine)
                out[(lv, "M_HIRES")][ym] = sum(1 for h in mine if h["req"] and h["start"] == ym)
        for (lvl, acc) in drivers.fixed_keys():
            if owned(lvl, acc):
                continue
            out[(lvl, acc)][ym] = r(drivers.fixed_amount(lvl, acc, ym))
    return out
