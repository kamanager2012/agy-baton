#!/usr/bin/env python3
"""`POST /api/switch` 的 resume 分支回归测试（真 HTTP，假 switch/open，不触真实账号）。"""
import http.client
import http.server
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402

PATH_NAMES = ("CONFIG_DIR", "STORE_PATH", "LOCK_PATH", "LIVE_TOKEN", "BACKUP_DIR",
              "PROFILE_DIR", "LOGIN_FLOWS_PATH", "QUOTA_HISTORY_PATH")

TOKEN = "test-token-resume"
CID = "11111111-2222-3333-4444-555555555555"


def fake_account(email: str = "resume@example.com") -> dict:
    return {
        "id": "email:" + email,
        "email": email,
        "created_at": int(agy.now()),
        "credential": {"token": {"access_token": "ya29.fake",
                                 "refresh_token": "1//fake",
                                 "expiry": agy.rfc3339(agy.now() + 3600)}},
    }


class SwitchResumeApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-switch-resume-"))
        self._orig_paths = {name: getattr(agy, name) for name in PATH_NAMES}
        agy.CONFIG_DIR = self.tmp
        agy.STORE_PATH = self.tmp / "accounts.json"
        agy.LOCK_PATH = self.tmp / "lock"
        agy.LIVE_TOKEN = self.tmp / "antigravity-oauth-token"
        agy.BACKUP_DIR = self.tmp / "backups"
        agy.PROFILE_DIR = self.tmp / "profiles"
        agy.LOGIN_FLOWS_PATH = self.tmp / "login_flows.json"
        agy.QUOTA_HISTORY_PATH = self.tmp / "quota_history.jsonl"
        agy._STORE_CACHE = None
        agy._STORE_MTIME_NS = -1

        store = agy.empty_store()
        store["accounts"]["a1"] = fake_account()
        agy.save_store(store)

        self.calls = {"open": [], "switch": [], "list": 0}
        self.restarted = {}
        self.conversations = [{"id": CID, "title": "续接测试", "steps": 3}]
        self._orig = {
            "switch_to": agy.switch_to,
            "open_terminal": agy.open_terminal,
            "list_conversations": agy.list_conversations,
            "read_conversation": agy.read_conversation,
            "notify_if_enabled": agy.notify_if_enabled,
            "agy_pids": agy.agy_pids,
        }

        def fake_switch(needle, store_, **kw):
            self.calls["switch"].append((needle, dict(kw)))
            return {"id": "a1", "email": "resume@example.com", "credential": {},
                    "_switch_restarted": dict(self.restarted), "_switch_verified": True}

        def fake_open(conversation="", cwd=""):
            self.calls["open"].append({"conversation": conversation, "cwd": cwd})
            return {"ok": True, "command": "agy --conversation " + conversation, "cwd": cwd}

        def fake_list(limit=10):
            self.calls["list"] += 1
            return list(self.conversations)[:limit]

        agy.switch_to = fake_switch
        agy.open_terminal = fake_open
        agy.list_conversations = fake_list
        agy.read_conversation = lambda cid, before=None, limit=120: {
            "ok": True, "id": cid, "title": "续接测试", "workspace": "/tmp/ws"}
        agy.notify_if_enabled = lambda *a, **k: False
        agy.agy_pids = lambda: []

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), agy.UIHandler)
        self.srv.agy_token = TOKEN
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        for name, value in self._orig.items():
            setattr(agy, name, value)
        for name, value in self._orig_paths.items():
            setattr(agy, name, value)
        agy._STORE_CACHE = None
        agy._STORE_MTIME_NS = -1

    def post_switch(self, payload: dict) -> tuple[int, dict]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request("POST", "/api/switch", body=json.dumps(payload),
                         headers={agy.TOKEN_HEADER: TOKEN,
                                  "Content-Type": "application/json"})
            resp = conn.getresponse()
            return resp.status, json.loads(resp.read() or b"{}")
        finally:
            conn.close()

    def post_with_token(self, path: str, payload: dict, token):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            headers = {"Content-Type": "application/json"}
            if token is not None:
                headers[agy.TOKEN_HEADER] = token
            conn.request("POST", path, body=json.dumps(payload), headers=headers)
            resp = conn.getresponse()
            return resp.status, json.loads(resp.read() or b"{}")
        finally:
            conn.close()

    def test_stale_page_token_gets_refresh_hint(self):
        status, data = self.post_with_token("/api/settings", {}, TOKEN + "-old")
        self.assertEqual(status, 401)
        self.assertIn("令牌已失效", data["error"])

    def test_missing_token_message_stays_explicit(self):
        status, data = self.post_with_token("/api/settings", {}, None)
        self.assertEqual(status, 401)
        self.assertIn("缺少访问令牌", data["error"])

    def test_resume_opens_latest_conversation_with_its_workspace(self):
        status, data = self.post_switch({"id": "a1", "resume": True})
        self.assertEqual(status, 200)
        self.assertTrue(data["resume"]["ok"])
        self.assertEqual(data["resume"]["conversation"], CID)
        self.assertEqual(self.calls["list"], 1)
        self.assertEqual(self.calls["open"][0]["conversation"], CID)
        self.assertEqual(self.calls["open"][0]["cwd"], "/tmp/ws")

    def test_resume_uses_explicit_conversation_without_lookup(self):
        status, data = self.post_switch({"id": "a1", "resume": True, "conversation": CID})
        self.assertEqual(status, 200)
        self.assertEqual(self.calls["list"], 0)
        self.assertEqual(self.calls["open"][0]["conversation"], CID)

    def test_no_resume_by_default(self):
        status, data = self.post_switch({"id": "a1"})
        self.assertEqual(status, 200)
        self.assertEqual(data["resume"], {})
        self.assertEqual(self.calls["open"], [])

    def test_restart_takes_precedence_over_resume(self):
        self.restarted = {"killed": 1, "respawned": [], "total": 1, "terminal": {}}
        status, data = self.post_switch({"id": "a1", "resume": True})
        self.assertEqual(status, 200)
        self.assertEqual(data["resume"], {})
        self.assertEqual(self.calls["open"], [])

    def test_resume_without_conversations_returns_fallback(self):
        self.conversations = []
        status, data = self.post_switch({"id": "a1", "resume": True})
        self.assertEqual(status, 200)
        self.assertFalse(data["resume"]["ok"])
        self.assertEqual(data["resume"]["fallback"], "agy -c")
        self.assertEqual(self.calls["open"], [])

    def test_restart_forwards_explicit_conversation(self):
        status, data = self.post_switch({"id": "a1", "restart": True, "conversation": CID})
        self.assertEqual(status, 200)
        _needle, kw = self.calls["switch"][0]
        self.assertTrue(kw.get("restart"))
        self.assertEqual(kw.get("conversation"), CID)

    def test_restart_ignores_non_uuid_conversation(self):
        status, _ = self.post_switch({"id": "a1", "restart": True,
                                      "conversation": "not-a-uuid"})
        self.assertEqual(status, 200)
        _needle, kw = self.calls["switch"][0]
        self.assertEqual(kw.get("conversation"), "")

    def test_ui_alive_probes_public_healthz_not_authenticated_api(self):
        # 回归：0.11.0 引入会话令牌后，ui_alive 仍探 /api/state 会固定 401，
        # 导致 `agy-switch app` 把运行中的后端误判为未启动。
        self.assertTrue(agy.ui_alive("127.0.0.1", self.port))
        self.assertFalse(agy.ui_alive("127.0.0.1", 1))

    def test_resume_rejects_non_uuid_conversation(self):
        status, data = self.post_switch({"id": "a1", "resume": True, "conversation": "../etc"})
        self.assertEqual(status, 200)
        self.assertFalse(data["resume"]["ok"])
        self.assertEqual(self.calls["open"], [])


if __name__ == "__main__":
    unittest.main()
