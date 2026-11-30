"""OAuth 登录流程。"""
from __future__ import annotations

import base64
import hashlib
import html
import json
import secrets
import socket
import threading
import urllib.request

from . import core as mod_core
from . import net as mod_net
from . import state as mod_state
from . import util as mod_util



# ---------------------------------------------------------------- OAuth

class ReauthNeeded(Exception):
    pass



def build_auth_url(redirect_uri: str, state: str, challenge: str) -> str:
    params = {
        "client_id": mod_state.CLIENT_ID,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(mod_state.SCOPES),
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "access_type": "offline",
        "prompt": "select_account consent",
    }
    return mod_state.AUTH_ENDPOINT + "?" + urllib.parse.urlencode(params)



def exchange_code(code: str, redirect_uri: str, verifier: str) -> dict:
    status, body = mod_net.http_json(
        mod_state.TOKEN_ENDPOINT, form={
            "client_id": mod_state.CLIENT_ID,
            "client_secret": mod_state.CLIENT_SECRET,
            "code": code,
            "code_verifier": verifier,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        })
    if status != 200 or not body.get("access_token"):
        raise RuntimeError(f"换取令牌失败: {mod_net.error_message(body)}")
    if not body.get("refresh_token"):
        raise RuntimeError("Google 没有返回 refresh_token，请重试并在授权页勾选全部权限")
    expires_in = int(body.get("expires_in") or 3600)
    cred = {
        "token": {
            "access_token": body["access_token"],
            "token_type": body.get("token_type") or "Bearer",
            "refresh_token": body["refresh_token"],
            "expiry": mod_util.rfc3339(mod_util.now() + expires_in),
            "expires_in": expires_in,
        },
        "auth_method": "consumer",
    }
    claims = mod_util.decode_jwt(body.get("id_token") or "")
    email = claims.get("email")
    if email:
        cred["id_token_email"] = email
    return cred



def _save_login_flows() -> None:
    try:
        payload = {"flows": {k: f.to_dict() for k, f in mod_state.LOGIN_FLOWS.items()}}
        mod_util.atomic_write(mod_state.LOGIN_FLOWS_PATH, mod_util.json_dumps(payload), 0o600)
    except (OSError, TypeError, ValueError):
        pass



def _prune_login_flows() -> None:
    cutoff = mod_util.now() - mod_state.LOGIN_TIMEOUT
    stale = [k for k, f in mod_state.LOGIN_FLOWS.items() if f.created < cutoff and f.result is None]
    for k in stale:
        mod_state.LOGIN_FLOWS.pop(k, None)
    if stale:
        _save_login_flows()



