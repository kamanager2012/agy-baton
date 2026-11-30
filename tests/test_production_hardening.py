#!/usr/bin/env python3
"""v0.11.0 生产级修复的回归测试。

覆盖审计确认的缺陷：
- F1/F2 本地 API 无鉴权 / DNS rebinding / CSRF（Host 白名单 + 会话令牌 + Content-Type）
- C1 `agy-switch use --restart` NameError 崩溃 + last_switch 未落盘
- C2 跨进程读-改-写丢更新（store_txn 事务）
- C9 账号库损坏无恢复路径（.bak 自动恢复）
- 运维：备份/恢复、审计日志、健康检查、安全响应头、权限收紧

全部使用临时 AGYKEEP_HOME 等价路径，不触真实账号、不发网络请求。
"""
from __future__ import annotations
import http.client
import http.server
import io
import json
import os
import sys
import tarfile
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agykeep as agy  # noqa: E402

PATH_NAMES = (
    "CONFIG_DIR", "STORE_PATH", "LOCK_PATH", "LOGIN_FLOWS_PATH",
    "QUOTA_HISTORY_PATH", "BACKUP_DIR", "PROFILE_DIR", "LIVE_TOKEN",
)

TOKEN = "test-token-v0110"


def fake_account(email: str = "prod@example.com") -> dict:
    aid = "email:" + email
    return {
        "id": aid,
        "email": email,
        "created_at": int(agy.now()),
        "credential": {
            "token": {
                "access_token": "ya29.fake",
                "refresh_token": "1//fake-refresh",
                "token_type": "Bearer",
                "expiry": agy.rfc3339(agy.now() + 3600),
                "expires_in": 3600,
            },
            "auth_method": "consumer",
        },
    }


def write_store_file(path: Path, data: dict, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), "utf-8")
    os.chmod(path, mode)


class ProductionCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agykeep-prod-"))
        self._orig = {name: getattr(agy, name) for name in PATH_NAMES}
        agy.CONFIG_DIR = self.tmp
        agy.STORE_PATH = self.tmp / "accounts.json"
        agy.LOCK_PATH = self.tmp / "lock"
        agy.LOGIN_FLOWS_PATH = self.tmp / "login_flows.json"
        agy.QUOTA_HISTORY_PATH = self.tmp / "quota_history.jsonl"
        agy.BACKUP_DIR = self.tmp / "backups"
        agy.PROFILE_DIR = self.tmp / "profiles"
        agy.LIVE_TOKEN = self.tmp / "antigravity-oauth-token"
        agy._STORE_CACHE = None
        agy._STORE_MTIME_NS = -1
        agy._quota_cache.clear()

    def tearDown(self):
        for name, value in self._orig.items():
            setattr(agy, name, value)
        agy._STORE_CACHE = None
        agy._STORE_MTIME_NS = -1
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)


class NetAllowlistTest(unittest.TestCase):
    def test_non_https_or_unknown_host_is_rejected_before_network(self):
        import agykeep.net as net
        status, body = net.http_json("http://127.0.0.1:9/never")
        self.assertEqual(status, 0)
        self.assertIn("白名单", body.get("_error", ""))
        status, body = net.http_json("https://evil.example/never")
        self.assertEqual(status, 0)
        self.assertIn("白名单", body.get("_error", ""))
        self.assertIsNone(net._NoRedirect().redirect_request(None, None, 302, "Found", {}, "https://evil.example/"))

    def test_get_method_does_not_send_a_json_body(self):
        import agykeep.net as net
        from unittest import mock
        response = mock.Mock()
        response.__enter__ = lambda self: self
        response.__exit__ = lambda *args: False
        response.geturl.return_value = "https://www.googleapis.com/oauth2/v3/userinfo"
        response.read.return_value = b'{"sub": "s1"}'
        response.status = 200
        with mock.patch.object(net._OPENER, "open", return_value=response) as opened:
            status, body = net.http_json("https://www.googleapis.com/oauth2/v3/userinfo",
                                         token="tok", method="GET")
        self.assertEqual(status, 200)
        self.assertEqual(body["sub"], "s1")
        req = opened.call_args.args[0]
        self.assertEqual(req.get_method(), "GET")
        self.assertIsNone(req.data)


