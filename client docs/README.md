# Client docs

Six pieces for taking the rolling forecast agent to a client, a CFO or a board. Each comes as a PDF to send; the memos and the guide also have a Markdown copy that reads on GitHub, and the two decks come as editable PowerPoint in Arial.

| # | Document | For | Files |
| --- | --- | --- | --- |
| 1 | Executive memo | A CFO: RF Nov-26 for Dec 2026 to Nov 2027, the FY26 outlook by entity, the walk from last month's forecast, lines over materiality, driver decisions and the decisions needed | [Markdown](01-executive-memo.md) · [PDF](01-executive-memo.pdf) |
| 2 | Controls and risk memo | The CFO, FP&A lead, Controller and internal audit: where the agent sits in the close, control matrix, segregation of duties, data handling, audit trail, model risk, AI risks, gaps to close before a pilot | [Markdown](02-controls-and-risk-memo.md) · [PDF](02-controls-and-risk-memo.pdf) |
| 3 | Board presentation, 9 slides | A board: summary, ARR outlook, FY26 against budget, the walk, lines over materiality, driver decisions, checks and decisions | [PowerPoint](03-board-presentation.pptx) · [PDF](03-board-presentation.pdf) |
| 4 | Rolling forecast dashboard, 2 pages | A one-glance view: headline figures, ARR against budget, monthly revenue and operating income, ARR bridge, entities, walk, flagged lines, driver decisions, checks and the December hold-out | [PDF](04-rolling-forecast-dashboard.pdf) |
| 5 | Client pitch deck, 11 slides | A first meeting with a prospective client: problem, what the agent does, sample results, accuracy, controls, gaps fixed first, a 4-week pilot and pass marks | [PowerPoint](05-client-pitch-deck.pptx) · [PDF](05-client-pitch-deck.pdf) |
| 6 | Overview and instructions | The FP&A team that runs it after each close: inputs, commands, outputs, thresholds, how to review and limits | [Markdown](06-overview-and-instructions.md) · [PDF](06-overview-and-instructions.pdf) |

Documents 1, 3 and 4 are written as if for the fictional Northwind Cloud, Inc., after the November 2026 close. Every figure comes from a fresh run of the agent's own code on its own synthetic data, with the reviewed sample decisions and commentary:

```bash
python3 -m rolling_forecast 2026-11 \
    --decisions examples/sample-run/driver_decisions.csv \
    --commentary examples/sample-run/commentary.csv
```

That run matches the saved sample in [`examples/sample-run/2026-11/`](../examples/sample-run/2026-11/) file for file, apart from the timestamps in `run_log.csv`. Before any figure went into a document, the forecast (144 lines x 12 months), the walk, all 80 budget comparison lines, the driver statistics and the import control totals were checked against the answer keys in [`data/`](../data/), and all matched. FY26 revenue against budget and the monthly views come from the same run's forecast and the planning exports in `data/`.

## Notes on the figures

- **Tie-out count.** The command line and `tieout.md` both report 66 of 66 checks: the 64 data checks that can stop a run, plus the BvA FX check and the walk check, which run once the forecast is built. These documents use 66.
- **December hold-out.** The main README reports only December ending ARR (0.14% below Northwind's simulated December). The same answer key shows the components missing in opposite directions: new logo ARR 158% high, expansion 21% low and churn 49% high. The controls memo, board deck, dashboard and pitch deck show all four.
- **Sample judgment.** The saved driver proposals and commentary were written in a Claude Code session that had seen the scope's reference answers, as the main README says, and the approvals are signed "Demo Reviewer". These documents present the judgment results as what good output looks like, not as a measured hit rate.
- **No differences found.** Every figure in the main README, `forecast_memo.md` and the sample outputs that these documents use matches the fresh run.

## Checks run

- Tests: 70 of 70 pass with `python3 -m unittest discover tests`.
- The sample commentary passes `check-commentary` against the fresh run.
- The Claude Code steps (`/driver-review`, `/variance-commentary`) were not rerun; the documents use the saved, approved sample.
- The decks were checked as rendered by LibreOffice, not in PowerPoint.

Names, dates and targets in [brackets] in the controls memo, the board deck's decision dates and the pitch deck are placeholders to fill in per client.

Nothing here is investment or accounting advice. The company, its customers, people and figures are made up, and no firm has reviewed or endorsed these documents.
