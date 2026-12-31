"""Stage 2: read and check a driver CSV.

A driver file has one row a driver: driver_code, level, account, value, unit, from_period,
to_period, note. Three kinds of row:
  - a company-wide driver, level blank (CHURN_RATE, SEAS_DEC, MKT_WEIGHT_OCT ...)
  - a driver by level: an entity (ENTITY_SHARE_*) or a department (ALLOC_*, HIRE_DELAY_MONTHS)
  - FIXED: a scheduled USD amount a month on one leaf level and account, from_period to
    to_period (rent, depreciation, approved one-offs such as a bad debt reserve)
"""
import csv
from pathlib import Path

from .data import DEPTS, MONTHS, PEOPLE_DEPTS, gap, parse_month

COLUMNS = ["driver_code", "level", "account", "value", "unit", "from_period", "to_period", "note"]
REQUIRED = (["NEW_ARR_PER_RAMPED_AE", "AE_RAMP_MONTHS", "EXPANSION_RATE", "CONTRACTION_RATE", "CHURN_RATE",
             "HOSTING_PCT_ARR", "SOFTWARE_PCT_ARR", "MKT_PCT_ARR", "OTHER_PCT_ARR", "TAX_BEN_PCT", "BONUS_PCT",
             "COMMISSION_PCT", "MERIT_PCT"]
            + [f"SEAS_{m.upper()}" for m in MONTHS] + [f"MKT_WEIGHT_{m.upper()}" for m in MONTHS])
ENTITY_SPLITS = ["ENTITY_SHARE_HOSTING", "ENTITY_SHARE_MARKETING", "ENTITY_SHARE_SOFTWARE",
                 "ENTITY_SHARE_OTHER", "ENTITY_SHARE_COMMISSION"]
DEPT_SPLITS = ["ALLOC_SOFTWARE", "ALLOC_OTHER"]
RATES = ["EXPANSION_RATE", "CONTRACTION_RATE", "CHURN_RATE"]


class DriverSet:
    def __init__(self, rows):
        self.rows = [dict(r) for r in rows]
        self.company, self.by_level, self.fixed = {}, {}, []
        for r in self.rows:
            value = float(r["value"])
            if r["driver_code"] == "FIXED":
                self.fixed.append({"level": r["level"], "account": r["account"], "amount": value,
                                   "first": parse_month(r["from_period"]), "last": parse_month(r["to_period"])})
            elif r["level"] in ("", "ALL"):
                self.company[r["driver_code"]] = value
            else:
                self.by_level.setdefault(r["driver_code"], {})[r["level"]] = value

    @classmethod
    def read(cls, path):
        with open(path, newline="", encoding="utf-8") as f:
            return cls(list(csv.DictReader(f)))

    def value(self, code, level=None, default=None):
        """A driver's value, by level if the file has one for that level."""
        if level is not None and level in self.by_level.get(code, {}):
            return self.by_level[code][level]
        if code in self.company:
            return self.company[code]
        if default is not None:
            return default
        raise KeyError(f"driver {code} is missing" + (f" for {level}" if level else ""))

    def split(self, code, keys):
        """[(key, share), ...] in the order given."""
        return [(k, self.by_level[code][k]) for k in keys]

    def scheduled(self, level, account, ym):
        """Sum of FIXED amounts on this level and account in this month."""
        return sum(f["amount"] for f in self.fixed
                   if f["level"] == level and f["account"] == account and gap(f["first"], ym) >= 0 and gap(ym, f["last"]) >= 0)

    def scheduled_lines(self):
        return sorted({(f["level"], f["account"]) for f in self.fixed})

    def write(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore", restval="")
            w.writeheader()
            w.writerows(self.rows)


def check_drivers(ds, entities, leaves):
    """Every reason a driver set can't be used, as plain sentences. Empty = fine."""
    problems = []
    for code in REQUIRED:
        if code not in ds.company:
            problems.append(f"{code} is missing")
    for code in ENTITY_SPLITS + DEPT_SPLITS:
        keys = entities if code in ENTITY_SPLITS else PEOPLE_DEPTS
        got = ds.by_level.get(code, {})
        if sorted(got) != sorted(keys):
            problems.append(f"{code} needs one row for each of {', '.join(keys)}")
        elif abs(sum(got.values()) - 1) > 1e-9:
            problems.append(f"{code} shares add to {sum(got.values()):.6f}, not 1")
    for code in RATES:
        if code in ds.company and not 0 <= ds.company[code] < 0.2:
            problems.append(f"{code} {ds.company[code]} is outside 0 to 20% a month")
    for dept, delay in ds.by_level.get("HIRE_DELAY_MONTHS", {}).items():
        if dept not in DEPTS or delay != int(delay) or delay < 0:
            problems.append(f"HIRE_DELAY_MONTHS for {dept} must be a whole number of months, 0 or more")
    for f in ds.fixed:
        if f["level"] not in leaves:
            problems.append(f"FIXED row on {f['level']} is not a leaf level")
        if gap(f["first"], f["last"]) < 0:
            problems.append(f"FIXED row on {f['level']} {f['account']} ends before it starts")
    return problems
