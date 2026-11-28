#!/usr/bin/env python3
"""agy_daemon_status_cached：Web 请求不能等 `agy remote-control status`。"""
import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


class DaemonStatusCachedTest(unittest.TestCase):
    def setUp(self):
        self._orig = agy.agy_daemon_status
        self._orig_cache = dict(agy._DAEMON_CACHE)
        agy._DAEMON_CACHE.update({"ts": 0.0, "data": None})
        with agy._DAEMON_REFRESH_LOCK:
            agy._DAEMON_REFRESHING["on"] = False
        self.called = threading.Event()
        self.slow = 0.05

        def fake_status():
            self.called.set()
            time.sleep(self.slow)
            return {"active": False, "unit_state": "inactive", "raw": "",
                    "unit": "u.service", "checked_at": 1, "checked_text": "x",
                    "agy_version": "1.5.16"}

        agy.agy_daemon_status = fake_status

    def tearDown(self):
        deadline = time.time() + 2
        while time.time() < deadline:
            with agy._DAEMON_REFRESH_LOCK:
                if not agy._DAEMON_REFRESHING["on"]:
                    break
            time.sleep(0.02)
        agy.agy_daemon_status = self._orig
        agy._DAEMON_CACHE.clear()
        agy._DAEMON_CACHE.update(self._orig_cache)

    def test_cold_call_returns_placeholder_immediately(self):
        t0 = time.perf_counter()
        data = agy.agy_daemon_status_cached()
        elapsed = time.perf_counter() - t0
        self.assertLess(elapsed, 0.5)          # 不等子进程
        self.assertTrue(data.get("pending"))
        self.assertTrue(self.called.wait(2.0))

    def test_fresh_cache_returns_without_spawning_refresh(self):
        agy._DAEMON_CACHE.update({"ts": time.time(), "data": {"active": True, "unit": "u"}})
        data = agy.agy_daemon_status_cached()
        self.assertEqual(data["unit"], "u")
        time.sleep(0.1)
        self.assertFalse(self.called.is_set())

    def test_stale_cache_returns_old_value_and_refreshes(self):
        agy._DAEMON_CACHE.update({"ts": time.time() - 500,
                                  "data": {"active": False, "unit": "old"}})
        data = agy.agy_daemon_status_cached()
        self.assertEqual(data["unit"], "old")
        self.assertTrue(self.called.wait(2.0))


if __name__ == "__main__":
    unittest.main()
