"""Trading algorithm: what just printed, how big a surprise was it, and what is the market doing?

Ranks the last day's scored US releases by surprise in standard deviations,
reads the cross-asset board for what the market did since, and reads the
newest note or bond auction with its tail against the tenor's recent average.
Three calls, 3 credits a run (the full recipe adds the feed and the live
stream, about 6). The live stream at wss://api.helious.io/v1/stream is the
event-driven version of this; see 04_alert_bot.py for a polling one.

    python 02_trading_algorithm.py
"""

from __future__ import annotations

from _common import client, rows, run


def main() -> None:
    c = client()
    cal = run("The last day of US releases", lambda: c.calendar(days_back=1, days_ahead=0, country="US", limit=50))
    events = rows(cal, "events")
    printed = [e for e in events if e.get("actual") not in (None, "")]
    held = [e for e in events if e.get("status") == "delayed"]
    if cal is not None and not printed:
        msg = "\nNothing has printed in the window yet."
        if held:
            msg += f" {len(held)} print(s) are held for 60 minutes on this plan (status: delayed)."
        print(msg + " Widen days_back or wait for 08:30 New York.")

    # sigma is the surprise in standard deviations where Helious holds the
    # series' volatility; None where it does not. actual and forecast are the
    # printed strings ("-0.10%"), so they are shown, not computed with.
    scored = sorted((e for e in printed if e.get("sigma") is not None), key=lambda e: abs(float(e["sigma"])), reverse=True)
    if scored:
        print("\nBiggest surprises, in standard deviations:")
        for e in scored[:5]:
            print(f"  {str(e.get('datetime_utc', ''))[:16]}  {e.get('title')}: actual {e.get('actual')} vs forecast {e.get('forecast')}  sigma {float(e['sigma']):+.2f}")
    elif printed:
        print("\nNone of the prints carried a sigma (no forecast, or no volatility history yet).")

    # What the market is doing about it: the desk's read of the session and
    # the board it rests on. A Pro board: 60 minutes behind on Free, Squawk and Starter.
    ctx = run("What the market did (Pro)", lambda: c.market_context())
    if ctx is not None and isinstance(ctx.data, dict) and not ctx.data.get("locked"):
        driver = ctx.data.get("driver") or {}
        if driver.get("rests_on"):
            print(f"  on the board: {', '.join(driver['rests_on'])}")
        anchor = driver.get("anchor_release") or {}
        if anchor.get("url"):
            print(f"  anchored on: {anchor.get('title')}  {anchor['url']}")

    # The newest note or bond auction: bills have no when-issued tail, so they
    # say little about duration demand. tail_bps < 0 is a stop-through.
    auc = run("Recent auctions", lambda: c.auctions(limit=10))
    coupon = next((a for a in rows(auc, "auctions") if a.get("tail_bps") is not None), None)
    if coupon:
        avg = (coupon.get("vs_12m") or {}).get("tail_bps_avg")
        vs = f" against a {avg:+.2f}bp average" if avg is not None else ""
        print(f"\nNewest auction with a tail: {coupon.get('tenor')} {coupon.get('type')} on {coupon.get('date')}, "
              f"tail {float(coupon['tail_bps']):+.1f}bp{vs}, bid-to-cover {coupon.get('btc')}, desk verdict {coupon.get('verdict')}")
        if coupon.get("hub_path"):
            print(f"  https://helious.io{coupon['hub_path']}")


if __name__ == "__main__":
    main()
