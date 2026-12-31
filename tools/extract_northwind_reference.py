"""Freeze the Northwind Cloud facts this agent shares with kamilkolacek/cash-forecast-agent.

Runs the cash forecast agent's own simulator in memory (seed 42, config/company.yaml) and writes
  data/northwind_reference_monthly.csv   ARR bridge, bookings, commissions and AP spend by month
  data/northwind_reference_by_entity.csv  the same by legal entity (US01, UK01, CA01)
  data/northwind_pipeline_2026-11-30.csv  open opportunities at Nov 30 2026 (stage, ARR, expected close)
  data/northwind_reference_fx.csv         GBP and CAD rates (USD per unit), monthly average and month-end
so make_sample_data.py can stay standard-library only. Needs a clone of cash-forecast-agent and pandas:

    python3 tools/extract_northwind_reference.py /path/to/cash-forecast-agent
Not needed to rebuild the sample; the two CSVs are committed.
"""
import csv
import os
import subprocess
import sys

repo = os.path.abspath(sys.argv[1])
sys.path.insert(0, os.path.join(repo, "src"))
import pandas as pd  # noqa: E402
from cashforecast.config import load_yaml  # noqa: E402
from cashforecast.synthetic.generator import build_context, simulate  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
commit = subprocess.run(["git", "-C", repo, "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
cfg = load_yaml("company.yaml")
ctx = build_context(cfg)
d, _ = simulate(ctx, inject=True)

k = d["contracts"]
months = pd.date_range("2024-11-01", "2027-01-01", freq="MS")


def by_customer(m):
    a = k[(k.term_start <= m) & (k.term_end >= m)]
    return a.groupby("customer_id").arr_usd.sum()


bills = d["ap_bills"].copy()
bills["m"] = bills.issue_date.dt.strftime("%Y-%m")
spend = bills.pivot_table(index="m", columns="category", values="amount_usd_at_issue", aggfunc="sum")
prepay_month = cfg["expenses"]["cloud_commit_prepay"]["month"]
prepay_pct = cfg["expenses"]["cloud_commit_prepay"]["pct_annual"]
host_pct = cfg["expenses"]["cloud_hosting_pct_arr"]
book = d["commissions"].set_index("bookings_month")
rows, prev = [], None
for m in months:
    cur = by_customer(m)
    if prev is not None:
        pm = (m - pd.offsets.MonthBegin(1))
        key = pm.strftime("%Y-%m")
        idx = prev.index.union(cur.index)
        p, n = prev.reindex(idx, fill_value=0), cur.reindex(idx, fill_value=0)
        dl = n - p
        begin = float(p.sum())
        prepay = begin * host_pct * prepay_pct if pm.month == prepay_month else 0.0
        rows.append({
            "month": key,
            "arr_begin": round(begin), "arr_new": round(float(dl[(p == 0) & (n > 0)].sum())),
            "arr_expansion": round(float(dl[(p > 0) & (n > 0) & (dl > 0)].sum())),
            "arr_contraction": round(float(-dl[(p > 0) & (n > 0) & (dl < 0)].sum())),
            "arr_churn": round(float(-dl[(p > 0) & (n == 0)].sum())),
            "arr_end": round(float(n.sum())), "customers_end": int((n > 0).sum()),
            "bookings": round(float(book.bookings_usd.get(key, 0.0))),
            "commissions_paid_next_month": round(float(book.amount_usd.get(key, 0.0))),
            "cloud_hosting_bills": round(float(spend.loc[key, "cloud_hosting"])),
            "cloud_commit_prepay": round(prepay),
            "software_bills": round(float(spend.loc[key, "software_vendors"])),
            "marketing_bills": round(float(spend.loc[key, "marketing_programs"])),
            "other_ap_bills": round(float(spend.loc[key, "other_ap"])),
            "rent_bills": round(float(spend.loc[key, "rent_facilities"])),
            "source": f"kamilkolacek/cash-forecast-agent@{commit} seed 42",
        })
    prev = cur
with open(os.path.join(OUT, "northwind_reference_monthly.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)

# by entity: customers carry the entity, AP bills carry the entity; commissions are all US01
ent_of = d["customers"].set_index("customer_id")["entity"]
spend_e = bills.pivot_table(index=["m", "entity"], columns="category", values="amount_usd_at_issue", aggfunc="sum").fillna(0)
erows = []
for e in [x["code"] for x in cfg["entities"]]:
    ke = k[k.customer_id.map(ent_of) == e]
    prev = None
    for m in months:
        a = ke[(ke.term_start <= m) & (ke.term_end >= m)]
        cur = a.groupby("customer_id").arr_usd.sum()
        if prev is not None:
            pm = (m - pd.offsets.MonthBegin(1))
            key = pm.strftime("%Y-%m")
            idx = prev.index.union(cur.index)
            p_, n_ = prev.reindex(idx, fill_value=0), cur.reindex(idx, fill_value=0)
            dl = n_ - p_
            begin = float(p_.sum())
            sp = spend_e.loc[(key, e)] if (key, e) in spend_e.index else None
            g = (lambda c: round(float(sp[c])) if sp is not None and c in sp else 0)
            prepay = 0.0
            if e == "US01" and pm.month == prepay_month:
                prepay = float(next(r_ for r_ in rows if r_["month"] == key)["cloud_commit_prepay"])
            erows.append({
                "month": key, "entity": e,
                "arr_begin": round(begin), "arr_new": round(float(dl[(p_ == 0) & (n_ > 0)].sum())),
                "arr_expansion": round(float(dl[(p_ > 0) & (n_ > 0) & (dl > 0)].sum())),
                "arr_contraction": round(float(-dl[(p_ > 0) & (n_ > 0) & (dl < 0)].sum())),
                "arr_churn": round(float(-dl[(p_ > 0) & (n_ == 0)].sum())),
                "arr_end": round(float(n_.sum())), "customers_end": int((n_ > 0).sum()),
                "commissions_paid_next_month": round(float(book.amount_usd.get(key, 0.0))) if e == "US01" else 0,
                "cloud_hosting_bills": g("cloud_hosting"), "cloud_commit_prepay": round(prepay),
                "software_bills": g("software_vendors"), "marketing_bills": g("marketing_programs"),
                "other_ap_bills": g("other_ap"), "rent_bills": g("rent_facilities"),
                "source": f"kamilkolacek/cash-forecast-agent@{commit} seed 42",
            })
        prev = cur
with open(os.path.join(OUT, "northwind_reference_by_entity.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(erows[0]))
    w.writeheader()
    w.writerows(erows)

p = d["pipeline"]
cut = pd.Timestamp("2026-11-30")
open_ = p[(p.expected_close > cut) & ~((p.outcome == "won") & (p.actual_close <= cut))]
open_ = open_[open_.expected_close < "2027-03-01"]
with open(os.path.join(OUT, "northwind_pipeline_2026-11-30.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["opportunity_id", "archetype", "entity", "arr_usd", "stage", "probability", "expected_close"])
    for r in open_.sort_values("expected_close").itertuples():
        w.writerow([r.opportunity_id, r.archetype, r.entity, round(r.arr_usd), r.stage, r.probability, r.expected_close.date()])
# FX: the cash agent's daily rates (USD per unit of GBP or CAD), as a monthly average and the month-end rate
fx = d["fx_rates"].copy()
fx["m"] = fx.date.dt.strftime("%Y-%m")
frows = []
for ccy in ("GBP", "CAD"):
    for key, g in fx.groupby("m"):
        if key < "2024-11" or key > "2026-12":
            continue
        frows.append({"month": key, "currency": ccy, "rate_average": round(float(g[ccy].mean()), 6),
                      "rate_end": round(float(g.sort_values("date")[ccy].iloc[-1]), 6), "days": len(g),
                      "source": f"kamilkolacek/cash-forecast-agent@{commit} seed 42"})
with open(os.path.join(OUT, "northwind_reference_fx.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(frows[0]))
    w.writeheader()
    w.writerows(frows)
print("wrote", len(rows), "months and", len(open_), "open opportunities from", commit)
