#!/usr/bin/env python3
"""用量页逐请求明细：会话库 steps 时间戳 -> 首字/总耗时/速度，以及 token/成本/命中率。"""
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402

NOW = time.time()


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
    return head + varint(len(val)) + val


def ts_body(sec: float) -> bytes:
    whole = int(sec)
    return pb(1, 0, whole) + pb(2, 0, int(round((sec - whole) * 1e9)))


def step_meta(start: float, end: float, persist: float) -> bytes:
    return (pb(1, 2, ts_body(start)) + pb(6, 2, ts_body(end)) +
            pb(7, 2, ts_body(persist)) + pb(8, 2, ts_body(persist)))


def gen_record(model: str, inp: int, out: int, cached: int, thoughts: int,
               ts: float, last_step: int) -> bytes:
    usage = pb(2, 0, inp) + pb(3, 0, out) + pb(5, 0, cached) + pb(9, 0, thoughts)
    clock = pb(4, 2, pb(1, 0, int(ts)))
    meta = pb(20, 2, pb(1, 2, b"last_step_index") + pb(2, 2, str(last_step).encode()))
    record = pb(19, 2, model.encode()) + pb(4, 2, usage) + pb(9, 2, clock) + meta
    return pb(1, 2, record) + pb(2, 2, varint(last_step + 1))


def build_db(path: Path, events) -> None:
    con = sqlite3.connect(str(path))
    try:
        con.execute("CREATE TABLE gen_metadata(idx INTEGER, data BLOB, size INTEGER)")
        con.execute("CREATE TABLE steps(idx INTEGER, metadata BLOB)")
        con.execute("CREATE TABLE trajectory_metadata_blob(data BLOB)")
        for i, (model, inp, out, cached, thoughts, start, dur) in enumerate(events):
            data = gen_record(model, inp, out, cached, thoughts, start, i - 1)
            con.execute("INSERT INTO gen_metadata(idx, data, size) VALUES (?,?,?)",
                        (i, data, len(data)))
            con.execute("INSERT INTO steps(idx, metadata) VALUES (?,?)",
                        (i, step_meta(start, start + dur, start + dur + 0.2)))
        con.commit()
    finally:
        con.close()


class UsageEventsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-switch-usage-events-"))
        self._orig = {"dirs": agy._agy_conv_dirs, "disk": agy._USAGE_DISK,
                      "cache": agy.USAGE_CACHE_FILE}
        agy._agy_conv_dirs = lambda: [str(self.tmp)]
        agy.USAGE_CACHE_FILE = self.tmp / "usage-cache.json"
        agy._USAGE_DISK = {"loaded": True, "dirty": False}
        agy._AGY_USAGE_FILE_CACHE = {}
        agy._AGY_USAGE_AGG.clear()

    def tearDown(self):
        agy._agy_conv_dirs = self._orig["dirs"]
        agy._USAGE_DISK = self._orig["disk"]
        agy.USAGE_CACHE_FILE = self._orig["cache"]
        agy._AGY_USAGE_FILE_CACHE = {}
        agy._AGY_USAGE_AGG.clear()

    def test_events_carry_tokens_cost_and_step_timing(self):
        t0 = NOW - 600
        build_db(self.tmp / "aaaaaaaa-1111-4111-8111-111111111111.db", [
            ("gemini-4-neon", 1000, 200, 8000, 100, t0, 5.0),
            ("claude-opus-5-5-high", 2000, 400, 12000, 50, t0 + 6.5, 20.0),
        ])
        ev = agy.agy_token_events(days=1, limit=600)
        rows = ev["rows"]
        self.assertEqual(len(rows), 2)
        newest, older = rows
        self.assertEqual(newest["model"], "claude-opus-5-5-high")
        self.assertEqual(newest["input"], 2000)
        self.assertEqual(newest["output"], 400)
        self.assertEqual(newest["cached"], 12000)
        self.assertAlmostEqual(newest["hit_rate"], round(12000 / 14000 * 100, 1))
        self.assertGreater(newest["cost"], 0)
        self.assertIn(newest["dur"], (20, 21))                  # 时间戳是整秒
        self.assertIn(newest["gap"], (1, 2))                    # 6.5 - 5.2，整秒截断
        self.assertAlmostEqual(newest["speed"], round((400 + 50) / newest["dur"]), delta=1)
        self.assertIsNone(older["gap"])                         # 第一条没有上一条落盘
        self.assertIn(older["dur"], (5, 6))

    def test_days_filter_and_model_performance(self):
        t0 = NOW - 600
        build_db(self.tmp / "bbbbbbbb-2222-4222-8222-222222222222.db", [
            ("gemini-4-neon", 1000, 200, 8000, 100, t0, 5.0),
            ("gemini-4-neon", 1100, 210, 8100, 110, t0 + 10, 5.0),
        ])
        build_db(self.tmp / "cccccccc-3333-4333-8333-333333333333.db", [
            ("gemini-4-carbon", 10, 10, 10, 0, NOW - 40 * 86400, 3.0),
        ])
        ev = agy.agy_token_events(days=1, limit=600)
        self.assertTrue(all(r["ts"] >= NOW - 86400 for r in ev["rows"]))
        perf = agy._model_performance(ev["rows"])
        self.assertEqual(perf[0]["model"], "gemini-4-neon")
        self.assertEqual(perf[0]["samples"], 2)
        self.assertGreater(perf[0]["p50_tps"], 0)

    def test_helpers_and_broken_db(self):
        self.assertEqual(agy._step_timing(b""), {})
        self.assertIsNone(agy._gen_last_step(b""))
        broken = self.tmp / "broken.db"
        broken.write_bytes(b"not a sqlite database")
        self.assertFalse(agy._load_agy_conv_usage(str(broken)))
        self.assertFalse(agy._load_agy_conv_usage(str(self.tmp / "missing.db")))
        empty = self.tmp / "empty.db"
        con = sqlite3.connect(str(empty))
        con.execute("CREATE TABLE gen_metadata(idx INTEGER, data BLOB, size INTEGER)")
        con.commit()
        con.close()
        self.assertIsNone(agy._load_agy_conv_usage(str(empty)))


if __name__ == "__main__":
    unittest.main()
