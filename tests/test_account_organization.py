#!/usr/bin/env python3
"""账号分组、标签、手动排序与批量刷新回归。"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


def account(aid, email, **extra):
    acct = {"id": aid, "email": email, "sub": "sub-" + aid,
            "credential": {"token": {"access_token": "fake", "refresh_token": "fake",
                                     "expiry": "2030-01-01T00:00:00+00:00"}}}
    acct.update(extra)
    return acct


class AccountOrganizationTest(unittest.TestCase):
    def test_normalize_store_defaults_and_cleans_metadata(self):
        data = {"version": 1, "active": "a1", "accounts": {
            "a1": account("a1", "one@example.com", tags=[" Work ", "work", "Daily"],
                          group=" Team ", sort_order="7"),
            "a2": account("a2", "two@example.com", tags="bad", group=123, sort_order=-4),
        }}
        out = agy._normalize_store(data)
        self.assertEqual(out["accounts"]["a1"]["tags"], ["Work", "Daily"])
        self.assertEqual(out["accounts"]["a1"]["group"], "Team")
        self.assertEqual(out["accounts"]["a1"]["sort_order"], 7)
        self.assertEqual(out["accounts"]["a2"]["tags"], [])
        self.assertEqual(out["accounts"]["a2"]["group"], "123")
        self.assertEqual(out["accounts"]["a2"]["sort_order"], 0)

    def test_dedupe_preserves_organization_metadata(self):
        store = agy.empty_store()
        store["accounts"] = {
            "a1": account("a1", "one@example.com", tags=["daily"], group="Work", sort_order=5),
            "a2": account("a2", "one@example.com", tags=["vip", "daily"], group="Other", sort_order=2),
        }
        agy.dedupe_store(store)
        self.assertEqual(set(store["accounts"]), {"a1"})
        kept = store["accounts"]["a1"]
        self.assertEqual(set(kept["tags"]), {"daily", "vip"})
        self.assertEqual(kept["group"], "Work")
        self.assertEqual(kept["sort_order"], 2)

    def test_reorder_requires_exact_permutation(self):
        store = agy.empty_store()
        store["accounts"] = {"a1": account("a1", "one@example.com"),
                             "a2": account("a2", "two@example.com")}
        agy.reorder_accounts(store, ["a2", "a1"])
        self.assertEqual([store["accounts"][a]["sort_order"] for a in ("a1", "a2")], [1, 0])
        with self.assertRaises(ValueError):
            agy.reorder_accounts(store, ["a1", "a1"])
        with self.assertRaises(ValueError):
            agy.reorder_accounts(store, ["a1"])

    def test_export_import_roundtrip_preserves_organization(self):
        source = agy.empty_store()
        source["accounts"] = {
            "a1": account("a1", "one@example.com", tags=["daily"], group="Work", sort_order=1),
            "a2": account("a2", "two@example.com", tags=["vip"], group="Backup", sort_order=0),
        }
        payload = agy.export_store_payload(source, include_creds=True)
        self.assertEqual(payload["account_order"], ["a2", "a1"])
        target = agy.empty_store()
        agy.import_store_payload(target, payload, mode="replace")
        self.assertEqual(list(target["accounts"]), ["a2", "a1"])
        self.assertEqual(target["accounts"]["a1"]["tags"], ["daily"])
        self.assertEqual(target["accounts"]["a2"]["group"], "Backup")

    def test_quota_all_filters_selected_accounts(self):
        store = agy.empty_store()
        store["accounts"] = {"a1": account("a1", "one@example.com"),
                             "a2": account("a2", "two@example.com"),
                             "a3": account("a3", "three@example.com")}
        with mock.patch.object(agy, "quota_for", side_effect=lambda store, acct, force=False: {"id": acct["id"]}):
            out = agy.quota_all(store, force=True, account_ids=["a1", "a3", "a1"])
        self.assertEqual(set(out), {"a1", "a3"})


if __name__ == "__main__":
    unittest.main()
