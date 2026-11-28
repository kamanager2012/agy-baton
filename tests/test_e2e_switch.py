#!/usr/bin/env python3
"""主链路 e2e（不联网、不需要真 agy）：切号落盘 → 下一个 agy 进程读到新账号并续接。"""
from __future__ import annotations
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402

FAKE_AGY = r'''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
gd = ""
for a in args:
    if a.startswith("--gemini_dir="):
        gd = a.split("=", 1)[1]
tok = os.path.join(gd, "antigravity-cli", "antigravity-oauth-token") if gd else os.environ["FAKE_TOKEN"]
data = json.load(open(tok))
with open(os.environ["FAKE_OUT"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps({"rt": data["token"]["refresh_token"], "args": args}) + "\n")
'''


def cred(rt: str, email: str) -> dict:
    exp = (datetime.now() + timedelta(hours=1)).replace(microsecond=0).isoformat()
    return {"id_token_email": email,
            "token": {"access_token": "at-" + rt, "refresh_token": rt, "expiry": exp}}


class SwitchChainTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-switch-e2e-"))
        self.saved = {n: getattr(agy, n) for n in
                      ("STORE_PATH", "LOCK_PATH", "LIVE_TOKEN", "BACKUP_DIR",
                       "PROFILE_DIR", "SHARED_CONFIG", "CLI_DIR")}
        agy.STORE_PATH = self.tmp / "accounts.json"
        agy.LOCK_PATH = self.tmp / "lock"
        agy.LIVE_TOKEN = self.tmp / "live.json"
        agy.BACKUP_DIR = self.tmp / "backups"
        agy.PROFILE_DIR = self.tmp / "profiles"
        agy.SHARED_CONFIG = self.tmp / "shared-config"
        agy.CLI_DIR = self.tmp / "cli"
        self._cache, self._mtime = agy._STORE_CACHE, agy._STORE_MTIME_NS
        agy._STORE_CACHE, agy._STORE_MTIME_NS = None, 0
        self.store = {"accounts": {
            "a1": {"id": "a1", "email": "a1@example.com", "credential": cred("rt-1", "a1@example.com")},
            "a2": {"id": "a2", "email": "a2@example.com", "credential": cred("rt-2", "a2@example.com")},
        }, "active": "a1"}
        agy.save_store(self.store)
        agy.LIVE_TOKEN.write_text(json.dumps(self.store["accounts"]["a1"]["credential"]), "utf-8")
        self.out = self.tmp / "fake.out"
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        self.fake = bin_dir / "agy"
        self.fake.write_text(FAKE_AGY, encoding="utf-8")
        self.fake.chmod(self.fake.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
        self._path = os.environ.get("PATH", "")
        os.environ["PATH"] = str(bin_dir) + os.pathsep + self._path
        os.environ["FAKE_OUT"] = str(self.out)

    def tearDown(self):
        os.environ["PATH"] = self._path
        for key in ("FAKE_OUT", "FAKE_TOKEN"):
            os.environ.pop(key, None)
        for name, value in self.saved.items():
            setattr(agy, name, value)
        agy._STORE_CACHE, agy._STORE_MTIME_NS = self._cache, self._mtime

    def _calls(self):
        if not self.out.exists():
            return []
        return [json.loads(line) for line in self.out.read_text("utf-8").splitlines() if line]

    def test_switch_then_next_agy_sees_new_account(self):
        agy.switch_to("a2", self.store, sync=True, do_refresh=False,
                      verbose=False, keyring=False, restart=False)
        os.environ["FAKE_TOKEN"] = str(agy.LIVE_TOKEN)
        subprocess.run([str(self.fake), "-c"], check=True)
        calls = self._calls()
        self.assertEqual(calls[0]["rt"], "rt-2")          # agy 启动读到的是新账号
        self.assertIn("-c", calls[0]["args"])             # 续接参数原样传下去
        self.assertEqual(agy.load_store()["active"], "a2")

    def test_run_isolated_uses_profile_and_keeps_live(self):
        before = agy.LIVE_TOKEN.read_text("utf-8")
        rc = agy.run_isolated("a2", ["-c"])
        self.assertEqual(rc, 0)
        calls = self._calls()
        self.assertEqual(calls[0]["rt"], "rt-2")
        self.assertTrue(any(a.startswith("--gemini_dir=") for a in calls[0]["args"]))
        self.assertIn("-c", calls[0]["args"])
        self.assertEqual(agy.LIVE_TOKEN.read_text("utf-8"), before)   # 并行运行不碰 live

    def test_keyring_verified_none_without_tool(self):
        orig_tool = agy.keyring_tool
        agy.keyring_tool = lambda: ""          # 模拟没装 agycred：不碰真实钥匙串
        try:
            agy.switch_to("a2", self.store, sync=True, do_refresh=False,
                          verbose=False, keyring=True, restart=False)
        finally:
            agy.keyring_tool = orig_tool
        self.assertIsNone(agy.load_store()["accounts"]["a2"].get("_switch_keyring"))

    def test_keyring_mismatch_warns(self):
        orig_read, orig_write = agy.keyring_read, agy.keyring_write
        agy.keyring_read = lambda: cred("rt-wrong", "someone@example.com")
        agy.keyring_write = lambda c: "ok"
        try:
            agy.switch_to("a2", self.store, sync=True, do_refresh=False,
                          verbose=False, keyring=True, restart=False)
        finally:
            agy.keyring_read, agy.keyring_write = orig_read, orig_write
        acct = agy.load_store()["accounts"]["a2"]
        self.assertIs(acct.get("_switch_keyring"), False)
        self.assertIn("钥匙串", acct.get("_switch_warning") or "")

    def test_launch_plan_after_switch(self):
        class Args:
            switch_only = False
            conversation = ""
            continue_after = False
        plan, why = agy.switch_launch_plan(Args(), interactive=True, restarted=False)
        self.assertEqual((plan, why), (["--continue"], "interactive"))
        Args.switch_only = True
        self.assertEqual(agy.switch_launch_plan(Args(), interactive=True, restarted=False),
                         (None, "switch-only"))

    def test_resume_args_preserve_flags(self):
        args = agy._resume_args(["agy", "--dangerously-skip-permissions", "-c",
                                 "--conversation", "old"], "new-conv")
        self.assertEqual(args, ["--dangerously-skip-permissions",
                                "--conversation", "new-conv"])


if __name__ == "__main__":
    unittest.main()
