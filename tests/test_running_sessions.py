#!/usr/bin/env python3
"""运行中会话列表：cwd 的三级兜底（/proc → herdr → tmux）与定向重启。"""
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


class RunningSessionsTest(unittest.TestCase):
    def setUp(self):
        agy._AGY_SESSIONS_CACHE.update({"ts": 0.0, "data": None})

    def tearDown(self):
        agy._AGY_SESSIONS_CACHE.update({"ts": 0.0, "data": None})

    def test_herdr_cwd_used_when_proc_denied(self):
        # systemd PrivateTmp 时代 /proc/<pid>/cwd 会 EACCES；herdr 自带 cwd 兜底
        with mock.patch.object(agy, "agy_pids", lambda: [123]), \
             mock.patch.object(agy, "agy_tmux_panes", lambda: {}), \
             mock.patch.object(agy, "_pane_cwd", lambda pid: ""), \
             mock.patch.object(agy, "_herdr_agy_details",
                               lambda: {123: {"pane": "wS:pD", "cwd": "/home/u/proj-a",
                                              "title": "", "status": "idle"}}), \
             mock.patch.object(agy, "conversation_for_cwd",
                               lambda cwd: "cid-a" if cwd == "/home/u/proj-a" else ""):
            out = agy.agy_running_sessions(fresh=True)
        row = out["running"][0]
        self.assertEqual((row["kind"], row["pane"], row["pid"]), ("herdr", "wS:pD", 123))
        self.assertEqual(row["cwd"], "/home/u/proj-a")
        self.assertEqual(row["conversation"], "cid-a")
        self.assertTrue(row["restartable"])

    def test_tmux_cwd_fallback(self):
        with mock.patch.object(agy, "_pane_cwd", lambda pid: ""), \
             mock.patch.object(agy, "_tmux_pane_cwd", lambda pane: "/home/u/proj-b"):
            self.assertEqual(agy._proc_cwd_with_fallbacks(1, {}, {1: "%9"}), "/home/u/proj-b")

    def test_proc_cwd_wins_over_fallbacks(self):
        with mock.patch.object(agy, "_pane_cwd", lambda pid: "/proc/cwd"):
            self.assertEqual(agy._proc_cwd_with_fallbacks(1, {1: {"cwd": "/herdr"}},
                                                          {1: "%9"}), "/proc/cwd")

    def test_tmux_pane_cwd_command(self):
        ok = subprocess.CompletedProcess([], 0, "/home/u/ws\n", "")
        with mock.patch.object(agy.shutil, "which", lambda name: "/usr/bin/tmux"), \
             mock.patch.object(agy.subprocess, "run", lambda *a, **k: ok):
            self.assertEqual(agy._tmux_pane_cwd("%9"), "/home/u/ws")
        bad = subprocess.CompletedProcess([], 1, "", "no such pane")
        with mock.patch.object(agy.shutil, "which", lambda name: "/usr/bin/tmux"), \
             mock.patch.object(agy.subprocess, "run", lambda *a, **k: bad):
            self.assertEqual(agy._tmux_pane_cwd("%9"), "")

    def test_restart_resolves_herdr_cwd_when_proc_denied(self):
        calls = {}
        with mock.patch.object(agy, "agy_pids", lambda: [555]), \
             mock.patch.object(agy, "agy_tmux_panes", lambda: {}), \
             mock.patch.object(agy, "_pane_cwd", lambda pid: ""), \
             mock.patch.object(agy, "_herdr_agy_details",
                               lambda: {555: {"pane": "wS:pX", "cwd": "/home/u/herdr-proj",
                                              "title": "", "status": "idle"}}), \
             mock.patch.object(agy, "conversation_for_cwd",
                               lambda cwd: "cid-herdr" if cwd == "/home/u/herdr-proj" else ""), \
             mock.patch.object(agy, "herdr_restart_pane",
                               lambda pane, pid, conversation: (
                                   calls.setdefault("conv", conversation), {"ok": True})[1]):
            out = agy.restart_agy_sessions()
        self.assertEqual(calls["conv"], "cid-herdr")
        self.assertEqual(out["resolved"], {"555": "cid-herdr"})
        self.assertEqual(out["respawned"], ["wS:pX"])

    def test_targets_only_restart_selected(self):
        calls = []
        with mock.patch.object(agy, "agy_pids", lambda: [601, 602]), \
             mock.patch.object(agy, "agy_tmux_panes", lambda: {601: "%1", 602: "%2"}), \
             mock.patch.object(agy, "_pane_cwd", lambda pid: "/home/u/p"), \
             mock.patch.object(agy, "conversation_for_cwd", lambda cwd: "cid"), \
             mock.patch.object(agy, "respawn_tmux_pane",
                               lambda pane, conversation: calls.append(pane) or True):
            out = agy.restart_agy_sessions(
                targets=[{"kind": "tmux", "pane": "%2", "pid": 602}])
        self.assertEqual(calls, ["%2"])
        self.assertEqual(out["respawned"], ["%2"])
        self.assertTrue(out["targeted"])


if __name__ == "__main__":
    unittest.main()
