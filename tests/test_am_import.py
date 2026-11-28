#!/usr/bin/env python3
"""从 Antigravity-Manager 导入账号 / 版本检查的回归测试（不访问网络）。"""
import base64
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


def fake_jwt(claims: dict) -> str:
    enc = lambda obj: base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")
    return enc({"alg": "none"}) + "." + enc(claims) + ".sig"


def make_am_account(root: Path, email: str, *, banned=False, disabled=False,
                    plan_tier="PRO", quota_updated=1795508193) -> Path:
    accounts = root / "accounts"
    accounts.mkdir(parents=True, exist_ok=True)
    acc = {
        "id": "am-" + email.split("@")[0],
        "email": email,
        "name": email.split("@")[0],
        "banned": banned,
        "disabled": disabled,
        "validation_blocked": False,
        "token": {
            "access_token": "ya29.am",
            "refresh_token": "1//am-" + email.split("@")[0],
            "id_token": fake_jwt({"sub": "am-sub-" + email.split("@")[0], "email": email}),
            "token_type": "Bearer",
            "expires_in": 3600,
            "expiry_timestamp": 1795510302,
            "email": email,
            "project_id": "aicode-consumers",
        },
        "quota": {
            "subscription_tier": plan_tier,
            "raw_tier": "g1-pro-tier" if plan_tier == "PRO" else "",
            "last_updated": quota_updated,
            "models": [{"name": "m"} for _ in range(3)],
        },
        "_note": "test",
    }
    path = accounts / ("am-" + email.split("@")[0] + ".json")
    path.write_text(json.dumps(acc), "utf-8")
    return path


class AmImportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self._saved = (agy.CONFIG_DIR, agy.STORE_PATH, agy.LOCK_PATH, agy.LIVE_TOKEN)
        agy.CONFIG_DIR = root / "cfg"
        agy.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        agy.STORE_PATH = agy.CONFIG_DIR / "accounts.json"
        agy.LOCK_PATH = agy.CONFIG_DIR / "lock"
        agy.LIVE_TOKEN = agy.CONFIG_DIR / "antigravity-oauth-token"
        agy._STORE_CACHE = None
        agy._STORE_MTIME_NS = 0
        self.am_root = root / "am"
        self.store = agy.get_store()

    def tearDown(self):
        (agy.CONFIG_DIR, agy.STORE_PATH, agy.LOCK_PATH, agy.LIVE_TOKEN) = self._saved
        agy._STORE_CACHE = None
        agy._STORE_MTIME_NS = 0
        self.tmp.cleanup()

    def test_scan_and_convert(self):
        make_am_account(self.am_root, "a@example.com")
        items = agy.am_accounts(self.am_root)
        self.assertEqual([it["email"] for it in items], ["a@example.com"])
        self.assertEqual(items[0]["plan"], "Google AI Pro")
        self.assertEqual(items[0]["models"], 3)
        cred = agy.am_account_to_credential(items[0])
        self.assertEqual(cred["id_token_email"], "a@example.com")
        self.assertEqual(cred["token"]["refresh_token"], "1//am-a")
        self.assertTrue(cred["token"]["expiry"])
        self.assertIn("id_token", cred)

    def test_import_into_store(self):
        make_am_account(self.am_root, "a@example.com")
        make_am_account(self.am_root, "b@example.com")
        added = agy.import_am_accounts(self.store, source=self.am_root)
        self.assertEqual(sorted(added), ["a@example.com", "b@example.com"])
        emails = sorted(agy.account_email(a) for a in self.store["accounts"].values())
        self.assertEqual(emails, ["a@example.com", "b@example.com"])
        acct = next(a for a in self.store["accounts"].values()
                    if agy.account_email(a) == "a@example.com")
        self.assertEqual(acct.get("imported_from"), "antigravity-manager")
        self.assertEqual(acct.get("plan"), "Google AI Pro")
        self.assertEqual(acct.get("last_quota_at"), 1795508193)
        # 导入不应改变当前活跃账号
        self.assertIsNone(self.store.get("active"))
        # 再导一次不应重复
        before = len(self.store["accounts"])
        agy.import_am_accounts(self.store, source=self.am_root)
        self.assertEqual(len(self.store["accounts"]), before)

    def test_import_skips_banned_and_filters_email(self):
        make_am_account(self.am_root, "bad@example.com", banned=True)
        make_am_account(self.am_root, "good@example.com")
        added = agy.import_am_accounts(self.store, source=self.am_root)
        self.assertEqual(added, ["good@example.com"])
        added2 = agy.import_am_accounts(self.store, emails=["nobody@example.com"], source=self.am_root)
        self.assertEqual(added2, [])

    def test_existing_not_overwritten_by_default(self):
        make_am_account(self.am_root, "dup@example.com")
        agy.import_am_accounts(self.store, source=self.am_root)
        acct = next(a for a in self.store["accounts"].values()
                    if agy.account_email(a) == "dup@example.com")
        acct["credential"]["token"]["access_token"] = "ya29.fresh"
        skipped = []
        added = agy.import_am_accounts(self.store, source=self.am_root, skipped=skipped)
        self.assertEqual(added, [])
        self.assertEqual(skipped, ["dup@example.com"])
        self.assertEqual(acct["credential"]["token"]["access_token"], "ya29.fresh")
        added = agy.import_am_accounts(self.store, source=self.am_root, overwrite=True)
        self.assertEqual(added, ["dup@example.com"])
        self.assertEqual(acct["credential"]["token"]["access_token"], "ya29.am")

    def test_version_key(self):
        self.assertGreater(agy._version_key("0.10.0"), agy._version_key("0.9.9"))
        self.assertEqual(agy._version_key("v0.9.0"), (0, 9, 0))
        self.assertGreater(agy._version_key("1.0.0"), agy._version_key("0.99.99"))


def _git(args, cwd):
    subprocess.run(["git"] + args, cwd=cwd, check=True,
                   capture_output=True, text=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
                        "PATH": "/usr/local/bin:/usr/bin:/bin"})


class UpdateCheckTest(unittest.TestCase):
    def test_check_update_reads_remote_tags(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = Path(tmp.name)
            remote = root / "remote.git"
            work = root / "work"
            subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
            subprocess.run(["git", "init", "-q", str(work)], check=True)
            (work / "f.txt").write_text("x")
            _git(["add", "."], work)
            _git(["commit", "-q", "-m", "init"], work)
            _git(["remote", "add", "origin", str(remote)], work)
            _git(["tag", "v0.1.0"], work)
            _git(["tag", "v9.9.9"], work)
            _git(["push", "-q", "origin", "--tags"], work)
            info = agy.check_update(repo=work)
            self.assertEqual(info["latest"], "9.9.9")
            self.assertEqual(info["current"], agy.VERSION)
            self.assertTrue(info["has_update"])
            self.assertFalse(info["error"])
        finally:
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main(verbosity=2)
