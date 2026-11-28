#!/usr/bin/env python3
"""切号自愈：旧 agy 会话把旧凭据写回时，只纠正「切回上一个账号」这一种情况。"""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agy_switch as agy  # noqa: E402


def cred(rt: str, email: str = "", expiry_hours: int = 1) -> dict:
    exp = (datetime.now() + timedelta(hours=expiry_hours)).replace(microsecond=0).isoformat()
    out = {"token": {"access_token": "at-" + rt, "refresh_token": rt, "expiry": exp}}
    if email:
        out["id_token_email"] = email      # 真实凭据靠 id_token 认人；没有时回退到 refresh_token
    return out


class ReconcileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="agy-switch-reconcile-"))
        self.saved = {}
        for name in ("STORE_PATH", "LOCK_PATH", "LIVE_TOKEN", "BACKUP_DIR"):
            self.saved[name] = getattr(agy, name)
        agy.STORE_PATH = self.tmp / "accounts.json"
        agy.LOCK_PATH = self.tmp / "lock"
        agy.LIVE_TOKEN = self.tmp / "live.json"
        agy.BACKUP_DIR = self.tmp / "backups"
        self._cache, self._mtime = agy._STORE_CACHE, agy._STORE_MTIME_NS
        agy._STORE_CACHE, agy._STORE_MTIME_NS = None, 0
        agy._RECONCILE_STATE["checked_at"] = 0.0
        agy._RECONCILE_STATE["probed_for"] = None
        self.store = {"accounts": {
            "a1": {"id": "a1", "email": "a1@example.com",
                   "credential": cred("rt-1", "a1@example.com")},
            "a2": {"id": "a2", "email": "a2@example.com",
                   "credential": cred("rt-2", "a2@example.com")},
        }, "active": "a2",
            "last_switch": {"id": "a2", "email": "a2@example.com",
                            "ts": int(agy.now()) - 60, "prev_id": "a1"}}
        agy.save_store(self.store)
        self._write_live("rt-1", "a1@example.com")

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(agy, name, value)
        agy._STORE_CACHE, agy._STORE_MTIME_NS = self._cache, self._mtime
        agy._RECONCILE_STATE["checked_at"] = 0.0
        agy._RECONCILE_STATE["probed_for"] = None

    def _write_live(self, rt: str, email: str = ""):
        agy.LIVE_TOKEN.write_text(json.dumps(cred(rt, email)), encoding="utf-8")

    def _live_rt(self) -> str:
        return json.loads(agy.LIVE_TOKEN.read_text("utf-8"))["token"]["refresh_token"]

    def test_restores_when_old_session_wrote_back(self):
        out = agy.reconcile_live(self.store)
        self.assertEqual(out, {"restored": "a2", "reverted_to": "a1"})
        self.assertEqual(self._live_rt(), "rt-2")

    def test_ignores_a_third_account(self):
        self._write_live("rt-3")
        self.assertIsNone(agy.reconcile_live(self.store))
        self.assertEqual(self._live_rt(), "rt-3")

    def test_ignores_stale_switch(self):
        self.store["last_switch"]["ts"] = int(agy.now()) - 4000
        self.assertIsNone(agy.reconcile_live(self.store))
        self.assertEqual(self._live_rt(), "rt-1")

    def test_identifies_by_userinfo_when_token_rotated(self):
        # live 凭据既无 id_token、refresh_token 又被轮换：靠 userinfo 认出是切换前账号
        live = {"token": {"access_token": "at-old", "refresh_token": "rt-rotated",
                          "expiry": (datetime.now() + timedelta(hours=1)).isoformat()}}
        agy.LIVE_TOKEN.write_text(json.dumps(live), encoding="utf-8")
        calls = []
        orig = agy.fetch_userinfo
        agy.fetch_userinfo = lambda cred, timeout=6: (
            calls.append(1), {"email": "a1@example.com"})[1]
        try:
            out = agy.reconcile_live(self.store)
        finally:
            agy.fetch_userinfo = orig
        self.assertEqual(out, {"restored": "a2", "reverted_to": "a1"})
        self.assertEqual(len(calls), 1)
        self.assertEqual(self._live_rt(), "rt-2")

    def test_probe_happens_once_per_switch(self):
        live = {"token": {"access_token": "at-old", "refresh_token": "rt-rotated",
                          "expiry": (datetime.now() + timedelta(hours=1)).isoformat()}}
        agy.LIVE_TOKEN.write_text(json.dumps(live), encoding="utf-8")
        calls = []
        orig = agy.fetch_userinfo
        agy.fetch_userinfo = lambda cred, timeout=6: (calls.append(1), {})[1]
        try:
            self.assertIsNone(agy.reconcile_live(self.store))
            agy._RECONCILE_STATE["checked_at"] = 0.0     # 解除 20s 节流，模拟下一次状态查询
            self.assertIsNone(agy.reconcile_live(self.store))
        finally:
            agy.fetch_userinfo = orig
        self.assertEqual(len(calls), 1)                  # 同一周期只探一次

    def test_switch_records_previous_account(self):
        agy.switch_to("a2", self.store, sync=True, do_refresh=False,
                      verbose=False, keyring=False, restart=False)
        saved = agy.load_store()
        self.assertEqual(saved["last_switch"]["prev_id"], "a1")
        self.assertEqual(self._live_rt(), "rt-2")


if __name__ == "__main__":
    unittest.main()
