"""Stage 5: the one-page forecast memo for the CFO.

Headline, the walk from last month's forecast, the FY26 outlook (consolidated and by entity),
approved commentary only, and open questions for budget owners. Draft commentary never appears:
until a person approves it, the memo says the commentary is waiting for review.
"""
from .data import by_department, month_label
from .engine import pl_summary


def money(v, signed=False):
    sign = ("+" if v > 0 else "-" if v < 0 else "") if signed else ("-" if v < 0 else "")
    return f"{sign}${abs(v):,.0f}"


def millions(v, signed=False):
    sign = ("+" if v > 0 else "-" if v < 0 else "") if signed else ("-" if v < 0 else "")
    return f"{sign}${abs(v) / 1e6:,.2f}M"


def memo_markdown(plan, forecast, walk, bva_rows, comments, decisions, guard_rows, threshold):
    inp, m = plan.inp, plan.model
    rf = by_department(forecast.usd, m)
    pl12 = pl_summary(forecast.usd, plan.window, m.dept_of)
    end_arr = rf[("CORP", "M_ARR_END")][plan.window[-1]]
    act_pl = pl_summary(inp.actuals, plan.ytd, m.dept_of)
    dec_pl = pl_summary(forecast.usd, plan.window[:1], m.dept_of)
    bud_pl = pl_summary(inp.budget, plan.year, m.dept_of)
    out_rev, out_oi = act_pl["revenue"] + dec_pl["revenue"], act_pl["operating_income"] + dec_pl["operating_income"]
    new, prior = plan.new["version"], plan.prior["version"]
    span = f"{month_label(plan.window[0])} to {month_label(plan.window[-1])}"
    fx_total = sum(r["variance_fx"] for r in bva_rows if r["scope"] == "full_year")
    approved = [c for c in comments if c.get("status") == "Approved"]

    lines = [f"# {new}: rolling forecast memo", "",
             f"Northwind Cloud, Inc. (fictional) · close of {month_label(plan.close)} · prepared by the rolling forecast agent for review. "
             "All figures are synthetic.", "",
             "## Headline", "",
             f"- **{new}, {span}:** revenue {millions(pl12['revenue'])}, operating income {millions(pl12['operating_income'])}, "
             f"ending ARR {millions(end_arr)}.",
             f"- **FY{str(plan.close[0])[2:]} outlook** (actuals to {month_label(plan.close)} plus the {month_label(plan.window[0])} forecast): "
             f"revenue {millions(out_rev)}, {millions(out_rev - bud_pl['revenue'], True)} against budget; operating income "
             f"{millions(out_oi)}, {millions(out_oi - bud_pl['operating_income'], True)} against budget, of which "
             f"{millions(-fx_total, True)} is the weaker pound and Canadian dollar on UK and Canadian payroll.",
             f"- **Against {prior}:** operating income for the {len(plan.shared)} shared months moves "
             f"{money(walk[-1]['change_in_operating_income'], True)} (walk below).", "",
             f"Rates: GBP {plan.rates['GBP']:.4f} and CAD {plan.rates['CAD']:.4f} USD, the {month_label(plan.close)} month-end rates, "
             "held flat for all 12 months.", "",
             "## Walk from last month's forecast", "",
             "The steps always run in this order; a different order would change the size of each step slightly.", "",
             "| Step | Operating income | Change |", "|---|---|---|"]
    for w in walk:
        chg = w["change_in_operating_income"]
        lines.append(f"| {w['label']} | {money(w['operating_income'])} | {'' if chg == '' else money(chg, True)} |")
    big = [w for w in walk[1:-1] if w["change_in_operating_income"] != "" and abs(w["change_in_operating_income"]) >= threshold]
    if big:
        lines += ["", "Steps of " + money(threshold) + " or more: " + "; ".join(
            f"{w['label']} ({money(w['change_in_operating_income'], True)})" for w in big) + "."]

    lines += ["", "## FY26 outlook by department and entity", "",
              "| Department | Outlook net cost | Budget | Variance | of which FX | Over threshold |", "|---|---|---|---|---|---|"]
    for r in bva_rows:
        if r["scope"] == "full_year":
            lines.append(f"| {r['level']} | {money(r['actual'])} | {money(r['budget'])} | {money(r['variance'], True)} | "
                         f"{money(r['variance_fx'], True)} | {'yes' if r['flagged'] == 'yes' else 'no'} |")
    lines += ["", "Net cost counts revenue as negative, so a negative variance is favorable.", "",
              "| Entity | Operating income | Budget | Variance | at budget rates | FX | In local currency |",
              "|---|---|---|---|---|---|---|"]
    for r in bva_rows:
        if r["scope"] == "full_year_entity":
            local = "" if r["currency"] == "USD" else \
                f"{r['currency']} {r['actual_local']:,.0f} vs {r['budget_local']:,.0f}"
            lines.append(f"| {r['level']} | {money(r['actual'])} | {money(r['budget'])} | {money(r['variance'], True)} | "
                         f"{money(r['variance_at_budget_rate'], True)} | {money(r['variance_fx'], True)} | {local} |")

    lines += ["", "## Commentary on lines over materiality", ""]
    if approved:
        for c in approved:
            when = {"month": month_label(plan.close), "ytd": "year to date", "full_year": "FY26 outlook"}.get(c["scope"], c["scope"])
            lines.append(f"- **{c['account_label']}, {c['level']}, {when}** ({c['class']}): {c['comment']}")
        lines += ["", f"Approved by {', '.join(sorted({c['approved_by'] for c in approved}))}."]
    else:
        flagged = sum(1 for r in bva_rows if r["flagged"] == "yes")
        lines.append(f"{flagged} lines are over materiality. Their commentary is waiting for review and is not shown until approved.")

    rejected = {}
    for r in decisions:
        if r["decision"] == "reject":
            rejected.setdefault(r["proposal_id"], r)
    lines += ["", "## Open questions for budget owners", ""]
    questions = [f"{r['summary']}: rejected by {r['decided_by']}, so it is not in the forecast. "
                 f"The evidence is in driver_decisions.csv ({r['proposal_id']})." for r in rejected.values()]
    questions += [f"{c['level']} {c['account_label']}: cause unconfirmed; the budget owner is asked to confirm."
                  for c in approved if "unconfirmed" in c["comment"].lower()]
    lines += [f"- {q}" for q in questions] or ["- None."]

    fails = [g for g in guard_rows if g["pass"] != "yes"]
    lines += ["", "## Checks", "",
              f"Sanity checks: {len(guard_rows) - len(fails)} of {len(guard_rows)} pass. "
              "Nothing has been loaded into Adaptive: the import files wait for the FP&A lead, who checks the manifest's "
              "control totals and loads them."]
    return "\n".join(lines) + "\n"
