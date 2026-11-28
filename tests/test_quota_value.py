#!/usr/bin/env python3
"""周额度折价：只认已知套餐，取两个周额度里更紧的那个。"""
from __future__ import annotations
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


def quota(plan: str, gem: float | None, cla: float | None) -> dict:
    buckets = []
    if gem is not None:
        buckets.append({"id": "gemini-weekly", "remaining": gem})
    groups = [{"name": "Gemini", "family": "gemini", "buckets": buckets + [
        {"id": "gemini-5h", "remaining": gem if gem is not None else 0}]}]
    if cla is not None:
        groups.append({"name": "Claude", "family": "claude", "buckets": [
            {"id": "3p-weekly", "remaining": cla}, {"id": "3p-5h", "remaining": cla}]})
    return {"plan": plan, "groups": groups}


class QuotaValueTest(unittest.TestCase):
    def test_pro_takes_min_weekly(self):
        out = agy.quota_week_value(quota("Google AI Pro", 0.5, 0.2))
        self.assertEqual(out["plan_usd"], 20.0)
        self.assertEqual(out["weekly_remaining"], 0.2)
        self.assertAlmostEqual(out["weekly_value_usd"], round(20 / 4.345 * 0.2, 2))
        self.assertAlmostEqual(out["weekly_value_cny"], round(20 / 4.345 * 0.2 * agy.USD_CNY_RATE, 2))
        self.assertGreater(out["token_equivalent"], 0)
        self.assertEqual(out["price_version"], agy.MODEL_PRICE_VERSION)

    def test_ultra_price(self):
        self.assertEqual(agy.quota_week_value(quota("Google AI Ultra", 0.1, None))["plan_usd"], 250.0)

    def test_unknown_plan_is_none(self):
        self.assertIsNone(agy.quota_week_value(quota("Free", 0.5, None)))
        self.assertIsNone(agy.quota_week_value({"plan": ""}))

    def test_no_weekly_bucket_is_none(self):
        self.assertIsNone(agy.quota_week_value({"plan": "Google AI Pro", "groups": []}))


if __name__ == "__main__":
    unittest.main()
