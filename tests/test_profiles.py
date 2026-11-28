#!/usr/bin/env python3
"""并行实例：目录准备、精确进程匹配、启停与配置克隆。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


def make_store():
    store = agy.empty_store()
    store["accounts"]["a1"] = {
        "id": "a1", "email": "one@example.com", "sub": "sub-a1",
        "credential": {"token": {"access_token": "fake", "refresh_token": "fake",
                                 "expiry": "2030-01-01T00:00:00+00:00"}},
    }
    return store


class ProfileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.saved = {name: getattr(agy, name) for name in
                      ("CONFIG_DIR", "PROFILE_DIR", "SHARED_CONFIG", "CLI_DIR")}
        agy.CONFIG_DIR = root / "cfg"
        agy.PROFILE_DIR = agy.CONFIG_DIR / "profiles"
        agy.SHARED_CONFIG = root / "shared-config"
        agy.CLI_DIR = root / "live-cli"
        for path in (agy.CONFIG_DIR, agy.SHARED_CONFIG, agy.CLI_DIR):
            path.mkdir(parents=True, exist_ok=True)
        (agy.SHARED_CONFIG / "settings.json").write_text("{}", "utf-8")
        (agy.CLI_DIR / "settings.json").write_text("{}", "utf-8")
        self.store = make_store()

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(agy, name, value)
        self.tmp.cleanup()

    def test_prepare_profile_writes_manifest_and_credential(self):
        profile = agy._prepare_profile(self.store, self.store["accounts"]["a1"])
        self.assertTrue((profile / "antigravity-cli" / "antigravity-oauth-token").exists())
        self.assertTrue((profile / "config").is_symlink())
        manifest = json.loads((profile / "profile.json").read_text("utf-8"))
        self.assertEqual(manifest["account_id"], "a1")
        self.assertEqual(manifest["config_mode"], "shared")

    def test_prepare_profile_rejects_foreign_token(self):
        profile = agy._prepare_profile(self.store, self.store["accounts"]["a1"])
        foreign = {"token": {"access_token": "other", "refresh_token": "other"},
                   "id_token_email": "other@example.com"}
        (profile / "antigravity-cli" / "antigravity-oauth-token").write_text(
            json.dumps(foreign), "utf-8")
        with self.assertRaises(ValueError):
            agy._prepare_profile(self.store, self.store["accounts"]["a1"])

    def test_profile_processes_require_exact_gemini_dir(self):
        profile = agy._profile_path("a1")
        fake_proc = Path("/proc/999999")
        with mock.patch.object(Path, "iterdir", return_value=[fake_proc]), \
             mock.patch.object(Path, "read_bytes", return_value=b"agy\0--gemini_dir=/tmp/other\0"), \
             mock.patch.object(Path, "read_text", return_value="1 (agy) S 0 1 1 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0"):
            self.assertEqual(agy._profile_processes(profile), [])

    def test_profile_start_is_detached_and_idempotent(self):
        with mock.patch.object(agy, "get_store", return_value=self.store), \
             mock.patch.object(agy, "prewarm_credential"), \
             mock.patch.object(agy, "agy_binary", return_value="/usr/bin/agy"), \
             mock.patch.object(agy, "_profile_processes", side_effect=[[], [{"pid": 4321, "pgid": 4321, "start_time": 1}]]), \
             mock.patch.object(agy.subprocess, "Popen") as popen:
            popen.return_value.pid = 4321
            first = agy.profile_start("a1", ["--conversation", "abc"])
            second = agy.profile_start("a1", ["--conversation", "abc"])
        self.assertEqual(first["pid"], 4321)
        self.assertEqual(second["pid"], 4321)
        self.assertEqual(popen.call_count, 1)
        cmd = popen.call_args.args[0]
        self.assertIn("--gemini_dir=" + str(agy._profile_path("a1")), cmd)

    def test_profile_stop_signals_only_exact_processes(self):
        profile = agy._profile_path("a1")
        proc = {"pid": 4321, "pgid": 4321, "start_time": 77}
        with mock.patch.object(agy, "get_store", return_value=self.store), \
             mock.patch.object(agy, "_profile_processes", side_effect=[[proc], [], []]), \
             mock.patch.object(agy, "_proc_start_time", return_value=77), \
             mock.patch.object(agy.os, "killpg") as killpg, \
             mock.patch.object(agy, "_sync_profile_token") as sync:
            result = agy.profile_stop("a1")
        self.assertEqual(result["stopped"], 1)
        killpg.assert_called_once_with(4321, 15)
        sync.assert_called_once_with(profile)

    def test_clone_config_replaces_shared_symlink(self):
        profile = agy._prepare_profile(self.store, self.store["accounts"]["a1"])
        with mock.patch.object(agy, "get_store", return_value=self.store):
            result = agy.profile_clone_config("a1")
        self.assertEqual(result["config_mode"], "cloned")
        self.assertTrue((profile / "config").is_dir())
        self.assertFalse((profile / "config").is_symlink())
        self.assertTrue((profile / "config" / "settings.json").exists())

    def test_profile_cli_parser_dispatch(self):
        args = agy.build_parser().parse_args(["profile", "list", "--json"])
        self.assertEqual(args.profile_action, "list")
        self.assertTrue(args.json)
        args = agy.build_parser().parse_args(["profile", "start", "a1", "--", "-p", "hello"])
        self.assertEqual(args.profile_action, "start")
        self.assertEqual(args.account, "a1")
        self.assertEqual(args.agy_args, ["-p", "hello"])


if __name__ == "__main__":
    unittest.main()
