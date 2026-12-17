"""Live check: every payload field the scripts read is still in the real API's answer.

The offline tests prove the scripts handle a payload; this proves the payload
still has that shape. Run it with a key before a release of the cookbook, and
whenever the API changes. 11 credits a run (the series list is free); --ask adds one Ask Helious
question (10 credits). Exit code 1 when a field is missing.

    python tests/live_check.py [--ask]
"""

from __future__ import annotations

import os
import sys
from typing import Any

import httpx

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from helious import Helious  # noqa: E402

problems: list[str] = []
checked = 0


def need(label: str, obj: Any, *paths: str) -> None:
    """Each path ("a.b.c") must resolve in obj; a list resolves through its first element."""
    global checked
    for path in paths:
        checked += 1
        cur = obj
        for part in path.split("."):
            if isinstance(cur, list):
                cur = cur[0] if cur else None
            if not isinstance(cur, dict) or part not in cur:
                problems.append(f"{label}: missing {path}")
                break
            cur = cur[part]


def page_ok(url: str) -> bool:
    r = httpx.get(url, follow_redirects=True, timeout=20, headers={"User-Agent": "helious-cookbook-live-check"})
    return r.status_code == 200


def main() -> int:
    if not os.environ.get("HELIOUS_API_KEY"):
        print("Set HELIOUS_API_KEY: this check needs a key (Pro reads every board live).")
        return 2
    c = Helious()

    cal = c.calendar(days_back=1, days_ahead=7, country="US", limit=200, detail="full").data
    events = cal.get("events") or []
    need("calendar", cal, "events.id", "events.datetime_utc", "events.type", "events.impact", "events.status", "events.title")
    printed = [e for e in events if e.get("type") == "economic" and e.get("actual") not in (None, "")]
    if printed:
        need("calendar printed row", printed[0], "actual", "id")
        for field in ("forecast", "sigma"):  # rows with no consensus carry neither; some row must
            if not any(field in e for e in printed):
                problems.append(f"calendar: no printed row carries {field}")
        link = f"https://helious.io/news/rel-{printed[0]['id']}"
        if not page_ok(link):
            problems.append(f"release page link does not resolve: {link}")
    else:
        print("note: no US print in the last day, the printed-row fields were not checked")
    if not any(e.get("type") == "auction" for e in events):
        print("note: no auction row in the next 7 days of the calendar")

    auc = c.auctions(limit=10).data
    need("auctions", auc, "auctions.cusip", "auctions.date", "auctions.tenor", "auctions.type", "auctions.tail_bps",
         "auctions.btc", "auctions.verdict", "auctions.hub_path", "auctions.high_yield", "auctions.indirect_pct")
    rows = auc.get("auctions") or []
    if not any((a.get("vs_12m") or {}).get("btc_avg") is not None for a in rows):  # withheld under 3 priors, so any row
        problems.append("auctions: no row carries vs_12m.btc_avg")
    if rows and rows[0].get("hub_path") and not page_ok("https://helious.io" + rows[0]["hub_path"]):
        problems.append(f"auction hub_path does not resolve: {rows[0]['hub_path']}")
    coupon = next((a for a in rows if a.get("tail_bps") is not None), None)
    if coupon is None:
        print("note: no auction with a tail in the newest 10, vs_12m.tail_bps_avg was not checked")
    elif not any((a.get("vs_12m") or {}).get("tail_bps_avg") is not None for a in rows):
        problems.append("auctions: no row carries vs_12m.tail_bps_avg")

    ten = c.auctions(tenor="10y", limit=3).data
    need("auctions 10y", ten, "stop_history.rows")

    need("inflation", c.inflation().data, "measures.key", "measures.name", "measures.month", "measures.yoy", "measures.a3", "measures.a6")
    jobs = c.jobs().data
    pay = next((m for m in jobs.get("measures") or [] if m.get("key") == "payrolls"), None)
    if pay is None:
        problems.append("jobs: no measure with key payrolls")
    else:
        need("jobs payrolls", pay, "month", "m1", "m3", "m6")

    need("rate-odds", c.rate_odds().data, "starting_point.effective_rate_pct", "meetings.meeting_date", "meetings.rate_after_pct",
         "meetings.outcomes.outcome", "meetings.outcomes.bps", "meetings.outcomes.probability_pct")
    need("rate-path", c.rate_path(lane="ff").data, "lanes.ff.contracts.month", "lanes.ff.contracts.stub",
         "lanes.ff.contracts.rates.now", "lanes.ff.contracts.rates.m6", "lanes.ff.contracts.rates.m12")

    ctx = c.market_context().data
    if isinstance(ctx, dict) and ctx.get("locked"):
        print("note: the context board is locked on this key, its fields were not checked")
    else:
        need("context", ctx, "cross_asset.equities.name", "cross_asset.equities.last", "cross_asset.equities.change_pct",
             "cross_asset.rates.spreads.key", "cross_asset.rates.spreads.level_bps", "cross_asset.rates.curve_regime.theme", "driver.rests_on")
    rates = c.rates().data
    if not (isinstance(rates, dict) and rates.get("locked")):
        need("rates", rates, "tenors.10Y.yield_pct", "tenors.10Y.change_bps", "curve.theme")

    need("calendar history", c.calendar_history(event="cpi", country="US", limit=2).data,
         "rows.date", "rows.period", "rows.consensus", "rows.actual", "rows.previous", "rows.surprise.z_score", "rows.surprise.label")
    need("yields", c.yields(limit=2).data, "sessions.as_of", "sessions.data.closes.US10Y")
    need("series", c.series_list().data, "series.slug", "series.name")

    if "--ask" in sys.argv:
        need("ask", c.ask("What did the last 10-year auction look like?").data, "answer", "sources", "credits_charged", "thread_id")

    print(f"{checked} fields checked, {len(problems)} missing.")
    for p in problems:
        print(f"  MISSING  {p}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
