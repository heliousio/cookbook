"""01, 02, 03, 05 and 06 run end to end on payloads shaped like the real API's, and print what they promise.

The payload shapes here follow the live API as checked on 2026-12-16; live_check.py checks
the same fields against the real API with a key.
"""

from __future__ import annotations

import contextlib
import io
import unittest
from unittest import mock

from fakes import FakeClient, envelope, load

INFLATION = envelope({"measures": [
    {"key": "headline_cpi", "name": "Headline CPI", "month": "2026-11", "yoy": 3.73, "a3": 3.72, "a6": 1.94},
    {"key": "core_pce", "name": "Core PCE", "month": "2026-10", "yoy": 3.26, "a3": 3.63, "a6": 2.98},
    {"key": "supercore_cpi", "name": "Supercore CPI", "month": "2026-09", "yoy": 2.89, "a3": 3.91, "a6": 3.34},
]})
JOBS = envelope({"measures": [{"key": "payrolls", "name": "Total jobs", "month": "2026-11", "m1": -6.0, "m3": 47.0, "m6": 58.0}]})
ODDS = envelope({"starting_point": {"effective_rate_pct": 4.14}, "meetings": [
    {"meeting_date": "2027-01-27", "rate_after_pct": 4.345, "outcomes": [{"outcome": "hike", "bps": 25, "probability_pct": 82.0}, {"outcome": "hold", "bps": 0, "probability_pct": 18.0}]},
    {"meeting_date": "2027-11-17", "rate_after_pct": 4.54, "outcomes": [{"outcome": "hold", "bps": 0, "probability_pct": 60.0}]},
]})
CONTEXT = envelope({
    "cross_asset": {
        "equities": [{"name": "S&P 500", "last": 6974.08, "change_pct": 1.17}],
        "rates": {"spreads": [{"key": "2s10s", "level_bps": 19.6, "change_bps": 0.4}], "curve_regime": {"theme": "BEAR STEEPENER"}},
    },
    "driver": {"rests_on": ["S&P 500 +1.17%", "10Y +6.4bp"], "anchor_release": {"title": "A release", "url": "https://helious.io/news/rel-ev-1"}},
})
RATES = envelope({"tenors": {"2Y": {"yield_pct": 4.711, "change_bps": 3.0}, "10Y": {"yield_pct": 4.903, "change_bps": 6.4}},
                  "curve": {"theme": "STABLE", "trend_note": "5-session trend: BULL STEEPENER"}})
CALENDAR = envelope({"events": [
    {"datetime_utc": "2026-12-16T14:45:00+00:00", "title": "Services PMI", "type": "economic", "impact": "High", "status": "printed", "actual": "51.7", "forecast": "54.5", "sigma": -3.11},
    {"datetime_utc": "2026-12-16T13:30:00+00:00", "title": "Retail Sales", "type": "economic", "impact": "High", "status": "printed", "actual": "0", "forecast": "0", "sigma": 0.0},
]})
AUCTIONS = envelope({"auctions": [
    {"date": "2026-12-16", "tenor": "17-Week", "type": "Bill", "high_yield": 4.365, "tail_bps": None, "btc": 3.14, "indirect_pct": 64.2, "verdict": "STRONG", "vs_12m": {"btc_avg": 2.94}, "hub_path": "/auctions/17-week-bill"},
    {"date": "2026-12-10", "tenor": "30-Year", "type": "Bond", "high_yield": 5.3, "tail_bps": 1.1, "btc": 2.57, "indirect_pct": 70.8, "verdict": "IN LINE", "vs_12m": {"btc_avg": 2.44, "tail_bps_avg": -0.42}, "hub_path": "/auctions/30-year-bond"},
]})
RATE_PATH = envelope({"lanes": {"ff": {"contracts": [
    {"month": "2026-12", "stub": True, "rates": {"now": 4.0675, "m6": 3.93, "m12": 3.055}},
    {"month": "2027-12", "stub": False, "rates": {"now": 4.53, "m6": 3.965, "m12": 3.10}},
]}}})
TEN_YEAR = envelope({"auctions": [
    {"date": "2026-12-08", "high_yield": 4.977, "tail_bps": -0.9, "btc": 2.64, "indirect_pct": 73.4, "verdict": "IN LINE"},
    {"date": "2026-11-10", "high_yield": 5.02, "tail_bps": 1.0, "btc": 2.46, "indirect_pct": 61.2, "verdict": "WEAK"},
    {"date": "2026-06-10", "high_yield": 4.538, "tail_bps": None, "btc": 2.57, "indirect_pct": 78.2, "verdict": None},
], "stop_history": {"rows": [["2026-12-08", 4.977], ["2026-11-10", 5.02], ["2024-12-10", 4.235]]}})
YIELDS = envelope({"sessions": [
    {"as_of": "2026-12-09", "data": {"closes": {"US10Y": 4.950}}},
    {"as_of": "2026-12-08", "data": {"closes": {"US10Y": 4.930}}},
    {"as_of": "2026-12-07", "data": {"closes": {"US10Y": 4.900}}},
]})
HISTORY = envelope({"rows": [{"date": "2026-12-10T13:30:00Z", "period": "2026-11", "consensus": -0.1, "actual": -0.1, "previous": 0.4, "revised": None, "surprise": {"label": "IN LINE", "z_score": 0.0}}]})
SERIES = envelope({"series": [{"slug": "cpi", "name": "Consumer Price Index (CPI)"}]})


def run_script(filename: str, c: FakeClient, argv=("script",)) -> str:
    mod = load(filename, filename[:-3].lstrip("0123456789_"))
    out = io.StringIO()
    with mock.patch.object(mod, "client", lambda: c), mock.patch("sys.argv", list(argv)), contextlib.redirect_stdout(out):
        mod.main()
    return out.getvalue()


