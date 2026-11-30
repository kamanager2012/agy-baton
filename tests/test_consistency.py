#!/usr/bin/env python3
"""并发一致性：额度标记只合并字段、锁外预热不联网进锁。"""
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


def cred(expiry: datetime, access="tok-old", refresh="rt-1") -> dict:
    return {"token": {"access_token": access, "refresh_token": refresh,
                      "expiry": expiry.replace(microsecond=0).isoformat()}}


class StoreMergeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-switch-consistency-"))
        self._store, self._lock = agy.STORE_PATH, agy.LOCK_PATH
        self._cache, self._mtime = agy._STORE_CACHE, agy._STORE_MTIME_NS
        agy.STORE_PATH = self.tmp / "accounts.json"
        agy.LOCK_PATH = self.tmp / "lock"
        agy._STORE_CACHE = None
        agy.save_store({"accounts": {"a1": {"id": "a1", "email": "a1@example.com"}},
                        "active": "a1"})

    def tearDown(self):
        agy.STORE_PATH, agy.LOCK_PATH = self._store, self._lock
        agy._STORE_CACHE, agy._STORE_MTIME_NS = self._cache, self._mtime

    def test_quota_flags_keep_concurrent_account(self):
        stale = agy.get_store()                      # 额度线程手里的旧快照
        with agy.store_txn() as fresh:                # 另一个进程新增账号
            fresh["accounts"]["zz"] = {"id": "zz", "email": "zz@example.com"}
        agy._persist_quota_flags(stale, stale["accounts"]["a1"],
                                 {"agy_eligible": True, "agy_ineligible_code": None,
                                  "agy_ineligible_reason": None, "agy_checked_at": 1}, True)
        saved = agy.load_store()
        self.assertIn("zz", saved["accounts"])                    # 新账号没被覆盖
        self.assertTrue(saved["accounts"]["a1"]["agy_eligible"])  # 标记合并成功

    def test_store_txn_exception_does_not_poison_cache(self):
        with self.assertRaises(RuntimeError):
            with agy.store_txn() as store:
                store["accounts"]["a1"]["email"] = "poisoned@example.com"
                raise RuntimeError("simulated mid-transaction failure")
        self.assertEqual(agy.get_store()["accounts"]["a1"]["email"], "a1@example.com")
        self.assertEqual(agy.load_store()["accounts"]["a1"]["email"], "a1@example.com")

    def test_store_txn_isolates_uncommitted_mutations_from_get_store(self):
        with agy.store_txn() as tx:
            tx["accounts"]["a1"]["email"] = "inflight@example.com"
            self.assertEqual(agy.get_store()["accounts"]["a1"]["email"], "a1@example.com")
        self.assertEqual(agy.get_store()["accounts"]["a1"]["email"], "inflight@example.com")
        self.assertEqual(agy.load_store()["accounts"]["a1"]["email"], "inflight@example.com")

    def test_persist_false_does_not_touch_disk(self):
        stale = agy.get_store()
        agy._persist_quota_flags(stale, stale["accounts"]["a1"],
                                 {"agy_eligible": True}, False)
        self.assertNotIn("agy_eligible", agy.load_store()["accounts"]["a1"])
        self.assertTrue(stale["accounts"]["a1"]["agy_eligible"])


class PrewarmTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-switch-prewarm-"))
        self._store, self._lock = agy.STORE_PATH, agy.LOCK_PATH
        self._cache, self._mtime = agy._STORE_CACHE, agy._STORE_MTIME_NS
        agy.STORE_PATH = self.tmp / "accounts.json"
        agy.LOCK_PATH = self.tmp / "lock"
        agy._STORE_CACHE = None
        self.future = datetime.now() + timedelta(hours=1)
        self.store = {"accounts": {}, "active": None}
        agy.save_store(self.store)

    def tearDown(self):
        agy.STORE_PATH, agy.LOCK_PATH = self._store, self._lock
        agy._STORE_CACHE, agy._STORE_MTIME_NS = self._cache, self._mtime

    def _calls(self):
        return self.calls

    def test_fresh_token_not_refreshed(self):
        self.calls = 0
        orig = agy.refresh_credential

        def boom(_c):
            self.calls += 1
            raise AssertionError("不该联网")

        agy.refresh_credential = boom
        try:
            store = agy.get_store()
            store["accounts"]["a1"] = {"id": "a1", "email": "a1@example.com",
                                       "credential": cred(self.future)}
            agy.save_store(store)
            agy.prewarm_credential(store, "a1")
        finally:
            agy.refresh_credential = orig
        self.assertEqual(self.calls, 0)

    def test_expired_token_refreshed_before_lock(self):
        self.calls = 0
        orig = agy.refresh_credential
        new_cred = cred(self.future, access="tok-new")

        def fake(_c):
            self.calls += 1
            return new_cred

        agy.refresh_credential = fake
        try:
            store = agy.get_store()
            store["accounts"]["a1"] = {"id": "a1", "email": "a1@example.com",
                                       "credential": cred(datetime.now() - timedelta(minutes=5))}
            agy.save_store(store)
            agy.prewarm_credential(store, "a1")
        finally:
            agy.refresh_credential = orig
        self.assertEqual(self.calls, 1)
        saved = agy.load_store()["accounts"]["a1"]
        self.assertEqual(saved["credential"]["token"]["access_token"], "tok-new")


if __name__ == "__main__":
    unittest.main()
