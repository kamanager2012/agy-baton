#!/usr/bin/env python3
"""滚动 24 小时聚合：只算窗口内的逐次生成，按小时分桶，成本/缓存节省按模型单价。"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


class UsageHoursTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-switch-hours-"))
        (self.tmp / "conv.db").write_bytes(b"")
        self._orig = {"dirs": agy._agy_conv_dirs, "load": agy._load_agy_conv_usage,
                      "cache": agy.USAGE_CACHE_FILE}
        t = agy.now()
        # 事件元组和真实解析器 _load_agy_conv_usage 一致：6 个统计字段 + 总耗时 + 首字。
        # 回归：以前这里按 7 元组解包，真实数据是 8 元组，/api/usage?hours=24 直接 500。
        events = [
            # 窗口内：1M 输入 + 2M 缓存读，gemini 价 1.5 / 0.15
            (t - 7200, "gemini-4-neon", 1_000_000, 0, 2_000_000, 0, 5000, 1200),
            # 窗口内另一小时：0.5M 输出
            (t - 10800, "gemini-4-neon", 0, 500_000, 0, 0, 3000, 800),
            # 窗口外（30 小时前）
            (t - 30 * 3600, "gemini-4-neon", 9_000_000, 0, 0, 0, None, None),
        ]
        agy._agy_conv_dirs = lambda: [str(self.tmp)]
        agy._load_agy_conv_usage = lambda path: {"days": {}, "events": events}
        agy.USAGE_CACHE_FILE = self.tmp / "usage-cache.json"
        agy._USAGE_DISK.update({"loaded": False, "dirty": False})
        agy._AGY_USAGE_FILE_CACHE = {}
        agy._AGY_USAGE_AGG.clear()

    def tearDown(self):
        agy._agy_conv_dirs = self._orig["dirs"]
        agy._load_agy_conv_usage = self._orig["load"]
        agy.USAGE_CACHE_FILE = self._orig["cache"]
        agy._USAGE_DISK.update({"loaded": False, "dirty": False})
        agy._AGY_USAGE_FILE_CACHE = {}
        agy._AGY_USAGE_AGG.clear()

    def test_rolling_window_and_buckets(self):
        p = agy.agy_token_usage_hours(24)
        self.assertEqual(p["hours"], 24)
        self.assertEqual(len(p["day_labels"]), 24)          # 每小时一个桶
        self.assertEqual(p["totals"]["in"], 1_000_000)
        self.assertEqual(p["totals"]["cached"], 2_000_000)
        self.assertEqual(p["totals"]["out"], 500_000)
        self.assertEqual(p["totals"]["runs"], 2)            # 30 小时前那条不算
        # 1M*1.5 + 2M*0.15 + 0.5M*9
        self.assertAlmostEqual(p["totals"]["cost"], 1.5 + 0.3 + 4.5, places=2)
        self.assertAlmostEqual(p["totals"]["saved"], 2.0 * (1.5 - 0.15), places=2)
        # 只有两个桶有数据
        active = [k for k, v in p["days_data"].items()
                  if v["in"] + v["cached"] + v["out"] + v["thoughts"] > 0]
        self.assertEqual(len(active), 2)


    def test_hourly_performance_uses_selected_window(self):
        now = agy.now()
        rows = [
            {"ts": int(now - 3600), "model": "m1", "speed": 20, "dur": 2},
            {"ts": int(now - 30 * 3600), "model": "m1", "speed": 99, "dur": 9},
        ]
        stats = {"accounts": {}, "days": [], "totals": {}, "days_global": {}}
        with mock.patch.object(agy, "_all_calls", return_value=[]), \
             mock.patch.object(agy, "_calls_stats", return_value=stats), \
             mock.patch.object(agy, "quota_history_trend", return_value={}), \
             mock.patch.object(agy, "agy_token_usage_hours", return_value={"totals": {"runs": 1}}), \
             mock.patch.object(agy, "agy_token_events", return_value={
                 "rows": rows, "performance": [{"model": "m1", "samples": 2}]}):
            payload = agy.usage_payload(agy.empty_store(), {}, hours=6)
        self.assertEqual(payload["events"]["performance"][0]["samples"], 1)
        self.assertEqual(payload["events"]["performance"][0]["p50_tps"], 20.0)


if __name__ == "__main__":
    unittest.main()
