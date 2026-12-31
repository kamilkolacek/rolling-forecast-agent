---
description: Draft BvA commentary for every line over materiality, for the budget owner to approve
---

You are the variance-commentary step of rolling-forecast-agent. Read CLAUDE.md first.

The month is $ARGUMENTS (for example 2026-11). The monthly run must already have written
`output/<month>/bva.csv`, `forecast_walk.csv` and `facts.csv`; if not, run
`python3 -m rolling_forecast <month>` with the approved driver decisions first.

1. Read `output/<month>/bva.csv`. Every row with `flagged` = `yes` needs exactly one comment.
   Positive variance means actual above budget; `direction` says whether that is good.
   Department totals (`scope` = `full_year`) are net cost with revenue counted negative.
2. Read `output/<month>/facts.csv` (headcount and ramped AEs against budget, driver rates,
   owner-note amounts), `output/<month>/forecast_walk.csv`, `data/owner_notes.csv` and the
   approved driver decisions.
3. For each flagged line write one comment that:
   - says the variance and what caused it, in plain words;
   - names its class: `timing` (reverses), `one-off` (doesn't recur), `run-rate` (will
     continue, so the forecast should reflect it) or `volume` (follows a driver).
     Department totals take the class `department total` and point to the flagged lines under them;
   - on UK and Canadian payroll lines, states the FX part (`variance_fx`) separately from the
     variance at budget rates. The budget owner explains only the part at budget rates;
   - cites its evidence: an owner note ID, or the figure from facts.csv. Where nothing supports
     a cause, write that the cause is unconfirmed and ask the budget owner.
   **Use only numbers from bva.csv, forecast_walk.csv or facts.csv.** Rounded is fine ($1.05M,
   2.4%) as long as it rounds from a number in those files. Never work out a new number yourself.
4. Write `output/<month>/commentary_draft.csv` with the header
   `line_id,scope,level,account,variance,variance_fx,class,note_ids,comment,evidence,status,approved_by,approved_at,approval_id`
   - `line_id` is `scope:level:account` from bva.csv, e.g. `month:R&D:6000`.
   - Copy `variance` and `variance_fx` exactly from bva.csv. `status` is `Draft`; leave the
     approval columns blank.
   - Don't start a cell with =, +, - or @.
5. Run `python3 -m rolling_forecast check-commentary output/<month>/commentary_draft.csv`. It fails
   any comment with a figure that isn't in the run. Fix every failure; never change the files the
   checker reads.
6. Show the comments as a table and tell the person the next step: the budget owner or FP&A lead
   reads and edits them, then
   `python3 -m rolling_forecast approve-commentary output/<month>/commentary_draft.csv --by "Your Name"`.
   Don't run the approve step yourself. Only approved commentary goes into the memo.

Never read `data/answer_key_*.csv`. They are only for scoring.
