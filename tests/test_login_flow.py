#!/usr/bin/env python3
"""agy-switch 浏览器登录流程的回归测试。

覆盖：
1. 启动流程 -> 持久化 verifier -> 浏览器回调自动完成
2. 服务重启（旧监听器消失）-> 从磁盘恢复并重绑原端口 -> 回调仍能自动完成
3. POST /api/add/complete 粘贴回调地址手动完成（含 state 校验）

全部测试 mock 掉 exchange_code，不会访问 Google。
运行：python3 -m unittest discover -s tests -v
"""
from __future__ import annotations
import base64
import http.server
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


def b64(obj) -> str:
    return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")


def fake_cred(email: str = "test@example.com") -> dict:
    """最小可用凭据：带 sub/email 的假 id_token，避免触发 userinfo 网络请求。"""
    id_token = ".".join([
        b64({"alg": "none"}),
        b64({"sub": "sub-" + email, "email": email, "name": "Test User"}),
        "sig",
    ])
    return {
        "token": {
            "access_token": "ya29.fake",
            "refresh_token": "1//fake-refresh",
            "token_type": "Bearer",
            "expiry": agy.rfc3339(agy.now() + 3600),
            "expires_in": 3600,
        },
        "auth_method": "consumer",
        "id_token": id_token,
    }


def callback_url(port: int, state: str, code: str = "fake-code") -> str:
    return f"http://127.0.0.1:{port}{agy.CALLBACK_PATH}?state={state}&code={code}"


def http_get(url: str, timeout: float = 5.0) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, exc.read()
        finally:
            exc.close()


UI_TOKEN = "test-token"


