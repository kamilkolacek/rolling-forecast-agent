"""Stage 2: roll the window forward one month.

After each close, the month that just closed drops out as an actual and a new 12th month joins.
  - The run starts from each entity's actual ending ARR for the closed month and the personnel
    sheet, never from last month's forecast.
  - FIXED rows that ended in the closed month drop out; rows that started on or before it now
    start the month after; running rows that reached the old last month (rent, depreciation)
    extend into the new one at their last value.
  - Lines that follow ARR need nothing: they recalculate from the new month's ARR.
"""
from .data import gap, month_label, parse_month, shift


def roll_drivers(prior_rows, close, prior_last):
    """The prior forecast's driver rows, rolled to the window that starts the month after close."""
    new_first, new_last = shift(close, 1), shift(prior_last, 1)
    rows = []
    for row in prior_rows:
        row = dict(row)
        if row["driver_code"] == "FIXED":
            first, last = parse_month(row["from_period"]), parse_month(row["to_period"])
            if gap(last, close) >= 0:
                continue  # ended in a month that is now actual
            if gap(first, close) >= 0:
                row["from_period"] = month_label(new_first)
            if last == prior_last:
                row["to_period"] = month_label(new_last)  # a running line extends into the new 12th month
        rows.append(row)
    return rows


def starting_arr(inp, close):
    """Each entity's actual ending ARR for the closed month."""
    m = inp.model
    return {e: inp.actuals[(m.leaf(e, "CORP"), "M_ARR_END")][close] for e in m.entities}


def window(close, n=12):
    first = shift(close, 1)
    return first, [shift(first, i) for i in range(n)]
