"""Stage 2: exchange rates by version.

Rates are USD per GBP or CAD, as in the cash forecast agent's daily table.
  - Actuals translate at each month's average rate.
  - The budget uses one rate, held flat.
  - A new rolling forecast takes the month-end rate of its last actual month, held flat for
    all 12 months. That needs no view on where rates go; treasury forward rates could become
    a driver later.
"""


def forecast_rates(fx, currencies, actuals_through):
    """{currency: rate} for a new forecast: the actuals-through month's month-end rate."""
    return {c: fx[("Actuals", c, actuals_through)][1] for c in currencies}


def budget_rate(fx, currency, budget_version, first_month):
    return fx[(budget_version, currency, first_month)][0]


def rate_rows(version, rates, periods, month_label):
    """Rows for the exchange-rate import: one a currency and month, average = end (held flat)."""
    return [{"Version": version, "Currency": c, "Period": month_label(ym), "Rate Average": rates[c], "Rate End": rates[c]}
            for c in sorted(rates) for ym in periods]
