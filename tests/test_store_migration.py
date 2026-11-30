#!/usr/bin/env python3
"""全状态账号库导出/导入回归：元数据、顺序、设置与凭据round-trip。"""
import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agykeep as agy  # noqa: E402


def make_account(aid, email, **extra):
    acct = {
        "id": aid,
        "email": email,
        "sub": "sub-" + aid,
        "name": email.split("@")[0],
        "custom_label": "备注-" + aid,
        "priority": 11,
        "priority_gemini": 22,
        "priority_claude": 33,
        "disabled": aid == "a1",
        "disabled_reason": "手动停用" if aid == "a1" else "",
        "created_at": 100,
        "authenticated_at": 200,
        "last_switched_at": 300,
        "last_refreshed_at": 400,
        "plan": "Google AI Pro",
        "project_id": "project-" + aid,
        "credential": {
            "token": {
                "access_token": "ya29." + aid,
                "refresh_token": "1//" + aid,
                "expiry": "2030-01-01T00:00:00+00:00",
            },
            "id_token_email": email,
        },
    }
    acct.update(extra)
    return acct


def make_store():
    store = agy.empty_store()
    store["accounts"] = {"a1": make_account("a1", "one@example.com"),
                         "a2": make_account("a2", "two@example.com")}
    store["active"] = "a2"
    store["settings"] = {"auto_switch": True, "notify": False, "full_sync": True}
    return store


