# Controls and Risk Memo: Rolling Forecast Agent

Dec 31, 2026 · Kamil Kolacek

**To:** [Client Name] CFO, FP&A Lead, Controller and Internal Audit
**From:** Kamil Kolacek
**Re:** Control design of the rolling forecast agent ahead of a pilot

*This memo assesses control design only, on synthetic sample data for the fictional Northwind Cloud, Inc. It is not an audit opinion, a model validation or accounting advice.*

The rolling forecast agent is a preparer's tool for FP&A. After each month-end close it ties out the planning exports, measures the trailing drivers, proposes driver changes for a person to approve, runs a driver engine by entity and department, walks the change from last month's forecast, compares the year with budget, drafts commentary and builds Adaptive-style import files. It reads files and writes files. It cannot load anything into Adaptive, approve its own proposals or write to a locked version or a closed month. Python does every calculation, the run stops on any failed tie-out, the engine reads only approved changes, and a checker fails any comment with a figure that is not in the run. The main residual risks are approvals that record a typed name rather than a verified login, a judgment step whose sample results were written with the answers in view, December driver components that miss in different directions while the ARR total lands close, import headers that are generic rather than the client's template, and plan, payroll and note data sent to an AI model in the two steps Claude performs.

## Where the agent sits in the monthly cycle

| Step | Who | What happens | Stops the cycle if |
| --- | --- | --- | --- |
| 1. Tie-out | Python | 64 data checks: every ARR bridge, revenue against average ARR, salaries and headcount against the personnel export, ties to the cash agent's figures, currency checks | Any check fails. Nothing is forecast |
| 2. Driver statistics | Python | Trailing six months of churn, expansion, contraction and seasonality-adjusted AE productivity, with and without a one-off an owner note names | The first run stops here until a decisions file exists |
| 3. Driver proposals | Claude Code, `/driver-review` | Proposes changes with evidence, class and note IDs; Python checks each one and works out its effect on operating income | A proposal that names a wrong old value or an unknown note is refused at approval |
| 4. Approval | FP&A lead with the budget owner | Writes approve or reject on every proposal and runs `approve --by` | Any proposal undecided or no name given |
| 5. Engine, roll and walk | Python | Rolls the window a month, runs each entity's ARR bridge, revenue, spend and payroll, and walks operating income from last month's forecast in a fixed order | A sanity check fails: ARR growth, headcount below roster, gross margin, or a line moving over 25% with no approved change |
| 6. BvA and commentary | Python, then Claude Code, `/variance-commentary` | Month, year to date and FY26 outlook against budget, with FX parts; one draft comment per line over materiality | A comment has a figure that is not in the run |
| 7. Commentary approval | Budget owner or FP&A lead | Edits and approves each comment with `approve-commentary --by` | Any figure fails the check |
| 8. Import and memo | Python | Import files, manifest with control totals and approval IDs, and the memo with approved comments only | A write to a locked version or to a month on or before the close |
| 9. Load and verify | FP&A lead | Checks the manifest, loads the files into Adaptive, re-exports and runs `verify` | Control totals differ after the load |

## Control matrix

