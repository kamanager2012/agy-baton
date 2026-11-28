#!/usr/bin/env python3
"""请求日志：逐请求解析（token/成本/缓存命中/首字/总耗时）与 API 载荷。"""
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
        con.execute("INSERT INTO trajectory_metadata_blob(data) VALUES (?)",
                    (b"\x12#file:///home/demo/projects/alpha",))
        con.commit()
    finally:
        con.close()


class RequestLogTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-switch-reqlog-"))
        self._orig_dirs = agy._agy_conv_dirs
        agy._agy_conv_dirs = lambda: [str(self.tmp)]
        agy._REQ_FILE_CACHE = {}

    def tearDown(self):
        agy._agy_conv_dirs = self._orig_dirs
        agy._REQ_FILE_CACHE = {}

    def test_rows_tokens_timing_and_stats(self):
        t0 = NOW - 600
        build_db(self.tmp / "aaaaaaaa-1111-4111-8111-111111111111.db", [
            ("gemini-4-neon", 1000, 200, 8000, 100, t0, 5.0),
            ("claude-opus-5-5-high", 2000, 400, 12000, 50, t0 + 6.5, 20.0),
        ])
        out = agy.agy_request_log(days=1, page=1, size=50)
        self.assertEqual(out["total"], 2)
        self.assertEqual(len(out["rows"]), 2)
        self.assertEqual(out["models"], ["claude-opus-5-5-high", "gemini-4-neon"])
        labels = {m["id"]: m["label"] for m in out["model_options"]}
        self.assertEqual(labels["gemini-4-neon"], agy.model_label("gemini-4-neon"))
        newest, older = out["rows"]
        self.assertEqual(newest["model"], "claude-opus-5-5-high")
        self.assertEqual(newest["input"], 2000)
        self.assertEqual(newest["output"], 400)
        self.assertEqual(newest["cached"], 12000)
        self.assertAlmostEqual(newest["hit_rate"], round(12000 / 14000 * 100, 1))
        self.assertAlmostEqual(newest["total"], 20.2, places=1)
        self.assertAlmostEqual(newest["ttft"], 1.3, places=1)   # 6.5 - 5.2
        self.assertAlmostEqual(newest["speed"], round((400 + 50) / 20.2, 1), places=1)
        self.assertGreater(newest["cost"], 0)
        self.assertEqual(newest["conv"], "aaaaaaaa-1111-4111-8111-111111111111")
        self.assertEqual(newest["project"], "/home/demo/projects/alpha")
        self.assertEqual(older["model"], "gemini-4-neon")
        self.assertIsNone(older["ttft"])                        # 第一条没有上一条
        st = out["stats"]
        self.assertEqual(st["today"], 2)
        self.assertEqual(st["week"], 2)
        self.assertGreater(st["cost"], 0)

    def test_model_filter_paging_and_days(self):
        t0 = NOW - 600
        build_db(self.tmp / "bbbbbbbb-2222-4222-8222-222222222222.db", [
            ("gemini-4-neon", 1000, 200, 8000, 100, t0, 5.0),
            ("gemini-4-neon", 1100, 210, 8100, 110, t0 + 10, 5.0),
            ("claude-opus-5-5-high", 2000, 400, 12000, 50, t0 + 30, 5.0),
        ])
        page1 = agy.agy_request_log(days=1, page=1, size=2)
        page2 = agy.agy_request_log(days=1, page=2, size=2)
        self.assertEqual(page1["total"], 3)
        self.assertEqual(page1["pages"], 2)
        self.assertEqual(len(page1["rows"]), 2)
        self.assertEqual(len(page2["rows"]), 1)
        filtered = agy.agy_request_log(days=1, page=1, size=10, model="gemini-4-neon")
        self.assertEqual(filtered["total"], 2)
        self.assertTrue(all(r["model"] == "gemini-4-neon" for r in filtered["rows"]))

        old = self.tmp / "cccccccc-3333-4333-8333-333333333333.db"
        build_db(old, [("gemini-4-carbon", 10, 10, 10, 0, NOW - 40 * 86400, 3.0)])
        self.assertEqual(agy.agy_request_log(days=1, page=1, size=10)["total"], 3)
        self.assertEqual(agy.agy_request_log(days=0, page=1, size=10)["total"], 4)

    def test_broken_db_does_not_crash(self):
        (self.tmp / "broken.db").write_bytes(b"not a sqlite database")
        out = agy.agy_request_log(days=0, page=1, size=50)
        self.assertEqual(out["total"], 0)
        self.assertEqual(out["rows"], [])

    def test_helpers_tolerate_empty_metadata(self):
        self.assertEqual(agy._step_timing(b""), {})
        self.assertIsNone(agy._gen_last_step(b""))
        self.assertFalse(agy._load_agy_conv_requests(str(self.tmp / "missing.db")))


if __name__ == "__main__":
    unittest.main()
