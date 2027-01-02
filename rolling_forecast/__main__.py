"""Command line.

The monthly run, after the close:
    python3 -m rolling_forecast 2026-11
    python3 -m rolling_forecast 2026-11 --decisions examples/sample-run/driver_decisions.csv \\
        --commentary examples/sample-run/commentary.csv

Driver review (stage 3), after /driver-review in Claude Code has written the proposals:
    python3 -m rolling_forecast effects output/2026-11/driver_proposals.csv
    python3 -m rolling_forecast approve output/2026-11/driver_proposals.csv --by "Your Name" --note "why"

Commentary (stage 4), after /variance-commentary has written the drafts:
    python3 -m rolling_forecast check-commentary output/2026-11/commentary_draft.csv
    python3 -m rolling_forecast approve-commentary output/2026-11/commentary_draft.csv --by "Your Name"

Round trip (stage 5), after someone has loaded the import and exported RF Nov-26 again:
    python3 -m rolling_forecast verify output/2026-11/import_manifest.json rf_nov26_gl.csv rf_nov26_metrics.csv

Files written to output/<month>/: tieout.md, driver_stats.csv, forecast.csv, forecast_walk.md (and .csv),
bva.csv, facts.csv, the import files and import_manifest.json, forecast_memo.md and run_log.csv.
"""
import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from .bva import BvA, COLUMNS as BVA_COLUMNS, fx_check_row
from .commentary_check import check_commentary, facts
from .data import DATA_DIR, month_label
from .drivers import DriverSet
from .fx import rate_rows
from .guards import sanity_checks
from .import_file import ImportRefused, verify, write_import
from .memo import memo_markdown
from .plan import RunPlan
from .review import (APPROVED_DRIVERS_FILE, DECISIONS_FILE, PROPOSAL_COLUMNS, add_effects,
                     apply_proposals, approve, approve_comments, approved_only, check_comments, check_decisions,
                     check_proposals, read_rows, write_rows)
from .stats import STATS_COLUMNS, trailing_stats
from .tieout import failures, run_tieout, tieout_markdown
from .walk import forecast_walk, walk_markdown

OUTPUT_DIR = Path("output")
LOG_FILE = DATA_DIR / "approval_log.csv"
COMMENTARY_FILE = DATA_DIR / "commentary.csv"
WALK_COLUMNS = ["step", "label", "revenue", "cost_of_revenue", "gross_profit", "opex", "operating_income",
                "change_in_operating_income"]


def shown(path):
    try:
        return str(Path(path).resolve().relative_to(Path.cwd()))
    except ValueError:
        return str(path)


def month_of(path_or_month):
    """'2026-11' from a month argument or from a path inside output/2026-11/."""
    for part in reversed(Path(path_or_month).parts):
        if len(part) == 7 and part[4] == "-" and part[:4].isdigit():
            return part
    return "2026-11"


