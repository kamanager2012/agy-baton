#!/usr/bin/env python3
"""生产失效链修复的回归测试（v1.3.2）。

覆盖外部审计确认的缺陷：
- S1 资格检查持全局写锁做网络 I/O
- S2 额度刷新退避对「全部失败」不可达
- S3 agy 进程识别过宽（误杀 vim/tail/python）
- S4 额度缓存固定 .tmp 并发写坏
- S5 ensure_fresh 浅拷贝 + 无单飞
- S6 GET /api/state 每次轮询重写账号库
- S8 坏 JSON 请求体被静默吞成空对象
全部使用临时目录与假网络，不触真实账号、不发真实请求。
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
import time
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402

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
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-switch-chain-"))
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


class QuotaBackoffTest(IsolatedCase):
    def setUp(self):
        super().setUp()
        self._orig_refresh = copy.deepcopy(agy._QUOTA_REFRESH)

    def tearDown(self):
        agy._QUOTA_REFRESH.clear()
        agy._QUOTA_REFRESH.update(self._orig_refresh)
        super().tearDown()

    def test_all_failures_trigger_backoff(self):
        agy._QUOTA_REFRESH.update(fail_streak=0, retry_not_before=0.0, last_error="", running=False)
        now = agy.now()
        with mock.patch.object(agy, "quota_all",
                               return_value={"a": {"error": "HTTP 503 down", "_ts": now},
                                             "b": {"error": "timeout", "_ts": now}}), \
                mock.patch.object(agy, "get_store", return_value={"accounts": {}}), \
                mock.patch.object(agy, "_note_error"):
            agy._quota_refresh_worker()
        self.assertEqual(agy._QUOTA_REFRESH["fail_streak"], 1)
        self.assertGreater(agy._QUOTA_REFRESH["retry_not_before"], agy.now())
        self.assertIn("全部失败", agy._QUOTA_REFRESH["last_error"])

    def test_partial_failure_does_not_backoff(self):
        agy._QUOTA_REFRESH.update(fail_streak=2, retry_not_before=time.time() + 60,
                                  last_error="old", running=False)
        now = agy.now()
        with mock.patch.object(agy, "quota_all",
                               return_value={"a": {"error": "HTTP 500", "_ts": now},
                                             "b": {"groups": [{"buckets": []}], "_ts": now}}), \
                mock.patch.object(agy, "get_store", return_value={"accounts": {}}), \
                mock.patch.object(agy, "_note_error"):
            agy._quota_refresh_worker()
        self.assertEqual(agy._QUOTA_REFRESH["fail_streak"], 0)
        self.assertEqual(agy._QUOTA_REFRESH["retry_not_before"], 0.0)

    def test_ineligible_and_cached_failures_do_not_backoff(self):
        agy._QUOTA_REFRESH.update(fail_streak=0, retry_not_before=0.0, last_error="")
        old = agy.now() - 120
        with mock.patch.object(agy, "quota_all",
                               return_value={"a": {"error": "HTTP 403 verify", "_ts": old},
                                             "b": {"error": "HTTP 403 ineligible", "ineligible": True,
                                                   "_ts": agy.now()}}), \
                mock.patch.object(agy, "get_store", return_value={"accounts": {}}), \
                mock.patch.object(agy, "_note_error"):
            agy._quota_refresh_worker()
        self.assertEqual(agy._QUOTA_REFRESH["fail_streak"], 0)
        self.assertEqual(agy._QUOTA_REFRESH["retry_not_before"], 0.0)


class IneligiblePersistTest(IsolatedCase):
    def test_403_flags_do_not_overwrite_concurrent_accounts(self):
        agy.save_store({"accounts": {"a1": account("a1", "a1@example.com")},
                        "active": "a1"})
        stale = agy.get_store()
        stale_acct = stale["accounts"]["a1"]
        # 模拟额度线程拿快照后，另一个进程新增了账号
        with agy.store_txn() as fresh:
            fresh["accounts"]["a2"] = account("a2", "a2@example.com")
        responses = [(403, {"error": {"message": "Verify your account"}}),
                     (200, {"ineligibleTiers": []})]
        with mock.patch.object(agy, "ensure_fresh", return_value=stale_acct["credential"]), \
                mock.patch.object(agy, "http_json", side_effect=responses):
            data = agy.fetch_quota(stale, stale_acct, persist=True)
        self.assertTrue(data.get("ineligible"))
        saved = json.loads(agy.STORE_PATH.read_text("utf-8"))
        self.assertIn("a2", saved["accounts"])
        self.assertIn("Verify", saved["accounts"]["a1"].get("ineligible_reason", ""))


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
                except BaseException as exc:  # pragma: no cover - 失败才进入
                    errors.append(exc)

            threads = [threading.Thread(target=writer, args=(i,)) for i in range(8)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=10)
            self.assertEqual(errors, [])
            data = json.loads(cache_file.read_text("utf-8"))
            self.assertIsInstance(data, dict)
            leftovers = list(self.tmp.glob(".quota_cache.*.tmp"))
            self.assertEqual(leftovers, [])
        finally:
            agy._QUOTA_CACHE_FILE = orig_file
            agy._QUOTA_SAVE_TS = orig_ts
            with agy._quota_lock:
                agy._quota_cache.clear()


class RefreshSingleFlightTest(IsolatedCase):
    def setUp(self):
        super().setUp()
        agy.save_store({"accounts": {"a1": account("a1", "a1@example.com", expired=True)},
                        "active": "a1"})
        getattr(agy, "_REFRESH_LOCKS", {}).clear()

    def test_deep_copy_does_not_mutate_store_on_failure(self):
        store = agy.get_store()
        before = copy.deepcopy(store["accounts"]["a1"]["credential"])

        def boom(_cred):
            _cred["token"]["access_token"] = "mutated"
            raise RuntimeError("network down")

        with mock.patch.object(agy, "refresh_credential", side_effect=boom):
            with self.assertRaises(RuntimeError):
                agy.ensure_fresh(store, store["accounts"]["a1"])
        self.assertEqual(store["accounts"]["a1"]["credential"], before)
        self.assertEqual(json.loads(agy.STORE_PATH.read_text("utf-8"))
                         ["accounts"]["a1"]["credential"], before)

    def test_concurrent_refresh_is_single_flight(self):
        store = agy.get_store()
        calls = []
        lock = threading.Lock()

        def fake(_cred):
            with lock:
                calls.append(1)
            time.sleep(0.15)
            return credential("new-a1", "rt-a1", 3600)

        with mock.patch.object(agy, "refresh_credential", side_effect=fake):
            threads = [threading.Thread(target=agy.ensure_fresh,
                                        args=(store, store["accounts"]["a1"]))
                       for _ in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=10)
        self.assertEqual(len(calls), 1)
        saved = json.loads(agy.STORE_PATH.read_text("utf-8"))
        self.assertEqual(saved["accounts"]["a1"]["credential"]["token"]["access_token"],
                         "new-a1")

    def test_merge_does_not_overwrite_another_process_refresh(self):
        store = agy.get_store()
        old_acct = copy.deepcopy(store["accounts"]["a1"])
        # 模拟另一个进程在我们续期期间已经写入了更新的凭据
        newer = agy.get_store()
        newer["accounts"]["a1"]["credential"] = credential("newer-token", "rotated-rt", 3600)
        agy.save_store(newer)
        with mock.patch.object(agy, "refresh_credential",
                               return_value=credential("ours-token", "rt-a1", 3600)):
            got = agy._refresh_and_merge(store, old_acct)
        self.assertEqual(got["token"]["access_token"], "newer-token")
        saved = json.loads(agy.STORE_PATH.read_text("utf-8"))
        self.assertEqual(saved["accounts"]["a1"]["credential"]["token"]["access_token"],
                         "newer-token")
        self.assertFalse(saved["accounts"]["a1"].get("requires_reauth"))

    def test_stale_refresh_failure_does_not_false_flag_reauth(self):
        store = agy.get_store()
        old_acct = copy.deepcopy(store["accounts"]["a1"])
        newer = agy.get_store()
        newer["accounts"]["a1"]["credential"] = credential("newer-token", "rotated-rt", 3600)
        agy.save_store(newer)
        with mock.patch.object(agy, "refresh_credential",
                               side_effect=agy.ReauthNeeded("invalid_grant")):
            got = agy._refresh_and_merge(store, old_acct)
        self.assertEqual(got["token"]["access_token"], "newer-token")
        saved = json.loads(agy.STORE_PATH.read_text("utf-8"))
        self.assertFalse(saved["accounts"]["a1"].get("requires_reauth"))


class EligibilityLockTest(IsolatedCase):
    """直接打 HTTP 路由：修复前 server 用 store_txn 包住整个网络阶段，并发拿全局锁会被卡住。"""

    def setUp(self):
        super().setUp()
        agy.save_store({"accounts": {"a1": account("a1", "a1@example.com")},
                        "active": "a1"})
        self.release = threading.Event()
        self.started = threading.Event()
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), agy.UIHandler)
        self.srv.agy_token = TOKEN
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.release.set()
        self.srv.shutdown()
        self.srv.server_close()
        super().tearDown()

    def test_network_phase_does_not_hold_global_lock(self):
        def slow_ensure(_store, acct):
            self.started.set()
            self.release.wait(5)
            return acct["credential"]

        result = {}

        def run():
            conn = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=10)
            try:
                conn.request("POST", "/api/eligibility/check",
                             headers={agy.TOKEN_HEADER: TOKEN})
                resp = conn.getresponse()
                result["status"] = resp.status
                result["body"] = json.loads(resp.read() or b"{}")
            except BaseException as exc:  # pragma: no cover
                result["error"] = exc
            finally:
                conn.close()

        with mock.patch.object(agy, "ensure_fresh", side_effect=slow_ensure), \
                mock.patch.object(agy, "http_json",
                                  return_value=(200, {"ineligibleTiers": []})):
            thread = threading.Thread(target=run)
            thread.start()
            self.assertTrue(self.started.wait(3))
            # 旧代码网络阶段持全局锁：这里会阻塞到 timer 释放；修复后应立即拿到锁
            threading.Timer(1.5, self.release.set).start()
            t0 = time.time()
            with agy.file_lock():
                pass
            elapsed = time.time() - t0
            self.release.set()
            thread.join(timeout=10)
        self.assertNotIn("error", result)
        self.assertEqual(result.get("status"), 200)
        self.assertLess(elapsed, 1.0)
        self.assertFalse(thread.is_alive())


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
