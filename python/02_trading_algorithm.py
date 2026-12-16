"""Trading algorithm: what just printed, how big a surprise was it, and what is the market doing?

Reads the most recent scored US releases and ranks them by surprise in
standard deviations, then the latest auction. Two calls, 2 credits a run
(the full recipe adds the feed and the live stream, about 6). The live stream
at wss://api.helious.io/v1/stream is the event-driven version of this; see
04_alert_bot.py.

    python 02_trading_algorithm.py
"""

from __future__ import annotations

from _common import client, rows, run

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
scored = [e for e in printed if e.get("sigma") is not None]
scored.sort(key=lambda e: abs(float(e["sigma"])), reverse=True)
if scored:
    print("\nBiggest surprises, in standard deviations:")
    for e in scored[:5]:
        print(f"  {str(e.get('datetime_utc', ''))[:16]}  {e.get('title')}: actual {e.get('actual')} vs forecast {e.get('forecast')}  sigma {float(e['sigma']):+.2f}")
elif printed:
    print("\nNone of the prints carried a sigma (no forecast, or no volatility history yet).")

run("Latest auction", lambda: c.auctions(limit=1))
