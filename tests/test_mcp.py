#!/usr/bin/env python3
"""MCP 控制面：工具定义、账号列表、切号预览不落盘。"""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


def quota(gem: float, cla: float) -> dict:
    return {"plan": "Google AI Pro", "groups": [
        {"name": "Gemini", "family": "gemini", "buckets": [
            {"id": "gemini-5h", "label": "Gemini 5 小时", "remaining": gem, "reset_in": "4h"},
            {"id": "gemini-weekly", "label": "Gemini 每周", "remaining": gem}]},
        {"name": "Claude", "family": "claude", "buckets": [
            {"id": "3p-5h", "label": "Claude 5 小时", "remaining": cla},
            {"id": "3p-weekly", "label": "Claude 每周", "remaining": cla}]},
    ], "models": [{"label": "Gemini 4 Carbon (High)", "remaining": 1.0},
                  {"label": "Claude Opus 5.5 (High)", "remaining": 0.5}]}


class McpTest(unittest.TestCase):
    def setUp(self):
        self.store = {"accounts": {
            "a1": {"id": "a1", "email": "a1@example.com"},
            "a2": {"id": "a2", "email": "a2@example.com", "priority": 10},
        }}
        self.quotas = {"a1": quota(0.9, 0.4), "a2": quota(0.8, 0.4)}

    def call(self, name, args):
        return agy._mcp_call(name, args, store=self.store,
                             quotas=self.quotas, live_email="a1@example.com")

    def test_tool_defs(self):
        names = [t["name"] for t in agy._mcp_tool_defs()]
        self.assertEqual(names, ["agy_status", "agy_accounts", "agy_recommend",
                                 "agy_quota", "agy_switch", "agy_usage"])
        sw = [t for t in agy._mcp_tool_defs() if t["name"] == "agy_switch"][0]
        self.assertIn("account", sw["inputSchema"]["required"])
        self.assertIn("confirm", sw["inputSchema"]["properties"])

    def test_accounts_lists_quota_and_live(self):
        text, err = self.call("agy_accounts", {})
        self.assertFalse(err)
        self.assertIn("a1@example.com", text)
        self.assertIn("90%", text)
        self.assertIn("当前", text)

    def test_quota_detail(self):
        text, err = self.call("agy_quota", {"account": "a2", "models": 1})
        self.assertFalse(err)
        self.assertIn("Gemini 5 小时", text)
        self.assertIn("Claude 每周", text)
        self.assertIn("前 1 个，共 2", text)

    def test_switch_preview_does_not_mutate(self):
        before = copy.deepcopy(self.store)
        text, err = self.call("agy_switch", {"account": "a2"})
        self.assertFalse(err)
        self.assertIn("confirm=true", text)
        self.assertIn("a1@example.com", text)
        self.assertEqual(self.store, before)          # 预览不写库

    def test_recommend_and_unknown_tool(self):
        text, err = self.call("agy_recommend", {})
        self.assertFalse(err)
        self.assertIn("a1@example.com", text)          # 同档内 a2 优先级更高，但余量不同档
        text, err = self.call("nope", {})
        self.assertTrue(err)


if __name__ == "__main__":
    unittest.main()