class SecurePathsTest(ProductionCase):
    def test_cache_and_backup_files_are_private(self):
        from unittest import mock
        cache = self.tmp / "cache"
        quota_cache = self.tmp / "quota_cache.json"
        quota_cache.write_text("{}", "utf-8")
        os.chmod(quota_cache, 0o644)
        mod_state_paths = mock.patch.multiple(
            agy, CACHE_DIR=cache, _QUOTA_CACHE_FILE=quota_cache)
        with mod_state_paths:
            agy.secure_paths()
        self.assertEqual(cache.stat().st_mode & 0o777, 0o700)
        self.assertEqual(quota_cache.stat().st_mode & 0o777, 0o600)

    def test_backup_live_sets_private_mode(self):
        agy.LIVE_TOKEN.write_text("{}", "utf-8")
        os.chmod(agy.LIVE_TOKEN, 0o644)
        agy.backup_live()
        backups = list(agy.BACKUP_DIR.glob("antigravity-oauth-token.*"))
        self.assertTrue(backups)
        self.assertEqual(backups[0].stat().st_mode & 0o777, 0o600)


class SecurityGuardTest(ProductionCase):
    def test_host_allowlist_blocks_rebinding(self):
        for host in ("127.0.0.1:3799", "localhost:3799", "[::1]:3799",
                     "127.0.0.1", "localhost", "::1"):
            self.assertTrue(agy.host_allowed(host), host)
        for host in ("evil.example", "127.0.0.1.evil.example:3799",
                     "evil.example:3799", "0.0.0.0:3799", "", "localhost.evil.example"):
            self.assertFalse(agy.host_allowed(host), host)

    def test_serve_rejects_non_loopback_and_parser_has_no_remote_flag(self):
        with self.assertRaises(SystemExit):
            agy.serve(host="0.0.0.0")
        args = agy.build_parser().parse_args(["serve"])
        self.assertFalse(hasattr(args, "allow_remote"))

    def test_origin_and_fetch_site(self):
        self.assertTrue(agy.origin_allowed("http://127.0.0.1:3799"))
        self.assertTrue(agy.origin_allowed("https://localhost:3799"))
        self.assertFalse(agy.origin_allowed("https://evil.example"))
        self.assertFalse(agy.origin_allowed("null"))
        self.assertTrue(agy.fetch_site_allowed(""))
        self.assertTrue(agy.fetch_site_allowed("same-origin"))
        self.assertTrue(agy.fetch_site_allowed("none"))
        self.assertFalse(agy.fetch_site_allowed("cross-site"))
        # 页面导航允许 same-site（从 DSH 面板 3084 点链接过来），API 仍严格
        self.assertTrue(agy.fetch_site_allowed("same-site", api=False))
        self.assertFalse(agy.fetch_site_allowed("same-site", api=True))
        self.assertFalse(agy.fetch_site_allowed("cross-site", api=False))

    def test_security_headers(self):
        headers = agy.security_headers()
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")

    def test_audit_log_redacts_secret_fields(self):
        buf = io.StringIO()
        with redirect_stderr(buf):
            agy.audit_log("switch", email="a@example.com", token="SECRET",
                          access_token="ya29.secret", authorization="Bearer x")
        line = buf.getvalue().strip()
        self.assertTrue(line.startswith("agykeep audit "))
        rec = json.loads(line[len("agykeep audit "):])
        self.assertEqual(rec["event"], "switch")
        self.assertEqual(rec["email"], "a@example.com")  # 身份保留用于追责
        self.assertEqual(rec["token"], "[redacted]")
        self.assertEqual(rec["access_token"], "[redacted]")
        self.assertEqual(rec["authorization"], "[redacted]")


class StoreRecoveryTest(ProductionCase):
    def test_save_writes_bak_and_corruption_recovers(self):
        store = agy.empty_store()
        store["accounts"]["a1"] = fake_account()
        agy.save_store(store)
        self.assertFalse((self.tmp / "accounts.json.bak").exists())  # 首次写没有上一版
        # 再写一次，.bak 是上一版
        store["accounts"]["a2"] = fake_account("b@example.com")
        agy.save_store(store)
        self.assertTrue((self.tmp / "accounts.json.bak").exists())
        # 破坏当前文件
        bad = self.tmp / "accounts.json"
        bad.write_text("{not json", "utf-8")
        recovered = agy.load_store()
        self.assertIn("a1", recovered["accounts"])
        self.assertTrue(list(self.tmp.glob("accounts.json.corrupt-*")))
        self.assertEqual(json.loads(bad.read_text("utf-8"))["accounts"]["a1"]["email"],
                         "prod@example.com")

    def test_corruption_without_bak_fails_loudly(self):
        self.tmp.mkdir(exist_ok=True)
        (self.tmp / "accounts.json").write_text("garbage", "utf-8")
        with self.assertRaises(SystemExit):
            agy.load_store()

    def test_store_txn_reloads_external_update(self):
        store = agy.empty_store()
        store["accounts"]["a1"] = fake_account()
        agy.save_store(store)
        agy.get_store()  # 填进程内缓存
        # 模拟另一个进程写入新账号
        disk = agy.load_store()
        disk["accounts"]["a2"] = fake_account("b@example.com")
        write_store_file(agy.STORE_PATH, disk)
        disk["accounts"]["a3"] = fake_account("c@example.com")
        write_store_file(agy.STORE_PATH, disk)
        with agy.store_txn() as txn:
            self.assertIn("a2", txn["accounts"], "事务必须重新读盘，不能拿旧缓存覆盖")
            txn["accounts"]["a4"] = fake_account("d@example.com")
        final = agy.load_store()
        self.assertEqual(set(final["accounts"]), {"a1", "a2", "a3", "a4"})


