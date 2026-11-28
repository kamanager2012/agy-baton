#!/usr/bin/env python3
"""会话阅读器（conversations/<id>.db protobuf 解析）的回归测试，不访问网络。"""
from __future__ import annotations
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402

CID = "11111111-2222-3333-4444-555555555555"


def _varint(n: int) -> bytes:
    out = b""
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out += bytes([b | 0x80])
        else:
            out += bytes([b])
            return out


def pb(field: int, value) -> bytes:
    """编码一个 protobuf 字段（string/bytes → wt=2，int → wt=0）。"""
    if isinstance(value, int):
        return _varint(field << 3) + _varint(value)
    if isinstance(value, str):
        value = value.encode("utf-8")
    return _varint((field << 3) | 2) + _varint(len(value)) + value


def step_ts(sec: int, nano: int = 0) -> bytes:
    return pb(5, pb(1, pb(1, sec) + pb(2, nano)))


def user_payload(text: str) -> bytes:
    return step_ts(1795500000) + pb(19, pb(2, text))


def assistant_payload(text: str, tool: str = "", command: str = "") -> bytes:
    inner = pb(1, text)
    if tool:
        inner += pb(7, pb(2, tool) + pb(3, command))
    return step_ts(1795500001) + pb(20, inner)


def tool_result_payload(text: str, tool: str = "run_command") -> bytes:
    return step_ts(1795500002) + pb(5, pb(4, pb(2, tool))) + pb(140, pb(2, pb(1, text)))


def error_payload(text: str) -> bytes:
    return step_ts(1795500003) + pb(24, text)


class ConversationReaderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "conversations"
        self.dir.mkdir(parents=True)
        self._saved = (agy.CONVERSATION_DB, agy._agy_conv_dirs)
        agy.CONVERSATION_DB = Path(self.tmp.name) / "summaries.db"  # 不存在 → 摘要为空
        agy._agy_conv_dirs = lambda: [str(self.dir)]
        self._make_db()

    def tearDown(self):
        agy.CONVERSATION_DB, agy._agy_conv_dirs = self._saved
        self.tmp.cleanup()

    def _make_db(self):
        db = self.dir / (CID + ".db")
        con = sqlite3.connect(str(db))
        con.execute("CREATE TABLE steps (idx integer PRIMARY KEY, step_type integer, status integer, "
                    "metadata blob, step_payload blob, step_format integer)")
        rows = [
            (0, 14, user_payload("你好，看看工作区")),
            (1, 15, assistant_payload("先看看目录", tool="run_command", command='{"CommandLine":"ls"}')),
            (2, 132, tool_result_payload("Command output: a.txt b.txt")),
            (3, 15, assistant_payload("有两个文件")),
            (4, 17, error_payload("API error: quota")),
            (5, 101, b"\x08\x01"),  # 系统提醒，应忽略
        ]
        for idx, stype, payload in rows:
            con.execute("INSERT INTO steps (idx, step_type, status, metadata, step_payload, step_format) "
                        "VALUES (?, ?, 3, NULL, ?, 0)", (idx, stype, payload))
        con.commit()
        con.close()

    def test_parse_single_steps(self):
        cases = [
            (14, user_payload("hi"), "user", "hi"),
            (15, assistant_payload("答案"), "assistant", "答案"),
            (132, tool_result_payload("out"), "tool", "out"),
            (17, error_payload("boom"), "error", "boom"),
        ]
        for stype, payload, role, text in cases:
            item = agy._parse_conv_step(0, stype, payload)
            self.assertIsNotNone(item, stype)
            self.assertEqual(item["role"], role)
            self.assertEqual(item["text"], text)
            self.assertGreater(item["ts"], 0)

    def test_tool_fields(self):
        item = agy._parse_conv_step(1, 15, assistant_payload("去看", tool="run_command", command='{"CommandLine":"ls"}'))
        self.assertEqual(item["tool"], "run_command")
        self.assertIn("CommandLine", item["command"])

    def test_read_conversation_order_and_roles(self):
        data = agy.read_conversation(CID, limit=50)
        self.assertTrue(data["ok"], data)
        self.assertEqual([m["role"] for m in data["messages"]],
                         ["user", "assistant", "tool", "assistant", "error"])
        self.assertEqual(data["messages"][0]["text"], "你好，看看工作区")
        self.assertFalse(data["has_more"])
        self.assertEqual(data["steps_total"], 6)
        self.assertEqual(data["title"], "(无标题)")

    def test_read_conversation_pagination(self):
        full = agy.read_conversation(CID, limit=50)["messages"]
        newest = agy.read_conversation(CID, limit=10)
        self.assertEqual(newest["messages"], full)
        older = agy.read_conversation(CID, before=full[0]["idx"], limit=10)
        # before 指向第一条（idx 0）之前 → 没有更早的消息
        self.assertEqual(older["messages"], [])

    def test_bad_ids_rejected(self):
        self.assertIsNone(agy.conversation_db_path("../../etc/passwd"))
        self.assertIsNone(agy.conversation_db_path("not-a-uuid"))
        self.assertFalse(agy.read_conversation("no-such-db")["ok"])

    def test_dur_text(self):
        self.assertEqual(agy._dur_text(30), "30 秒")
        self.assertEqual(agy._dur_text(125), "2 分钟")
        self.assertEqual(agy._dur_text(3725), "1 小时 2 分")
        self.assertEqual(agy._dur_text(90000), "25 小时 0 分")
        self.assertEqual(agy._dur_text(200000), "2 天 7 小时")


if __name__ == "__main__":
    unittest.main(verbosity=2)
