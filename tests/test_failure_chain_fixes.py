#!/usr/bin/env python3
"""生产失效链回归：进程识别、额度缓存原子写、/api/state、坏 JSON。

旧的自动续期/后台额度退避/资格检查网络阶段测试已随合规改造移除；
新增的官方 /usage 解析测试见 test_quota_usage.py。
"""
from __future__ import annotations

import copy
import http.client
import http.server
import io
import json
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agykeep as agy  # noqa: E402

PATH_NAMES = (
    "CONFIG_DIR", "STORE_PATH", "LOCK_PATH", "LIVE_TOKEN", "BACKUP_DIR",
    "PROFILE_DIR", "LOGIN_FLOWS_PATH", "QUOTA_HISTORY_PATH",
)
TOKEN = "test-token-failure-chain"


def credential(access="tok", refresh="rt", expires_in=3600) -> dict:
    return {"token": {"access_token": access, "refresh_token": refresh,
                      "token_type": "Bearer",
                      "expiry": agy.rfc3339(agy.now() + expires_in)}}


def account(aid: str, email: str, expired: bool = False) -> dict:
    cred = credential("old-" + aid, "rt-" + aid, -300 if expired else 3600)
    cred["id_token_email"] = email
    return {"id": aid, "email": email, "created_at": int(agy.now()),
            "credential": cred}


class IsolatedCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agykeep-chain-"))
        self._orig = {name: getattr(agy, name) for name in PATH_NAMES}
        self._orig_cache = (agy._STORE_CACHE, agy._STORE_MTIME_NS)
        agy.CONFIG_DIR = self.tmp
        agy.STORE_PATH = self.tmp / "accounts.json"
        agy.LOCK_PATH = self.tmp / "lock"
        agy.LIVE_TOKEN = self.tmp / "live.json"
        agy.BACKUP_DIR = self.tmp / "backups"
        agy.PROFILE_DIR = self.tmp / "profiles"
        agy.LOGIN_FLOWS_PATH = self.tmp / "login_flows.json"
        agy.QUOTA_HISTORY_PATH = self.tmp / "quota_history.jsonl"
        agy._STORE_CACHE = None
        agy._STORE_MTIME_NS = 0

    def tearDown(self):
        for name, value in self._orig.items():
            setattr(agy, name, value)
        agy._STORE_CACHE, agy._STORE_MTIME_NS = self._orig_cache


class ProcessIdentityTest(unittest.TestCase):
    def test_only_argv0_counts(self):
        cases = [
            (b"/usr/local/bin/agy\x00--continue\x00", True),
            (b"/home/u/.local/bin/antigravity\x00", True),
            (b"./agy\x00-c\x00", True),
            (b"vim\x00agy\x00", False),
            (b"tail\x00/var/log/agy\x00", False),
            (b"python3\x00agy.py\x00", False),
            (b"bash\x00-c\x00agy --continue\x00", False),
        ]
        for raw, want in cases:
            self.assertEqual(agy._cmdline_is_agy(raw), want, raw)

    def test_herdr_does_not_fall_back_to_foreground_process(self):
        data = {"result": {"process_info": {"foreground_processes": [
            {"name": "vim", "pid": 4321}]}}}
        with mock.patch.object(agy, "herdr_call", return_value=data):
            self.assertEqual(agy._herdr_pane_pid("pane-1"), 0)


class QuotaCacheAtomicTest(IsolatedCase):
    def test_concurrent_saves_leave_valid_json(self):
        cache_file = self.tmp / "quota_cache.json"
        orig_file = agy._QUOTA_CACHE_FILE
        orig_ts = agy._QUOTA_SAVE_TS
        try:
            agy._QUOTA_CACHE_FILE = cache_file
            agy._QUOTA_SAVE_TS = 0.0
            with agy._quota_lock:
                agy._quota_cache.clear()
            barrier = threading.Barrier(8)
            errors = []

            def writer(n: int):
                try:
                    with agy._quota_lock:
                        agy._quota_cache["a%d" % n] = {"_ts": agy.now(), "n": n}
                    barrier.wait(timeout=5)
                    agy._quota_cache_save(force=True)
                except BaseException as exc:  # pragma: no cover
                    errors.append(exc)

            threads = [threading.Thread(target=writer, args=(i,)) for i in range(8)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=10)
            self.assertEqual(errors, [])
            data = json.loads(cache_file.read_text("utf-8"))
            self.assertIsInstance(data, dict)
            self.assertEqual(list(self.tmp.glob(".quota_cache.*.tmp")), [])
        finally:
            agy._QUOTA_CACHE_FILE = orig_file
            agy._QUOTA_SAVE_TS = orig_ts
            with agy._quota_lock:
                agy._quota_cache.clear()


class StatePollWriteTest(IsolatedCase):
    """GET /api/state 在 live 凭据无变化时不应重写账号库。"""

    def setUp(self):
        super().setUp()
        self.account = account("a1", "a1@example.com")
        agy.save_store({"accounts": {"a1": self.account}, "active": "a1"})
        agy.write_live_credential(self.account["credential"])
        self.old_state_payload = agy.state_payload
        agy.state_payload = lambda *_a, **_k: {"ok": True}
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), agy.UIHandler)
        self.srv.agy_token = TOKEN
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        agy.state_payload = self.old_state_payload
        self.srv.shutdown()
        self.srv.server_close()
        super().tearDown()

    def request(self) -> tuple[int, dict]:
        conn = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=5)
        try:
            conn.request("GET", "/api/state", headers={agy.TOKEN_HEADER: TOKEN})
            resp = conn.getresponse()
            return resp.status, json.loads(resp.read() or b"{}")
        finally:
            conn.close()

    def test_unchanged_live_token_does_not_write(self):
        before = agy.STORE_PATH.stat().st_mtime_ns
        for _ in range(3):
            self.assertEqual(self.request()[0], 200)
        self.assertEqual(agy.STORE_PATH.stat().st_mtime_ns, before)

    def test_changed_live_token_is_persisted(self):
        before = agy.STORE_PATH.stat().st_mtime_ns
        changed = copy.deepcopy(self.account["credential"])
        changed["token"]["access_token"] = "ya29.new"
        agy.write_live_credential(changed)
        self.assertEqual(self.request()[0], 200)
        self.assertNotEqual(agy.STORE_PATH.stat().st_mtime_ns, before)
        saved = json.loads(agy.STORE_PATH.read_text("utf-8"))
        self.assertEqual(saved["accounts"]["a1"]["credential"]["token"]["access_token"],
                         "ya29.new")


class BadJsonTest(unittest.TestCase):
    def test_malformed_body_raises_bad_request(self):
        h = types.SimpleNamespace(headers={"Content-Length": "5"},
                                  rfile=io.BytesIO(b"{bad}"))
        with self.assertRaises(agy.BadRequest):
            agy.UIHandler._body(h)

    def test_non_object_body_raises_bad_request(self):
        h = types.SimpleNamespace(headers={"Content-Length": "2"},
                                  rfile=io.BytesIO(b"[]"))
        with self.assertRaises(agy.BadRequest):
            agy.UIHandler._body(h)


if __name__ == "__main__":
    unittest.main(verbosity=2)