class StoreMigrationTest(unittest.TestCase):
    def test_full_roundtrip_preserves_metadata_order_settings_and_active(self):
        source = make_store()
        payload = agy.export_store_payload(source, include_creds=True)
        target = agy.empty_store()
        result = agy.import_store_payload(target, payload, mode="replace")

        self.assertEqual(result["added"], ["one@example.com", "two@example.com"])
        self.assertEqual(list(target["accounts"]), ["a1", "a2"])
        self.assertEqual(target["active"], "a2")
        self.assertEqual(target["settings"], source["settings"])
        for aid in ("a1", "a2"):
            for field in agy.ACCOUNT_EXPORT_FIELDS:
                self.assertEqual(target["accounts"][aid].get(field), source["accounts"][aid].get(field))
            self.assertEqual(target["accounts"][aid]["credential"], source["accounts"][aid]["credential"])

    def test_redacted_export_contains_no_credentials(self):
        payload = agy.export_store_payload(make_store(), include_creds=False)
        self.assertFalse(payload["creds"])
        self.assertTrue(all("credential" not in row for row in payload["accounts"]))
        self.assertNotIn("ya29.", json.dumps(payload))
        self.assertEqual(payload["accounts"][0]["custom_label"], "备注-a1")

    def test_merge_skips_existing_unless_overwrite(self):
        source = make_store()
        payload = agy.export_store_payload(source, include_creds=True)
        target = agy.empty_store()
        target["accounts"]["a1"] = make_account("a1", "one@example.com")
        target["accounts"]["a1"]["credential"]["token"]["access_token"] = "ya29.local-fresh"
        target["accounts"]["a1"]["custom_label"] = "本地备注"
        target["settings"] = {"notify": True}

        result = agy.import_store_payload(target, payload, mode="merge")
        self.assertEqual(result["skipped"], ["one@example.com"])
        self.assertEqual(result["added"], ["two@example.com"])
        self.assertEqual(target["accounts"]["a1"]["custom_label"], "本地备注")
        self.assertEqual(target["accounts"]["a1"]["credential"]["token"]["access_token"], "ya29.local-fresh")
        self.assertEqual(target["settings"], {"notify": True})

        result = agy.import_store_payload(target, payload, mode="merge", overwrite=True)
        self.assertEqual(result["updated"], ["one@example.com", "two@example.com"])
        self.assertEqual(target["accounts"]["a1"]["custom_label"], "备注-a1")
        self.assertEqual(target["accounts"]["a1"]["credential"]["token"]["access_token"], "ya29.a1")

    def test_replace_requires_credentials(self):
        payload = agy.export_store_payload(make_store(), include_creds=False)
        with self.assertRaisesRegex(ValueError, "完整覆盖需要包含登录凭据"):
            agy.import_store_payload(agy.empty_store(), payload, mode="replace")

    def test_metadata_only_merge_reports_missing_credentials(self):
        payload = agy.export_store_payload(make_store(), include_creds=False)
        target = agy.empty_store()
        result = agy.import_store_payload(target, payload, mode="merge")
        self.assertEqual(result["missing_creds"], ["one@example.com", "two@example.com"])
        self.assertEqual(target["accounts"], {})

    def test_replace_rejects_empty_or_partial_libraries(self):
        payload = agy.export_store_payload(make_store(), include_creds=True)
        payload["accounts"] = []
        with self.assertRaisesRegex(ValueError, "没有账号"):
            agy.import_store_payload(agy.empty_store(), payload, mode="replace")

        payload = agy.export_store_payload(make_store(), include_creds=True)
        payload["accounts"][1].pop("credential")
        with self.assertRaisesRegex(ValueError, "缺少凭据"):
            agy.import_store_payload(agy.empty_store(), payload, mode="replace")

    def test_replace_rejects_unidentifiable_and_duplicate_rows(self):
        payload = agy.export_store_payload(make_store(), include_creds=True)
        payload["accounts"][0].pop("id")
        payload["accounts"][0].pop("email")
        payload["accounts"][0].pop("sub")
        payload["accounts"][0]["credential"].pop("id_token_email")
        with self.assertRaisesRegex(ValueError, "无法识别身份"):
            agy.import_store_payload(agy.empty_store(), payload, mode="replace")

        payload = agy.export_store_payload(make_store(), include_creds=True)
        payload["accounts"][1]["id"] = "other-id"
        payload["accounts"][1]["email"] = "one@example.com"
        payload["accounts"][1]["sub"] = "sub-a1"
        payload["accounts"][1]["credential"] = copy.deepcopy(payload["accounts"][0]["credential"])
        with self.assertRaisesRegex(ValueError, "重复账号身份"):
            agy.import_store_payload(agy.empty_store(), payload, mode="replace")

    def test_identity_conflicts_are_rejected(self):
        payload = agy.export_store_payload(make_store(), include_creds=True)
        payload["accounts"][0]["email"] = "different@example.com"
        with self.assertRaisesRegex(ValueError, "邮箱与凭据身份不一致"):
            agy.import_store_payload(agy.empty_store(), payload, mode="replace")

        target = agy.empty_store()
        target["accounts"]["a1"] = make_account("a1", "one@example.com")
        payload = agy.export_store_payload(make_store(), include_creds=True)
        payload["accounts"] = [payload["accounts"][1]]
        payload["accounts"][0]["id"] = "a1"
        with self.assertRaisesRegex(ValueError, "ID 已被其他凭据身份使用"):
            agy.import_store_payload(target, payload, mode="merge", overwrite=True)

    def test_overwrite_requires_real_boolean(self):
        payload = agy.export_store_payload(make_store(), include_creds=True)
        with self.assertRaisesRegex(ValueError, "overwrite 必须是布尔值"):
            agy.import_store_payload(agy.empty_store(), payload, mode="merge", overwrite="false")

    def test_last_switch_roundtrip_and_payload_validation(self):
        source = make_store()
        source["last_switch"] = {"ts": 1234, "email": "one@example.com", "id": "a1"}
        payload = agy.export_store_payload(source, include_creds=True)
        target = agy.empty_store()
        agy.import_store_payload(target, payload, mode="replace")
        self.assertEqual(target["last_switch"], source["last_switch"])

        with self.assertRaisesRegex(ValueError, "account_order"):
            agy.parse_store_payload('{"format":"agykeep","version":1,"accounts":[],"account_order":1}')
        with self.assertRaisesRegex(ValueError, "active"):
            agy.parse_store_payload('{"format":"agykeep","version":1,"accounts":[],"active":[]}')
        legacy = agy.parse_store_payload('{"format":"agy-switch","version":1,"accounts":[]}')
        self.assertEqual(legacy["format"], "agy-switch")
        baton = agy.parse_store_payload('{"format":"agy-baton","version":1,"accounts":[]}')
        self.assertEqual(baton["format"], "agy-baton")

    def test_invalid_format_and_version_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "不是 agykeep"):
            agy.parse_store_payload('{"accounts": []}')
        with self.assertRaisesRegex(ValueError, "不支持的全状态导出版本"):
            agy.parse_store_payload('{"format":"agykeep","version":99,"accounts":[]}')

    def test_import_returns_changes_for_caller_to_save(self):
        source = make_store()
        payload = agy.export_store_payload(source, include_creds=True)
        target = agy.empty_store()
        before = copy.deepcopy(target)
        agy.import_store_payload(target, payload, mode="replace")
        self.assertNotEqual(target, before)


if __name__ == "__main__":
    unittest.main()
