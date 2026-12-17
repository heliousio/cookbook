"""Shared bits for the cookbook scripts: a client, and printing that credits the source."""

from __future__ import annotations

import os
import sys
from typing import Any, Callable

import httpx
from helious import Envelope, Helious, HeliousError

# Refusals the API explains itself: plan, budget, rate, and a value it does not know.
PRINTABLE = ("plan_limit", "out_of_credits", "rate_limited", "daily_cap", "bad_request", "bad_parameter", "unknown_event", "not_found")


def client() -> Helious:
    key = os.environ.get("HELIOUS_API_KEY")
    if not key:
        print("No HELIOUS_API_KEY set: running on the keyless allowance (one day of history, no market prices, a small shared budget).", file=sys.stderr)
    return Helious(api_key=key)


def show(label: str, r: Envelope) -> None:
    """Print the sentence Helious gave, then the page to credit, then a plan note if the answer is walled."""
    print(f"\n{label}")
    print(f"  {r.summary}")
    print(f"  source: {r.source.url}")
    if isinstance(r.data, dict) and r.data.get("locked"):
        step = r.data.get("next_step")
        print(f"  locked on this plan. {step or ''}".rstrip())


def explain(e: HeliousError, label: str) -> None:
    """Print why a call was refused instead of crashing on it. Re-raise anything unexpected."""
    if e.code not in PRINTABLE and e.status not in (400, 404, 422, 429):
        raise e
    info: dict[str, Any] = {}
    if isinstance(e.body, dict):
        inner = e.body.get("error", e.body)
        info = inner if isinstance(inner, dict) else {}
    print(f"\n{label}\n  skipped: {e.code or e.status}. {e.message[:200]}")
    for k in ("next_step", "upgrade_url", "topup_url", "resets_on", "credits_left", "candidates", "valid", "allowed"):
        if info.get(k) not in (None, "", [], {}):
            print(f"  {k}: {info[k]}")


def run(label: str, call: Callable[[], Envelope]) -> Envelope | None:
    """Make one call, print its sentence and source. Returns None when the API refused it."""
    try:
        r = call()
    except HeliousError as e:
        explain(e, label)
        return None
    except httpx.HTTPError as e:  # network trouble the client could not retry away
        print(f"\n{label}\n  skipped: {type(e).__name__}: {e}")
        return None
    show(label, r)
    return r


def rows(r: Envelope | None, *keys: str) -> list:
    """The list under data[key][key]..., or an empty list when the call was refused or the key is absent."""
    if r is None:
        return []
    cur: Any = r.data
    for k in keys:
        if not isinstance(cur, dict):
            return []
        cur = cur.get(k)
    return cur if isinstance(cur, list) else []
