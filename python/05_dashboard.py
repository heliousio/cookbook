"""Dashboard: yields, the curve, the week's prints, the auctions and the regime on one screen.

Prints a one-page text dashboard: the numbers first, then the sentences.
Drop the same calls into Streamlit, a Grafana JSON source or a Slack daily
post. Five calls, 5 credits a run (the full recipe adds the Treasury curve,
volatility and the feed, about 7). The cross-asset context and the rates
board are Pro boards: Free, Squawk and Starter keys get them 60 minutes
behind, and with no key they answer a plan note instead of numbers.

    python 05_dashboard.py
"""

from __future__ import annotations

from _common import client, rows, run


def fmt(v, spec: str) -> str:
    return "" if v is None else format(float(v), spec)


def main() -> None:
    c = client()
    print("HELIOUS DASHBOARD")
    ctx = run("Context (Pro)", lambda: c.market_context())
    rates = run("Rates and regime (Pro)", lambda: c.rates())
    run("Fed odds", lambda: c.rate_odds())
    cal = run("This week's releases", lambda: c.calendar(days_back=2, days_ahead=5, country="US", limit=40))
    auctions = run("Recent auctions", lambda: c.auctions(limit=5))

    # Cross-asset board: data.cross_asset.{equities,fx,volatility,commodities}[] with name, last, change_pct.
    if ctx is not None and isinstance(ctx.data, dict) and not ctx.data.get("locked"):
        board = ctx.data.get("cross_asset") or {}
        print("\n  Markets")
        for group in ("equities", "volatility", "fx", "commodities"):
            for q in (board.get(group) or [])[:3]:
                stale = "  (last close)" if q.get("stale") else ""
                print(f"    {str(q.get('name')):24} {fmt(q.get('last'), ',.2f'):>12}  {fmt(q.get('change_pct'), '+.2f')}%{stale}")

    # Rates board: data.tenors.{2Y,10Y,...} with yield_pct and change_bps; data.curve.theme.
    if rates is not None and isinstance(rates.data, dict) and not rates.data.get("locked"):
        tenors = rates.data.get("tenors") or {}
        print("\n  Treasuries  " + "  ".join(f"{k} {fmt(v.get('yield_pct'), '.3f')}% ({fmt(v.get('change_bps'), '+.1f')})" for k, v in tenors.items() if isinstance(v, dict)))
        curve = rates.data.get("curve") or {}
        if curve.get("trend_note"):
            print(f"  Curve       {curve.get('theme')}; {curve['trend_note']}")

    # The week's High-impact prints with their surprise.
    big = [e for e in rows(cal, "events") if e.get("impact") == "High" and e.get("type") == "economic"]
    if big:
        print("\n  High-impact US releases this week")
        for e in big:
            sigma = f"{float(e['sigma']):+.2f} sigma" if e.get("sigma") is not None else e.get("status", "")
            print(f"    {str(e.get('datetime_utc', ''))[:16]}  {str(e.get('title')):36} {str(e.get('actual') or '-'):>8} vs {str(e.get('forecast') or '-'):>8}  {sigma}")

    # Auction rows: date, tenor, type, high_yield, tail_bps (None for bills and
    # official-record rows), btc (bid-to-cover), vs_12m (the tenor's previous 12), verdict.
    # Documented at https://helious.io/developers/treasury-auction-api/
    table = rows(auctions, "auctions")
    if table:
        print(f"\n  {'date':10}  {'security':16}  {'high yld':>8}  {'tail bp':>7}  {'b/c':>5}  {'b/c avg':>7}  {'indirect':>8}  verdict")
        for a in table:
            tail = a.get("tail_bps")
            security = f"{a.get('tenor', '')} {a.get('type', '')}".strip()
            avg = (a.get("vs_12m") or {}).get("btc_avg")
            ind = a.get("indirect_pct")
            print(f"  {str(a.get('date', '')):10}  {security:16}  {str(a.get('high_yield', '')):>8}  {('n/a' if tail is None else f'{float(tail):+.1f}'):>7}  "
                  f"{fmt(a.get('btc'), '.2f'):>5}  {fmt(avg, '.2f'):>7}  {('' if ind is None else f'{float(ind):.1f}%'):>8}  {a.get('verdict') or ''}")


if __name__ == "__main__":
    main()
