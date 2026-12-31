"""Keep spreadsheet formulas out of the CSV files the agent writes.

Excel, Google Sheets and other spreadsheets treat a cell that starts with
= + - or @ as a formula. A note such as =HYPERLINK("http://...") in a source
file would then run when someone opens commentary.csv. Text cells that start
with one of those characters (or a tab, a carriage return or a Unicode minus
sign) get a leading apostrophe, which spreadsheets show as plain text.

Numbers are left alone, so a negative variance like -525443 stays a number.
Copied from coa-mapping-agent, with the Unicode minus sign added.
"""

FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r", "\u2212")


def is_number(text):
    try:
        float(text)
        return True
    except ValueError:
        return False


def safe_cell(value):
    """Return the value, with a leading apostrophe if it could run as a formula."""
    if isinstance(value, str) and value.startswith(FORMULA_STARTS) and not is_number(value):
        return "'" + value
    return value


def safe_row(row):
    """safe_cell for every value in a dict (DictWriter) or a list (writer)."""
    if isinstance(row, dict):
        return {k: safe_cell(v) for k, v in row.items()}
    return [safe_cell(v) for v in row]
