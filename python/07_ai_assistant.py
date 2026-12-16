"""AI assistant: answer a market question in plain words, with the source.

Two ways. The first needs no model at all: every Helious answer already
opens with a sentence, so an assistant can relay it and link the source.
The second asks Ask Helious on the API (Pro and Ultimate; below Pro it
answers with a plan note and charges nothing) a typed question. One credit
for the routed call, ten for the Ask question.

For a full assistant, connect the MCP server instead: one address, 28 tools,
no code. https://github.com/heliousio/helious-mcp

    python 07_ai_assistant.py "What did the last 10-year auction look like?"
"""

from __future__ import annotations

import re
import sys

from _common import client, rows, run

question = sys.argv[1] if len(sys.argv) > 1 else "What did the last 10-year auction look like?"
c = client()


def has(*words: str) -> bool:
    """Whole-word match, so 'cut' does not match 'execute' and 'fed' does not match 'fedex'."""
    return any(re.search(rf"\b{w}\b", question, re.IGNORECASE) for w in words)


def tenor_in(text: str) -> str | None:
    m = re.search(r"(\d+)\s*[- ]?\s*(year|yr|y|week|wk|w|month|mo)\b", text, re.IGNORECASE)
    if not m:
        return None
    n, unit = m.group(1), m.group(2).lower()
    return f"{n}{'y' if unit.startswith(('y',)) else 'w' if unit.startswith('w') else 'm'}"


# 1. Sentences first. Pick the endpoint by the words in the question and relay its summary.
if has("auction", "auctions", "tail", "bid-to-cover"):
    r = run("Auction", lambda: c.auctions(limit=1, tenor=tenor_in(question)))
elif has("cpi", "inflation", "pce", "ppi", "prices"):
    r = run("Inflation", lambda: c.inflation())
elif has("jobs", "payrolls", "unemployment", "claims", "nfp"):
    r = run("Jobs", lambda: c.jobs())
elif has("fed", "fomc", "cut", "cuts", "hike", "hikes", "rate odds"):
    r = run("Fed odds", lambda: c.rate_odds())
else:
    r = run("Calendar", lambda: c.calendar(days_back=1, days_ahead=1, country="US", limit=20))

if r is not None:
    print(f"\nQ: {question}")
    print(f"A: {r.summary}")
    print(f"   Source: {r.source.cite_as or r.source.url}")

# 2. Ask Helious on the API reads the question itself and answers with the
#    numbers and the pages. The client gives it a 120-second timeout and never
#    re-sends it, because a question is charged when it is answered.
ask = run("Ask Helious (Pro and Ultimate)", lambda: c.ask(question))
if ask is not None and isinstance(ask.data, dict) and not ask.locked:
    # summary is the first paragraph; the rest of the answer and its pages are in data.
    for key in ("answer", "text", "sources", "pages"):
        if key in ask.data:
            print(f"  {key}: {str(ask.data[key])[:600]}")
