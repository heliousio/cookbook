"""Dashboard: yields, the curve, the week's prints, the auctions and the regime on one screen.

Prints a one-page text dashboard. Drop the same calls into Streamlit, a
Grafana JSON source or a Slack daily post. Five calls, 5 credits a run (the
full recipe adds the Treasury curve, volatility and the feed, about 7). The
cross-asset context and the rates board are Pro boards; below Pro they
answer with a plan note instead of the data.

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

# Auction rows: date, tenor, type, high_yield, tail_bps (None for bills and
# official-record rows), btc (bid-to-cover), indirect_pct.
# Documented at https://helious.io/developers/treasury-auction-api/
table = rows(auctions, "auctions")
if table:
    print(f"\n  {'date':10}  {'security':16}  {'high yld':>8}  {'tail bp':>7}  {'b/c':>5}  {'indirect':>8}")
    for a in table:
        tail = a.get("tail_bps")
        tail_text = "n/a" if tail is None else f"{float(tail):+.1f}"
        security = f"{a.get('tenor', '')} {a.get('type', '')}".strip()
        btc = a.get("btc")
        ind = a.get("indirect_pct")
        print(f"  {str(a.get('date', '')):10}  {security:16}  {str(a.get('high_yield', '')):>8}  {tail_text:>7}  {('' if btc is None else f'{float(btc):.2f}'):>5}  {('' if ind is None else f'{float(ind):.1f}%'):>8}")
