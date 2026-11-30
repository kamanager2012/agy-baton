"""MCP stdio 控制面。"""
from __future__ import annotations

import contextlib
import json
import shutil
import sys

from . import accounts as mod_accounts
from . import conversations as mod_conversations
from . import credentials as mod_credentials
from . import quota as mod_quota
from . import quota_stats as mod_quota_stats
from . import state as mod_state
from . import switch as mod_switch
from . import usage_hours as mod_usage_hours
from . import util as mod_util



def _mcp_pct(v) -> str:
    return "—" if v is None else ("%.0f%%" % (v * 100))



def _mcp_account_id(acct: dict) -> str:
    return acct.get("id") or ""



def _mcp_quotas_by_id(store: dict, quotas: dict) -> dict:
    out = {}
    for aid, quota in (quotas or {}).items():
        out[aid] = quota
    return out



def _mcp_family(quota: dict, ids: tuple):
    bmap = {}
    for b in mod_quota_stats._flat_buckets(quota or {}):
        if b.get("remaining") is not None:
            bmap[b.get("id")] = float(b["remaining"])
    return mod_quota_stats._family_score(bmap, ids)



def _mcp_live_email(live_email=None) -> str:
    if live_email is not None:
        return live_email
    cred = mod_accounts.read_live_credential() or {}
    return mod_accounts.account_claims(cred).get("email") or ""



def _mcp_tool_defs() -> list:
    return [
        {"name": "agy_status",
         "description": "agy 当前状态：实时登录账号、账号总数、是否有 agy 在跑、推荐账号。",
         "inputSchema": {"type": "object", "properties": {}}},
        {"name": "agy_accounts",
         "description": "列出账号库里的全部账号，以及 Gemini / Claude 两个族当前余量、优先级、是否当前登录。",
         "inputSchema": {"type": "object", "properties": {
             "limit": {"type": "integer", "description": "最多返回几条，默认 30"}}}},
        {"name": "agy_recommend",
         "description": "按「5H 与周额度取小 + 优先级」推荐账号，分 Gemini / Claude / 综合。",
         "inputSchema": {"type": "object", "properties": {
             "refresh": {"type": "boolean", "description": "先强制刷新额度（会联网，几秒）"}}}},
        {"name": "agy_quota",
         "description": "查单个账号的窗口额度与模型级额度。",
         "inputSchema": {"type": "object", "properties": {
             "account": {"type": "string", "description": "邮箱 / id 前缀 / 序号都可"},
             "models": {"type": "integer", "description": "最多列几个模型，默认 12"}},
             "required": ["account"]}},
        {"name": "agy_switch",
         "description": "切换 agy 当前登录账号。默认只返回预览；confirm=true 才真正写入。",
         "inputSchema": {"type": "object", "properties": {
             "account": {"type": "string", "description": "邮箱 / id 前缀 / 序号"},
             "confirm": {"type": "boolean", "description": "true 才执行切换"},
             "restart": {"type": "boolean", "description": "同时重启正在跑的 agy（会中断当前回合）"},
             "conversation": {"type": "string", "description": "要续接的会话 ID"}},
             "required": ["account"]}},
        {"name": "agy_usage",
         "description": "本机 agy 会话的 token / 成本统计（按 API 价估算）。",
         "inputSchema": {"type": "object", "properties": {
             "days": {"type": "integer", "description": "统计最近几天，0=全部，默认 7"}}}},
    ]



