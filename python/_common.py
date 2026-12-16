"""Shared bits for the cookbook scripts: a client, and printing that credits the source."""

from __future__ import annotations

import os
import sys
from typing import Callable

from helious import Envelope, Helious, HeliousError

REFUSALS = ("plan_required", "out_of_credits", "rate_limited")


def client() -> Helious:
    key = os.environ.get("HELIOUS_API_KEY")
    if not key:
        print("No HELIOUS_API_KEY set: running on the keyless allowance (one day of history, small budget).", file=sys.stderr)
    return Helious(api_key=key)


def show(label: str, r: Envelope) -> None:
    """Print the sentence Helious gave, then the page to credit."""
    print(f"\n{label}")
    print(f"  {r.summary}")
    print(f"  source: {r.source.url}")


def explain(e: HeliousError, label: str) -> None:
    """Print why a call was refused (plan, credits, rate) instead of crashing. Re-raise anything else."""
    if e.code not in REFUSALS:
        raise e
    print(f"\n{label}\n  skipped: {e.code}. {e.message[:200]}")
    if isinstance(e.body, dict):
        for k in ("upgrade_url", "topup_url", "resets_on", "credits_left"):
            if k in e.body:
                print(f"  {k}: {e.body[k]}")


def run(label: str, call: Callable[[], Envelope]) -> Envelope | None:
    """Make one call, print its sentence and source. Returns None when the plan or budget refused it."""
    try:
        r = call()
    except HeliousError as e:
        explain(e, label)
        return None
    show(label, r)
    return r


def rows(r: Envelope | None, key: str) -> list:
    """The list under data[key], or an empty list when the call was refused or the key is absent."""
    if r is None or not isinstance(r.data, dict):
        return []
    value = r.data.get(key)
    return value if isinstance(value, list) else []
