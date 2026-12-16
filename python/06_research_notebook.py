"""Research notebook: what happened at past prints and auctions?

Lists the tracked series, pulls one release's consensus record and the
auction history for one tenor, and prints them as tables you can paste into
a notebook or load into pandas. Three calls, about 2 to 3 credits a run (the
series list is free on keyed plans). History depth follows your plan; the
consensus record is empty on Free.

    python 06_research_notebook.py cpi 10y
"""

from __future__ import annotations

import sys

from _common import client, rows, run

series_slug = sys.argv[1] if len(sys.argv) > 1 else "cpi"
tenor = sys.argv[2] if len(sys.argv) > 2 else "10y"

c = client()

catalog = run("The tracked series", lambda: c.series_list())
names = rows(catalog, "series")
if names:
    print(f"{len(names)} tracked series. First ten:")
    for s in names[:10]:
        print(f"  {str(s.get('slug')):24} {s.get('name')}")

# The consensus record: data.rows[] of ConsensusRow with date, consensus,
# actual, previous and surprise {label, z_score} or null. Numbers, not strings.
# Documented at https://helious.io/developers/economic-calendar-api/
hist = run(f"Consensus record for {series_slug}", lambda: c.calendar_history(event=series_slug, country="US", limit=12))
history = rows(hist, "rows")
if history:
    print(f"\n  {'date':10}  {'actual':>8}  {'consensus':>9}  {'previous':>8}  {'z':>6}  label")
    for r in history:
        surprise = r.get("surprise") or {}
        z = surprise.get("z_score")
        print(f"  {str(r.get('date', ''))[:10]}  {str(r.get('actual')):>8}  {str(r.get('consensus')):>9}  {str(r.get('previous')):>8}  {('' if z is None else f'{float(z):+.2f}'):>6}  {surprise.get('label', '')}")
elif hist is not None:
    print("\n  No consensus rows inside this plan's window.")

# Auction rows: tail_bps is None for bills and official-record rows.
auctions = run(f"{tenor} auctions", lambda: c.auctions(tenor=tenor, limit=12))
tails = [float(a["tail_bps"]) for a in rows(auctions, "auctions") if a.get("tail_bps") is not None]
if tails:
    stopped = sum(1 for t in tails if t < 0)
    print(f"\n  {len(tails)} auctions with a measured tail; mean {sum(tails) / len(tails):+.2f} bp, {stopped} stopped through.")
