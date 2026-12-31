# Changelog

All notable changes to rolling-forecast-agent are recorded here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project
aims to use [Semantic Versioning](https://semver.org/spec/v2.0.0.html). No version has been
tagged yet; 0.1.0 below is the proposed first release.

## [Unreleased]

### Fixed

- **Tie-out count:** a full run now prints the same count as `tieout.md` (66 of 66: the 64 data checks plus the BvA FX and walk checks), where it used to print 64 of 64 before the last two checks ran. A run with no driver decisions yet says that it has only the 64 data checks.

### Added

- **Narrated video:** `media/Rolling Forecast Agent Step-by-Step Video.mp4`, a 2 min 33 s narrated walkthrough of the November sample run, linked from the README.
- **Client docs:** `client docs/` with an executive memo, a controls and risk memo, a board presentation, a rolling forecast dashboard, a client pitch deck and an overview guide, built from a fresh run on the sample data.

## [0.1.0] - 2026-12-31

### Added

- **Sample data:** Northwind Cloud, Inc. (fictional), tied to cash-forecast-agent's simulator month
  by month, in three entities (US01 USD, UK01 GBP, CA01 CAD) with six departments each; the scripts
  that build it and the answer keys in `tools/`.
- **Stage 1, load and tie out:** `data.py` and `tieout.py`, 64 data checks plus the BvA FX check and
  the walk check, 66 in all.
- **Stage 2, driver engine and roll:** `drivers.py`, `fx.py`, `engine.py`, `roll.py`, `walk.py` and
  `plan.py`. RF Nov-26 matches the reference to the dollar, and UK and Canadian lines to the cent.
- **Stage 3, driver review:** `stats.py`, `review.py`, the `/driver-review` command, and the
  `effects` and `approve` subcommands.
- **Stage 4, BvA and commentary:** `bva.py` with FX parts, `commentary_check.py`, the
  `/variance-commentary` command, and the `check-commentary` and `approve-commentary` subcommands.
- **Stage 5, import and memo:** `import_file.py` with the manifest and the `verify` round trip,
  `memo.py`, `guards.py` sanity checks, and a reviewed sample run in `examples/sample-run/`.
- README, CLAUDE.md, HUMAN_IN_THE_LOOP.md, SECURITY.md and 70 tests.
