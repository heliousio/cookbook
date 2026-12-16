"""Macro forecast: what does the market already price, and where is my forecast different?

Reads the fed funds futures strip, the cut and hike odds, the inflation and
jobs measures and the next week of releases, then prints the gap between
your own view and the market's. Five calls, 5 credits a run (the rate path
is free on some tiers). Edit MY_VIEW_YEAR_END_FF.

    python 03_macro_forecast.py
"""

from __future__ import annotations

import datetime as dt

from _common import client, rows, run

# Your view: where fed funds ends the year, in percent. Change it.
MY_VIEW_YEAR_END_FF = 3.25

c = client()

# One lane at a time: the fed funds (ff) and SOFR (sr3) strips are not
# comparable contract by contract.
path = run("The fed funds path the market prices", lambda: c.rate_path(lane="ff"))
run("Cut and hike odds", lambda: c.rate_odds())
run("Inflation", lambda: c.inflation())
run("Jobs", lambda: c.jobs())
run("The next week of releases", lambda: c.calendar(days_ahead=7, country="US", limit=40))

# The payload: data.lanes.ff.contracts[] with month ("2026-12"), code, stub
# (True while the current month is still settling), elapsed_pct and
# rates: {now, m6, m12}. Documented at https://helious.io/developers/fed-rate-probability-api/
contracts = rows(path, "lanes", "ff", "contracts")
if contracts:
    today = dt.date.today()
    # The December contract of this year, unless it is already the half-settled
    # current month, in which case the market's "year end" is next December.
    year = today.year + (1 if today.month == 12 else 0)
    pick = next((r for r in contracts if r.get("month") == f"{year}-12"), None)
    if pick and isinstance(pick.get("rates"), dict) and pick["rates"].get("now") is not None:
        implied = float(pick["rates"]["now"])
        gap = MY_VIEW_YEAR_END_FF - implied
        print(f"\nMarket prices {implied:.2f}% for the {pick['month']} fed funds contract; your view is {MY_VIEW_YEAR_END_FF:.2f}%: a gap of {gap:+.2f} points.")
    else:
        print(f"\nNo {year}-12 contract in the strip; months returned: {', '.join(str(r.get('month')) for r in contracts[:12])}")