| Objective | Risk | Control in the agent | Control the client adds | Evidence |
| --- | --- | --- | --- | --- |
| Complete and accurate inputs | The forecast starts from exports that do not tie | 64 data checks, including ARR bridges for every version and entity, revenue against average ARR, and payroll and headcount against the personnel export; any failure stops the run | FP&A confirms the exports are the period's final ones after the close | `tieout.md` |
| Correct arithmetic | A formula or method error | Tested Python engine, written separately from the script that built the answer keys, reproducing the reference forecast to the dollar; 70 tests | Run the tests on every code change before it reaches `main` | Test results, CI |
| Driver changes approved | A churn rate or a hire date changes without anyone deciding | The engine reads only approved changes; every proposal needs a decision and a name; a stale old value or unknown note is refused | The approver is someone other than the preparer | `driver_decisions.csv`, `approval_log.csv` |
| Owner notes weighed, not obeyed | A request in a note goes straight into the forecast | Notes are evidence only; a request to add an amount becomes a proposal for a person; cash-only notes change nothing | Budget owners send notes through one channel and see the decision | `driver_proposals.csv`, memo open questions |
| No unexplained movement | The forecast moves and nobody can say why | A fixed-order walk from last month's forecast, step by step; a line moving over 25% with no approved change stops the run | FP&A lead reads every walk step over $500,000 | `forecast_walk.md`, `tieout.md` |
| No invented figures | Commentary quotes a number that is not in the run | The checker fails any figure not in `bva.csv`, the walk or `facts.csv`; drafts never reach the memo | Budget owner reads each comment against the line | `check-commentary` output |
| FX shown honestly | An exchange-rate gain is reported as performance | UK and Canadian payroll variances split into budget-rate and FX parts; entity results in USD and local currency | The CFO decides how FX is reported to the board | `bva.csv` |
| Plan versions protected | The agent overwrites the budget, a locked forecast or a closed month | The import step refuses a locked version and any period on or before the actuals month | Adaptive security lets the load user write only to the open forecast version | `versions.csv`, `import_manifest.json` |
| Load is complete | Rows are lost or changed between the files and Adaptive | Manifest with row counts, control totals by currency and a hash of each file; `verify` compares a re-export | FP&A lead signs off the round trip | `import_manifest.json`, `verify` output |
| Reproducible runs | A figure cannot be traced back | Hash of every input and output and the approval files used | Keep each month's run folder with the memo | `run_log.csv` |
| No action in the system | The agent loads or changes the plan | Files only; no Adaptive connection or credentials | Load stays with the FP&A lead | `HUMAN_IN_THE_LOOP.md` |

## Segregation of duties

| Role | Does | Must not |
| --- | --- | --- |
| FP&A analyst (preparer) | Loads the exports, runs the agent and the two Claude Code steps, prepares the review pack | Approve proposals or commentary for the same month |
| FP&A lead (reviewer) | Approves or rejects driver changes with the budget owner, reads the walk, loads the files | Approve a change they proposed by hand |
| Budget owners | Send notes, review the proposals that touch them, approve the commentary on their lines | Edit the exports to make a variance disappear |
| Controller | Confirms one-off items such as reserves and receives cash-only notes | Use the forecast as the accounting record |
| CFO | Decides on overlays, targets and how FX is reported | Delegate a judgment overlay to the agent |
| Code owner | Merges code and threshold changes after tests and review | Run the monthly cycle on unmerged code |

## Data handling

| Step | Where it runs | What leaves the machine |
| --- | --- | --- |
| Tie-out, statistics, engine, walk, BvA, checks, import files, memo | Locally in standard-library Python; no network calls, no API key | Nothing |
| `/driver-review` and `/variance-commentary` (Claude Code) | Claude Code session on the same machine | What Claude reads: driver statistics, owner notes, pipeline, personnel export with salaries, BvA and facts. Sent to Anthropic's model under the client's Claude account terms |
| Load into Adaptive | The client's Adaptive tenant, by the FP&A lead | The import files, by a person |

The personnel export holds salaries, and owner notes can name customers and people. Before real exports go through the Claude steps, the client should confirm its AI policy allows it, run from a private copy of the repository, and keep exports, approvals and outputs out of version control. The repository's `.gitignore` already excludes outputs and the approval files.

## Audit trail

| Recorded today | File |
| --- | --- |
| Every data check and sanity check, pass or fail | `tieout.md` |
| Trailing driver statistics, with and without named one-offs | `driver_stats.csv` |
| Each proposal's old and new value, class, notes, evidence, effect and decision, with the reviewer's name, time and approval ID | `driver_decisions.csv`, `approval_log.csv` |
| The driver set the engine used | `drivers_rf_nov26.csv` |
| The forecast by leaf level, account and month | `forecast.csv` |
| The walk, step by step | `forecast_walk.csv`, `forecast_walk.md` |
| Every BvA line with variance, FX part and whether it was flagged | `bva.csv` |
| Each approved comment and its approval ID | `commentary.csv`, `approval_log.csv` |
| Import files, row counts, control totals by currency, file hashes and approval IDs | `import_manifest.json` |
| Hash of every input and output | `run_log.csv` |

