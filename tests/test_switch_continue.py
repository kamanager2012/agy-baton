#!/usr/bin/env python3
"""切号即续接：决策函数与 cmd_use 的收尾行为（全 mock，不真的 exec agy）。"""
import argparse
import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402

CID = "11111111-2222-3333-4444-555555555555"


def make_args(**kw):
    base = dict(account="2", no_sync=False, no_refresh=False, verify=False,
                force=False, keyring=True, full_sync=False, restart=False,
                continue_after=False, conversation=None, switch_only=False)
    base.update(kw)
    return argparse.Namespace(**base)


class SwitchLaunchPlanTest(unittest.TestCase):
    def test_interactive_defaults_to_continue(self):
        argv, reason = agy.switch_launch_plan(make_args(), interactive=True, restarted=False)
        self.assertEqual(argv, ["--continue"])
        self.assertEqual(reason, "interactive")

    def test_non_interactive_only_switches(self):
        argv, reason = agy.switch_launch_plan(make_args(), interactive=False, restarted=False)
        self.assertIsNone(argv)
        self.assertEqual(reason, "non-interactive")

    def test_non_interactive_honours_explicit_continue(self):
        argv, reason = agy.switch_launch_plan(
            make_args(continue_after=True), interactive=False, restarted=False)
        self.assertEqual(argv, ["--continue"])
        self.assertEqual(reason, "flag")

    def test_explicit_conversation_is_used(self):
        argv, reason = agy.switch_launch_plan(
            make_args(conversation=CID), interactive=True, restarted=False)
        self.assertEqual(argv, ["--conversation", CID])
        self.assertEqual(reason, "conversation")

    def test_switch_only_wins(self):
        argv, reason = agy.switch_launch_plan(
            make_args(switch_only=True, conversation=CID), interactive=True, restarted=False)
        self.assertIsNone(argv)
        self.assertEqual(reason, "switch-only")

    def test_restart_suppresses_second_session(self):
        argv, reason = agy.switch_launch_plan(make_args(), interactive=True, restarted=True)
        self.assertIsNone(argv)
        self.assertEqual(reason, "restarted")


class CmdUseExecTest(unittest.TestCase):
    def setUp(self):
        self.exec_calls = []
        self.switch_kwargs = {}
        self.saved = {name: getattr(agy, name) for name in
                      ("get_store", "save_store", "switch_to", "file_lock",
                       "agy_binary", "verify_login")}
        self.saved_execv = agy.os.execv
        agy.file_lock = contextlib.nullcontext
        agy.get_store = lambda: {"accounts": {}}
        agy.save_store = lambda store: None
        agy.agy_binary = lambda: "/opt/agy"
        agy.verify_login = lambda: 0

        def fake_switch(account, store, **kw):
            self.switch_kwargs = dict(kw)
            self.switch_kwargs["account"] = account
            return {"id": "acc-1", "_switch_restarted": self.restarted}

        self.restarted = {}
        agy.switch_to = fake_switch
        agy.os.execv = lambda path, argv: self.exec_calls.append(argv)

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(agy, name, value)
        agy.os.execv = self.saved_execv

    def run_use(self, args, tty=True):
        stdin, stdout = io.StringIO(), io.StringIO()
        stdin.isatty = lambda: tty
        stdout.isatty = lambda: tty
        with mock.patch.object(agy.sys, "stdin", stdin), \
                mock.patch.object(agy.sys, "stdout", stdout):
            rc = agy.cmd_use(args)
        return rc, stdout.getvalue()

    def test_interactive_switch_execs_agy_continue(self):
        rc, out = self.run_use(make_args())
        self.assertEqual(rc, 0)
        self.assertEqual(self.exec_calls, [["/opt/agy", "--continue"]])
        self.assertIn("续接对话", out)

    def test_non_interactive_does_not_exec(self):
        rc, out = self.run_use(make_args(), tty=False)
        self.assertEqual(rc, 0)
        self.assertEqual(self.exec_calls, [])
        self.assertNotIn("续接对话", out)

    def test_switch_only_does_not_exec(self):
        rc, _ = self.run_use(make_args(switch_only=True))
        self.assertEqual(rc, 0)
        self.assertEqual(self.exec_calls, [])

    def test_conversation_is_forwarded_to_switch_and_exec(self):
        rc, _ = self.run_use(make_args(conversation=CID))
        self.assertEqual(rc, 0)
        self.assertEqual(self.switch_kwargs.get("conversation"), CID)
        self.assertEqual(self.exec_calls, [["/opt/agy", "--conversation", CID]])

    def test_restart_does_not_open_a_second_session(self):
        self.restarted = {"killed": 1, "respawned": [], "total": 1}
        rc, out = self.run_use(make_args())
        self.assertEqual(rc, 0)
        self.assertEqual(self.exec_calls, [])
        self.assertIn("不再另开一个", out)

    def test_exec_failure_prints_manual_fallback(self):
        def boom(path, argv):
            raise OSError("no such file")

        agy.os.execv = boom
        rc, out = self.run_use(make_args())
        self.assertEqual(rc, 1)
        self.assertIn("手动续接", out)


if __name__ == "__main__":
    unittest.main()
