# Sample data: Northwind Cloud, Inc. (fictional)

Every figure here is synthetic. Northwind Cloud is the made-up B2B SaaS company of kamilkolacek/cash-forecast-agent:
$258.0M of ARR at Nov 30, 2026, 960 customers, 730 employees and 49 open requisitions. It is split into three legal
entities: US01 (Northwind Cloud Inc.), UK01 (Northwind Cloud Ltd.) and CA01 (Northwind Cloud Canada ULC), each with
the same six departments. USD is the reporting currency; UK01's GL lines also come in GBP and CA01's in CAD.
Fiscal year = calendar year.

The ARR bridge, bookings, commissions, hosting, software, marketing, other spend and rent come from the cash agent's
own simulator (seed 42, commit db1e4a8), frozen by `tools/extract_northwind_reference.py` into
`northwind_reference_monthly.csv` (consolidated) and `northwind_reference_by_entity.csv` (US01, UK01, CA01, using the
cash agent's own entity shares). They tie month by month, consolidated and by entity (see answer_key_tieouts.csv). Departments, the roster,
the budget, the prior forecast, owner notes and materiality are added here.

Rebuild with `python3 tools/make_sample_data.py`, then `python3 tools/reference_calc.py` for the answer keys
(both seeded, standard library only).

## Inputs (what the agent reads)
| File | What it is |
|---|---|
| levels.csv | Adaptive-style level tree: 18 leaf levels (6 departments in each entity, such as US01-SALES), 3 entity rollups and the TOTAL rollup |
| entities.csv | The three entities with legal name, local currency, ARR share and rent share |
| fx_rates.csv | GBP and CAD rates (USD per unit) by version: Actuals monthly average and month-end, FY26 Budget rate, RF Oct-26 rate |
| accounts.csv | 11 GL accounts and 9 metric accounts, sheet, P&L line, favorable direction, matching cash agent category, and whether UK01 and CA01 price the line in USD or local currency |
| versions.csv | Actuals, FY26 Budget, RF Oct-26 (locked) and RF Nov-26 (the working version the agent may write) |
| adaptive_export_actuals.csv | Actuals Jan-2025 to Nov-2026, wide (one column a month), leaf levels only (144 lines) |
| adaptive_export_budget_fy26.csv | FY26 Budget, Jan-2026 to Dec-2026 |
| adaptive_export_rf_oct26.csv | Prior rolling forecast, Nov-2026 to Oct-2027 |
| adaptive_export_actuals_local.csv, adaptive_export_budget_fy26_local.csv, adaptive_export_rf_oct26_local.csv | The same exports for UK01 (GBP) and CA01 (CAD) GL lines, to the cent (62 lines each) |
| adaptive_export_personnel.csv | Personnel modeled sheet at Nov 30, 2026, with Entity and Salary Currency columns (UK01 salaries in GBP, CA01 in CAD): 730 active, 67 left in 2026, 49 open reqs |
| drivers_rf_oct26.csv | The driver set behind RF Oct-26 |
| owner_notes.csv | Eight notes from budget owners (N-01 to N-08); N-05, N-07 and N-08 should change nothing |
| northwind_pipeline_2026-11-30.csv | Open opportunities at Nov 30 from the cash agent's CRM data |
| northwind_reference_monthly.csv | Frozen cash agent facts, Nov-2024 to Dec-2026, consolidated |
| northwind_reference_by_entity.csv | The same facts by entity; the three entities sum to the consolidated file |
| northwind_reference_fx.csv | The cash agent's daily GBP and CAD rates as monthly averages and month-end rates |
| materiality.csv | BvA and forecast-change thresholds |

## Answer keys (what the tests compare against)
answer_key_tieouts.csv (66 checks: consolidated and per-entity ARR bridges, personnel ties by leaf, 17 ties to
the cash agent's data (11 consolidated, 6 by entity), and 8 currency checks), answer_key_driver_stats.csv,
answer_key_drivers_rf_nov26.csv, answer_key_rf_nov26.csv (Dec-2026 to Nov-2027), answer_key_bva_nov26.csv
(11 flagged of 77 lines, each with its FX part, plus full-year operating income by entity in USD and local currency), answer_key_forecast_walk.csv, answer_key_import_gl.csv, answer_key_import_metrics.csv,
answer_key_control_totals.csv (by currency), answer_key_import_fx_rates.csv, answer_key_backtest_dec26.csv (RF Nov-26 vs Northwind's simulated December,
consolidated and by entity).

The judgment items in answer_key_drivers_rf_nov26.csv (R&D hire delay, event calendar, bad debt reserve) are one
reasonable set of calls, not the only one. N-02 (the CRO's December pipeline) is deliberately left out of the reference
driver set: the agent should raise it as a proposal for a person to accept or reject.

## Currency
Rates are USD per unit of GBP or CAD, from the cash agent's own daily FX table. Actuals translate at each month's
average rate, the FY26 Budget at one budget rate (the Oct-2025 average, set when it was built), and each rolling forecast
at the month-end rate of its last actual month, held flat (RF Oct-26 at Oct 31, RF Nov-26 at Nov 30). The cash agent
sets contracts, vendor bills and rent in USD and converts them at the day's rate, so those lines are priced in USD and
their GBP or CAD figure is USD divided by the rate. UK01 and CA01 payroll (salaries, employer taxes, bonus) is priced in
local currency, so its USD figure moves with the rate; that is the FX part of each BvA variance. ARR and headcount stay
in USD.