class BackupRestoreTest(ProductionCase):
    def test_backup_restore_roundtrip(self):
        store = agy.empty_store()
        store["accounts"]["a1"] = fake_account()
        agy.save_store(store)
        archive = agy.backup_config()
        self.assertTrue(archive.exists())
        self.assertEqual(oct(archive.stat().st_mode & 0o777), "0o600")
        # 改动后恢复
        store["accounts"]["a2"] = fake_account("b@example.com")
        agy.save_store(store)
        with self.assertRaises(SystemExit):
            agy.restore_config(str(archive))  # 无 --force 必须拒绝
        info = agy.restore_config(str(archive), force=True)
        self.assertTrue(info["ok"])
        self.assertTrue(Path(info["safety_backup"]).exists())
        restored = agy.load_store()
        self.assertEqual(set(restored["accounts"]), {"a1"})

    def test_restore_sanitizes_unsafe_account_ids(self):
        bad = "x');window.__xss=1;//"
        source = {
            "version": 1, "active": bad,
            "accounts": {bad: {"id": bad, "email": "restore@example.com"}},
            "switch_log": [{"ts": 1, "id": bad, "prev_id": bad,
                            "email": "restore@example.com"}],
            "last_switch": {"id": bad, "prev_id": bad, "ts": 1},
        }
        agy.save_store(agy.empty_store())   # restore_config 会先给当前数据做安全备份
        archive = self.tmp / "unsafe-ids.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            data = json.dumps(source).encode()
            info = tarfile.TarInfo("accounts.json")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        agy.restore_config(str(archive), force=True)
        restored = agy.load_store()
        new_id = next(iter(restored["accounts"]))
        self.assertTrue(agy._valid_account_id(new_id))
        self.assertEqual(restored["active"], new_id)
        self.assertEqual(restored["switch_log"][0]["id"], new_id)
        self.assertEqual(restored["switch_log"][0]["prev_id"], new_id)
        self.assertEqual(restored["last_switch"]["id"], new_id)
        self.assertEqual(restored["last_switch"]["prev_id"], new_id)

    def test_restore_rejects_arbitrary_members(self):
        evil = self.tmp / "evil.tar.gz"
        with tarfile.open(evil, "w:gz") as tar:
            data = json.dumps(agy.empty_store()).encode()
            info = tarfile.TarInfo("accounts.json")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
            other = tarfile.TarInfo("../x.json")
            other.size = 2
            tar.addfile(other, io.BytesIO(b"{}"))
        with self.assertRaises(SystemExit):
            agy.restore_config(str(evil), force=True)


class SwitchRestartRegressionTest(ProductionCase):
    def test_use_restart_does_not_crash_and_persists_last_switch(self):
        store = agy.empty_store()
        store["accounts"]["a1"] = fake_account()
        agy.save_store(store)
        old_ensure = agy.ensure_fresh
        old_restart = agy.restart_agy_sessions
        old_keyring = agy.keyring_write
        agy.ensure_fresh = lambda _store, _acct: None
        agy.restart_agy_sessions = lambda conversation="": {
            "killed": 1, "respawned": [], "total": 1, "terminal": {}}
        agy.keyring_write = lambda _cred: "skip"
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                target = agy.switch_to("email:" + "prod@example.com", store, sync=False,
                                       do_refresh=False, verbose=True, keyring=False,
                                       restart=True)
        finally:
            agy.ensure_fresh = old_ensure
            agy.restart_agy_sessions = old_restart
            agy.keyring_write = old_keyring
            agy._STORE_CACHE = None
            agy._STORE_MTIME_NS = -1
        self.assertEqual(target["id"], "email:" + "prod@example.com")
        self.assertIn("已结束 1 个", out.getvalue())
        on_disk = json.loads(agy.STORE_PATH.read_text("utf-8"))
        self.assertEqual(on_disk["last_switch"]["id"], target["id"])
        self.assertEqual(on_disk["active"], target["id"])
        self.assertTrue(agy.LIVE_TOKEN.exists())


