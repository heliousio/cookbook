"""Alert bot: which print or auction just landed, and is it big enough to tell someone?

Event-driven polling, so it costs credits only around the moments that
matter: one calendar read at the start of each day, then a few polls around
each scheduled release, and auction polls at 11:30 and 13:00 New York on
weekdays. About 2 to 4 credits per release and per auction day, not 2,880
a day as a once-a-minute loop would cost. On Pro and Ultimate the stream at
wss://api.helious.io/v1/stream pushes the same events the second they land.

Swap print_alert for a Slack or Telegram call. Alerts already sent are kept
in alerts-seen.json so a restart does not repeat them.

    python 04_alert_bot.py
"""

from __future__ import annotations

import datetime as dt
import json
import pathlib
import time
import zoneinfo

import httpx
from helious import HeliousError

from _common import client, explain, rows

SIGMA_THRESHOLD = 1.0
TAIL_BPS = 1.0
POLLS_AFTER_RELEASE = (20, 60, 180)  # seconds after the scheduled minute to look for the print
AUCTION_TIMES_NY = ((11, 32), (13, 2))  # bills close at 11:30, notes and bonds at 13:00
SEEN_FILE = pathlib.Path(__file__).with_name("alerts-seen.json")
NY = zoneinfo.ZoneInfo("America/New_York")

c = client()
seen: set[str] = set(json.loads(SEEN_FILE.read_text())) if SEEN_FILE.exists() else set()


def remember(key: str) -> None:
    seen.add(key)
    SEEN_FILE.write_text(json.dumps(sorted(seen)[-2000:]))


def print_alert(text: str, url: str) -> None:
    print(f"{dt.datetime.now(dt.timezone.utc):%H:%M:%S}Z ALERT  {text}\n       {url}")


def guarded(label: str, fn):
    """Run one call; print a refusal or a network error and carry on."""
    try:
        return fn()
    except HeliousError as e:
        explain(e, label)
        if e.code == "out_of_credits":
            raise SystemExit("budget spent; stopping")
        return None
    except httpx.HTTPError as e:
        print(f"{label}: {type(e).__name__}: {e}")
        return None


def todays_schedule() -> list[dict]:
    """The US releases still ahead today, with ids (detail=full) so alerts are keyed properly."""
    cal = guarded("calendar", lambda: c.calendar(days_back=0, days_ahead=0, country="US", limit=100, detail="full"))
    now = dt.datetime.now(dt.timezone.utc)
    out = []
    for e in rows(cal, "events"):
        try:
            when = dt.datetime.fromisoformat(str(e["datetime_utc"]).replace("Z", "+00:00"))
        except (KeyError, ValueError):
            continue
        if when > now:
            out.append({"when": when, "event": e})
    return sorted(out, key=lambda x: x["when"])


def check_release(expected: dict) -> bool:
    """Look for the print of one scheduled release. Returns True once it has printed."""
    cal = guarded("release poll", lambda: c.calendar(days_back=0, days_ahead=0, country="US", limit=100, detail="full"))
    for e in rows(cal, "events"):
        same = e.get("id") == expected.get("id") if expected.get("id") else e.get("title") == expected.get("title")
        if not same or e.get("actual") in (None, ""):
            continue
        key = f"release:{e.get('id') or e.get('title')}:{e.get('datetime_utc')}"
        if key not in seen:
            remember(key)
            sigma = e.get("sigma")
            if sigma is not None and abs(float(sigma)) >= SIGMA_THRESHOLD:
                print_alert(f"{e.get('title')}: {e.get('actual')} vs {e.get('forecast')} forecast, {float(sigma):+.1f} sigma", cal.source.url)
            else:
                print(f"{e.get('title')} printed {e.get('actual')} (sigma {sigma}); below the threshold")
        return True
    return False


def check_auctions() -> None:
    auc = guarded("auction poll", lambda: c.auctions(limit=3))
    for a in rows(auc, "auctions"):
        key = f"auction:{a.get('cusip')}:{a.get('date')}"
        if key in seen:
            continue
        remember(key)
        tail = a.get("tail_bps")
        if tail is not None and abs(float(tail)) >= TAIL_BPS:
            kind = "tailed" if float(tail) > 0 else "stopped through"
            print_alert(f"{a.get('tenor')} {a.get('type')} {kind} by {abs(float(tail)):.1f} bp, bid-to-cover {a.get('btc')}", auc.source.url)


def next_auction_poll(now_ny: dt.datetime) -> dt.datetime | None:
    if now_ny.weekday() >= 5:
        return None
    for h, m in AUCTION_TIMES_NY:
        t = now_ny.replace(hour=h, minute=m, second=0, microsecond=0)
        if t > now_ny:
            return t
    return None


def main() -> None:
    print(f"Watching. Thresholds: {SIGMA_THRESHOLD} sigma, {TAIL_BPS} bp tail. Ctrl-C to stop.")
    while True:
        day = dt.datetime.now(NY).date()
        schedule = todays_schedule()
        print(f"{day}: {len(schedule)} US release(s) still ahead today")
        while dt.datetime.now(NY).date() == day:
            now = dt.datetime.now(dt.timezone.utc)
            due = schedule[0]["when"] if schedule else None
            auction_at = next_auction_poll(dt.datetime.now(NY))
            auction_utc = auction_at.astimezone(dt.timezone.utc) if auction_at else None
            waits = [t for t in (due, auction_utc) if t is not None]
            if not waits:
                time.sleep(600)
                continue
            target = min(waits)
            time.sleep(max(0.0, (target - now).total_seconds()))
            if due is not None and target == due:
                expected = schedule.pop(0)["event"]
                elapsed = 0
                for mark in POLLS_AFTER_RELEASE:  # seconds after the scheduled minute
                    time.sleep(mark - elapsed)
                    elapsed = mark
                    if check_release(expected):
                        break
            else:
                check_auctions()
                time.sleep(120)


if __name__ == "__main__":
    main()
