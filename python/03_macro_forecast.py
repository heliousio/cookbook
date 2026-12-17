"""Macro forecast: what does the market already price, and where is my forecast different?

Reads the fed funds futures strip (now, six months ago and a year ago), the
priced move at each FOMC meeting, and the inflation and jobs readings the
market is pricing against, then prints the gap between your view and the
market's. Five calls, 5 credits a run.

Set MY_VIEW to your fed funds forecast after each meeting you have a view on,
for example {"2027-01-27": 4.375, "2027-06-09": 4.375}. Meetings you leave out
are skipped.

    python 03_macro_forecast.py
"""

from __future__ import annotations

from _common import client, rows, run

# Your view: the effective fed funds rate, in percent, after each meeting. Empty prints the market alone.
MY_VIEW: dict[str, float] = {}


def strip_table(path) -> list[str]:
    """data.lanes.ff.contracts[]: month ("2027-12"), code, stub, rates {now, m6, m12}.
    Documented at https://helious.io/developers/fed-rate-probability-api/"""
    out = []
    for r in rows(path, "lanes", "ff", "contracts")[:13]:
        rates = r.get("rates") or {}
        now, m6, m12 = rates.get("now"), rates.get("m6"), rates.get("m12")
        if now is None:
            continue
        moved = f"{(float(now) - float(m12)) * 100:+6.0f}bp" if m12 is not None else ""
        note = "  (this month, still settling)" if r.get("stub") else ""
        out.append(f"  {r.get('month')}  {float(now):6.3f}  {'' if m6 is None else f'{float(m6):6.3f}':>6}  {'' if m12 is None else f'{float(m12):6.3f}':>6}  {moved}{note}")
    return out


def meeting_table(odds) -> list[str]:
    out = []
    meetings = (odds.data.get("meetings") or []) if odds is not None and isinstance(odds.data, dict) else []
    for m in meetings:
        best = max(m.get("outcomes") or [{}], key=lambda o: o.get("probability_pct") or 0)
        move = "hold" if not best.get("bps") else f"{best.get('outcome')} {best.get('bps')}bp"
        after = m.get("rate_after_pct")
        mine = MY_VIEW.get(str(m.get("meeting_date")))
        gap = f"  yours {mine:.3f}, gap {(mine - float(after)) * 100:+.0f}bp" if mine is not None and after is not None else ""
        out.append(f"  {m.get('meeting_date')}  {move:>12} {best.get('probability_pct')!s:>5}%  rate after {'' if after is None else f'{float(after):.3f}'}{gap}")
    return out


def main() -> None:
    c = client()
    # One lane at a time: the fed funds (ff) and SOFR (sr3) strips are not comparable contract by contract.
    path = run("The fed funds path the market prices", lambda: c.rate_path(lane="ff"))
    odds = run("Cut and hike odds", lambda: c.rate_odds())
    inflation = run("Inflation", lambda: c.inflation())
    jobs = run("Jobs", lambda: c.jobs())
    run("The next week of releases", lambda: c.calendar(days_ahead=7, country="US", limit=40))

    table = strip_table(path)
    if table:
        print("\nFed funds futures, implied rate by contract month: now, 6 months ago, a year ago, and the move in a year")
        print("\n".join(table))

    meetings = meeting_table(odds)
    if meetings:
        print("\nPriced at each FOMC meeting (most likely move, its odds, the rate after):")
        print("\n".join(meetings))
        if not MY_VIEW:
            print("  Set MY_VIEW at the top of this file to see your gap at each meeting.")

    by_key = {m.get("key"): m for m in rows(inflation, "measures")}
    pay = next((m for m in rows(jobs, "measures") if m.get("key") == "payrolls"), None)
    inputs = []
    for key in ("core_pce", "core_cpi"):
        m = by_key.get(key)
        if m:
            inputs.append(f"{m.get('name')} {m.get('yoy')}% a year, {m.get('a3')}% over 3 months annualised ({m.get('month')})")
    if pay and pay.get("m3") is not None:
        inputs.append(f"payrolls 3-month average {pay.get('m3'):+,.0f}k ({pay.get('month')})")
    if inputs:
        print("\nWhat the market is pricing against:")
        for line in inputs:
            print(f"  {line}")


if __name__ == "__main__":
    main()
