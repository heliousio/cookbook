"""Alert bot: which print, auction or headline just landed, and is it big enough to tell someone?

The polling version. Every POLL_SECONDS it reads the calendar and the latest
auction and prints an alert line for anything new with a surprise over
SIGMA_THRESHOLD or an auction tail beyond TAIL_BPS. Swap print_alert for a
Slack or Telegram call. On Pro and Ultimate the stream at
wss://api.helious.io/v1/stream pushes the same events the second they land.
About 3 credits a pass.

    python 04_alert_bot.py
"""

from __future__ import annotations

import time

from helious import HeliousError

from _common import client, explain

POLL_SECONDS = 60
SIGMA_THRESHOLD = 1.0
TAIL_BPS = 1.0

c = client()
seen: set[str] = set()


def print_alert(text: str, url: str) -> None:
    print(f"ALERT  {text}\n       {url}")


def check_once() -> None:
    cal = c.calendar(days_back=1, days_ahead=0, country="US", limit=50)
    events = cal.data.get("events", []) if isinstance(cal.data, dict) else []
    for e in events:
        key = str(e.get("id") or e.get("title"))
        sigma = e.get("sigma")
        if key in seen or e.get("actual") in (None, "") or sigma is None:
            continue
        seen.add(key)
        if abs(float(sigma)) >= SIGMA_THRESHOLD:
            print_alert(f"{e.get('title')}: {e.get('actual')} vs {e.get('forecast')} forecast, {float(sigma):+.1f} sigma", cal.source.url)

    auc = c.auctions(limit=1)
    auctions = auc.data.get("auctions", []) if isinstance(auc.data, dict) else []
    for a in auctions:
        key = f"auction:{a.get('cusip')}:{a.get('date')}"
        if key in seen:
            continue
        seen.add(key)
        tail = a.get("tail_bps")
        if tail is not None and abs(float(tail)) >= TAIL_BPS:
            kind = "tailed" if float(tail) > 0 else "stopped through"
            print_alert(f"{a.get('tenor')} {a.get('type')} {kind} by {abs(float(tail)):.1f} bp, bid-to-cover {a.get('bid_to_cover')}", auc.source.url)


if __name__ == "__main__":
    print(f"Watching. Thresholds: {SIGMA_THRESHOLD} sigma, {TAIL_BPS} bp tail. Ctrl-C to stop.")
    while True:
        try:
            check_once()
        except HeliousError as e:
            explain(e, "poll")
            if e.code == "out_of_credits":
                break
            if e.retry_after:
                time.sleep(e.retry_after)
        time.sleep(POLL_SECONDS)
