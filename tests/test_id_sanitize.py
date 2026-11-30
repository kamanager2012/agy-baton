#!/usr/bin/env python3
"""账号 id 写入边界统一校验：历史库迁移、upsert 新账号、save_store 兜底。"""
import base64
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402

BAD = "x');window.__xss=1;//"


def token_with(payload: dict) -> str:
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    return "eyJhbGciOiJub25lIn0." + body + "."


class StoreIdSanitizeTest(unittest.TestCase):
    def test_normalize_migrates_unsafe_ids_and_references(self):
        data = {
            "version": 1, "active": BAD,
            "accounts": {BAD: {"id": BAD, "email": "a@example.com"}},
            "switch_log": [{"ts": 1, "id": BAD, "prev_id": BAD, "email": "a@example.com"}],
            "last_switch": {"id": BAD, "ts": 1},
        }
        out = agy._normalize_store(data)
        new_id = next(iter(out["accounts"]))
        self.assertTrue(agy._valid_account_id(new_id))
        self.assertEqual(out["accounts"][new_id]["id"], new_id)
        self.assertEqual(out["active"], new_id)
        self.assertEqual(out["switch_log"][0]["id"], new_id)
        self.assertEqual(out["switch_log"][0]["prev_id"], new_id)
        self.assertEqual(out["last_switch"]["id"], new_id)

    def test_orphan_unsafe_refs_are_cleared(self):
        data = {"version": 1, "active": BAD,
                "accounts": {"a1": {"id": "a1", "email": "a@example.com"}},
                "switch_log": [{"ts": 1, "id": BAD, "prev_id": BAD,
                                "email": "a@example.com"}],
                "last_switch": {"id": BAD, "prev_id": BAD, "ts": 1}}
        out = agy._normalize_store(data)
        self.assertIsNone(out["active"])
        self.assertEqual(out["switch_log"][0]["id"], "")
        self.assertEqual(out["switch_log"][0]["prev_id"], "")
        self.assertEqual(out["last_switch"]["id"], "")
        self.assertEqual(out["last_switch"]["prev_id"], "")

    def test_migration_does_not_overwrite_existing_valid_key(self):
        data = {"version": 1, "active": "a1", "accounts": {
            BAD: {"id": "a1", "email": "evil@example.com"},
            "a1": {"id": "a1", "email": "good@example.com"},
        }}
        out = agy._normalize_store(data)
        self.assertEqual(len(out["accounts"]), 2)
        self.assertTrue(all(agy._valid_account_id(k) for k in out["accounts"]))
        self.assertEqual({a["email"] for a in out["accounts"].values()},
                         {"evil@example.com", "good@example.com"})

    def test_save_store_rejects_unsafe_id_from_any_caller(self):
        self.addCleanup(lambda: (setattr(agy, "_STORE_CACHE", None),
                                 setattr(agy, "_STORE_MTIME_NS", -1)))
        with tempfile.TemporaryDirectory(prefix="agy-switch-id-save-") as td:
            root = Path(td)
            config = root / "config"
            config.mkdir()
            store_path = config / "accounts.json"
            with mock.patch("agy_switch.state.CONFIG_DIR", config), \
                 mock.patch("agy_switch.state.STORE_PATH", store_path), \
                 mock.patch("agy_switch.state.LOCK_PATH", config / "agy-switch.lock"):
                store = {"version": 1, "active": BAD,
                         "accounts": {BAD: {"id": BAD, "email": "a@example.com"}}}
                agy.save_store(store)
                on_disk = json.loads(store_path.read_text("utf-8"))
            key = next(iter(on_disk["accounts"]))
            self.assertTrue(agy._valid_account_id(key))
            self.assertEqual(on_disk["accounts"][key]["id"], key)
            self.assertEqual(on_disk["active"], key)

    def test_upsert_live_with_unsafe_sub_uses_safe_id(self):
        cred = {
            "id_token": token_with({"sub": BAD, "email": "x@example.com"}),
            "token": {"access_token": "ya29.x", "refresh_token": "1//x"},
        }
        store = agy.empty_store()
        aid = agy.upsert_live(store, cred)
        self.assertTrue(agy._valid_account_id(aid))
        self.assertIn(aid, store["accounts"])
        self.assertEqual(store["accounts"][aid]["email"], "x@example.com")


if __name__ == "__main__":
    unittest.main()