class ScriptsTest(unittest.TestCase):
    def test_01_reads_the_regime_and_dates_every_measure(self):
        c = FakeClient(inflation=INFLATION, jobs=JOBS, rate_odds=ODDS, market_context=CONTEXT)
        out = run_script("01_macro_system.py", c)
        self.assertIn("Growth     slowing: payrolls -6k in 2026-11, 3-month average +47k against 6-month +58k", out)
        self.assertIn("Inflation  re-accelerating: Core PCE 3.26% a year, 3.63% annualised over 3 months (2026-10)", out)
        self.assertIn("Policy     next meeting 2027-01-27: hike 25bp at 82.0%", out)
        self.assertIn("Curve      bear steepener, 2s10s 19.6bp", out)
        self.assertIn("Supercore CPI                        2026-09", out)
        self.assertEqual(len(c.calls), 4)

    def test_01_below_pro_skips_the_curve_line(self):
        c = FakeClient(inflation=INFLATION, jobs=JOBS, rate_odds=ODDS, market_context=envelope({"locked": True, "next_step": "Pro."}))
        out = run_script("01_macro_system.py", c)
        self.assertNotIn("Curve ", out)
        self.assertIn("locked on this plan", out)

    def test_01_survives_a_null_spread_move(self):
        ctx = envelope({"cross_asset": {"rates": {"spreads": [{"key": "2s10s", "level_bps": 19.6, "change_bps": None}], "curve_regime": {"theme": "STABLE"}}}})
        out = run_script("01_macro_system.py", FakeClient(inflation=INFLATION, jobs=JOBS, rate_odds=ODDS, market_context=ctx))
        self.assertIn("Curve      stable, 2s10s 19.6bp", out)

    def test_02_ranks_surprises_and_reads_the_reaction_and_a_coupon(self):
        c = FakeClient(calendar=CALENDAR, market_context=CONTEXT, auctions=AUCTIONS)
        out = run_script("02_trading_algorithm.py", c)
        self.assertLess(out.index("Services PMI"), out.index("Retail Sales: actual"))
        self.assertIn("on the board: S&P 500 +1.17%, 10Y +6.4bp", out)
        self.assertIn("Newest auction with a tail: 30-Year Bond on 2026-12-10, tail +1.1bp against a -0.42bp average", out)
        self.assertEqual(len(c.calls), 3)

    def test_03_prints_the_strip_history_and_each_meeting(self):
        c = FakeClient(rate_path=RATE_PATH, rate_odds=ODDS, inflation=INFLATION, jobs=JOBS, calendar=CALENDAR)
        out = run_script("03_macro_forecast.py", c)
        self.assertIn("2027-12   4.530   3.965   3.100    +143bp", out)
        self.assertIn("2026-12   4.067", out)
        self.assertIn("this month, still settling", out)
        self.assertIn("2027-01-27     hike 25bp  82.0%  rate after 4.345", out)
        self.assertIn("Set MY_VIEW", out)

    def test_03_prints_the_gap_to_my_view(self):
        mod = load("03_macro_forecast.py", "macro_forecast_view")
        mod.MY_VIEW["2027-01-27"] = 4.245
        out = io.StringIO()
        c = FakeClient(rate_path=RATE_PATH, rate_odds=ODDS, inflation=INFLATION, jobs=JOBS, calendar=CALENDAR)
        with mock.patch.object(mod, "client", lambda: c), contextlib.redirect_stdout(out):
            mod.main()
        self.assertIn("yours 4.245, gap -10bp", out.getvalue())

    def test_05_prints_numbers_and_the_auction_table(self):
        c = FakeClient(market_context=CONTEXT, rates=RATES, rate_odds=ODDS, calendar=CALENDAR, auctions=AUCTIONS)
        out = run_script("05_dashboard.py", c)
        self.assertIn("S&P 500", out)
        self.assertIn("10Y 4.903% (+6.4)", out)
        self.assertIn("Services PMI", out)
        self.assertIn("2026-12-10  30-Year Bond           5.3     +1.1   2.57     2.44     70.8%  IN LINE", out)

    def test_06_tables_and_the_market_around_each_auction(self):
        c = FakeClient(series_list=SERIES, calendar_history=HISTORY, auctions=TEN_YEAR, yields=YIELDS)
        out = run_script("06_research_notebook.py", c, ["06", "cpi", "10-year"])
        self.assertIn("2026-12-10  2026-11", out)
        self.assertIn(("auctions", {"tenor": "10y", "limit": 12}), c.calls)
        # 2026-12-08: close 4.930 against 4.900 the session before (+3.0) and 4.950 the session after (+2.0)
        self.assertIn("2026-12-08     4.977     -0.9   2.64      73.4  IN LINE     +3.0     +2.0", out)
        self.assertIn("2 auctions with a measured tail; mean +0.05 bp, 1 stopped through.", out)
        self.assertIn("Stop yields on record for 10y: 3 auctions from 2024-12-10 to 2026-12-08", out)

    def test_06_unknown_series_is_explained_not_raised(self):
        from helious import HeliousError
        err = HeliousError(404, "Helious holds no consensus record for 'x'.", code="unknown_event", body={"error": {"code": "unknown_event", "candidates": []}})
        c = FakeClient(series_list=SERIES, calendar_history=err, auctions=TEN_YEAR, yields=YIELDS)
        out = run_script("06_research_notebook.py", c, ["06", "x", "10y"])
        self.assertIn("skipped: unknown_event", out)
        self.assertNotIn("candidates", out)


if __name__ == "__main__":
    unittest.main()
