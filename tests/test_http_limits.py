#!/usr/bin/env python3
"""HTTP 边界与错误可见性：大请求体 413、健康检查带错误计数、MCP 切号幂等。"""
import io
import json
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


def cred(rt: str, email: str) -> dict:
    exp = (datetime.now() + timedelta(hours=1)).replace(microsecond=0).isoformat()
    return {"id_token_email": email,
            "token": {"access_token": "at-" + rt, "refresh_token": rt, "expiry": exp}}


class BodyLimitTest(unittest.TestCase):
    def test_too_large_raises(self):
        h = types.SimpleNamespace(headers={"Content-Length": str(agy.MAX_BODY_BYTES + 1)},
                                  rfile=io.BytesIO(b""))
        with self.assertRaises(agy.BodyTooLarge):
            agy.UIHandler._body(h)

    def test_normal_body_parsed(self):
        h = types.SimpleNamespace(headers={"Content-Length": "13"},
                                  rfile=io.BytesIO(b'{"id": "a1"}'))
        self.assertEqual(agy.UIHandler._body(h), {"id": "a1"})


class HealthErrorTest(unittest.TestCase):
    def test_errors_surface_in_health(self):
        agy._note_error("unit_probe", ValueError("boom"))
        payload = agy.health_payload()
        self.assertGreaterEqual(payload["errors"].get("unit_probe", 0), 1)


class McpSwitchIdempotencyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-switch-mcp-"))
        self.saved = {n: getattr(agy, n) for n in
                      ("STORE_PATH", "LOCK_PATH", "LIVE_TOKEN", "BACKUP_DIR")}
        agy.STORE_PATH = self.tmp / "accounts.json"
        agy.LOCK_PATH = self.tmp / "lock"
        agy.LIVE_TOKEN = self.tmp / "live.json"
        agy.BACKUP_DIR = self.tmp / "backups"
        self._cache, self._mtime = agy._STORE_CACHE, agy._STORE_MTIME_NS
        agy._STORE_CACHE, agy._STORE_MTIME_NS = None, 0
        agy._MCP_SWITCH_LAST.update(key=None, ts=0.0, text="")
        self.store = {"accounts": {
            "a1": {"id": "a1", "email": "a1@example.com", "credential": cred("rt-1", "a1@example.com")},
            "a2": {"id": "a2", "email": "a2@example.com", "credential": cred("rt-2", "a2@example.com")},
        }, "active": "a1"}
        agy.save_store(self.store)
        agy.LIVE_TOKEN.write_text(json.dumps(self.store["accounts"]["a1"]["credential"]), "utf-8")
        self.writes = 0
        self._orig_write = agy.write_live_credential

        def counting(c):
            self.writes += 1
            self._orig_write(c)

        agy.write_live_credential = counting

    def tearDown(self):
        agy.write_live_credential = self._orig_write
        for name, value in self.saved.items():
            setattr(agy, name, value)
        agy._STORE_CACHE, agy._STORE_MTIME_NS = self._cache, self._mtime
        agy._MCP_SWITCH_LAST.update(key=None, ts=0.0, text="")

    def _switch(self):
        return agy._mcp_call("agy_switch", {"account": "a2", "confirm": True},
                             store=self.store, quotas={}, live_email="a1@example.com")

    def test_second_call_reuses_result(self):
        text1, err1 = self._switch()
        self.assertFalse(err1)
        self.assertEqual(self.writes, 1)
        text2, err2 = self._switch()
        self.assertFalse(err2)
        self.assertIn("复用上次结果", text2)
        self.assertEqual(self.writes, 1)          # 没有第二次写凭据
        self.assertEqual(agy.load_store()["last_switch"]["id"], "a2")


if __name__ == "__main__":
    unittest.main()
