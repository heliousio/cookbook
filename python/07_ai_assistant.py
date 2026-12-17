"""AI assistant: answer a market question in plain words, with the source.

Two ways. The first needs no model at all: every Helious answer already
opens with a sentence, so an assistant can pick the board the question is
about, relay its sentence and link the source (1 credit; when no board
matches the question's words, nothing is called and nothing is spent). The
second asks Ask Helious on the API (Pro and Ultimate; below Pro it answers
with a plan note and charges nothing) the typed question and prints the whole
answer with the pages it read: 10 credits a question, at most 4 questions a
minute on every plan.

For a full assistant, connect the MCP server instead: one address, 28 tools,
no code. https://github.com/heliousio/helious-mcp

    python 07_ai_assistant.py "What did the last 10-year auction look like?"
"""

from __future__ import annotations

import re
import sys
import time

import httpx
from helious import HeliousError

from _common import explain, show

# Checked in this order: the first group with a word in the question wins, so
# "How many cuts after the CPI print?" is a Fed question, not an inflation one.
ROUTES = (
    ("auction", ("auction", "auctions", "tail", "tailed", "stop-through", "stopped through", "bid-to-cover", "bid to cover")),
    ("fed", ("fed", "fomc", "cut", "cuts", "hike", "hikes", "rate odds", "rate path", "fed funds")),
    ("rates", ("yield", "yields", "curve", "2s10s", "2s30s", "spread", "treasuries", r"steepen\w*", r"flatten\w*")),
    ("inflation", ("cpi", "inflation", "pce", "ppi", "prices")),
    ("jobs", ("jobs", "payrolls", "unemployment", "claims", "nfp")),
)

NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "ten": 10, "thirteen": 13, "seventeen": 17, "twenty": 20, "twenty-six": 26, "thirty": 30, "fifty-two": 52,
}
MONTH_BILLS = {1: "4w", 2: "8w", 3: "13w", 4: "17w", 6: "26w", 12: "52w"}
_NUM = "|".join(sorted(NUMBER_WORDS, key=len, reverse=True))
_TENOR = re.compile(rf"\b(\d+|{_NUM})\s*-?\s*(years?|yrs?|y|weeks?|wks?|w|months?|m|s)\b", re.IGNORECASE)


def route(question: str) -> str | None:
    """The board a question is about, by whole words; None when no board matches."""
    for kind, words in ROUTES:
        if any(re.search(rf"\b{w}\b", question, re.IGNORECASE) for w in words):
            return kind
    return None


def tenor_in(text: str) -> str | None:
    """The Treasury tenor a question names, as the API spells it: 2y ... 30y notes and bonds, 4w ... 52w bills."""
    for m in _TENOR.finditer(text):
        raw, unit = m.group(1).lower(), m.group(2).lower()
        n = int(raw) if raw.isdigit() else NUMBER_WORDS[raw]
        if unit.startswith("m"):
            if n in MONTH_BILLS:
                return MONTH_BILLS[n]
            continue
        if unit == "s":  # "the 10s", "30s": market shorthand for the note or bond
            if n in (2, 3, 5, 7, 10, 20, 30):
                return f"{n}y"
            continue
        return f"{n}{'y' if unit.startswith('y') else 'w'}"
    return None


def board(c, question: str):
    """Way one: the board the question is about. Returns (label, call) or None."""
    kind = route(question)
    if kind == "auction":
        tenor = tenor_in(question)
        label = f"Auction ({tenor})" if tenor else "Newest auction of any tenor (name one, like 10-year, to pick it)"
        return label, lambda: c.auctions(limit=1, tenor=tenor)
    calls = {
        "fed": ("Fed odds", lambda: c.rate_odds()),
        "rates": ("Rates and the curve", lambda: c.rates()),
        "inflation": ("Inflation", lambda: c.inflation()),
        "jobs": ("Jobs", lambda: c.jobs()),
    }
    return calls.get(kind)


def ask_helious(c, question: str):
    """Way two: Ask Helious. A refusal for the 4-a-minute limit is retried once after the wait (it is not charged);
    anything else is never re-sent, because a question is charged when it is answered."""
    label = "Ask Helious (Pro and Ultimate)"
    for attempt in (1, 2):
        try:
            return c.ask(question)
        except HeliousError as e:
            wait = e.retry_after
            if wait is None:
                found = re.search(r"Wait (\d+) seconds", e.message or "")
                wait = float(found.group(1)) if found else None
            if e.code == "rate_limited" and attempt == 1 and wait is not None and wait <= 65:
                print(f"\n{label}\n  Ask takes 4 questions a minute; waiting {wait:.0f} s and asking again (the refusal was not charged).")
                time.sleep(wait + 1)
                continue
            try:
                explain(e, label)
            except HeliousError:  # ask_paused, ask_unavailable (503) and other codes: say so, do not crash
                print(f"\n{label}\n  skipped: {e.code or e.status}. {e.message[:200]}")
            return None
        except httpx.HTTPError as e:  # a timeout is not re-sent: the question may have been answered and charged
            print(f"\n{label}\n  skipped: {type(e).__name__}: {e}")
            return None
    return None


def print_answer(r) -> None:
    """The whole answer, the pages it read and what it cost. Below Pro, the plan note instead."""
    if r.locked:
        show("Ask Helious (Pro and Ultimate)", r)
        return
    d = r.data if isinstance(r.data, dict) else {}
    print("\nAsk Helious (Pro and Ultimate)")
    for line in str(d.get("answer") or r.summary).strip().splitlines():
        print(f"  {line}")
    pages = d.get("sources") or []
    if d.get("follow_up"):  # the question Ask suggests next, kept out of the answer itself
        print(f"  a follow-up it suggests: {d['follow_up']}")
    print(f"  pages it read: {', '.join(pages) if pages else 'none listed'}")
    print(f"  credits charged: {d.get('credits_charged', r.meta.get('credits_charged'))}; follow up with thread_id {d.get('thread_id')}")


def main() -> None:
    from _common import client, run

    question = sys.argv[1] if len(sys.argv) > 1 else "What did the last 10-year auction look like?"
    c = client()

    picked = board(c, question)
    if picked is None:
        print("\nNo Helious board matches this question's words, so nothing was called for way one. Ask Helious below reads the question itself.")
    else:
        label, call = picked
        r = run(label, call)
        if r is not None:
            print(f"\n  Relay that sentence with its source: {r.source.cite_as or r.source.url}")

    ask = ask_helious(c, question)
    if ask is not None:
        print_answer(ask)


if __name__ == "__main__":
    main()
