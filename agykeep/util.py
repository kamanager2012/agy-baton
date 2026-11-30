"""通用小工具：时间、锁、原子写、自启动命令。"""
from __future__ import annotations

import base64
import fcntl
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
import platform

from . import core as mod_core
from . import state as mod_state



# ---------------------------------------------------------------- 平台识别与通用小工具

def is_macos() -> bool:
    """是否为 macOS（Darwin）宿主环境。"""
    return sys.platform == "darwin"


def on_wsl() -> bool:
    """是否为 WSL 环境。"""
    try:
        return "microsoft" in platform.release().lower()
    except Exception:
        return False


def platform_tag() -> str:
    """返回当前运行平台标签：'macos' / 'wsl' / 'linux'。"""
    if is_macos():
        return "macos"
    return "wsl" if on_wsl() else "linux"


def now() -> float:
    return time.time()



def rfc3339(ts: float) -> str:
    """Go time.RFC3339Nano 能解析的带纳秒本地时间，例如 2026-11-23T13:33:19.107793615+08:00"""
    dt = datetime.fromtimestamp(ts).astimezone()
    nanos = int(round((ts - int(ts)) * 1_000_000_000))
    if nanos >= 1_000_000_000:
        nanos -= 1_000_000_000
    off = dt.strftime("%z")
    return f"{dt:%Y-%m-%dT%H:%M:%S}.{nanos:09d}{off[:3]}:{off[3:]}"



def parse_ts(value) -> float | None:
    if not value:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    s = re.sub(r"(\.\d{6})\d+", r"\1", s)          # 纳秒 -> 微秒，fromisoformat 才吃
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(s).timestamp()
    except ValueError:
        return None



def human_left(ts: float | None) -> str:
    if not ts:
        return "-"
    delta = ts - now()
    if delta <= 0:
        return mod_core.cli_tr("已过期")
    m = int(delta // 60)
    if m < 60:
        return mod_core.cli_tr(f"{m} 分钟")
    h, m = divmod(m, 60)
    if h < 48:
        return mod_core.cli_tr(f"{h} 小时 {m} 分")
    return mod_core.cli_tr(f"{h // 24} 天 {h % 24} 小时")



def human_ago(ts: float | None) -> str:
    if not ts:
        return "-"
    delta = now() - ts
    if delta < 60:
        return mod_core.cli_tr("刚刚")
    m = int(delta // 60)
    if m < 60:
        return mod_core.cli_tr(f"{m} 分钟前")
    h = m // 60
    if h < 48:
        return mod_core.cli_tr(f"{h} 小时前")
    return mod_core.cli_tr(f"{h // 24} 天前")



def human_reset(iso: str | None) -> str:
    ts = parse_ts(iso)
    if not ts:
        return ""
    delta = ts - now()
    if delta <= 0:
        return mod_core.cli_tr("已刷新")
    m = int(delta // 60)
    if m < 60:
        return mod_core.cli_tr(f"{m} 分钟后刷新")
    h, m = divmod(m, 60)
    if h < 48:
        return mod_core.cli_tr(f"{h} 小时 {m} 分后刷新")
    return mod_core.cli_tr(f"{h // 24} 天后刷新")



def b64url_decode(data: str) -> bytes:
    data = data.strip()
    data += "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data.encode("ascii"))



def decode_jwt(token: str) -> dict:
    try:
        parts = token.split(".")
        if len(parts) < 2:
            return {}
        return json.loads(b64url_decode(parts[1]))
    except Exception:
        return {}



def short_id(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]



@contextmanager
def file_lock():
    """进程内可重入（RLock + 线程深度计数），跨进程用 flock 串行。

    重入场景：cmd_use 持锁调 switch_to -> ensure_fresh 内部再拿锁保存凭据。
    flock 只在深度 0 时获取/释放，同线程重入不会自锁。
    """
    mod_state.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    depth = getattr(mod_state._LOCK_STATE, "depth", 0)
    if depth == 0:
        mod_state._LOCK_GUARD.acquire()
        fd = os.open(mod_state.LOCK_PATH, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
        except BaseException:
            os.close(fd)
            mod_state._LOCK_GUARD.release()
            raise
        mod_state._LOCK_STATE.fd = fd
    mod_state._LOCK_STATE.depth = depth + 1
    try:
        yield
    finally:
        mod_state._LOCK_STATE.depth -= 1
        if mod_state._LOCK_STATE.depth == 0:
            fd = mod_state._LOCK_STATE.fd
            mod_state._LOCK_STATE.fd = None
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)
                mod_state._LOCK_GUARD.release()



def atomic_write(path: Path, data: bytes, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".agykeep-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
        try:
            dfd = os.open(str(path.parent), os.O_DIRECTORY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
        except OSError:
            pass
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise



def json_dumps(obj) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")



# ---------------------------------------------------------------- 渲染

def _fmt_tokens(n) -> str:
    """tokdash 风格紧凑数字：1.38B / 255.4M / 12.3k。"""
    try:
        n = float(n or 0)
    except (TypeError, ValueError):
        return "0"
    for unit, div in (("B", 1e9), ("M", 1e6), ("k", 1e3)):
        if abs(n) >= div:
            return f"{n / div:.2f}{unit}" if unit == "B" else f"{n / div:.1f}{unit}"
    return str(int(n))



def self_command() -> list[str]:
    """重新启动本工具的 argv：优先安装后的 ``agykeep``，否则 ``python -m agykeep``。"""
    exe = shutil.which("agykeep") or shutil.which("agy-baton") or shutil.which("agy-switch")
    if exe:
        return [exe]
    return [sys.executable, "-m", "agykeep"]


def self_env() -> dict:
    """让 ``python -m agykeep`` 子进程能找到本包（开发/测试环境）。"""
    env = os.environ.copy()
    pkg_parent = str(Path(__file__).resolve().parent.parent)
    old = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = pkg_parent + ((os.pathsep + old) if old else "")
    return env