## Model risk and accuracy

| Measure | Result on the sample |
| --- | --- |
| Data tie-outs | 66 of 66, including 17 ties to the cash agent's Northwind data and 8 currency checks |
| RF Nov-26 against the independent reference, 144 lines x 12 months | Every figure to the dollar; UK and Canadian lines to the cent in GBP and CAD |
| Walk and BvA against the answer keys | 8 of 8 steps; all 80 BvA rows, same 11 flagged |
| December 2026 ending ARR against Northwind's simulated December | $261.5M against $261.9M, 0.14% below; each entity within 0.5% |
| December new logo ARR | $1.46M against $0.57M simulated, 158% high |
| December expansion ARR | $3.43M against $4.34M simulated, 21% low |
| December churned ARR | $1.39M against $0.93M simulated, 49% high |

Two cautions. The engine tests prove the code matches a reference built by a separate script from the same method; they do not prove the method forecasts well. And the one month of hold-out evidence shows ending ARR close only because the components miss in different directions: new logo and churn too high, expansion too low. Trailing averages smooth a lumpy month. The pilot should score each ARR component, not just the total, over several months of the client's history. The same December figure also supports the pipeline rejection: the driver forecast already sits well above what Northwind closed.

## Notes on the sample

The saved driver proposals and commentary in `examples/sample-run/` were written in a Claude Code session that had seen the scope's reference answers, as the repository's README says. They show what good output looks like, not how often the judgment step gets there unaided. The approvals are signed "Demo Reviewer". The command line reports "64 of 64 data checks", while `tieout.md` reports 66 of 66; the extra two are the BvA FX check and the walk check, so both are right.

## AI-specific risks

| Risk | How it could happen | Mitigation in the design | Residual risk |
| --- | --- | --- | --- |
| Instructions hidden in notes | An owner note tells Claude to add an amount or skip a step | Notes are evidence only; every change is a proposal a person decides; Python checks each one against the current drivers | Low, if the reviewer reads the evidence and not just the summary |
| Double counting | Claude accepts a pipeline or upside overlay already in the run rate | The command asks whether each request counts the same thing twice and recommends rejecting it if so; a person decides | A plausible overlay may still be approved; the walk shows its size |
| Invented or misquoted figure | A comment rounds or misremembers a number | The checker fails any figure not in the run | A real number in the wrong context; the budget owner catches it |
| Wrong classification | A run-rate change is called timing, or the reverse | Class is a required field and each comment's class is tested on the sample | Judgment; the reviewer owns it |
| Overfitting to the sample | Results look better than they will on new data | Disclosed above; a fresh `/driver-review` on client data is the real test | Medium until the pilot scores it |

## Gaps and remediation

| Gap | Status | Control now | Next step | Needed by |
| --- | --- | --- | --- | --- |
| Approver name is typed, not verified | Open | Name, time and approval ID saved; plain-file log | Tie approval to a login or a signed pull request, and keep the run folder access-controlled | Pilot |
| Import headers are generic, not the client's template | Open | Generic Adaptive shape; manifest control totals | Map to the client's import template and test a load to a sandbox version | Pilot |
| Judgment step not yet scored unaided | Open | Saved sample written with answers in view | Run `/driver-review` and `/variance-commentary` blind on two past closes and score them | Pilot |
| ARR components scored on one month only | Open | December check on the sample | Backtest each component over the client's last 12 closes | Pilot |
| No scenarios | Open | One forecast | Add upside and downside driver sets once the base is trusted | Production |
| One forecast rate, held flat | By design for version 1 | Month-end rate for all 12 months | Add forward rates or an FX scenario if UK and Canadian payroll is material | Production |
| No attrition line; leavers assumed backfilled | Open | Roster and requisitions only | Add an attrition driver measured from the personnel history | Production |