def _mcp_call(name: str, args: dict, *, store=None, quotas=None, live_email=None) -> tuple[str, bool]:
    """执行一个 MCP 工具调用。返回 (文本, 是否出错)。不往外发任何模型请求。"""
    args = args or {}
    store = store if store is not None else mod_accounts.get_store()
    if quotas is None:
        quotas = mod_quota.cached_quotas(store)

    if name == "agy_status":
        accts = list(store.get("accounts", {}).values())
        live = _mcp_live_email(live_email)
        running = len(mod_switch.agy_running())
        rec = mod_quota_stats.recommend_account(store, quotas).get("overall") or {}
        lines = [
            "实时登录：%s" % (live or "（未登录）"),
            "账号总数：%d（可用 %d）" % (len(accts), sum(
                1 for a in accts if not (a.get("disabled") or a.get("agy_eligible") is False
                                         or a.get("requires_reauth")))),
            "agy 进程：%s" % ("运行中 %d 个" % running if running else "没在跑"),
            "推荐账号：%s" % (rec.get("email") or "（暂无）"),
            "额度缓存：%s" % ("已就绪" if quotas else "还没拉取"),
        ]
        return "\n".join(lines), False

    if name == "agy_accounts":
        limit = max(1, min(200, int(args.get("limit") or 30)))
        live = _mcp_live_email(live_email)
        rows = []
        for a in store.get("accounts", {}).values():
            quota = quotas.get(a.get("id")) or {}
            g = _mcp_family(quota, mod_state.SCORE_BUCKETS_GEMINI)
            c = _mcp_family(quota, mod_state.SCORE_BUCKETS_CLAUDE)
            flags = []
            if a.get("disabled"):
                flags.append("停用")
            if a.get("agy_eligible") is False:
                flags.append("agy不可用")
            if a.get("requires_reauth"):
                flags.append("需重登")
            email = mod_accounts.account_email(a)
            if live and email.lower() == live.lower():
                flags.append("当前")
            rows.append("%-34s Gemini %-5s Claude %-5s 优先级 %-3s %s" % (
                email, _mcp_pct(g), _mcp_pct(c), mod_quota_stats.account_priority(a), " ".join(flags)))
        rows.sort(key=lambda r: ("当前" not in r, r))
        head = "共 %d 个账号" % len(store.get("accounts", {}))
        return head + "\n" + "\n".join(rows[:limit]), False

    if name == "agy_recommend":
        if args.get("refresh"):
            quotas = mod_quota.quota_all(store, force=True)
        rec = mod_quota_stats.recommend_account(store, quotas)
        if not rec.get("overall"):
            return "没有可用账号（要么都不可用，要么额度还没拉取）", True
        def fmt(k, label):
            r = rec.get(k) or {}
            if not r:
                return "%s：无" % label
            return "%s：%s（%s，优先级 %s）" % (
                label, r.get("email"), _mcp_pct((r.get("score") or 0) / 100.0), r.get("priority"))
        return "\n".join([
            fmt("overall", "综合"),
            fmt("gemini", "Gemini"),
            fmt("claude", "Claude"),
            "候选 %d 个" % rec.get("candidates", 0),
        ]), False

    if name == "agy_quota":
        needle = str(args.get("account") or "").strip()
        if not needle:
            return "缺少 account 参数", True
        target = mod_credentials.resolve_account(store, needle)
        quota = quotas.get(target.get("id")) or {}
        limit = max(0, min(200, int(args.get("models") or 12)))
        lines = ["%s（%s）" % (mod_accounts.account_email(target), quota.get("plan") or target.get("plan") or "")]
        buckets = mod_quota_stats._flat_buckets(quota)
        if not buckets:
            lines.append("  还没有额度数据")
        for b in buckets:
            tail = ""
            if b.get("disabled"):
                tail = "（当前窗口停用）"
            elif b.get("reset_in"):
                tail = " · " + str(b["reset_in"]) + "后重置"
            lines.append("  - %s：%s%s" % (b.get("label") or b.get("id"), _mcp_pct(b.get("remaining")), tail))
        models = quota.get("models") or []
        if models and limit:
            lines.append("模型级（前 %d 个，共 %d）：" % (min(limit, len(models)), len(models)))
            for m in models[:limit]:
                lines.append("  - %s：%s" % (m.get("label") or m.get("id"), _mcp_pct(m.get("remaining"))))
        return "\n".join(lines), False

    if name == "agy_switch":
        needle = str(args.get("account") or "").strip()
        if not needle:
            return "缺少 account 参数", True
        target = mod_credentials.resolve_account(store, needle)
        live = _mcp_live_email(live_email)
        email = mod_accounts.account_email(target)
        restart = bool(args.get("restart"))
        conv = str(args.get("conversation") or "").strip()
        cmd = ("agy --conversation " + conv) if conv else "agy -c"
        if not args.get("confirm"):
            warn = []
            if target.get("agy_eligible") is False:
                warn.append("该账号被标记为 agy 不可用（" + str(
                    target.get("agy_ineligible_code") or target.get("agy_ineligible_reason") or "") + "）")
            if target.get("requires_reauth"):
                warn.append("该账号需要重新登录")
            if restart:
                warn.append("restart=true 会结束正在跑的 agy，当前回合会中断")
            return "\n".join(filter(None, [
                "预览：%s → %s" % (live or "（未登录）", email),
                "切换后启动：%s" % cmd,
                "运行中的 agy：%s" % ("不会被打断" if not restart else "会被重启"),
            ] + warn + ["传 confirm=true 才会真正执行。"])) , False
        key = (needle, email, restart, conv)
        if mod_state._MCP_SWITCH_LAST["key"] == key and mod_util.now() - mod_state._MCP_SWITCH_LAST["ts"] < 5:
            return mod_state._MCP_SWITCH_LAST["text"] + "\n（5 秒内相同请求，复用上次结果）", False
        with mod_util.file_lock():
            st2 = mod_accounts.get_store() if store is None else store
            mod_switch.switch_to(needle, st2, sync=not args.get("no_sync"), do_refresh=False,
                      verbose=False, restart=restart, conversation=conv)
            mod_accounts.save_store(st2)
        running = mod_switch.agy_running()
        tail = ("\n已有 %d 个 agy 在跑，它们要重启才会用上新账号。" % len(running)) if running else ""
        text = "已切换到 %s。%s\n启动命令：%s" % (email, tail, cmd)
        mod_state._MCP_SWITCH_LAST.update(key=key, ts=mod_util.now(), text=text)
        mod_conversations.audit_log("mcp_switch", email=email, restart=restart, conversation=conv)
        return text, False

    if name == "agy_usage":
        days = int(args.get("days") if args.get("days") is not None else 7)
        data = mod_usage_hours.agy_token_usage(days)
        t = data.get("totals") or {}
        return "\n".join([
            "范围：%s" % ("全部" if data.get("all") else "近 %d 天" % data.get("days")),
            "Token：%s（输入 %s / 输出 %s / 缓存 %s / 思考 %s）" % (
                f"{data.get('total_tokens', 0):,}", f"{t.get('in', 0):,}", f"{t.get('out', 0):,}",
                f"{t.get('cached', 0):,}", f"{t.get('thoughts', 0):,}"),
            "估价：$%.2f（缓存省下 $%.2f）" % (t.get("cost", 0.0), t.get("saved", 0.0)),
        ]), False

    return "未知工具：%s" % name, True



