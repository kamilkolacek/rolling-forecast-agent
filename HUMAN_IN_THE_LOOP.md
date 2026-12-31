# Human in the loop

rolling-forecast-agent prepares a new rolling forecast. People decide what goes into it, and only a
person loads it into Adaptive. This page says where a person must decide, how a reviewer approves
driver changes and commentary, and what the agent never does on its own.

## Who decides what

| Decision | Who | How |
|---|---|---|
| Tie out the data, measure the drivers, run the engine, the walk and the BvA | Python | `rolling_forecast/`, the same answer to the dollar every time |
| Propose driver changes, with evidence and owner-note IDs | Claude Code | `/driver-review`, writing `output/<month>/driver_proposals.csv` |
| Approve or reject each driver change | **A person** (FP&A lead, with the budget owner) | Write `approve` or `reject` in the decision column, then `python3 -m rolling_forecast approve output/<month>/driver_proposals.csv --by "Your Name" --note "..."` |
| Draft BvA commentary for each line over materiality | Claude Code | `/variance-commentary`, writing `output/<month>/commentary_draft.csv` |
| Approve or edit each comment | **The budget owner or FP&A lead** | Edit the drafts, then `python3 -m rolling_forecast approve-commentary output/<month>/commentary_draft.csv --by "Your Name"` |
| Load the import files into Adaptive | **The FP&A lead** | Check `import_manifest.json`, load the files into the version it names |
| Call the forecast final | **The FP&A lead** | After the load, export the version and run `python3 -m rolling_forecast verify` |

## The gates, in order

1. **Tie-out.** Any failed data check stops the run before anything is forecast.
2. **Driver decisions.** The first run stops after writing `driver_stats.csv` until a decisions file
   exists. Every proposal needs a decision and a reviewer's name; the engine reads only approved
   changes, and a rejected one never reaches it.
3. **Sanity checks.** Whatever was approved, the run stops if ending ARR grows less than -10% or more
   than 40% in 12 months, a department's headcount falls below its active roster, gross margin
   leaves 60% to 90%, or a GL line moves more than 25% from last month's forecast with no approved
   change on that account.
4. **Commentary.** A comment with a figure that isn't in the run fails the check and can't be
   approved. Drafts never appear in the memo; until every comment is approved, the memo says the
   commentary is waiting for review.
5. **Import.** The code refuses a locked version and any period on or before the actuals-through
   month. The manifest carries control totals by currency, file hashes and the approval IDs.
6. **Round trip.** After the load, the re-export must match the manifest's control totals.

## How a reviewer works the driver proposals

1. Run `python3 -m rolling_forecast <month>`. It checks the data and writes `driver_stats.csv`.
2. Run `/driver-review <month>` in Claude Code. Each proposal has the old and new value, the class
   (run-rate, timing, one-off or volume), the owner notes it rests on, the evidence, Claude's
   recommendation and the effect on 12-month operating income, worked out by Python.
3. Read every proposal. Write `approve` or `reject` in the `decision` column of each. A proposal
   with two rows (an event moving month) takes the same decision on both. To change a value, edit
   `new_value` and run `effects` again before approving.
4. Approve with your name and a note. The decisions go to `data/driver_decisions.csv` with your
   name, the time and an approval ID, and each one is added to `data/approval_log.csv`. The command
   won't run without a name or with a proposal left undecided.
5. Run the month again and read `forecast_walk.md` and `tieout.md`.

In the sample, the reviewer rejected P-08: the CRO's request to add $477,310 of December pipeline on
top of the forecast (N-02). The driver forecast already holds $1.46M of December new logo ARR from
the same account executives, so the pipeline would count those deals twice. The memo lists it as an
open question for the budget owner.

## How the commentary gets approved

1. Run `/variance-commentary <month>`. It writes one draft comment per flagged line in `bva.csv`,
   with the cause, the class, the FX part on UK and Canadian payroll lines and the evidence.
2. Run `python3 -m rolling_forecast check-commentary output/<month>/commentary_draft.csv`. Every
   figure must come from `bva.csv`, the walk or `facts.csv`.
3. The budget owner or FP&A lead reads and edits each comment. Where a comment says the cause is
   unconfirmed, the budget owner answers it before approval.
4. `python3 -m rolling_forecast approve-commentary output/<month>/commentary_draft.csv --by "Your Name"`
   marks every comment Approved and logs each one. It refuses if any figure fails the check.

## What the agent never does on its own

- **Load anything into Adaptive.** It has no connection to Adaptive and no credentials for it.
- **Approve its own work.** Approval is a separate command a person runs. The slash commands
  don't run it.
- **Act on an owner note.** Notes are evidence it can cite. A note asking to add an amount goes to
  a person as a proposal.
- **Write to a locked version or an actual month.** The import step refuses both.
- **Put draft commentary in the memo.** Only approved comments appear.
