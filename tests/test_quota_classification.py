#!/usr/bin/env python3
"""配额 / 账号资格判定的回归测试（不访问网络）。

背景：loadCodeAssist 的 ineligibleTiers 描述的是「某个 tier 不适用」，
例如 "free-tier 在你所在地区不可用"。付费账号仍有 paidTier、配额接口也返回 200，
旧逻辑把任意 ineligibleTiers 当账号级封禁，导致 acct-e 被误判「地区不支持」。

运行：python3 -m unittest discover -s tests -v
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


def make_account(store: dict, email: str = "paid@example.com") -> dict:
    aid = "email:" + email
    store["accounts"][aid] = {
        "id": aid,
        "email": email,
        "created_at": int(agy.now()),
        "credential": {
            "token": {
                "access_token": "ya29.fake",
                "refresh_token": "1//fake",
                "token_type": "Bearer",
                "expiry": agy.rfc3339(agy.now() + 3600),
                "expires_in": 3600,
            },
            "auth_method": "consumer",
            "id_token_email": email,
        },
    }
    return store["accounts"][aid]


PAID_TIER = {"id": "g1-pro-tier", "name": "Google AI Pro"}
FREE_TIER_LOCATION = {
    "reasonCode": "UNSUPPORTED_LOCATION",
    "reasonMessage": "Your current account is not eligible for Antigravity, because it is not currently available in your location.",
    "tierId": "free-tier",
    "tierName": "Antigravity",
}
VALIDATION_TIER = {
    "reasonCode": "VALIDATION_REQUIRED",
    "reasonMessage": "Verify your account to continue",
    "validationUrl": "https://accounts.google.com/verify",
}

QUOTA_OK = {
    "groups": [
        {
            "displayName": "Gemini Models",
            "buckets": [
                {"bucketId": "gemini-5h", "window": "5h", "remainingFraction": 0.82, "resetTime": "2026-11-24T12:01:20Z"},
                {"bucketId": "gemini-weekly", "window": "weekly", "remainingFraction": 0.93, "resetTime": "2026-12-01T08:16:39Z"},
            ],
        }
    ]
}


class QuotaClassificationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self._saved = (agy.CONFIG_DIR, agy.STORE_PATH, agy.LOCK_PATH)
        agy.CONFIG_DIR = root
        agy.STORE_PATH = root / "accounts.json"
        agy.LOCK_PATH = root / "lock"
        self.store = agy.get_store()
        self.acct = make_account(self.store)
        self._orig_http_json = agy.http_json
        self.responses = {}

    def tearDown(self):
        agy.http_json = self._orig_http_json
        (agy.CONFIG_DIR, agy.STORE_PATH, agy.LOCK_PATH) = self._saved
        self.tmp.cleanup()

    def _mock(self, mapping):
        """mapping: method -> (status, payload)"""
        def fake(url, payload=None, token=None, ua=None, **kw):
            method = url.rsplit(":", 1)[-1]
            return mapping.get(method, (200, {}))
        agy.http_json = fake

    def test_quota_200_with_free_tier_location_is_not_blocked(self):
        """核心回归：配额 200 + ineligibleTiers(free-tier 地区限制) 仍视为可用。"""
        self._mock({
            "retrieveUserQuotaSummary": (200, QUOTA_OK),
            "loadCodeAssist": (200, {"paidTier": PAID_TIER,
                                     "allowedTiers": [{"id": "standard-tier", "isDefault": True}],
                                     "ineligibleTiers": [FREE_TIER_LOCATION]}),
            "fetchAvailableModels": (200, {"models": {}}),
        })
        res = agy.fetch_quota(self.store, self.acct)
        self.assertIsNone(res.get("error"), res)
        self.assertNotIn("ineligible", res)
        self.assertEqual(res.get("plan"), "Google AI Pro")
        self.assertEqual(res.get("tier"), "g1-pro-tier")
        self.assertEqual(len(res.get("groups") or []), 1)
        self.assertIn("UNSUPPORTED_LOCATION", (res.get("ineligible_advisory") or ""))
        # 不应写入账号级无权限标记
        acct = agy.get_store()["accounts"][self.acct["id"]]
        for key in ("ineligible_reason", "ineligible_code", "ineligible_url"):
            self.assertNotIn(key, acct)

    def test_quota_200_clears_stale_ineligible_flags(self):
        self.acct["ineligible_code"] = "UNSUPPORTED_LOCATION"
        self.acct["ineligible_reason"] = "old"
        self.acct["ineligible_url"] = "https://old"
        agy.save_store(self.store)
        self._mock({
            "retrieveUserQuotaSummary": (200, QUOTA_OK),
            "loadCodeAssist": (200, {"paidTier": PAID_TIER}),
            "fetchAvailableModels": (200, {"models": {}}),
        })
        res = agy.fetch_quota(self.store, self.acct)
        self.assertIsNone(res.get("error"))
        acct = agy.get_store()["accounts"][self.acct["id"]]
        for key in ("ineligible_reason", "ineligible_code", "ineligible_url"):
            self.assertNotIn(key, acct)

    def test_quota_403_validation_keeps_verify_url(self):
        self._mock({
            "retrieveUserQuotaSummary": (
                403,
                {"error": {"code": 403, "message": "Verify your account to continue."}},
            ),
            "loadCodeAssist": (200, {"ineligibleTiers": [VALIDATION_TIER]}),
            "fetchAvailableModels": (200, {"models": {}}),
        })
        res = agy.fetch_quota(self.store, self.acct)
        self.assertTrue(res.get("error"))
        self.assertEqual(res.get("ineligible_code"), "VALIDATION_REQUIRED")
        self.assertEqual(res.get("ineligible_url"), "https://accounts.google.com/verify")

    def test_quota_403_subscription_required_uses_quota_message(self):
        self._mock({
            "retrieveUserQuotaSummary": (
                403,
                {"error": {"code": 403, "message": "You do not have a valid license of this product. (#3501)",
                           "status": "PERMISSION_DENIED"}},
            ),
            "loadCodeAssist": (200, {"ineligibleTiers": [{
                "reasonCode": "UNSUPPORTED_CLIENT",
                "reasonMessage": "This client is no longer supported for Gemini Code Assist for individuals.",
            }]}),
            "fetchAvailableModels": (200, {"models": {}}),
        })
        res = agy.fetch_quota(self.store, self.acct)
        self.assertTrue(res.get("error"))
        # 非验证类原因：不提供验证链接，错误信息保留配额接口的原始说明
        self.assertIsNone(res.get("ineligible_url"))
        self.assertIn("valid license", res.get("error"))
        self.assertIn("UNSUPPORTED_CLIENT", res.get("error"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
