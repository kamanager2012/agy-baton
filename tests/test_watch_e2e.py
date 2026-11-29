#!/usr/bin/env python3
"""watch 端到端：真实子进程 + 真实日志文件 + 沙盒账号库（dry-run，不碰真实凭据/进程）。"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def cred(rt: str, email: str) -> dict:
    exp = (datetime.now() + timedelta(hours=1)).replace(microsecond=0).isoformat()
    return {"id_token_email": email,
            "token": {"access_token": "at-" + rt, "refresh_token": rt, "expiry": exp}}


def quota(remaining: float) -> dict:
    return {"plan": "Google AI Pro", "_ts": time.time(),
            "groups": [{"name": "Gemini", "family": "gemini", "buckets": [
                {"id": "gemini-5h", "remaining": remaining},
                {"id": "gemini-weekly", "remaining": remaining}]}]}


class WatchE2ETest(unittest.TestCase):
    def test_log_signal_drives_real_watch_process(self):
        tmp = Path(tempfile.mkdtemp(prefix="agy-watch-e2e-"))
        cfg, gem, logs = tmp / "config", tmp / "gemini", tmp / "logs"
        for d in (cfg, gem, logs):
            d.mkdir()
        store = {"accounts": {
            "a1": {"id": "a1", "email": "a1@example.com",
                   "credential": cred("rt-1", "a1@example.com")},
            "a2": {"id": "a2", "email": "a2@example.com",
                   "credential": cred("rt-2", "a2@example.com")}},
            "active": "a1",
            "settings": {"keyring": False, "notify": False}}
        (cfg / "accounts.json").write_text(json.dumps(store), encoding="utf-8")
        live = gem / "live.json"
        live.write_text(json.dumps(store["accounts"]["a1"]["credential"]), encoding="utf-8")
        (cfg / "quota_cache.json").write_text(json.dumps(
            {"a1": quota(0.1), "a2": quota(0.9)}), encoding="utf-8")
        log = logs / "cli-1.log"
        log.write_text("", encoding="utf-8")

        env = os.environ.copy()
        env.update({"AGY_SWITCH_HOME": str(cfg), "AGY_GEMINI_DIR": str(gem),
                    "AGY_LOG_DIR": str(logs), "AGY_SWITCH_LIVE": str(live),
                    "AGYCRED": "/bin/false", "NO_COLOR": "1"})
        proc = subprocess.Popen(
            [sys.executable, "-m", "agy_switch", "watch", "--interval", "0.2", "--dry-run"],
            cwd=str(REPO), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1)
        try:
            time.sleep(1.2)                      # 让 watcher 先记下当前文件大小
            with log.open("a", encoding="utf-8") as fh:
                fh.write("RESOURCE_EXHAUSTED (code 429): Individual quota reached\n")
            deadline = time.time() + 15
            out = ""
            while time.time() < deadline:
                line = proc.stdout.readline()
                if not line:
                    break
                out += line
                if "would-switch" in out:
                    break
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
            out = out + (proc.stdout.read() or "")
        self.assertIn("would-switch", out, out)
        self.assertIn("a2@example.com", out, out)
        self.assertEqual(json.loads((cfg / "accounts.json").read_text("utf-8"))["active"], "a1")


if __name__ == "__main__":
    unittest.main()
