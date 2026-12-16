"""Macro system: which regime are growth, inflation, policy and the curve in right now?

This script makes four calls, 4 credits a run (the full recipe the API
describes has eight steps, about 8 credits). The cross-asset context is a
Pro board; below Pro the call answers with a plan note instead of the data.

    python 01_macro_system.py
"""

from __future__ import annotations

from _common import client, rows, run

c = client()

inflation = run("Inflation, every measure, four windows", lambda: c.inflation())
run("Jobs, every measure, four windows", lambda: c.jobs())
run("Fed odds", lambda: c.rate_odds())
run("Cross-asset context (Pro)", lambda: c.market_context())

# The inflation payload: data.measures[] with key, name, yoy and the a1/a3/a6
# annualised windows. Documented at https://helious.io/developers/inflation-api/
measures = rows(inflation, "measures")
if measures:
    print("\nInflation measures returned:")
    for m in measures[:8]:
        print(f"  {str(m.get('name')):40} yoy {m.get('yoy')}  3m ann. {m.get('a3')}  6m ann. {m.get('a6')}")
