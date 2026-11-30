"""HTTP 服务器、路由与安全校验。"""
from __future__ import annotations

import copy
import http.server
import json
import secrets
import sys
import time
import urllib.request

from . import accounts as mod_accounts
from . import calls as mod_calls
from . import cli as mod_cli
from . import conversations as mod_conversations
from . import credentials as mod_credentials
from . import import_am as mod_import_am
from . import net as mod_net
from . import notify as mod_notify
from . import oauth as mod_oauth
from . import profiles as mod_profiles
from . import quota as mod_quota
from . import quota_stats as mod_quota_stats
from . import request_log as mod_request_log
from . import settings as mod_settings
from . import state as mod_state
from . import switch as mod_switch
from . import update as mod_update
from . import usage_hours as mod_usage_hours
from . import util as mod_util
from . import web as mod_web



class LocalHTTPServer(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64



class UIHandler(http.server.BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(30)

    server_version = "agykeep/" + mod_state.VERSION
    flows = mod_state.LOGIN_FLOWS
    flows_lock = mod_state.LOGIN_LOCK

    def version_string(self) -> str:
        return "agykeep"

    def log_message(self, fmt, *args):  # 静音；_send 只记失败/变更请求
        pass

    def _guard(self, *, api: bool) -> bool:
        """本地 API 防护：Host 白名单（防 DNS rebinding）+ CSRF 头校验 + 会话令牌。"""
        if not mod_conversations.host_allowed(self.headers.get("Host") or ""):
            self._json({"error": "禁止访问：Host 不受信任"}, 403)
            return False
        if not mod_conversations.fetch_site_allowed(self.headers.get("Sec-Fetch-Site") or "", api=api):
            self._json({"error": "禁止跨站访问"}, 403)
            return False
        origin = self.headers.get("Origin") or ""
        if origin and not mod_conversations.origin_allowed(origin):
            self._json({"error": "禁止跨站访问"}, 403)
            return False
        if api:
            token = (self.headers.get(mod_state.TOKEN_HEADER) or "").strip()
            if not token:
                for header in mod_state.LEGACY_TOKEN_HEADERS:
                    token = (self.headers.get(header) or "").strip()
                    if token:
                        break
            expect = getattr(self.server, "agy_token", "") or ""
            if not token:
                self._json({"error": "未授权：缺少访问令牌（请在 UI 页面内操作）"}, 401)
                return False
            if not (expect and secrets.compare_digest(token, expect)):
                # 服务重启会换发令牌，旧页面拿的是上一进程的令牌
                self._json({"error": "未授权：令牌已失效（服务重启过），刷新页面即可"}, 401)
                return False
        return True

    def _send(self, status: int, body: bytes, ctype: str):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for key, val in mod_conversations.security_headers().items():
            self.send_header(key, val)
        self.end_headers()
        cost_ms = (time.perf_counter() - getattr(self, "_t0", time.perf_counter())) * 1000
        log_all = mod_state.env_first("AGYKEEP_HTTP_LOG", "AGY_BATON_HTTP_LOG", "AGY_SWITCH_HTTP_LOG") == "all"
        if log_all or status >= 400 or getattr(self, "command", "") == "POST" or cost_ms >= 800:
            try:
                print("agykeep http %s %s %s %.0fms" % (
                    getattr(self, "command", "-"),
                    (getattr(self, "path", "") or "").split("?", 1)[0], status, cost_ms),
                    file=sys.stderr, flush=True)
            except Exception:
                pass
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, data, status: int = 200):
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")
        try:
            mod_conversations._record_request(status, (time.perf_counter() - getattr(self, "_t0", time.perf_counter())) * 1000.0)
        except Exception:
            pass

    def _body(self) -> dict:
        raw_len = self.headers.get("Content-Length") or "0"
        try:
            length = int(raw_len)
        except (TypeError, ValueError) as exc:
            raise mod_net.BadRequest("Content-Length 不合法") from exc
        if length < 0:
            raise mod_net.BadRequest("Content-Length 不能为负数")
        if length <= 0:
            return {}
        if length > mod_state.MAX_BODY_BYTES:
            raise mod_net.BodyTooLarge("请求体 %d 字节，超过上限 %d" % (length, mod_state.MAX_BODY_BYTES))
        raw = self.rfile.read(length)
        if not raw.strip():
            return {}
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise mod_net.BadRequest("请求体不是合法 JSON") from exc
        if not isinstance(data, dict):
            raise mod_net.BadRequest("请求体必须是 JSON 对象")
        return data

    def do_HEAD(self):
        # 无响应体，仅供健康检查/探活；不暴露任何账号或额度。
        self._t0 = time.perf_counter()
        path = urllib.parse.urlsplit(self.path)
        if not self._guard(api=path.path.startswith("/api/")):
            return
        self._send(200, b"", "text/plain; charset=utf-8")

    def do_GET(self):
        self._t0 = time.perf_counter()
        path = urllib.parse.urlsplit(self.path)
        try:
            if path.path == "/healthz":
                if not self._guard(api=False):
                    return
                self._json({"ok": True, "version": mod_state.VERSION,
                            "uptime": int(mod_util.now() - mod_state.STARTED_AT)})
                return
            if not self._guard(api=path.path.startswith("/api/")):
                return
            if path.path in ("/", "/index.html"):
                html = (mod_web.STATE_HTML.replace("__AGY_VERSION__", mod_quota.agy_version())
                                    .replace("__APP_BUILD__", mod_state.VERSION)
                                    .replace("__AGY_TOKEN_VALUE__", getattr(self.server, "agy_token", "")))
                self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
            elif path.path == "/api/health":
                self._json(mod_conversations.health_payload())
            elif path.path == "/api/state":
                force = "force=1" in (path.query or "")
                with mod_util.file_lock():
                    before = copy.deepcopy(mod_accounts.get_store())
                    working = copy.deepcopy(before)
                    mod_credentials.capture_live(working)
                    if working != before:          # live 无变化时不再每次轮询都重写账号库
                        mod_accounts.save_store(working)
                    # state_payload 会遍历账号并触发额度/会话逻辑；锁外继续用共享 dict
                    # 会与并发写事务交错，改为锁内快照后再渲染。
                    snapshot = copy.deepcopy(working)
                payload = mod_conversations.state_payload(snapshot, force_quota=force)
                payload["app_version"] = mod_state.VERSION
                self._json(payload)
            elif path.path == "/api/calls":
                qs = dict(urllib.parse.parse_qsl(path.query or ""))
                try:
                    days = max(1, min(90, int(qs.get("days", "7"))))
                    limit = max(1, min(2000, int(qs.get("limit", "200"))))
                    offset = max(0, min(10 ** 7, int(qs.get("offset", "0"))))
                except ValueError:
                    days, limit, offset = 7, 200, 0
                self._json(mod_calls.calls_payload(days=days, limit=limit, offset=offset,
                                         account=(qs.get("account") or "").strip(),
                                         kind=(qs.get("kind") or "").strip()))
            elif path.path == "/api/requests":
                qs = dict(urllib.parse.parse_qsl(path.query or ""))
                try:
                    raw_days = (qs.get("days") or "7").strip().lower()
                    days = 0 if raw_days in ("all", "0", "全部") else max(1, min(3650, int(raw_days)))
                    page = max(1, int(qs.get("page", "1")))
                    size = max(1, min(500, int(qs.get("size", "50"))))
                except ValueError:
                    days, page, size = 7, 1, 50
                try:
                    status = int(qs.get("status") or 0)
                except ValueError:
                    status = 0
                with mod_util.file_lock():
                    store = copy.deepcopy(mod_accounts.get_store())
                timeline = mod_update.request_account_timeline(store)
                self._json(mod_request_log.agy_request_log(days=days, page=page, size=size,
                                           model=(qs.get("model") or "").strip(), status=status,
                                           account=(qs.get("account") or "").strip(),
                                           switch_log=timeline))
            elif path.path == "/api/usage":
                qs = dict(urllib.parse.parse_qsl(path.query or ""))
                hours = 0
                try:
                    raw_days = (qs.get("days") or "7").strip().lower()
                    days = 0 if raw_days in ("all", "0", "全部") else max(1, min(3650, int(raw_days)))
                    raw_hours = (qs.get("hours") or "").strip()
                    if raw_hours:
                        hours = max(1, min(24, int(raw_hours)))
                except ValueError:
                    days, hours = 7, 0
                with mod_util.file_lock():
                    before = copy.deepcopy(mod_accounts.get_store())
                    working = copy.deepcopy(before)
                    mod_credentials.capture_live(working)
                    if working != before:
                        mod_accounts.save_store(working)
                    store = copy.deepcopy(working)
                quotas = mod_quota.cached_quotas(store)
                if store["accounts"] and mod_quota.quota_stale_ids(store):
                    mod_quota.refresh_quota_in_background()
                self._json(mod_usage_hours.usage_payload(store, quotas, days=days, hours=hours))
            elif path.path == "/api/settings":
                with mod_util.file_lock():
                    store = copy.deepcopy(mod_accounts.get_store())
                self._json({
                    "ok": True,
                    "settings": mod_notify.load_settings(store),
                    "daemon": mod_conversations.agy_daemon_status_cached(),
                    "accounts": len(store["accounts"]),
                })
            elif path.path == "/api/account/token":
                qs = dict(urllib.parse.parse_qsl(path.query or ""))
                aid = qs.get("id") or ""
                with mod_util.file_lock():
                    store = copy.deepcopy(mod_accounts.get_store())
                acct = store["accounts"].get(aid)
                if not acct:
                    return self._json({"error": "账号不存在"}, 404)
                cred = acct.get("credential") or {}
                tok = (cred.get("token") or {}).get("access_token") or ""
                mod_conversations.audit_log("token_view", id=aid, email=mod_accounts.account_email(acct))
                self._json({
                    "ok": True, "id": aid, "email": mod_accounts.account_email(acct),
                    "access_token": tok,
                    "expires_at": mod_accounts.account_expiry(acct),
                    "expires_text": mod_util.human_left(mod_accounts.account_expiry(acct)) if mod_accounts.account_expiry(acct) else "",
                    "token_type": (cred.get("token") or {}).get("token_type") or "",
                    "scope": cred.get("scope") or "",
                    "auth_method": cred.get("auth_method") or "",
                    "has_refresh_token": bool((cred.get("token") or {}).get("refresh_token")),
                    "id_token_email": cred.get("id_token_email") or "",
                })
            elif path.path == "/api/agy/sessions":
                qs = dict(urllib.parse.parse_qsl(path.query or ""))
                try:
                    limit = max(5, min(200, int(qs.get("limit", "60"))))
                except ValueError:
                    limit = 60
                sessions = mod_credentials.agy_running_sessions(fresh=(qs.get("force") or "") == "1")
                self._json({
                    "ok": True,
                    **sessions,
                    "conversations": mod_conversations.list_conversations(limit),
                    "agy_version": mod_quota.agy_version(),
                    "can_restart": bool(sessions.get("running_count")),
                })
            elif path.path == "/api/conversations":
                qs = dict(urllib.parse.parse_qsl(path.query or ""))
                try:
                    limit = max(1, min(100, int(qs.get("limit", "20"))))
                except ValueError:
                    limit = 20
                self._json({
                    "ok": True, "db": str(mod_state.CONVERSATION_DB),
                    "exists": mod_state.CONVERSATION_DB.exists(),
                    "conversations": mod_conversations.list_conversations(limit),
                })
            elif path.path == "/api/conversation":
                qs = dict(urllib.parse.parse_qsl(path.query or ""))
                cid = (qs.get("id") or "").strip()
                if not cid:
                    return self._json({"ok": False, "error": "缺少 id"}, 400)
                before = qs.get("before")
                try:
                    before_idx = int(before) if before else None
                except ValueError:
                    before_idx = None
                try:
                    limit = max(10, min(400, int(qs.get("limit", "120"))))
                except ValueError:
                    limit = 120
                data = mod_conversations.read_conversation(cid, before=before_idx, limit=limit)
                if not data.get("ok"):
                    # 与 token / add-poll 等路由保持一致：资源不存在返回 404
                    return self._json(data, 404)
                self._json(data)
            elif path.path == "/api/profiles":
                self._json({"ok": True, "profiles": mod_profiles.profile_list()})
            elif path.path == "/api/agy/daemon":
                self._json({"ok": True, "daemon": mod_conversations.agy_daemon_status()})
            elif path.path == "/api/export":
                qs = dict(urllib.parse.parse_qsl(path.query or ""))
                # 安全默认：API 默认只导出元数据；显式 creds=1 才导出登录凭据。
                raw_creds = str(qs.get("creds", "0")).strip().lower()
                with_creds = raw_creds in ("1", "true", "yes", "on")
                with mod_util.file_lock():
                    store = copy.deepcopy(mod_accounts.get_store())
                self._json(mod_accounts.export_store_payload(store, include_creds=with_creds))
            elif path.path == "/api/update/check":
                qs = dict(urllib.parse.parse_qsl(path.query or ""))
                self._json(dict(ok=True, **mod_update.check_update(force=(qs.get("force") or "") == "1")))
            elif path.path == "/api/import/sources":
                live_email = ""
                try:
                    cred = mod_accounts.read_live_credential()
                    if cred:
                        live_email = mod_accounts.account_claims(cred).get("email") or ""
                except Exception:
                    pass
                am_rows = []
                try:
                    am_rows = [{k: v for k, v in it.items() if not k.startswith("_")}
                               for it in mod_import_am.am_accounts()]
                except Exception:
                    am_rows = []
                self._json({"live_email": live_email,
                            "live_path": str(mod_state.LIVE_TOKEN),
                            "ccswitch": [str(mod_state.CC_STORE)] if mod_state.CC_STORE.exists() else [],
                            "am": {"dir": str(mod_state.AM_STORE), "accounts": am_rows}})
            elif path.path == "/api/add/poll":
                flow_id = dict(urllib.parse.parse_qsl(path.query)).get("flow", "")
                with self.flows_lock:
                    flow = self.flows.get(flow_id)
                if not flow:
                    return self._json({"error": "登录流程不存在或已结束"}, 404)
                status, data = flow.poll()
                if status == "ok":
                    with mod_accounts.store_txn() as store:
                        aid = mod_accounts.upsert_live(store, data, touch_active=False)
                        mod_accounts.save_store(store)
                    flow.forget()
                    acct = store["accounts"][aid]
                    return self._json({"status": "ok", "email": mod_accounts.account_email(acct), "id": aid})
                if status == "error":
                    flow.forget()
                    return self._json({"status": "error", "error": data.get("error")})
                # 回调监听已不可用，或等待超过 2 分钟：提示可以粘贴回调地址手动完成
                manual = (not flow.listener_ok) or (mod_util.now() - flow.created > 120)
                return self._json({"status": "pending", "manual": manual})
            else:
                self._json({"error": "not found"}, 404)
        except SystemExit as exc:
            self._json({"error": str(exc)}, 400)
        except Exception as exc:
            mod_conversations._note_error("http_get", exc)
            mod_conversations.audit_log("http_error", method="GET", path=path.path,
                      error="%s: %s" % (type(exc).__name__, exc))
            self._json({"error": "内部错误（详情见服务日志）"}, 500)

    def do_POST(self):
        self._t0 = time.perf_counter()
        path = urllib.parse.urlsplit(self.path).path
        try:
            if not self._guard(api=True):
                return
            if (self.headers.get("Content-Length") or "0").strip() not in ("0", ""):
                ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if ctype != "application/json":
                    self._json({"error": "Content-Type 必须是 application/json"}, 415)
                    return
            if path == "/api/switch":
                payload = self._body()
                try:
                    mod_quota.prewarm_credential(mod_accounts.get_store(), str(payload.get("id") or ""))
                except Exception:
                    pass
                with mod_accounts.store_txn() as store:
                    settings = mod_notify.load_settings(store)
                    keyring = bool(payload["keyring"]) if "keyring" in payload else settings["keyring"]
                    full_sync = bool(payload["full_sync"]) if "full_sync" in payload else settings["full_sync"]
                    restart = bool(payload["restart"]) if "restart" in payload else settings["restart_after_switch"]
                    conv_hint = str(payload.get("conversation") or "").strip()
                    if not mod_state.CONV_ID_RE.match(conv_hint):
                        conv_hint = ""
                    # 续期已在锁外由 prewarm_credential 完成；锁内只做凭据写入/库事务，
                    # 避免 Google 变慢时 switch_to 里的 ensure_fresh 把全局锁占住 12s。
                    target = mod_switch.switch_to(payload.get("id", ""), store, verbose=False,
                                       do_refresh=False,
                                       keyring=keyring, full_sync=full_sync, restart=restart,
                                       conversation=conv_hint)
                    mod_accounts.save_store(store)
                mod_conversations.audit_log("switch", id=target.get("id"), email=mod_accounts.account_email(target),
                          restarted=bool(target.get("_switch_restarted")))
                mod_quota.verify_switch_async(mod_accounts.account_email(target))
                rr = target.get("_switch_restarted") or {}
                try:
                    mod_import_am.notify_if_enabled(store, "已切换账号",
                                      mod_accounts.account_email(target) + "（agy 新会话生效）",
                                      tag="switch:" + mod_accounts.account_email(target), ttl=60)
                except Exception:
                    pass
                running_now = len(mod_credentials.agy_pids())
                warn_text = target.get("_switch_warning") or ""
                if running_now and not rr:
                    warn_text = (warn_text + "；" if warn_text else "") + (
                        "还有 %d 个 agy 会话在用旧账号，点右上「重启 agy 会话」后新账号才生效" % running_now)
                resume = {}
                if bool(payload.get("resume")) and not rr:
                    conv = str(payload.get("conversation") or "").strip()
                    if conv and not mod_state.CONV_ID_RE.match(conv):
                        resume = {"ok": False, "error": "conversation 需要完整 UUID",
                                  "fallback": "agy -c"}
                    else:
                        if not conv:
                            rows = mod_conversations.list_conversations(1)
                            conv = rows[0]["id"] if rows else ""
                        if conv:
                            detail = mod_conversations.read_conversation(conv, limit=1) or {}
                            resume = mod_conversations.open_terminal(conversation=conv,
                                                   cwd=(detail.get("workspace") or ""))
                            resume["conversation"] = conv
                            resume["title"] = detail.get("title") or ""
                            resume.setdefault("fallback", "agy --conversation " + conv)
                        else:
                            resume = {"ok": False, "error": "本地没有可续接的对话",
                                      "fallback": "agy -c"}
                self._json({"ok": True, "email": mod_accounts.account_email(target), "id": target["id"],
                            "verified": bool(target.get("_switch_verified")),
                            "warning": warn_text,
                            "running": running_now, "restarted": rr, "resume": resume})
            elif path == "/api/account/update":
                body = self._body()
                aid = body.get("id") or ""
                label = body.get("label")
                disabled = body.get("disabled")
                tags = mod_quota_stats._clean_tags(body.get("tags")) if "tags" in body else None
                group = mod_quota_stats._clean_group(body.get("group")) if "group" in body else None
                sort_order = mod_quota_stats._clean_sort_order(body.get("sort_order")) if "sort_order" in body else None
                if "tags" in body and (not isinstance(body.get("tags"), list)
                                       or any(not isinstance(t, str) for t in body.get("tags", []))):
                    self._json({"error": "tags 必须是字符串数组"}, 400)
                    return
                if "group" in body and body.get("group") is not None and not isinstance(body.get("group"), str):
                    self._json({"error": "group 必须是字符串或 null"}, 400)
                    return
                if isinstance(label, str):
                    label = label.strip()[:40]
                prios = {}
                for _k in ("priority", "priority_gemini", "priority_claude"):
                    if _k not in body:
                        continue
                    _raw = body.get(_k)
                    if _raw in (None, ""):
                        prios[_k] = None
                        continue
                    _n = mod_quota_stats._clean_priority(_raw)
                    if _n is None:
                        return self._json({"error": _k + " 必须是 1–100 的整数"}, 400)
                    prios[_k] = _n
                with mod_accounts.store_txn() as store:
                    acct = store["accounts"].get(aid)
                    if not acct:
                        return self._json({"error": "账号不存在"}, 404)
                    if label is not None:
                        if label:
                            acct["custom_label"] = label
                        else:
                            acct.pop("custom_label", None)
                    if tags is not None:
                        acct["tags"] = tags
                    if group is not None:
                        if group:
                            acct["group"] = group
                        else:
                            acct.pop("group", None)
                    if sort_order is not None:
                        acct["sort_order"] = sort_order
                    if disabled is not None:
                        if bool(disabled):
                            acct["disabled"] = True
                        else:
                            acct.pop("disabled", None)
                    for _k, _v in prios.items():
                        if _v is None:
                            acct.pop(_k, None)
                        else:
                            acct[_k] = _v
                    mod_accounts.save_store(store)
                    self._json({
                        "ok": True, "id": aid,
                        "label": acct.get("custom_label") or "",
                        "tags": mod_quota_stats._clean_tags(acct.get("tags")),
                        "group": mod_quota_stats._clean_group(acct.get("group")),
                        "sort_order": mod_quota_stats._clean_sort_order(acct.get("sort_order")),
                        "disabled": bool(acct.get("disabled")),
                        "priority": mod_quota_stats.account_priority(acct),
                    })
            elif path == "/api/account/order":
                body = self._body()
                order = body.get("order")
                if (not isinstance(order, list) or not order
                        or any(not isinstance(aid, str) or not aid for aid in order)):
                    self._json({"error": "order 必须是非空账号 ID 数组"}, 400)
                    return
                with mod_accounts.store_txn() as store:
                    try:
                        mod_quota_stats.reorder_accounts(store, order)
                    except ValueError as exc:
                        self._json({"error": str(exc)}, 400)
                        return
                mod_conversations.audit_log("account_order", count=len(order))
                self._json({"ok": True, "order": order})
            elif path == "/api/profiles/start":
                body = self._body()
                needle = str(body.get("account") or body.get("id") or "").strip()
                if not needle:
                    self._json({"error": "缺少账号"}, 400)
                    return
                conv = str(body.get("conversation") or "").strip()
                args = ["--conversation", conv] if mod_state.CONV_ID_RE.match(conv) else []
                result = mod_profiles.profile_start(needle, args)
                mod_conversations.audit_log("profile_start", account=needle, pid=result.get("pid"))
                self._json(result)
            elif path == "/api/profiles/stop":
                body = self._body()
                needle = str(body.get("account") or body.get("id") or "").strip()
                if not needle:
                    self._json({"error": "缺少账号"}, 400)
                    return
                result = mod_profiles.profile_stop(needle)
                mod_conversations.audit_log("profile_stop", account=needle, stopped=result.get("stopped"))
                self._json(result)
            elif path == "/api/profiles/config/clone":
                body = self._body()
                needle = str(body.get("account") or body.get("id") or "").strip()
                force = body.get("force", False)
                if not needle or not isinstance(force, bool):
                    self._json({"error": "参数错误"}, 400)
                    return
                try:
                    result = mod_cli.profile_clone_config(needle, force=force)
                except ValueError as exc:
                    self._json({"error": str(exc)}, 409)
                    return
                mod_conversations.audit_log("profile_clone_config", account=needle)
                self._json(result)
            elif path == "/api/terminal/open":
                body = self._body()
                conv = (body.get("conversation") or "").strip()
                cwd = (body.get("cwd") or "").strip()
                if not cwd and conv:
                    # 指定会话时优先 cd 回它记录的工作区，文件工具的相对路径才是对的
                    cwd = mod_credentials.conversation_cwd(conv)
                self._json(mod_conversations.open_terminal(conversation=conv, cwd=cwd))
            elif path == "/api/agy/daemon/restart":
                self._json(mod_conversations.restart_agy_daemon())
            elif path == "/api/agy/restart":
                body = self._body()
                conv = (body.get("conversation") or "").strip()
                raw_targets = body.get("targets")
                targets = raw_targets if isinstance(raw_targets, list) else None
                rr = mod_credentials.restart_agy_sessions(conversation=conv if mod_state.CONV_ID_RE.match(conv) else "",
                                          targets=targets)
                mod_conversations.audit_log("restart_agy", conversation=conv or "", killed=rr["killed"],
                          respawned=len(rr.get("respawned") or []),
                          failed=len(rr.get("failed") or []),
                          targets=len(targets or []))
                self._json({"ok": True, "count": rr["killed"], "respawned": rr["respawned"],
                            "terminal": rr.get("terminal") or {}, "total": rr["total"],
                            "failed": rr.get("failed") or [],
                            "resolved": rr.get("resolved") or {},
                            "targeted": bool(rr.get("targeted"))})
            elif path == "/api/remove":
                payload = self._body()
                with mod_accounts.store_txn() as store:
                    aid = payload.get("id")
                    if aid not in store["accounts"]:
                        return self._json({"error": "账号不存在"}, 404)
                    account = store["accounts"].pop(aid)
                    if store.get("active") == aid:
                        store["active"] = None
                    mod_accounts.save_store(store)
                mod_conversations.audit_log("remove_account", id=aid, email=mod_accounts.account_email(account))
                self._json({"ok": True, "email": mod_accounts.account_email(account)})
            elif path == "/api/eligibility/check":
                # 锁只保护快照获取；资格检查会做网络 I/O，绝不能把全局写锁带进去
                with mod_util.file_lock():
                    store = mod_accounts.get_store()
                self._json(mod_quota.check_agy_eligibility(store))
            elif path == "/api/quota/refresh":
                qs = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                one = (qs.get("id") or [""])[0].strip()
                body = self._body()
                ids = body.get("ids") if isinstance(body, dict) else None
                with mod_util.file_lock():
                    store = mod_accounts.get_store()
                if one:
                    acct = store["accounts"].get(one)
                    if not acct:
                        return self._json({"error": "账号不存在"}, 404)
                    quotas = {one: mod_quota.quota_for(store, acct, force=True)}
                elif ids is not None:
                    if (not isinstance(ids, list) or not ids or len(ids) > 200
                            or any(not isinstance(aid, str) or not aid for aid in ids)):
                        self._json({"error": "ids 必须是 1–200 个账号 ID"}, 400)
                        return
                    ids = list(dict.fromkeys(ids))
                    missing = [aid for aid in ids if aid not in store["accounts"]]
                    if missing:
                        self._json({"error": "账号不存在: " + ", ".join(missing[:3])}, 404)
                        return
                    quotas = mod_quota.quota_all(store, force=True, account_ids=ids)
                else:
                    quotas = mod_quota.quota_all(store, force=True)
                mod_quota_stats.record_quota_history(store, quotas, min_interval=0)
                low = []
                try:
                    for aid, q in quotas.items():
                        if not isinstance(q, dict) or q.get("error"):
                            continue
                        acct = store["accounts"].get(aid) or {}
                        for b in mod_quota_stats._flat_buckets(q):
                            rem = b.get("remaining")
                            if rem is not None and float(rem) < 0.2:
                                low.append((mod_accounts.account_email(acct), b.get("label") or "", float(rem)))
                                break
                    for mail, label, rem in low[:3]:
                        mod_import_am.notify_if_enabled(store, "额度不足",
                                          "%s 的 %s 仅剩 %d%%" % (mail, label or "额度", round(rem * 100)),
                                          tag="low:" + mail)
                except Exception:
                    pass
                self._json({"ok": True, "count": len(quotas), "low": [x[0] for x in low]})
            elif path == "/api/settings":
                payload = self._body()
                updates = {}
                for key in mod_state.DEFAULT_SETTINGS:
                    if key not in payload:
                        continue
                    try:
                        updates[key] = mod_settings._coerce_setting(key, payload[key])
                    except (TypeError, ValueError):
                        self._json({"error": mod_settings.friendly_setting_error(key)}, 400)
                        return
                with mod_accounts.store_txn() as store:
                    settings = mod_notify.load_settings(store)
                    settings.update(updates)
                    store["settings"] = settings
                mod_conversations.audit_log("settings", keys=",".join(sorted(updates)))
                self._json({"ok": True, "settings": settings})
            elif path == "/api/quota/history/clear":
                removed = 0
                try:
                    if mod_state.QUOTA_HISTORY_PATH.exists():
                        removed = mod_state.QUOTA_HISTORY_PATH.stat().st_size
                        mod_state.QUOTA_HISTORY_PATH.unlink()
                except OSError:
                    pass
                with mod_state._SNAP_LOCK:
                    mod_state._LAST_SNAP.clear()
                self._json({"ok": True, "removed_bytes": removed})
            elif path == "/api/import/apply":
                body = self._body()
                if body.get("kind") == "full":
                    try:
                        payload = mod_accounts.parse_store_payload(str(body.get("json") or ""))
                        mode = str(body.get("mode") or "merge")
                        overwrite = bool(body.get("overwrite"))
                        if body.get("dry_run"):
                            with mod_util.file_lock():
                                store = mod_accounts.load_store()
                            result = mod_accounts.import_store_payload(store, payload, mode=mode, overwrite=overwrite)
                        else:
                            with mod_accounts.store_txn() as store:
                                result = mod_accounts.import_store_payload(store, payload, mode=mode, overwrite=overwrite)
                            mod_conversations.audit_log("import", kind="full", mode=mode,
                                      added=len(result["added"]), updated=len(result["updated"]))
                    except ValueError as exc:
                        self._json({"error": str(exc)}, 400)
                        return
                    self._json({"ok": True, **result})
                    return

                skipped: list[str] = []

                def _apply():
                    added = []
                    with mod_accounts.store_txn() as store:
                        if body.get("kind") == "live":
                            aid = mod_credentials.capture_live(store, silent=True)
                            if aid:
                                added.append(mod_accounts.account_email(store["accounts"][aid]))
                        elif body.get("kind") == "ccswitch":
                            # 安全：HTTP 层不接受请求指定路径，只读固定来源
                            paths = [mod_state.CC_STORE] if mod_state.CC_STORE.exists() else []
                            for p in paths:
                                try:
                                    added.extend(mod_cli.import_ccswitch_store(store, p))
                                except Exception as exc:
                                    added.append("错误: " + str(exc)[:80])
                        elif body.get("kind") == "am":
                            emails = body.get("emails") or []
                            if isinstance(emails, str):
                                emails = [emails]
                            added.extend(mod_import_am.import_am_accounts(store, emails or None,
                                                            overwrite=bool(body.get("overwrite")),
                                                            skipped=skipped))
                        elif body.get("kind") == "batch":
                            raw = (body.get("json") or "").strip()
                            try:
                                payload = json.loads(raw)
                            except json.JSONDecodeError as exc:
                                raise SystemExit(f"JSON 解析失败: {exc}")
                            items = payload if isinstance(payload, list) else [payload]
                            for item in items:
                                if not isinstance(item, dict):
                                    continue
                                cred = item.get("credential") if "credential" in item else item
                                if not isinstance(cred, dict) or not isinstance(cred.get("token"), dict):
                                    continue
                                aid = mod_accounts.upsert_live(store, cred, touch_active=False)
                                added.append(mod_accounts.account_email(store["accounts"][aid]))
                        mod_accounts.save_store(store)
                    return added

                added = _apply()
                mod_conversations.audit_log("import", kind=body.get("kind") or "", added=len(added))
                self._json({"ok": True, "added": added, "skipped": skipped})
            elif path == "/api/add/complete":
                body = self._body()
                flow_id = str(body.get("flow") or "")
                url = str(body.get("url") or "").strip()
                with self.flows_lock:
                    flow = self.flows.get(flow_id)
                if not flow:
                    return self._json({"error": "登录流程不存在或已超时，请重新点「登录新账号」再试"}, 404)
                params = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
                state = params.get("state") or ""
                if not state or state != flow.state:
                    return self._json({"error": "state 不匹配：这条回调地址不属于当前登录流程"}, 400)
                code = params.get("code") or ""
                if not code:
                    return self._json({"error": "URL 里没有 code 参数，请复制浏览器地址栏里的完整回调地址"}, 400)
                try:
                    cred = flow.exchange(code)
                except Exception as exc:
                    flow.forget()
                    return self._json({"error": "兑换失败：" + str(exc)}, 400)
                with mod_accounts.store_txn() as store:
                    aid = mod_accounts.upsert_live(store, cred, touch_active=False)
                    mod_accounts.save_store(store)
                flow.forget()
                acct = store["accounts"][aid]
                return self._json({"ok": True, "email": mod_accounts.account_email(acct), "id": aid})
            elif path == "/api/add/start":
                with self.flows_lock:
                    mod_oauth._prune_login_flows()
                flow = mod_oauth.LoginFlow().start()  # start() 内部持久化
                with self.flows_lock:
                    self.flows[flow.state] = flow
                    for key in list(self.flows)[:-5]:
                        old = self.flows.pop(key)
                        try:
                            if old.sock is not None:
                                old.sock.close()
                        except OSError:
                            pass
                    mod_oauth._save_login_flows()
                self._json({"flow_id": flow.state, "auth_url": flow.auth_url,
                            "expires_in": mod_state.LOGIN_TIMEOUT})
            else:
                self._json({"error": "not found"}, 404)
        except SystemExit as exc:
            self._json({"error": str(exc)}, 400)
        except mod_oauth.ReauthNeeded as exc:
            self._json({"error": str(exc)}, 400)
        except mod_net.BodyTooLarge as exc:
            self._json({"error": str(exc)}, 413)
        except mod_net.BadRequest as exc:
            self._json({"error": str(exc)}, 400)
        except Exception as exc:
            mod_conversations._note_error("http_post", exc)
            mod_conversations.audit_log("http_error", method="POST", path=path,
                      error="%s: %s" % (type(exc).__name__, exc))
            self._json({"error": "内部错误（详情见服务日志）"}, 500)