# ---------------------------------------------------------------- the monthly run
def monthly_run(close, out_root=OUTPUT_DIR, decisions_path=DECISIONS_FILE, commentary_path=COMMENTARY_FILE, quiet=False):
    """Run everything for one close. Returns (exit code, dict of results for tests)."""
    say = (lambda *a: None) if quiet else print
    plan = RunPlan(close)
    out = Path(out_root) / plan.label
    out.mkdir(parents=True, exist_ok=True)
    result = {"plan": plan, "out": out}

    # ---- stage 1: tie-out
    checks = run_tieout(plan.inp, plan.close)
    result["tieout"] = checks
    title = f"Tie-out, close of {month_label(plan.close)}"
    (out / "tieout.md").write_text(tieout_markdown(checks, title), encoding="utf-8")
    bad = failures(checks)
    if bad:
        say(f"Tie-out: {len(checks) - len(bad)} of {len(checks)} data checks pass")
        for c in bad:
            say(f"  FAIL {c['check']}: expected {c['expected']}, got {c['got']}")
        say("Stopping: fix the data before forecasting.")
        return 1, result

    # ---- stage 3, first half: trailing statistics
    stats = trailing_stats(plan.inp, plan.close, plan.prior_drivers)
    write_rows(out / "driver_stats.csv", stats, STATS_COLUMNS)
    result["stats"] = stats

    # ---- approved driver changes
    if not Path(decisions_path).exists():
        # The BvA FX check and the walk check need the forecast, so this run has only the data checks.
        say(f"Tie-out: {len(checks)} of {len(checks)} data checks pass; the BvA FX and walk checks run with the forecast")
        say(f"\nNo driver decisions in {shown(decisions_path)}. Next:")
        say(f"  1. In Claude Code, run /driver-review (writes {shown(out / 'driver_proposals.csv')}).")
        say(f"  2. python3 -m rolling_forecast effects {shown(out / 'driver_proposals.csv')}")
        say(f'  3. Write approve or reject on each proposal, then: python3 -m rolling_forecast approve {shown(out / "driver_proposals.csv")} --by "Your Name"')
        say("  To try the reviewed sample instead: add --decisions examples/sample-run/driver_decisions.csv")
        return 1, result
    decisions = read_rows(decisions_path)
    problems = check_decisions(decisions)
    if problems:
        say("Stopping: the driver decisions are incomplete: " + "; ".join(problems))
        return 1, result
    approved = approved_only(decisions)
    drivers = plan.drivers(approved)
    drivers.write(out / f"drivers_{plan.new['version'].lower().replace(' ', '_').replace('-', '')}.csv")
    result["drivers"] = drivers

    # ---- stage 2: engine, sanity checks, walk
    fc = plan.forecast(approved)
    result["forecast"] = fc
    guard_rows = sanity_checks(plan, fc, approved)
    result["guards"] = guard_rows
    write_forecast(out / "forecast.csv", plan, fc)
    if any(g["pass"] != "yes" for g in guard_rows):
        for g in guard_rows:
            if g["pass"] != "yes":
                say(f"  STOP {g['check']}: {g['note']}")
        say("Stopping: a sanity check failed. A person should look before anything else is written.")
        return 1, result
    walk = forecast_walk(plan.inp, plan.base_rows, approved, apply_proposals, DriverSet, plan.shared, plan.start_arr,
                         plan.pay_rates, plan.prior["version"], plan.new["version"])
    result["walk"] = walk
    threshold = float(plan.inp.materiality[("forecast_change", "Operating income")]["abs_threshold_usd"])
    (out / "forecast_walk.md").write_text(walk_markdown(walk, threshold), encoding="utf-8")
    write_rows(out / "forecast_walk.csv", walk, WALK_COLUMNS)
    walk_check = {"check": f"Forecast walk closes to {plan.new['version']}", "expected": walk[-1]["operating_income"],
                  "got": walk[-2]["operating_income"], "pass": "yes" if walk[-1]["operating_income"] == walk[-2]["operating_income"] else "no",
                  "note": ""}

    # ---- stage 4: BvA and commentary
    bva = BvA(plan, fc)
    bva_rows = bva.rows()
    result["bva"] = bva_rows
    write_rows(out / "bva.csv", bva_rows, BVA_COLUMNS)
    fact_rows = facts(plan, drivers)
    write_rows(out / "facts.csv", fact_rows, ["fact", "kind", "value"])
    checks += [fx_check_row(bva.fx_check_misses), walk_check]
    result["tieout"] = checks
    (out / "tieout.md").write_text(tieout_markdown(checks, title) + guards_markdown(guard_rows), encoding="utf-8")
    comments = read_rows(commentary_path) if Path(commentary_path).exists() else []
    names = {f"{r['scope']}:{r['level']}:{r['account']}": r["account_name"] for r in bva_rows}
    for c in comments:
        c["account_label"] = names.get(c["line_id"], c["account"])
    comment_problems = []
    if comments:
        comment_problems = check_comments(comments, bva_rows, check_commentary(comments, bva_rows, walk, fact_rows), plan.inp.notes)
        if any(c.get("status") != "Approved" for c in comments):
            comment_problems.append("not every comment is Approved")
    if comment_problems:
        say("Commentary not used in the memo: " + "; ".join(comment_problems))
        comments = []
    result["comments"] = comments

    # ---- stage 5: import files and memo
    fx_rows = rate_rows(plan.new["version"], plan.rates, plan.window, month_label)
    approval_ids = sorted({r["approval_id"] for r in decisions if r.get("approval_id")}
                          | {c["approval_id"] for c in comments if c.get("approval_id")})
    try:
        manifest = write_import(out, plan, fc, drivers, fx_rows, approval_ids)
    except ImportRefused as err:
        say(f"Import refused: {err}")
        return 1, result
    result["manifest"] = manifest
    memo = memo_markdown(plan, fc, walk, bva_rows, comments, decisions, guard_rows, threshold)
    (out / "forecast_memo.md").write_text(memo, encoding="utf-8")
    write_run_log(out, plan, decisions_path, commentary_path if comments else None, manifest)

    # One count for the whole tie-out, the same as tieout.md: the data checks plus the BvA FX and walk checks.
    late_bad = failures(checks)
    say(f"Tie-out: {len(checks) - len(late_bad)} of {len(checks)} checks pass")
    for c in late_bad:
        say(f"  FAIL {c['check']}: expected {c['expected']}, got {c['got']}")
    pl = next(c for c in manifest["control_totals"] if c["rows"] == "operating_income")
    rev = next(c for c in manifest["control_totals"] if c["rows"] == "revenue")
    say(f"\n{plan.new['version']}, {manifest['periods'][0]} to {manifest['periods'][-1]}: revenue ${rev['sum_all_cells']:,}, "
        f"operating income ${pl['sum_all_cells']:,}")
    say(f"Walk from {plan.prior['version']}: {walk[-1]['change_in_operating_income']:+,} over {len(plan.shared)} shared months")
    say(f"BvA: {sum(1 for r in bva_rows if r['flagged'] == 'yes')} lines over materiality"
        + ("" if comments else "; commentary waiting for /variance-commentary and approval"))
    say(f"Import files for {manifest['target_version']} written for review; nothing was loaded into Adaptive.")
    say(f"Wrote everything to {shown(out)}")
    return 0, result


