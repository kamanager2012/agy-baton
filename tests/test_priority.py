#!/usr/bin/env python3
"""账号优先级：默认值、族级覆盖、以及「同档位内按优先级决胜」。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


def quota(gem: float, cla: float) -> dict:
    return {"groups": [
        {"name": "Gemini 4 / 3.8", "family": "gemini", "buckets": [
            {"id": "gemini-5h", "remaining": gem},
            {"id": "gemini-weekly", "remaining": gem}]},
        {"name": "Claude 5.5 / GPT", "family": "claude", "buckets": [
            {"id": "3p-5h", "remaining": cla},
            {"id": "3p-weekly", "remaining": cla}]},
    ]}


def acct(aid: str, **kw) -> dict:
    base = {"id": aid, "email": aid + "@example.com"}
    base.update(kw)
    return base


class AccountPriorityTest(unittest.TestCase):
    def test_defaults_and_family_override(self):
        self.assertEqual(agy.account_priority({}), 50)
        self.assertEqual(agy.account_priority({"priority": 7}), 7)
        self.assertEqual(agy.account_priority({"priority": 7, "priority_gemini": 3}, "gemini"), 3)
        self.assertEqual(agy.account_priority({"priority": 7, "priority_gemini": 3}, "claude"), 7)
        self.assertEqual(agy.account_priority({"priority_gemini": 3}, "gemini"), 3)  # 没默认值也生效

    def test_out_of_range_is_ignored(self):
        self.assertEqual(agy.account_priority({"priority": 0}), 50)
        self.assertEqual(agy.account_priority({"priority": 101}), 50)
        self.assertEqual(agy.account_priority({"priority": "abc"}), 50)
        self.assertEqual(agy.account_priority({"priority": 50, "priority_claude": 999}, "claude"), 50)

    def test_priority_breaks_tie_inside_band(self):
        store = {"accounts": {
            "a1": acct("a1", priority=20), "a2": acct("a2", priority=10)}}
        quotas = {"a1": quota(0.82, 0.5), "a2": quota(0.80, 0.5)}
        rec = agy.recommend_account(store, quotas)
        self.assertEqual(rec["gemini"]["id"], "a2")          # 同为 8 档，优先级小的赢
        self.assertEqual(rec["gemini"]["priority"], 10)

    def test_band_beats_priority(self):
        store = {"accounts": {
            "a1": acct("a1", priority=90), "a2": acct("a2", priority=5)}}
        quotas = {"a1": quota(0.95, 0.5), "a2": quota(0.80, 0.5)}
        rec = agy.recommend_account(store, quotas)
        self.assertEqual(rec["gemini"]["id"], "a1")          # 余量高一个档，优先级再低也赢

    def test_unknown_bucket_ids_do_not_crash_recommend(self):
        # Ultra/新档位可能使用不认识的 bucketId；不能让 overall 对空分数取 min。
        store = {"accounts": {"a1": acct("a1")}}
        quotas = {"a1": {"groups": [
            {"name": "Ultra", "family": "gemini", "buckets": [
                {"id": "helium-gemini-5h", "remaining": 0.8}]},
            {"name": "Ultra", "family": "claude", "buckets": [
                {"id": "helium-3p-weekly", "remaining": 0.7}]},
        ]}}
        rec = agy.recommend_account(store, quotas)
        self.assertIsNone(rec["overall"])
        self.assertEqual(rec["candidates"], 0)

    def test_overall_prefers_balanced_over_single_family_peak(self):
        store = {"accounts": {
            "a1": acct("a1"), "a2": acct("a2")}}
        quotas = {"a1": quota(1.0, 0.0), "a2": quota(0.9, 0.9)}
        rec = agy.recommend_account(store, quotas)
        self.assertEqual(rec["overall"]["id"], "a2")
        self.assertAlmostEqual(rec["overall"]["score"], 90.0, places=1)

    def test_families_ranked_independently(self):
        store = {"accounts": {
            "a1": acct("a1", priority_gemini=1, priority_claude=99),
            "a2": acct("a2", priority_gemini=99, priority_claude=1)}}
        quotas = {"a1": quota(0.9, 0.3), "a2": quota(0.3, 0.9)}
        rec = agy.recommend_account(store, quotas)
        self.assertEqual(rec["gemini"]["id"], "a1")
        self.assertEqual(rec["claude"]["id"], "a2")
        self.assertIsNotNone(rec["overall"])


if __name__ == "__main__":
    unittest.main()
