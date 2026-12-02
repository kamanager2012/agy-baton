#!/usr/bin/env python3
"""并发一致性与官方凭据委托的边界测试。"""
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agykeep as agy  # noqa: E402


def cred(expiry: datetime, access="tok-old", refresh="rt-1") -> dict:
    return {"token": {"access_token": access, "refresh_token": refresh,
                      "expiry": expiry.replace(microsecond=0).isoformat()}}


class StoreMergeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agykeep-consistency-"))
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

    def test_usage_credential_keeps_concurrent_account(self):
        stale = agy.get_store()
        with agy.store_txn() as fresh:
            fresh["accounts"]["zz"] = {"id": "zz", "email": "zz@example.com"}
        acct = stale["accounts"]["a1"]
        agy._mark_usage_credential(acct, cred(datetime.now() + timedelta(hours=1),
                                              access="tok-new"), True)
        saved = agy.load_store()
        self.assertIn("zz", saved["accounts"])
        self.assertEqual(saved["accounts"]["a1"]["credential"]["token"]["access_token"], "tok-new")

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
        agy._mark_usage_credential(stale["accounts"]["a1"],
                                   cred(datetime.now() + timedelta(hours=1),
                                        access="tok-new"), False)
        self.assertEqual(stale["accounts"]["a1"]["credential"]["token"]["access_token"], "tok-new")
        self.assertNotEqual(agy.load_store()["accounts"]["a1"]
                            .get("credential", {}).get("token", {}).get("access_token"), "tok-new")


class OfficialCredentialBoundaryTest(unittest.TestCase):
    def test_prewarm_no_longer_refreshes_by_itself(self):
        calls = []
        orig = agy.refresh_credential
        agy.refresh_credential = lambda _c: calls.append(1) or {}
        try:
            agy.prewarm_credential({"accounts": {}}, "a1")
        finally:
            agy.refresh_credential = orig
        self.assertEqual(calls, [])

    def test_ensure_fresh_is_local_only(self):
        account = {"id": "a1", "credential": cred(datetime.now() + timedelta(hours=1))}
        self.assertIs(agy.ensure_fresh({}, account), account["credential"])

    def test_ensure_fresh_rejects_empty(self):
        with self.assertRaises(agy.ReauthNeeded):
            agy.ensure_fresh({}, {"id": "a1", "credential": {}})

    def test_refresh_credential_uses_official_usage_runner(self):
        old = agy._run_usage
        new = cred(datetime.now() + timedelta(hours=1), access="tok-usage")
        agy._run_usage = lambda _c: (new, "Gemini Models\tWeekly Limit Remaining\t50%\t")
        try:
            got = agy.refresh_credential(cred(datetime.now() + timedelta(minutes=-1)))
        finally:
            agy._run_usage = old
        self.assertEqual(got["token"]["access_token"], "tok-usage")


if __name__ == "__main__":
    unittest.main()
