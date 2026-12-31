# Security Policy

rolling-forecast-agent is an open-source demo with synthetic data. It prepares a rolling forecast,
commentary and Adaptive-style import files for a person to review. It runs on your own computer and
never connects to Adaptive Planning or any other system.

## Supported versions

There are no numbered releases yet. Only the latest code on the `main` branch is supported, and
security fixes go there.

| Version | Supported |
|---|---|
| `main` (latest) | Yes |
| Older commits | No |

## Reporting a vulnerability

Please report security problems privately, not in a public issue:

1. Go to the repo's **Security** tab on GitHub.
2. Click **Report a vulnerability**.
3. Describe the problem, the steps to reproduce it, and what an attacker could do with it.
   Use synthetic data in your report, never real plan or payroll data.

Please don't share the details publicly until a fix is out.

## What to expect after a report

- **Acknowledgment** within 7 days.
- **First assessment** within 14 days: whether it's confirmed, how serious it is, and the plan.
- **Fix** on `main` as soon as practical, with credit to you in the advisory if you'd like it.
- If the report isn't accepted, you'll get a short explanation.

This is a personal open-source project maintained in spare time, so these are targets rather
than guarantees.

## How the agent handles data

| What | How |
|---|---|
| Where it runs | Locally, on your computer. The Python code makes no network calls and needs no API key. |
| What it reads | The files in `data/`: the Adaptive-style exports, personnel, drivers, rates, owner notes, pipeline, the cash agent's frozen Northwind figures and materiality. |
| What it writes | Files in `output/` (or the folder you choose) and, when a person approves, `data/driver_decisions.csv`, `data/drivers_rf_nov26_approved.csv`, `data/commentary.csv` and `data/approval_log.csv`. Nothing else. |
| Adaptive and other systems | Never connected, never written to. A person loads the import files. |
| What Claude Code sees | When you run `/driver-review` or `/variance-commentary`, Claude Code reads the driver statistics, owner notes, pipeline, personnel and BvA files. That means plan figures, salaries and notes are sent to Anthropic's model as part of your Claude Code session, under your Claude account's terms. The Python run (`python3 -m rolling_forecast ...`) sends nothing anywhere. |

## Keep real data and secrets out of the repo

- **This repo is public.** Don't commit real exports, a real roster, real salaries, approval files
  or any file from `output/`. `output/` and the approval files in `data/` are in `.gitignore`, but
  check `git status` before every commit.
- Personnel exports hold salaries. Keep real ones in a private copy of the repo, or outside the
  repo folder, and check that company policy allows them to be processed by an AI service before
  running the slash commands on them.
- Never commit secrets: API keys, tokens, passwords, connection strings or `.env` files. The
  agent doesn't need any.
- If you commit something sensitive by mistake, deleting it in a new commit is not enough,
  because it stays in the history. Remove it from the history and rotate any exposed secret.

## Known limitations

- **Spreadsheet formulas in text: handled.** Every CSV the agent writes escapes a text cell that
  starts with `=`, `+`, `-`, `@`, a Unicode minus sign, a tab or a carriage return by adding a
  leading apostrophe, so Excel or Google Sheets shows it as text instead of running it. Numbers are
  left alone. Files Claude Code writes are escaped again when the approve steps copy them.
- **Instructions hidden in data.** An owner note could contain text that tries to steer Claude.
  The slash commands treat notes as evidence only, every driver change and comment is approved by
  a person, Python checks each proposal against the current drivers and works out its effect, and
  the commentary checker fails any figure that isn't in the run.
- **Approvals record who approved, but don't verify it.** The approve steps need `--by "Name"` and
  save that name, the time and an approval ID, and add a line to `approval_log.csv`. The name is
  typed, not checked against a login, and the log is a plain file anyone with access to the folder
  can edit. For audit evidence, keep the folder access-controlled and keep your own sign-off.
- **Generic import headers.** The import files follow a generic Adaptive shape. Check them against
  your tenant's import template before loading anything real.
