"""CLI 渲染。"""
from __future__ import annotations

from datetime import datetime

from . import accounts as mod_accounts
from . import core as mod_core
from . import quota as mod_quota
from . import switch as mod_switch
from . import util as mod_util



def human_countdown(reset) -> str:
    """紧凑倒计时：4h42m / 6d13h / 23m / 即将重置（对齐 AM 的 formatTimeRemaining）。"""
    if not reset:
        return ""
    try:
        txt = str(reset).strip()
        if txt.endswith("Z"):
            txt = txt[:-1] + "+00:00"
        dt = datetime.fromisoformat(txt)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.now().astimezone().tzinfo)
        left = (dt - datetime.now().astimezone()).total_seconds()
    except (ValueError, TypeError):
        return ""
    if left <= 0:
        return "即将重置"
    days = int(left // 86400)
    hours = int(left % 86400 // 3600)
    mins = int(left % 3600 // 60)
    if days:
        return f"{days}d{hours}h"
    if hours:
        return f"{hours}h{mins}m"
    return f"{max(1, mins)}m"



def _short_group_note(description: str) -> str:
    """把 Argon 这类分组说明压成一句中文。"""
    text = str(description or "")
    low = text.lower()
    if "argon" in low and ("separate" in low or "ultra" in low):
        return "Argon 额度独立计费：Pro 计划单独计算，Ultra 才并入 Gemini 大桶"
    return text.strip()[:72]



def _short_disabled_reason(reason: str) -> str:
    """把「周额度用尽导致 5h 停用」翻成一句中文，其它情况回退原文。"""
    low = str(reason or "").lower()
    if "weekly limit" in low and "does not currently apply" in low:
        return "周额度已用尽，5 小时额度暂不适用"
    return str(reason or "").strip()[:64]



def _fmt_reset_short(reset) -> str:
    """重置时间显示成 MM-DD HH:MM（tokdash 风格）。"""
    if not reset:
        return ""
    try:
        txt = str(reset).strip()
        if txt.endswith("Z"):
            txt = txt[:-1] + "+00:00"
        dt = datetime.fromisoformat(txt)
        if dt.tzinfo is not None:
            dt = dt.astimezone()
        return dt.strftime("%m-%d %H:%M")
    except (ValueError, TypeError):
        return str(reset)[:16]



def quota_bar_tokdash(used_pct, width: int = 16) -> str:
    """`[█████░░░░░░░░░░░]  34.0%` —— 已用占比填充（移植自 tokdash 摘要输出）。"""
    if used_pct is None:
        return mod_core.dim("[" + "?" * width + "]") + mod_core.dim("   n/a")
    filled = int(round(max(0.0, min(100.0, used_pct)) / 100 * width))
    color = mod_core.green if used_pct <= 50 else (mod_core.yellow if used_pct <= 80 else mod_core.red)
    return color("█" * filled + "░" * (width - filled)) + f" {used_pct:5.1f}%"



def bucket_bar(frac: float) -> str:
    if frac is None:
        return mod_core.dim("n/a")
    width = 10
    filled = int(round(frac * width))
    color = mod_core.green if frac >= 0.5 else (mod_core.yellow if frac >= 0.2 else mod_core.red)
    return color("█" * filled + "░" * (width - filled)) + f" {frac * 100:5.1f}%"



def render_state(store: dict, quotas: dict[str, dict] | None = None) -> None:
    live = mod_accounts.read_live_credential()
    live_claims = mod_accounts.account_claims(live) if live else {}
    live_email = live_claims.get("email") or ""
    active_id = store.get("active")
    accounts = list(store["accounts"].values())
    quotas = quotas or {}

    print()
    print(mod_core.bold(mod_core.cli_tr("  Antigravity 账号")) + mod_core.dim(mod_core.cli_tr(f"   agy {mod_quota.agy_version()}  存储: 文件凭据")))
    if live:
        exp = mod_util.parse_ts(((live.get("token") or {}).get("expiry")))
        print(mod_core.cli_tr("  当前 agy 登录: ") + mod_core.green(live_email or "?") + mod_core.dim(mod_core.cli_tr(f"   token {mod_util.human_left(exp)}后过期")))
        active_acct = store["accounts"].get(store.get("active")) if store.get("active") else None
        if active_acct and live_email and mod_accounts.account_email(active_acct).lower() != live_email.lower():
            print("  " + mod_core.red(mod_core.cli_tr(f"注意: agy 文件被改成 {live_email}，不是上次切换的 {mod_accounts.account_email(active_acct)}"))
                  + mod_core.dim(mod_core.cli_tr("\n        可能是仍在跑的旧 agy 会话写回了自己的凭据；"
                        "用 `agy-switch use <账号> --restart` 覆盖回来")))
    else:
        print(mod_core.cli_tr("  当前 agy 登录: ") + mod_core.yellow(mod_core.cli_tr("未登录 / 读不到凭据")))
    running = mod_switch.agy_running()
    if running:
        print("  " + mod_core.yellow(mod_core.cli_tr(f"注意: 有 {len(running)} 个 agy 进程在跑，切号只影响之后新开的会话")))
    print()

    if not accounts:
        print(mod_core.dim(mod_core.cli_tr("  账号库是空的。运行 `agy-switch import` 收录当前登录，或 `agy-switch add` 添加新账号。")))
        print()
        return

    header = mod_core.cli_tr(f"  {'':2} {'账号':32} {'套餐':16} {'凭据':14} {'额度'}")
    print(mod_core.dim(header))
    print(mod_core.dim("  " + "─" * 96))
    for idx, acct in enumerate(accounts, 1):
        email = mod_accounts.account_label(acct)
        is_live = bool(live_email) and email.lower() == live_email.lower()
        mark = mod_core.green("●") if is_live else (mod_core.dim("○") if acct.get("id") == active_id else " ")
        exp = mod_accounts.account_expiry(acct)
        expires = mod_util.human_left(exp) if exp else "?"
        q = quotas.get(acct["id"]) or {}
        plan = (q.get("plan") or "").replace("Google AI ", "") or "-"
        agy_bad = acct.get("agy_eligible") is False
        if acct.get("ineligible_reason"):
            status = mod_core.red(mod_core.cli_tr("不可用"))
        elif agy_bad:
            status = mod_core.red(mod_core.cli_tr("agy不可用"))
        elif acct.get("requires_reauth"):
            status = mod_core.red(mod_core.cli_tr("需重新登录"))
        elif is_live:
            status = mod_core.green(mod_core.cli_tr("使用中"))
        elif exp and exp < mod_util.now():
            status = mod_core.yellow(mod_core.cli_tr("已过期"))
        else:
            status = mod_core.dim(mod_core.cli_tr("缓存"))
        print(f"  {mark} {idx:<2} {email[:32]:32} {plan[:16]:16} {status:14} " +
              mod_core.dim(f"token {expires}"))
        groups = q.get("groups") or []
        if acct.get("ineligible_reason"):
            print("        " + mod_core.red(mod_core.cli_tr("不可用: ") + str(acct["ineligible_reason"])[:110]))
        elif agy_bad:
            print("        " + mod_core.red(mod_core.cli_tr("agy 资格: ") + str(acct.get("agy_ineligible_code") or "") + " " +
                                   str(acct.get("agy_ineligible_reason") or "")[:100]))
        elif q.get("error"):
            print("        " + mod_core.red(mod_core.cli_tr("额度: ") + str(q["error"])[:100]))
        for group in groups:
            for bucket in group["buckets"]:
                if bucket["remaining"] is None:
                    continue
                bar = bucket_bar(bucket["remaining"])
                reset = mod_util.human_reset(bucket.get("reset"))
                print(f"        {bucket['label']:16} {bar}   {mod_core.dim(reset)}")
        print()
    print(mod_core.dim(mod_core.cli_tr("  切换: agy-switch use <序号|邮箱>      界面: agy-switch serve --open")))
    print()
