"""Alert bot: which print or auction just landed, and is it big enough to tell someone?

Event-driven polling: it spends credits only around the moments that matter.
Each weekday it reads the calendar once (1 credit) and plans the day:

- each US release time (High and Medium impact by default): it looks for the
  prints 20, 60 and 180 seconds after the minute, and once more at 10 minutes
  for anything still missing. All releases due at the same minute share a look.
- each Treasury auction close on the calendar: it looks for the results 3, 6
  and 15 minutes after the close.

Each look is 1 credit, and the bot stops looking at a moment as soon as
everything due then has landed, so on Pro most moments cost 1 credit. On the
December 2026 calendar that is about 60 credits a month when every result is
in on the first look and at most about 160; adding Low-impact releases roughly
doubles it. Weekends cost nothing. On Pro and Ultimate the stream at
wss://api.helious.io/v1/stream pushes the same events the second they land,
for no credits.

On a free key and with no key the newest prints and results are an hour
behind: a print shows as "delayed" with a reveal_at, and the bot comes back
then (so a release time costs at least 2 credits there), and the auction looks
move back by the key's delay, which the bot reads from /v1/me (free) at start.

It alerts on a print at least SIGMA_THRESHOLD standard deviations from the
forecast, and on an auction that tails or stops through by TAIL_BPS or more,
or that the Helious desk grades STRONG or WEAK (bills have no tail, so the
grade is what makes a bill worth a message). On a weekday start the bot reads
the auction results once (1 credit): every result already visible to the key is
old news and is never alerted, so a first start or a restart does not send it.
If that read fails it is retried after 1 minute, then 2, 4 and so on up to 30
(a failed call costs nothing). Until it succeeds the start day's results are
not alerted, and those visible when it does succeed count as old news. A
result that lands after its last look, or is graded later, is alerted at the
next auction look.
An alert is recorded in alerts-seen.json only after it is sent, so a failed
send is tried again at the next look.

Swap print_alert for a Slack or Telegram call. Ctrl-C stops it.
Needs the tzdata package on Windows (pip install -r requirements.txt).

    python 04_alert_bot.py
"""

from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import re
import sys
import time
import zoneinfo
from collections import Counter
from typing import Any, Callable

import httpx
from helious import HeliousError

from _common import client, explain, rows

SIGMA_THRESHOLD = 1.0
TAIL_BPS = 1.0
ALERT_VERDICTS = ("STRONG", "WEAK")
IMPACTS = ("High", "Medium")  # add "Low" for every release (about twice the credits)
RELEASE_MARKS = (20, 60, 180, 600)  # seconds after the release minute
AUCTION_MARKS = (180, 360, 900)  # seconds after the auction close
SITE = "https://helious.io"
SEEN_FILE = pathlib.Path(__file__).with_name("alerts-seen.json")
SEEN_KEEP = 2000
SECURITY_TYPES = ("Bill", "Note", "Bond", "FRN", "TIPS")
# Results are counted as bills or coupons: a calendar title can name a 2-year FRN
# "2-Year Note", and an unscheduled cash-management bill must not stand in for a bond.
# (It can stand in for a scheduled bill not in yet; that bill is then alerted at the next look.)

try:
    NY = zoneinfo.ZoneInfo("America/New_York")
except zoneinfo.ZoneInfoNotFoundError:
    sys.exit("No time-zone database: run  pip install tzdata  (Windows has none built in).")


def print_alert(text: str, url: str) -> None:
    """Send one alert. Swap this for a Slack or Telegram call; if it raises, the bot logs it and tries again at the next look."""
    print(f"{dt.datetime.now(dt.timezone.utc):%H:%M:%S}Z ALERT  {text}\n       {url}")


def parse_when(value: Any) -> dt.datetime | None:
    try:
        when = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=dt.timezone.utc)


def security_class(kind: Any) -> str | None:
    """'4-Week Bill Auction' or 'Bill' -> 'bill'; a note, bond, FRN or TIPS -> 'coupon'; None when unknown."""
    m = re.search(rf"\b({'|'.join(SECURITY_TYPES)})\b", str(kind or ""))
    if not m:
        return None
    return "bill" if m.group(1) == "Bill" else "coupon"


