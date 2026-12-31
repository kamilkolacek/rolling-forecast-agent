"""Stage 3: Claude's driver proposals, their effect, and a person's decisions.

The flow:
    1. python3 -m rolling_forecast 2026-11 writes driver_stats.csv and stops: no approved drivers yet.
    2. /driver-review (in Claude Code) reads the statistics, the owner notes and the pipeline and
       writes output/2026-11/driver_proposals.csv: one or more rows a proposal, each with its
       old value, new value, evidence and the owner notes it rests on.
    3. python3 -m rolling_forecast effects output/2026-11/driver_proposals.csv fills in each
       proposal's effect on operating income over the 12 months (Python, not Claude).
    4. A person writes approve or reject in the decision column of every proposal, then runs
           python3 -m rolling_forecast approve output/2026-11/driver_proposals.csv --by "Name"
       which writes data/driver_decisions.csv and the approved driver set, and adds a line per
       proposal to data/approval_log.csv (added to, never rewritten).
    5. The engine reads only approved changes. A rejected or undecided proposal never reaches it.

Owner notes are evidence. A proposal can cite a note, but nothing in a note changes a driver.
"""
import csv
from datetime import datetime, timezone
from pathlib import Path

from .data import DATA_DIR, gap, parse_month
from .safe_csv import safe_row

PROPOSAL_COLUMNS = ["proposal_id", "driver_code", "level", "account", "old_value", "new_value", "from_period",
                    "to_period", "class", "note_ids", "evidence", "summary", "claude_recommends", "oi_effect_12m",
                    "decision"]
DECISION_COLUMNS = PROPOSAL_COLUMNS + ["decided_by", "decided_at", "approval_id"]
LOG_COLUMNS = ["approval_id", "approved_at", "approved_by", "item_type", "item_id", "what", "decision", "note"]
DECISIONS_FILE = DATA_DIR / "driver_decisions.csv"
APPROVED_DRIVERS_FILE = DATA_DIR / "drivers_rf_nov26_approved.csv"
CLASSES = ("run-rate", "timing", "one-off", "volume")


def read_rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_rows(path, rows, columns):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore", restval="")
        w.writeheader()
        for r in rows:
            w.writerow(safe_row(r))


def group(rows):
    """{proposal_id: [rows]} keeping file order."""
    out = {}
    for r in rows:
        out.setdefault(r["proposal_id"], []).append(r)
    return out


def _num(text):
    return float(str(text).replace(",", ""))


def check_proposals(rows, base, notes, leaves, window):
    """Every reason a proposals file can't be used, as plain sentences. Empty = fine."""
    problems, note_ids = [], {n["note_id"] for n in notes}
    known = set(base.company) | set(base.by_level)
    for pid, items in group(rows).items():
        if len({r["decision"].strip().lower() for r in items}) > 1:
            problems.append(f"{pid}: every row of a proposal needs the same decision")
        for r in items:
            code = r["driver_code"]
            if r["class"] not in CLASSES:
                problems.append(f"{pid}: class must be one of {', '.join(CLASSES)}")
            if not r["evidence"].strip():
                problems.append(f"{pid}: evidence is empty")
            for nid in r["note_ids"].split():
                if nid not in note_ids:
                    problems.append(f"{pid}: note {nid} is not in owner_notes.csv")
            if r.get("claude_recommends", "approve") not in ("approve", "reject"):
                problems.append(f"{pid}: claude_recommends must be approve or reject")
            if r["decision"].strip().lower() not in ("", "approve", "reject"):
                problems.append(f"{pid}: decision must be approve, reject or blank")
            try:
                new = _num(r["new_value"])
            except ValueError:
                problems.append(f"{pid}: new_value {r['new_value']!r} is not a number")
                continue
            if code == "FIXED":
                if r["level"] not in leaves:
                    problems.append(f"{pid}: a FIXED amount needs a leaf level such as US01-GA")
                try:
                    first, last = parse_month(r["from_period"]), parse_month(r["to_period"])
                except (ValueError, IndexError):
                    problems.append(f"{pid}: from_period and to_period must be months such as Dec-2026")
                    continue
                if gap(window[0], first) < 0 or gap(last, window[-1]) < 0 or gap(first, last) < 0:
                    problems.append(f"{pid}: FIXED periods must sit inside the forecast window")
            elif code not in known:
                problems.append(f"{pid}: {code} is not a driver in the current set")
            else:
                current = base.value(code, r["level"] or None)
                if r["old_value"] == "" or abs(_num(r["old_value"]) - current) > 1e-12:
                    problems.append(f"{pid}: old_value {r['old_value']} for {code} {r['level']} doesn't match the current {current:g}")
                if new == current:
                    problems.append(f"{pid}: new_value is the same as the current value")
    return problems


def apply_proposals(base_rows, proposals):
    """The base driver rows with these proposals applied: changed values, plus any FIXED rows added."""
    rows = [dict(r) for r in base_rows]
    for pid, items in proposals.items():
        for p in items:
            note = f"{p['summary']} ({pid}" + (f", {p['note_ids']})" if p["note_ids"] else ")")
            if p["driver_code"] == "FIXED":
                rows.append({"driver_code": "FIXED", "level": p["level"], "account": p["account"], "value": p["new_value"],
                             "unit": "USD a month", "from_period": p["from_period"], "to_period": p["to_period"], "note": note})
                continue
            for r in rows:
                if r["driver_code"] == p["driver_code"] and r["level"] == p["level"]:
                    r["value"], r["note"] = p["new_value"], note
    return rows


