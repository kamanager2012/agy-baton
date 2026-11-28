#!/usr/bin/env python3
"""畸形输入：手改坏/半截写入的账号库、坏额度结构、坏凭据，都不能让上层崩。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


class StoreShapeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-bad-store-"))
        self._store = agy.STORE_PATH
        self._cache, self._mtime = agy._STORE_CACHE, agy._STORE_MTIME_NS
        agy.STORE_PATH = self.tmp / "accounts.json"
        agy._STORE_CACHE, agy._STORE_MTIME_NS = None, 0

    def tearDown(self):
        agy.STORE_PATH = self._store
        agy._STORE_CACHE, agy._STORE_MTIME_NS = self._cache, self._mtime

    def _load(self, payload) -> dict:
        agy.STORE_PATH.write_text(json.dumps(payload), encoding="utf-8")
        agy._STORE_CACHE, agy._STORE_MTIME_NS = None, 0
        return agy.load_store()

    def test_bad_account_entries_are_dropped(self):
        st = self._load({"accounts": {"bad": "junk", "also_bad": None,
                                      "ok": {"id": "ok", "email": "ok@example.com"}}})
        self.assertEqual(list(st["accounts"]), ["ok"])
        for acct in st["accounts"].values():
            agy.account_email(acct)
            agy.account_expiry(acct)

    def test_bad_credential_token_is_neutralized(self):
        st = self._load({"accounts": {"a1": {"id": "a1", "credential": {"token": "x"}}}})
        self.assertEqual(agy.credential_refresh_token(st["accounts"]["a1"]["credential"]), "")
        self.assertEqual(agy.account_email(st["accounts"]["a1"]), "")

    def test_non_dict_credential_removed(self):
        st = self._load({"accounts": {"a1": {"id": "a1", "credential": "x"}}})
        self.assertNotIn("credential", st["accounts"]["a1"])

    def test_active_and_settings_normalized(self):
        st = self._load({"active": 123, "settings": [1], "accounts": {}})
        self.assertIsNone(st["active"])
        self.assertNotIn("settings", st)


class QuotaShapeTest(unittest.TestCase):
    def test_flat_buckets_tolerates_junk(self):
        self.assertEqual(agy._flat_buckets({"groups": "x"}), [])
        self.assertEqual(agy._flat_buckets({"groups": [None]}), [])
        self.assertEqual(agy._flat_buckets({"groups": [{"buckets": "x"}]}), [])
        self.assertEqual(agy._flat_buckets(None), [])

    def test_week_value_ignores_non_numeric(self):
        q = {"plan": "Google AI Pro",
             "groups": [{"buckets": [{"id": "gemini-weekly", "remaining": "x"}]}]}
        self.assertIsNone(agy.quota_week_value(q))

    def test_refresh_token_tolerates_junk(self):
        self.assertEqual(agy.credential_refresh_token({"token": "x"}), "")
        self.assertEqual(agy.credential_refresh_token(None), "")

    def test_annotate_burn_tolerates_junk(self):
        out = agy._annotate_burn([{"id": "x", "remaining": None}], {"x": {"per_hour": None}})
        self.assertEqual(len(out), 1)


if __name__ == "__main__":
    unittest.main()
