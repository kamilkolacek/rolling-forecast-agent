"""Stage 2: walk operating income from last month's forecast to the new one.

Sequential substitution, always in this fixed order, so each step's effect is its own line:
  1. FX: last month's GBP and CAD payroll at the new rate (amounts unchanged)
  2. the closed month's actuals, the roster and req dates, on last month's drivers
  3. the trailing-six-month rates and AE productivity
  4. the hire delay
  5. each other approved change (scheduled amounts, calendars), in the order approved
The walk covers only the months both forecasts share. Changing the order changes the size of
each step slightly, which is why the order is fixed and the memo says so.
"""
from .data import by_department, month_label, round_dollars
from .engine import pl_summary, run

TRAILING_CODES = {"CHURN_RATE", "EXPANSION_RATE", "CONTRACTION_RATE", "NEW_ARR_PER_RAMPED_AE"}


def step_kind(proposal_rows):
    codes = {r["driver_code"] for r in proposal_rows}
    if codes <= TRAILING_CODES:
        return "trailing"
    if codes == {"HIRE_DELAY_MONTHS"}:
        return "hire_delay"
    return "other"


def walk_steps(approved):
    """[(label, [proposal ids])] in the fixed order. approved: {proposal_id: [rows]} in approval order."""
    trailing = [pid for pid, rows in approved.items() if step_kind(rows) == "trailing"]
    delay = [pid for pid, rows in approved.items() if step_kind(rows) == "hire_delay"]
    steps = []
    if trailing:
        notes = sorted({n for pid in trailing for r in approved[pid] for n in r["note_ids"].split() if n})
        steps.append(("Churn, expansion, contraction and AE productivity to trailing six months"
                      + (f" ({', '.join(notes)})" if notes else ""), trailing))
    for pid in delay:
        steps.append((approved[pid][0]["summary"], [pid]))
    for pid, rows in approved.items():
        if step_kind(rows) == "other":
            steps.append((rows[0]["summary"], [pid]))
    return steps


def forecast_walk(inp, base_rows, approved, apply_fn, ds_class, shared, start_arr, pay_rates, prior_label, new_label):
    """Rows for forecast_walk: step, label, revenue, cost_of_revenue, gross_profit, opex, operating_income, change."""
    m = inp.model
    out = []

    def add(label, pl):
        prev = out[-1]["operating_income"] if out else None
        out.append({"step": len(out), "label": label, **pl,
                    "change_in_operating_income": "" if prev is None else pl["operating_income"] - prev})

    add(f"{prior_label}, {_span(shared)}", pl_summary(by_department(inp.prior, m), shared))
    # FX: the prior forecast's GBP and CAD payroll translated at the new rate
    retranslated = {}
    for key, values in inp.prior.items():
        if m.is_local_gl(*key) and key[1] in m.local_priced:
            rate = pay_rates[m.entity_of[key[0]]]
            retranslated[key] = {ym: round_dollars(v * rate) for ym, v in inp.prior_lc[key].items()}
        else:
            retranslated[key] = values
    names = sorted(m.currency[e] for e in m.local_entities)
    add(f"FX: UK01 and CA01 payroll ({' and '.join(names)}) at the new month-end rate (local amounts unchanged)",
        pl_summary(by_department(retranslated, m), shared))

    def engine_pl(rows):
        fc = run(m, ds_class(rows), start_arr, inp.people, shared[0], len(shared), pay_rates)
        return pl_summary(fc.usd, shared, m.dept_of)

    add("Closed month's actuals, roster and requisition dates (last month's drivers)", engine_pl(base_rows))
    done = []
    for label, pids in walk_steps(approved):
        done += pids
        add(label, engine_pl(apply_fn(base_rows, {p: approved[p] for p in done})))
    last = {k: out[-1][k] for k in ("revenue", "cost_of_revenue", "gross_profit", "opex", "operating_income")}
    out.append({"step": len(out), "label": f"{new_label}, same {len(shared)} months", **last,
                "change_in_operating_income": last["operating_income"] - out[0]["operating_income"]})
    return out


def _span(ms):
    return f"{month_label(ms[0])} to {month_label(ms[-1])}"


def walk_markdown(rows, threshold):
    lines = ["# Forecast walk", "",
             "Operating income, last month's forecast to this one, over the months both cover. "
             "Steps run in a fixed order (FX, actuals and roster, trailing rates, hire delay, then each approved change); "
             "a different order would change the size of each step slightly.", "",
             "| Step | What changed | Operating income | Change |", "|---|---|---|---|"]
    for r in rows:
        chg = r["change_in_operating_income"]
        lines.append(f"| {r['step']} | {r['label']} | ${r['operating_income']:,} | "
                     f"{'' if chg == '' else ('+' if chg >= 0 else '-') + '$' + format(abs(chg), ',')} |")
    big = [r for r in rows[1:-1] if r["change_in_operating_income"] != "" and abs(r["change_in_operating_income"]) >= threshold]
    lines += ["", f"Steps of ${threshold:,.0f} or more, which the memo explains: "
              + (", ".join(f"step {r['step']}" for r in big) if big else "none") + "."]
    return "\n".join(lines) + "\n"
