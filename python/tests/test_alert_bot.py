"""04_alert_bot.py, run through whole simulated days on a fake clock and a fake client.

Each test is a defect found in the 2026-12-16 review, or a behaviour the
README promises: one alert per event, the right link, no old news at start,
survives network errors, a clean Ctrl-C, and the credits a day costs.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import io
import json
import pathlib
import tempfile
import unittest

import httpx
from helious import HeliousError

from fakes import Clock, FakeClient, envelope, load

bot = load("04_alert_bot.py", "alert_bot")
NY = bot.NY
DAY = dt.date(2026, 12, 17)  # a Thursday


def ny(h: int, m: int, s: int = 0, day: dt.date = DAY) -> dt.datetime:
    return dt.datetime(day.year, day.month, day.day, h, m, s, tzinfo=NY).astimezone(dt.timezone.utc)


def release(id_: str, at: dt.datetime, *, sigma=None, lands_after=10, impact="High", title=None, delayed_until=None, reveal_claim=None, sigma_after=None, reveal_jitter=0.0):
    """delayed_until: when a held print really shows; reveal_claim: what its reveal_at says (defaults to the same);
    sigma_after: seconds after the minute when sigma is filled in (before that the printed row has sigma null)."""
    return {"id": id_, "title": title or f"Release {id_}", "at": at, "sigma": sigma, "lands_after": lands_after, "impact": impact,
            "delayed_until": delayed_until, "reveal_claim": (reveal_claim or delayed_until) and (reveal_claim or delayed_until) + dt.timedelta(seconds=reveal_jitter),
            "sigma_after": sigma_after}


def auction(cusip: str, date: str, *, tenor="30-Year", type_="Bond", tail=None, verdict="IN LINE", hub="/auctions/30-year-bond", lands_at=None):
    return {"cusip": cusip, "date": date, "tenor": tenor, "type": type_, "tail_bps": tail, "verdict": verdict, "btc": 2.5, "high_yield": 4.9,
            "hub_path": hub, "vs_12m": {"btc_avg": 2.4}, "lands_at": lands_at}


class World:
    """A day of releases and auctions that land at set times on the fake clock."""

    def __init__(self, clock: Clock, releases=(), auction_closes=(), auctions=(), cal_error=None, delay_sec=0):
        self.clock, self.releases, self.auction_closes, self.auctions = clock, list(releases), list(auction_closes), list(auctions)
        self.delay_sec = delay_sec
        self.cal_errors = list(cal_error or [])

    def calendar(self, **kw):
        if self.cal_errors:
            return self.cal_errors.pop(0)
        # The real window runs from days_back before now to days_ahead after it.
        lo = self.clock.t - dt.timedelta(days=kw.get("days_back") or 0)
        hi = self.clock.t + dt.timedelta(days=kw.get("days_ahead") or 0)
        events = []
        for r in self.releases:
            row = {"id": r["id"], "title": r["title"], "datetime_utc": r["at"].isoformat(), "type": "economic", "impact": r["impact"], "forecast": "1.0", "status": "due"}
            landed = r["lands_after"] is not None and self.clock.t >= r["at"] + dt.timedelta(seconds=r["lands_after"])
            if r["delayed_until"] and landed and self.clock.t < r["delayed_until"]:
                row.update(status="delayed", reveal_at=r["reveal_claim"].isoformat())
            elif landed:
                scored = r["sigma_after"] is None or self.clock.t >= r["at"] + dt.timedelta(seconds=r["sigma_after"])
                row.update(status="printed", actual="2.0", sigma=r["sigma"] if scored else None)
            events.append(row)
        for i, close in enumerate(self.auction_closes):
            at, kind, tenor = (close + (None,))[:3] if isinstance(close, tuple) else (close, "Bond", None)
            events.append({"id": f"auc-{i}", "title": f"{tenor or 'Some'} {kind} Auction", "datetime_utc": at.isoformat(), "type": "auction", "impact": "Medium", "status": "due"})
        events = [e for e in events if lo <= dt.datetime.fromisoformat(e["datetime_utc"]) <= hi]
        return envelope({"events": events}, url="https://helious.io/calendar")

    def auctions_answer(self, **kw):
        landed = [{k: v for k, v in a.items() if k != "lands_at"} for a in self.auctions if a["lands_at"] is None or self.clock.t >= a["lands_at"]]
        landed.sort(key=lambda a: a["date"], reverse=True)
        return envelope({"auctions": landed[: kw.get("limit", 10)]}, url="https://helious.io/auctions/17-week-bill")

    def client(self) -> FakeClient:
        return FakeClient(calendar=self.calendar, auctions=self.auctions_answer, me=envelope({"delay_sec": self.delay_sec}))


def paid(c: FakeClient) -> list:
    """The calls that cost credits: /v1/me is free."""
    return [call for call in c.calls if call[0] != "me"]


class AlertBotTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.seen = pathlib.Path(self.tmp.name) / "alerts-seen.json"

    def tearDown(self):
        self.tmp.cleanup()

    def run_day(self, world: World, clock: Clock):
        c = world.client()
        b = bot.AlertBot(c, seen_file=self.seen, now=clock.now, sleep=clock.sleep)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(KeyboardInterrupt):
            b.run()
        return c, out.getvalue()

    def test_alerts_once_with_the_right_links_and_one_credit_a_moment(self):
        clock = Clock(ny(7, 0), ny(23, 0))
        world = World(clock,
                      releases=[release("ev-1", ny(8, 30), sigma=-2.4), release("ev-2", ny(8, 30), sigma=0.3)],
                      auction_closes=[ny(13, 0)],
                      auctions=[auction("X1", "2026-12-17", tail=1.1, lands_at=ny(13, 2)),
                                auction("B1", "2026-12-17", tenor="17-Week", type_="Bill", hub="/auctions/17-week-bill", verdict="IN LINE", lands_at=ny(11, 31))])
        c, out = self.run_day(world, clock)
        self.assertEqual(out.count("ALERT"), 2, out)
        self.assertIn("https://helious.io/news/rel-ev-1", out)
        self.assertIn("30-Year Bond tailed by 1.1 bp", out)
        self.assertIn("https://helious.io/auctions/30-year-bond", out)  # the row's own page, not the newest auction's
        self.assertIn("Release ev-2 printed 2.0 (sigma 0.3); below the threshold", out)
        # 1 day read + 1 look at 08:30 (both printed by +20 s) + 1 look at 13:03 (the 13:00 result landed at 13:02),
        # and 1 read of the results already out at start
        self.assertEqual(c.count("calendar"), 2)
        self.assertEqual(c.count("auctions"), 2)
        keys = json.loads(self.seen.read_text())
        self.assertIn("auction:X1:2026-12-17", keys)
        self.assertFalse(self.seen.with_name(self.seen.name + ".tmp").exists())

    def test_restart_sends_nothing_twice(self):
        def world(clock):
            return World(clock, releases=[release("ev-1", ny(8, 30), sigma=-2.4)], auction_closes=[ny(13, 0)],
                         auctions=[auction("X1", "2026-12-17", tail=1.1, lands_at=ny(13, 1))])
        clock = Clock(ny(7, 0), ny(14, 0))
        _, first = self.run_day(world(clock), clock)
        self.assertEqual(first.count("ALERT"), 2)
        clock = Clock(ny(8, 29), ny(14, 0))  # restart before the release: the same moments again
        _, second = self.run_day(world(clock), clock)
        self.assertEqual(second.count("ALERT"), 0, second)

    def test_old_auctions_are_never_alerted(self):
        # The 2026-12-16 run alerted a 30-year from 2026-12-10 on start-up. Only today's results may alert.
        clock = Clock(ny(11, 0), ny(14, 0))
        world = World(clock, auction_closes=[(ny(11, 30), "Bill")],
                      auctions=[auction("OLD", "2026-12-10", tail=1.1), auction("B1", "2026-12-17", tenor="4-Week", type_="Bill", hub="/auctions/4-week-bill", lands_at=ny(11, 31))])
        c, out = self.run_day(world, clock)
        self.assertNotIn("30-Year", out)
        self.assertNotIn("not all in", out)
        self.assertEqual(c.count("auctions"), 2)  # the read at start, one look
        self.assertIn("auction:OLD:2026-12-10", json.loads(self.seen.read_text()))

    def test_an_older_result_that_appears_after_the_start_is_not_alerted(self):
        # A result dated before the start day that shows up only later (a late capture or a backfill) is still old news.
        clock = Clock(ny(12, 0), ny(14, 0))
        world = World(clock, auction_closes=[(ny(13, 0), "Bond")],
                      auctions=[auction("LATE", "2026-12-16", tenor="10-Year", type_="Note", tail=2.5, lands_at=ny(12, 30)),
                                auction("N1", "2026-12-17", tail=0.2, lands_at=ny(13, 1))])
        _, out = self.run_day(world, clock)
        self.assertNotIn("10-Year Note", out)

    def test_a_bill_graded_strong_or_weak_alerts_without_a_tail(self):
        clock = Clock(ny(11, 0), ny(12, 0))
        world = World(clock, auction_closes=[(ny(11, 30), "Bill")],
                      auctions=[auction("B1", "2026-12-17", tenor="17-Week", type_="Bill", hub="/auctions/17-week-bill", verdict="STRONG", lands_at=ny(11, 31))])
        _, out = self.run_day(world, clock)
        self.assertNotIn("not all in", out)
        self.assertIn("17-Week Bill graded STRONG", out)
        self.assertIn("https://helious.io/auctions/17-week-bill", out)

    def test_survives_a_connection_error_and_a_server_error(self):
        clock = Clock(ny(8, 0), ny(9, 0))
        world = World(clock, releases=[release("ev-1", ny(8, 30), sigma=3.0)])
        calls = {"n": 0}
        real = world.calendar

        def flaky(**kw):
            calls["n"] += 1
            if calls["n"] == 2:
                raise httpx.ConnectError("refused")
            if calls["n"] == 3:
                raise HeliousError(500, "server error", code="internal")
            return real(**kw)

        c = FakeClient(calendar=flaky, auctions=world.auctions_answer, me=envelope({"delay_sec": 0}))
        b = bot.AlertBot(c, seen_file=self.seen, now=clock.now, sleep=clock.sleep)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(KeyboardInterrupt):
            b.run()
        text = out.getvalue()
        self.assertIn("release look: ConnectError", text)
        self.assertIn("release look: 500", text)
        self.assertEqual(text.count("ALERT"), 1, text)

    def test_a_failed_day_read_is_retried(self):
        clock = Clock(ny(7, 0), ny(9, 0))
        world = World(clock, releases=[release("ev-1", ny(8, 30), sigma=3.0)], cal_error=[httpx.ConnectError("refused")])
        c, out = self.run_day(world, clock)
        self.assertIn("calendar: ConnectError", out)
        self.assertIn(300, clock.slept)
        self.assertEqual(out.count("ALERT"), 1, out)

    def test_a_print_that_never_lands_is_reported_not_dropped(self):
        clock = Clock(ny(8, 0), ny(9, 0))
        world = World(clock, releases=[release("ev-1", ny(8, 30), lands_after=None, title="Late Release")])
        c, out = self.run_day(world, clock)
        self.assertIn("Still open 10 minutes after 08:30 New York (no actual yet, or the alert could not be sent): Late Release", out)
        self.assertEqual(c.count("calendar"), 1 + len(bot.RELEASE_MARKS))

    def test_a_print_landing_after_three_minutes_is_still_alerted(self):
        clock = Clock(ny(8, 0), ny(9, 0))
        world = World(clock, releases=[release("ev-1", ny(8, 30), sigma=-1.5, lands_after=300)])
        _, out = self.run_day(world, clock)
        self.assertEqual(out.count("ALERT"), 1, out)

    def test_held_prints_share_one_look_at_reveal_time(self):
        # Three prints at 08:30, all held to 09:30 (Free): day read, the 08:30 look, one look at 09:30:20. Not one look each.
        clock = Clock(ny(8, 0), ny(10, 0))
        world = World(clock, releases=[release(f"ev-{i}", ny(8, 30), sigma=2.0, delayed_until=ny(9, 30)) for i in range(3)])
        c, out = self.run_day(world, clock)
        self.assertEqual(out.count("ALERT"), 3, out)
        self.assertEqual(c.count("calendar"), 3, c.calls)

    def test_a_held_print_that_stays_held_does_not_spin(self):
        clock = Clock(ny(8, 0), ny(12, 0))
        # reveal_at says 09:30 but the row is still held when the bot comes back: two more looks, then a message.
        world = World(clock, releases=[release("ev-1", ny(8, 30), sigma=2.0, delayed_until=ny(23, 0), reveal_claim=ny(9, 30))])
        c, out = self.run_day(world, clock)
        self.assertEqual(c.count("calendar"), 4, c.calls)  # day read, the 08:30 look, two looks after reveal_at
        self.assertIn("Still open 2 minutes after 09:30", out)

    def test_start_just_after_a_close_still_watches_it(self):
        clock = Clock(ny(13, 1), ny(14, 0))
        world = World(clock, auction_closes=[ny(13, 0)], auctions=[auction("X1", "2026-12-17", tail=-1.5, lands_at=ny(13, 2))])
        c, out = self.run_day(world, clock)
        self.assertIn("stopped through by 1.5 bp", out)

    def test_auction_results_missing_after_fifteen_minutes_are_reported(self):
        clock = Clock(ny(12, 50), ny(14, 0))
        world = World(clock, auction_closes=[ny(13, 0)], auctions=[])
        c, out = self.run_day(world, clock)
        self.assertIn("not all in after 15 minutes", out)
        self.assertEqual(c.count("auctions"), 1 + len(bot.AUCTION_MARKS))  # the read at start, then each look

    def test_low_impact_rows_are_not_watched_by_default(self):
        clock = Clock(ny(7, 0), ny(12, 0))
        world = World(clock, releases=[release("ev-1", ny(10, 30), sigma=3.0, impact="Low")])
        c, out = self.run_day(world, clock)
        self.assertEqual(c.count("calendar"), 1)
        self.assertNotIn("ALERT", out)

    def test_weekend_costs_nothing(self):
        sat = dt.date(2026, 12, 19)
        clock = Clock(ny(9, 0, day=sat), ny(23, 0, day=dt.date(2026, 12, 20)))
        c, out = self.run_day(World(clock), clock)
        self.assertEqual(paid(c), [])
        self.assertIn("weekend", out)

    def test_a_typical_day_costs_one_credit_a_moment(self):
        clock = Clock(ny(0, 2), ny(23, 50))
        world = World(clock,
                      releases=[release("a", ny(8, 30), sigma=0.1), release("b", ny(8, 30), sigma=0.2), release("c", ny(10, 0), sigma=0.0), release("d", ny(14, 0), sigma=0.0)],
                      auction_closes=[(ny(11, 30), "Bill"), (ny(11, 30), "Bill"), (ny(13, 0), "Bond")],
                      auctions=[auction("B1", "2026-12-17", tenor="4-Week", type_="Bill", lands_at=ny(11, 31)),
                                auction("B2", "2026-12-17", tenor="8-Week", type_="Bill", lands_at=ny(11, 31)),
                                auction("N1", "2026-12-17", tenor="30-Year", tail=0.2, lands_at=ny(13, 2))])
        c, _ = self.run_day(world, clock)
        # 1 day read + 3 release minutes + 2 auction closes + 1 read of results at start = 7 credits
        self.assertEqual(len(paid(c)), 7, c.calls)

    def test_out_of_credits_stops_the_bot(self):
        clock = Clock(ny(7, 0), ny(9, 0))
        c = FakeClient(calendar=HeliousError(402, "no credits left", code="out_of_credits"), auctions=envelope({"auctions": []}), me=envelope({}))
        b = bot.AlertBot(c, seen_file=self.seen, now=clock.now, sleep=clock.sleep)
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as stop:
            b.run()
        self.assertEqual(stop.exception.code, 2)

    def test_held_prints_captured_seconds_apart_still_share_one_look(self):
        # The server stamps reveal_at as capture time + 1 hour, to the microsecond: rows of one release minute differ by a second or so.
        clock = Clock(ny(8, 0), ny(10, 0))
        world = World(clock, releases=[release(f"ev-{i}", ny(8, 30), sigma=2.0, delayed_until=ny(9, 30, 5), reveal_jitter=0.4 * i + 0.25) for i in range(4)])
        c, out = self.run_day(world, clock)
        self.assertEqual(out.count("ALERT"), 4, out)
        self.assertEqual(c.count("calendar"), 3, c.calls)

    def test_a_failed_auction_send_is_retried_at_the_next_look(self):
        clock = Clock(ny(12, 50), ny(14, 0))
        world = World(clock, auction_closes=[ny(13, 0)], auctions=[auction("X1", "2026-12-17", tail=2.0, lands_at=ny(13, 1))])
        sends = {"n": 0}
        real = bot.print_alert

        def flaky_send(text, url):
            sends["n"] += 1
            if sends["n"] == 1:
                raise ConnectionError("chat service down")
            real(text, url)

        bot.print_alert = flaky_send
        try:
            c, out = self.run_day(world, clock)
        finally:
            bot.print_alert = real
        self.assertEqual(out.count("ALERT"), 1, out)
        self.assertEqual(c.count("auctions"), 3)  # the read at start, 13:03 (send failed), 13:06 (sent)

    def test_a_start_after_the_last_look_does_not_send_that_days_result_tomorrow(self):
        day2 = dt.date(2026, 12, 18)
        clock = Clock(ny(15, 0), ny(12, 0, day=day2))  # starts at 15:00, two hours after the 13:00 close
        world = World(clock, auction_closes=[ny(13, 0)],
                      auctions=[auction("X1", "2026-12-17", tail=2.0, lands_at=ny(13, 1)),
                                auction("B2", "2026-12-18", tenor="4-Week", type_="Bill", verdict="STRONG", lands_at=ny(11, 31, day=day2))])
        real_calendar = world.calendar

        def calendar(**kw):
            if clock.t.astimezone(NY).date() == day2:
                world.auction_closes = [(ny(11, 30, day=day2), "Bill")]
            return real_calendar(**kw)

        c = FakeClient(calendar=calendar, auctions=world.auctions_answer, me=envelope({"delay_sec": 0}))
        b = bot.AlertBot(c, seen_file=self.seen, now=clock.now, sleep=clock.sleep)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(KeyboardInterrupt):
            b.run()
        text = out.getvalue()
        self.assertNotIn("30-Year Bond tailed", text)
        self.assertIn("4-Week Bill graded STRONG", text)  # the next day's own result still alerts

    def test_a_locked_seen_file_does_not_stop_the_bot(self):
        clock = Clock(ny(8, 0), ny(11, 0))
        world = World(clock, releases=[release("ev-1", ny(8, 30), sigma=2.0), release("ev-2", ny(10, 0), sigma=2.0)])
        real_replace = bot.os.replace
        calls = {"n": 0}

        def locked_once(a, b):
            calls["n"] += 1
            if calls["n"] == 1:
                raise PermissionError(13, "The process cannot access the file")
            return real_replace(a, b)

        bot.os.replace = locked_once
        try:
            _, out = self.run_day(world, clock)
        finally:
            bot.os.replace = real_replace
        self.assertIn("could not save alerts-seen.json (PermissionError)", out)
        self.assertEqual(out.count("ALERT"), 2, out)
        self.assertEqual(len(json.loads(self.seen.read_text())), 2)  # the next save wrote both keys

    def test_an_frn_listed_as_a_note_still_counts(self):
        clock = Clock(ny(11, 0), ny(12, 0))
        world = World(clock, auction_closes=[(ny(11, 30), "Note")],
                      auctions=[auction("F1", "2026-12-17", tenor="2-Year", type_="FRN", verdict="WEAK", lands_at=ny(11, 31))])
        c, out = self.run_day(world, clock)
        self.assertIn("2-Year FRN graded WEAK", out)
        self.assertEqual(c.count("auctions"), 2)
        self.assertNotIn("not all in", out)

    def test_a_start_between_the_bill_and_bond_closes_costs_one_look_at_13_00(self):
        clock = Clock(ny(12, 0), ny(14, 0))
        world = World(clock, auction_closes=[(ny(11, 30), "Bill"), (ny(11, 30), "Bill"), (ny(13, 0), "Bond")],
                      auctions=[auction("B1", "2026-12-17", tenor="4-Week", type_="Bill", verdict="STRONG", lands_at=ny(11, 31)),
                                auction("B2", "2026-12-17", tenor="8-Week", type_="Bill", lands_at=ny(11, 31)),
                                auction("N1", "2026-12-17", tenor="30-Year", tail=1.2, lands_at=ny(13, 1))])
        c, out = self.run_day(world, clock)
        self.assertNotIn("4-Week Bill", out)  # settled at 11:45, before the start: old news
        self.assertIn("30-Year Bond tailed by 1.2 bp", out)
        self.assertNotIn("not all in", out)
        self.assertEqual(c.count("auctions"), 2)  # the read at start, one look at 13:03

    def test_an_early_coupon_settled_before_start_is_not_alerted_when_a_later_coupon_closes(self):
        clock = Clock(ny(12, 0), ny(14, 0))
        world = World(clock, auction_closes=[(ny(11, 30), "FRN", "2-Year"), (ny(13, 0), "Note", "5-Year")],
                      auctions=[auction("F1", "2026-12-17", tenor="2-Year", type_="FRN", verdict="WEAK", lands_at=ny(11, 31)),
                                auction("N5", "2026-12-17", tenor="5-Year", type_="Note", tail=1.5, lands_at=ny(13, 1))])
        _, out = self.run_day(world, clock)
        self.assertNotIn("2-Year FRN", out)
        self.assertIn("5-Year Note tailed by 1.5 bp", out)

    def test_a_result_already_out_at_start_is_old_news_even_if_minutes_old(self):
        clock = Clock(ny(13, 2), ny(14, 0))
        world = World(clock, auction_closes=[(ny(11, 30), "FRN", "1-Year 10-Month"), (ny(13, 0), "Note", "5-Year")],
                      auctions=[auction("F1", "2026-12-17", tenor="2-Year", type_="FRN", verdict="WEAK", lands_at=ny(11, 31)),
                                auction("N5", "2026-12-17", tenor="5-Year", type_="Note", tail=1.5, lands_at=ny(13, 1))])
        _, out = self.run_day(world, clock)
        self.assertNotIn("2-Year FRN", out)
        self.assertNotIn("5-Year Note", out)  # landed 13:01, out when the bot started at 13:02

    def test_the_note_still_alerts_when_the_frn_result_is_missing(self):
        clock = Clock(ny(12, 30), ny(14, 0))
        world = World(clock, auction_closes=[(ny(11, 30), "FRN", "2-Year"), (ny(13, 0), "Note", "5-Year")],
                      auctions=[auction("N5", "2026-12-17", tenor="5-Year", type_="Note", tail=1.5, lands_at=ny(13, 1))])
        _, out = self.run_day(world, clock)
        self.assertIn("5-Year Note tailed by 1.5 bp", out)

    def test_a_late_plan_does_not_silence_a_result_that_landed_after_the_start(self):
        # Start 12:58; the calendar fails four times, so the day is planned at 13:18. The 13:00 note landed at 13:01, after the start.
        clock = Clock(ny(12, 58), ny(14, 0))
        world = World(clock, auction_closes=[(ny(13, 0), "Note", "5-Year")],
                      auctions=[auction("N5", "2026-12-17", tenor="5-Year", type_="Note", tail=1.5, lands_at=ny(13, 1))],
                      cal_error=[httpx.ConnectError("down")] * 4)
        _, out = self.run_day(world, clock)
        self.assertIn("5-Year Note tailed by 1.5 bp", out)

    def test_an_unscheduled_bill_from_before_the_start_is_not_alerted_tomorrow(self):
        day2 = dt.date(2026, 12, 18)
        clock = Clock(ny(15, 0), ny(12, 0, day=day2))
        world = World(clock, auctions=[auction("C1", "2026-12-17", tenor="9-Day", type_="Bill", verdict="STRONG", lands_at=ny(11, 31)),
                                       auction("B2", "2026-12-18", tenor="4-Week", type_="Bill", lands_at=ny(11, 31, day=day2))])
        real_calendar = world.calendar

        def calendar(**kw):
            if clock.t.astimezone(NY).date() == day2:
                world.auction_closes = [(ny(11, 30, day=day2), "Bill")]
            return real_calendar(**kw)

        c = FakeClient(calendar=calendar, auctions=world.auctions_answer, me=envelope({"delay_sec": 0}))
        b = bot.AlertBot(c, seen_file=self.seen, now=clock.now, sleep=clock.sleep)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(KeyboardInterrupt):
            b.run()
        self.assertNotIn("9-Day Bill", out.getvalue())

    def test_ctrl_c_saves_keys_a_locked_file_refused_earlier(self):
        clock = Clock(ny(8, 0), ny(12, 0))
        world = World(clock, releases=[release("ev-1", ny(8, 30), sigma=2.0)], auction_closes=[ny(13, 0)])
        real_bot, real_client, real_replace = bot.AlertBot, bot.client, bot.os.replace
        calls = {"n": 0}

        def locked_once(a, b):
            calls["n"] += 1
            if calls["n"] == 1:
                raise PermissionError(13, "locked")
            return real_replace(a, b)

        bot.AlertBot = lambda c: real_bot(c, seen_file=self.seen, now=clock.now, sleep=clock.sleep)
        bot.client = world.client
        bot.os.replace = locked_once
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                bot.main()
        finally:
            bot.AlertBot, bot.client, bot.os.replace = real_bot, real_client, real_replace
        self.assertEqual(json.loads(self.seen.read_text()), ["release:ev-1:" + ny(8, 30).isoformat()])
        self.assertFalse(self.seen.with_name(self.seen.name + ".tmp").exists())
        self.assertNotIn("The last save failed", out.getvalue())

    def test_out_of_credits_still_saves_keys_a_locked_file_refused_earlier(self):
        clock = Clock(ny(8, 0), ny(12, 0))
        world = World(clock, releases=[release("ev-1", ny(8, 30), sigma=2.0), release("ev-2", ny(10, 0), sigma=2.0)])
        real_calendar = world.calendar
        n = {"cal": 0}

        def calendar(**kw):
            n["cal"] += 1
            if n["cal"] == 3:
                raise HeliousError(402, "no credits left", code="out_of_credits")
            return real_calendar(**kw)

        real_bot, real_client, real_replace = bot.AlertBot, bot.client, bot.os.replace
        calls = {"n": 0}

        def locked_once(a, b):
            calls["n"] += 1
            if calls["n"] == 1:
                raise PermissionError(13, "locked")
            return real_replace(a, b)

        bot.AlertBot = lambda c: real_bot(c, seen_file=self.seen, now=clock.now, sleep=clock.sleep)
        bot.client = lambda: FakeClient(calendar=calendar, auctions=world.auctions_answer, me=envelope({}))
        bot.os.replace = locked_once
        try:
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
                bot.main()
        finally:
            bot.AlertBot, bot.client, bot.os.replace = real_bot, real_client, real_replace
        self.assertEqual(len(json.loads(self.seen.read_text())), 1)

    def test_ctrl_c_retries_a_failed_save_and_warns(self):
        clock = Clock(ny(8, 0), ny(12, 0))
        world = World(clock, releases=[release("ev-1", ny(8, 30), sigma=2.0)], auction_closes=[ny(13, 0)])
        real_bot, real_client, real_replace = bot.AlertBot, bot.client, bot.os.replace

        def locked(a, b):
            raise PermissionError(13, "locked")

        bot.AlertBot = lambda c: real_bot(c, seen_file=self.seen, now=clock.now, sleep=clock.sleep)
        bot.client = world.client
        bot.os.replace = locked
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                bot.main()
        finally:
            bot.AlertBot, bot.client, bot.os.replace = real_bot, real_client, real_replace
        self.assertIn("The last save failed: a restart may repeat alerts.", out.getvalue())

    def test_a_result_with_no_type_counts_and_alerts(self):
        clock = Clock(ny(12, 0), ny(14, 0))
        world = World(clock, auction_closes=[(ny(13, 0), "Bond")], auctions=[auction("X1", "2026-12-17", type_=None, tail=1.4, lands_at=ny(13, 1))])
        c, out = self.run_day(world, clock)
        self.assertIn("30-Year None tailed by 1.4 bp", out)
        self.assertNotIn("not all in", out)
        self.assertEqual(c.count("auctions"), 2)  # the read at start, one look

    def test_a_late_result_landing_after_the_start_is_alerted(self):
        # Start 13:16, after the 13:00 close's last look (13:15); the result lands at 13:20. It was not out at start, so it alerts.
        day2 = dt.date(2026, 12, 18)
        clock = Clock(ny(13, 16), ny(12, 0, day=day2))
        world = World(clock, auction_closes=[ny(13, 0)], auctions=[auction("X1", "2026-12-17", tail=1.4, lands_at=ny(13, 20))])
        real_calendar = world.calendar

        def calendar(**kw):
            if clock.t.astimezone(NY).date() == day2:
                world.auction_closes = [(ny(11, 30, day=day2), "Bill")]
            return real_calendar(**kw)

        c = FakeClient(calendar=calendar, auctions=world.auctions_answer, me=envelope({"delay_sec": 0}))
        b = bot.AlertBot(c, seen_file=self.seen, now=clock.now, sleep=clock.sleep)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(KeyboardInterrupt):
            b.run()
        self.assertIn("30-Year Bond tailed by 1.4 bp", out.getvalue())

    def test_a_failed_read_at_start_is_retried_within_a_minute(self):
        clock = Clock(ny(12, 0), ny(14, 0))
        world = World(clock, auction_closes=[(ny(11, 30), "Bill"), (ny(13, 0), "Bond")],
                      auctions=[auction("B1", "2026-12-17", tenor="4-Week", type_="Bill", verdict="STRONG", lands_at=ny(11, 31)),
                                auction("N1", "2026-12-17", tail=1.2, lands_at=ny(13, 4))])
        answers = [httpx.ConnectError("down")]
        times = []

        def auctions(**kw):
            times.append(clock.t)
            return answers.pop(0) if answers else world.auctions_answer(**kw)

        c = FakeClient(calendar=world.calendar, auctions=auctions, me=envelope({"delay_sec": 0}))
        b = bot.AlertBot(c, seen_file=self.seen, now=clock.now, sleep=clock.sleep)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(KeyboardInterrupt):
            b.run()
        text = out.getvalue()
        self.assertIn("auctions at start: ConnectError", text)
        self.assertEqual(times[1], ny(12, 1))  # retried one minute later
        self.assertNotIn("4-Week Bill", text)  # the retry at 12:01 marks it old
        self.assertIn("30-Year Bond tailed by 1.2 bp", text)

    def test_a_weekend_start_reads_nothing(self):
        sat = dt.date(2026, 12, 19)
        clock = Clock(ny(12, 0, day=sat), ny(23, 0, day=sat))
        c, _ = self.run_day(World(clock), clock)
        self.assertEqual(paid(c), [])

    def test_a_start_read_failing_twice_still_alerts_nothing_old_and_the_later_bond(self):
        clock = Clock(ny(12, 0), ny(14, 0))
        world = World(clock, auction_closes=[(ny(11, 30), "Bill"), (ny(13, 0), "Bond")],
                      auctions=[auction("B1", "2026-12-17", tenor="4-Week", type_="Bill", verdict="STRONG", lands_at=ny(11, 31)),
                                auction("N1", "2026-12-17", tail=1.2, lands_at=ny(13, 1))])
        answers = [httpx.ConnectError("down"), httpx.ConnectError("down")]

        def auctions(**kw):
            return answers.pop(0) if answers else world.auctions_answer(**kw)

        c = FakeClient(calendar=world.calendar, auctions=auctions, me=envelope({"delay_sec": 0}))
        b = bot.AlertBot(c, seen_file=self.seen, now=clock.now, sleep=clock.sleep)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(KeyboardInterrupt):
            b.run()
        text = out.getvalue()
        self.assertEqual(text.count("auctions at start: ConnectError"), 2)
        self.assertNotIn("4-Week Bill", text)
        self.assertIn("30-Year Bond tailed by 1.2 bp", text)

    def test_a_start_read_that_succeeds_only_next_day_does_not_silence_that_days_results(self):
        day2 = dt.date(2026, 12, 18)
        clock = Clock(ny(15, 0), ny(12, 0, day=day2))
        world = World(clock, auctions=[auction("OLD", "2026-12-17", tenor="17-Week", type_="Bill", verdict="STRONG", lands_at=ny(11, 31)),
                                       auction("B2", "2026-12-18", tenor="4-Week", type_="Bill", verdict="WEAK", lands_at=ny(11, 30, 30, day=day2))])
        real_calendar = world.calendar

        def calendar(**kw):
            if clock.t.astimezone(NY).date() == day2:
                world.auction_closes = [(ny(11, 30, day=day2), "Bill")]
            return real_calendar(**kw)

        def auctions(**kw):  # down until 11:31 the next day; the retry then (every 30 minutes by now) sees the 11:30 result
            if clock.t < ny(11, 31, day=day2):
                return httpx.ConnectError("down")
            return world.auctions_answer(**kw)

        c = FakeClient(calendar=calendar, auctions=auctions, me=envelope({"delay_sec": 0}))
        c.MAX_CALLS = 5000  # a once-a-minute retry through the night
        b = bot.AlertBot(c, seen_file=self.seen, now=clock.now, sleep=clock.sleep)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(KeyboardInterrupt):
            b.run()
        text = out.getvalue()
        self.assertNotIn("17-Week Bill", text)  # out at start: old news
        self.assertIn("4-Week Bill graded WEAK", text)  # dated after the start day: fresh

    def test_while_the_start_read_is_owed_the_days_results_are_not_alerted(self):
        # Every start-read retry fails, but the 13:03 look's own read gets through: the 11:30 bill
        # (out before the start) must not be alerted while the bot cannot tell it was.
        clock = Clock(ny(12, 0), ny(13, 20))
        world = World(clock, auction_closes=[(ny(11, 30), "Bill"), (ny(13, 0), "Bond")],
                      auctions=[auction("B1", "2026-12-17", tenor="4-Week", type_="Bill", verdict="STRONG", lands_at=ny(11, 31))])
        look_times = {ny(13, 3), ny(13, 6), ny(13, 15)}
        answered = []

        def auctions(**kw):  # only the 13:00 close's looks get through; every start-read retry fails
            if clock.t in look_times:
                answered.append(clock.t)
                return world.auctions_answer(**kw)
            return httpx.ConnectError("down")

        c = FakeClient(calendar=world.calendar, auctions=auctions, me=envelope({"delay_sec": 0}))
        b = bot.AlertBot(c, seen_file=self.seen, now=clock.now, sleep=clock.sleep)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(KeyboardInterrupt):
            b.run()
        self.assertEqual(answered, sorted(look_times))  # the three looks did read the results
        self.assertNotIn("4-Week Bill", out.getvalue())
        self.assertIn("not alerted: the start read of results has not succeeded", out.getvalue())

    def test_a_saturday_start_runs_into_monday(self):
        sat, mon = dt.date(2026, 12, 19), dt.date(2026, 12, 21)
        clock = Clock(ny(10, 0, day=sat), ny(12, 0, day=mon))
        world = World(clock, auctions=[auction("FRI", "2026-12-18", tenor="4-Week", type_="Bill", verdict="STRONG"),
                                       auction("MON", "2026-12-21", tenor="13-Week", type_="Bill", verdict="STRONG", lands_at=ny(11, 31, day=mon))])
        real_calendar = world.calendar

        def calendar(**kw):
            if clock.t.astimezone(NY).date() == mon:
                world.auction_closes = [(ny(11, 30, day=mon), "Bill")]
            return real_calendar(**kw)

        c = FakeClient(calendar=calendar, auctions=world.auctions_answer, me=envelope({"delay_sec": 0}))
        b = bot.AlertBot(c, seen_file=self.seen, now=clock.now, sleep=clock.sleep)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(KeyboardInterrupt):
            b.run()
        text = out.getvalue()
        self.assertNotIn("4-Week Bill", text)
        self.assertIn("13-Week Bill graded STRONG", text)
        self.assertEqual(paid(c), [("calendar", c.calls[1][1]), ("auctions", {"limit": 10})])  # Monday: day read, one look

    def test_a_calendar_outage_on_a_later_day_still_watches_its_releases(self):
        day2 = dt.date(2026, 12, 18)
        clock = Clock(ny(20, 0), ny(10, 0, day=day2))
        world = World(clock, releases=[release("ev-2", ny(8, 30, day=day2), sigma=3.0)])
        real_calendar = world.calendar

        def calendar(**kw):  # day 2: down from 00:01 to 08:45
            if ny(0, 0, day=day2) <= clock.t < ny(8, 45, day=day2):
                return httpx.ConnectError("down")
            return real_calendar(**kw)

        c = FakeClient(calendar=calendar, auctions=world.auctions_answer, me=envelope({"delay_sec": 0}))
        b = bot.AlertBot(c, seen_file=self.seen, now=clock.now, sleep=clock.sleep)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(KeyboardInterrupt):
            b.run()
        self.assertIn("Release ev-2: 2.0 vs 1.0 forecast, +3.0 sigma", out.getvalue())

    def test_a_grade_arriving_after_the_last_look_is_alerted_at_the_next_look(self):
        clock = Clock(ny(11, 0), ny(14, 0))
        world = World(clock, auction_closes=[(ny(11, 30), "Bill"), (ny(13, 0), "Bond")],
                      auctions=[auction("B1", "2026-12-17", tenor="4-Week", type_="Bill", verdict=None, lands_at=ny(11, 31)),
                                auction("N1", "2026-12-17", tail=0.2, lands_at=ny(13, 1))])
        real = world.auctions_answer

        def auctions(**kw):  # the bill's grade arrives at 12:30, after its last look at 11:45
            if clock.t >= ny(12, 30):
                world.auctions[0]["verdict"] = "STRONG"
            return real(**kw)

        c = FakeClient(calendar=world.calendar, auctions=auctions, me=envelope({"delay_sec": 0}))
        b = bot.AlertBot(c, seen_file=self.seen, now=clock.now, sleep=clock.sleep)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(KeyboardInterrupt):
            b.run()
        text = out.getvalue()
        self.assertEqual(text.count("landed, not graded yet"), 1)  # logged once, not at every look
        self.assertIn("4-Week Bill graded STRONG", text)

    def test_an_ungraded_result_does_not_make_later_moments_look_three_times(self):
        clock = Clock(ny(11, 0), ny(14, 0))
        world = World(clock, auction_closes=[(ny(11, 30), "Bill"), (ny(13, 0), "Bond")],
                      auctions=[auction("B1", "2026-12-17", tenor="4-Week", type_="Bill", verdict=None, lands_at=ny(11, 31)),
                                auction("N1", "2026-12-17", tail=0.2, lands_at=ny(13, 1))])
        c, out = self.run_day(world, clock)
        # the read at start, three looks for 11:30 (the bill never gets a grade), one look for 13:00
        self.assertEqual(c.count("auctions"), 5, c.calls)
        self.assertEqual(out.count("landed, not graded yet"), 1)
        self.assertNotIn("13:00 New York not all in", out)

    def test_the_start_read_retry_backs_off(self):
        clock = Clock(ny(12, 0), ny(13, 0))
        world = World(clock)
        c = FakeClient(calendar=world.calendar, auctions=httpx.ConnectError("down"), me=envelope({"delay_sec": 0}))
        b = bot.AlertBot(c, seen_file=self.seen, now=clock.now, sleep=clock.sleep)
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(KeyboardInterrupt):
            b.run()
        # 12:00, then +1, +2, +4, +8, +16, +30 minutes would pass 13:00: 6 calls in the hour, not 61
        self.assertEqual(c.count("auctions"), 6)

    def test_the_start_read_retry_is_capped_at_thirty_minutes(self):
        clock = Clock(ny(12, 0), ny(15, 0))
        c = FakeClient(calendar=World(clock).calendar, auctions=httpx.ConnectError("down"), me=envelope({"delay_sec": 0}))
        times = []
        real = c.answers["auctions"]
        c.answers["auctions"] = lambda **kw: (times.append(clock.t), real)[1]
        b = bot.AlertBot(c, seen_file=self.seen, now=clock.now, sleep=clock.sleep)
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(KeyboardInterrupt):
            b.run()
        expected = [ny(12, 0), ny(12, 1), ny(12, 3), ny(12, 7), ny(12, 15), ny(12, 31), ny(13, 1), ny(13, 31), ny(14, 1), ny(14, 31)]
        self.assertEqual(times, expected)

    def test_retries_keep_their_schedule_while_the_calendar_is_down_too(self):
        # Auctions down until 12:20, the calendar until 14:00: the start read succeeds at 12:31, and the 13:00 bond,
        # out after the start, is still alerted once the day is planned.
        clock = Clock(ny(12, 0), ny(15, 0))
        world = World(clock, auction_closes=[(ny(13, 0), "Bond")], auctions=[auction("N1", "2026-12-17", tail=1.2, lands_at=ny(13, 1))])

        def calendar(**kw):
            return httpx.ConnectError("down") if clock.t < ny(14, 0) else world.calendar(**kw)

        succeeded = []

        def auctions(**kw):
            if clock.t < ny(12, 20):
                return httpx.ConnectError("down")
            succeeded.append(clock.t)
            return world.auctions_answer(**kw)

        c = FakeClient(calendar=calendar, auctions=auctions, me=envelope({"delay_sec": 0}))
        b = bot.AlertBot(c, seen_file=self.seen, now=clock.now, sleep=clock.sleep)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(KeyboardInterrupt):
            b.run()
        self.assertEqual(succeeded[0], ny(12, 31))  # 12:00, 12:01, 12:03, 12:07, 12:15 failed; 12:31 got through
        self.assertIn("30-Year Bond tailed by 1.2 bp", out.getvalue())

    def test_a_slow_failing_retry_does_not_delay_the_next_look(self):
        # The client can take about 91 s to give up on a read. A retry due at 08:29:00 that fails slowly must not push
        # the 08:30:20 release look back by those 91 s on top.
        clock = Clock(ny(8, 28), ny(9, 0))
        world = World(clock, releases=[release("ev-1", ny(8, 30), sigma=2.0)])

        calls = {"n": 0}

        def slow_failure(**kw):  # the start read fails at once; the retry at 08:29:00 takes 91 s to fail
            calls["n"] += 1
            if calls["n"] > 1:
                clock.t += dt.timedelta(seconds=91)
            return httpx.ConnectError("timed out")

        looks = []

        def calendar(**kw):
            looks.append(clock.t)
            return world.calendar(**kw)

        c = FakeClient(calendar=calendar, auctions=slow_failure, me=envelope({"delay_sec": 0}))
        b = bot.AlertBot(c, seen_file=self.seen, now=clock.now, sleep=clock.sleep)
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(KeyboardInterrupt):
            b.run()
        self.assertEqual(looks[0], ny(8, 28))  # the day read
        self.assertEqual(looks[1], ny(8, 30, 31))  # due 08:30:20; late only by the retry's own overrun, not 91 s more

    def test_ctrl_c_mid_day_prints_a_line_not_a_traceback_and_keeps_the_file(self):
        # The real loop, stopped by Ctrl-C (the fake sleep raises it) while it waits for the 13:00 close.
        clock = Clock(ny(8, 0), ny(12, 0))
        world = World(clock, releases=[release("ev-1", ny(8, 30), sigma=2.0)], auction_closes=[ny(13, 0)])
        real_bot, real_client = bot.AlertBot, bot.client
        bot.AlertBot = lambda c: real_bot(c, seen_file=self.seen, now=clock.now, sleep=clock.sleep)
        bot.client = world.client
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                bot.main()  # must return normally
        finally:
            bot.AlertBot, bot.client = real_bot, real_client
        self.assertIn("Stopped. 1 alert key(s) kept", out.getvalue())
        self.assertEqual(json.loads(self.seen.read_text()), ["release:ev-1:" + ny(8, 30).isoformat()])

    def test_a_result_after_the_last_look_is_alerted_by_the_same_bot_next_day(self):
        day2 = dt.date(2026, 12, 18)
        clock = Clock(ny(12, 0), ny(12, 0, day=day2))
        world = World(clock, auction_closes=[ny(13, 0)],
                      auctions=[auction("X1", "2026-12-17", tail=2.0, lands_at=ny(13, 20)),
                                auction("B2", "2026-12-18", tenor="4-Week", type_="Bill", lands_at=ny(11, 31, day=day2))])
        real_calendar = world.calendar

        def calendar(**kw):  # tomorrow brings a bill close at 11:30
            if clock.t.astimezone(NY).date() == day2:
                world.auction_closes = [(ny(11, 30, day=day2), "Bill")]
            return real_calendar(**kw)

        c = FakeClient(calendar=calendar, auctions=world.auctions_answer, me=envelope({"delay_sec": 0}))
        b = bot.AlertBot(c, seen_file=self.seen, now=clock.now, sleep=clock.sleep)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(KeyboardInterrupt):
            b.run()
        text = out.getvalue()
        self.assertIn("they will be alerted at the next auction look", text)
        self.assertEqual(text.count("30-Year Bond tailed by 2.0 bp"), 1, text)
        self.assertGreater(text.index("30-Year Bond tailed"), text.index("2026-12-18: watching"))

    def test_a_failed_send_is_retried_and_the_bot_keeps_running(self):
        clock = Clock(ny(8, 0), ny(9, 0))
        world = World(clock, releases=[release("ev-1", ny(8, 30), sigma=3.0)])
        sends = {"n": 0}
        real = bot.print_alert

        def flaky_send(text, url):
            sends["n"] += 1
            if sends["n"] == 1:
                raise ConnectionError("chat service down")
            real(text, url)

        bot.print_alert = flaky_send
        try:
            _, out = self.run_day(world, clock)
        finally:
            bot.print_alert = real
        self.assertIn("alert not sent (ConnectionError", out)
        self.assertEqual(out.count("ALERT"), 1, out)
        self.assertEqual(sends["n"], 2)

    def test_a_print_seen_before_its_sigma_waits_for_it(self):
        clock = Clock(ny(8, 0), ny(9, 0))
        world = World(clock, releases=[release("ev-1", ny(8, 30), sigma=3.0, sigma_after=90)])
        _, out = self.run_day(world, clock)
        self.assertIn("+3.0 sigma", out)
        self.assertNotIn("below the threshold", out)

    def test_a_free_key_moves_the_auction_looks_back_by_its_delay(self):
        clock = Clock(ny(12, 0), ny(15, 0))
        world = World(clock, auction_closes=[ny(13, 0)], auctions=[auction("X1", "2026-12-17", tail=1.5, lands_at=ny(14, 1))], delay_sec=3600)
        c, out = self.run_day(world, clock)
        self.assertIn("60 minutes late", out)
        self.assertIn("tailed by 1.5 bp", out)
        self.assertEqual(c.count("auctions"), 2)  # the read at start (the 13:00 result not visible yet), the look at 14:03

    def test_a_refused_key_stops_instead_of_retrying_forever(self):
        clock = Clock(ny(7, 0), ny(9, 0))
        c = FakeClient(calendar=HeliousError(401, "invalid key", code="invalid_key"), auctions=envelope({"auctions": []}), me=envelope({}))
        b = bot.AlertBot(c, seen_file=self.seen, now=clock.now, sleep=clock.sleep)
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            b.run()
        self.assertEqual(c.count("calendar"), 1)

    def test_rows_without_a_cusip_do_not_share_a_key(self):
        clock = Clock(ny(11, 0), ny(12, 0))
        world = World(clock, auction_closes=[(ny(11, 30), "Bill"), (ny(11, 30), "Bill")],
                      auctions=[auction(None, "2026-12-17", tenor="4-Week", type_="Bill", verdict="STRONG", lands_at=ny(11, 31)),
                                auction(None, "2026-12-17", tenor="8-Week", type_="Bill", verdict="WEAK", lands_at=ny(11, 31))])
        _, out = self.run_day(world, clock)
        self.assertEqual(out.count("ALERT"), 2, out)

    def test_an_unscheduled_bill_does_not_end_the_wait_for_the_bond(self):
        # A cash-management bill is on /v1/auctions but not on the calendar; it must not count as the 13:00 bond.
        clock = Clock(ny(11, 0), ny(14, 0))
        world = World(clock, auction_closes=[(ny(11, 30), "Bill"), (ny(11, 30), "Bill"), (ny(13, 0), "Bond")],
                      auctions=[auction("B1", "2026-12-17", tenor="4-Week", type_="Bill", lands_at=ny(11, 31)),
                                auction("B2", "2026-12-17", tenor="8-Week", type_="Bill", lands_at=ny(11, 31)),
                                auction("C1", "2026-12-17", tenor="9-Day", type_="Bill", lands_at=ny(11, 31)),
                                auction("N1", "2026-12-17", tenor="30-Year", type_="Bond", tail=1.2, lands_at=ny(13, 4))])
        c, out = self.run_day(world, clock)
        self.assertIn("30-Year Bond tailed by 1.2 bp", out)
        self.assertEqual(c.count("auctions"), 4)  # the read at start, 11:33, then 13:03 (bond not in) and 13:06


if __name__ == "__main__":
    unittest.main()
