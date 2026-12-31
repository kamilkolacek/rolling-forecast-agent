"""Stage 3: trailing six-month driver statistics.

For the six months to the close (Jun to Nov for a November close), Python measures what the
business actually did, so Claude's driver review starts from facts, not impressions:
  - churn, expansion and contraction as a share of beginning ARR (Corporate, all entities)
  - new logo ARR per ramped AE, divided by that month's seasonality index

Churn is defined once: churned ARR / beginning ARR. Where an owner note names a one-off
amount on an ARR line (a customer that left for a reason that won't recur), the statistic is
shown both with and without it. Notes are evidence: the amount is read so a person can see
both figures, and nothing in a note changes a driver by itself.

Suggested values round the way a planner would: rates to 0.01 point, productivity to $1,000.
"""
import re

from .data import MONTHS, by_department, shift

FLOW_RATES = {"CHURN_RATE": "M_ARR_CHURN", "EXPANSION_RATE": "M_ARR_EXPANSION", "CONTRACTION_RATE": "M_ARR_CONTRACTION"}
ONE_OFF_WORDS = ("one-off", "one off", "one-time", "one time", "non-recurring")
DOLLARS = re.compile(r"\$([\d,]+(?:\.\d+)?)")


def note_one_offs(notes, trailing):
    """{(account, ym): [(note_id, amount)]} for notes on an ARR line that call an amount a one-off."""
    out = {}
    for n in notes:
        text = n["note"].lower()
        ym = (int(n["date"][:4]), int(n["date"][5:7]))
        if not n["account"].startswith("M_ARR_") or ym not in trailing or not any(w in text for w in ONE_OFF_WORDS):
            continue
        found = DOLLARS.search(n["note"])
        if found:
            out.setdefault((n["account"], ym), []).append((n["note_id"], float(found.group(1).replace(",", ""))))
    return out


def trailing_stats(inp, close, prior_drivers):
    """Rows for driver_stats.csv."""
    act = by_department(inp.actuals, inp.model)
    trailing = [shift(close, -i) for i in range(5, -1, -1)]
    one_offs = note_one_offs(inp.notes, trailing)
    rule = f"mean of {MONTHS[trailing[0][1] - 1]}-{MONTHS[close[1] - 1]} {close[0]} monthly values; rates to 0.01 pt, productivity to $1,000, seasonality-adjusted"

    def mean_rate(account, exclude):
        total = 0.0
        for ym in trailing:
            adj = sum(a for _id, a in one_offs.get((account, ym), [])) if exclude else 0
            total += (act[("CORP", account)][ym] - adj) / act[("CORP", "M_ARR_BEGIN")][ym]
        return total / len(trailing)

    rows = []
    for code, account in FLOW_RATES.items():
        notes_here = sorted({nid for (acc, _ym), items in one_offs.items() if acc == account for nid, _a in items})
        value = mean_rate(account, exclude=True)
        rows.append({"driver_code": code, "trailing_6m": round(value, 6), "current_value": prior_drivers.value(code),
                     "suggested_value": round(value, 4),
                     "one_offs_excluded": " ".join(notes_here), "rule": rule})
        if notes_here:
            rows.append({"driver_code": f"{code} incl. {' '.join(notes_here)}", "trailing_6m": round(mean_rate(account, False), 6),
                         "current_value": prior_drivers.value(code), "suggested_value": "", "one_offs_excluded": "", "rule": rule})
    per_ae = sum(act[("CORP", "M_ARR_NEW")][ym]
                 / (act[("SALES", "M_RAMPED_AE")][ym] * prior_drivers.value(f"SEAS_{MONTHS[ym[1] - 1].upper()}"))
                 for ym in trailing) / len(trailing)
    rows.append({"driver_code": "NEW_ARR_PER_RAMPED_AE", "trailing_6m": round(per_ae, 6),
                 "current_value": prior_drivers.value("NEW_ARR_PER_RAMPED_AE"),
                 "suggested_value": round(per_ae / 1000) * 1000, "one_offs_excluded": "", "rule": rule})
    return rows


STATS_COLUMNS = ["driver_code", "trailing_6m", "current_value", "suggested_value", "one_offs_excluded", "rule"]