def cmd_mcp(args) -> int:
    """MCP stdio 服务：只做账号调度，不转发任何模型请求。"""
    if args.print_config:
        cmd = shutil.which("agykeep") or shutil.which("agy-baton") or shutil.which("agy-switch")
        if cmd:
            command, cmd_args = cmd, ["mcp"]
        else:
            command, cmd_args = sys.executable, ["-m", "agykeep", "mcp"]
        print(json.dumps({"mcpServers": {"agykeep": {
            "command": command, "args": cmd_args}}}, ensure_ascii=False, indent=2))
        return 0
    if args.self_test:
        text, err = _mcp_call("agy_status", {})
        print(("❌ " if err else "") + text)
        return 1 if err else 0
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        mid = msg.get("id")
        method = msg.get("method") or ""
        params = msg.get("params") or {}
        if method == "initialize":
            out = {"protocolVersion": mod_state.MCP_PROTOCOL_VERSION, "capabilities": {"tools": {}},
                   "serverInfo": {"name": "agykeep", "version": mod_state.VERSION}}
        elif method.startswith("notifications/"):
            continue
        elif method == "tools/list":
            out = {"tools": _mcp_tool_defs()}
        elif method == "tools/call":
            name = params.get("name") or ""
            try:
                with contextlib.redirect_stdout(sys.stderr):
                    text, is_err = _mcp_call(name, params.get("arguments") or {})
            except SystemExit as exc:
                text, is_err = str(exc), True
            except Exception as exc:                       # noqa: BLE001
                text, is_err = "执行失败：%s" % exc, True
            out = {"content": [{"type": "text", "text": text}], "isError": bool(is_err)}
        elif method == "ping":
            out = {}
        elif method in ("resources/list", "prompts/list"):
            out = {method.split("/")[0]: []}
        else:
            if mid is None:
                continue
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid,
                                         "error": {"code": -32601, "message": "未知方法 " + method}}) + "\n")
            sys.stdout.flush()
            continue
        if mid is None:
            continue
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": out},
                                    ensure_ascii=False) + "\n")
        sys.stdout.flush()
    return 0