def guards_markdown(rows):
    lines = ["", "## Sanity checks on the new forecast", "", "| Check | Result | Note |", "|---|---|---|"]
    lines += [f"| {g['check']} | {'PASS' if g['pass'] == 'yes' else 'FAIL'} | {g['note']} |" for g in rows]
    return "\n".join(lines) + "\n"


def write_forecast(path, plan, fc):
    m = plan.model
    labels = [month_label(ym) for ym in plan.window]
    rows = [{"level": m.name_of[l], "account": a, "account_name": m.accounts[a]["account_name"],
             **{month_label(ym): fc.usd[(l, a)][ym] for ym in plan.window}}
            for (l, a) in sorted(fc.usd, key=m.sort_key)]
    write_rows(path, rows, ["level", "account", "account_name"] + labels)


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_run_log(out, plan, decisions_path, commentary_path, manifest):
    when = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = [{"run_at": when, "kind": "input", "file": p.name, "sha256": file_hash(p)}
            for p in sorted(plan.model.folder.glob("*.csv")) if not p.name.startswith("answer_key")
            and p.name not in ("approval_log.csv", "driver_decisions.csv", "commentary.csv", "drivers_rf_nov26_approved.csv")]
    for p in (decisions_path, commentary_path):
        if p:
            rows.append({"run_at": when, "kind": "approvals", "file": shown(p), "sha256": file_hash(p)})
    for name, digest in manifest["sha256"].items():
        rows.append({"run_at": when, "kind": "output", "file": name, "sha256": digest})
    write_rows(out / "run_log.csv", rows, ["run_at", "kind", "file", "sha256"])


# ---------------------------------------------------------------- subcommands
def cmd_effects(argv):
    p = argparse.ArgumentParser(prog="python3 -m rolling_forecast effects")
    p.add_argument("proposals")
    p.add_argument("--month", default=None, help="the close, e.g. 2026-11 (default: from the path)")
    a = p.parse_args(argv)
    plan = RunPlan(a.month or month_of(a.proposals))
    rows = read_rows(a.proposals)
    problems = check_proposals(rows, DriverSet(plan.base_rows), plan.inp.notes, plan.model.leaves, plan.window)
    if problems:
        print("Proposals have problems:\n  " + "\n  ".join(problems))
        return 1
    add_effects(rows, plan.operating_income)
    write_rows(a.proposals, rows, PROPOSAL_COLUMNS)
    seen = set()
    for r in rows:
        if r["proposal_id"] not in seen:
            seen.add(r["proposal_id"])
            print(f"  {r['proposal_id']}  {r['oi_effect_12m']:>+12,}  {r['summary']}  (Claude: {r['claude_recommends']})")
    print(f"Effects on 12-month operating income written to {shown(a.proposals)}")
    return 0


