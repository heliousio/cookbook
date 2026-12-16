"""Macro forecast: what does the market already price, and where is my forecast different?

Reads the fed funds and SOFR path, the cut and hike odds, the inflation and
jobs measures and the next week of releases, then prints the gap between
your own view and the market's. Edit MY_VIEW_YEAR_END_FF. About 8 credits a pass.

    python 03_macro_forecast.py
"""

from __future__ import annotations

import datetime as dt

from _common import client, rows, run

# Your view: where fed funds ends the year, in percent. Change it.
MY_VIEW_YEAR_END_FF = 3.25

c = client()

path = run("The rate path the market prices", lambda: c.rate_path())
run("Cut and hike odds", lambda: c.rate_odds())
run("Inflation", lambda: c.inflation())
run("Jobs", lambda: c.jobs())
run("The next week of releases", lambda: c.calendar(days_ahead=7, country="US", limit=40))

# Compare your view with the last contract of this year in the path.
contracts = rows(path, "contracts")
if contracts:
    year = str(dt.date.today().year)
    this_year = [r for r in contracts if str(r.get("expiry", r.get("month", "")))[:4] == year]
    pick = this_year[-1] if this_year else contracts[0]
    implied = pick.get("implied_rate", pick.get("rate"))
    if implied is not None:
        gap = MY_VIEW_YEAR_END_FF - float(implied)
        print(f"\nMarket prices {float(implied):.2f}% for {pick.get('expiry', pick.get('month'))}; your view is {MY_VIEW_YEAR_END_FF:.2f}%: a gap of {gap:+.2f} points.")
elif path is not None:
    print("\nThe contract rows sit under another key on your plan; print(path.data) to see them.")