class HttpAuthTest(ProductionCase):
    def setUp(self):
        super().setUp()
        store = agy.empty_store()
        store["accounts"]["a1"] = fake_account()
        agy.save_store(store)
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), agy.UIHandler)
        self.srv.agy_token = TOKEN
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        super().tearDown()

    def request(self, method: str, path: str, headers: dict | None = None,
                body: bytes | None = None) -> tuple[int, dict]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        hdrs = {agy.TOKEN_HEADER: TOKEN}
        hdrs.update(headers or {})
        if body is not None:
            hdrs.setdefault("Content-Type", "application/json")
        try:
            conn.request(method, path, body=body, headers=hdrs)
            resp = conn.getresponse()
            raw = resp.read()
            try:
                data = json.loads(raw or b"{}")
            except json.JSONDecodeError:
                data = {"raw": raw.decode("utf-8", "replace")}
            return resp.status, data
        finally:
            conn.close()

    def test_invalid_content_length_returns_400(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.putrequest("POST", "/api/settings")
            conn.putheader(agy.TOKEN_HEADER, TOKEN)
            conn.putheader("Content-Type", "application/json")
            conn.putheader("Content-Length", "not-a-number")
            conn.endheaders()
            resp = conn.getresponse()
            self.assertEqual(resp.status, 400)
            resp.read()
        finally:
            conn.close()

    def test_legacy_token_headers_are_accepted(self):
        for header in agy.LEGACY_TOKEN_HEADERS:
            status, _ = self.request("GET", "/api/state", headers={agy.TOKEN_HEADER: "", header: TOKEN})
            self.assertEqual(status, 200, header)

    def test_head_is_supported_without_body(self):
        status, data = self.request("HEAD", "/healthz", headers={agy.TOKEN_HEADER: ""})
        self.assertEqual(status, 200)
        self.assertEqual(data, {})

    def test_healthz_public_but_host_checked(self):
        status, data = self.request("GET", "/healthz", headers={agy.TOKEN_HEADER: ""})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        status, _ = self.request("GET", "/healthz", headers={"Host": "evil.example"})
        self.assertEqual(status, 403)

    def test_api_requires_token(self):
        status, data = self.request("GET", "/api/health", headers={agy.TOKEN_HEADER: ""})
        self.assertEqual(status, 401)
        self.assertIn("令牌", data["error"])
        status, data = self.request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(data["version"], agy.VERSION)
        self.assertTrue(data["store_ok"])

    def test_export_defaults_to_metadata_only(self):
        status, data = self.request("GET", "/api/export")
        self.assertEqual(status, 200)
        self.assertFalse(data["creds"])
        self.assertNotIn("credential", data["accounts"][0])
        status, data = self.request("GET", "/api/export?creds=abc")
        self.assertEqual(status, 200)
        self.assertFalse(data["creds"])
        status, data = self.request("GET", "/api/export?creds=1")
        self.assertEqual(status, 200)
        self.assertTrue(data["creds"])
        self.assertIn("credential", data["accounts"][0])

    def test_missing_conversation_returns_404(self):
        status, data = self.request("GET", "/api/conversation?id=does-not-exist")
        self.assertEqual(status, 404)
        self.assertFalse(data["ok"])

    def test_bad_setting_value_returns_friendly_400(self):
        body = json.dumps({"auto_switch_threshold": "not-a-number"}).encode()
        status, data = self.request("POST", "/api/settings", body=body)
        self.assertEqual(status, 400)
        self.assertIn("触发阈值", data["error"])
        self.assertNotIn("could not convert", data["error"])

    def test_evil_host_and_origin_rejected(self):
        status, _ = self.request("GET", "/api/health", headers={"Host": "rebind.example:3799"})
        self.assertEqual(status, 403)
        status, _ = self.request("GET", "/api/health", headers={"Origin": "https://evil.example"})
        self.assertEqual(status, 403)
        status, _ = self.request("GET", "/api/health", headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(status, 403)

    def test_index_injects_valid_token_and_no_placeholder(self):
        status, data = self.request("GET", "/", headers={agy.TOKEN_HEADER: ""})
        self.assertEqual(status, 200)
        raw = data.get("raw", "")
        self.assertIn(f'window.__AGY_TOKEN__ = "{TOKEN}";', raw)
        self.assertNotIn("__AGY_TOKEN_VALUE__", raw)

    def test_post_requires_json_content_type(self):
        status, data = self.request("POST", "/api/settings", body=b"{}",
                                    headers={"Content-Type": "text/plain"})
        self.assertEqual(status, 415)
        status, _ = self.request("POST", "/api/settings", body=b"{}")
        self.assertEqual(status, 200)

    def test_malformed_json_returns_400_not_silent_success(self):
        for path in ("/api/settings", "/api/import/apply"):
            status, data = self.request("POST", path, body=b"{not json")
            self.assertEqual(status, 400, path)
            self.assertIn("JSON", data["error"], path)


if __name__ == "__main__":
    unittest.main()
