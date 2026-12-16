"""Dashboard: yields, the curve, the week's prints, the auctions and the regime on one screen.

Prints a one-page text dashboard. Drop the same calls into Streamlit, a
Grafana JSON source or a Slack daily post. About 7 credits a pass; the
cross-asset context and the full rates board need Pro.

    python 05_dashboard.py
"""

from __future__ import annotations

from _common import client, rows, run

c = client()

print("HELIOUS DASHBOARD")
run("Context (Pro)", lambda: c.market_context())
run("Rates and regime (Pro)", lambda: c.rates())
run("Fed odds", lambda: c.rate_odds())
run("This week's releases", lambda: c.calendar(days_back=2, days_ahead=5, country="US", limit=40))
auctions = run("Recent auctions", lambda: c.auctions(limit=5))

table = rows(auctions, "auctions")
if table:
    print("\n  date        tenor      high yield   tail bp   b/c    indirects")
    for a in table:
        tail = a.get("tail_bps")
        tail_text = "n/a" if tail is None else f"{float(tail):+.1f}"
        print(f"  {a.get('date')}  {str(a.get('tenor')):9}  {str(a.get('high_yield')):>9}   {tail_text:>7}   {a.get('bid_to_cover')}   {a.get('indirect_pct', a.get('indirects', ''))}")
