#!/usr/bin/env python3
"""切换守卫的回归测试：带「不可用」标记的账号也必须允许切换（只警告）。

背景：地区/订阅标记来自上一次配额快照，可能是过期或误判（acct-e 案例）。
旧版 switch_to 在这里直接 SystemExit，用户看到「切换会被拒绝」；AM 从不阻止切换。
"""
from __future__ import annotations
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


def fake_account(store: dict, email: str, flags: dict | None = None) -> dict:
    aid = "email:" + email
    acct = {
        "id": aid,
        "email": email,
        "created_at": int(agy.now()),
        "credential": {
            "token": {
                "access_token": "ya29.fake",
                "refresh_token": "1//fake-" + email.split("@")[0],
                "token_type": "Bearer",
                "expiry": agy.rfc3339(agy.now() + 3600),
                "expires_in": 3600,
            },
            "auth_method": "consumer",
            "id_token_email": email,
        },
    }
    acct.update(flags or {})
    store["accounts"][aid] = acct
    return acct


class SwitchGuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self._saved = (agy.CONFIG_DIR, agy.STORE_PATH, agy.LOCK_PATH, agy.LIVE_TOKEN)
        agy.CONFIG_DIR = root
        agy.STORE_PATH = root / "accounts.json"
        agy.LOCK_PATH = root / "lock"
        agy.LIVE_TOKEN = root / "antigravity-oauth-token"
        self.store = agy.get_store()

    def tearDown(self):
        (agy.CONFIG_DIR, agy.STORE_PATH, agy.LOCK_PATH, agy.LIVE_TOKEN) = self._saved
        self.tmp.cleanup()

    def _switch(self, needle: str):
        return agy.switch_to(needle, self.store, sync=False, do_refresh=False,
                             verbose=False, keyring=False, full_sync=False, restart=False)

    def test_ineligible_account_still_switchable_with_warning(self):
        acct = fake_account(self.store, "flagged@example.com", {
            "ineligible_reason": "UNSUPPORTED_LOCATION：not available in your location",
            "ineligible_code": "UNSUPPORTED_LOCATION",
        })
        agy.save_store(self.store)
        got = self._switch("flagged@example.com")
        self.assertEqual(got["id"], acct["id"])
        self.assertEqual(self.store["active"], acct["id"])
        self.assertIn("不可用", got.get("_switch_warning") or "")
        live = agy.read_live_credential()
        self.assertEqual((live.get("token") or {}).get("refresh_token"), "1//fake-flagged")

    def test_clean_account_switches_without_warning(self):
        acct = fake_account(self.store, "clean@example.com")
        agy.save_store(self.store)
        got = self._switch("clean@example.com")
        self.assertEqual(got["id"], acct["id"])
        self.assertFalse(got.get("_switch_warning"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
