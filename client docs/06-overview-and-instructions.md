# Overview and Instructions: Rolling Forecast Agent

Dec 31, 2026 · Kamil Kolacek

*For the FP&A team that rolls the forecast after each close. Every example uses the synthetic sample data for the fictional Northwind Cloud, Inc.*

## What it is

A Claude Code agent that rolls a 12-month forecast forward after each month-end close, explains what moved, writes the budget comparison commentary and hands back Adaptive Planning-style import files for a person to load.

| Part | What it does | Who or what does it |
| --- | --- | --- |
| Tie-out | Checks every ARR bridge, revenue against average ARR, salaries and headcount against the personnel export, and the currency figures | Python |
| Driver statistics | Trailing six months of churn, expansion, contraction and AE productivity, with and without named one-offs | Python |
| Driver review | Proposes driver changes from the statistics, owner notes and pipeline, each with evidence | Claude Code, `/driver-review`; Python adds each one's effect |
| Approval | Approves or rejects every proposal by name | A person, with `approve --by` |
| Engine, roll and walk | Rolls the window a month, runs each entity's forecast, walks operating income from last month | Python |
| BvA and commentary | Month, year to date and FY26 outlook against budget with FX parts; one comment per line over materiality | Python, then Claude Code, `/variance-commentary` |
| Import and memo | Import files, manifest with control totals, and the CFO memo with approved comments only | Python |

The agent reads exports and writes files. It never connects to Adaptive, approves its own work or writes to a locked version or a closed month.

## Who does what each month

| Role | Task |
| --- | --- |
| FP&A analyst | Loads the exports, runs the agent and the two Claude Code steps |
| FP&A lead | Approves or rejects driver changes with the budget owners, reads the walk, loads the import files and runs the round-trip check |
| Budget owners | Send notes on known events, review proposals on their lines, approve the commentary |
| Controller | Confirms reserves and other one-offs |
| CFO | Reads the memo and decides on overlays and how FX is reported |

## When to run it

After the close, once actuals are final in the planning system. The Python run takes under a second. Allow time for the two review steps: the driver review with budget owners, and the commentary review. The import goes in only after both are approved.

## What to prepare

All files go in `data/`; `data/README.md` describes every column.

| Group | Files | Source |
| --- | --- | --- |
| Planning exports | Actuals, FY26 budget and last month's forecast, in USD and in local currency | Adaptive (or another planning system) |
| People | Personnel export: positions, status, start and end dates, salary and currency, open requisitions | Adaptive personnel or HRIS |
| Drivers | Last month's driver set | Previous run |
| Structure | Levels, entities, accounts, versions and which may be written | Planning system setup |
| Rates | Average and month-end FX rates by version | Treasury or the planning system |
| Context | Owner notes and the pipeline export | Budget owners, CRM |
| Thresholds | Materiality by scope | FP&A policy |

Before running, check three things: the actuals export covers the month just closed, the versions file marks only the new forecast as writable, and the owner notes are this month's.

## How to run it

```bash
# 1. Get the code (Python 3.10 or later, standard library only)
git clone https://github.com/kamilkolacek/rolling-forecast-agent.git
cd rolling-forecast-agent
python3 -m unittest discover tests -v

# 2. First run: tie out and measure the drivers. It stops by design until decisions exist.
python3 -m rolling_forecast 2026-11
```

Then, in Claude Code and the terminal:

| Step | Command |
| --- | --- |
| Propose driver changes | `/driver-review 2026-11` |
| Recompute effects after editing a value | `python3 -m rolling_forecast effects output/2026-11/driver_proposals.csv` |
| Approve, after writing approve or reject on every row | `python3 -m rolling_forecast approve output/2026-11/driver_proposals.csv --by "Your Name" --note "why"` |
| Run the month with the approved drivers | `python3 -m rolling_forecast 2026-11` |
| Draft the commentary | `/variance-commentary 2026-11` |
| Check every figure in the drafts | `python3 -m rolling_forecast check-commentary output/2026-11/commentary_draft.csv` |
| Approve the commentary | `python3 -m rolling_forecast approve-commentary output/2026-11/commentary_draft.csv --by "Your Name"` |
| Final run, with the memo | `python3 -m rolling_forecast 2026-11` |
| After the load, compare a re-export | `python3 -m rolling_forecast verify output/2026-11/import_manifest.json <gl export> <metrics export>` |