def http_json(url: str, payload: dict | None = None, timeout: float = 5.0) -> tuple[int, dict]:
    body = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(url, data=body, method="POST" if payload is not None else "GET",
                                 headers={"Content-Type": "application/json",
                                          agy.TOKEN_HEADER: UI_TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read() or b"{}")
        finally:
            exc.close()


class OAuthRespondTest(unittest.TestCase):
    def test_callback_html_is_escaped_and_has_csp(self):
        class FakeConn:
            def __init__(self):
                self.sent = b""

            def sendall(self, data):
                self.sent += data

        conn = FakeConn()
        agy.LoginFlow._respond(conn, 400, "<bad>", "<script>alert(1)</script>")
        text = conn.sent.decode("utf-8", "replace")
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", text)
        self.assertNotIn("<script>", text)
        self.assertIn("Content-Security-Policy:", text)


class LoginFlowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self._saved = (agy.CONFIG_DIR, agy.STORE_PATH, agy.LOGIN_FLOWS_PATH, agy.LOCK_PATH)
        agy.CONFIG_DIR = root
        agy.STORE_PATH = root / "accounts.json"
        agy.LOGIN_FLOWS_PATH = root / "login_flows.json"
        agy.LOCK_PATH = root / "lock"
        agy.LOGIN_FLOWS.clear()
        self._orig_exchange = agy.exchange_code
        self.exchanges: list[tuple[str, str, str]] = []

        def fake_exchange(code, redirect_uri, verifier):
            self.exchanges.append((code, redirect_uri, verifier))
            return fake_cred()

        agy.exchange_code = fake_exchange
        self._servers: list[http.server.ThreadingHTTPServer] = []

    def tearDown(self):
        for srv in self._servers:
            srv.shutdown()
            srv.server_close()
        agy.exchange_code = self._orig_exchange
        (agy.CONFIG_DIR, agy.STORE_PATH, agy.LOGIN_FLOWS_PATH, agy.LOCK_PATH) = self._saved
        agy.LOGIN_FLOWS.clear()
        self.tmp.cleanup()

    # ---------- 工具 ----------
    def _persisted(self) -> dict:
        return json.loads(agy.LOGIN_FLOWS_PATH.read_text(encoding="utf-8"))["flows"]

    def _stop_listener(self, flow: agy.LoginFlow) -> None:
        """模拟进程退出：只留磁盘记录，监听器和内存对象都不再工作。"""
        try:
            flow.sock.close()
        except OSError:
            pass
        flow.thread.join(timeout=5)

    def _start_ui_server(self) -> str:
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), agy.UIHandler)
        srv.agy_token = UI_TOKEN  # v0.11.0 起本地 API 需要会话令牌
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self._servers.append(srv)
        return f"http://127.0.0.1:{srv.server_address[1]}"

    # ---------- 用例 ----------
    def test_start_persists_verifier_and_callback_completes(self):
        flow = agy.LoginFlow().start()
        try:
            self.assertIn(flow.state, agy.LOGIN_FLOWS)
            saved = self._persisted()
            self.assertIn(flow.state, saved)
            self.assertEqual(saved[flow.state]["verifier"], flow.verifier)
            self.assertEqual(saved[flow.state]["redirect_uri"], flow.redirect_uri)
            self.assertIn(f"127.0.0.1:{flow.port}", flow.redirect_uri)

            status, body = http_get(callback_url(flow.port, flow.state))
            self.assertEqual(status, 200)
            self.assertIn("登录成功".encode(), body)

            kind, data = flow.poll()
            self.assertEqual(kind, "ok")
            self.assertEqual(data["token"]["refresh_token"], "1//fake-refresh")
            self.assertEqual(self.exchanges[-1][0], "fake-code")
            self.assertEqual(self.exchanges[-1][2], flow.verifier)
            self.assertFalse(self.exchanges[-1][1].endswith("/"))
        finally:
            flow.forget()
            self._stop_listener(flow)
        self.assertEqual(self._persisted(), {})

    def test_restart_restores_flow_and_rebinds_port(self):
        flow = agy.LoginFlow().start()
        state, port = flow.state, flow.port
        self._stop_listener(flow)
        agy.LOGIN_FLOWS.clear()

        # 模拟服务重启：只从磁盘恢复
        agy._load_login_flows()
        self.assertIn(state, agy.LOGIN_FLOWS, "重启后应恢复未完成流程")
        restored = agy.LOGIN_FLOWS[state]
        self.assertTrue(restored.listener_ok, "原端口应能重新监听")
        self.assertEqual(restored.port, port)
        self.assertEqual(restored.poll()[0], "pending")

        status, body = http_get(callback_url(port, state))
        self.assertEqual(status, 200)
        self.assertIn("登录成功".encode(), body)
        kind, data = restored.poll()
        self.assertEqual(kind, "ok")
        self.assertEqual(data["token"]["access_token"], "ya29.fake")
        restored.forget()
        self._stop_listener(restored)
        self.assertEqual(self._persisted(), {})

    def test_manual_complete_endpoint(self):
        base = self._start_ui_server()
        status, started = http_json(base + "/api/add/start", {})
        self.assertEqual(status, 200, started)
        flow_id = started["flow_id"]
        self.assertIn(flow_id, self._persisted())

        # state 不匹配：必须拒绝
        status, err = http_json(base + "/api/add/complete", {
            "flow": flow_id,
            "url": "http://127.0.0.1:1234/oauth-callback?state=other&code=x",
        })
        self.assertEqual(status, 400)
        self.assertIn("state", err.get("error", ""))

        # 没有 state：也必须拒绝（不能因为缺参数就跳过校验）
        status, err = http_json(base + "/api/add/complete", {
            "flow": flow_id,
            "url": "http://127.0.0.1:1234/oauth-callback?code=x",
        })
        self.assertEqual(status, 400)
        self.assertIn("state", err.get("error", ""))

        # 没有 code：必须拒绝
        status, err = http_json(base + "/api/add/complete", {
            "flow": flow_id,
            "url": f"http://127.0.0.1:1234/oauth-callback?state={flow_id}",
        })
        self.assertEqual(status, 400)
        self.assertIn("code", err.get("error", ""))

        # 正常粘贴回调：完成入库
        status, done = http_json(base + "/api/add/complete", {
            "flow": flow_id,
            "url": f"http://127.0.0.1:1234/oauth-callback?state={flow_id}&code=manual-code",
        })
        self.assertEqual(status, 200, done)
        self.assertEqual(done["email"], "test@example.com")

        store = json.loads(agy.STORE_PATH.read_text(encoding="utf-8"))
        emails = [a.get("email") for a in store["accounts"].values()]
        self.assertIn("test@example.com", emails)
        self.assertEqual(self._persisted(), {}, "完成后应清理持久化流程")
        self.assertEqual(self.exchanges[-1][0], "manual-code")

    def test_stale_flow_is_not_restored(self):
        flow = agy.LoginFlow().start()
        self._stop_listener(flow)
        agy.LOGIN_FLOWS.clear()
        # 手动把持久化时间改成超时之前
        data = json.loads(agy.LOGIN_FLOWS_PATH.read_text(encoding="utf-8"))
        data["flows"][flow.state]["created"] = agy.now() - agy.LOGIN_TIMEOUT - 60
        agy.LOGIN_FLOWS_PATH.write_text(json.dumps(data), encoding="utf-8")
        agy._load_login_flows()
        self.assertNotIn(flow.state, agy.LOGIN_FLOWS, "过期流程不应恢复")


if __name__ == "__main__":
    unittest.main(verbosity=2)
