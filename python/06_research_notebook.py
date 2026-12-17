"""Research notebook: what happened at past prints and auctions, and what did the market do after?

Lists the tracked series, pulls one release's consensus record, the auction
history for one tenor, and the Treasury closes around each auction, then
prints them as tables you can paste into a notebook or load into pandas.
Four calls, 3 credits a run (2 when the tenor has no daily close to compare;
the series list is free; a release name Helious does not know is refused and
not charged). History depth follows your plan; the consensus record is empty
on Free.

    python 06_research_notebook.py cpi 10y
"""

from __future__ import annotations

import re
import sys

from _common import client, rows, run

# Tenors with a daily close on /v1/yields, for the market's move around each auction.
CLOSE_SYMBOL = {"2y": "US2Y", "5y": "US5Y", "10y": "US10Y", "20y": "US20Y", "30y": "US30Y", "13w": "US3M"}


def main() -> None:
    series_slug = sys.argv[1] if len(sys.argv) > 1 else "cpi"
    tenor = (sys.argv[2] if len(sys.argv) > 2 else "10y").lower()
    m = re.fullmatch(r"(\d+)\s*-?\s*(y|yrs?|years?|w|wks?|weeks?)", tenor)
    if m:  # "10-year" and "10y" are the same tenor
        tenor = f"{m.group(1)}{m.group(2)[0]}"
    c = client()

    catalog = run("The tracked series", lambda: c.series_list())
    names = rows(catalog, "series")
    if names:
        print(f"{len(names)} tracked series. First ten:")
        for s in names[:10]:
            print(f"  {str(s.get('slug')):24} {s.get('name')}")

    # The consensus record: data.rows[] with date (the release), period (the month
    # it measures), consensus, actual, previous, revised and surprise {label, z_score}.
    # Documented at https://helious.io/developers/economic-calendar-api/
    hist = run(f"Consensus record for {series_slug}", lambda: c.calendar_history(event=series_slug, country="US", limit=12))
    history = rows(hist, "rows")
    if history:
        print(f"\n  {'released':10}  {'period':7}  {'actual':>8}  {'consensus':>9}  {'previous':>8}  {'revised':>7}  {'z':>6}  label")
        for r in history:
            surprise = r.get("surprise") or {}
            z = surprise.get("z_score")
            print(f"  {str(r.get('date', ''))[:10]}  {str(r.get('period') or ''):7}  {str(r.get('actual')):>8}  {str(r.get('consensus')):>9}  "
                  f"{str(r.get('previous')):>8}  {str(r.get('revised') if r.get('revised') is not None else ''):>7}  {('' if z is None else f'{float(z):+.2f}'):>6}  {surprise.get('label', '')}")
    elif hist is not None:
        print("\n  No consensus rows inside this plan's window.")

    # Auction rows: tail_bps is None for bills and official-record rows (no when-issued yield captured).
    auctions = run(f"{tenor} auctions", lambda: c.auctions(tenor=tenor, limit=12))
    table = rows(auctions, "auctions")
    if not table:
        return

    # The market around each auction: the tenor's 17:00 New York close on the
    # auction day against the session before (the day's move, auction included)
    # and the session after.
    closes: dict[str, float] = {}
    symbol = CLOSE_SYMBOL.get(tenor)
    oldest = min(str(a.get("date")) for a in table)
    if symbol:
        ylds = run(f"Treasury closes since {oldest}", lambda: c.yields(since=oldest, limit=400))
        for s in rows(ylds, "sessions"):
            v = ((s.get("data") or {}).get("closes") or {}).get(symbol)
            if v is not None:
                closes[str(s.get("as_of"))] = float(v)
    days = sorted(closes)

    def move(date: str, offset: int) -> str:
        if date not in closes:
            return ""
        i = days.index(date)
        j = i + offset
        if not 0 <= j < len(days):
            return ""
        a, b = (days[j], date) if offset < 0 else (date, days[j])
        return f"{(closes[b] - closes[a]) * 100:+.1f}"

    print(f"\n  {'date':10}  {'high yld':>8}  {'tail bp':>7}  {'b/c':>5}  {'indirect':>8}  {'verdict':8}  {'day bp':>6}  {'next bp':>7}")
    for a in table:
        d = str(a.get("date"))
        tail = a.get("tail_bps")
        print(f"  {d:10}  {str(a.get('high_yield')):>8}  {('n/a' if tail is None else f'{float(tail):+.1f}'):>7}  {str(a.get('btc')):>5}  "
              f"{str(a.get('indirect_pct')):>8}  {str(a.get('verdict') or ''):8}  {move(d, -1):>6}  {move(d, +1):>7}")
    if symbol:
        print(f"  day bp: the {tenor} close on the auction day minus the close before; next bp: the next close minus the auction day's.")

    tails = [float(a["tail_bps"]) for a in table if a.get("tail_bps") is not None]
    if tails:
        stopped = sum(1 for t in tails if t < 0)
        print(f"\n  {len(tails)} auctions with a measured tail; mean {sum(tails) / len(tails):+.2f} bp, {stopped} stopped through.")
    stops = ((auctions.data or {}).get("stop_history") or {}).get("rows") if isinstance(auctions.data, dict) else None
    if stops:
        ys = [float(y) for _, y in stops]
        print(f"  Stop yields on record for {tenor}: {len(stops)} auctions from {stops[-1][0]} to {stops[0][0]}, range {min(ys):.3f}% to {max(ys):.3f}%.")


if __name__ == "__main__":
    main()