def _load_login_flows() -> None:
    """服务重启后恢复进行中的登录流程。

    - 原端口空闲：重新监听，浏览器回调仍能自动完成；
    - 原端口被占/不可用：保留 verifier，用户可粘贴回调地址手动完成。
    """
    try:
        data = json.loads(mod_state.LOGIN_FLOWS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    restored = 0
    for rec in (data.get("flows") or {}).values():
        try:
            if mod_util.now() - float(rec.get("created") or 0) > mod_state.LOGIN_TIMEOUT:
                continue
            flow = LoginFlow(restore=rec)
            if flow.state and flow.verifier:
                mod_state.LOGIN_FLOWS[flow.state] = flow
                restored += 1
        except Exception:
            continue
    if restored:
        print(mod_core.dim(f"  恢复 {restored} 个未完成的浏览器登录流程"))



class LoginFlow:
    """本机随机端口接 OAuth 回调，完成一次浏览器登录。"""

    def __init__(self, restore: dict | None = None):
        self.result: dict | None = None
        self.error: str | None = None
        self.closed = False
        self.listener_ok = False
        self.sock: socket.socket | None = None
        self.thread: threading.Thread | None = None
        if restore:
            self.state = str(restore.get("state") or "")
            self.verifier = str(restore.get("verifier") or "")
            self.created = float(restore.get("created") or mod_util.now())
            port = int(restore.get("port") or 0)
            self.port = port
            self.redirect_uri = str(restore.get("redirect_uri") or
                                    f"http://127.0.0.1:{port}{mod_state.CALLBACK_PATH}")
            if port:
                try:
                    self._bind(port)
                except OSError:
                    self.sock = None
                else:
                    self.listener_ok = True
                    self.thread = threading.Thread(target=self._serve, daemon=True)
                    self.thread.start()
            return

        self.state = secrets.token_urlsafe(24)
        self.verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")
        self.challenge = base64.urlsafe_b64encode(
            hashlib.sha256(self.verifier.encode()).digest()).decode().rstrip("=")
        self.created = mod_util.now()
        self._bind(0)
        self.listener_ok = True
        self.redirect_uri = f"http://127.0.0.1:{self.port}{mod_state.CALLBACK_PATH}"
        self.thread = threading.Thread(target=self._serve, daemon=True)

    def _bind(self, port: int) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", port))
        sock.listen(4)
        sock.settimeout(1.0)
        self.sock = sock
        self.port = sock.getsockname()[1]

    def to_dict(self) -> dict:
        return {"state": self.state, "verifier": self.verifier,
                "redirect_uri": self.redirect_uri, "port": self.port,
                "created": self.created}

    def persist(self) -> None:
        with mod_state.LOGIN_LOCK:
            mod_state.LOGIN_FLOWS[self.state] = self
            _save_login_flows()

    def forget(self) -> None:
        with mod_state.LOGIN_LOCK:
            mod_state.LOGIN_FLOWS.pop(self.state, None)
            _save_login_flows()

    @property
    def auth_url(self) -> str:
        return build_auth_url(self.redirect_uri, self.state, self.challenge if hasattr(self, "challenge")
                              else base64.urlsafe_b64encode(
                                  hashlib.sha256(self.verifier.encode()).digest()).decode().rstrip("="))

    def start(self) -> "LoginFlow":
        if self.thread is not None and not self.thread.is_alive():
            self.thread.start()
        self.persist()
        return self

    def exchange(self, code: str) -> dict:
        """用 PKCE verifier 兑换 code；手动粘贴回调地址与自动回调共用。"""
        self.result = exchange_code(code, self.redirect_uri, self.verifier)
        return self.result

    def _serve(self):
        deadline = self.created + mod_state.LOGIN_TIMEOUT
        while mod_util.now() < deadline and self.result is None and self.error is None:
            try:
                conn, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                self._handle(conn)
            except Exception as exc:  # 单个请求出错不影响继续等
                self.error = str(exc)
            finally:
                try:
                    conn.close()
                except OSError:
                    pass
        self.closed = True
        try:
            if self.sock is not None:
                self.sock.close()
        except OSError:
            pass

    def _handle(self, conn: socket.socket):
        conn.settimeout(10)
        raw = b""
        while b"\r\n\r\n" not in raw and len(raw) < 16384:
            chunk = conn.recv(4096)
            if not chunk:
                break
            raw += chunk
        head = raw.split(b"\r\n", 1)[0].decode("latin-1", "replace")
        parts = head.split(" ")
        if len(parts) < 2 or not parts[1].startswith(mod_state.CALLBACK_PATH):
            self._respond(conn, 404, "Not Found", "404")
            return
        query = urllib.parse.urlsplit(parts[1]).query
        params = dict(urllib.parse.parse_qsl(query))
        if params.get("state") != self.state:
            self._respond(conn, 400, "Bad Request", "state 不匹配，请重新添加账号")
            return
        if params.get("error"):
            self.error = params.get("error_description") or params.get("error")
            self._respond(conn, 200, "登录已取消", self.error)
            return
        code = params.get("code")
        if not code:
            self._respond(conn, 400, "Bad Request", "回调里没有 code")
            return
        try:
            self.exchange(code)
            self._respond(conn, 200, "登录成功", "可以关闭这个页面，回到 agy-switch 了。")
        except Exception as exc:
            self.error = str(exc)
            self._respond(conn, 500, "登录失败", str(exc))

    @staticmethod
    def _respond(conn: socket.socket, status: int, title: str, detail: str):
        safe_title = html.escape(str(title or ""), quote=True)
        safe_detail = html.escape(str(detail or ""), quote=True)
        body = (
            "<!doctype html><meta charset='utf-8'><title>" + safe_title + "</title>"
            "<body style='background:#0b0e14;color:#e6e6e6;font-family:system-ui;"
            "display:flex;align-items:center;justify-content:center;height:100vh'>"
            "<div style='text-align:center'><h2>" + safe_title + "</h2><p style='color:#9aa4b2'>"
            + safe_detail + "</p></div></body>"
        ).encode("utf-8")
        reason = {200: "OK", 400: "Bad Request", 404: "Not Found", 500: "Internal Server Error"}.get(status, "OK")
        conn.sendall(
            f"HTTP/1.1 {status} {reason}\r\nContent-Type: text/html; charset=utf-8\r\n"
            "Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; "
            "base-uri 'none'; frame-ancestors 'none'\r\n"
            "X-Content-Type-Options: nosniff\r\nReferrer-Policy: no-referrer\r\n"
            f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode() + body)

    def poll(self) -> tuple[str, dict | None]:
        if self.result is not None:
            return "ok", self.result
        if self.error is not None:
            return "error", {"error": self.error}
        if self.closed:
            return "error", {"error": "登录超时或已中断"}
        return "pending", None
