#!/usr/bin/env python3
"""重启 agy 会话的逻辑测试（全 mock，不真的杀进程/开窗口）。"""
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock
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
            "_proc_cwd_with_fallbacks": agy._proc_cwd_with_fallbacks,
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
        agy._proc_cwd_with_fallbacks = self._saved["_proc_cwd_with_fallbacks"]

    def test_respawn_rejects_bad_pane_and_quotes_conversation(self):
        with mock.patch.object(agy.shutil, "which", return_value="/usr/bin/tmux"), \
             mock.patch.object(agy.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0)
            self.assertFalse(agy.respawn_tmux_pane("%(evil); rm -rf /", "x"))
            self.assertFalse(run.called)
            self.assertTrue(agy.respawn_tmux_pane("%12", "conv id; $(touch /tmp/x)"))
            cmd = run.call_args.args[0][-1]
            self.assertIn("'conv id; $(touch /tmp/x)'", cmd)
            self.assertTrue(cmd.startswith("exec "))

    def test_open_terminal_falls_back_to_linux_terminal(self):
        real = self._saved["open_terminal"]
        agy.open_terminal = real
        try:
            with tempfile.TemporaryDirectory() as td, \
                 mock.patch.object(agy, "_wt_candidates", return_value=[]), \
                 mock.patch.object(agy.shutil, "which",
                                   side_effect=lambda name: "/usr/bin/gnome-terminal" if name == "gnome-terminal" else None), \
                 mock.patch.object(agy.subprocess, "Popen") as popen, \
                 mock.patch.object(agy.time, "sleep"):
                popen.return_value.poll.return_value = 0
                result = agy.open_terminal("", cwd=td)
        finally:
            agy.open_terminal = self._saved["open_terminal"]
        self.assertTrue(result["ok"])
        self.assertEqual(result["cwd"], td)
        self.assertEqual(result["command"], "agy --continue")
        self.assertIn("--continue", popen.call_args.args[0][-1])
        self.assertTrue(popen.call_args.kwargs.get("start_new_session"))

    def test_open_terminal_reaps_running_child_and_rejects_missing_cwd(self):
        real = self._saved["open_terminal"]
        agy.open_terminal = real
        reaped = threading.Event()
        try:
            missing = agy.open_terminal("", cwd="/nonexistent-agy-switch-dir-test")
            self.assertFalse(missing["ok"])
            with tempfile.TemporaryDirectory() as td, \
                 mock.patch.object(agy, "_wt_candidates", return_value=[]), \
                 mock.patch.object(agy.shutil, "which",
                                   side_effect=lambda name: "/usr/bin/gnome-terminal" if name == "gnome-terminal" else None), \
                 mock.patch.object(agy.subprocess, "Popen") as popen, \
                 mock.patch.object(agy.time, "sleep"):
                popen.return_value.poll.return_value = None
                popen.return_value.wait.side_effect = lambda: (reaped.set(), 0)[1]
                result = agy.open_terminal("", cwd=td)
                self.assertTrue(reaped.wait(timeout=2.0))
        finally:
            agy.open_terminal = self._saved["open_terminal"]
        self.assertTrue(result["ok"])
        self.assertEqual(popen.return_value.wait.call_count, 1)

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

    def test_herdr_failure_all_restart_does_not_open_new_window(self):
        agy.agy_pids = lambda: [1234]
        agy.agy_tmux_panes = lambda: {}
        agy._herdr_agy_details = lambda: {1234: {"pane": "wS:pD", "cwd": "", "title": "", "status": ""}}
        agy.herdr_restart_pane = lambda *a, **k: {"ok": False, "attempts": 3}
        rr = agy.restart_agy_sessions()
        self.assertEqual(self.calls["kill"], [])
        self.assertEqual(self.calls["terminal"], [])
        self.assertEqual(rr["respawned"], [])
        self.assertEqual(rr["failed"], [{"kind": "herdr", "pane": "wS:pD", "pid": 1234,
                                         "attempts": 3, "error": "herdr agent start failed"}])

    def test_herdr_failure_selected_restart_does_not_open_new_window(self):
        agy.agy_pids = lambda: [1234]
        agy.agy_tmux_panes = lambda: {}
        agy._herdr_agy_details = lambda: {1234: {"pane": "wS:pD", "cwd": "", "title": "", "status": ""}}
        agy.herdr_restart_pane = lambda *a, **k: {"ok": False, "attempts": 1}
        rr = agy.restart_agy_sessions(targets=[{"kind": "herdr", "pane": "wS:pD", "pid": 1234}])
        self.assertEqual(self.calls["kill"], [])
        self.assertEqual(self.calls["terminal"], [])
        self.assertEqual(rr["respawned"], [])
        self.assertEqual(len(rr["failed"]), 1)

    def test_herdr_failure_still_restarts_bare_sessions(self):
        agy.agy_pids = lambda: [1234, 5678]
        agy.agy_tmux_panes = lambda: {}
        agy._herdr_agy_details = lambda: {1234: {"pane": "wS:pD", "cwd": "", "title": "", "status": ""}}
        agy.herdr_restart_pane = lambda *a, **k: {"ok": False, "attempts": 3}
        agy._proc_cwd_with_fallbacks = lambda pid, herdr=None, tmux=None: "/tmp/project"
        rr = agy.restart_agy_sessions()
        self.assertEqual(self.calls["kill"], [5678])
        self.assertEqual(self.calls["terminal"], [""])
        self.assertEqual(rr["respawned"], [])
        self.assertEqual([f["kind"] for f in rr["failed"]], ["herdr"])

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


