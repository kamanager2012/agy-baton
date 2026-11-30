"""额度耗尽自动切换 watch。"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time

from . import accounts as mod_accounts
from . import calls as mod_calls
from . import conversations as mod_conversations
from . import core as mod_core
from . import credentials as mod_credentials
from . import import_am as mod_import_am
from . import notify as mod_notify
from . import quota as mod_quota
from . import quota_stats as mod_quota_stats
from . import state as mod_state
from . import switch as mod_switch
from . import usage_hours as mod_usage_hours
from . import util as mod_util



def watch_log_tail(paths, offsets: dict) -> list:
    """读日志新增内容，返回额度耗尽的命中行。offsets 由调用方维护（首次从末尾开始，不翻旧账）。"""
    hits: list = []
    for path in paths:
        key = str(path)
        try:
            with path.open("r", encoding="utf-8", errors="replace") as fh:
                fh.seek(0, os.SEEK_END)
                size = fh.tell()
                off = int(offsets.get(key, 0))
                if size < off:
                    off = 0
                fh.seek(off)
                chunk = fh.read()
                offsets[key] = fh.tell()
        except OSError:
            continue
        for line in chunk.splitlines():
            if mod_state.QUOTA_EXHAUSTED_RE.search(line):
                hits.append(line.strip()[-300:])
    return hits



def _log_quota_family(hits: list) -> str | None:
    """从 agy 429 日志提取模型族：Individual→Gemini，Third-party→Claude。

    只认结构化短语，避免把用户上下文里的 “Claude/Gemini” 误当族；
    同一批日志出现两个族时返回 None，走跨族兜底。
    """
    families = set()
    for line in hits or []:
        text = str(line)
        if re.search(r"individual\s+quota", text, re.I):
            families.add("gemini")
        if re.search(r"third[- ]party\s+quota", text, re.I):
            families.add("claude")
    return next(iter(families)) if len(families) == 1 else None


def _auto_candidates(store: dict, quotas: dict, reserve: float = 0.0,
                     family: str | None = None) -> list[dict]:
    candidates = []
    for acct in (store.get("accounts") or {}).values():
        if acct.get("requires_reauth") or acct.get("ineligible_reason") or acct.get("disabled"):
            continue
        if acct.get("agy_eligible") is False:
            continue
        exp = mod_accounts.account_expiry(acct)
        if exp and exp < mod_util.now():
            continue
        quota = quotas.get(acct["id"]) or {}
        if not isinstance(quota, dict) or quota.get("error"):
            continue
        bmap = {b["id"]: float(b["remaining"]) for b in mod_quota_stats._flat_buckets(quota)
                if b.get("remaining") is not None}
        if not bmap:
            continue
        gemini = mod_quota_stats._family_score(bmap, mod_state.SCORE_BUCKETS_GEMINI)
        claude = mod_quota_stats._family_score(bmap, mod_state.SCORE_BUCKETS_CLAUDE)
        if reserve > 0:
            if family == "gemini":
                weekly_remaining = bmap.get("gemini-weekly")
            elif family == "claude":
                weekly_remaining = bmap.get("3p-weekly")
            else:
                week = mod_quota_stats.quota_week_value(quota) or {}
                weekly_remaining = week.get("weekly_remaining")
            if float(weekly_remaining or 0) < reserve:
                continue
        scores = [v for v in (gemini, claude) if v is not None]
        if not scores:
            continue
        if family == "gemini":
            min_s = avg_s = gemini
            picked_score = gemini
        elif family == "claude":
            min_s = avg_s = claude
            picked_score = claude
        else:
            min_s = min(scores)
            avg_s = sum(scores) / len(scores)
            picked_score = min_s if min_s > 0 else avg_s
        if picked_score is None:
            continue
        candidates.append({
            "id": acct["id"], "email": mod_accounts.account_email(acct),
            "plan": quota.get("plan") or acct.get("plan") or "",
            "min_score": round(min_s * 100, 1),
            "avg_score": round(avg_s * 100, 1),
            "score": round(picked_score * 100, 1),
            "priority": mod_quota_stats.account_priority(acct, family or ""),
            "gemini": gemini, "claude": claude, "family": family or "",
        })
    return candidates



def pick_auto_target(store: dict, quotas: dict, *, strategy: str = "best",
                     reserve: float = 0.0, state: dict | None = None,
                     family: str | None = None) -> dict | None:
    """按策略挑一个非当前、满足保留额度的账号；family 给定时按该模型族评分。"""
    active = str(store.get("active") or "")
    ordered = _auto_candidates(store, quotas, reserve, family=family)
    if strategy == "round_robin":
        ordered.sort(key=lambda c: (c["priority"], -c.get("min_score", c["score"]),
                                    -c.get("avg_score", c["score"]), c["email"]))
        last = str((state or {}).get("last_target") or "")
        if last:
            for i, cand in enumerate(ordered):
                if cand["id"] == last:
                    ordered = ordered[i + 1:] + ordered[:i + 1]
                    break
    candidates = [c for c in ordered if c["id"] != active]
    if not candidates:
        return None
    if strategy == "priority":
        candidates.sort(key=lambda c: (c["priority"], -c.get("min_score", c["score"]),
                                       -c.get("avg_score", c["score"]), c["email"]))
    elif strategy != "round_robin":
        candidates.sort(key=lambda c: (-c.get("min_score", c["score"]),
                                       -c.get("avg_score", c["score"]),
                                       c["priority"], c["email"]))
    return candidates[0] if candidates and candidates[0]["score"] > 0 else None



def agy_recent_activity(seconds: int = 120) -> bool | None:
    """True=近期有输出，False=确认空闲，None=日志缺失无法判断。"""
    cutoff = mod_util.now() - max(10, int(seconds))
    files = mod_calls._log_files()
    if not files:
        return None
    uncertain = False
    for path in files:
        try:
            if path.stat().st_mtime >= cutoff:
                return True
        except OSError:
            uncertain = True
            continue
    return None if uncertain else False



def auto_switch_react(store: dict, *, dry_run: bool = False, state: dict | None = None,
                      quotas: dict | None = None, cooldown: float | None = None,
                      max_hops: int | None = None, reason: str = "",
                      family: str | None = None) -> dict:
    """收到额度耗尽信号：策略/空闲/冷却/连切上限 → 选号 → 切号 → 原窗口续接。"""
    settings = mod_notify.load_settings(store)
    cooldown = float(settings["auto_switch_cooldown"] if cooldown is None else cooldown)
    max_hops = int(settings["auto_switch_max_hops"] if max_hops is None else max_hops)
    st = state if state is not None else {}
    t = mod_util.now()
    last = float(st.get("last_switch") or 0.0)
    hops = int(st.get("hops") or 0)
    if last and t - last < cooldown:
        return {"action": "cooldown", "wait": int(cooldown - (t - last))}
    if hops >= max_hops:
        return {"action": "stopped", "reason": "连续切换 %d 次仍没额度，先停下" % hops}
    if not dry_run and settings["auto_switch_idle_only"] and mod_switch.agy_running():
        activity = agy_recent_activity(settings["auto_switch_idle_seconds"])
        if activity is True:
            return {"action": "busy", "reason": "agy 近期仍在输出，等待空闲后再切"}
        if activity is None:
            return {"action": "busy", "reason": "无法确认 agy 空闲状态，已跳过自动切号"}
    q = quotas if quotas is not None else mod_quota.cached_quotas(store)
    target = pick_auto_target(store, q, strategy=settings["auto_switch_strategy"],
                              reserve=settings["auto_switch_reserve"], state=st,
                              family=family)
    if not target:
        return {"action": "none", "reason": "没有满足策略和保留额度的账号"}
    if dry_run:
        return {"action": "would-switch", "id": target["id"],
                "email": target.get("email"), "score": target.get("score")}
    try:
        mod_quota.prewarm_credential(store, target["id"])
    except Exception as exc:
        mod_conversations._note_error("auto_switch_prewarm", exc)
    with mod_util.file_lock():
        fresh = mod_accounts.get_store()
        mod_switch.switch_to(target["id"], fresh, sync=True, do_refresh=False, verbose=False,
                  keyring=bool(settings.get("keyring", True)),
                  full_sync=bool(settings.get("full_sync")), restart=False)
        mod_accounts.save_store(fresh)
    rr = mod_credentials.restart_agy_sessions(conversation="", kill_bare=False, respawn_bare=False)
    st.update(last_switch=t, hops=hops + 1, last_target=target["id"])
    mod_conversations.audit_log("auto_switch", email=target.get("email"), score=target.get("score"),
              respawned=",".join(rr.get("respawned") or []), reason=reason)
    try:
        mod_import_am.notify_if_enabled(fresh, "额度耗尽，已自动切号",
                          (reason + "；" if reason else "") + "已切到 "
                          + str(target.get("email")) + "；新会话用 agy -c 续接",
                          tag="auto-switch:" + str(target["id"]))
    except Exception as exc:
        mod_conversations._note_error("notify", exc)
    return {"action": "switched", "id": target["id"], "email": target.get("email"),
            "respawned": rr.get("respawned") or []}



def _active_quota_exhausted(store: dict, quotas: dict, *, threshold: float = 0.0) -> tuple[bool, str]:
    """当前账号任一模型族的 5H 额度见底 → 值得自动切。

    日志 429 是主触发；这里是兜底：IDE 用量、日志轮转/改路径时日志里可能没有 429。
    只按当前账号判断；目标账号过滤在 pick_auto_target 的 reserve/threshold 里完成。
    """
    active = str(store.get("active") or "")
    buckets = [b for b in mod_quota_stats._flat_buckets((quotas or {}).get(active) or {})
               if isinstance(b.get("remaining"), (int, float))
               and not isinstance(b.get("remaining"), bool)
               and not b.get("disabled")]
    if not buckets:
        return False, ""

    def short(b: dict) -> bool:
        if b.get("cadence") == "5h":
            return True
        win = b.get("window_minutes")
        return isinstance(win, (int, float)) and 0 < win <= 360

    shorts = [b for b in buckets if short(b)]
    if not shorts or not any(float(b["remaining"]) <= threshold for b in shorts):
        return False, ""
    return True, "5H 额度低于阈值（日志没有 429 行）"


def _active_quota_family(store: dict, quotas: dict, *, threshold: float = 0.0) -> str | None:
    """当前账号被耗尽的模型族；两个族都低/无法区分时返回 None。"""
    active = str(store.get("active") or "")
    low = set()
    for b in mod_quota_stats._flat_buckets((quotas or {}).get(active) or {}):
        rem = b.get("remaining")
        if not isinstance(rem, (int, float)) or isinstance(rem, bool) or b.get("disabled"):
            continue
        if float(rem) > threshold:
            continue
        cadence = b.get("cadence")
        win = b.get("window_minutes")
        is_short = cadence == "5h" or (isinstance(win, (int, float)) and 0 < win <= 360)
        if not is_short:
            continue
        fam = str(b.get("family") or "").lower()
        bid = str(b.get("id") or "").lower()
        if fam == "claude" or "3p" in bid or "claude" in bid:
            low.add("claude")
        elif fam == "gemini" or "gemini" in bid or "argon" in bid:
            low.add("gemini")
    return next(iter(low)) if len(low) == 1 else None



def _serve_watch_tick(offsets: dict, state: dict) -> dict | None:
    """serve 内置守夜的一轮：日志 429 优先；开启额度触发时也看 5H 余额。"""
    store = mod_accounts.get_store()
    hits = watch_log_tail(mod_calls._log_files(), offsets)
    settings = mod_notify.load_settings(store)
    if not settings.get("auto_switch"):
        state.pop("pending_reason", None)
        return {"action": "disabled"} if hits else None
    quotas = mod_quota.cached_quotas(store)
    if hits:
        if mod_quota.quota_stale_ids(store):
            quotas = mod_quota.quota_all(store, force=True)
        family = _log_quota_family(hits)
        result = auto_switch_react(store, state=state, quotas=quotas, reason="日志 429",
                                   family=family)
        if result.get("action") == "busy":
            state["pending_reason"] = "日志 429"
            state["pending_family"] = family
        else:
            state.pop("pending_reason", None)
            state.pop("pending_family", None)
        return result
    if state.get("pending_reason"):
        result = auto_switch_react(store, state=state, quotas=quotas,
                                   reason=state["pending_reason"],
                                   family=state.get("pending_family"))
        if result.get("action") != "busy":
            state.pop("pending_reason", None)
            state.pop("pending_family", None)
        return result
    if not settings.get("auto_switch_quota", True):
        return None
    if mod_quota.quota_stale_ids(store):
        mod_quota.refresh_quota_in_background()
        return {"action": "quota-stale"}
    exhausted, why = _active_quota_exhausted(
        store, quotas, threshold=settings["auto_switch_threshold"])
    if not exhausted:
        return None
    family = _active_quota_family(
        store, quotas, threshold=settings["auto_switch_threshold"])
    return auto_switch_react(store, state=state, quotas=quotas, reason=why, family=family)



def _serve_watch_loop(interval: float = 30.0) -> None:
    """后台线程：设置页打开「额度耗尽自动切号」后常驻；关掉立即停手。"""
    offsets: dict = {}
    for path in mod_calls._log_files():
        try:
            offsets[str(path)] = path.stat().st_size
        except OSError:
            pass
    state: dict = {}
    while True:
        try:
            result = _serve_watch_tick(offsets, state)
            with mod_state._METRICS_LOCK:
                mod_state._METRICS["watch"] = {"last_tick": int(mod_util.now()),
                                     "action": (result or {}).get("action") or ""}
            if result and result.get("action") not in ("disabled", "none", "cooldown",
                                                       "quota-stale"):
                mod_conversations.audit_log("serve_watch", action=result.get("action"),
                          detail=result.get("reason") or result.get("email") or "")
        except Exception as exc:
            mod_conversations._note_error("serve_watch", exc)
        time.sleep(max(5.0, float(interval)))



def cmd_watch(args) -> int:
    """前台守夜：盯 agy 日志，额度耗尽时自动切号（默认只重启 tmux/herdr 会话）。"""
    state: dict = {}
    offsets: dict = {}
    for path in mod_calls._log_files():
        try:
            offsets[str(path)] = path.stat().st_size
        except OSError:
            pass
    settings = mod_notify.load_settings(mod_accounts.get_store())
    cooldown = settings["auto_switch_cooldown"] if args.cooldown is None else args.cooldown
    max_hops = settings["auto_switch_max_hops"] if args.max_hops is None else args.max_hops
    print(mod_core.bold("  盯日志：额度耗尽自动切号") + mod_core.dim("  (Ctrl-C 停止)"))
    print(mod_core.dim("  日志目录: " + str(mod_state.LOG_DIR)))
    print(mod_core.dim("  间隔 %gs · 冷却 %gs · 最多连切 %d 次%s" % (
        args.interval, cooldown, max_hops, " · dry-run" if args.dry_run else "")))
    hits_total = 0
    while True:
        store = mod_accounts.get_store()
        settings = mod_notify.load_settings(store)
        hits = watch_log_tail(mod_calls._log_files(), offsets)
        reason = "日志 429" if hits else state.get("pending_reason")
        family = _log_quota_family(hits) if hits else state.get("pending_family")
        quotas = None
        if hits:
            hits_total += len(hits)
            print(mod_core.dim("  [%s] 额度耗尽 %d 条" % (time.strftime("%H:%M:%S"), len(hits))))
        if not reason and settings.get("auto_switch_quota", True):
            quotas = (mod_quota.quota_all(store, force=False)
                      if args.refresh else mod_quota.cached_quotas(store))
            active_q = quotas.get(str(store.get("active") or "")) or {}
            ts = active_q.get("_ts")
            fresh = args.refresh or (bool(active_q) and (ts is None or (mod_util.now() - float(ts or 0) < mod_state.QUOTA_TTL)))
            if fresh:
                exhausted, why = _active_quota_exhausted(
                    store, quotas, threshold=settings["auto_switch_threshold"])
                if exhausted:
                    reason = why
                    family = _active_quota_family(
                        store, quotas, threshold=settings["auto_switch_threshold"])
        if reason:
            if quotas is None:
                quotas = mod_quota.quota_all(store, force=True) if args.refresh else mod_quota.cached_quotas(store)
            result = auto_switch_react(store, dry_run=args.dry_run, state=state,
                                       quotas=quotas, cooldown=cooldown,
                                       max_hops=max_hops, reason=reason, family=family)
            if result.get("action") == "busy":
                state["pending_reason"] = reason
                state["pending_family"] = family
            else:
                state.pop("pending_reason", None)
                state.pop("pending_family", None)
            print("  → " + json.dumps(result, ensure_ascii=False))
        if args.once:
            print(mod_core.dim("  --once：本轮结束，累计命中 %d 条" % hits_total))
            return 0
        time.sleep(max(1.0, float(args.interval)))



def cmd_tmux(args) -> int:
    """在 tmux 里启动 agy —— 以后切号可以「原窗口一键重启续接」。"""
    if not shutil.which("tmux"):
        raise SystemExit("没装 tmux：sudo apt install tmux")
    resume = ["--conversation", args.conversation] if args.conversation else ["--continue"]
    session = str(args.session or "agy")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", session):
        raise SystemExit("tmux 会话名只能包含字母、数字、点、下划线、连字符")
    cmd = "exec " + shlex.quote(mod_conversations.agy_binary()) + " " + " ".join(
        shlex.quote(str(item)) for item in resume)
    has = subprocess.call(["tmux", "has-session", "-t", session],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0
    if has:
        r = subprocess.call(["tmux", "new-window", "-t", session, cmd])
        print(mod_core.green(f"✓ 已在 tmux 会话 {session} 里开新窗口跑 agy"))
        print(mod_core.dim(f"  进入: tmux attach -t {session}"))
        return r
    attach = sys.stdout.isatty() and not args.detach
    r = subprocess.call(["tmux", "new-session"] + ([] if attach else ["-d"])
                        + ["-s", session, cmd])
    if attach:
        return r  # new-session 已直接接管当前终端
    print(mod_core.green(f"✓ 已在 tmux 会话 {session} 里启动 agy"))
    print(mod_core.dim(f"  进入: tmux attach -t {session}"))
    print()
    print(mod_core.bold("  以后切换账号就是原窗口一键："))
    print("    " + mod_core.cyan("agy-switch use <账号> --restart"))
    print(mod_core.dim("    （tmux 里的 agy 会在同一窗口用新账号重启并续接当前对话）"))
    return r



def cmd_doctor(_args) -> int:
    print()
    print(mod_core.bold("  agy-switch 自检"))
    print(f"  python            {sys.version.split()[0]}")
    print(f"  agy               {shutil.which('agy') or '找不到'}  ({mod_quota.agy_version()})")
    print(f"  live 凭据         {mod_state.LIVE_TOKEN}")
    cred = mod_accounts.read_live_credential()
    if cred:
        claims = mod_accounts.account_claims(cred)
        exp = mod_util.parse_ts((cred.get("token") or {}).get("expiry"))
        print(mod_core.green("  live 状态         ") + f"已登录 {claims.get('email') or '?'}  token {mod_util.human_left(exp)}后过期")
        print(f"  文件权限          {oct(mod_state.LIVE_TOKEN.stat().st_mode & 0o777)}")
    else:
        print(mod_core.red("  live 状态         读不到凭据文件"))
    with mod_util.file_lock():
        store = mod_accounts.get_store()
    try:
        smode = oct(mod_state.STORE_PATH.stat().st_mode & 0o777)
    except OSError:
        smode = "缺失"
    print(f"  账号库            {mod_state.STORE_PATH}  ({len(store['accounts'])} 个账号)  权限 {smode}")
    try:
        with mod_util.file_lock():
            with mod_util.file_lock():
                pass
        print(mod_core.green("  锁自检            ") + "file_lock 可重入 OK")
    except Exception as exc:
        print(mod_core.red(f"  锁自检            失败: {exc}"))
    files = mod_calls._log_files()
    calls = mod_calls._all_calls() if files else []
    if files:
        print(mod_core.green("  日志解析          ") + f"{len(files)} 份 → {len(calls)} 条调用")
    else:
        print(mod_core.red("  日志解析          ") + f"目录里没有日志: {mod_state.LOG_DIR}")
    if store["accounts"]:
        quotas = mod_quota.quota_all(store)
        errlist = [mod_accounts.account_email(a) for a in store["accounts"].values()
                   if (quotas.get(a["id"]) or {}).get("error")]
        if errlist:
            print(mod_core.red("  额度拉取失败      ") + ", ".join(errlist) + mod_core.dim("（状态会显示为「额度拉取失败」）"))
        else:
            print(mod_core.green("  额度拉取失败      ") + "无")
    print(f"  额度接口          {mod_state.API_BASE}:retrieveUserQuotaSummary")
    print(f"  UA                {mod_quota.user_agent()}")
    print(f"  agy 进程          {len(mod_switch.agy_running())} 个")
    keyring = mod_credentials.keyring_tool()
    print(f"  平台              {mod_util.platform_tag()}")
    print(f"  钥匙串工具        {keyring or '不可用（无可用钥匙串工具时 agy 仍使用文件凭据）'}")
    try:
        usage = mod_usage_hours.agy_token_usage(7)
        stats = dict(mod_state._LAST_USAGE_STATS)
        print(f"  用量解析          {stats.get('files_parsed', 0)} 份解析成功 / "
              f"{stats.get('files_failed', 0)} 份失败 / "
              f"{stats.get('files_empty', 0)} 份空会话 / "
              f"{len(usage.get('projects') or [])} 个项目")
    except Exception as exc:
        print(mod_core.red("  用量解析          失败: ") + str(exc)[:120])
    try:
        archives = len([p for p in mod_state.BACKUP_DIR.glob("*.tar.gz") if p.is_file()])
        print(f"  数据备份          {archives} 个（保留最近 10 个）")
    except OSError:
        pass
    with mod_state._QUOTA_REFRESH_LOCK:
        streak = int(mod_state._QUOTA_REFRESH.get("fail_streak") or 0)
        last_error = str(mod_state._QUOTA_REFRESH.get("last_error") or "")
    if streak:
        print(mod_core.red(f"  额度刷新          连续失败 {streak} 次: ") + last_error[:120])
    else:
        print(mod_core.green("  额度刷新          ") + "正常")
    print()
    return 0



def cmd_version(_args) -> int:
    print(f"agy-switch {mod_state.VERSION}")
    return 0



def cmd_backup(args) -> int:
    out = mod_accounts.backup_config(args.out or "")
    print(mod_core.green("✓ 已备份 ") + str(out))
    return 0



def cmd_restore(args) -> int:
    info = mod_accounts.restore_config(args.archive, force=args.force)
    print(mod_core.green("✓ 已恢复 ") + ", ".join(info["restored"]))
    print(mod_core.dim("  恢复前数据已自动备份: " + info["safety_backup"]))
    return 0
