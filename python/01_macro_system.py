"""Macro system: which regime are growth, inflation, policy and the curve in right now?

Four calls, about 8 credits a pass. The cross-asset context needs Pro; the
script says so and carries on if your plan does not have it.

    python 01_macro_system.py
"""

from __future__ import annotations

from _common import client, rows, run

c = client()

inflation = run("Inflation, every measure, four windows", lambda: c.inflation())
run("Jobs, every measure, four windows", lambda: c.jobs())
run("Fed odds", lambda: c.rate_odds())
run("Cross-asset context (Pro)", lambda: c.market_context())

# A small read from the inflation payload: which measures came back. The field
# names are documented at https://helious.io/developers/ under /v1/inflation.
measures = rows(inflation, "measures")
if measures:
    print("\nInflation measures returned:", ", ".join(str(m.get("name") or m.get("slug")) for m in measures[:8]))
