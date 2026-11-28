#!/usr/bin/env python3
"""`POST /api/quota/refresh?id=` 只刷一个账号；不带 id 时仍全量刷新。"""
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
TOKEN = "test-token-quota-refresh"


def acct(aid: str, email: str) -> dict:
    return {"id": aid, "email": email, "created_at": int(agy.now()),
            "credential": {"token": {"access_token": "ya29.fake", "refresh_token": "1//f",
                                     "expiry": agy.rfc3339(agy.now() + 3600)}}}


class QuotaRefreshSingleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-switch-qr-"))
        self._paths = {n: getattr(agy, n) for n in PATH_NAMES}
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
        store["accounts"]["a1"] = acct("a1", "a1@example.com")
        store["accounts"]["a2"] = acct("a2", "a2@example.com")
        agy.save_store(store)

        self.calls = {"one": [], "all": 0}
        self._orig = {"quota_for": agy.quota_for, "quota_all": agy.quota_all,
                      "record_quota_history": agy.record_quota_history,
                      "notify_if_enabled": agy.notify_if_enabled}
        agy.quota_for = lambda store_, acct_, force=False: (
            self.calls["one"].append((acct_["id"], force)) or
            {"groups": [], "models": [], "tier_kind": "pro", "has_5h": True})
        agy.quota_all = lambda store_, force=False: (
            self.calls.__setitem__("all", self.calls["all"] + 1) or
            {"a1": {"groups": []}, "a2": {"groups": []}})
        agy.record_quota_history = lambda *a, **k: None
        agy.notify_if_enabled = lambda *a, **k: False

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), agy.UIHandler)
        self.srv.agy_token = TOKEN
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        for k, v in self._orig.items():
            setattr(agy, k, v)
        for k, v in self._paths.items():
            setattr(agy, k, v)
        agy._STORE_CACHE = None
        agy._STORE_MTIME_NS = -1

    def post(self, path: str) -> tuple:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request("POST", path, body="{}",
                         headers={agy.TOKEN_HEADER: TOKEN, "Content-Type": "application/json"})
            r = conn.getresponse()
            return r.status, json.loads(r.read() or b"{}")
        finally:
            conn.close()

    def test_single_account_refresh_only_touches_that_account(self):
        status, data = self.post("/api/quota/refresh?id=a1")
        self.assertEqual(status, 200)
        self.assertEqual(data["count"], 1)
        self.assertEqual(self.calls["one"], [("a1", True)])
        self.assertEqual(self.calls["all"], 0)

    def test_refresh_all_still_default(self):
        status, data = self.post("/api/quota/refresh")
        self.assertEqual(status, 200)
        self.assertEqual(data["count"], 2)
        self.assertEqual(self.calls["one"], [])

    def test_unknown_id_returns_404(self):
        status, _ = self.post("/api/quota/refresh?id=nope")
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