To see the whole run on the reviewed sample decisions and commentary:

```bash
python3 -m rolling_forecast 2026-11 \
    --decisions examples/sample-run/driver_decisions.csv \
    --commentary examples/sample-run/commentary.csv
```

## What comes out

Each run writes `output/<month>/`.

| Output | For |
| --- | --- |
| `forecast_memo.md` | The CFO: headline, walk, FY26 outlook by department and entity, approved commentary, open questions |
| `tieout.md` | The preparer: every data check and sanity check |
| `driver_stats.csv` | The driver review: trailing statistics |
| `drivers_rf_nov26.csv` | The driver set the engine used |
| `forecast.csv` | The forecast by leaf level, account and month, in USD |
| `forecast_walk.md`, `.csv` | Operating income from last month's forecast, step by step |
| `bva.csv`, `facts.csv` | Every budget comparison line, and the figures commentary may cite |
| `import_rf_nov26_gl.csv`, `_metrics.csv`, `_fx_rates.csv`, `_assumptions.csv` | The files to load: US01 in USD, UK01 in GBP, CA01 in CAD |
| `import_manifest.json` | Target version, periods, row counts, control totals by currency, file hashes and approval IDs |
| `run_log.csv` | Hash of every input and output |

## What it found in the sample

| Finding | Sample result |
| --- | --- |
| RF Nov-26, Dec 2026 to Nov 2027 | Revenue $276.7M, operating income $50.2M, ARR $258.0M to $296.8M (+15.0%) |
| FY26 outlook | Revenue $242.45M, $3.30M below budget; operating income $38.67M, $1.76M above, of which $1.55M is FX |
| Walk from RF Oct-26 | -$215,868 over the 11 shared months; the fall event moving to October is the largest step, -$1,348,161 |
| Lines over materiality | 11, each with an approved comment |
| Driver changes | 7 approved: four trailing rates, R&D hire delay, event month, a $364,842 reserve |
| Judgment | The CRO's $477,310 pipeline overlay proposed and rejected as double counting |
| Notes that change nothing | Late customer payment, January cloud prepayment, duplicate vendor payment |
| Tie-outs | 66 of 66 |

## Thresholds

| Scope | Lines | Threshold (both must pass, except the walk) |
| --- | --- | --- |
| Month | Revenue and ARR at Corporate level | $250,000 and 2% |
| Month | Expense accounts by department | $150,000 and 10% |
| Year to date | Revenue and ARR | $500,000 and 1% |
| Year to date | Expense accounts by department | $400,000 and 3% |
| FY26 outlook | Each department's net cost | $750,000 and 2% |
| Forecast change | Each walk step | $500,000 |

Thresholds live in `data/materiality.csv`. Change them by pull request, with the FP&A lead's approval.

## How to review

1. **Tie-out passed.** `tieout.md` must say every check passes. Fix the export at its source; never edit an export to make a check pass.
2. **Read every proposal, not just the summary.** Check the evidence, the class and the note it rests on. Be hardest on requests to add an amount on top of the forecast.
3. **Read the walk.** Every step over $500,000 should make sense to the budget owner it touches.
4. **Check the sanity checks.** ARR growth, headcount against roster, gross margin and large line moves are at the end of `tieout.md`.
5. **Read each comment against its line.** The checker proves each figure is in the run, not that it is in the right sentence.
6. **Check the manifest before loading.** Target version, periods, row counts and control totals by currency.
7. **Run the round trip.** After the load, `verify` must pass before the forecast is called final.

## Setting it up for a new client

- Map the exports to the client's Adaptive levels, accounts and versions, and its import template.
- Set the driver set from the client's model: ARR bridge rates, productivity, ramp, allocations and payroll loads.
- Set materiality from FP&A policy and the board's reporting thresholds.
- Run the driver review and commentary blind on two past closes and score them before a live month.
- Run from a private copy and confirm the AI policy allows plan, payroll and note data in the Claude steps.

## Limits

- **Generic import headers.** Check them against the tenant's template before loading anything real.
- **One flat rate.** Forecast FX is the month-end rate held for 12 months.
- **No scenarios yet.** One forecast, no upside or downside sets.
- **No attrition line.** Leavers are assumed backfilled.
- **Sample judgment is a ceiling.** The saved proposals and comments were written with the reference answers in view.
- **Not a decision system.** It proposes; people approve every change and every comment, and load the files.
