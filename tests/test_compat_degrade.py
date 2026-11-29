#!/usr/bin/env python3
"""兼容性降级：agy 数据格式变化/文件损坏时，单份失败只跳过并计数，不拖垮整页。"""
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402

NOW = time.time()
CONV = "aaaaaaaa-1111-4111-8111-111111111111"
CONV2 = "bbbbbbbb-2222-4222-8222-222222222222"


def fake_row(ts: float) -> dict:
    return {
        "ts": int(ts), "request_id": "agy:%s:0" % CONV, "status": 200,
        "model": "gemini-4-neon", "model_label": agy.model_label("gemini-4-neon"),
        "request_model": "", "input": 1000, "output": 300, "cached": 500,
        "cache_write": 0, "cost": 0.0, "input_cost": 0.0, "output_cost": 0.0,
        "read_cost": 0.0, "write_cost": 0.0, "hit_rate": 33.3,
        "speed": 10.0, "first": 1000, "total": 2000, "conv": CONV, "step": 0,
        "project": "",
    }


class RequestLogDegradeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-switch-compat-"))
        self.conv_dir = self.tmp / "conversations"
        self.conv_dir.mkdir()
        (self.conv_dir / (CONV + ".db")).write_bytes(b"not a sqlite database")
        (self.conv_dir / (CONV2 + ".db")).write_bytes(b"x")
        self._orig_dirs = agy._agy_conv_dirs
        self._orig_load = agy._load_agy_conv_requests
        agy._agy_conv_dirs = lambda: [str(self.conv_dir)]
        agy._REQ_FILE_CACHE = {}

    def tearDown(self):
        agy._agy_conv_dirs = self._orig_dirs
        agy._load_agy_conv_requests = self._orig_load
        agy._REQ_FILE_CACHE = {}

    def test_corrupt_conversation_db_does_not_500(self):
        # transcript 正常、原生库是坏文件：token 行仍返回，模型/耗时降级为空
        logs = self.tmp / "brain" / CONV / ".system_generated" / "logs"
        logs.mkdir(parents=True)
        (logs / "transcript_full.jsonl").write_text(json.dumps({
            "step_index": 0, "type": "PLANNER_RESPONSE", "status": "DONE",
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 60)),
            "input_tokens": 100, "output_tokens": 50, "cache_read_tokens": 10,
        }) + "\n" + "{broken json\n", encoding="utf-8")
        out = agy.agy_request_log(days=1, page=1, size=10)
        self.assertTrue(out["ok"])
        self.assertEqual(out["skipped_files"], 0)      # 坏库被 sqlite 层吃掉，不算整份失败
        self.assertEqual(len(out["rows"]), 1)
        self.assertIsNone(out["rows"][0]["first"])

    def test_one_broken_file_is_counted_others_kept(self):
        real = fake_row(NOW - 120)
        calls = {"n": 0}

        def fake_load(path):
            calls["n"] += 1
            if CONV2 in path:
                raise ValueError("agy 又改字段了")
            return [dict(real)]

        agy._load_agy_conv_requests = fake_load
        out = agy.agy_request_log(days=1, page=1, size=10)
        self.assertEqual(out["skipped_files"], 1)
        self.assertEqual(out["warnings"]["skipped_files"], 1)
        self.assertEqual(out["total"], 1)
        self.assertEqual(out["rows"][0]["model"], "gemini-4-neon")
        self.assertEqual(calls["n"], 2)

    def test_no_warning_when_all_files_ok(self):
        agy._load_agy_conv_requests = lambda path: []
        out = agy.agy_request_log(days=1, page=1, size=10)
        self.assertEqual(out["skipped_files"], 0)
        self.assertEqual(out["warnings"], {})


class UsageDegradeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-switch-compat-usage-"))
        for name in (CONV + ".db", CONV2 + ".db"):
            (self.tmp / name).write_bytes(b"x")
        self._orig = (agy._agy_conv_dirs, agy._load_agy_conv_usage)
        agy._agy_conv_dirs = lambda: [str(self.tmp)]
        agy._AGY_USAGE_FILE_CACHE = {}
        agy._AGY_USAGE_AGG.clear()
        agy._USAGE_DISK.update({"loaded": True, "dirty": False})

    def tearDown(self):
        agy._agy_conv_dirs, agy._load_agy_conv_usage = self._orig
        agy._AGY_USAGE_FILE_CACHE = {}
        agy._AGY_USAGE_AGG.clear()

    def test_one_usage_file_raises_others_still_aggregate(self):
        def fake_load(path):
            if CONV2 in path:
                raise IndexError("schema drift")
            ts = NOW - 3600
            return {"days": {time.strftime("%Y-%m-%d", time.localtime(ts)): {
                "in": 100, "out": 50, "cached": 10, "thoughts": 0,
                "models": {"gemini-4-neon": {"in": 100, "out": 50, "cached": 10,
                                             "thoughts": 0, "runs": 1}},
                "hours": [0] * 24}}, "events": []}

        agy._load_agy_conv_usage = fake_load
        with mock.patch.object(agy, "_usage_disk_save", lambda: None):
            out = agy.agy_token_usage(7, force=True)
        self.assertTrue(out["ok"])
        self.assertEqual(out["totals"]["in"], 100)
        self.assertEqual(agy._LAST_USAGE_STATS["files_failed"], 1)
        self.assertEqual(agy._LAST_USAGE_STATS["files_parsed"], 2)


if __name__ == "__main__":
    unittest.main()