def cmd_approve(argv):
    p = argparse.ArgumentParser(prog="python3 -m rolling_forecast approve")
    p.add_argument("proposals", help="driver_proposals.csv with approve or reject in every decision cell")
    p.add_argument("--by", required=True, help="the reviewer's name, recorded with every decision")
    p.add_argument("--note", default="")
    p.add_argument("--month", default=None)
    p.add_argument("--out", default=DECISIONS_FILE, type=Path)
    p.add_argument("--log", default=LOG_FILE, type=Path)
    p.add_argument("--drivers-out", default=APPROVED_DRIVERS_FILE, type=Path)
    a = p.parse_args(argv)
    plan = RunPlan(a.month or month_of(a.proposals))
    rows = read_rows(a.proposals)
    problems = check_proposals(rows, DriverSet(plan.base_rows), plan.inp.notes, plan.model.leaves, plan.window)
    try:
        yes, no = approve(rows, problems, a.by, a.note, a.out, a.log)
    except ValueError as err:
        print(f"Not approved: {err}")
        return 1
    plan.drivers(approved_only(read_rows(a.out))).write(a.drivers_out)
    print(f"{yes} proposals approved and {no} rejected by {a.by.strip()}: {shown(a.out)}, drivers in {shown(a.drivers_out)}")
    print(f"Logged in {shown(a.log)}")
    return 0


def _run_files(month, out_root):
    run = Path(out_root) / month
    needed = [run / "bva.csv", run / "forecast_walk.csv", run / "facts.csv"]
    missing = [shown(x) for x in needed if not x.exists()]
    if missing:
        raise FileNotFoundError(f"run python3 -m rolling_forecast {month} first ({', '.join(missing)} missing)")
    return [read_rows(x) for x in needed]


def cmd_check_commentary(argv, approve_too=False):
    p = argparse.ArgumentParser(prog="python3 -m rolling_forecast " + ("approve-commentary" if approve_too else "check-commentary"))
    p.add_argument("draft")
    p.add_argument("--month", default=None)
    p.add_argument("--run-root", default=OUTPUT_DIR, type=Path, help="folder holding <month>/bva.csv (default output/)")
    if approve_too:
        p.add_argument("--by", required=True)
        p.add_argument("--note", default="")
        p.add_argument("--out", default=COMMENTARY_FILE, type=Path)
        p.add_argument("--log", default=LOG_FILE, type=Path)
    a = p.parse_args(argv)
    month = a.month or month_of(a.draft)
    try:
        bva_rows, walk_rows, fact_rows = _run_files(month, a.run_root)
    except FileNotFoundError as err:
        print(err)
        return 1
    plan = RunPlan(month)
    comments = read_rows(a.draft)
    problems = check_comments(comments, bva_rows, check_commentary(comments, bva_rows, walk_rows, fact_rows), plan.inp.notes)
    if not approve_too:
        print("Commentary check: " + ("all figures match the run" if not problems else "FAIL\n  " + "\n  ".join(problems)))
        return 1 if problems else 0
    try:
        n = approve_comments(comments, problems, a.by, a.note, a.out, a.log)
    except ValueError as err:
        print(f"Not approved: {err}")
        return 1
    print(f"{n} comments approved by {a.by.strip()} into {shown(a.out)}; logged in {shown(a.log)}")
    return 0


def cmd_verify(argv):
    p = argparse.ArgumentParser(prog="python3 -m rolling_forecast verify")
    p.add_argument("manifest")
    p.add_argument("exports", nargs="+")
    a = p.parse_args(argv)
    manifest = json.loads(Path(a.manifest).read_text(encoding="utf-8"))
    plan = RunPlan(month_of(a.manifest))
    diffs = verify(manifest, a.exports, plan.model)
    if diffs:
        print("Round trip FAILS: the re-export doesn't match the manifest:\n  " + "\n  ".join(diffs))
        return 1
    print(f"Round trip passes: {manifest['target_version']} matches every control total in the manifest.")
    return 0


def main(argv):
    if argv and argv[0] in ("effects", "approve", "check-commentary", "approve-commentary", "verify"):
        cmd, rest = argv[0], argv[1:]
        return {"effects": cmd_effects, "approve": cmd_approve, "verify": cmd_verify,
                "check-commentary": cmd_check_commentary,
                "approve-commentary": lambda x: cmd_check_commentary(x, approve_too=True)}[cmd](rest)
    p = argparse.ArgumentParser(prog="python3 -m rolling_forecast", description="Roll the forecast after a close.")
    p.add_argument("month", help="the month that just closed, e.g. 2026-11")
    p.add_argument("--decisions", default=DECISIONS_FILE, type=Path, help="driver decisions (default data/driver_decisions.csv)")
    p.add_argument("--commentary", default=COMMENTARY_FILE, type=Path, help="approved commentary (default data/commentary.csv)")
    p.add_argument("--out", default=OUTPUT_DIR, type=Path, help="output folder (default output/)")
    a = p.parse_args(argv)
    try:
        code, _ = monthly_run(a.month, a.out, a.decisions, a.commentary)
    except ValueError as err:
        print(f"Stopping: {err}")
        return 1
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
