"""Stage 5: the Adaptive-style import files, their manifest, and the round-trip check.

One file a sheet, leaf levels only (Adaptive builds the rollups), forecast months only:
  import_<version>_gl.csv           GL accounts; US01 in USD, UK01 in GBP, CA01 in CAD (to the cent)
  import_<version>_metrics.csv      ARR bridge, headcount, hires, ramped AEs, in USD
  import_<version>_fx_rates.csv     the version's GBP and CAD rates, one row a currency and month
  import_<version>_assumptions.csv  the approved driver set, one row a driver and level, by month
  import_manifest.json              target version, actuals-through, periods, row counts, control
                                    totals by currency, SHA-256 of each file, approval IDs

The version isn't a column: it is picked when the file is loaded, which is why the manifest names
it. The code refuses a locked version and any period on or before the actuals-through month.
Nothing here connects to Adaptive. A person reviews the manifest and loads the files.
"""
import csv
import hashlib
import json
from pathlib import Path

from .data import DEPT_NAMES, month_label, parse_month
from .engine import pl_summary
from .safe_csv import safe_row


class ImportRefused(ValueError):
    pass


def check_target(version_row, periods):
    """Refuse a write the version doesn't allow."""
    if version_row["locked"].strip().lower() == "yes" or version_row["agent_may_write"].strip().lower() != "yes":
        raise ImportRefused(f"{version_row['version']} is locked; the agent may not write to it")
    through = version_row["actuals_through"]
    if through:
        last_actual = parse_month(through)
        early = [month_label(ym) for ym in periods if ym <= last_actual]
        if early:
            raise ImportRefused(f"{', '.join(early)} is on or before {version_row['version']}'s actuals-through month ({through})")


def file_stem(version):
    return "import_" + version.lower().replace(" ", "_").replace("-", "")


def build_rows(model, forecast, periods):
    gl, metrics = [], []
    for key in sorted(forecast.usd, key=model.sort_key):
        level, account = key
        local = model.is_local_gl(level, account)
        src = forecast.local if local else forecast.usd
        row = {"Account Code": account, "Level": model.name_of[level]}
        for ym in periods:
            v = src[key][ym]
            row[month_label(ym)] = f"{v:.2f}" if local else v
        (metrics if model.is_metric(account) else gl).append(row)
    return gl, metrics


def assumption_rows(model, drivers, periods):
    """One row a driver and level, with its value in each month (FIXED amounts only in their months)."""
    rows = {}
    for d in drivers.rows:
        if d["driver_code"] == "FIXED":
            key = (f"FIXED_{d['account']}", d["level"])
        else:
            key = (d["driver_code"], d["level"])
        if key in rows:
            continue
        if not d["level"]:
            level_name = model.name_of["TOTAL"]
        elif d["level"] in DEPT_NAMES:
            level_name = f"{DEPT_NAMES[d['level']]} - all entities"
        else:
            level_name = model.name_of[d["level"]]
        row = {"Driver Code": key[0], "Level": level_name}
        for ym in periods:
            if d["driver_code"] == "FIXED":
                row[month_label(ym)] = drivers.scheduled(d["level"], d["account"], ym)
            else:
                row[month_label(ym)] = drivers.value(d["driver_code"], d["level"] or None)
        rows[key] = row
    for row in rows.values():  # whole numbers without a trailing .0
        for k, v in row.items():
            if isinstance(v, float) and v.is_integer():
                row[k] = int(v)
    return list(rows.values())


