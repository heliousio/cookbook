"""Test doubles: a client that answers from Python data and a clock that moves only when slept on.

No test touches the network or spends a credit.
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import pathlib
import sys
from typing import Any, Callable

from helious import Envelope

HERE = pathlib.Path(__file__).resolve().parent
SCRIPTS = HERE.parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def load(filename: str, name: str):
    """Import a script whose file name starts with a digit (01_macro_system.py) as a module."""
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def envelope(data: Any, summary: str = "A sentence.", url: str = "https://helious.io/") -> Envelope:
    return Envelope.from_dict({"summary": summary, "source": {"url": url, "cite_as": f"Helious, {url}"}, "data": data, "meta": {"credits_charged": 1}})


class FakeClient:
    """Each method answers from `answers[name]`: an Envelope, a callable(**kwargs) returning one, or an exception to raise.
    Every call is recorded in `calls` as (name, kwargs). More than MAX_CALLS calls fails the test: a loop that
    spends credits without end must show up as a failure, not hang the run."""

    MAX_CALLS = 200

    def __init__(self, **answers: Any):
        self.answers = answers
        self.calls: list[tuple[str, dict]] = []

    def __getattr__(self, name: str) -> Callable[..., Envelope]:
        if name.startswith("_") or name not in self.answers:
            raise AttributeError(name)

        def call(*args: Any, **kwargs: Any) -> Envelope:
            self.calls.append((name, kwargs))
            if len(self.calls) > self.MAX_CALLS:
                raise AssertionError(f"more than {self.MAX_CALLS} API calls: a loop is spending credits")
            answer = self.answers[name]
            if callable(answer) and not isinstance(answer, Envelope):
                answer = answer(*args, **kwargs)
            if isinstance(answer, BaseException):
                raise answer
            return answer

        return call

    def count(self, name: str) -> int:
        return sum(1 for n, _ in self.calls if n == name)


class Clock:
    """now() returns the fake time; sleep(s) moves it. Past `end`, sleep raises KeyboardInterrupt, the way Ctrl-C would."""

    def __init__(self, start: dt.datetime, end: dt.datetime):
        self.t, self.end = start, end
        self.slept: list[float] = []
        self.zero_run = 0

    def now(self) -> dt.datetime:
        return self.t

    def sleep(self, seconds: float) -> None:
        if seconds < 0:
            raise AssertionError(f"sleep({seconds}): a negative sleep would run the clock backwards")
        self.zero_run = self.zero_run + 1 if seconds == 0 else 0
        if self.zero_run > 1000:
            raise AssertionError("1000 zero-length sleeps in a row: the loop is spinning")
        self.slept.append(seconds)
        self.t += dt.timedelta(seconds=seconds)
        if self.t > self.end:
            raise KeyboardInterrupt
