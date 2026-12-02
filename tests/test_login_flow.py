#!/usr/bin/env python3
"""官方 agy 登录委托的回归测试。

不访问 Google：测试用一个假 ``agy`` 可执行文件模拟 `agy acp --login`，
它打印授权链接、从 stdin 读取授权码，并把官方格式的 token 写进隔离 HOME。
"""
from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agykeep as agy  # noqa: E402


TOKEN_JSON = {
    "token": {
        "access_token": "ya29.fake",
        "refresh_token": "1//fake-refresh",
        "token_type": "Bearer",
        "expiry": "2027-01-01T00:00:00Z",
        "expires_in": 3600,
    },
    "auth_method": "consumer",
    "id_token_email": "test@example.com",
}

FAKE_AGY = """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
sys.stdout.reconfigure(line_buffering=True)
print("Open this link in a browser to log in with Google:")
print()
print("  https://accounts.google.com/o/oauth2/auth?client_id=fake&state=fake")
print()
print("Then paste the authorization code, or the full URL of the page you land on, and press Enter:")
line = sys.stdin.readline()
if not line.strip():
    print("login cancelled: no authorization code was entered")
    raise SystemExit(1)
home = Path(os.environ["HOME"])
p = home / ".gemini" / "antigravity-cli" / "antigravity-oauth-token"
p.parent.mkdir(parents=True, exist_ok=True)
p.write_text(json.dumps(%r), encoding="utf-8")
os.chmod(p, 0o600)
""" % (TOKEN_JSON,)


UI_TOKEN = "test-token"


def http_json(url: str, payload: dict | None = None, timeout: float = 8.0) -> tuple[int, dict]:
    body = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(
        url, data=body, method="POST" if payload is not None else "GET",
        headers={"Content-Type": "application/json", agy.TOKEN_HEADER: UI_TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read() or b"{}")
        finally:
            exc.close()


def wait_ok(flow, timeout: float = 8.0):
    import time
    end = time.time() + timeout
    while time.time() < end:
        kind, data = flow.poll()
        if kind != "pending":
            return kind, data
        time.sleep(0.05)
    return "pending", None


class OfficialLoginFlowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.bin = root / "bin"
        self.bin.mkdir()
        fake = self.bin / "agy"
        fake.write_text(FAKE_AGY, encoding="utf-8")
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        self._old_path = os.environ.get("PATH", "")
        os.environ["PATH"] = str(self.bin) + os.pathsep + self._old_path
        self._saved = (agy.CONFIG_DIR, agy.STORE_PATH, agy.LOGIN_FLOWS_PATH, agy.LOCK_PATH)
        agy.CONFIG_DIR = root / "config"
        agy.STORE_PATH = agy.CONFIG_DIR / "accounts.json"
        agy.LOGIN_FLOWS_PATH = agy.CONFIG_DIR / "login_flows.json"
        agy.LOCK_PATH = agy.CONFIG_DIR / "lock"
        agy.LOGIN_FLOWS.clear()
        self._servers = []

    def tearDown(self):
        os.environ["PATH"] = self._old_path
        for srv in self._servers:
            srv.shutdown()
            srv.server_close()
        (agy.CONFIG_DIR, agy.STORE_PATH, agy.LOGIN_FLOWS_PATH, agy.LOCK_PATH) = self._saved
        agy.LOGIN_FLOWS.clear()
        self.tmp.cleanup()

    def _start_ui_server(self) -> str:
        import http.server
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), agy.UIHandler)
        srv.agy_token = UI_TOKEN
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self._servers.append(srv)
        return f"http://127.0.0.1:{srv.server_address[1]}"

    def test_flow_uses_official_agy_and_reads_its_token(self):
        flow = agy.LoginFlow().start()
        try:
            self.assertIn("accounts.google.com", flow.auth_url)
            self.assertEqual(flow.poll()[0], "pending")
            flow.exchange("fake-code")
            kind, data = wait_ok(flow)
            self.assertEqual(kind, "ok", data)
            self.assertEqual(data["token"]["refresh_token"], "1//fake-refresh")
            self.assertEqual(data["id_token_email"], "test@example.com")
        finally:
            flow.forget()
        self.assertFalse(getattr(flow, "_home", None))

    def test_http_add_flow_waits_for_official_login(self):
        base = self._start_ui_server()
        status, started = http_json(base + "/api/add/start", {})
        self.assertEqual(status, 200, started)
        flow_id = started["flow_id"]
        self.assertIn("accounts.google.com", started["auth_url"])

        # agy 接受授权码或整条落地页地址；服务端原样转交，不做本地 OAuth state 校验。
        status, submitted = http_json(base + "/api/add/complete", {
            "flow": flow_id, "url": "fake-code"})
        self.assertEqual(status, 200, submitted)
        self.assertEqual(submitted["status"], "pending")

        import time
        email = ""
        for _ in range(100):
            status, poll = http_json(base + "/api/add/poll?flow=" + flow_id)
            self.assertIn(status, (200, 404))
            if status == 404:
                break
            if poll.get("status") == "ok":
                email = poll.get("email") or ""
                break
            time.sleep(0.05)
        self.assertEqual(email, "test@example.com")
        store = json.loads(agy.STORE_PATH.read_text(encoding="utf-8"))
        self.assertIn("test@example.com", [a.get("email") for a in store["accounts"].values()])

    def test_rejects_empty_completion(self):
        base = self._start_ui_server()
        status, started = http_json(base + "/api/add/start", {})
        self.assertEqual(status, 200, started)
        status, err = http_json(base + "/api/add/complete", {
            "flow": started["flow_id"], "url": "  "})
        self.assertEqual(status, 400)
        self.assertIn("授权码", err.get("error", ""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