def ceil_minute(t: dt.datetime) -> dt.datetime:
    """Prints captured a second apart get reveal times a second apart; one look per minute serves them all."""
    floor = t.replace(second=0, microsecond=0)
    return floor if floor == t else floor + dt.timedelta(minutes=1)


class Moment:
    """One time worth looking at: a release minute or an auction close, and when to look next."""

    def __init__(self, kind: str, at: dt.datetime, events: list[dict], marks: tuple[int, ...]):
        self.kind, self.at, self.events, self.marks = kind, at, events, marks
        self.step = 0

    def due(self) -> dt.datetime:
        return self.at + dt.timedelta(seconds=self.marks[self.step])

    def final(self) -> bool:
        return self.step == len(self.marks) - 1

    def skip_to(self, now: dt.datetime) -> bool:
        """Move to the first look still ahead; a look whose time just passed is taken at once. False when every look has passed."""
        while self.step < len(self.marks) - 1 and self.at + dt.timedelta(seconds=self.marks[self.step + 1]) <= now:
            self.step += 1
        return self.due() + dt.timedelta(seconds=60) > now or self.step < len(self.marks) - 1


class AlertBot:
    def __init__(self, c, *, seen_file: pathlib.Path = SEEN_FILE, now: Callable[[], dt.datetime] | None = None, sleep: Callable[[float], None] = time.sleep):
        self.c = c
        self.seen_file = seen_file
        self.now = now or (lambda: dt.datetime.now(dt.timezone.utc))
        self.sleep = sleep
        self.seen: list[str] = self.load_seen()
        self.auctions_due: list[tuple[dt.datetime, str | None]] = []  # today's closes and their class (bill, coupon)
        self.started: dt.datetime | None = None
        self.snapshot_pending = False  # the start's read of results already out has not succeeded yet
        self.first_try: dict[dt.date, dt.datetime] = {}  # when each day's plan was first attempted
        self.ungraded: set[str] = set()  # results logged as landed but not graded yet
        self.retry_step = 60.0  # seconds between start-read retries; doubles to 30 minutes
        self.retry_left = 60.0  # seconds until the next retry, kept across waits
        self.unsaved = False
        self.delay = 0  # seconds the plan holds new prints and results back

    # -- alerts already sent -------------------------------------------------
    def load_seen(self) -> list[str]:
        try:
            data = json.loads(self.seen_file.read_text())
            return [str(k) for k in data] if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def remember(self, key: str) -> None:
        if key in self.seen:
            return
        self.seen.append(key)
        del self.seen[:-SEEN_KEEP]  # insertion order, so the oldest go first
        self.save()

    def save(self) -> bool:
        tmp = self.seen_file.with_name(self.seen_file.name + ".tmp")
        try:
            tmp.write_text(json.dumps(self.seen))
            os.replace(tmp, self.seen_file)  # a stop mid-write never leaves a half file
            self.unsaved = False
            return True
        except OSError as e:  # the file is locked (sync, antivirus, an editor): keep the key in memory, write next time
            print(f"could not save {self.seen_file.name} ({type(e).__name__}); kept in memory, will save with the next alert")
            self.unsaved = True
            return False

    def send(self, key: str, text: str, url: str) -> bool:
        """Send, then record. A failed send is logged and not recorded, so the next look tries again."""
        try:
            print_alert(text, url)
        except Exception as e:  # noqa: BLE001 - any sender failure must not stop the bot
            print(f"alert not sent ({type(e).__name__}: {e}); will try again at the next look")
            return False
        self.remember(key)
        return True

    # -- one call, never fatal -----------------------------------------------
    def guarded(self, label: str, fn: Callable[[], Any]) -> Any:
        """Run one call; print a refusal or a transient error and carry on. Stop when the budget is gone or the key is refused."""
        try:
            return fn()
        except HeliousError as e:
            if e.code == "out_of_credits" or e.status in (401, 403):
                try:
                    explain(e, label)
                except HeliousError:
                    print(f"{label}: {e.status} {e.code or ''} {e.message[:200]}".rstrip())
                print("budget spent; stopping" if e.code == "out_of_credits" else "the key was refused; stopping")
                raise SystemExit(2)
            try:
                explain(e, label)
            except HeliousError:  # a 5xx or an unknown code: log it and keep running
                print(f"{label}: {e.status} {e.code or ''} {e.message[:120]}".rstrip())
            return None
        except httpx.HTTPError as e:
            print(f"{label}: {type(e).__name__}: {e}")
            return None

    # -- the day's plan --------------------------------------------------------
    def plan_day(self, day: dt.date) -> list[Moment] | None:
        """Read the calendar once and turn today's releases and auction closes into moments to watch. None if the read failed."""
        self.auctions_due = []
        if day.weekday() >= 5:
            print(f"{day}: weekend, no US releases or auctions; next read on Monday")
            return []
        # Remember when this day's plan was first tried, so a read that keeps failing does not lose what it covered.
        first = self.started if self.started and day == self.started.astimezone(NY).date() else self.now()
        self.first_try.setdefault(day, first)
        # The window runs from a day back to a day ahead of now, so a start just
        # after a release or an auction close still sees it.
        cal = self.guarded("calendar", lambda: self.c.calendar(days_back=1, days_ahead=1, country="US", limit=100, detail="full"))
        if cal is None:
            return None
        releases: dict[dt.datetime, list[dict]] = {}
        auctions: dict[dt.datetime, list[dict]] = {}
        for e in rows(cal, "events"):
            when = parse_when(e.get("datetime_utc"))
            if when is None or when.astimezone(NY).date() != day or e.get("time_tentative"):
                continue
            if e.get("type") == "auction":
                auctions.setdefault(when, []).append(e)
            elif e.get("type") == "economic" and e.get("impact") in IMPACTS:
                releases.setdefault(when, []).append(e)
        self.auctions_due = sorted((w, security_class(e.get("title"))) for w, evs in auctions.items() for e in evs)
        now = self.now()
        auction_marks = tuple(m + self.delay for m in AUCTION_MARKS)
        moments = [Moment("release", w, evs, RELEASE_MARKS) for w, evs in releases.items()]
        moments += [Moment("auction", w, evs, auction_marks) for w, evs in auctions.items()]
        since = self.first_try[day]
        # Keep each moment with a look still ahead, and one whose looks ran out while the day's
        # calendar read was failing: it gets one look now.
        moments = [m for m in moments if m.skip_to(now) or m.due() >= since]
        n_rel = sum(len(m.events) for m in moments if m.kind == "release")
        n_auc = sum(len(m.events) for m in moments if m.kind == "auction")
        print(f"{day}: watching {n_rel} release(s) and {n_auc} auction(s) at {len(moments)} time(s) still ahead (impact: {', '.join(IMPACTS)})")
        return moments

    # -- releases ----------------------------------------------------------------
    def look_releases(self, m: Moment) -> list[Moment]:
        """One look for a release minute. Drops what is final; returns held prints to revisit, one moment per reveal time."""
        cal = self.guarded("release look", lambda: self.c.calendar(days_back=1, days_ahead=0, country="US", limit=100, detail="full"))
        if cal is None:
            return []
        by_id = {e.get("id"): e for e in rows(cal, "events") if e.get("id")}
        by_title = {(e.get("title"), e.get("datetime_utc")): e for e in rows(cal, "events")}
        outstanding: list[dict] = []
        held: dict[dt.datetime, list[dict]] = {}
        for exp in m.events:
            row = by_id.get(exp.get("id")) or by_title.get((exp.get("title"), exp.get("datetime_utc")))
            if row is None or (row.get("actual") in (None, "") and row.get("status") != "delayed"):
                outstanding.append(exp)
            elif row.get("status") == "delayed":
                reveal = parse_when(row.get("reveal_at"))
                if m.kind == "held" or reveal is None:
                    outstanding.append(exp)  # already waited for reveal_at once: keep looking on this moment's marks
                else:
                    held.setdefault(ceil_minute(reveal), []).append(exp)
            elif row.get("sigma") is None and row.get("forecast") not in (None, "") and not m.final():
                outstanding.append(exp)  # printed against a forecast but not scored yet: look again
            elif not self.report_release(row):
                outstanding.append(exp)  # the send failed: try again at the next look
        m.events = outstanding
        return [Moment("held", reveal, evs, (20, 120)) for reveal, evs in held.items()]

    def report_release(self, row: dict) -> bool:
        """True when the print is dealt with (alerted, logged or already seen)."""
        key = f"release:{row.get('id') or row.get('title')}:{row.get('datetime_utc')}"
        if key in self.seen:
            return True
        sigma = row.get("sigma")
        url = f"{SITE}/news/rel-{row['id']}" if row.get("id") else f"{SITE}/calendar"
        if sigma is not None and abs(float(sigma)) >= SIGMA_THRESHOLD:
            return self.send(key, f"{row.get('title')}: {row.get('actual')} vs {row.get('forecast')} forecast, {float(sigma):+.1f} sigma", url)
        print(f"{row.get('title')} printed {row.get('actual')} (sigma {sigma}); below the threshold")
        self.remember(key)
        return True

    # -- auctions ----------------------------------------------------------------
    def look_auctions(self, m: Moment) -> bool:
        """One look after an auction close. True once every result due by then, by security type, is in and graded."""
        auc = self.guarded("auction look", lambda: self.c.auctions(limit=10))
        if auc is None:
            return False
        today = m.at.astimezone(NY).date()
        start_day = self.started.astimezone(NY).date().isoformat() if self.started else None
        landed: Counter = Counter()
        all_sent = True
        for a in rows(auc, "auctions"):
            day = str(a.get("date"))
            if start_day is not None and day < start_day:
                self.remember(self.auction_key(a))  # from before the bot started: never alerted
                continue
            if self.snapshot_pending and day == start_day:
                continue  # cannot tell yet whether it was out at start: not alerted, not counted
            fresh = self.auction_key(a) not in self.seen and self.auction_key(a) not in self.ungraded
            if fresh and a.get("verdict") is None and not m.final() and day == today.isoformat():
                continue  # landed but not graded yet: look again
            if day == today.isoformat():
                landed[security_class(a.get("type"))] += 1
            all_sent = self.report_auction(a) and all_sent
        due = Counter(k for at, k in self.auctions_due if at <= m.at)
        short = sum(max(0, n - landed[k]) for k, n in due.items() if k is not None)
        typed_ok = short <= landed[None]  # a result with no recognised type can stand in for any
        return all_sent and typed_ok and sum(landed.values()) >= sum(due.values())

    def snapshot_at_start(self) -> None:
        """Remember every auction result already out when the bot starts: old news, never alerted. Weekdays only, 1 credit."""
        if self.started is None or self.started.astimezone(NY).weekday() >= 5:
            self.snapshot_pending = False  # the weekend has no results of its own; older days are cut by date
            return
        auc = self.guarded("auctions at start", lambda: self.c.auctions(limit=10))
        if auc is None:
            if self.snapshot_pending:
                self.retry_step = min(self.retry_step * 2, 1800.0)
            self.snapshot_pending = True  # retried by wait()
            return
        start_day = self.started.astimezone(NY).date().isoformat()
        for a in rows(auc, "auctions"):
            if str(a.get("date")) <= start_day:  # a later date cannot have been out at start (a retry the next day)
                self.remember(self.auction_key(a))
        self.snapshot_pending = False

    def wait(self, seconds: float) -> None:
        """Sleep; while the start read is still owed, retry it after 1, 2, 4 ... up to 30 minutes."""
        deadline = self.now() + dt.timedelta(seconds=seconds)  # a slow failing retry must not push the next look back
        while self.snapshot_pending:
            left = (deadline - self.now()).total_seconds()
            if left <= 0:
                return
            step = min(left, self.retry_left)
            self.sleep(step)
            self.retry_left -= step
            if self.retry_left <= 0:
                self.snapshot_at_start()
                self.retry_left = self.retry_step
        left = (deadline - self.now()).total_seconds()
        if left > 0:
            self.sleep(left)

    @staticmethod
    def auction_key(a: dict) -> str:
        return f"auction:{a.get('cusip') or (str(a.get('tenor')) + ' ' + str(a.get('type')))}:{a.get('date')}"

    def report_auction(self, a: dict) -> bool:
        """True when the result is dealt with (alerted, logged or already seen); False when the send failed."""
        key = self.auction_key(a)
        if key in self.seen:
            return True
        name = f"{a.get('tenor')} {a.get('type')}"
        url = SITE + a["hub_path"] if a.get("hub_path") else f"{SITE}/auctions"
        tail, verdict, btc = a.get("tail_bps"), a.get("verdict"), a.get("btc")
        avg = (a.get("vs_12m") or {}).get("btc_avg")
        cover = f"bid-to-cover {btc}" + (f" (12-auction average {avg})" if avg is not None else "")
        if tail is not None and abs(float(tail)) >= TAIL_BPS:
            kind = "tailed" if float(tail) > 0 else "stopped through"
            return self.send(key, f"{name} {kind} by {abs(float(tail)):.1f} bp, {cover}, desk verdict {verdict}", url)
        if verdict in ALERT_VERDICTS:
            return self.send(key, f"{name} graded {verdict} by the desk at {a.get('high_yield')}%, {cover}", url)
        if verdict is None:  # not graded yet: kept open, so a STRONG or WEAK grade later is still alerted
            if key not in self.ungraded:
                self.ungraded.add(key)
                print(f"{name} auction at {a.get('high_yield')}%: landed, not graded yet; tail {tail}")
            return True
        print(f"{name} auction at {a.get('high_yield')}%: {verdict}, tail {tail}; below the threshold")
        self.remember(key)
        return True

    # -- the loop ------------------------------------------------------------------
    def run(self) -> None:
        print(f"Watching. Thresholds: {SIGMA_THRESHOLD} sigma, {TAIL_BPS} bp tail, verdicts {', '.join(ALERT_VERDICTS)}. Ctrl-C to stop.")
        self.started = self.now()
        me = self.guarded("plan", lambda: self.c.me())  # free: says how far behind this key sees new prints
        if me is not None and isinstance(me.data, dict):
            self.delay = int(me.data.get("delay_sec") or 0)
            if self.delay:
                print(f"This key sees new prints and results {self.delay // 60} minutes late; auction looks move back to match.")
        self.snapshot_at_start()
        while True:
            day = self.now().astimezone(NY).date()
            queue = self.plan_day(day)
            if queue is None:  # the calendar read failed: try again in five minutes
                self.wait(300)
                continue
            while queue:
                queue.sort(key=Moment.due)
                m = queue[0]
                wait = (m.due() - self.now()).total_seconds()
                if wait > 0:
                    self.wait(wait)
                    continue
                queue.pop(0)
                if m.kind == "auction":
                    done = self.look_auctions(m)
                else:
                    queue += self.look_releases(m)
                    done = not m.events
                if done:
                    continue
                if not m.final():
                    m.step += 1
                    queue.append(m)
                elif m.kind == "auction" and self.snapshot_pending:
                    print(f"Auction results due at {m.at.astimezone(NY):%H:%M} New York not alerted: the start read of results has not "
                          "succeeded, and results visible when it does count as old news.")
                elif m.kind == "auction":
                    print(f"Auction results due at {m.at.astimezone(NY):%H:%M} New York not all in after {m.marks[-1] // 60} minutes; "
                          "they will be alerted at the next auction look when they land.")
                else:
                    print(f"Still open {m.marks[-1] // 60} minutes after {m.at.astimezone(NY):%H:%M} New York (no actual yet, or the alert could not be sent): "
                          f"{', '.join(str(e.get('title')) for e in m.events)}")
            # Nothing left today: sleep to just after midnight New York. (A calendar outage that runs past
            # midnight loses the rest of that day's moments; the next day is planned as normal.)
            tomorrow = dt.datetime.combine(day + dt.timedelta(days=1), dt.time(0, 1), tzinfo=NY)
            self.wait(max(1.0, (tomorrow - self.now()).total_seconds()))


def main() -> None:
    bot = AlertBot(client())
    try:
        bot.run()
    except KeyboardInterrupt:
        print(f"\nStopped. {len(bot.seen)} alert key(s) kept in {bot.seen_file.name}.")
    finally:  # Ctrl-C, out of credits or a refused key: keys a locked file could not take are saved now if they can be
        if bot.unsaved and not bot.save():
            print("The last save failed: a restart may repeat alerts.")


if __name__ == "__main__":
    main()
