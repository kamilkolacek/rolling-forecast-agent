"""Shared test helpers. Only the tests read the answer keys in data/."""
import csv
import tempfile
from functools import lru_cache
from pathlib import Path

from rolling_forecast.__main__ import monthly_run
from rolling_forecast.data import DATA_DIR

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "examples" / "sample-run"
DECISIONS = SAMPLE / "driver_decisions.csv"
COMMENTARY = SAMPLE / "commentary.csv"
CLOSE = "2026-11"


def answer_key(name):
    with open(DATA_DIR / f"answer_key_{name}.csv", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def read(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@lru_cache(maxsize=1)
def sample_run():
    """One full run on the reviewed sample decisions and commentary, into a temporary folder."""
    out = Path(tempfile.mkdtemp(prefix="rf_test_"))
    code, result = monthly_run(CLOSE, out, DECISIONS, COMMENTARY, quiet=True)
    assert code == 0, "the sample run failed"
    return result