def _write(path, rows, columns):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns)
        w.writeheader()
        for r in rows:
            w.writerow(safe_row(r))


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def control_totals(model, gl, metrics, fx_rows, pl, span=""):
    """Control totals by currency: rows and the sum of every cell."""
    def total(rows):
        s = round(sum(float(v) for r in rows for k, v in r.items() if k not in ("Account Code", "Level")), 2)
        return int(s) if float(s).is_integer() else s
    out = []
    for cur in ("USD", "GBP", "CAD"):
        rows = [r for r in gl if model.currency_of(model.code_of[r["Level"]]) == cur]
        out.append({"file": f"GL {cur}", "rows": len(rows), "periods": 12, "sum_all_cells": total(rows)})
    out.append({"file": "Metrics USD", "rows": len(metrics), "periods": 12, "sum_all_cells": total(metrics)})
    out.append({"file": "FX rates", "rows": len(fx_rows), "periods": 12,
                "sum_all_cells": round(sum(r["Rate Average"] for r in fx_rows), 6)})
    for k, v in pl.items():
        out.append({"file": f"P&L {span}".strip(), "rows": k, "periods": 12, "sum_all_cells": v})
    return out


def write_import(folder, plan, forecast, drivers, fx_rows, approval_ids):
    """Write the four import files and the manifest. Returns the manifest dict."""
    version, periods, model = plan.new, plan.window, plan.model
    check_target(version, periods)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stem = file_stem(version["version"])
    labels = [month_label(ym) for ym in periods]
    gl, metrics = build_rows(model, forecast, periods)
    for r in gl + metrics:
        if model.code_of[r["Level"]] not in model.leaves:
            raise ImportRefused(f"{r['Level']} is not a leaf level")
    assumptions = assumption_rows(model, drivers, periods)
    files = {
        f"{stem}_gl.csv": (gl, ["Account Code", "Level"] + labels),
        f"{stem}_metrics.csv": (metrics, ["Account Code", "Level"] + labels),
        f"{stem}_fx_rates.csv": (fx_rows, ["Version", "Currency", "Period", "Rate Average", "Rate End"]),
        f"{stem}_assumptions.csv": (assumptions, ["Driver Code", "Level"] + labels),
    }
    for name, (rows, cols) in files.items():
        _write(folder / name, rows, cols)
    pl = pl_summary(forecast.usd, periods, model.dept_of)
    manifest = {
        "target_version": version["version"],
        "actuals_through": version["actuals_through"],
        "periods": labels,
        "row_counts": {name: len(rows) for name, (rows, _c) in files.items()},
        "level_currency": {model.name_of[l]: model.currency_of(l) for l in model.leaves},
        "control_totals": control_totals(model, gl, metrics, fx_rows, pl, f"{labels[0]} to {labels[-1]}"),
        "sha256": {name: sha256(folder / name) for name in files},
        "approval_ids": approval_ids,
        "loaded_by_agent": False,
        "note": "Prepared for review. A person checks these totals and loads the files into Adaptive; the agent never connects to it.",
    }
    (folder / "import_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def verify(manifest, export_paths, model):
    """Compare re-exported RF files with the manifest's control totals. Returns a list of differences.

    The re-exports can be in the import shape or Adaptive's export shape (extra Version, Currency and
    Account Name columns are ignored); GL lines must be in each level's own currency, as loaded."""
    gl, metrics = [], []
    for p in export_paths:
        with open(p, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                row = {k: v for k, v in r.items() if k not in ("Version", "Currency", "Account Name")}
                (metrics if row["Account Code"].startswith("M_") else gl).append(row)
    want = {c["file"]: c for c in manifest["control_totals"] if c["file"].startswith(("GL", "Metrics"))}
    got = {c["file"]: c for c in control_totals(model, gl, metrics, [], {}) if c["file"] in want}
    diffs = []
    for name, w in want.items():
        g = got.get(name, {"rows": 0, "sum_all_cells": 0})
        if g["rows"] != w["rows"]:
            diffs.append(f"{name}: {g['rows']} rows, manifest says {w['rows']}")
        if abs(float(g["sum_all_cells"]) - float(w["sum_all_cells"])) > 0.005:
            diffs.append(f"{name}: cells sum to {g['sum_all_cells']}, manifest says {w['sum_all_cells']}")
    return diffs
