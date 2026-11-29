#!/usr/bin/env python3
"""观测：请求计数、延迟分位、守夜状态进入 /api/health。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


class MetricsTest(unittest.TestCase):
    def setUp(self):
        agy._METRICS["requests"].clear()
        agy._METRICS["latency"].clear()
        agy._METRICS["watch"].clear()

    def test_request_counting_and_latency(self):
        agy._record_request(200, 3.14)
        agy._record_request(200, 10.0)
        agy._record_request(500, 7.5)
        m = agy._http_metrics()
        self.assertEqual(m["requests_total"], 3)
        self.assertEqual(m["requests"]["200"], 2)
        self.assertEqual(m["requests"]["500"], 1)
        self.assertEqual(m["latency_ms"]["max"], 10.0)
        self.assertEqual(m["latency_ms"]["samples"], 3)

    def test_percentile(self):
        self.assertIsNone(agy._percentile([], 0.5))
        self.assertEqual(agy._percentile([1, 2, 3, 4], 0.5), 3)   # round(1.5) -> 2 -> 值 3
        self.assertEqual(agy._percentile([5], 0.95), 5)

    def test_health_payload_carries_http_metrics(self):
        agy._record_request(200, 1.0)
        payload = agy.health_payload()
        self.assertGreaterEqual(payload["http"]["requests_total"], 1)
        self.assertIn("watch", payload["http"])


class MetricHonestyTest(unittest.TestCase):
    def test_request_aggregate_success_rate_is_unknown(self):
        rows = [{"cost": 0.01, "input": 10, "output": 5, "cached": 0,
                 "speed": None, "first": None, "total": None, "model": "m"}]
        agg = agy._req_aggregate(rows)
        self.assertIsNone(agg["success_rate"])
        self.assertEqual(agg["success_rate_scope"], "unavailable")
        self.assertIn("无法统计", agg["success_rate_note"])

    def test_calls_success_rate_scope_and_denominator(self):
        base = {"ts": agy.now(), "account": "a@example.com", "session": "s", "model": "m"}
        calls = [dict(base, failed=False, generate=True) for _ in range(10)]
        calls += [dict(base, failed=True, generate=True) for _ in range(2)]
        calls += [dict(base, failed=True, generate=False) for _ in range(10)]
        totals = agy._calls_stats(calls, days=7)["totals"]
        self.assertEqual(totals["generate"], 10)
        self.assertEqual(totals["gen_failed"], 2)
        self.assertEqual(totals["failed"], 12)      # 含 10 次非生成失败
        self.assertEqual(totals["success_rate"], 83.3)
        self.assertEqual(totals["success_rate_scope"], "generate")
        self.assertIn("gen_failed", totals["success_rate_note"])


if __name__ == "__main__":
    unittest.main()
