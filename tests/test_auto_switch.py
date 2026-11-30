#!/usr/bin/env python3
"""额度耗尽守夜：日志识别、选号（跳过当前号）、冷却与连切上限。"""
import argparse
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


def quota(gem: float) -> dict:
    return {"plan": "Google AI Pro", "groups": [
        {"name": "Gemini", "family": "gemini", "buckets": [
            {"id": "gemini-5h", "remaining": gem, "cadence": "5h", "window_minutes": 300},
            {"id": "gemini-weekly", "remaining": gem, "cadence": "周", "window_minutes": 10080}]}]}


class WatchLogTest(unittest.TestCase):
    def test_only_new_lines_are_read(self):
        tmp = Path(tempfile.mkdtemp(prefix="agy-watch-"))
        log = tmp / "cli-1.log"
        log.write_text("old RESOURCE_EXHAUSTED (code 429): Individual quota reached\n", "utf-8")
        offsets = {str(log): log.stat().st_size}
        self.assertEqual(agy.watch_log_tail([log], offsets), [])
        with log.open("a", encoding="utf-8") as fh:
            fh.write("x RESOURCE_EXHAUSTED (code 429): Third-party quota reached\n")
        hits = agy.watch_log_tail([log], offsets)
        self.assertEqual(len(hits), 1)
        self.assertIn("Third-party", hits[0])


class LogQuotaFamilyTest(unittest.TestCase):
    def test_individual_is_gemini_and_third_party_is_claude(self):
        self.assertEqual(agy._log_quota_family(["RESOURCE_EXHAUSTED (code 429): Individual quota reached"]),
                         "gemini")
        self.assertEqual(agy._log_quota_family(["RESOURCE_EXHAUSTED (code 429): Third-party quota reached"]),
                         "claude")

    def test_mixed_or_unknown_is_none(self):
        self.assertIsNone(agy._log_quota_family([
            "Individual quota reached", "Third-party quota reached"]))
        self.assertIsNone(agy._log_quota_family(["quota reached"]))
        self.assertIsNone(agy._log_quota_family(["user mentioned Claude and Gemini"]))