def approved_only(decided_rows):
    """{proposal_id: rows} for approved proposals, in file order."""
    return {pid: items for pid, items in group(decided_rows).items() if items[0]["decision"].strip().lower() == "approve"}


def add_effects(rows, oi_of):
    """Fill oi_effect_12m: operating income with this proposal alone, less without it. oi_of(proposals) -> int."""
    base_oi = oi_of({})
    for pid, items in group(rows).items():
        effect = oi_of({pid: items}) - base_oi
        for r in items:
            r["oi_effect_12m"] = effect
    return rows


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def next_approval_ids(log_path, n, prefix):
    existing = read_rows(log_path) if Path(log_path).exists() else []
    start = len(existing) + 1
    return [f"{prefix}-{i:04d}" for i in range(start, start + n)]


def append_log(log_path, entries):
    log_path = Path(log_path)
    new = not log_path.exists()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=LOG_COLUMNS, extrasaction="ignore")
        if new:
            w.writeheader()
        for e in entries:
            w.writerow(safe_row(e))


def approve(rows, problems, by, note, decisions_path, log_path):
    """Record a person's decision on every proposal. Returns (approved count, rejected count)."""
    if not by.strip():
        raise ValueError("--by needs the reviewer's name")
    if problems:
        raise ValueError("the proposals file has problems: " + "; ".join(problems))
    grouped = group(rows)
    undecided = [pid for pid, items in grouped.items() if items[0]["decision"].strip() == ""]
    if undecided:
        raise ValueError(f"no decision yet for {', '.join(undecided)}: write approve or reject in the decision column")
    when, ids = _now(), next_approval_ids(log_path, len(grouped), "D")
    log, out = [], []
    for (pid, items), aid in zip(grouped.items(), ids):
        decision = items[0]["decision"].strip().lower()
        for r in items:
            out.append({**r, "decision": decision, "decided_by": by.strip(), "decided_at": when, "approval_id": aid})
        what = "; ".join(f"{r['driver_code']} {r['level']} {r['old_value']} -> {r['new_value']}".replace("  ", " ") for r in items)
        log.append({"approval_id": aid, "approved_at": when, "approved_by": by.strip(), "item_type": "driver proposal",
                    "item_id": pid, "what": what, "decision": decision, "note": note})
    write_rows(decisions_path, out, DECISION_COLUMNS)
    append_log(log_path, log)
    approved = sum(1 for items in grouped.values() if items[0]["decision"].strip().lower() == "approve")
    return approved, len(grouped) - approved


def check_decisions(rows):
    """A decisions file is usable only if every proposal was decided by a named person."""
    problems = []
    for pid, items in group(rows).items():
        for r in items:
            if r.get("decision", "").strip().lower() not in ("approve", "reject"):
                problems.append(f"{pid} has no decision")
            if not r.get("decided_by", "").strip():
                problems.append(f"{pid} has no reviewer name")
    return sorted(set(problems))


# ---------------------------------------------------------------- commentary (stage 4)
COMMENT_COLUMNS = ["line_id", "scope", "level", "account", "variance", "variance_fx", "class", "note_ids",
                   "comment", "evidence", "status", "approved_by", "approved_at", "approval_id"]
COMMENT_CLASSES = CLASSES + ("department total",)


def line_id(row):
    return f"{row['scope']}:{row['level']}:{row['account']}"


def check_comments(comments, bva_rows, figure_problems, notes):
    """Every reason a commentary file can't be approved. figure_problems comes from commentary_check."""
    problems, note_ids = [], {n["note_id"] for n in notes}
    flagged = {line_id(r): r for r in bva_rows if r["flagged"] == "yes"}
    seen = [c["line_id"] for c in comments]
    for lid in flagged:
        if seen.count(lid) != 1:
            problems.append(f"{lid} needs exactly one comment (has {seen.count(lid)})")
    for c in comments:
        if c["line_id"] not in flagged:
            problems.append(f"{c['line_id']} is not a flagged line in bva.csv")
            continue
        row = flagged[c["line_id"]]
        want = "department total" if row["scope"] == "full_year" else None
        if c["class"] not in COMMENT_CLASSES or (want and c["class"] != want) or (not want and c["class"] == "department total"):
            problems.append(f"{c['line_id']}: class {c['class']!r} is not allowed here")
        if str(c["variance"]) != str(row["variance"]):
            problems.append(f"{c['line_id']}: variance {c['variance']} doesn't match bva.csv ({row['variance']})")
        if not c["comment"].strip():
            problems.append(f"{c['line_id']}: comment is empty")
        for nid in c["note_ids"].split():
            if nid not in note_ids:
                problems.append(f"{c['line_id']}: note {nid} is not in owner_notes.csv")
    for lid, figs in figure_problems:
        problems.append(f"{lid}: {', '.join(figs)} not found in bva.csv, the walk or facts.csv")
    return problems


def approve_comments(comments, problems, by, note, out_path, log_path):
    """Mark every comment Approved by a named person. Refuses if any check fails."""
    if not by.strip():
        raise ValueError("--by needs the reviewer's name")
    if problems:
        raise ValueError("the commentary has problems: " + "; ".join(problems))
    when, ids = _now(), next_approval_ids(log_path, len(comments), "C")
    out, log = [], []
    for c, aid in zip(comments, ids):
        out.append({**c, "status": "Approved", "approved_by": by.strip(), "approved_at": when, "approval_id": aid})
        log.append({"approval_id": aid, "approved_at": when, "approved_by": by.strip(), "item_type": "commentary",
                    "item_id": c["line_id"], "what": c["comment"][:120], "decision": "approve", "note": note})
    write_rows(out_path, out, COMMENT_COLUMNS)
    append_log(log_path, log)
    return len(out)
