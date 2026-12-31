# Driver review, close of Nov-2026

Written by Claude Code (/driver-review) for the sample run. Proposals are in
claude_driver_proposals.csv; a person's decisions are in driver_decisions.csv.

## Owner notes

| Note | From | What it says, in short | What the review did |
|---|---|---|---|
| N-01 | VP Customer Success | C00101 left on acquisition, $1,046,917 of ARR | Kept out of the churn rate (P-01): a one-off |
| N-02 | CRO | Add December stage 3+ pipeline on top of the run rate | Proposed as P-08 for a person to decide; not recommended, because the driver forecast already holds $1,459,200 of December new logo ARR and these deals are part of it |
| N-03 | VP Engineering | Engineering reqs start about a month late | R&D hire delay of one month (P-05) |
| N-04 | VP Marketing | Fall event runs in October from now on | Event weight moves from November to October (P-06) |
| N-05 | Treasurer | C00005 paid a late invoice | No change: cash timing only, revenue was recognized as normal |
| N-06 | Controller | C00327 defaulted, $364,842; reserve in December | FIXED $364,842 on G&A - US01, other operating expenses, Dec-2026 (P-07) |
| N-07 | VP Infrastructure | January cloud commit prepayment | No change: a prepaid asset drawn down through the year, not extra hosting expense |
| N-08 | Controller | Vendor bill paid twice, recovery requested | No change: a cash item with no expense effect |

## Trailing statistics behind P-01 to P-04

| Driver | Current | Trailing Jun-Nov 2026 | Proposed |
|---|---|---|---|
| Churn rate (C00101 excluded) | 0.60% | 0.5419% (0.6107% with C00101) | 0.54% |
| Expansion rate | 1.30% | 1.3328% | 1.33% |
| Contraction rate | 0.01% | 0.005% | 0.00% |
| New logo ARR per ramped AE | $15,000 | $11,990 | $12,000 |

The statistics came from python3 -m rolling_forecast 2026-11 (driver_stats.csv). This sample was
written in a Claude Code session that had seen the scope's reference answers, so a fresh
/driver-review run is the honest test of the judgment step.
