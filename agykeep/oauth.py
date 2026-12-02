"""官方 agy 登录委托。

合规边界（2026-11 起）：本模块不再构造 Google OAuth 请求、不再持有
client_id/client_secret、不再接收本机回调，也不再自行兑换/刷新令牌。
添加账号只有一条路径：启动官方 `agy acp --login`，把 agy 打印的授权链接
交给用户，用户在官方页面完成授权后把授权码/回调地址交回给 agy；成功后
只从 agy 自己的隔离配置目录读取它写下的凭据。

这样 agykeep 仍然可以管理多个账号、手动一键切换，但登录和令牌续期都由
官方 agy 运行时完成，符合 Antigravity Terms/FAQ 对「通过受支持接口运行
未修改的官方 harness」的允许范围。
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

from . import state as mod_state
from . import util as mod_util


class ReauthNeeded(Exception):
    """需要重新登录（由 CLI/服务统一转换为用户提示）。"""


_AUTH_URL_RE = re.compile(r"https://accounts\.google\.com/[^\s'\"<>]+")
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_TOKEN_REL = Path(".gemini") / "antigravity-cli" / "antigravity-oauth-token"


def _agy_binary() -> str:
    from . import conversations as mod_conversations
    return mod_conversations.agy_binary()


def _login_env(home: Path) -> dict:
    """隔离的官方 agy 运行环境：不读写用户真实 HOME/钥匙串。"""
    env = os.environ.copy()
    home_s = str(home)
    env["HOME"] = home_s
    env["XDG_CONFIG_HOME"] = str(home / ".config")
    env["XDG_DATA_HOME"] = str(home / ".local" / "share")
    env["XDG_CACHE_HOME"] = str(home / ".cache")
    env["XDG_STATE_HOME"] = str(home / ".local" / "state")
    # 无有效 DBus 时官方 agy 会退回文件存储；再显式加一道保险。
    env["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=/tmp/agykeep-no-keyring"
    env["AGY_CLI_FORCE_FILE_TOKEN_STORAGE"] = "1"
    env["NO_COLOR"] = "1"
    # 防止用户 shell 里已有的 API key/base URL 让 agy 走 API-key 模式而不是登录。
    for key in ("GEMINI_API_KEY", "GOOGLE_GENAI_API_KEY", "GOOGLE_GEMINI_BASE_URL",
                "GOOGLE_CLOUD_PROJECT", "GOOGLE_CLOUD_QUOTA_PROJECT"):
        env.pop(key, None)
    return env


def _read_login_token(home: Path) -> dict:
    path = home / _TOKEN_REL
    try:
        raw = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError) as exc:
        raise RuntimeError("官方 agy 登录成功但读不到它的凭据文件：%s" % exc)
    if not isinstance(raw, dict) or not isinstance(raw.get("token"), dict):
        raise RuntimeError("官方 agy 写下的凭据格式无法识别")
    return raw


def _cleanup_home(home: Path) -> None:
    try:
        shutil.rmtree(home, ignore_errors=True)
    except Exception:
        pass


def _last_lines(lines: list[str], limit: int = 8) -> str:
    text = "\n".join(_ANSI_RE.sub("", line).strip() for line in lines if line.strip())
    parts = text.splitlines()
    return "\n".join(parts[-limit:])[:1200]


class LoginFlow:
    """一条 Web 端登录流程：后台跑官方 `agy acp --login`，前端转交授权码。"""

    def __init__(self, restore: dict | None = None):
        self.result: dict | None = None
        self.error: str | None = None
        self.closed = False
        self.listener_ok = True
        self.auth_url = ""
        self.created = mod_util.now()
        self._lines: list[str] = []
        self._url_event = threading.Event()
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._reader: threading.Thread | None = None
        self._home: Path | None = None
        if restore:
            self.state = str(restore.get("state") or "")
            self.created = float(restore.get("created") or mod_util.now())
            self.closed = True
            self.listener_ok = False
            self.error = "旧版浏览器登录流程已失效：请关掉弹窗重新点「登录新账号」"
            return
        self.state = secrets.token_urlsafe(24)
        self._home = Path(tempfile.mkdtemp(prefix="agykeep-login-"))

    # ---- 兼容旧服务的持久化接口（新流程不跨进程恢复） ----
    def to_dict(self) -> dict:
        return {"state": self.state, "created": self.created}

    def persist(self) -> None:
        with mod_state.LOGIN_LOCK:
            mod_state.LOGIN_FLOWS[self.state] = self

    def forget(self) -> None:
        self._stop_process()
        with mod_state.LOGIN_LOCK:
            mod_state.LOGIN_FLOWS.pop(self.state, None)
        if self._home is not None:
            _cleanup_home(self._home)
            self._home = None

    # ---- 启动与进程读取 ----
    def _spawn(self) -> None:
        if self._home is None:
            self._home = Path(tempfile.mkdtemp(prefix="agykeep-login-"))
        env = _login_env(self._home)
        cmd = [_agy_binary(), "acp", "--login"]
        try:
            self._proc = subprocess.Popen(
                cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, bufsize=1,
                cwd=str(self._home), env=env, start_new_session=True)
        except OSError as exc:
            self.error = "无法启动官方 agy：%s" % exc
            self.closed = True
            return
        self._reader = threading.Thread(target=self._read_output, name="agykeep-login",
                                        daemon=True)
        self._reader.start()

    def _read_output(self) -> None:
        proc = self._proc
        assert proc is not None and proc.stdout is not None
        try:
            for raw in proc.stdout:
                line = _ANSI_RE.sub("", raw).rstrip("\r\n")
                if line:
                    self._lines.append(line)
                if not self.auth_url:
                    m = _AUTH_URL_RE.search(line)
                    if m:
                        self.auth_url = m.group(0)
                        self._url_event.set()
        except Exception as exc:  # 读进程输出失败不应让整个服务崩
            with self._lock:
                if self.error is None:
                    self.error = "读取 agy 登录输出失败：%s" % exc
        rc = proc.wait()
        if self.result is not None or self.error is not None:
            self.closed = True
            return
        if rc != 0:
            self.error = ("官方 agy 登录未完成（退出码 %s）\n%s"
                          % (rc, _last_lines(self._lines))).strip()
            self.closed = True
            return
        try:
            home = self._home
            if home is None:
                raise RuntimeError("登录临时目录已被清理")
            self.result = _read_login_token(home)
        except Exception as exc:
            self.error = str(exc)
        self.closed = True

    def start(self) -> "LoginFlow":
        """启动官方 agy，并最多等 12 秒拿到授权链接。"""
        self._spawn()
        if self.error:
            return self
        self._url_event.wait(12)
        if not self.auth_url and not self.error:
            self.error = ("官方 agy 没有返回授权链接\n%s"
                          % _last_lines(self._lines)).strip()
            self._stop_process()
        return self

    def exchange(self, code_or_url: str) -> dict:
        text = str(code_or_url or "").strip()
        if not text:
            raise RuntimeError("授权码为空")
        proc = self._proc
        if proc is None or proc.poll() is not None or proc.stdin is None:
            raise RuntimeError(self.error or "登录进程已经结束，请重新开始登录")
        # agy 接受「授权码」或「落地页完整 URL」两种输入，原样转交即可。
        proc.stdin.write(text + "\n")
        proc.stdin.flush()
        return {"submitted": True}

    def _stop_process(self) -> None:
        proc = self._proc
        if proc is None:
            return
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        for stream in (proc.stdin, proc.stdout):
            try:
                if stream is not None:
                    stream.close()
            except Exception:
                pass

    def _refresh_closed_state(self) -> None:
        proc = self._proc
        if proc is not None and proc.poll() is not None and not self.closed:
            if self._reader is not None:
                self._reader.join(timeout=1.0)
            if not self.closed and self.result is None and self.error is None:
                self.error = ("官方 agy 登录进程已退出，但没有拿到凭据\n%s"
                              % _last_lines(self._lines)).strip()
                self.closed = True

    def poll(self) -> tuple[str, dict | None]:
        self._refresh_closed_state()
        if self.result is not None:
            return "ok", self.result
        if self.error is not None:
            return "error", {"error": self.error}
        if self.closed:
            return "error", {"error": "登录进程已结束但没有拿到凭据"}
        return "pending", None


def _save_login_flows() -> None:
    """新流程的进程状态只在内存里；清掉旧版持久化文件，避免误恢复。"""
    try:
        if mod_state.LOGIN_FLOWS_PATH.exists():
            mod_state.LOGIN_FLOWS_PATH.unlink()
    except OSError:
        pass


def _prune_login_flows() -> None:
    """清理旧版持久化文件与超过登录时限的内存流程。"""
    _save_login_flows()
    cutoff = mod_util.now() - mod_state.LOGIN_TIMEOUT
    expired = []
    with mod_state.LOGIN_LOCK:
        for key, flow in list(mod_state.LOGIN_FLOWS.items()):
            if float(getattr(flow, "created", 0) or 0) < cutoff:
                expired.append(flow)
                mod_state.LOGIN_FLOWS.pop(key, None)
    for flow in expired:
        try:
            flow.forget()
        except Exception:
            pass


def _load_login_flows() -> None:
    """旧版持久化流程不再恢复；调用即可安全清空。"""
    _save_login_flows()


def login_terminal() -> dict:
    """CLI 添加账号：直接把官方 `agy acp --login` 交互跑在当前终端里。"""
    home = Path(tempfile.mkdtemp(prefix="agykeep-login-"))
    try:
        proc = subprocess.run([_agy_binary(), "acp", "--login"], cwd=str(home),
                              env=_login_env(home), check=False)
        if proc.returncode != 0:
            raise SystemExit("官方 agy 登录未完成（退出码 %s）" % proc.returncode)
        return _read_login_token(home)
    finally:
        _cleanup_home(home)
