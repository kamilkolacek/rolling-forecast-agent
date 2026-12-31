"""Stage 4: every number in the commentary must come from the calculation.

The checker reads each comment, pulls out every figure ($525,443, $1.05M, 2.4%, 283) and
looks for it among the run's own numbers:
  - bva.csv: actual, budget, variance, variance %, FX part and variance at budget rates
  - the forecast walk: each step's operating income and change
  - facts.csv: the supporting figures the run writes (headcount and ramped AEs against budget,
    driver rates, owner-note amounts)
A figure written rounded ($1.05M, 2.4%) matches when a run number rounds to it at the same
precision. Signs are ignored: the words say favorable or unfavorable. Dates, note IDs,
customer IDs and entity codes are skipped. Any figure with no match fails the comment.
"""
import re

from .data import by_department

SKIP_PATTERNS = [
    r"\b[A-Z][a-z]{2}-\d{4}\b",          # Nov-2026
    r"\b(?:19|20)\d{2}\b",               # 2026
    r"\bN-\d+\b", r"\bP-\d+\b",          # note and proposal IDs
    r"\bC\d{5}\b",                       # customer IDs
    r"\b[A-Z]{2}\d{2}\b",                # US01, UK01, CA01
    r"\b[A-Z]\d{6}\b",                   # bill numbers such as B002581
]
FIGURE = re.compile(r"(?P<dollar>\$)?(?P<num>\d[\d,]*(?:\.\d+)?)\s*(?P<unit>%|[KMB]\b| pt\b)?")


def figures_in(text):
    """[(shown text, number, unit, decimals, is_dollar)] for every figure in a comment."""
    clean = text
    for pat in SKIP_PATTERNS:
        clean = re.sub(pat, " ", clean)
    out = []
    for f in FIGURE.finditer(clean):
        num = f.group("num").rstrip(",.")
        if not num:
            continue
        decimals = len(num.split(".")[1]) if "." in num else 0
        out.append((f.group(0).strip(), float(num.replace(",", "")), (f.group("unit") or "").strip(), decimals,
                    bool(f.group("dollar"))))
    return out


def allowed_numbers(bva_rows, walk_rows, facts_rows):
    """Every number a comment may quote, as absolute values; percents as fractions."""
    amounts, fractions = set(), set()
    for r in bva_rows:
        for k in ("actual", "budget", "variance", "variance_at_budget_rate", "variance_fx",
                  "actual_local", "budget_local", "variance_local", "variance_local_fx"):
            if r.get(k, "") not in ("", None):
                amounts.add(abs(float(r[k])))
        if r.get("variance_pct", "") not in ("", None):
            fractions.add(abs(float(r["variance_pct"])))
    for r in walk_rows:
        for k in ("revenue", "cost_of_revenue", "gross_profit", "opex", "operating_income", "change_in_operating_income"):
            if r.get(k, "") not in ("", None):
                amounts.add(abs(float(r[k])))
    for r in facts_rows:
        v = float(r["value"])
        (fractions if r["kind"] == "rate" else amounts).add(abs(v))
    return amounts, fractions


def matches(fig, amounts, fractions):
    shown, num, unit, decimals, _dollar = fig
    if unit in ("%", "pt"):
        return any(round(f * 100, decimals) == num for f in fractions)
    scale = {"K": 1e3, "M": 1e6, "B": 1e9}.get(unit, 1)
    if scale == 1 and decimals == 0:
        return num in amounts
    return any(round(a / scale, decimals) == num for a in amounts)


def check_comment(text, amounts, fractions):
    """Figures in the text that match nothing in the run."""
    return [f[0] for f in figures_in(text) if not matches(f, amounts, fractions)]


def check_commentary(comments, bva_rows, walk_rows, facts_rows):
    """[(line_id, [unmatched figures])] for every comment that fails."""
    amounts, fractions = allowed_numbers(bva_rows, walk_rows, facts_rows)
    out = []
    for c in comments:
        bad = check_comment(c["comment"], amounts, fractions) + check_comment(c.get("evidence", ""), amounts, fractions)
        if bad:
            out.append((c["line_id"], bad))
    return out


def facts(plan, forecast_drivers):
    """Supporting figures a comment may cite, with where each comes from."""
    inp, m, close = plan.inp, plan.model, plan.close
    act, bud = by_department(inp.actuals, m), by_department(inp.budget, m)
    rows = []
    for dept in ("SALES", "MKT", "CS", "RND", "GA"):
        rows.append({"fact": f"{dept} headcount, end of month, actual", "kind": "count", "value": act[(dept, "M_HC_END")][close]})
        rows.append({"fact": f"{dept} headcount, end of month, budget", "kind": "count", "value": bud[(dept, "M_HC_END")][close]})
    rows.append({"fact": "Ramped AEs, actual", "kind": "count", "value": act[("SALES", "M_RAMPED_AE")][close]})
    rows.append({"fact": "Ramped AEs, budget", "kind": "count", "value": bud[("SALES", "M_RAMPED_AE")][close]})
    for code in ("CHURN_RATE", "EXPANSION_RATE", "CONTRACTION_RATE"):
        rows.append({"fact": f"{code}, prior forecast", "kind": "rate", "value": plan.prior_drivers.value(code)})
        rows.append({"fact": f"{code}, new forecast", "kind": "rate", "value": forecast_drivers.value(code)})
    budget_rates = {"CHURN_RATE": "M_ARR_CHURN", "EXPANSION_RATE": "M_ARR_EXPANSION"}
    for code, acc in budget_rates.items():
        b = sum(bud[("CORP", acc)][ym] / bud[("CORP", "M_ARR_BEGIN")][ym] for ym in plan.year) / 12
        rows.append({"fact": f"{code}, FY26 budget average", "kind": "rate", "value": round(b, 4)})
    for n in inp.notes:
        for amount in re.findall(r"\$([\d,]+)", n["note"]):
            rows.append({"fact": f"{n['note_id']} amount", "kind": "amount", "value": int(amount.replace(",", ""))})
    for c in sorted(plan.rates):
        rows.append({"fact": f"{c} rate, new forecast", "kind": "amount", "value": plan.rates[c]})
    return rows
