"""Alert bot: which print or auction just landed, and is it big enough to tell someone?

Event-driven polling, so it costs credits only around the moments that
matter: one calendar read at the start of each day, then one to three polls
around each scheduled release time (all releases due at the same minute are
checked in the same poll), and two auction polls at 11:32 and 13:02 New York
on weekdays. Roughly 1 call a day plus 1 to 3 per release time plus 2 per
weekday, against 2,880 a day for a once-a-minute loop. On Pro and Ultimate
the stream at wss://api.helious.io/v1/stream pushes the same events the
second they land.

On Free and keyless a print is held for 60 minutes (status "delayed"); the
bot then waits for the row's reveal_at and checks again. Swap print_alert for
a Slack or Telegram call. Alerts already sent are kept in alerts-seen.json
so a restart does not repeat them. Needs the tzdata package on Windows.

    python 04_alert_bot.py
"""

from __future__ import annotations

import datetime as dt
import json
import pathlib
import sys
import time
import zoneinfo

import httpx
from helious import HeliousError

from _common import client, explain, rows

SIGMA_THRESHOLD = 1.0
TAIL_BPS = 1.0
POLL_MARKS = (20, 60, 180)  # seconds after the scheduled minute to look for the prints
AUCTION_TIMES_NY = ((11, 32), (13, 2))  # bills close at 11:30, notes and bonds at 13:00
SEEN_FILE = pathlib.Path(__file__).with_name("alerts-seen.json")
SEEN_KEEP = 2000

try:
    NY = zoneinfo.ZoneInfo("America/New_York")
except zoneinfo.ZoneInfoNotFoundError:
    sys.exit("No time-zone database: run  pip install tzdata  (Windows has none built in).")

c = client()


def load_seen() -> list[str]:
    try:
        data = json.loads(SEEN_FILE.read_text())
        return [str(k) for k in data] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


seen: list[str] = load_seen()


def remember(key: str) -> None:
    if key in seen:
        return
    seen.append(key)
    del seen[:-SEEN_KEEP]  # insertion order, so the oldest go first
    SEEN_FILE.write_text(json.dumps(seen))


def print_alert(text: str, url: str) -> None:
    print(f"{dt.datetime.now(dt.timezone.utc):%H:%M:%S}Z ALERT  {text}\n       {url}")


def guarded(label: str, fn):
    """Run one call; print a refusal or a transient error and carry on. Stop only when the budget is gone."""
    try:
        return fn()
    except HeliousError as e:
        if e.code == "out_of_credits":
            explain(e, label)
            print("budget spent; stopping")
            sys.exit(2)
        try:
            explain(e, label)
        except HeliousError:  # a 5xx or an unknown code: log it and keep running
            print(f"{label}: {e.status} {e.code or ''} {e.message[:120]}".rstrip())
        return None
    except httpx.HTTPError as e:
        print(f"{label}: {type(e).__name__}: {e}")
        return None


def parse_when(value) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def todays_schedule() -> list[dict]:
    """Today's US economic releases still ahead, grouped by minute, each with the ids to look for.

    The calendar window is relative to now, so the read spans the next day and
    is then cut to today's New York date.
    """
    cal = guarded("calendar", lambda: c.calendar(days_back=0, days_ahead=1, country="US", limit=100, detail="full"))
    now = dt.datetime.now(dt.timezone.utc)
    today_ny = dt.datetime.now(NY).date()
    groups: dict[dt.datetime, list[dict]] = {}
    for e in rows(cal, "events"):
        if e.get("type") not in (None, "economic") or e.get("time_tentative"):
            continue
        when = parse_when(e.get("datetime_utc"))
        if when is None or when <= now or when.astimezone(NY).date() != today_ny:
            continue
        groups.setdefault(when, []).append(e)
    return [{"when": w, "events": evs} for w, evs in sorted(groups.items())]


def check_releases(expected: list[dict]) -> list[dict]:
    """One poll for a group of releases. Returns the rows still outstanding (not printed, not held)."""
    cal = guarded("release poll", lambda: c.calendar(days_back=1, days_ahead=0, country="US", limit=100, detail="full"))
    if cal is None:
        return expected
    by_id = {e.get("id"): e for e in rows(cal, "events") if e.get("id")}
    by_title = {(e.get("title"), e.get("datetime_utc")): e for e in rows(cal, "events")}
    outstanding = []
    for exp in expected:
        row = by_id.get(exp.get("id")) or by_title.get((exp.get("title"), exp.get("datetime_utc")))
        if row is None:
            outstanding.append(exp)
            continue
        if row.get("status") == "delayed" and row.get("reveal_at"):
            # Held for 60 minutes on this plan: come back at reveal_at.
            exp["retry_at"] = parse_when(row["reveal_at"])
            continue
        if row.get("actual") in (None, ""):
            outstanding.append(exp)
            continue
        key = f"release:{row.get('id') or row.get('title')}:{row.get('datetime_utc')}"
        if key in seen:
            continue
        remember(key)
        sigma = row.get("sigma")
        if sigma is not None and abs(float(sigma)) >= SIGMA_THRESHOLD:
            print_alert(f"{row.get('title')}: {row.get('actual')} vs {row.get('forecast')} forecast, {float(sigma):+.1f} sigma", cal.source.url)
        else:
            print(f"{row.get('title')} printed {row.get('actual')} (sigma {sigma}); below the threshold")
    return outstanding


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
            return t.astimezone(dt.timezone.utc)
    return None


def watch_group(group: dict) -> None:
    """Poll a release time at +20, +60 and +180 s; keep held rows for their reveal time."""
    outstanding = group["events"]
    elapsed = 0
    for mark in POLL_MARKS:
        time.sleep(max(0, mark - elapsed))
        elapsed = mark
        outstanding = check_releases(outstanding)
        if not outstanding:
            break
    held = [e for e in group["events"] if e.get("retry_at")]
    if held:
        retry_at = max(e["retry_at"] for e in held)
        pending_retries.append({"when": retry_at + dt.timedelta(seconds=20), "events": held})
        pending_retries.sort(key=lambda g: g["when"])


pending_retries: list[dict] = []


def main() -> None:
    print(f"Watching. Thresholds: {SIGMA_THRESHOLD} sigma, {TAIL_BPS} bp tail. Ctrl-C to stop.")
    while True:
        day = dt.datetime.now(NY).date()
        schedule = todays_schedule()
        print(f"{day}: {sum(len(g['events']) for g in schedule)} US release(s) at {len(schedule)} time(s) still ahead today")
        while dt.datetime.now(NY).date() == day:
            now = dt.datetime.now(dt.timezone.utc)
            candidates = []
            if schedule:
                candidates.append(("release", schedule[0]["when"]))
            if pending_retries:
                candidates.append(("retry", pending_retries[0]["when"]))
            auction_at = next_auction_poll(dt.datetime.now(NY))
            if auction_at:
                candidates.append(("auction", auction_at))
            if not candidates:
                time.sleep(600)
                continue
            kind, target = min(candidates, key=lambda x: x[1])
            time.sleep(max(0.0, (target - now).total_seconds()))
            if kind == "release":
                watch_group(schedule.pop(0))
            elif kind == "retry":
                group = pending_retries.pop(0)
                for e in group["events"]:
                    e.pop("retry_at", None)
                check_releases(group["events"])
            else:
                check_auctions()
                time.sleep(120)


if __name__ == "__main__":
    main()
