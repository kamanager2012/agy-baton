"""并行 profile 与隔离实例。"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import time
from pathlib import Path

from . import accounts as mod_accounts
from . import conversations as mod_conversations
from . import credentials as mod_credentials
from . import quota as mod_quota
from . import state as mod_state
from . import util as mod_util



# ---------------------------------------------------------------- 隔离运行与并行实例

def _profile_path(account_id: str) -> Path:
    aid = re.sub(r"[^A-Za-z0-9._-]", "_", str(account_id))[:64]
    return mod_state.PROFILE_DIR / aid



def _read_profile_manifest(profile: Path) -> dict:
    try:
        data = json.loads((profile / "profile.json").read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}



def _write_profile_manifest(profile: Path, data: dict) -> None:
    mod_util.atomic_write(profile / "profile.json", mod_util.json_dumps(data), 0o600)



def _prepare_profile(store: dict, target: dict) -> Path:
    profile = _profile_path(target["id"])
    cli_dir = profile / "antigravity-cli"
    profile.mkdir(parents=True, exist_ok=True)
    os.chmod(profile, 0o700)
    token_path = cli_dir / "antigravity-oauth-token"
    if token_path.exists():
        try:
            existing = json.loads(token_path.read_text("utf-8"))
        except (OSError, ValueError):
            existing = None
        if existing:
            aid, _ = mod_accounts.find_account(store, existing)
            if aid is None:
                same_token = ((existing.get("token") or {}).get("refresh_token") ==
                              (target.get("credential") or {}).get("token", {}).get("refresh_token"))
                if not same_token:
                    raise ValueError("实例目录已被其他账号占用")
            elif aid != target["id"]:
                raise ValueError("实例目录已被其他账号占用")
    cli_dir.mkdir(parents=True, exist_ok=True)
    mod_util.atomic_write(token_path, mod_util.json_dumps(target["credential"]), 0o600)
    link = profile / "config"
    if mod_state.SHARED_CONFIG.exists() and not link.exists():
        try:
            link.symlink_to(mod_state.SHARED_CONFIG, target_is_directory=True)
        except OSError:
            pass
    live_settings = mod_state.CLI_DIR / "settings.json"
    if live_settings.exists() and not (cli_dir / "settings.json").exists():
        try:
            shutil.copy2(live_settings, cli_dir / "settings.json")
        except OSError:
            pass
    manifest = _read_profile_manifest(profile)
    manifest.update({"version": 1, "account_id": target["id"],
                     "created_at": manifest.get("created_at") or int(mod_util.now()),
                     "config_mode": manifest.get("config_mode") or "shared"})
    _write_profile_manifest(profile, manifest)
    return profile



def _sync_profile_token(profile: Path) -> None:
    try:
        cred = json.loads((profile / "antigravity-cli" / "antigravity-oauth-token").read_text("utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(cred, dict):
        return
    with mod_accounts.store_txn() as store:
        mod_accounts.upsert_live(store, cred, touch_active=False)



def _proc_start_time(pid: int) -> int:
    try:
        raw = Path(f"/proc/{pid}/stat").read_text("utf-8")
        return int(raw[raw.rfind(")") + 2:].split()[19])
    except (OSError, ValueError, IndexError):
        pass
    try:
        res = subprocess.run(["ps", "-p", str(int(pid)), "-o", "lstart="],
                             capture_output=True, text=True, timeout=3)
        out = (res.stdout or "").strip()
        if res.returncode == 0 and out:
            return int(hashlib.sha1(out.encode("utf-8")).hexdigest()[:15], 16)
    except Exception:
        pass
    return 0


def _argv_matches_gemini_dir(args: list[str], wanted: str) -> bool:
    for idx, arg in enumerate(args[1:], start=1):
        val = ""
        if arg.startswith("--gemini_dir="):
            val = arg.split("=", 1)[1]
        elif arg == "--gemini_dir" and idx + 1 < len(args):
            val = args[idx + 1]
        if val:
            try:
                if os.path.realpath(val) == wanted:
                    return True
            except OSError:
                continue
    return False


_AGY_BASENAMES = ("agy", "antigravity")


def _profile_processes_ps(wanted: str) -> list[dict]:
    out: list[dict] = []
    try:
        res = subprocess.run(
            ["ps", "-u", str(os.getuid()), "-o", "pid=,pgid=,command="],
            capture_output=True, text=True, timeout=5)
    except Exception:
        return out
    if res.returncode != 0:
        return out
    self_pid = os.getpid()
    for line in (res.stdout or "").splitlines():
        raw = line.strip()
        if not raw:
            continue
        parts = raw.split(None, 2)
        if len(parts) < 3 or not parts[0].isdigit() or not parts[1].isdigit():
            continue
        pid, pgid, cmd = int(parts[0]), int(parts[1]), parts[2].strip()
        if pid == self_pid:
            continue
        try:
            args = shlex.split(cmd)
        except ValueError:
            args = cmd.split()
        if not args or os.path.basename(args[0]) not in _AGY_BASENAMES:
            continue
        if not _argv_matches_gemini_dir(args, wanted):
            continue
        out.append({"pid": pid, "pgid": pgid, "start_time": _proc_start_time(pid)})
    return out


def _profile_processes(profile: Path) -> list[dict]:
    wanted = os.path.realpath(profile)
    out = []
    try:
        entries = list(Path("/proc").iterdir())
    except OSError:
        return _profile_processes_ps(wanted)
    for entry in entries:
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        try:
            if Path(f"/proc/{pid}").stat().st_uid != os.getuid():
                continue
            argv = (entry / "cmdline").read_bytes().split(b"\0")
            args = [x.decode("utf-8", "replace") for x in argv if x]
        except OSError:
            continue
        if not args or os.path.basename(args[0]) not in _AGY_BASENAMES:
            continue
        if not _argv_matches_gemini_dir(args, wanted):
            continue
        try:
            pgid = os.getpgid(pid)
        except OSError:
            pgid = pid
        out.append({"pid": pid, "pgid": pgid, "start_time": _proc_start_time(pid)})
    return out



def profile_list() -> list[dict]:
    with mod_util.file_lock():
        store = mod_accounts.get_store()
    by_path = {_profile_path(aid): acct for aid, acct in store["accounts"].items()}
    rows = []
    try:
        entries = list(mod_state.PROFILE_DIR.iterdir())
    except OSError:
        return rows
    for profile in entries:
        if not profile.is_dir() or profile.is_symlink():
            continue
        acct = by_path.get(profile)
        procs = _profile_processes(profile)
        manifest = _read_profile_manifest(profile)
        rows.append({
            "profile_id": profile.name,
            "account_id": acct["id"] if acct else manifest.get("account_id"),
            "email": mod_accounts.account_email(acct) if acct else "",
            "label": mod_accounts.account_label(acct) if acct else profile.name,
            "path": str(profile),
            "config_mode": manifest.get("config_mode") or "shared",
            "status": "running" if procs else "stopped",
            "pid": procs[0]["pid"] if procs else None,
            "processes": len(procs),
        })
    rows.sort(key=lambda x: (not bool(x["account_id"]), x["label"].lower()))
    return rows



def profile_start(needle: str, agy_args: list[str] | None = None) -> dict:
    with mod_util.file_lock():
        store = mod_accounts.get_store()
        target = mod_credentials.resolve_account(store, needle)
    mod_quota.prewarm_credential(store, target["id"])
    with mod_util.file_lock():
        store = mod_accounts.get_store()
        target = store["accounts"][target["id"]]
    profile = _prepare_profile(store, target)
    running = _profile_processes(profile)
    if running:
        return {"ok": True, "status": "running", "pid": running[0]["pid"], "profile": str(profile)}
    log_path = profile / "run.log"
    fd = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    cmd = [mod_conversations.agy_binary(), f"--gemini_dir={profile}"] + list(agy_args or [])
    try:
        proc = subprocess.Popen(cmd, stdout=fd, stderr=subprocess.STDOUT,
                                start_new_session=True, close_fds=True)
    except FileNotFoundError as exc:
        os.close(fd)
        raise SystemExit("找不到 agy 可执行文件") from exc
    finally:
        os.close(fd)
    return {"ok": True, "status": "running", "pid": proc.pid, "profile": str(profile)}



def profile_stop(needle: str) -> dict:
    with mod_util.file_lock():
        store = mod_accounts.get_store()
        target = mod_credentials.resolve_account(store, needle)
    profile = _profile_path(target["id"])
    procs = _profile_processes(profile)
    for proc in procs:
        if _proc_start_time(proc["pid"]) != proc["start_time"]:
            continue
        try:
            if proc["pgid"] == proc["pid"]:
                os.killpg(proc["pgid"], 15)
            else:
                os.kill(proc["pid"], 15)
        except OSError:
            pass
    deadline = time.time() + 3
    while time.time() < deadline and _profile_processes(profile):
        time.sleep(0.1)
    for proc in _profile_processes(profile):
        if _proc_start_time(proc["pid"]) != proc["start_time"]:
            continue
        try:
            if proc["pgid"] == proc["pid"]:
                os.killpg(proc["pgid"], 9)
            else:
                os.kill(proc["pid"], 9)
        except OSError:
            pass
    _sync_profile_token(profile)
    return {"ok": True, "status": "stopped", "stopped": len(procs), "profile": str(profile)}
