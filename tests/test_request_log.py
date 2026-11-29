#!/usr/bin/env python3
"""请求日志（逐请求）：transcript token + 原生库毫秒级首字/耗时。

数据源与 cc-switch 的 `session_usage_agy` 相同：
- brain/<会话>/.system_generated/logs/transcript_full.jsonl：input_tokens（新增输入）、
  cache_read_tokens（缓存命中）、output_tokens、created_at；
- conversations/<会话>.db：steps.metadata 字段 20 引用 gen_metadata，字段 11/12 是
  google.protobuf.Duration 的首字与流式耗时，字段 19/21 是模型 id/显示名。
"""
import json
import sqlite3
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402

# 固定在“今天中午”，避免 00:00 附近跑测试时 NOW-600 落到昨天，
# 导致 stats["today"] 的断言在午夜前后随机失败。
NOW = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0).timestamp()


def varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def pb(field: int, wire: int, val) -> bytes:
    head = varint(field << 3 | wire)
    if wire == 0:
        return head + varint(int(val))
    if isinstance(val, str):
        val = val.encode()
    return head + varint(len(val)) + val


def duration_msg(ms: int) -> bytes:
    return pb(1, 0, ms // 1000) + pb(2, 0, (ms % 1000) * 1_000_000)


def gen_data(model: str, first_ms: int, stream_ms: int) -> bytes:
    payload = (pb(11, 2, duration_msg(first_ms)) + pb(12, 2, duration_msg(stream_ms)) +
               pb(19, 2, model) + pb(21, 2, model.replace("-", " ").title()))
    return pb(1, 2, payload)


def step_meta(step: int, gen: int) -> bytes:
    ref = pb(2, 0, step) + pb(3, 0, gen)
    start = NOW - 900 + step
    timing = pb(1, 2, pb(1, 0, int(start)) + pb(2, 0, 0))
    return timing + pb(20, 2, ref)


def build_case(root: Path, conv: str, rows) -> None:
    """rows: (step, created_ts, inp, out, cached, model, first_ms, stream_ms)"""
    conv_dir = root / "conversations"
    conv_dir.mkdir(parents=True, exist_ok=True)
    logs = root / "brain" / conv / ".system_generated" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    lines = []
    con = sqlite3.connect(str(conv_dir / (conv + ".db")))
    try:
        con.execute("CREATE TABLE gen_metadata(idx INTEGER, data BLOB, size INTEGER)")
        con.execute("CREATE TABLE steps(idx INTEGER, step_type INTEGER, metadata BLOB)")
        for step, ts, inp, out, cached, model, first_ms, stream_ms in rows:
            created = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))
            lines.append(json.dumps({
                "step_index": step, "source": "MODEL", "type": "PLANNER_RESPONSE",
                "status": "DONE", "created_at": created,
                "input_tokens": inp, "output_tokens": out,
                "cache_read_tokens": cached,
            }))
            data = gen_data(model, first_ms, stream_ms)
            con.execute("INSERT INTO gen_metadata VALUES (?,?,?)", (step, data, len(data)))
            con.execute("INSERT INTO steps VALUES (?,?,?)", (step, 15, step_meta(step, step)))
        con.commit()
    finally:
        con.close()
    (logs / "transcript_full.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


class RequestLogTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-switch-reqlog-"))
        self.root = self.tmp / "antigravity-cli"
        self.conv_dir = self.root / "conversations"
        self.conv_dir.mkdir(parents=True)
        self._orig = agy._agy_conv_dirs
        agy._agy_conv_dirs = lambda: [str(self.conv_dir)]
        agy._REQ_FILE_CACHE = {}

    def tearDown(self):
        agy._agy_conv_dirs = self._orig
        agy._REQ_FILE_CACHE = {}

    def test_rows_tokens_cost_and_exact_timing(self):
        build_case(self.root, "aaaaaaaa-1111-4111-8111-111111111111", [
            (0, NOW - 600, 1000, 100, 8000, "gemini-4-neon", 2500, 1800),
            (1, NOW - 590, 2000, 400, 12000, "claude-opus-5-5-high", 4000, 3000),
        ])
        out = agy.agy_request_log(days=1, page=1, size=50)
        self.assertEqual(out["total"], 2)
        newest, older = out["rows"]
        self.assertEqual(newest["model"], "claude-opus-5-5-high")
        self.assertEqual(newest["model_label"], agy.model_label("claude-opus-5-5-high"))
        self.assertEqual((newest["input"], newest["output"], newest["cached"]), (2000, 400, 12000))
        self.assertAlmostEqual(newest["hit_rate"], round(12000 / 14000 * 100.0, 1))
        self.assertGreater(newest["cost"], 0)
        self.assertEqual(newest["first"], 4000)
        self.assertEqual(newest["total"], 7000)
        self.assertAlmostEqual(newest["speed"], round(400 / 7.0, 1), delta=1)
        self.assertEqual(newest["conv"], "aaaaaaaa-1111-4111-8111-111111111111")
        self.assertEqual(newest["request_id"],
                         "agy:aaaaaaaa-1111-4111-8111-111111111111:1")
        self.assertEqual(newest["status"], 200)
        self.assertEqual(newest["cache_write"], 0)
        self.assertEqual(newest["request_model"], agy.model_label(newest["model"]))
        parts = newest["input_cost"] + newest["output_cost"] + newest["read_cost"] + newest["write_cost"]
        self.assertAlmostEqual(parts, newest["cost"], places=5)
        self.assertEqual((older["first"], older["total"]), (2500, 4300))
        self.assertIsNone(older["speed"])            # 输出不足 200 token 不估速度
        self.assertEqual(out["provider_stats"][0]["provider"], "Antigravity · 会话日志")
        self.assertEqual(out["provider_stats"][0]["requests"], 2)
        self.assertEqual(out["stats"]["today"], 2)
        self.assertEqual(out["stats"]["suppliers"], 1)
        self.assertEqual(len(out["model_stats"]), 2)
        self.assertEqual(sorted(out["models"]), ["claude-opus-5-5-high", "gemini-4-neon"])

    def test_speed_requires_200_tokens_and_1_second(self):
        build_case(self.root, "bbbbbbbb-2222-4222-8222-222222222222", [
            (0, NOW - 300, 10, 250, 0, "gemini-4-neon", 300, 500),      # 共 0.8s：不估
            (1, NOW - 280, 10, 199, 0, "gemini-4-neon", 1200, 5000),    # 输出不足 200：不估
            (2, NOW - 260, 10, 300, 0, "gemini-4-neon", 1000, 4000),    # 5s：估 60 tok/s
        ])
        rows = agy.agy_request_log(days=1, page=1, size=10)["rows"]
        by_total = {r["total"]: r for r in rows}
        self.assertIsNone(by_total[800]["speed"])
        self.assertIsNone(by_total[6200]["speed"])
        self.assertAlmostEqual(by_total[5000]["speed"], 60.0, delta=0.2)

    def test_model_filter_paging_and_days(self):
        build_case(self.root, "cccccccc-3333-4333-8333-333333333333", [
            (0, NOW - 600, 1000, 300, 8000, "gemini-4-neon", 2000, 3000),
            (1, NOW - 580, 1100, 310, 8100, "gemini-4-neon", 2000, 3000),
            (2, NOW - 540, 2000, 400, 12000, "claude-opus-5-5-high", 2000, 3000),
        ])
        build_case(self.root, "dddddddd-4444-4444-8444-444444444444", [
            (0, NOW - 40 * 86400, 10, 10, 10, "gemini-4-carbon", 1000, 2000),
        ])
        page1 = agy.agy_request_log(days=1, page=1, size=2)
        page2 = agy.agy_request_log(days=1, page=2, size=2)
        self.assertEqual((page1["total"], page1["pages"]), (3, 2))
        self.assertEqual((len(page1["rows"]), len(page2["rows"])), (2, 1))
        filtered = agy.agy_request_log(days=1, page=1, size=10, model="gemini-4-neon")
        self.assertEqual(filtered["total"], 2)
        self.assertTrue(all(r["model"] == "gemini-4-neon" for r in filtered["rows"]))
        self.assertEqual(agy.agy_request_log(days=1, page=1, size=10)["total"], 3)
        everything = agy.agy_request_log(days=0, page=1, size=10)
        self.assertEqual(everything["total"], 4)
        self.assertEqual(len(everything["model_stats"]), 3)

    def test_status_is_recorded_as_200(self):
        # 会话日志导入的行和 cc-switch 一样记成 200，状态码列/筛选才有值。
        build_case(self.root, "eeeeeeee-5555-4555-8555-555555555555", [
            (0, NOW - 120, 100, 300, 400, "gemini-4-neon", 1000, 2000),
        ])
        out = agy.agy_request_log(days=1, page=1, size=10, status=200)
        self.assertEqual(out["total"], 1)
        self.assertEqual(out["status"], 200)
        self.assertEqual(out["status_options"], [200])
        self.assertEqual(out["rows"][0]["status"], 200)
        self.assertEqual(agy.agy_request_log(days=1, page=1, size=10, status=500)["total"], 0)

    def test_account_attribution_from_switch_timeline(self):
        build_case(self.root, "ffffffff-6666-4666-8666-666666666666", [
            (0, NOW - 600, 1000, 300, 8000, "gemini-4-neon", 2000, 3000),
            (1, NOW - 300, 1000, 300, 8000, "gemini-4-neon", 2000, 3000),
        ])
        timeline = [{"ts": int(NOW - 700), "email": "old@example.com"},
                    {"ts": int(NOW - 450), "email": "new@example.com"}]
        out = agy.agy_request_log(days=1, page=1, size=10, switch_log=timeline)
        self.assertEqual([r["account"] for r in out["rows"]],
                         ["new@example.com", "old@example.com"])
        self.assertEqual(out["account"], "")
        self.assertEqual([(a["email"], a["count"]) for a in out["account_options"]],
                         [("new@example.com", 1), ("old@example.com", 1)])
        only_new = agy.agy_request_log(days=1, page=1, size=10, account="new@example.com",
                                       switch_log=timeline)
        self.assertEqual(only_new["total"], 1)
        self.assertEqual(only_new["rows"][0]["account"], "new@example.com")
        # 没有切号历史时不伪造归属
        plain = agy.agy_request_log(days=1, page=1, size=10)
        self.assertEqual(plain["account_options"], [])
        self.assertTrue(all(r["account"] == "" for r in plain["rows"]))

    def test_missing_transcript_and_db_fallback(self):
        out = agy.agy_request_log(days=0, page=1, size=10)
        self.assertEqual((out["total"], out["rows"]), (0, []))
        self.assertFalse(agy._load_agy_conv_requests(str(self.conv_dir / "missing.db")))
        # 原生库读不出（空 sqlite）：token 仍有行，模型与首字/总耗时未知
        conv = "eeeeeeee-5555-4555-8555-555555555555"
        logs = self.root / "brain" / conv / ".system_generated" / "logs"
        logs.mkdir(parents=True)
        (logs / "transcript_full.jsonl").write_text(json.dumps({
            "step_index": 0, "type": "PLANNER_RESPONSE", "status": "DONE",
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 60)),
            "input_tokens": 100, "output_tokens": 50, "cache_read_tokens": 10,
        }) + "\n", encoding="utf-8")
        sqlite3.connect(str(self.conv_dir / (conv + ".db"))).close()
        rows = agy.agy_request_log(days=1, page=1, size=10)["rows"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["model"], "")
        self.assertIsNone(rows[0]["first"])
        self.assertIsNone(rows[0]["total"])
        self.assertIsNone(rows[0]["speed"])

    def test_helpers(self):
        self.assertEqual(agy._req_duration_ms(duration_msg(1234)), 1234)
        self.assertIsNone(agy._req_duration_ms(b""))
        ref = pb(2, 0, 7) + pb(3, 0, 42)
        self.assertEqual(agy._req_step_generation(pb(20, 2, ref)), 42)
        self.assertEqual(agy._req_step_generation(pb(20, 2, pb(2, 0, 7))), 0)
        self.assertIsNone(agy._req_step_generation(b""))
        model, first, total = agy._req_generation(gen_data("gemini-4-neon", 1200, 3400))
        self.assertEqual((model, first, total), ("gemini-4-neon", 1200, 4600))
        self.assertEqual(agy._req_model_id_of("Gemini 3.8 Flash (High)"), "gemini-3.8-flash-high")
        self.assertEqual(agy._req_model_id_of("gemini-3.8-flash"), "gemini-3.8-flash")


if __name__ == "__main__":
    unittest.main()
