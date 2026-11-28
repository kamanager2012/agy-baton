#!/usr/bin/env python3
"""调用记录分页：offset/limit 切片与 total 稳定性。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


def fake_call(i: int) -> dict:
    return {"ts": agy.now() - i * 60, "account": "a@example.com",
            "endpoint": "generateContent", "generate": True,
            "model": "gemini-3-pro", "conversation": "", "prompt_len": 10,
            "session": "cli-%04d" % i, "failed": False, "code": None,
            "message": "", "http_status": ""}


class CallsPaginationTest(unittest.TestCase):
    def setUp(self):
        self.orig = agy._all_calls
        self.rows = [fake_call(i) for i in range(120)]
        agy._all_calls = lambda: self.rows

    def tearDown(self):
        agy._all_calls = self.orig

    def test_first_page(self):
        d = agy.calls_payload(days=7, limit=50, offset=0)
        self.assertEqual(d["total"], 120)
        self.assertEqual(d["offset"], 0)
        self.assertEqual(len(d["calls"]), 50)
        self.assertEqual(d["calls"][0]["session"], "cli-0000")

    def test_second_page_does_not_repeat_first(self):
        a = agy.calls_payload(days=7, limit=50, offset=0)["calls"]
        b = agy.calls_payload(days=7, limit=50, offset=50)["calls"]
        self.assertEqual(len(b), 50)
        self.assertEqual(b[0]["session"], "cli-0050")
        self.assertEqual(set(c["session"] for c in a) & set(c["session"] for c in b), set())

    def test_last_page_is_short(self):
        d = agy.calls_payload(days=7, limit=50, offset=100)
        self.assertEqual(len(d["calls"]), 20)
        self.assertEqual(d["total"], 120)

    def test_offset_past_end_returns_empty_but_keeps_total(self):
        d = agy.calls_payload(days=7, limit=50, offset=500)
        self.assertEqual(d["calls"], [])
        self.assertEqual(d["total"], 120)

    def test_negative_offset_is_clamped(self):
        d = agy.calls_payload(days=7, limit=50, offset=-10)
        self.assertEqual(d["offset"], 0)
        self.assertEqual(len(d["calls"]), 50)

    def test_stats_are_not_affected_by_paging(self):
        full = agy.calls_payload(days=7, limit=200, offset=0)["stats"]
        page = agy.calls_payload(days=7, limit=10, offset=60)["stats"]
        self.assertEqual(full, page)


if __name__ == "__main__":
    unittest.main()