class HerdrPaneRestartTest(unittest.TestCase):
    def test_waits_for_agent_release_and_retries_start(self):
        state = {"agents_before_clear": 2, "start_failures": 1, "start_calls": 0}
        killed = []

        def fake_herdr_call(*args, **kwargs):
            if args[:2] == ("pane", "process-info"):
                return {"result": {"process_info": {
                    "foreground_processes": [{"name": "bash", "pid": 99}]}}}
            if args[:3] == ("agent", "list"):
                if state["agents_before_clear"] > 0:
                    state["agents_before_clear"] -= 1
                    return {"result": {"agents": [{"pane_id": "wS:pD"}]}}
                return {"result": {"agents": []}}
            if args[:2] == ("agent", "start"):
                state["start_calls"] += 1
                if state["start_failures"] > 0:
                    state["start_failures"] -= 1
                    return None
                return {"result": {"agent": "agy"}}
            return None

        with mock.patch.object(agy, "herdr_call", side_effect=fake_herdr_call), \
             mock.patch.object(agy, "_pid_alive", lambda pid: False), \
             mock.patch.object(agy.time, "sleep", lambda *_: None), \
             mock.patch.object(agy.os, "kill", lambda pid, sig: killed.append(pid)):
            res = agy.herdr_restart_pane("wS:pD", os.getpid(), "")

        self.assertEqual(killed, [os.getpid()])
        self.assertTrue(res["ok"])
        self.assertEqual(res["attempts"], 2)
        self.assertEqual(state["start_calls"], 2)

    def test_gives_up_after_three_start_failures(self):
        def fake_herdr_call(*args, **kwargs):
            if args[:2] == ("pane", "process-info"):
                return {"result": {"process_info": {
                    "foreground_processes": [{"name": "bash", "pid": 99}]}}}
            if args[:3] == ("agent", "list"):
                return {"result": {"agents": []}}
            if args[:2] == ("agent", "start"):
                return None
            return None

        with mock.patch.object(agy, "herdr_call", side_effect=fake_herdr_call), \
             mock.patch.object(agy, "_pid_alive", lambda pid: False), \
             mock.patch.object(agy.time, "sleep", lambda *_: None), \
             mock.patch.object(agy.os, "kill", lambda pid, sig: None):
            res = agy.herdr_restart_pane("wS:pD", os.getpid(), "")
        self.assertFalse(res["ok"])
        self.assertEqual(res["attempts"], 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
