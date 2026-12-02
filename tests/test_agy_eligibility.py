#!/usr/bin/env python3
"""agy 客户端资格（loadCodeAssist.ineligibleTiers）判定测试，纯离线。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agykeep as agy  # noqa: E402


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


if __name__ == "__main__":
    unittest.main(verbosity=2)