class ServeWatchTickTest(unittest.TestCase):
    """serve 内置守夜：关闭时只推进日志偏移、绝不动手。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-serve-watch-"))
        self._log_dir = agy.LOG_DIR
        agy.LOG_DIR = self.tmp
        self.log = self.tmp / "cli-1.log"
        self.log.write_text("", "utf-8")
        self.store = {"accounts": {"a1": {"id": "a1", "email": "a1@example.com"},
                                   "a2": {"id": "a2", "email": "a2@example.com"}},
                      "active": "a1", "settings": {}}
        self.saved = {n: getattr(agy, n) for n in
                      ("get_store", "cached_quotas", "quota_stale_ids", "auto_switch_react")}
        agy.get_store = lambda: self.store
        agy.cached_quotas = lambda store: {}
        agy.quota_stale_ids = lambda store: []
        self.reacted = []
        agy.auto_switch_react = lambda store, **kw: self.reacted.append(kw) or {"action": "switched"}
        self.offsets = {str(self.log): self.log.stat().st_size}

    def tearDown(self):
        agy.LOG_DIR = self._log_dir
        for name, value in self.saved.items():
            setattr(agy, name, value)

    def _trigger(self):
        with self.log.open("a", encoding="utf-8") as fh:
            fh.write("RESOURCE_EXHAUSTED (code 429): Individual quota reached\n")

    def test_disabled_only_advances_offsets(self):
        self._trigger()
        self.assertEqual(agy._serve_watch_tick(self.offsets, {}), {"action": "disabled"})
        self.assertEqual(self.reacted, [])

    def test_enabled_reacts(self):
        self.store["settings"] = {"auto_switch": True}
        self._trigger()
        self.assertEqual(agy._serve_watch_tick(self.offsets, {}), {"action": "switched"})
        self.assertEqual(len(self.reacted), 1)
    def test_busy_log_trigger_is_retried_in_log_only_mode(self):
        self.store["settings"] = {"auto_switch": True, "auto_switch_quota": False}
        calls = []

        def react(store, **kw):
            calls.append(kw)
            return {"action": "busy"} if len(calls) == 1 else {"action": "switched"}

        agy.auto_switch_react = react
        self._trigger()
        state = {}
        self.assertEqual(agy._serve_watch_tick(self.offsets, state)["action"], "busy")
        self.assertEqual(state["pending_reason"], "日志 429")
        self.assertEqual(agy._serve_watch_tick(self.offsets, state)["action"], "switched")
        self.assertEqual(len(calls), 2)
        self.assertNotIn("pending_reason", state)


class AutoSwitchTest(unittest.TestCase):
    def setUp(self):
        self.store = {"accounts": {
            "a1": {"id": "a1", "email": "a1@example.com"},
            "a2": {"id": "a2", "email": "a2@example.com"}}, "active": "a1",
            "settings": {"auto_switch_idle_only": False}}
        self.quotas = {"a1": quota(0.1), "a2": quota(0.9)}
        self.switched = []
        self.saved = {n: getattr(agy, n) for n in
                      ("switch_to", "restart_agy_sessions", "notify_if_enabled",
                       "audit_log", "get_store", "save_store")}

        def fake_switch(needle, store, **kw):
            self.switched.append(needle)
            store["active"] = needle
            return store["accounts"][needle]

        agy.switch_to = fake_switch
        self.restart_kw = {}
        agy.restart_agy_sessions = lambda *a, **kw: (
            self.restart_kw.update(kw), {"respawned": ["p1"], "killed": 0})[1]
        agy.notify_if_enabled = lambda *a, **kw: False
        agy.audit_log = lambda *a, **kw: None
        agy.get_store = lambda: self.store
        agy.save_store = lambda st: None

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(agy, name, value)

    def test_pick_skips_active(self):
        target = agy.pick_auto_target(self.store, self.quotas)
        self.assertEqual(target["id"], "a2")

    def test_pick_none_when_all_exhausted(self):
        self.assertIsNone(agy.pick_auto_target(
            self.store, {"a1": quota(0.0), "a2": quota(0.0)}))

    def test_switch_and_respawn(self):
        state = {}
        res = agy.auto_switch_react(self.store, state=state, quotas=self.quotas)
        self.assertEqual(res["action"], "switched")
        self.assertEqual(self.switched, ["a2"])
        self.assertEqual(res["respawned"], ["p1"])
        self.assertEqual(state["hops"], 1)

    def test_respawn_only_existing_panes(self):
        agy.auto_switch_react(self.store, state={}, quotas=self.quotas)
        self.assertIs(self.restart_kw.get("respawn_bare"), False)
        self.assertIs(self.restart_kw.get("kill_bare"), False)

    def test_cooldown_blocks_repeat(self):
        state = {"last_switch": agy.now()}
        res = agy.auto_switch_react(self.store, state=state, quotas=self.quotas)
        self.assertEqual(res["action"], "cooldown")
        self.assertEqual(self.switched, [])

    def test_dry_run_does_not_switch(self):
        res = agy.auto_switch_react(self.store, dry_run=True, quotas=self.quotas)
        self.assertEqual(res["action"], "would-switch")
        self.assertEqual(res["id"], "a2")
        self.assertEqual(self.switched, [])

    def test_hop_limit_stops(self):
        res = agy.auto_switch_react(self.store, state={"hops": 3}, quotas=self.quotas)
        self.assertEqual(res["action"], "stopped")
        self.assertEqual(self.switched, [])


    def test_family_aware_pick_avoids_other_family_dominant(self):
        self.store["accounts"]["a3"] = {"id": "a3", "email": "a3@example.com"}
        quotas = {
            "a1": quota(0.0),
            "a2": {"groups": [
                {"name": "Gemini", "family": "gemini", "buckets": [
                    {"id": "gemini-5h", "remaining": 0.1},
                    {"id": "gemini-weekly", "remaining": 0.1}]},
                {"name": "Claude", "family": "claude", "buckets": [
                    {"id": "3p-5h", "remaining": 1.0},
                    {"id": "3p-weekly", "remaining": 1.0}]}]},
            "a3": {"groups": [
                {"name": "Gemini", "family": "gemini", "buckets": [
                    {"id": "gemini-5h", "remaining": 0.8},
                    {"id": "gemini-weekly", "remaining": 0.8}]},
                {"name": "Claude", "family": "claude", "buckets": [
                    {"id": "3p-5h", "remaining": 0.1},
                    {"id": "3p-weekly", "remaining": 0.1}]}]},
        }
        # 429 来自 Gemini：应选 Gemini 高的 a3，而不是 Claude 高的 a2。
        self.assertEqual(agy.pick_auto_target(self.store, quotas, family="gemini")["id"], "a3")
        # 429 来自 Claude：应选 Claude 高的 a2。
        self.assertEqual(agy.pick_auto_target(self.store, quotas, family="claude")["id"], "a2")

    def test_priority_strategy_uses_account_priority(self):
        self.store["accounts"]["a3"] = {"id": "a3", "email": "a3@example.com", "priority": 1}
        quotas = {"a1": quota(0.1), "a2": quota(0.9), "a3": quota(0.4)}
        self.assertEqual(agy.pick_auto_target(self.store, quotas, strategy="priority")["id"], "a3")

    def test_round_robin_visits_all_candidates(self):
        self.store["accounts"]["a3"] = {"id": "a3", "email": "a3@example.com", "priority": 2}
        self.store["accounts"]["a4"] = {"id": "a4", "email": "a4@example.com", "priority": 3}
        quotas = {"a1": quota(0.1), "a2": quota(0.9), "a3": quota(0.7), "a4": quota(0.5)}
        seen = []
        state = {}
        for _ in range(3):
            target = agy.pick_auto_target(self.store, quotas, strategy="round_robin", state=state)
            seen.append(target["id"])
            state["last_target"] = target["id"]
        self.assertEqual(len(set(seen)), 3)

    def test_reserve_filters_low_weekly_candidates(self):
        self.assertIsNone(agy.pick_auto_target(self.store, self.quotas, reserve=0.95))

    def test_family_reserve_only_checks_target_family_weekly(self):
        quotas = {"a1": quota(0.0), "a2": {"groups": [
            {"name": "Gemini", "family": "gemini", "buckets": [
                {"id": "gemini-5h", "remaining": 0.8},
                {"id": "gemini-weekly", "remaining": 0.8}]},
            {"name": "Claude", "family": "claude", "buckets": [
                {"id": "3p-5h", "remaining": 0.8},
                {"id": "3p-weekly", "remaining": 0.1}]},
        ]}}
        self.assertIsNotNone(agy.pick_auto_target(self.store, quotas, reserve=0.5, family="gemini"))
        self.assertIsNone(agy.pick_auto_target(self.store, quotas, reserve=0.5, family="claude"))

    def test_busy_guard_blocks_switch(self):
        self.store["settings"]["auto_switch_idle_only"] = True
        with mock.patch.object(agy, "agy_running", return_value=["123"]), \
             mock.patch.object(agy, "agy_recent_activity", return_value=True):
            res = agy.auto_switch_react(self.store, state={}, quotas=self.quotas)
        self.assertEqual(res["action"], "busy")
        self.assertEqual(self.switched, [])

    def test_unknown_idle_state_blocks_switch(self):
        self.store["settings"]["auto_switch_idle_only"] = True
        with mock.patch.object(agy, "agy_running", return_value=["123"]), \
             mock.patch.object(agy, "agy_recent_activity", return_value=None):
            res = agy.auto_switch_react(self.store, state={}, quotas=self.quotas)
        self.assertEqual(res["action"], "busy")
        self.assertIn("无法确认", res["reason"])
        self.assertEqual(self.switched, [])

    def test_threshold_triggers_below_limit(self):
        ok, _ = agy._active_quota_exhausted(self.store, {"a1": quota(0.1)}, threshold=0.2)
        self.assertTrue(ok)
        ok, _ = agy._active_quota_exhausted(self.store, {"a1": quota(0.1)}, threshold=0.05)
        self.assertFalse(ok)

    def test_settings_validation_and_fallback(self):
        self.assertEqual(agy.load_settings({"settings": {"auto_switch_cooldown": "bad"}})["auto_switch_cooldown"], 600)
        with self.assertRaises(ValueError):
            agy._coerce_setting("auto_switch_strategy", "random")
        with self.assertRaises(ValueError):
            agy._coerce_setting("auto_switch_threshold", 0.8)

    def test_unknown_family_prefers_balanced_candidate_over_skewed(self):
        self.store["accounts"]["a3"] = {"id": "a3", "email": "a3@example.com"}
        quotas = {
            "a1": quota(0.0),
            "a2": {"groups": [
                {"name": "Gemini", "family": "gemini", "buckets": [
                    {"id": "gemini-5h", "remaining": 1.0},
                    {"id": "gemini-weekly", "remaining": 1.0}]},
                {"name": "Claude", "family": "claude", "buckets": [
                    {"id": "3p-5h", "remaining": 0.0},
                    {"id": "3p-weekly", "remaining": 0.0}]}]},
            "a3": {"groups": [
                {"name": "Gemini", "family": "gemini", "buckets": [
                    {"id": "gemini-5h", "remaining": 0.85},
                    {"id": "gemini-weekly", "remaining": 0.85}]},
                {"name": "Claude", "family": "claude", "buckets": [
                    {"id": "3p-5h", "remaining": 0.85},
                    {"id": "3p-weekly", "remaining": 0.85}]}]},
        }
        self.assertEqual(agy.pick_auto_target(self.store, quotas, family=None)["id"], "a3")
        quotas.pop("a3")
        self.assertEqual(agy.pick_auto_target(self.store, quotas, family=None)["id"], "a2")

    def test_family_specific_priority_is_honored(self):
        self.store["accounts"]["a2"]["priority"] = 10
        self.store["accounts"]["a3"] = {
            "id": "a3", "email": "a3@example.com",
            "priority": 90, "priority_claude": 1,
        }
        quotas = {
            "a1": quota(0.0),
            "a2": {"groups": [
                {"name": "Gemini", "family": "gemini", "buckets": [
                    {"id": "gemini-5h", "remaining": 0.9},
                    {"id": "gemini-weekly", "remaining": 0.9}]},
                {"name": "Claude", "family": "claude", "buckets": [
                    {"id": "3p-5h", "remaining": 0.9},
                    {"id": "3p-weekly", "remaining": 0.9}]}]},
            "a3": {"groups": [
                {"name": "Gemini", "family": "gemini", "buckets": [
                    {"id": "gemini-5h", "remaining": 0.6},
                    {"id": "gemini-weekly", "remaining": 0.6}]},
                {"name": "Claude", "family": "claude", "buckets": [
                    {"id": "3p-5h", "remaining": 0.6},
                    {"id": "3p-weekly", "remaining": 0.6}]}]},
        }
        picked = agy.pick_auto_target(self.store, quotas, strategy="priority", family="claude")
        self.assertEqual(picked["id"], "a3")

    def test_cmd_watch_once_triggers_on_fresh_quota_exhaustion(self):
        self.store["settings"] = {"auto_switch_quota": True, "auto_switch_threshold": 0.05}
        fresh_quotas = {
            "a1": {"_ts": agy.now(), **quota(0.02)},
            "a2": {"_ts": agy.now(), **quota(0.9)},
        }
        stale_quotas = {
            "a1": {"_ts": agy.now() - 9999, **quota(0.02)},
            "a2": {"_ts": agy.now() - 9999, **quota(0.9)},
        }
        args = argparse.Namespace(interval=1.0, cooldown=0.0, max_hops=3,
                                  refresh=False, dry_run=True, once=True)
        calls = []
        with mock.patch("agy_switch.calls._log_files", return_value=[]), \
             mock.patch("agy_switch.accounts.get_store", return_value=self.store), \
             mock.patch("agy_switch.watch.watch_log_tail", return_value=[]), \
             mock.patch("agy_switch.watch.auto_switch_react",
                        side_effect=lambda *a, **kw: (calls.append(kw), {"action": "would-switch"})[1]):
            with mock.patch("agy_switch.quota.cached_quotas", return_value=stale_quotas):
                self.assertEqual(agy.cmd_watch(args), 0)
            self.assertEqual(calls, [])
            with mock.patch("agy_switch.quota.cached_quotas", return_value=fresh_quotas):
                self.assertEqual(agy.cmd_watch(args), 0)
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0]["family"], "gemini")


if __name__ == "__main__":
    unittest.main()
