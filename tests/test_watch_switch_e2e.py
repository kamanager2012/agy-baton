#!/usr/bin/env python3
"""watch 端到端（真切换）：在 PID 命名空间里跑真实 watch 子进程，真正切号但不碰宿主进程/凭据。"""
import json
import os
import shutil
import signal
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


def namespace_supported() -> bool:
    if not shutil.which("unshare"):
        return False
    try:
        return subprocess.run(["unshare", "-r", "-fp", "--mount-proc", "true"],
                              capture_output=True, timeout=10).returncode == 0
    except Exception:
        return False


@unittest.skipUnless(namespace_supported(), "需要 rootless PID namespace（unshare -r）")
class WatchRealSwitchE2ETest(unittest.TestCase):
    def test_429_switches_account_in_sandbox(self):
        tmp = Path(tempfile.mkdtemp(prefix="agy-watch-switch-"))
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
                    "AGYCRED": "/bin/false", "NO_COLOR": "1", "PYTHONUNBUFFERED": "1"})
        proc = subprocess.Popen(
            ["unshare", "-r", "-fp", "--mount-proc",
             sys.executable, "-m", "agy_switch", "watch", "--interval", "0.2"],
            cwd=str(REPO), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1, start_new_session=True)
        out = ""
        try:
            time.sleep(1.5)
            with log.open("a", encoding="utf-8") as fh:
                fh.write("RESOURCE_EXHAUSTED (code 429): Individual quota reached\n")
            deadline = time.time() + 20
            while time.time() < deadline and "switched" not in out:
                line = proc.stdout.readline()
                if not line:
                    break
                out += line
        finally:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)   # unshare 会 fork，整组杀
            except Exception:
                proc.kill()
            try:
                out += proc.communicate(timeout=10)[0] or ""
            except Exception:
                proc.wait(timeout=5)

        self.assertIn('"action": "switched"', out, out)
        saved = json.loads((cfg / "accounts.json").read_text("utf-8"))
        self.assertEqual(saved["active"], "a2")
        self.assertEqual(saved["last_switch"]["prev_id"], "a1")
        live_now = json.loads(live.read_text("utf-8"))
        self.assertEqual(live_now["token"]["refresh_token"], "rt-2")
        self.assertIs(saved["accounts"]["a2"].get("_switch_verified"), True)


if __name__ == "__main__":
    unittest.main()
