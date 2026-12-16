"""Research notebook: what happened at past prints and auctions?

Lists the tracked series, pulls one release's consensus record and the
auction history for one tenor, and prints them as tables you can paste into
a notebook or load into pandas. About 7 credits a pass; history depth
follows your plan.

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
print(f"{len(names)} tracked series. First ten:")
for s in names[:10]:
    print(f"  {str(s.get('slug')):24} {s.get('name')}")

run(f"Series {series_slug}", lambda: c.series(series_slug))

hist = run(f"Consensus record for {series_slug}", lambda: c.calendar_history(event=series_slug, country="US", limit=12))
history = rows(hist, "history")
if history:
    print("\n  date        actual    forecast  previous  sigma")
    for r in history:
        print(f"  {str(r.get('date', r.get('datetime_utc', '')))[:10]}  {str(r.get('actual')):8}  {str(r.get('forecast')):8}  {str(r.get('previous')):8}  {r.get('sigma')}")

auctions = run(f"{tenor} auctions", lambda: c.auctions(tenor=tenor, limit=12))
tails = [float(a["tail_bps"]) for a in rows(auctions, "auctions") if a.get("tail_bps") is not None]
if tails:
    stopped = sum(1 for t in tails if t < 0)
    print(f"\n  {len(tails)} auctions with a measured tail; mean {sum(tails) / len(tails):+.2f} bp, {stopped} stopped through.")
