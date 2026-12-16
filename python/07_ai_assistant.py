"""AI assistant: answer a market question in plain words, with the source.

Two ways. The first needs no model at all: every Helious answer already
opens with a sentence, so an assistant can relay it and link the source.
The second asks Ask Helious on the API (Pro and Ultimate) a typed question.

For a full assistant, connect the MCP server instead: one address, 28 tools,
no code. https://github.com/heliousio/helious-mcp

    python 07_ai_assistant.py "What did the last 10-year auction look like?"
"""

from __future__ import annotations

import sys

from helious import HeliousError

from _common import client, explain, run

question = sys.argv[1] if len(sys.argv) > 1 else "What did the last 10-year auction look like?"
c = client()

# 1. Sentences first. Pick the endpoint by a keyword and relay its summary.
q = question.lower()
try:
    if "auction" in q:
        r = c.auctions(limit=1, tenor="10y" if "10" in q else None)
    elif "cpi" in q or "inflation" in q:
        r = c.inflation()
    elif "jobs" in q or "payroll" in q:
        r = c.jobs()
    elif "fed" in q or "cut" in q or "hike" in q:
        r = c.rate_odds()
    else:
        r = c.calendar(days_back=1, days_ahead=1, country="US", limit=20)
    print(f"Q: {question}")
    print(f"A: {r.summary}")
    print(f"   Source: {r.source.cite_as or r.source.url}")
except HeliousError as e:
    explain(e, f"Q: {question}")

# 2. Ask Helious on the API reads the question itself and answers with the
#    numbers and the pages. Pro and Ultimate.
run("Ask Helious (Pro and Ultimate)", lambda: c.ask(question))
