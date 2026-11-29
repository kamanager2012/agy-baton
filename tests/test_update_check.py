#!/usr/bin/env python3
"""更新检查：GitHub Releases API + 缓存 + git 回退（全部离线 mock）。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


class UpdateCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-switch-upd-"))
        self._orig = (agy.UPDATE_CACHE_PATH, dict(agy._UPDATE_CACHE))
        agy.UPDATE_CACHE_PATH = self.tmp / "update.json"
        agy._UPDATE_CACHE.update({"ts": 0.0, "data": None})

    def tearDown(self):
        agy.UPDATE_CACHE_PATH = self._orig[0]
        agy._UPDATE_CACHE.clear()
        agy._UPDATE_CACHE.update(self._orig[1])

    def test_github_api_result_is_cached(self):
        calls = {"n": 0}

        def fake_api(timeout=6.0):
            calls["n"] += 1
            return {"latest": "9.9.9", "url": "https://github.com/x/y/releases/tag/v9.9.9",
                    "name": "v9.9.9", "published_at": "2026-01-01T00:00:00Z",
                    "source": "github"}

        with mock.patch.object(agy, "_github_latest", fake_api):
            first = agy.check_update()
            second = agy.check_update()          # 内存缓存：不再联网
        self.assertEqual(first["latest"], "9.9.9")
        self.assertTrue(first["has_update"])
        self.assertEqual(first["source"], "github")
        self.assertEqual(second["latest"], "9.9.9")
        self.assertEqual(calls["n"], 1)

    def test_force_bypasses_cache(self):
        calls = {"n": 0}

        def fake_api(timeout=6.0):
            calls["n"] += 1
            return {"latest": "9.9.9", "url": "", "name": "", "published_at": "",
                    "source": "github"}

        with mock.patch.object(agy, "_github_latest", fake_api):
            agy.check_update()
            agy.check_update(force=True)
        self.assertEqual(calls["n"], 2)

    def test_api_failure_falls_back_to_git(self):
        def boom(timeout=6.0):
            raise OSError("no network")

        with mock.patch.object(agy, "_github_latest", boom), \
             mock.patch.object(agy, "_update_git_tags", lambda src: ("8.8.8", "")):
            info = agy.check_update(force=True)
        self.assertEqual(info["latest"], "8.8.8")
        self.assertEqual(info["source"], "git")
        self.assertTrue(info["has_update"])

    def test_total_failure_reports_error(self):
        def boom(timeout=6.0):
            raise OSError("no network")

        with mock.patch.object(agy, "_github_latest", boom), \
             mock.patch.object(agy, "_update_git_tags", lambda src: ("", "git: boom")):
            info = agy.check_update(force=True)
        self.assertEqual(info["latest"], "")
        self.assertFalse(info["has_update"])
        self.assertTrue(info["error"])

    def test_explicit_repo_skips_github(self):
        git = mock.Mock(return_value=("7.7.7", ""))
        with mock.patch.object(agy, "_github_latest", side_effect=AssertionError("no api")), \
             mock.patch.object(agy, "_update_git_tags", git):
            info = agy.check_update(repo=self.tmp)
        self.assertEqual(info["latest"], "7.7.7")
        self.assertEqual(info["source"], "git")
        self.assertTrue(git.called)

    def test_disk_cache_reused_after_memory_reset(self):
        with mock.patch.object(agy, "_github_latest",
                               lambda timeout=6.0: {"latest": "6.6.6", "url": "",
                                                    "name": "", "published_at": "",
                                                    "source": "github"}):
            agy.check_update(force=True)
        self.assertTrue(agy.UPDATE_CACHE_PATH.exists())
        self.assertEqual(json.loads(agy.UPDATE_CACHE_PATH.read_text("utf-8"))["latest"], "6.6.6")
        agy._UPDATE_CACHE.update({"ts": 0.0, "data": None})
        with mock.patch.object(agy, "_github_latest",
                               side_effect=AssertionError("should use disk cache")):
            info = agy.check_update()
        self.assertEqual(info["latest"], "6.6.6")
        self.assertTrue(info["cached"])


if __name__ == "__main__":
    unittest.main()
