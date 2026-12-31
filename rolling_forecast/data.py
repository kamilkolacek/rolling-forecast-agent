"""Stage 1: load the Adaptive-style exports in data/ into plain dicts.

Every series is keyed by (leaf level code, account code), for example ("US01-SALES", "6000"),
and holds {(year, month): amount}. USD exports hold whole dollars; the _local exports hold
UK01 GL lines in GBP and CA01 GL lines in CAD, to the cent.

Nothing here reads the answer_key_*.csv files. Only the tests may.
"""
import csv
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
DEPTS = ["CORP", "SALES", "MKT", "CS", "RND", "GA"]          # leaf departments in each entity
PEOPLE_DEPTS = ["SALES", "MKT", "CS", "RND", "GA"]            # departments with people
DEPT_NAMES = {"CORP": "Corporate", "SALES": "Sales", "MKT": "Marketing",
              "CS": "Customer Success", "RND": "R&D", "GA": "G&A"}
ID_COLUMNS = ("Version", "Level", "Currency", "Account Code", "Account Name")


# ---------------------------------------------------------------- months
def month_label(ym):
    """(2026, 12) -> 'Dec-2026', the period label Adaptive uses."""
    return f"{MONTHS[ym[1] - 1]}-{ym[0]}"


def parse_month(text):
    """'Dec-2026' or '2026-12' -> (2026, 12)."""
    if text[:4].isdigit():
        return int(text[:4]), int(text[5:7])
    mon, year = text.split("-")
    return int(year), MONTHS.index(mon) + 1


def shift(ym, n):
    """The month n months after ym (n can be negative)."""
    k = ym[0] * 12 + ym[1] - 1 + n
    return k // 12, k % 12 + 1


def gap(a, b):
    """Whole months from a to b; positive when b is later."""
    return (b[0] - a[0]) * 12 + (b[1] - a[1])


def months(first, last):
    """Every month from first to last, both included."""
    return [shift(first, i) for i in range(gap(first, last) + 1)]


def round_dollars(x):
    """Round half away from zero to whole dollars (Python's round() rounds half to even)."""
    return int(x + 0.5) if x >= 0 else -int(-x + 0.5)


# ---------------------------------------------------------------- files
def read_csv(name, folder=DATA_DIR):
    with open(Path(folder) / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class Model:
    """The model's dimensions: levels, entities, accounts and versions."""

    def __init__(self, folder=DATA_DIR):
        self.folder = Path(folder)
        self.levels = read_csv("levels.csv", folder)
        self.code_of = {l["level_name"]: l["level_code"] for l in self.levels}
        self.name_of = {l["level_code"]: l["level_name"] for l in self.levels}
        self.leaves = [l["level_code"] for l in self.levels if l["department"]]
        self.dept_of = {l["level_code"]: l["department"] for l in self.levels if l["department"]}
        self.entity_of = {l["level_code"]: l["entity"] for l in self.levels if l["entity"]}
        self.entities = [l["level_code"] for l in self.levels if l["parent_code"] == "TOTAL"]
        ents = {e["entity"]: e for e in read_csv("entities.csv", folder)}
        self.currency = {e: ents[e]["currency"] for e in self.entities}
        self.local_entities = [e for e in self.entities if self.currency[e] != "USD"]
        self.accounts = {a["account_code"]: a for a in read_csv("accounts.csv", folder)}
        self.account_order = list(self.accounts)
        # UK01 and CA01 payroll is priced in GBP and CAD; every other line is priced in USD
        self.local_priced = {a for a, x in self.accounts.items() if x["uk_ca_priced_in"] == "local currency"}
        self.versions = {v["version"]: v for v in read_csv("versions.csv", folder)}

    def leaf(self, entity, dept):
        return f"{entity}-{dept}"

    def currency_of(self, level):
        return self.currency[self.entity_of[level]]

    def is_metric(self, account):
        return account.startswith("M_")

    def is_local_gl(self, level, account):
        """A UK01 or CA01 GL line, which Adaptive stores in GBP or CAD."""
        return self.entity_of[level] in self.local_entities and not self.is_metric(account)

    def sort_key(self, key):
        level, account = key
        return self.leaves.index(level), self.account_order.index(account)


def load_export(name, model, as_float=False, folder=None):
    """A wide export -> {(level code, account): {ym: amount}}."""
    out = {}
    for row in read_csv(name, folder or model.folder):
        key = (model.code_of[row["Level"]], row["Account Code"])
        out[key] = {parse_month(k): (float(v) if as_float else int(v))
                    for k, v in row.items() if k not in ID_COLUMNS}
    return out


def load_fx(model):
    """{(version, currency, ym): (average rate, month-end rate)}, USD per unit."""
    return {(x["version"], x["currency"], parse_month(x["period"])): (float(x["rate_average"]), float(x["rate_end"]))
            for x in read_csv("fx_rates.csv", model.folder)}


def load_personnel(model):
    """One dict a position, with dates kept as ISO text (they compare correctly as text)."""
    people = []
    for p in read_csv("adaptive_export_personnel.csv", model.folder):
        people.append({"id": p["Position ID"], "level": model.code_of[p["Level"]], "entity": p["Entity"],
                       "title": p["Job Title"], "role": p["Role Group"], "status": p["Status"],
                       "start": p["Start Date"], "end": p["End Date"], "salary": int(p["Annual Salary"]),
                       "currency": p["Salary Currency"]})
    return people


def load_reference(model):
    """The cash agent's frozen Northwind facts: consolidated {ym: row} and by entity {(ym, entity): row}."""
    cons = {parse_month(x["month"]): x for x in read_csv("northwind_reference_monthly.csv", model.folder)}
    ent = {(parse_month(x["month"]), x["entity"]): x for x in read_csv("northwind_reference_by_entity.csv", model.folder)}
    fx = {(parse_month(x["month"]), x["currency"]): (float(x["rate_average"]), float(x["rate_end"]))
          for x in read_csv("northwind_reference_fx.csv", model.folder)}
    return cons, ent, fx


def by_department(series, model):
    """Add the three entities together: {(dept, account): {ym: amount}}."""
    out = {}
    for (level, account), values in series.items():
        target = out.setdefault((model.dept_of[level], account), {})
        for ym, v in values.items():
            target[ym] = target.get(ym, 0) + v
    return out


class Inputs:
    """Everything one monthly run reads, loaded once."""

    def __init__(self, folder=DATA_DIR):
        m = self.model = Model(folder)
        self.actuals = load_export("adaptive_export_actuals.csv", m)
        self.budget = load_export("adaptive_export_budget_fy26.csv", m)
        self.prior = load_export("adaptive_export_rf_oct26.csv", m)
        self.actuals_lc = load_export("adaptive_export_actuals_local.csv", m, as_float=True)
        self.budget_lc = load_export("adaptive_export_budget_fy26_local.csv", m, as_float=True)
        self.prior_lc = load_export("adaptive_export_rf_oct26_local.csv", m, as_float=True)
        self.fx = load_fx(m)
        self.people = load_personnel(m)
        self.drivers_prior = read_csv("drivers_rf_oct26.csv", m.folder)
        self.notes = read_csv("owner_notes.csv", m.folder)
        self.pipeline = read_csv("northwind_pipeline_2026-11-30.csv", m.folder)
        self.materiality = {(x["scope"], x["account_group"]): x for x in read_csv("materiality.csv", m.folder)}
        self.ref, self.ref_entity, self.ref_fx = load_reference(m)

    def version(self, name):
        return self.model.versions[name]
