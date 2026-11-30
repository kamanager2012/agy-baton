"""HTTP 小工具。"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

from . import state as mod_state



# ---------------------------------------------------------------- HTTP

class BodyTooLarge(Exception):
    """请求体超过上限；由 HTTP 层转成 413，而不是静默丢掉。"""


class BadRequest(Exception):
    """请求体/参数不合法；由 HTTP 层转成 400，而不是静默吞成空对象。"""


_ALLOWED_HOSTS = {
    "oauth2.googleapis.com",
    "daily-cloudcode-pa.googleapis.com",
    "www.googleapis.com",
}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """token/额度 API 不需要重定向；拒绝 3xx，避免凭据被带到别的主机。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _host_allowed(url: str) -> bool:
    try:
        parsed = urllib.parse.urlsplit(str(url or ""))
    except ValueError:
        return False
    return parsed.scheme == "https" and (parsed.hostname or "").lower() in _ALLOWED_HOSTS



def http_json(url: str, payload: dict | None = None, token: str | None = None,
              ua: str | None = None, timeout: int = mod_state.HTTP_TIMEOUT,
              form: dict | None = None, method: str = "POST") -> tuple[int, dict]:
    method = str(method or "POST").upper()
    headers = {"Accept": "application/json"}
    data = None
    if method != "GET":
        if form is not None:
            data = urllib.parse.urlencode(form).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            data = json.dumps(payload if payload is not None else {}).encode()
            headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    if ua:
        headers["User-Agent"] = ua
    if not _host_allowed(url):
        return 0, {"_error": "拒绝访问非白名单域名: " + str(url)[:200]}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with _OPENER.open(req, timeout=timeout) as resp:
            if not _host_allowed(resp.geturl()):
                return 0, {"_error": "重定向到非白名单域名，已中止"}
            raw = resp.read(mod_state.MAX_BODY_BYTES + 1)
            if len(raw) > mod_state.MAX_BODY_BYTES:
                return 0, {"_error": "响应体超过上限"}
            try:
                return resp.status, json.loads(raw or b"{}")
            except json.JSONDecodeError:
                return resp.status, {"_raw": raw[:2000].decode("utf-8", "replace")}
    except urllib.error.HTTPError as exc:
        try:
            raw = exc.read(mod_state.MAX_BODY_BYTES + 1)
            try:
                body = json.loads(raw or b"{}")
            except json.JSONDecodeError:
                body = {"_raw": raw[:2000].decode("utf-8", "replace")}
            return exc.code, body
        finally:
            exc.close()
    except Exception as exc:  # 网络层
        return 0, {"_error": str(exc)}



def error_message(body: dict) -> str:
    err = body.get("error")
    if isinstance(err, dict):
        return err.get("message") or err.get("status") or json.dumps(err, ensure_ascii=False)[:300]
    if isinstance(err, str):
        return body.get("error_description") or err
    return body.get("_error") or json.dumps(body, ensure_ascii=False)[:300]
