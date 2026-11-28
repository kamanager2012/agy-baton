#!/usr/bin/env python3
"""额度消耗速度 / 耗尽时间估算：重置截断、样本不足、只在重置前会用完时提示。"""
import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


class QuotaBurnTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-switch-burn-"))
        self.path = self.tmp / "quota_history.jsonl"
        self._orig = agy.QUOTA_HISTORY_PATH
        agy.QUOTA_HISTORY_PATH = self.path
        agy._BURN_CACHE.update({"key": None, "ts": 0.0, "data": {}})

    def tearDown(self):
        agy.QUOTA_HISTORY_PATH = self._orig
        agy._BURN_CACHE.update({"key": None, "ts": 0.0, "data": {}})

    def _write(self, rows):
        with self.path.open("w", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row) + "\n")

    def test_rate_and_eta(self):
        t0 = agy.now() - 2 * 3600
        rows = [{"ts": t0 + i * 600, "id": "a1", "email": "a@example.com",
                 "buckets": {"gemini-5h": round(0.9 - i * 0.1, 3)}} for i in range(5)]
        self._write(rows)
        b = agy.quota_burn()["a1"]["gemini-5h"]
        self.assertEqual(b["samples"], 5)
        self.assertAlmostEqual(b["per_hour"], 60.0, places=1)   # 0.1/600s = 60 点/小时
        self.assertEqual(b["eta"], 3000)                        # 剩 0.5 / 速率

    def test_reset_truncates_series(self):
        t0 = agy.now() - 2 * 3600
        vals = [0.90, 0.80, 0.95, 0.85, 0.75]
        rows = [{"ts": t0 + i * 600, "id": "a1", "buckets": {"gemini-weekly": v}}
                for i, v in enumerate(vals)]
        self._write(rows)
        b = agy.quota_burn()["a1"]["gemini-weekly"]
        self.assertEqual(b["samples"], 3)                       # 回升前的两点被丢弃
        self.assertEqual(b["eta"], 4500)                        # 0.75 / (0.2/1200)

    def test_too_few_samples(self):
        t0 = agy.now() - 3600
        rows = [{"ts": t0 + i * 600, "id": "a1", "buckets": {"gemini-5h": 0.9 - i * 0.1}}
                for i in range(2)]
        self._write(rows)
        self.assertEqual(agy.quota_burn(), {})

    def test_annotate_only_when_runs_out_before_reset(self):
        t = agy.now()
        flat = [
            {"id": "soon", "reset": (datetime.fromtimestamp(t + 5 * 3600)).isoformat(timespec="seconds")},
            {"id": "later", "reset": (datetime.fromtimestamp(t + 3600)).isoformat(timespec="seconds")},
        ]
        rates = {"soon": {"eta": 3600, "per_hour": 12.0},
                 "later": {"eta": 2 * 3600, "per_hour": 8.0}}
        out = agy._annotate_burn(flat, rates)
        self.assertEqual(out[0]["burn_eta"], 3600)
        self.assertTrue(out[0]["burn_text"])
        self.assertEqual(out[0]["burn_short"], "1h")
        self.assertNotIn("burn_eta", out[1])                    # 先重置，不会耗尽


if __name__ == "__main__":
    unittest.main()
