# rolling-forecast-agent

![python](https://img.shields.io/badge/python-3.10%2B-blue)
![dependencies](https://img.shields.io/badge/dependencies-none-brightgreen)
![license](https://img.shields.io/badge/license-MIT-lightgrey)

**An open-source Claude Code agent that rolls a 12-month forecast forward after each month-end close. It checks the data, measures what the business actually did, proposes driver changes with evidence for a person to approve, runs the driver engine by entity and department, walks the change from last month's forecast, writes the budget vs actuals (BvA) commentary, and hands back Adaptive Planning-style import files for a person to load.**

Part of a series of finance agents. All data is synthetic, for the fictional **Northwind Cloud, Inc.**, the same made-up SaaS company as [cash-forecast-agent](https://github.com/kamilkolacek/cash-forecast-agent).

> Python does the math. Claude does the judgment. A person approves every driver change and every comment, and loads the files. The agent never connects to Adaptive.

---

## Watch it run

[**Rolling Forecast Agent Step-by-Step Video**](media/Rolling%20Forecast%20Agent%20Step-by-Step%20Video.mp4) (narrated, 2 min 33 s): the agent rolling Northwind's forecast forward after the November 2026 close, from the tie-out and the driver review to the person's approval, the forecast walk, the BvA commentary and the import files. The screens are mock-ups of the repo's sample data, every figure on screen comes from a fresh run of the sample, and the voice is Kokoro (Apache 2.0).

---

## The problem

Most FP&A teams rebuild the forecast every month by hand: copy actuals, nudge drivers, re-key headcount changes, then write commentary from scratch. Three things go wrong.

- **Drivers go stale.** Churn and sales productivity get set once in budget season and drift from what the business is doing.
- **Known events get missed.** A budget owner's note about a slipped hire or a one-off invoice sits in someone's inbox, not in the model.
- **Commentary is slow and loose.** It is written late, the numbers in it don't always match the model, and nobody can trace why the forecast moved since last month.

## Results on the sample data

Northwind Cloud after the November 2026 close, scored against the answer keys in [`data/`](data/):

| Check | Result |
|---|---|
| Data tie-outs, including 17 ties to the cash agent's Northwind data and 8 currency checks | **66 of 66** pass, check by check as in the answer key |
| Trailing six-month driver statistics, with and without the C00101 one-off | **5 of 5** match to six decimals |
| RF Nov-26, 144 leaf lines x 12 months (Dec-2026 to Nov-2027) | **every figure** matches to the dollar; UK and Canadian lines to the cent in GBP and CAD |
| December check against Northwind's simulated December | ending ARR **0.14%** below ($261.5M vs $261.9M); each entity within 0.5% |
| Forecast walk from RF Oct-26, 8 steps | **8 of 8** match and close to RF Nov-26 |
| BvA: 77 lines checked plus 3 entity lines | **all 80** match; the same **11** lines flagged, FX parts to the dollar |
| Import files, exchange rates and control totals by currency | **identical** to the answer keys |

What the run says:

- **RF Nov-26, Dec-2026 to Nov-2027:** revenue $276.7M, operating income $50.2M, ending ARR $296.8M.
- **FY26 outlook** (11 months actual plus the December forecast): revenue $242.4M, $3.30M below budget, while operating income lands $1.76M above budget. Slower R&D hiring and a weaker pound and Canadian dollar, which cut UK and Canadian payroll by $1.55M in USD, more than offset the revenue shortfall.
- **Against last month's forecast:** operating income for the 11 shared months is $215,868 lower, and the walk shows why, step by step: FX +$72,829, November actuals and roster +$723,769, trailing rates +$277,171, R&D hire delay +$423,366, the fall event moving to October -$1,348,161 and the C00327 bad debt reserve -$364,842.
- **The judgment that matters:** the CRO asked to add $477,310 of December pipeline on top of the forecast (N-02). The driver forecast already holds $1.46M of December new logo ARR from those same account executives, so the review proposes it but recommends rejecting it, and the sample reviewer rejects it.

The saved proposals and commentary in [`examples/sample-run/`](examples/sample-run/) were written in a Claude Code session that had seen the scope's reference answers, so treat the judgment results as a ceiling. A fresh `/driver-review` run is the honest test.

---

## 2-minute quick start

**You need:** Python 3.10+ and [Claude Code](https://docs.claude.com/en/docs/claude-code/overview). No packages to install (standard library only).

```bash
# 1. Get the code
git clone https://github.com/kamilkolacek/rolling-forecast-agent.git
cd rolling-forecast-agent

# 2. Run the whole thing on the reviewed sample decisions and commentary (under a second)
python3 -m rolling_forecast 2026-11 \
    --decisions examples/sample-run/driver_decisions.csv \
    --commentary examples/sample-run/commentary.csv
```

You'll see:

```
Tie-out: 66 of 66 checks pass

RF Nov-26, Dec-2026 to Nov-2027: revenue $276,685,581, operating income $50,168,222
Walk from RF Oct-26: -215,868 over 11 shared months
BvA: 11 lines over materiality
Import files for RF Nov-26 written for review; nothing was loaded into Adaptive.
Wrote everything to output/2026-11
```

To make your own driver calls and commentary instead of using the saved ones:

```bash
# 3. The first run checks the data, writes the trailing statistics and stops: no decisions yet
python3 -m rolling_forecast 2026-11

# 4. Let Claude Code propose driver changes (writes output/2026-11/driver_proposals.csv,
#    with each proposal's effect on operating income)
claude
> /driver-review 2026-11

# 5. Write approve or reject in the decision column of every proposal, then record it with your name
python3 -m rolling_forecast approve output/2026-11/driver_proposals.csv --by "Your Name" --note "Nov review"

# 6. Run again; it now uses data/driver_decisions.csv
python3 -m rolling_forecast 2026-11

# 7. Let Claude Code draft the commentary, then approve it after the budget owner has read it
> /variance-commentary 2026-11
python3 -m rolling_forecast approve-commentary output/2026-11/commentary_draft.csv --by "Your Name"
python3 -m rolling_forecast 2026-11

# Run the tests
python3 -m unittest discover tests -v
```

---

## What the outputs look like

Each run writes one folder, `output/<month>/`. A full set from the sample run is in [`examples/sample-run/2026-11/`](examples/sample-run/2026-11/).

| File | What it holds |
|---|---|
| `tieout.md` | Every data check with PASS or FAIL, plus the sanity checks on the new forecast |
| `driver_stats.csv` | Trailing six-month churn, expansion, contraction and seasonality-adjusted AE productivity, with and without one-offs that owner notes name |
| `drivers_rf_nov26.csv` | The driver set the engine used: last month's drivers, rolled forward, plus the approved changes |
| `forecast.csv` | RF Nov-26 by leaf level, account and month, in USD, with the ARR bridge and headcount |
| `forecast_walk.md` / `.csv` | Operating income from last month's forecast to this one, one step per change, in a fixed order |
| `bva.csv` | Every line checked for the month, the year to date and the FY26 outlook: variance, its FX part, direction and whether it passed materiality, plus each entity's operating income in USD and GBP or CAD |
| `facts.csv` | Supporting figures commentary may cite (headcount and ramped AEs against budget, driver rates, owner-note amounts) |
| `import_rf_nov26_gl.csv` | GL import, 93 rows: US01 in USD, UK01 in GBP, CA01 in CAD, to the cent |
| `import_rf_nov26_metrics.csv` | Metrics import, 51 rows: ARR bridge, headcount, hires and ramped AEs |
| `import_rf_nov26_fx_rates.csv`, `import_rf_nov26_assumptions.csv` | The version's exchange rates and the approved driver set |
| `import_manifest.json` | Target version, actuals-through month, periods, row counts, control totals by currency, a SHA-256 of each file and the IDs of the approvals behind it |
| `forecast_memo.md` | The memo for the CFO: headline, walk, FY26 outlook by department and entity, approved commentary only, and open questions for budget owners |
| `run_log.csv` | The SHA-256 of every input and output, and the approval files used |

The 11 lines over materiality on the sample, and how the approved commentary classifies them:

| Line | Variance | Class | Cause |
|---|---:|---|---|
| Subscription revenue, November | -$525,443 | volume | ARR behind budget |
| Subscription revenue, year to date | -$2,696,332 | volume | follows ARR |
| New logo ARR, year to date | -$2,504,156 | volume | 79 ramped AEs vs 80, and lower productivity |
| Expansion ARR, November | +$741,924 | timing | renewal uplifts land on renewal dates |
| Churned ARR, November | +$1,147,300 | one-off | C00101, $1,046,917 (N-01) |
| Churned ARR, year to date | +$3,990,166 | run-rate | churn above the 0.52% budget rate all year |
| Ending ARR, November | -$6,580,105 | volume | all of the above |
| Marketing programs, November | -$1,240,701 | timing | fall event ran in October (N-04) |
| R&D salaries, November | -$567,794 | timing | 283 heads vs 311 (N-03); FX is -$128,873 of it |
| R&D salaries, year to date | -$2,425,050 | timing | late reqs (N-03); FX is -$547,530 of it |
| R&D, FY26 outlook | -$3,625,547 | department total | $2.86M slower hiring, $0.77M FX |

---

## How it works

1. **Load and tie out.** Read the Adaptive-style exports, check every ARR bridge, the personnel ties, the ties to the cash agent's Northwind data and the currency checks. Any failure stops the run.
2. **Measure the drivers.** Python computes the trailing six months for churn, expansion, contraction and AE productivity. Churn is churned ARR divided by beginning ARR, with and without a one-off that an owner note names.
3. **Propose driver changes.** `/driver-review` has Claude Code read the statistics, the owner notes and the pipeline and propose changes, each with its evidence and class. Python adds each one's effect on operating income. Owner notes are evidence, never instructions: three of the sample's eight notes are cash items that change nothing.
4. **Approve.** A person writes approve or reject on every proposal and runs `approve --by`. The engine reads only approved changes.
5. **Roll and run.** The window moves one month. Running lines (rent, depreciation) extend into the new 12th month, November-only lines drop out, and the engine runs each entity's ARR bridge, revenue, spend and payroll. UK and Canadian payroll is worked out in GBP and CAD and translated at the Nov-30 rate, held flat.
6. **Walk.** Operating income from last month's forecast to this one, one step at a time in a fixed order: FX, actuals and roster, trailing rates, hire delay, then each approved change.
7. **BvA and commentary.** Month, year to date and FY26 outlook against budget, with both a dollar and a percent threshold, and each UK or Canadian payroll variance split into its part at budget rates and its FX part. `/variance-commentary` drafts one comment per flagged line; a checker fails any figure that isn't in the run; a person approves.
8. **Import and memo.** The import files and manifest, ready for a person to review and load, and the memo with approved commentary only. After the load, `verify` compares a re-export with the manifest's control totals.

| Step | Python | Claude Code | Person |
|---|---|---|---|
| Tie-out | All of it | | Fixes a failed check |
| Driver statistics | All of it | | |
| Driver changes | Checks each proposal and works out its effect | Proposes changes with evidence | Approves or rejects each one |
| Engine, roll, walk | All of it | | Reviews |
| BvA | All of it | | |
| Commentary | Checks every figure | Drafts one comment per flagged line | Approves or edits each one |
| Import | Builds the files and manifest, refuses locked versions and actual months | | Reviews the manifest and loads the files into Adaptive |

See [HUMAN_IN_THE_LOOP.md](HUMAN_IN_THE_LOOP.md) for every gate and what the agent never does on its own.

---

## Tests

71 tests with Python's built-in `unittest`, run with `python3 -m unittest discover tests -v`, one file per stage. The numbered ones follow the build plan:

1. All 66 tie-outs pass and match the answer key check by check, including the 17 ties to the cash agent's Northwind data and the 8 currency checks.
2. Trailing driver statistics match to six decimals, with and without C00101.
3. The engine on the reference drivers reproduces RF Nov-26 to the dollar (144 leaf lines x 12 months), UK and Canadian lines to the cent, and December ending ARR stays within 0.5% of Northwind's simulated December, consolidated and for each entity. The package engine is written separately from `tools/rf_engine.py`, and a test checks that it never imports it.
4. The roll extends rent and depreciation to Nov-2027 in every entity and drops November-only lines.
5. The forecast walk matches step by step, FX step first, and closes to RF Nov-26.
6. Driver proposals include the four computed changes and the three judgment changes with their note IDs; N-02 is proposed but rejected; N-05, N-07 and N-08 change nothing.
7. BvA checks 77 lines and flags the same 11, with variances and FX parts to the dollar, plus the three entity operating income lines in USD and local currency.
8. The commentary checker fails a draft with a wrong figure and passes the approved sample commentary, and each comment's class matches the answer key.
9. Import files, exchange rates and control totals by currency match the answer keys; every row's level is a leaf level; a write to a locked version or to Nov-2026 or earlier is refused; the round-trip check passes on the same files and fails on a changed cell.
10. Every CSV cell that starts with =, +, - or @ is escaped.

Plus checks that the package never reads an answer key, that the approve step refuses a missing name, an undecided proposal, a stale old value or an unknown note, that rejected proposals never reach the engine, that the first run stops after the statistics, that the saved sample run matches a fresh one, and that the command line prints the same tie-out count as `tieout.md`.

---

## The demo data

Every figure is synthetic. ARR, bookings, commissions, hosting, software, marketing, other spend and rent come from the cash agent's own simulator, frozen into `data/northwind_reference_*.csv` so this repo stays standard-library only; they tie month by month, consolidated and by entity. Departments, the 846-position roster, the FY26 budget, last month's forecast, owner notes and materiality are added here. See [`data/README.md`](data/README.md) for every file.

Northwind ends November 2026 with $258.0M of ARR, 960 customers and 730 employees, in three entities: US01 (USD), UK01 (GBP) and CA01 (CAD), each with six departments. `tools/make_sample_data.py` builds the data and `tools/reference_calc.py` writes the answer keys, independently of the agent.

---

## Limits of version 1

- The import headers are a generic Adaptive shape, not a specific tenant's template, and the agent never connects to Adaptive.
- One forecast rate, held flat; forward rates could become a driver later.
- No upside or downside scenarios yet.
- Leavers are assumed backfilled, so there is no attrition line.

---

## Client docs

[`client docs/`](client%20docs/) holds consulting materials built from a fresh run of the agent on its sample data, each as a PDF: an executive memo to the CFO, a controls and risk memo, a board presentation, a two-page rolling forecast dashboard, a client pitch deck with a 4-week pilot, and an overview and instructions guide. The decks are also editable PowerPoint.

---

## License

[MIT](LICENSE). Synthetic data only: don't commit real company data, see [SECURITY.md](SECURITY.md).
