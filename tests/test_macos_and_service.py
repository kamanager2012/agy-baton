#!/usr/bin/env python3
"""macOS 兼容性、/proc 缺失回退、跨平台服务管理与升级提示测试。"""
import argparse
import base64
import contextlib
import io
import json
import os
import plistlib
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agykeep as agy  # noqa: E402
from agykeep import (  # noqa: E402
    conversations as mod_conversations,
    credentials as mod_credentials,
    desktop as mod_desktop,
    import_am as mod_import_am,
    profiles as mod_profiles,
    service as mod_service,
    state as mod_state,
    switch as mod_switch,
    update as mod_update,
    util as mod_util,
)


def _sample_cred(refresh: str = "rt-secret-token-xyz", email: str = "mac@example.com") -> dict:
    return {
        "id_token_email": email,
        "token": {
            "access_token": "at-secret-123",
            "refresh_token": refresh,
            "token_type": "Bearer",
            "expiry": "2030-01-01T00:00:00+00:00",
        },
    }


class PlatformAndKeyringTest(unittest.TestCase):
    def test_platform_helpers_and_tag(self):
        with mock.patch.object(sys, "platform", "darwin"):
            self.assertTrue(mod_util.is_macos())
            self.assertEqual(mod_util.platform_tag(), "macos")
        with mock.patch.object(sys, "platform", "linux"):
            self.assertFalse(mod_util.is_macos())
            with mock.patch.object(mod_util, "on_wsl", return_value=True):
                self.assertEqual(mod_util.platform_tag(), "wsl")
            with mock.patch.object(mod_util, "on_wsl", return_value=False):
                self.assertEqual(mod_util.platform_tag(), "linux")

    def test_keyring_tool_selection_and_none_override(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            with mock.patch.object(mod_state, "HOME", home):
                with mock.patch.dict(os.environ, {"AGYCRED": "none"}, clear=False):
                    self.assertIsNone(mod_credentials.keyring_tool())
                with mock.patch.dict(os.environ, {}, clear=False):
                    os.environ.pop("AGYCRED", None)
                    with mock.patch.object(mod_util, "is_macos", return_value=True), \
                         mock.patch("shutil.which", side_effect=lambda name: "/usr/bin/security" if name == "security" else None):
                        self.assertEqual(mod_credentials.keyring_tool(), "/usr/bin/security")
                    with mock.patch.object(mod_util, "is_macos", return_value=False), \
                         mock.patch.object(mod_util, "on_wsl", return_value=False), \
                         mock.patch.dict(os.environ, {"DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus"}, clear=False), \
                         mock.patch("shutil.which", side_effect=lambda name: "/usr/bin/secret-tool" if name == "secret-tool" else None):
                        self.assertEqual(mod_credentials.keyring_tool(), "/usr/bin/secret-tool")

    def test_macos_keyring_write_uses_stdin_and_read_decodes_base64(self):
        cred = _sample_cred()
        calls = []

        def fake_run(cmd, input=None, **kwargs):
            calls.append((cmd, input))
            if cmd[1] == "delete-generic-password":
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if cmd[1] == "-i":
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if cmd[1] == "find-generic-password":
                add_line = [c[1] for c in calls if c[0][1] == "-i"][0]
                encoded = add_line.split('-w "', 1)[1].split('"', 1)[0]
                return subprocess.CompletedProcess(cmd, 0, encoded + "\n", "")
            raise AssertionError(f"unexpected cmd: {cmd}")

        with mock.patch.object(mod_credentials, "keyring_tool", return_value="/usr/bin/security"), \
             mock.patch("subprocess.run", side_effect=fake_run):
            res = mod_credentials.keyring_write(cred)
            self.assertEqual(res, "ok")
            read_back = mod_credentials.keyring_read()

        self.assertEqual(read_back, cred)
        interactive_calls = [(cmd, inp) for cmd, inp in calls if "-i" in cmd]
        self.assertEqual(len(interactive_calls), 1)
        cmd_argv, stdin_text = interactive_calls[0]
        # 确保 secret 通过 stdin 传入 security -i，绝不出现在 argv 里
        self.assertNotIn("rt-secret-token-xyz", " ".join(cmd_argv))
        self.assertNotIn("go-keyring-base64:", " ".join(cmd_argv))
        self.assertIn("go-keyring-base64:", stdin_text)
        b64_part = stdin_text.split("go-keyring-base64:", 1)[1].split('"', 1)[0]
        decoded = json.loads(base64.b64decode(b64_part).decode("utf-8"))
        self.assertEqual(decoded["token"]["refresh_token"], "rt-secret-token-xyz")

    def test_linux_secret_tool_write_uses_stdin_and_read_roundtrips(self):
        cred = _sample_cred("rt-linux-secret")
        stored = {}

        def fake_run(cmd, input=None, **kwargs):
            if cmd[1] == "store":
                self.assertNotIn("rt-linux-secret", " ".join(cmd))
                self.assertTrue((input or "").startswith("go-keyring-base64:"))
                stored["val"] = input
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if cmd[1] == "lookup":
                return subprocess.CompletedProcess(cmd, 0, stored["val"], "")
            raise AssertionError(f"unexpected cmd: {cmd}")

        with mock.patch.object(mod_credentials, "keyring_tool", return_value="/usr/bin/secret-tool"), \
             mock.patch("subprocess.run", side_effect=fake_run):
            self.assertEqual(mod_credentials.keyring_write(cred), "ok")
            self.assertEqual(mod_credentials.keyring_read(), cred)


class ProcFallbackAndSymlinkTest(unittest.TestCase):
    def test_agy_running_falls_back_to_ps_when_proc_unavailable(self):
        ps_out = f"{os.getpid()} python3\n12345 /opt/homebrew/bin/agy --continue\n12346 vim agy\n"
        with mock.patch("os.listdir", side_effect=FileNotFoundError("/proc missing")), \
             mock.patch("subprocess.run", return_value=subprocess.CompletedProcess(["ps"], 0, ps_out, "")):
            pids = mod_switch.agy_running()
        self.assertEqual(len(pids), 1)
        self.assertTrue(pids[0].startswith("12345:"))

    def test_credentials_proc_fallbacks_tmux_lsof_ps(self):
        def fake_run(cmd, **kwargs):
            prog = os.path.basename(cmd[0])
            if prog == "tmux" and len(cmd) > 1 and cmd[1] == "list-panes":
                return subprocess.CompletedProcess(cmd, 0, "%7\t1000\n", "")
            if prog == "ps" and "pid=,ppid=" in cmd:
                return subprocess.CompletedProcess(cmd, 0, "1000 1\n1001 1000\n1002 1001\n", "")
            if prog == "lsof":
                return subprocess.CompletedProcess(cmd, 0, "p1002\nfcwd\nn/tmp/ws-lsof\n", "")
            if prog == "ps" and "command=" in cmd:
                return subprocess.CompletedProcess(cmd, 0, "/usr/local/bin/agy --continue\n", "")
            raise AssertionError(f"unexpected cmd: {cmd}")

        with mock.patch("os.path.isdir", side_effect=lambda p: False if p == "/proc" else os.path.exists(p)), \
             mock.patch.object(mod_credentials, "agy_pids", return_value=[1002]), \
             mock.patch("shutil.which", side_effect=lambda n: {"tmux": "/usr/bin/tmux", "lsof": "/usr/sbin/lsof"}.get(n)), \
             mock.patch("builtins.open", side_effect=OSError("/proc missing")), \
             mock.patch("os.readlink", side_effect=OSError("/proc missing")), \
             mock.patch("subprocess.run", side_effect=fake_run):
            panes = mod_credentials.agy_tmux_panes()
            cwd = mod_credentials._pane_cwd(1002)
            argv = mod_credentials._proc_cmdline(1002)

        self.assertEqual(panes, {1002: "%7"})
        self.assertEqual(cwd, "/tmp/ws-lsof")
        self.assertEqual(argv, ["/usr/local/bin/agy", "--continue"])

    def test_profiles_proc_start_time_and_ps_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            prof = Path(td) / "profiles" / "a1"
            prof.mkdir(parents=True)
            real_prof = os.path.realpath(prof)
            ps_list = f"9001 9001 /usr/local/bin/agy --gemini_dir={real_prof} --continue\n9002 9002 /usr/bin/python3\n"

            def fake_run(cmd, **kwargs):
                if "lstart=" in cmd:
                    return subprocess.CompletedProcess(cmd, 0, "Mon Nov 30 12:00:00 2026\n", "")
                if "pid=,pgid=,command=" in cmd:
                    return subprocess.CompletedProcess(cmd, 0, ps_list, "")
                raise AssertionError(f"unexpected cmd: {cmd}")

            orig_read_text = Path.read_text

            def deny_proc_read(self_path, *args, **kwargs):
                if str(self_path).startswith("/proc/"):
                    raise FileNotFoundError("no /proc")
                return orig_read_text(self_path, *args, **kwargs)

            with mock.patch("pathlib.Path.iterdir", side_effect=OSError("no /proc")), \
                 mock.patch("pathlib.Path.read_text", new=deny_proc_read), \
                 mock.patch("subprocess.run", side_effect=fake_run):
                t1 = mod_profiles._proc_start_time(9001)
                t2 = mod_profiles._proc_start_time(9001)
                procs = mod_profiles._profile_processes(prof)

            self.assertIsInstance(t1, int)
            self.assertGreater(t1, 0)
            self.assertEqual(t1, t2)
            self.assertEqual(len(procs), 1)
            self.assertEqual(procs[0]["pid"], 9001)
            self.assertEqual(procs[0]["start_time"], t1)

    def test_conversation_for_cwd_normalizes_symlinks(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            real_ws = root / "real_ws"
            real_ws.mkdir()
            link_ws = root / "link_ws"
            link_ws.symlink_to(real_ws)
            conv_dir = root / "convs"
            conv_dir.mkdir()
            cid = "11111111-2222-3333-4444-555555555555"
            db_path = conv_dir / f"{cid}.db"
            conn = sqlite3.connect(str(db_path))
            conn.execute("CREATE TABLE trajectory_metadata_blob (data BLOB)")
            conn.execute(
                "INSERT INTO trajectory_metadata_blob (data) VALUES (?)",
                (("file://" + os.path.realpath(real_ws)).encode("utf-8"),),
            )
            conn.commit()
            conn.close()

            with mock.patch.object(mod_credentials.mod_usage_hours, "_agy_conv_dirs", return_value=[str(conv_dir)]), \
                 mock.patch.dict(mod_state._CONV_PROJECT_CACHE, {}, clear=True):
                self.assertEqual(mod_credentials.conversation_for_cwd(str(link_ws)), cid)


class MacOSDesktopAndNotificationsTest(unittest.TestCase):
    def test_open_terminal_and_notification_use_argv_safe_osascript(self):
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td) / 'ws "quoted'
            ws.mkdir()
            cid = "12345678-1234-1234-1234-123456789abc"
            popen_calls = []

            class DummyProc:
                def poll(self):
                    return 0

            def fake_popen(argv, **kwargs):
                popen_calls.append(argv)
                return DummyProc()

            with mock.patch.object(mod_util, "is_macos", return_value=True), \
                 mock.patch("shutil.which", side_effect=lambda n: "/usr/bin/osascript" if n == "osascript" else "/usr/local/bin/agy"), \
                 mock.patch("subprocess.Popen", side_effect=fake_popen):
                res = mod_conversations.open_terminal(cid, str(ws))

            self.assertTrue(res.get("ok"))
            self.assertEqual(res.get("terminal"), "Terminal.app")
            self.assertEqual(len(popen_calls), 1)
            argv = popen_calls[0]
            self.assertEqual(argv[0], "osascript")
            self.assertIn("on run argv", argv[2])
            self.assertNotIn('quoted', argv[2])
            self.assertIn(cid, argv[3])

            run_calls = []
            with mock.patch.object(mod_util, "is_macos", return_value=True), \
                 mock.patch("shutil.which", side_effect=lambda n: "/usr/bin/osascript" if n == "osascript" else None), \
                 mock.patch("subprocess.run", side_effect=lambda cmd, **kw: (run_calls.append(cmd), subprocess.CompletedProcess(cmd, 0))[1]):
                mod_import_am._send_notification('Title "with" quotes', "Body 'payload'")

            self.assertEqual(len(run_calls), 1)
            self.assertEqual(run_calls[0][0], "osascript")
            self.assertIn("on run argv", run_calls[0][2])
            self.assertEqual(run_calls[0][3:], ['Title "with" quotes', "Body 'payload'"])

    def test_agy_daemon_status_skips_systemctl_on_macos(self):
        run_cmds = []
        with mock.patch.object(mod_util, "is_macos", return_value=True), \
             mock.patch.dict(mod_state._DAEMON_CACHE, {"ts": 0.0, "data": None}), \
             mock.patch("subprocess.run", side_effect=lambda cmd, **kw: (run_cmds.append(cmd), subprocess.CompletedProcess(cmd, 0, "daemon status: inactive", ""))[1]), \
             mock.patch.object(mod_conversations.mod_quota, "agy_version", return_value="1.0.0"):
            status = mod_conversations.agy_daemon_status()
        self.assertFalse(status["active"])
        self.assertEqual(status["unit_state"], "")
        self.assertFalse(any("systemctl" in " ".join(c) for c in run_cmds))

    def test_desktop_macos_browser_app_bundle_and_linux_mini_action(self):
        chrome_bin = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
        with mock.patch("os.path.isfile", side_effect=lambda p: p == chrome_bin):
            self.assertEqual(mod_desktop.pick_macos_browser(), ("chrome", chrome_bin))
        with mock.patch("os.path.isfile", return_value=False):
            self.assertEqual(mod_desktop.pick_macos_browser(), (None, None))

        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            with mock.patch.dict(os.environ, {"HOME": str(home), "XDG_DATA_HOME": str(home / ".local/share")}), \
                 mock.patch.object(mod_desktop, "write_icon_assets", return_value={}):
                app_dir = mod_desktop._install_macos_app_bundle("'/usr/local/bin/agykeep'", {}, port=3811)
                plist_path = Path(app_dir) / "Contents" / "Info.plist"
                launcher_path = Path(app_dir) / "Contents" / "MacOS" / "agykeep-app"
                self.assertTrue(plist_path.is_file())
                self.assertTrue(launcher_path.is_file())
                parsed = plistlib.loads(plist_path.read_bytes())
                self.assertEqual(parsed["CFBundleIdentifier"], "com.agykeep.app")
                self.assertEqual(parsed["CFBundleExecutable"], "agykeep-app")
                self.assertIn("app --port 3811", launcher_path.read_text("utf-8"))

                with mock.patch.object(mod_util, "is_macos", return_value=False), \
                     mock.patch.object(mod_desktop, "on_wsl", return_value=False), \
                     mock.patch("shutil.which", return_value=str(home / ".local/bin/agykeep")):
                    cnt = mod_desktop.install_launchers(3799)
                self.assertEqual(cnt, 1)
                desktop_text = (home / ".local/share/applications/agykeep.desktop").read_text("utf-8")
                self.assertIn("Actions=Mini;", desktop_text)
                self.assertIn("[Desktop Action Mini]", desktop_text)
                self.assertIn("app --mini --port 3799", desktop_text)

    def test_cmd_app_mini_defaults(self):
        launched = []
        dummy = SimpleNamespace(poll=lambda: None)
        with mock.patch.object(agy, "ui_alive", return_value=True), \
             mock.patch.object(mod_desktop, "launch_app_window", side_effect=lambda url, browser="auto", size="1280,900": (launched.append((url, size)), ("chrome", dummy))[1]):
            args = argparse.Namespace(port=3799, mini=True, size=None, install=False,
                                      run_after_install=False, browser="auto", wait=False)
            rc = mod_desktop.cmd_app(args)
        self.assertEqual(rc, 0)
        self.assertEqual(launched, [("http://127.0.0.1:3799/?mini=1#/mini", "380,540")])


class ServiceAndUpgradeHintTest(unittest.TestCase):
    def test_render_systemd_unit_and_launchd_plist(self):
        unit = mod_service.render_systemd_unit(["/usr/local/bin/agykeep"], port=3799, host="127.0.0.1")
        self.assertIn("ExecStart=/usr/local/bin/agykeep serve --port 3799 --host 127.0.0.1", unit)
        self.assertIn("NoNewPrivileges=yes", unit)

        raw_plist = mod_service.render_launchd_plist(
            ["/usr/local/bin/agykeep"], port=3799, host="127.0.0.1", log_dir="/tmp/agy-logs"
        )
        plist = plistlib.loads(raw_plist)
        self.assertEqual(plist["Label"], "com.agykeep.ui")
        self.assertTrue(plist["RunAtLoad"])
        self.assertTrue(plist["KeepAlive"])
        self.assertEqual(plist["ProgramArguments"], [
            "/usr/local/bin/agykeep", "serve", "--port", "3799", "--host", "127.0.0.1"
        ])

    def test_service_status_cli_json_is_valid(self):
        parser = agy.build_parser()
        args = parser.parse_args(["service", "status", "--json", "--port", "3799"])
        buf = io.StringIO()
        with mock.patch.object(mod_service, "service_manager", return_value="none"), \
             mock.patch.object(mod_service.mod_cli, "ui_alive", return_value=False), \
             contextlib.redirect_stdout(buf):
            rc = mod_service.cmd_service(args)
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["manager"], "none")
        self.assertIn("platform", payload)
        self.assertIn("unit_path", payload)

    def test_detect_upgrade_hint_variants_and_legacy_config_fallback(self):
        self.assertEqual(
            mod_update.detect_upgrade_hint("/home/u/.local/share/uv/tools/agykeep"),
            "uv tool upgrade agykeep",
        )
        self.assertEqual(
            mod_update.detect_upgrade_hint("/Users/u/.local/pipx/venvs/agykeep"),
            "pipx upgrade agykeep",
        )
        self.assertEqual(
            mod_update.detect_upgrade_hint("/home/u/.local/share/uv/tools/agy-switch"),
            "uv tool install agykeep",
        )
        self.assertEqual(
            mod_update.detect_upgrade_hint("/Users/u/.local/pipx/venvs/agy-switch"),
            "pipx install agykeep",
        )
        self.assertEqual(
            mod_update.detect_upgrade_hint("/usr"),
            "git pull && ./install.sh --upgrade",
        )
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            env_clean = {k: v for k, v in os.environ.items() if k not in (
                "AGYKEEP_HOME", "AGY_BATON_HOME", "AGY_SWITCH_HOME")}
            with mock.patch.dict(os.environ, env_clean, clear=True):
                self.assertEqual(agy._resolve_config_dir(home), home / ".config" / "agykeep")
                (home / ".config" / "agy-switch").mkdir(parents=True)
                self.assertEqual(agy._resolve_config_dir(home), home / ".config" / "agy-switch")
                (home / ".config" / "agy-baton").mkdir(parents=True)
                self.assertEqual(agy._resolve_config_dir(home), home / ".config" / "agy-baton")
                (home / ".config" / "agykeep").mkdir(parents=True)
                self.assertEqual(agy._resolve_config_dir(home), home / ".config" / "agykeep")
                # 空的 agykeep 目录不能遮住有账号库的旧目录。
                (home / ".config" / "agy-baton" / "accounts.json").write_text("{}", encoding="utf-8")
                self.assertEqual(agy._resolve_config_dir(home), home / ".config" / "agy-baton")
                (home / ".config" / "agykeep" / "accounts.json").write_text("{}", encoding="utf-8")
                self.assertEqual(agy._resolve_config_dir(home), home / ".config" / "agykeep")
            with mock.patch.dict(os.environ, {"AGY_BATON_HOME": str(home / "legacy-home")}, clear=True):
                self.assertEqual(agy._resolve_config_dir(home), home / "legacy-home")
        root = Path(__file__).resolve().parent.parent
        for fn in ("install.sh", "check.sh"):
            content = (root / fn).read_text(encoding="utf-8")
            self.assertIsNone(
                re.search(r"\$[A-Za-z_][A-Za-z0-9_]*[^\x00-\x7f]", content),
                f"{fn} contains unbraced $VAR directly before non-ASCII text",
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
