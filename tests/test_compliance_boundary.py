#!/usr/bin/env python3
"""合规边界回归：登录/额度必须委托官方 agy，不直连 Google 内部接口。

这些测试是静态与单元级证据，不代替官方条款的最终解释；它们只保证代码里
不再出现已知的违规路径（自建 OAuth、client secret、userinfo、v1internal）。
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import agykeep as agy  # noqa: E402


class SourceBoundaryTest(unittest.TestCase):
    def read(self, name: str) -> str:
        return (ROOT / "agykeep" / name).read_text(encoding="utf-8")

    def test_oauth_module_has_no_client_credentials(self):
        text = self.read("oauth.py")
        for forbidden in ("CLIENT_ID", "CLIENT_SECRET",
                          "accounts.google.com/o/oauth2/v2/auth?",
                          "redirect_uri=", "def exchange_code", "build_auth_url"):
            self.assertNotIn(forbidden, text)
        self.assertIn("agy acp --login", text)

    def test_quota_module_uses_official_usage(self):
        text = self.read("quota.py")
        for forbidden in ("daily-cloudcode-pa", "v1internal:", "oauth2.googleapis.com",
                          "retrieveUserQuotaSummary", "loadCodeAssist",
                          "fetchAvailableModels", "user_agent"):
            self.assertNotIn(forbidden, text)
        self.assertIn("/usage", text)
        self.assertIn("agy", text)

    def test_accounts_has_no_userinfo_request(self):
        text = self.read("accounts.py")
        self.assertNotIn("www.googleapis.com/oauth2", text)
        self.assertIn("def enrich_identity", text)

    def test_net_has_no_outbound_http_client(self):
        text = self.read("net.py")
        self.assertNotIn("urllib", text)
        self.assertNotIn("http_json", text)

    def test_auto_rotation_is_gone(self):
        watch = self.read("watch.py")
        for forbidden in ("auto_switch_react", "pick_auto_target", "_serve_watch_loop"):
            self.assertNotIn(forbidden, watch)
        self.assertIn("不自动切号", watch)

    def test_mcp_has_no_switch_tool(self):
        text = self.read("mcp.py")
        self.assertNotIn('"name": "agy_switch"', text)
        self.assertNotIn("mod_switch.switch_to", text)
        names = [t["name"] for t in agy._mcp_tool_defs()]
        self.assertNotIn("agy_switch", names)

    def test_login_flow_delegates_to_official_cli(self):
        text = self.read("oauth.py")
        self.assertIn('"acp", "--login"', text)
        self.assertNotIn("urllib", text)
        self.assertNotIn("http.server", text)

    def test_state_has_no_oauth_constants(self):
        text = self.read("state.py")
        for forbidden in ("CLIENT_ID", "CLIENT_SECRET", "TOKEN_ENDPOINT",
                          "API_BASE", "SCOPES ="):
            self.assertNotIn(forbidden, text)


class OfficialUsageParserTest(unittest.TestCase):
    SAMPLE = (
        "Gemini Models\tWeekly Limit Remaining\t71%\t2026-12-08T09:06:57Z\n"
        "Gemini Models\tFive Hour Limit Remaining\t54%\t2026-12-02T04:34:47Z\n"
        "Claude and GPT models\tWeekly Limit Remaining\t100%\t1970-01-01T00:00:00Z\n"
        "Claude and GPT models\tFive Hour Limit Remaining\t100%\t1970-01-01T00:00:00Z\n"
    )

    def test_parses_official_tsv_into_buckets(self):
        q = agy.parse_usage_text(self.SAMPLE)
        self.assertTrue(q["has_5h"])
        self.assertIsNone(q["plan"])
        ids = {b["id"]: b for g in q["groups"] for b in g["buckets"]}
        self.assertEqual(set(ids), {"gemini-5h", "gemini-weekly", "3p-5h", "3p-weekly"})
        self.assertAlmostEqual(ids["gemini-weekly"]["remaining"], 0.71)
        self.assertEqual(ids["gemini-weekly"]["reset"], "2026-12-08T09:06:57Z")
        self.assertIsNone(ids["3p-weekly"]["reset"])
        self.assertEqual(ids["gemini-5h"]["cadence"], "5h")

    def test_empty_output_is_explicit(self):
        q = agy.parse_usage_text("not a usage table")
        self.assertEqual(q["groups"], [])
        self.assertIn("没有返回", q["note"])

    def test_fetch_quota_marks_reauth_without_network(self):
        old = agy._run_usage
        agy._run_usage = lambda _c: (_ for _ in ()).throw(agy.ReauthNeeded("expired"))
        try:
            acct = {"id": "a1", "email": "a@example.com",
                    "credential": {"token": {"access_token": "x", "refresh_token": "r"}}}
            got = agy.fetch_quota({}, acct, persist=False)
        finally:
            agy._run_usage = old
        self.assertTrue(got["requires_reauth"])
        self.assertTrue(acct["requires_reauth"])

    def test_fetch_quota_parses_and_merges_updated_credential(self):
        old = agy._run_usage

        def fake(cred):
            updated = dict(cred)
            updated["token"] = dict(cred["token"])
            updated["token"]["access_token"] = "new-token"
            return updated, self.SAMPLE

        agy._run_usage = fake
        try:
            acct = {"id": "a1", "email": "a@example.com",
                    "credential": {"token": {"access_token": "old", "refresh_token": "r"}}}
            got = agy.fetch_quota({}, acct, persist=False)
        finally:
            agy._run_usage = old
        self.assertFalse(got.get("error"))
        self.assertEqual(len(got["groups"]), 2)
        self.assertEqual(acct["credential"]["token"]["access_token"], "new-token")

    def test_eligibility_check_is_unsupported_and_does_not_mutate(self):
        store = {"accounts": {"a1": {"id": "a1", "credential": {}}}}
        before = repr(store)
        got = agy.check_agy_eligibility(store)
        self.assertTrue(got["ok"])
        self.assertIn("unsupported", got)
        self.assertEqual(repr(store), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
