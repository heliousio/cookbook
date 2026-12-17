"""Macro system: which regime are growth, inflation, policy and the curve in right now?

Four calls, 4 credits a run (the full recipe the API describes has eight
steps, about 8 credits). It prints the four sentences, then reads the
numbers behind them into one line per pillar, then the inflation measures
with the month each one is for (they do not all update on the same day).

The cross-asset context is a Pro board: Free, Squawk and Starter keys get it
60 minutes behind, and with no key it answers a plan note instead of numbers.

    python 01_macro_system.py
"""

from __future__ import annotations

from _common import client, rows, run

STEADY_PTS = 0.10  # an annualised 3-month pace within this of the yearly rate reads as steady


def growth_line(jobs) -> str | None:
    pay = next((m for m in rows(jobs, "measures") if m.get("key") == "payrolls"), None)
    if not pay or pay.get("m3") is None or pay.get("m6") is None:
        return None
    m3, m6 = float(pay["m3"]), float(pay["m6"])
    trend = "slowing" if m3 < m6 else "picking up" if m3 > m6 else "steady"
    last = f"payrolls {float(pay['m1']):+,.0f}k in {pay.get('month')}, " if pay.get("m1") is not None else ""
    return f"Growth     {trend}: {last}3-month average {m3:+,.0f}k against 6-month {m6:+,.0f}k"


def inflation_line(inflation) -> str | None:
    by_key = {m.get("key"): m for m in rows(inflation, "measures")}
    core = by_key.get("core_pce") or by_key.get("core_cpi")
    if not core or core.get("a3") is None or core.get("yoy") is None:
        return None
    gap = float(core["a3"]) - float(core["yoy"])
    trend = "re-accelerating" if gap > STEADY_PTS else "cooling" if gap < -STEADY_PTS else "steady"
    return f"Inflation  {trend}: {core.get('name')} {core['yoy']}% a year, {core['a3']}% annualised over 3 months ({core.get('month')})"


def policy_line(odds) -> str | None:
    if odds is None or not isinstance(odds.data, dict):
        return None
    meetings = odds.data.get("meetings") or []
    start = (odds.data.get("starting_point") or {}).get("effective_rate_pct")
    if not meetings:
        return None
    first = meetings[0]
    best = max(first.get("outcomes") or [{}], key=lambda o: o.get("probability_pct") or 0)
    move = "hold" if not best.get("bps") else f"{best.get('outcome')} {best.get('bps')}bp"
    end = meetings[-1]
    path = f"; effective rate {start}% now, {float(end['rate_after_pct']):.2f}% priced after {end.get('meeting_date')}" if end.get("rate_after_pct") is not None else ""
    return f"Policy     next meeting {first.get('meeting_date')}: {move} at {best.get('probability_pct')}%{path}"


def curve_line(context) -> str | None:
    if context is None or not isinstance(context.data, dict) or context.data.get("locked"):
        return None
    rates = (context.data.get("cross_asset") or {}).get("rates") or {}
    regime = (rates.get("curve_regime") or {}).get("theme")
    s210 = next((s for s in rates.get("spreads") or [] if s.get("key") == "2s10s"), None)
    if not regime and not s210:
        return None
    level = ""
    if s210 and s210.get("level_bps") is not None:
        move = s210.get("change_bps")
        level = f", 2s10s {s210['level_bps']}bp" + ("" if move is None else f" ({float(move):+}bp on the session)")
    return f"Curve      {str(regime or 'no regime').lower()}{level}"


def main() -> None:
    c = client()
    inflation = run("Inflation, every measure, four windows", lambda: c.inflation())
    jobs = run("Jobs, every measure, four windows", lambda: c.jobs())
    odds = run("Fed odds", lambda: c.rate_odds())
    context = run("Cross-asset context (Pro)", lambda: c.market_context())

    lines = [growth_line(jobs), inflation_line(inflation), policy_line(odds), curve_line(context)]
    if any(lines):
        print("\nThe regime, read from the numbers above:")
        for line in lines:
            if line:
                print(f"  {line}")

    # data.measures[] with key, name, month, yoy and the a1/a3/a6 annualised windows.
    # Documented at https://helious.io/developers/inflation-api/
    measures = rows(inflation, "measures")
    if measures:
        print("\nInflation measures (yoy, then 3- and 6-month annualised), with the month each is for:")
        for m in measures[:10]:
            print(f"  {str(m.get('name')):36} {str(m.get('month')):8} yoy {m.get('yoy')!s:>5}  3m {m.get('a3')!s:>5}  6m {m.get('a6')!s:>5}")


if __name__ == "__main__":
    main()
