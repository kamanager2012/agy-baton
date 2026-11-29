#!/usr/bin/env python3
"""切号时间线 → 请求日志账号归属（估算）。

会话日志本身不记录账号；本工具每次切号追加一条 {ts,id,email}，
请求行取「时间戳之前最近一次切号」的账号。纯时间区间估算，不碰网络。
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


class SwitchTimelineTest(unittest.TestCase):
    def test_attribute_uses_latest_switch_before_row(self):
        timeline = [{"ts": 100, "email": "a@example.com"},
                    {"ts": 200, "email": "b@example.com"}]
        rows = [{"ts": 50}, {"ts": 150}, {"ts": 199}, {"ts": 200}, {"ts": 900}]
        agy.attribute_request_accounts(rows, timeline)
        self.assertEqual([r["account"] for r in rows],
                         ["", "a@example.com", "a@example.com", "b@example.com", "b@example.com"])

    def test_empty_timeline_clears_account(self):
        rows = [{"ts": 10, "account": "stale@example.com"}]
        agy.attribute_request_accounts(rows, [])
        self.assertEqual(rows[0]["account"], "")

    def test_switch_log_append_sorts_and_trims(self):
        store = {"switch_log": [{"ts": 300, "email": "old@example.com"}]}
        for ts in (100, 50, 200):
            with mock.patch.object(agy, "now", lambda ts=ts: ts):
                agy._switch_log_append(store, {"id": "id-" + str(ts),
                                               "email": "u%s@example.com" % ts})
        emails = [e["email"] for e in store["switch_log"]]
        self.assertEqual(emails, ["u50@example.com", "u100@example.com", "u200@example.com",
                                  "old@example.com"])
        self.assertTrue(all(e["ts"] > 0 for e in store["switch_log"]))

    def test_timeline_filters_bad_entries(self):
        store = {"switch_log": [
            {"ts": 10, "email": "ok@example.com"},
            {"ts": "bad", "email": "bad@example.com"},
            {"ts": -5, "email": "neg@example.com"},
            "not-a-dict",
            {"ts": 20, "email": ""},
        ]}
        timeline = agy.request_account_timeline(store)
        self.assertEqual([e["ts"] for e in timeline], [10, 20])

    def test_normalize_store_sanitizes_switch_log(self):
        data = agy._normalize_store({
            "version": 1, "active": None, "accounts": {},
            "switch_log": [{"ts": "x"}, {"ts": 5, "email": "a@example.com"},
                           {"ts": -1, "email": "b@example.com"}],
        })
        self.assertEqual(len(data["switch_log"]), 1)
        self.assertEqual(data["switch_log"][0]["email"], "a@example.com")
        self.assertEqual(data["switch_log"][0]["ts"], 5)

    def test_normalize_store_defaults_switch_log(self):
        data = agy._normalize_store({"version": 1, "active": None, "accounts": {}})
        self.assertEqual(data["switch_log"], [])


if __name__ == "__main__":
    unittest.main()
