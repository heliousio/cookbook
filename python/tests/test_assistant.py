"""07_ai_assistant.py: routing, tenors, the Ask answer printed in full, and the rate-limit retry."""

from __future__ import annotations

import contextlib
import io
import unittest
from unittest import mock

import httpx
from helious import HeliousError

from fakes import FakeClient, envelope, load

assistant = load("07_ai_assistant.py", "assistant")


class RouteTest(unittest.TestCase):
    def test_routes(self):
        cases = {
            "What did the last 10-year auction look like?": "auction",
            "What's the bid to cover on the 5y?": "auction",
            "Did the 13-week bill auction stop through?": "auction",
            "How many cuts does the market price after the CPI print?": "fed",  # Fed words win over inflation words
            "Will the Fed cut after the CPI print?": "fed",
            "Is core PCE inflation cooling?": "inflation",
            "What did nonfarm payrolls do last month?": "jobs",
            "What is the 2s10s spread doing today?": "rates",
            "Is the 2-year yield rising?": "rates",
            "How did Nvidia stock react to its earnings?": None,
            "Who will execute the fedex merger?": None,  # whole words only: not 'cut' in 'execute', not 'fed' in 'fedex'
        }
        for question, kind in cases.items():
            with self.subTest(question=question):
                self.assertEqual(assistant.route(question), kind)

    def test_tenors(self):
        cases = {
            "the last 10-year auction": "10y",
            "How did the two-year auction go?": "2y",
            "the 13-week bill": "13w",
            "the twenty-six week bill": "26w",
            "the 3-month bill": "13w",
            "the 30s auction": "30y",
            "the 5y": "5y",
            "How did the 3-year note auction tail in the last 2 weeks?": "3y",
            "the bond auction": None,
        }
        for text, tenor in cases.items():
            with self.subTest(text=text):
                self.assertEqual(assistant.tenor_in(text), tenor)


def ask_envelope(answer="First paragraph.\n\n- **A bullet** with 4.977%", sources=("https://helious.io/auctions/10-year-note",), follow_up=None):
    data = {"answer": answer, "thread_id": "t-1", "sources": list(sources), "credits_charged": 10}
    if follow_up:
        data["follow_up"] = follow_up
    return envelope(data, summary=answer.split("\n\n")[0])


class AskTest(unittest.TestCase):
    def run_main(self, question: str, c: FakeClient) -> str:
        out = io.StringIO()
        with mock.patch.object(assistant, "time") as fake_time, mock.patch("sys.argv", ["07", question]), \
                mock.patch("_common.client", lambda: c), contextlib.redirect_stdout(out):
            fake_time.sleep = lambda s: None
            assistant.main()
        return out.getvalue()

    def test_the_whole_answer_and_its_pages_are_printed(self):
        c = FakeClient(auctions=envelope({"auctions": []}, summary="The 10-year stopped at 4.977%."), ask=ask_envelope())
        out = self.run_main("What did the last 10-year auction look like?", c)
        self.assertIn("A bullet", out)  # beyond the first paragraph
        self.assertIn("pages it read: https://helious.io/auctions/10-year-note", out)
        self.assertIn("credits charged: 10", out)
        self.assertNotIn("data keys", out)
        self.assertEqual(c.calls[0], ("auctions", {"limit": 1, "tenor": "10y"}))

    def test_the_follow_up_question_is_printed_after_the_answer(self):
        c = FakeClient(ask=ask_envelope(follow_up="Want the 30-year as well?"))
        out = self.run_main("How did Nvidia stock react to its earnings?", c)
        self.assertLess(out.index("A bullet"), out.index("Want the 30-year as well?"))
        self.assertLess(out.index("Want the 30-year as well?"), out.index("pages it read"))

    def test_an_absent_or_empty_follow_up_prints_nothing_extra(self):
        question = "How did Nvidia stock react to its earnings?"
        absent = self.run_main(question, FakeClient(ask=ask_envelope()))
        empty = ask_envelope()
        empty.data["follow_up"] = ""
        self.assertEqual(self.run_main(question, FakeClient(ask=empty)), absent)
        self.assertNotIn("  None", absent)

    def test_the_suggested_follow_up_is_printed(self):
        c = FakeClient(rate_odds=envelope({}), ask=ask_envelope(follow_up="Which print would settle it for you?"))
        out = self.run_main("Will the Fed hike in January?", c)
        self.assertIn("a follow-up it suggests: Which print would settle it for you?", out)

    def test_no_follow_up_line_when_there_is_none(self):
        c = FakeClient(rate_odds=envelope({}), ask=ask_envelope())
        out = self.run_main("Will the Fed hike in January?", c)
        self.assertNotIn("follow-up it suggests", out)

    def test_the_follow_up_is_printed_once(self):
        c = FakeClient(ask=ask_envelope(follow_up="Want the 30-year as well?"))
        out = self.run_main("How did Nvidia stock react to its earnings?", c)
        self.assertEqual(out.count("Want the 30-year as well?"), 1)

    def test_no_matching_board_calls_nothing_and_says_so(self):
        c = FakeClient(ask=ask_envelope())
        out = self.run_main("How did Nvidia stock react to its earnings?", c)
        self.assertEqual([n for n, _ in c.calls], ["ask"])
        self.assertIn("No Helious board matches", out)
        self.assertNotIn("is the answer to", out)

    def test_rate_limit_is_waited_out_once_then_asked_again(self):
        answers = [HeliousError(429, "Ask Helious takes at most 4 questions a minute on every plan. Wait 3 seconds and ask again. Nothing was charged.", code="rate_limited"), ask_envelope()]
        c = FakeClient(rate_odds=envelope({}), ask=lambda *a, **k: answers.pop(0))
        out = self.run_main("Will the Fed hike in January?", c)
        self.assertEqual(c.count("ask"), 2)
        self.assertIn("waiting 3 s", out)
        self.assertIn("A bullet", out)

    def test_a_second_rate_limit_is_not_retried(self):
        limited = HeliousError(429, "Wait 3 seconds and ask again.", code="rate_limited")
        c = FakeClient(rate_odds=envelope({}), ask=lambda *a, **k: limited)
        out = self.run_main("Will the Fed hike in January?", c)
        self.assertEqual(c.count("ask"), 2)
        self.assertIn("skipped: rate_limited", out)

    def test_a_timeout_is_never_re_sent(self):
        c = FakeClient(rate_odds=envelope({}), ask=httpx.ReadTimeout("120 s"))
        out = self.run_main("Will the Fed hike in January?", c)
        self.assertEqual(c.count("ask"), 1)
        self.assertIn("ReadTimeout", out)

    def test_a_paused_ask_is_reported_not_raised(self):
        c = FakeClient(rate_odds=envelope({}), ask=HeliousError(503, "Ask Helious is paused for maintenance.", code="ask_paused"))
        out = self.run_main("Will the Fed hike in January?", c)
        self.assertIn("skipped: ask_paused. Ask Helious is paused", out)
        self.assertEqual(c.count("ask"), 1)

    def test_below_pro_prints_the_plan_note(self):
        c = FakeClient(rate_odds=envelope({}), ask=envelope({"locked": True, "next_step": "Upgrade to Pro."}, summary="Ask Helious is on Pro."))
        out = self.run_main("Will the Fed hike in January?", c)
        self.assertIn("locked on this plan. Upgrade to Pro.", out)


if __name__ == "__main__":
    unittest.main()
