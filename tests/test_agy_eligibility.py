#!/usr/bin/env python3
"""agy 客户端资格（loadCodeAssist.ineligibleTiers）判定测试，纯离线。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


class AgyEligibilityTest(unittest.TestCase):
    def test_no_plan_is_eligible(self):
        for plan in (None, {}, {"ineligibleTiers": None}, {"ineligibleTiers": []}):
            got = agy.agy_eligibility_from_plan(plan)
            self.assertTrue(got["eligible"], plan)
            self.assertEqual(got["code"], "")
            self.assertEqual(got["reason"], "")

    def test_unsupported_location_blocks(self):
        plan = {"ineligibleTiers": [{
            "reasonCode": "UNSUPPORTED_LOCATION",
            "reasonMessage": "Your current account is not eligible, because it is not currently available in your location.\nhttps://x",
            "tierId": "free-tier",
        }]}
        got = agy.agy_eligibility_from_plan(plan)
        self.assertFalse(got["eligible"])
        self.assertEqual(got["code"], "UNSUPPORTED_LOCATION")
        self.assertIn("not eligible", got["reason"])
        self.assertNotIn("\n", got["reason"])

    def test_validation_required_also_blocks(self):
        got = agy.agy_eligibility_from_plan(
            {"ineligibleTiers": [{"reasonCode": "VALIDATION_REQUIRED", "tierId": "free-tier"}]})
        self.assertFalse(got["eligible"])
        self.assertEqual(got["code"], "VALIDATION_REQUIRED")

    def test_location_preferred_over_other_reasons(self):
        plan = {"ineligibleTiers": [
            {"reasonCode": "SOMETHING_ELSE", "tierId": "free-tier"},
            {"reasonCode": "UNSUPPORTED_LOCATION", "tierId": "free-tier",
             "reasonMessage": "not available in your location"},
        ]}
        got = agy.agy_eligibility_from_plan(plan)
        self.assertEqual(got["code"], "UNSUPPORTED_LOCATION")


class CheckEligibilityTest(unittest.TestCase):
    """check_agy_eligibility：只 mock 网络与存储，验证标记与返回结构。"""

    def setUp(self):
        self._saved = {
            "ensure_fresh": agy.ensure_fresh,
            "http_json": agy.http_json,
            "save_store": agy.save_store,
            "user_agent": agy.user_agent,
        }
        agy.save_store = lambda store: None
        agy.user_agent = lambda: "test-ua"
        agy.ensure_fresh = lambda st, acct: acct["credential"]

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(agy, k, v)

    @staticmethod
    def _store():
        return {"accounts": {
            "a1": {"id": "a1", "email": "ok@example.com",
                   "credential": {"token": {"access_token": "tok-ok"}}},
            "a2": {"id": "a2", "email": "bad@example.com",
                   "credential": {"token": {"access_token": "tok-bad"}}},
        }}

    def test_marks_blocked_account(self):
        store = self._store()

        def fake_http(url, payload=None, token=None, ua=None):
            if token == "tok-bad":
                return 200, {"ineligibleTiers": [{"reasonCode": "UNSUPPORTED_LOCATION",
                                                  "reasonMessage": "not available in your location"}]}
            return 200, {"ineligibleTiers": None}

        agy.http_json = fake_http
        r = agy.check_agy_eligibility(store)
        self.assertEqual(r["checked"], 2)
        self.assertEqual([b["email"] for b in r["blocked"]], ["bad@example.com"])
        self.assertEqual(r["failed"], [])
        self.assertFalse(store["accounts"]["a2"]["agy_eligible"])
        self.assertTrue(store["accounts"]["a1"]["agy_eligible"])
        self.assertEqual(store["accounts"]["a2"]["agy_ineligible_code"], "UNSUPPORTED_LOCATION")
        self.assertGreater(store["accounts"]["a2"]["agy_checked_at"], 0)

    def test_http_error_recorded_as_failed(self):
        store = self._store()
        agy.http_json = lambda url, payload=None, token=None, ua=None: (500, {"error": "boom"})
        r = agy.check_agy_eligibility(store)
        self.assertEqual(r["checked"], 0)
        self.assertEqual(len(r["failed"]), 2)
        self.assertIn("agy_check_error", store["accounts"]["a1"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
