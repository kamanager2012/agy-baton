#!/usr/bin/env python3
"""重启 agy 会话的逻辑测试（全 mock，不真的杀进程/开窗口）。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


class RestartSessionsTest(unittest.TestCase):
    def setUp(self):
        self.calls = {"kill": [], "respawn": [], "terminal": []}
        self._saved = {
            "agy_pids": agy.agy_pids,
            "agy_tmux_panes": agy.agy_tmux_panes,
            "respawn_tmux_pane": agy.respawn_tmux_pane,
            "open_terminal": agy.open_terminal,
            "_pid_alive": agy._pid_alive,
            "os_kill": agy.os.kill,
            "herdr_agy_panes": agy.herdr_agy_panes,
            "_herdr_agy_details": agy._herdr_agy_details,
            "herdr_restart_pane": agy.herdr_restart_pane,
        }
        agy.herdr_agy_panes = lambda: {}
        agy._herdr_agy_details = lambda: {}
        agy.herdr_restart_pane = lambda *a, **k: None

        def fake_open_terminal(conversation="", cwd=""):
            self.calls["terminal"].append(conversation)
            return {"ok": True, "command": "agy " + ("--conversation " + conversation if conversation else "--continue")}

        agy.open_terminal = fake_open_terminal
        agy.os.kill = lambda pid, sig: self.calls["kill"].append(pid)
        agy._pid_alive = lambda pid: False

    def tearDown(self):
        agy.agy_pids = self._saved["agy_pids"]
        agy.agy_tmux_panes = self._saved["agy_tmux_panes"]
        agy.respawn_tmux_pane = self._saved["respawn_tmux_pane"]
        agy.open_terminal = self._saved["open_terminal"]
        agy._pid_alive = self._saved["_pid_alive"]
        agy.os.kill = self._saved["os_kill"]
        agy.herdr_agy_panes = self._saved["herdr_agy_panes"]
        agy._herdr_agy_details = self._saved["_herdr_agy_details"]
        agy.herdr_restart_pane = self._saved["herdr_restart_pane"]

    def test_bare_terminal_is_respawned_in_new_window(self):
        agy.agy_pids = lambda: [1234]
        agy.agy_tmux_panes = lambda: {}
        rr = agy.restart_agy_sessions()
        self.assertEqual(rr["killed"], 1)
        self.assertEqual(self.calls["kill"], [1234])
        self.assertEqual(self.calls["terminal"], [""])  # 空 = agy --continue
        self.assertTrue(rr["terminal"]["ok"])

    def test_conversation_is_passed_through(self):
        agy.agy_pids = lambda: [1234]
        agy.agy_tmux_panes = lambda: {}
        cid = "11111111-2222-3333-4444-555555555555"
        agy.restart_agy_sessions(conversation=cid)
        self.assertEqual(self.calls["terminal"], [cid])

    def test_tmux_pane_respawn_does_not_open_extra_window(self):
        agy.agy_pids = lambda: [1234]
        agy.agy_tmux_panes = lambda: {1234: "%1"}
        agy.respawn_tmux_pane = lambda pane, conversation: self.calls["respawn"].append(pane) or True
        rr = agy.restart_agy_sessions()
        self.assertEqual(rr["respawned"], ["%1"])
        self.assertEqual(self.calls["kill"], [])
        self.assertEqual(self.calls["terminal"], [])
        self.assertEqual(rr["terminal"], {})

    def test_no_sessions_still_opens_window(self):
        agy.agy_pids = lambda: []
        agy.agy_tmux_panes = lambda: {}
        rr = agy.restart_agy_sessions()
        self.assertEqual(rr["killed"], 0)
        self.assertEqual(self.calls["terminal"], [""])
        self.assertTrue(rr["terminal"]["ok"])

    def test_herdr_pane_restarts_in_place(self):
        agy.agy_pids = lambda: [1234]
        agy.agy_tmux_panes = lambda: {}
        agy._herdr_agy_details = lambda: {1234: {"pane": "wS:pD", "cwd": "", "title": "", "status": ""}}
        seen = {}

        def fake_herdr_restart(pane, pid, conversation=""):
            seen.update(pane=pane, pid=pid, conversation=conversation)
            return {"ok": True, "pane": pane}

        agy.herdr_restart_pane = fake_herdr_restart
        cid = "11111111-2222-3333-4444-555555555555"
        rr = agy.restart_agy_sessions(conversation=cid)
        self.assertEqual(rr["respawned"], ["wS:pD"])
        self.assertEqual(seen, {"pane": "wS:pD", "pid": 1234, "conversation": cid})
        self.assertEqual(self.calls["kill"], [])      # 不再按裸终端处理
        self.assertEqual(self.calls["terminal"], [])  # 也不开新窗口

    def test_herdr_failure_falls_back_to_new_window(self):
        agy.agy_pids = lambda: [1234]
        agy.agy_tmux_panes = lambda: {}
        agy._herdr_agy_details = lambda: {1234: {"pane": "wS:pD", "cwd": "", "title": "", "status": ""}}
        agy.herdr_restart_pane = lambda *a, **k: {"ok": False}
        rr = agy.restart_agy_sessions()
        self.assertEqual(self.calls["kill"], [1234])
        self.assertEqual(self.calls["terminal"], [""])
        self.assertEqual(rr["respawned"], [])

    def test_resume_args_preserve_flags(self):
        args = agy._resume_args(
            ["/home/u/.local/libexec/agy/agy", "--dangerously-skip-permissions", "-c"],
            "")
        self.assertEqual(args, ["--dangerously-skip-permissions", "--continue"])
        args = agy._resume_args(
            ["agy", "--dangerously-skip-permissions", "--conversation", "old-id", "--continue"],
            "11111111-2222-3333-4444-555555555555")
        self.assertEqual(args, ["--dangerously-skip-permissions",
                                "--conversation", "11111111-2222-3333-4444-555555555555"])
        args = agy._resume_args(["agy", "--conversation=old-id", "--dangerously-skip-permissions"], "")
        self.assertEqual(args, ["--dangerously-skip-permissions", "--continue"])

    def test_respawn_bare_false_only_kills(self):
        agy.agy_pids = lambda: [1234]
        agy.agy_tmux_panes = lambda: {}
        agy.restart_agy_sessions(respawn_bare=False)
        self.assertEqual(self.calls["kill"], [1234])
        self.assertEqual(self.calls["terminal"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
