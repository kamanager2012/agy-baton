"""CLI 子命令实现。"""
from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime
from pathlib import Path

from . import accounts as mod_accounts
from . import calls as mod_calls
from . import conversations as mod_conversations
from . import core as mod_core
from . import credentials as mod_credentials
from . import import_am as mod_import_am
from . import notify as mod_notify
from . import oauth as mod_oauth
from . import profiles as mod_profiles
from . import quota as mod_quota
from . import quota_stats as mod_quota_stats
from . import render as mod_render
from . import state as mod_state
from . import switch as mod_switch
from . import usage_hours as mod_usage_hours
from . import util as mod_util



def profile_clone_config(needle: str, force: bool = False) -> dict:
    with mod_util.file_lock():
        store = mod_accounts.get_store()
        target = mod_credentials.resolve_account(store, needle)
    profile = mod_profiles._profile_path(target["id"])
    if mod_profiles._profile_processes(profile):
        raise ValueError("实例运行中，不能克隆配置")
    if not mod_state.SHARED_CONFIG.exists():
        raise ValueError("共享配置目录不存在")
    dest = profile / "config"
    if dest.is_dir() and not dest.is_symlink() and not force:
        raise ValueError("实例已有独立配置目录，需要 force 才能覆盖")
    profile.mkdir(parents=True, exist_ok=True)
    tmp = profile / (".config-clone-" + secrets.token_hex(4))
    try:
        shutil.copytree(mod_state.SHARED_CONFIG, tmp, symlinks=True)
        os.chmod(tmp, 0o700)
        if dest.is_symlink() or dest.is_file():
            dest.unlink()
        elif dest.exists():
            shutil.rmtree(dest)
        os.replace(tmp, dest)
    finally:
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
    manifest = mod_profiles._read_profile_manifest(profile)
    manifest.update({"version": 1, "account_id": target["id"],
                     "created_at": manifest.get("created_at") or int(mod_util.now()),
                     "config_mode": "cloned"})
    mod_profiles._write_profile_manifest(profile, manifest)
    return {"ok": True, "config_mode": "cloned", "profile": str(profile)}



def run_isolated(needle: str, agy_args: list[str]) -> int:
    # 续期是网络操作，必须在全局锁之外；锁内只重新取最新账号库
    store = mod_accounts.get_store()
    target = mod_credentials.resolve_account(store, needle)
    mod_quota.ensure_fresh(store, target)
    with mod_util.file_lock():
        store = mod_accounts.get_store()
        target = mod_credentials.resolve_account(store, needle)
    profile = mod_profiles._prepare_profile(mod_accounts.get_store(), target)
    agy_bin = mod_conversations.agy_binary()
    cmd = [agy_bin, f"--gemini_dir={profile}"] + agy_args
    print(mod_core.dim("  隔离配置目录: " + str(profile)))
    print(mod_core.dim("  账号: " + mod_accounts.account_label(target)))
    try:
        return subprocess.call(cmd)
    except FileNotFoundError:
        raise SystemExit("找不到 agy 可执行文件")
    finally:
        mod_profiles._sync_profile_token(profile)



# ---------------------------------------------------------------- CLI

def _statusline_bucket_label(bucket: dict) -> str:
    label = str(bucket.get("label") or bucket.get("id") or "")
    if "5" in label and ("小时" in label or "5h" in label.lower()):
        return "5h"
    if "周" in label or "week" in label.lower():
        return "周"
    return (label.split(" ")[-1] or label)[:6]



def statusline_data() -> dict:
    """单行状态的数据源：当前号、最紧额度、今日用量、自动切号开关。"""
    store = mod_accounts.get_store()
    acct = (store.get("accounts") or {}).get(store.get("active") or "") or {}
    quotas = mod_quota.cached_quotas(store) if acct else {}
    buckets = [b for b in mod_quota_stats._flat_buckets(quotas.get(acct.get("id")) or {})
               if isinstance(b.get("remaining"), (int, float))
               and not isinstance(b.get("remaining"), bool)]
    tight = min(buckets, key=lambda b: float(b["remaining"])) if buckets else None
    usage = mod_usage_hours.agy_token_usage(1)
    day = (usage.get("days_data") or {}).get(datetime.now().strftime("%Y-%m-%d")) or {}
    tokens = sum(int(day.get(k) or 0) for k in ("in", "out", "thoughts"))
    with mod_state._METRICS_LOCK:
        watch = dict(mod_state._METRICS.get("watch") or {})
    try:
        auto_switch = bool(mod_notify.load_settings(store).get("auto_switch"))
    except Exception:
        auto_switch = False
    return {
        "active": bool(acct),
        "email": mod_accounts.account_email(acct) if acct else "",
        "id": acct.get("id") or "",
        "bucket": ({"label": _statusline_bucket_label(tight),
                    "remaining": int(round(float(tight["remaining"]) * 100))} if tight else None),
        "today_tokens": tokens,
        "today_cost": round(float(day.get("cost") or 0), 2),
        "auto_switch": auto_switch,
        "watch": watch,
    }



def statusline_text(data: dict | None = None, color: bool = False) -> str:
    d = data or statusline_data()
    if not d.get("active"):
        return mod_core.cli_tr("● 未选择账号")
    parts = [str(d.get("email") or "").split("@")[0] or "?"]
    bucket = d.get("bucket")
    if bucket:
        pct = int(bucket["remaining"])
        seg = "%s %d%%" % (bucket["label"], pct)
        if color:
            code = "31" if pct < 20 else ("33" if pct < 50 else "32")
            seg = "\033[%sm%s\033[0m" % (code, seg)
        parts.append(seg)
    parts.append(mod_core.cli_tr("今日 %s tok" % mod_util._fmt_tokens(int(d.get("today_tokens") or 0))))
    if d.get("today_cost"):
        parts.append("$%.2f" % float(d["today_cost"]))
    parts.append(mod_core.cli_tr("切号" + ("开" if d.get("auto_switch") else "关")))
    return mod_core.cli_tr("● " + " · ".join(parts))



def cmd_statusline(args) -> int:
    data = statusline_data()
    if getattr(args, "json", False):
        print(json.dumps(data, ensure_ascii=False))
    else:
        print(statusline_text(data=data, color=bool(getattr(args, "color", False))))
    return 0



def cmd_status(args) -> int:
    with mod_util.file_lock():
        store = mod_accounts.get_store()
        mod_credentials.capture_live(store, silent=True)
        mod_accounts.save_store(store)
    if getattr(args, "json", False):
        if store["accounts"]:
            mod_quota.quota_all(store)          # CLI 要完整输出，先同步填缓存
        print(json.dumps(mod_conversations.state_payload(store, allow_background=False),
                         ensure_ascii=False, indent=2))
        return 0
    quotas = mod_quota.quota_all(store) if store["accounts"] else {}
    mod_render.render_state(store, quotas)
    return 0



def cmd_list(args) -> int:
    with mod_util.file_lock():
        store = mod_accounts.get_store()
        mod_credentials.capture_live(store, silent=True)
        mod_accounts.save_store(store)
    quotas = {} if args.no_quota else mod_quota.quota_all(store)
    if args.json:
        if store["accounts"] and not args.no_quota:
            mod_quota.quota_all(store)      # 同上：CLI 同步填缓存
        print(json.dumps(mod_conversations.state_payload(store, allow_background=False),
                         ensure_ascii=False, indent=2))
        return 0
    mod_render.render_state(store, quotas)
    return 0



def pick_account(store: dict) -> str:
    accounts = list(store["accounts"].values())
    if not accounts:
        raise SystemExit("账号库是空的：先 `agy-switch import` 或 `agy-switch add`")
    live = mod_accounts.read_live_credential()
    live_email = (mod_accounts.account_claims(live).get("email") if live else "") or ""
    print()
    for idx, acct in enumerate(accounts, 1):
        mark = mod_core.green("●") if mod_accounts.account_email(acct).lower() == live_email.lower() else " "
        print(f"  {mark} {idx}) {mod_accounts.account_label(acct)}")
    print()
    while True:
        try:
            raw = input("  切换到哪个账号？[1-%d / q] " % len(accounts)).strip()
        except EOFError:
            raise SystemExit("已取消")
        if raw.lower() in ("q", "quit", "exit"):
            raise SystemExit("已取消")
        if raw.isdigit() and 1 <= int(raw) <= len(accounts):
            return accounts[int(raw) - 1]["id"]
        print(mod_core.yellow("  输入无效"))



def switch_launch_plan(args, *, interactive: bool, restarted: bool) -> tuple:
    """决定切完号后要不要在当前终端把 agy 续起来，返回 (argv, reason)。

    agy 只在进程启动时绑定账号，所以「切号 + 续接」唯一诚实的形态是：
    凭据落地并核对后，把当前终端 exec 成 `agy -c`（或指定会话）——
    这不是重启 agy，而是这次切换的收尾动作。

    - 交互终端：默认收尾（--switch-only 可只切）。
    - 非交互/脚本：默认只切，不擅自拉起 TUI（显式 -c / --conversation 才续接）。
    - 已经用 --restart 在原窗口重启过会话：不再另开一个，避免同一账号两个会话。
    """
    if restarted:
        return None, "restarted"
    if getattr(args, "switch_only", False):
        return None, "switch-only"
    conversation = str(getattr(args, "conversation", None) or "").strip()
    if conversation:
        return ["--conversation", conversation], "conversation"
    if getattr(args, "continue_after", False):
        return ["--continue"], "flag"
    if interactive:
        return ["--continue"], "interactive"
    return None, "non-interactive"



def cmd_use(args) -> int:
    # 选号（--best 可能要拉额度）和续期都是网络操作，放在全局锁之外：
    # 锁内只做凭据写入与账号库事务，避免 Google 变慢时把所有 CLI/UI 一起卡住。
    store = mod_accounts.get_store()
    account = args.account
    if getattr(args, "best", False):
        if account:
            raise SystemExit("--best 不能和账号参数一起用")
        quotas = mod_quota.cached_quotas(store)
        if mod_quota.quota_stale_ids(store):
            quotas = mod_quota.quota_all(store, force=True)
        rec = mod_quota_stats.recommend_account(store, quotas).get("overall")
        if not rec:
            raise SystemExit("没有可用账号：要么都不可用，要么额度还没取到")
        account = rec["id"]
        print(mod_core.dim("  智能选号：" + rec["email"] + "（综合余量 " + str(rec["score"]) + "%）"))
    if not account:
        if not sys.stdin.isatty():
            raise SystemExit("缺少账号参数（非交互环境请写序号/邮箱）")
        account = pick_account(store)
    if not args.no_refresh:
        mod_quota.prewarm_credential(store, account)
    with mod_util.file_lock():
        store = mod_accounts.get_store()
        try:
            # 续期已在锁外 prewarm；锁内不再发网络请求（见 cmd_use 开头注释）
            target = mod_switch.switch_to(account, store, sync=not args.no_sync,
                               do_refresh=False, force=args.force,
                               keyring=args.keyring, full_sync=args.full_sync,
                               restart=args.restart,
                               conversation=(getattr(args, "conversation", None) or ""))
            mod_accounts.save_store(store)
        except SystemExit:
            raise
        except mod_oauth.ReauthNeeded as exc:
            raise SystemExit(str(exc))
    if args.verify:
        print(mod_core.dim("  验证登录…"))
        code = verify_login()
        if code != 0:
            print(mod_core.red("  验证失败：agy models 没跑通，检查日志或重新登录"))
            return code
    rr = target.get("_switch_restarted") or {}
    restarted = (bool(rr.get("respawned")) or int(rr.get("killed") or 0) > 0
                 or bool((rr.get("terminal") or {}).get("ok")))
    interactive = sys.stdin.isatty() and sys.stdout.isatty()
    resume_args, reason = switch_launch_plan(args, interactive=interactive, restarted=restarted)
    if reason == "restarted":
        print(mod_core.dim("  续接已在原地重启的会话里完成，不再另开一个"))
        return 0
    if not resume_args:
        return 0
    agy_bin = mod_conversations.agy_binary()
    print(mod_core.green("  切号完成，正在用新账号续接对话：") + " agy " + " ".join(resume_args))
    sys.stdout.flush()
    try:
        os.execv(agy_bin, [agy_bin] + resume_args)
    except OSError as exc:
        print(mod_core.red(f"  无法启动 agy: {exc}"))
        print(mod_core.dim("  手动续接: agy " + " ".join(resume_args)))
        return 1
    return 0



def cmd_conv(args) -> int:
    """阅读某个 agy 会话的内容。"""
    target = str(args.conversation or "").strip()
    if not target:
        rows = mod_conversations.list_conversations(20)
        if not rows:
            raise SystemExit("没有找到本地对话历史")
        target = rows[0]["id"]
    if not mod_state.CONV_ID_RE.fullmatch(target):
        rows = mod_conversations.list_conversations(100)
        hit = [c for c in rows if c["id"].startswith(target) or c["short"] == target]
        if not hit:
            raise SystemExit("找不到会话: " + target)
        target = hit[0]["id"]
    limit = max(10, min(400, int(getattr(args, "limit", 120) or 120)))
    data = mod_conversations.read_conversation(target, limit=limit)
    if not data.get("ok"):
        raise SystemExit(data.get("error") or "读取失败")
    if getattr(args, "json", False):
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    print()
    print(mod_core.bold("  " + str(data.get("title") or "(无标题)")))
    print(mod_core.dim("  %s · %s 步 · db %.1f MB · 最近 %s" % (
        target, data.get("steps_total"), (data.get("db_size") or 0) / 1048576.0,
        data.get("modified_text") or "-")))
    if data.get("workspace"):
        print(mod_core.dim("  工作区: " + str(data["workspace"])))
    print()
    labels = {"user": "你", "assistant": "agy", "tool": "工具", "error": "错误"}
    for m in data.get("messages") or []:
        when = mod_calls._fmt_dt(m.get("ts") or 0)
        head = labels.get(m.get("role"), m.get("role") or "?")
        tool = ("·" + m["tool"]) if m.get("tool") else ""
        print(mod_core.dim("[%s] " % when) + mod_core.bold(head + tool))
        body = (m.get("text") or "").strip() or (m.get("command") or "").strip()
        for line in body.splitlines()[:40]:
            print("  " + line[:200])
        if len(body.splitlines()) > 40:
            print(mod_core.dim("  …（更多内容请用 --json 或 Web 阅读器）"))
        print()
    if data.get("has_more"):
        print(mod_core.dim("  更早的消息: agy-switch conv %s --limit %d（当前显示最近 %d 条）" % (
            target[:8], min(400, limit * 2), len(data.get("messages") or []))))
    return 0



def _dur_text(seconds: float) -> str:
    sec = int(abs(seconds))
    if sec < 60:
        return "%d 秒" % sec
    minutes = sec // 60
    if minutes < 60:
        return "%d 分钟" % minutes
    hours, minutes = divmod(minutes, 60)
    if hours < 48:
        return "%d 小时 %d 分" % (hours, minutes)
    return "%d 天 %d 小时" % (hours // 24, hours % 24)



def cmd_verify(args) -> int:
    """自检：账号库 / 实时凭据 / 凭据可续期性 / 环境；--quota 顺带验额度接口。"""
    problems = 0
    warns = 0
    checks: list[dict] = []

    def add(name: str, ok: bool, detail: str = "", level: str = "error") -> None:
        nonlocal problems, warns
        if not ok:
            if level == "warn":
                warns += 1
            else:
                problems += 1
        checks.append({"name": name, "ok": bool(ok), "level": level, "detail": detail})

    store = mod_accounts.get_store()
    accounts = list(store["accounts"].values())
    add("账号库", True, "%d 个账号 · %s" % (len(accounts), mod_state.STORE_PATH))
    emails = [mod_accounts.account_email(a).lower() for a in accounts]
    dup = sorted({e for e in emails if emails.count(e) > 1 and e})
    add("重复账号", not dup, ("重复: " + ", ".join(dup[:5])) if dup else "无重复邮箱")
    broken = []
    reauth = []
    for acct in accounts:
        tok = (acct.get("credential") or {}).get("token") or {}
        if not tok.get("access_token") and not tok.get("refresh_token"):
            broken.append(mod_accounts.account_email(acct))
        if acct.get("requires_reauth"):
            reauth.append(mod_accounts.account_email(acct))
    add("账号凭据完整", not broken, ("缺 token: " + ", ".join(broken[:5])) if broken else "全部有凭据",
        "error")
    add("需要重新登录的账号", not reauth, ("%d 个: " % len(reauth) + ", ".join(reauth[:5])) if reauth else "无",
        "warn")

    live = mod_accounts.read_live_credential()
    claims = mod_accounts.account_claims(live) if live else {}
    live_email = claims.get("email") or ""
    add("agy 实时凭据", bool(live), str(mod_state.LIVE_TOKEN) if live else "读不到 " + str(mod_state.LIVE_TOKEN))
    add("实时账号", bool(live_email), live_email or "凭据里没有邮箱")
    exp = mod_util.parse_ts(((live or {}).get("token") or {}).get("expiry")) if live else None
    if exp:
        left = exp - mod_util.now()
        add("实时期限", left > 0,
            ("已过期 " + _dur_text(-left) + "，agy 下次请求会自动续期") if left <= 0 else "剩 " + _dur_text(left),
            "warn" if left <= 0 else "error")
    rt = bool(((live or {}).get("token") or {}).get("refresh_token"))
    add("实时 refresh_token", rt, "可自动续期" if rt else "缺失，需要重新登录", "warn")
    blocked = [mod_accounts.account_email(a) for a in accounts if a.get("agy_eligible") is False]
    if not getattr(args, "quota", False):
        add("agy 资格(缓存)", not blocked,
            ("%d 个 agy 不可用: %s（verify --quota 重新检测）" % (len(blocked), ", ".join(blocked[:5])))
            if blocked else "全部账号 agy 可调度（缓存，verify --quota 重新检测）", "warn")

    active = store.get("active") or ""
    active_acct = store["accounts"].get(active) or {}
    active_email = mod_accounts.account_email(active_acct) if active_acct else ""
    mismatch = bool(live_email and active_email and live_email.lower() != active_email.lower())
    add("活跃账号与实时一致", not mismatch,
        ("活跃=%s 实时=%s（旧会话可能已写回）" % (active_email, live_email)) if mismatch else (live_email or "未登录"),
        "warn" if mismatch else "error")

    add("agy 可执行文件", bool(shutil.which("agy") or Path(mod_conversations.agy_binary()).exists()), mod_conversations.agy_binary())
    parent = mod_state.LIVE_TOKEN.parent
    add("凭据目录可写", os.access(str(parent), os.W_OK), str(parent))
    add("工具版本", True, "agy-switch v%s · agy %s" % (mod_state.VERSION, mod_quota.agy_version()))

    if getattr(args, "quota", False) and accounts:
        quotas = mod_quota.quota_all(store, force=True)
        failed = [mod_accounts.account_email(a) for aid, a in store["accounts"].items()
                  if (quotas.get(aid) or {}).get("error")]
        add("额度接口", not failed, ("失败: " + ", ".join(failed[:5])) if failed else
            "%d 个账号全部返回正常" % len(quotas), "warn")
        blocked = [mod_accounts.account_email(a) for a in store["accounts"].values() if a.get("agy_eligible") is False]
        add("agy 资格", not blocked,
            ("%d 个 agy 不可用: %s" % (len(blocked), ", ".join(blocked[:5])))
            if blocked else "全部账号 agy 可调度", "warn")

    if getattr(args, "json", False):
        print(json.dumps({"ok": problems == 0, "problems": problems, "warnings": warns,
                          "checks": checks}, ensure_ascii=False, indent=2))
    else:
        print()
        print(mod_core.bold("  agy-switch 自检"))
        print(mod_core.dim("  账号库 %s" % mod_state.STORE_PATH))
        print()
        for c in checks:
            if c["ok"]:
                mark = mod_core.green("✓")
            else:
                mark = mod_core.yellow("!") if c["level"] == "warn" else mod_core.red("✗")
            print("  %s %-18s %s" % (mark, c["name"], c["detail"]))
        print()
        if problems:
            print(mod_core.red("  %d 项需要处理") % problems)
        elif warns:
            print(mod_core.yellow("  通过，%d 项提醒（不影响切号）") % warns)
        else:
            print(mod_core.green("  全部通过"))
        print()
    return 0 if problems == 0 else 1



def cmd_conversations(args) -> int:
    limit = getattr(args, "limit", 15) or 15
    rows = mod_conversations.list_conversations(limit)
    if not rows:
        print(mod_core.dim("  没有找到本地对话历史: " + str(mod_state.CONVERSATION_DB)))
        return 0
    print()
    print(mod_core.bold("  agy 本地对话（切号后用 --conversation / -c 续接）"))
    print(mod_core.dim("  " + str(mod_state.CONVERSATION_DB)))
    print()
    for i, c in enumerate(rows, 1):
        title = c["title"] or "(无标题)"
        print(f"  {i:>2}  {c['short']}  {c['modified_text']:<16} {c['steps']:>5} 步  {title}")
    print()
    print(mod_core.dim("  续接最近一次: agy -c                # 等价 agy-switch use <账号> -c"))
    print(mod_core.dim("  续接指定会话: agy --conversation <ID>  # 完整 ID 见上表 short 对应"))
    print(mod_core.dim("  注意: 已在运行的 agy 进程仍缓存旧账号，先退出旧进程再续接。"))
    return 0



def verify_login() -> int:
    agy_bin = shutil.which("agy") or str(mod_state.HOME / ".local" / "bin" / "agy")
    try:
        out = subprocess.run([agy_bin, "models"], capture_output=True, text=True, timeout=90)
    except Exception as exc:
        print(mod_core.red(f"  无法执行 agy models: {exc}"))
        return 1
    text = (out.stdout or "") + (out.stderr or "")
    if out.returncode == 0 and "gemini" in text.lower():
        first = [ln for ln in text.splitlines() if "\t" in ln][:1]
        print(mod_core.green("  ✓ 登录有效") + mod_core.dim("  " + (first[0] if first else "")))
        return 0
    print(mod_core.red("  agy models 输出:"))
    print(mod_core.dim("  " + "\n  ".join(text.strip().splitlines()[-8:])))
    return out.returncode or 1



def _open_browser(url: str) -> None:
    try:
        webbrowser.open(url)
    except Exception:
        pass



def cmd_add(args) -> int:
    flow = mod_oauth.LoginFlow().start()
    print()
    print(mod_core.bold("  用 Google 登录要添加的 Antigravity 账号"))
    print("  1) 在浏览器打开: " + mod_core.cyan(flow.auth_url))
    print(mod_core.dim("     （没自动打开的话，手动复制上面的链接）"))
    print(mod_core.dim("  2) 选择账号并同意授权；成功后浏览器会显示「登录成功」"))
    threading.Thread(target=_open_browser, args=(flow.auth_url,), daemon=True).start()
    print(mod_core.dim("  等待授权… Ctrl-C 取消"), flush=True)
    try:
        while True:
            status, data = flow.poll()
            if status == "ok":
                break
            if status == "error":
                raise SystemExit("登录失败: " + (data or {}).get("error", ""))
            time.sleep(0.5)
    except KeyboardInterrupt:
        raise SystemExit("已取消")
    flow.forget()
    with mod_util.file_lock():
        store = mod_accounts.get_store()
        aid = mod_accounts.upsert_live(store, data, touch_active=False)
        mod_accounts.save_store(store)
        acct = dict(store["accounts"][aid])
    print()
    print(mod_core.green("  ✓ 已添加 ") + mod_core.bold(mod_accounts.account_label(acct)))
    print(mod_core.dim("  用 `agy-switch list` 查看，`agy-switch use <邮箱>` 切换。"))
    if args.use_after:
        try:
            mod_quota.prewarm_credential(mod_accounts.get_store(), aid)
        except Exception:
            pass
        with mod_util.file_lock():
            store = mod_accounts.get_store()
            mod_switch.switch_to(aid, store, do_refresh=False)
            mod_accounts.save_store(store)
    return 0



def read_credential_file(path: Path) -> dict:
    try:
        data = json.loads(path.read_text("utf-8"))
    except Exception as exc:
        raise SystemExit(f"读不了凭据文件 {path}: {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("token"), dict):
        raise SystemExit(f"{path} 不是 agy 的登录凭据格式")
    return data



def cmd_import(args) -> int:
    source = mod_state.LIVE_TOKEN
    if getattr(args, "ide", False):
        source = mod_state.IDE_TOKEN
    elif getattr(args, "path", None):
        source = Path(args.path).expanduser()
    with mod_util.file_lock():
        store = mod_accounts.get_store()
        if source == mod_state.LIVE_TOKEN:
            aid = mod_credentials.capture_live(store, silent=False)
            if not aid:
                raise SystemExit("读不到 agy 当前登录凭据: " + str(mod_state.LIVE_TOKEN))
        else:
            cred = read_credential_file(source)
            # 别的产品（IDE / 旧版）留下的凭据可能已过期，能续期就先续期
            if not cred.get("id_token_email"):
                claims = mod_accounts.account_claims(cred)
                if claims.get("email"):
                    cred["id_token_email"] = claims["email"]
            try:
                exp = mod_util.parse_ts((cred.get("token") or {}).get("expiry"))
                if exp and exp < mod_util.now() + 60:
                    mod_quota.refresh_credential(cred)
            except mod_oauth.ReauthNeeded:
                pass
            except Exception as exc:
                print(mod_core.yellow(f"  续期失败（先照原样收录）: {exc}"))
            aid = mod_accounts.upsert_live(store, cred, touch_active=False)
            mod_accounts.enrich_identity(store["accounts"][aid])
        mod_accounts.save_store(store)
        acct = store["accounts"][aid]
    print(mod_core.green("✓ 已收录 ") + mod_core.bold(mod_accounts.account_label(acct)) + mod_core.dim(f"  (共 {len(store['accounts'])} 个账号)"))
    print(mod_core.dim(f"  来源: {source}"))
    return 0



def cmd_refresh(args) -> int:
    with mod_util.file_lock():
        store = mod_accounts.get_store()
        targets = [mod_credentials.resolve_account(store, args.account)] if args.account else list(store["accounts"].values())
        if not targets:
            raise SystemExit("账号库是空的")
        failed = 0
        for acct in targets:
            label = mod_accounts.account_label(acct)
            try:
                mod_quota.refresh_credential(acct["credential"])
                mod_accounts.merge_credential(acct, acct["credential"])
                acct["requires_reauth"] = False
                acct.pop("reauth_reason", None)
                acct["last_refreshed_at"] = int(mod_util.now())
                exp = mod_accounts.account_expiry(acct)
                print(mod_core.green("✓ ") + label + mod_core.dim(f"  token 续期到 {datetime.fromtimestamp(exp):%m-%d %H:%M}" if exp else ""))
            except mod_oauth.ReauthNeeded as exc:
                acct["requires_reauth"] = True
                acct["reauth_reason"] = str(exc)
                print(mod_core.red("✗ ") + label + mod_core.red(f"  {exc}"))
                failed += 1
            except Exception as exc:
                print(mod_core.red("✗ ") + label + mod_core.red(f"  {exc}"))
                failed += 1
        mod_accounts.save_store(store)
    return 1 if failed else 0



def cmd_models(args) -> int:
    with mod_util.file_lock():
        store = mod_accounts.get_store()
        if not store["accounts"]:
            raise SystemExit("账号库是空的：先 `agy-switch import`")
        if getattr(args, "account", None):
            acct = mod_credentials.resolve_account(store, args.account)
        else:
            # 缺省用当前 agy 凭据对应的账号，找不到再退回第一个
            live = mod_accounts.read_live_credential()
            live_email = ((mod_accounts.account_claims(live).get("email") if live else "") or "").lower()
            acct = next((a for a in store["accounts"].values()
                         if mod_accounts.account_email(a).lower() == live_email), None) \
                or list(store["accounts"].values())[0]
    print(mod_core.bold("模型级额度") + "  " + mod_core.dim(mod_accounts.account_email(acct)))
    data = mod_calls.agy_available_models(store, acct)
    if not data.get("ok"):
        print("  抓取失败:", data.get("error"))
        return 1
    rows = data["rows"]
    if not rows:
        print("  没有返回模型")
        return 0
    for r in rows:
        rem = r["remaining"]
        if rem is None:
            state = mod_core.dim("无权限 / 无 quotaInfo")
        elif rem <= 0:
            state = mod_core.red(f"已耗尽 {rem*100:.0f}%")
        elif rem < 0.1:
            state = mod_core.red(f"剩余 {rem*100:.1f}%")
        else:
            state = mod_core.green(f"剩余 {rem*100:.0f}%")
        reset = mod_render.human_countdown(r["reset"]) if r.get("reset") else ""
        print(f"  {r['label']:<34} {state:<22} {mod_core.dim(reset)}")
    print(mod_core.dim(f"\n共 {len(rows)} 个模型；无 quotaInfo 表示该账号无该模型权限。"))
    return 0



def cmd_quota(args) -> int:
    with mod_util.file_lock():
        store = mod_accounts.get_store()
        if not store["accounts"]:
            raise SystemExit("账号库是空的：先 `agy-switch import`")
        if args.account:
            targets = [mod_credentials.resolve_account(store, args.account)]
        else:
            targets = list(store["accounts"].values())
    failed = 0
    for acct in targets:
        data = mod_quota.quota_for(store, acct, force=not args.cached)
        print()
        print(mod_core.bold("  " + mod_accounts.account_label(acct)) + mod_core.dim("   " + str(acct["id"])[:40]))
        if data.get("error"):
            print("  " + mod_core.red(str(data["error"])[:200]))
            vurl = acct.get("ineligible_url") or data.get("ineligible_url")
            if vurl:
                print("  " + mod_core.dim("需完成验证，链接: ") + vurl)
            failed += 1
            continue
        print("  套餐: " + (data.get("plan") or data.get("tier") or "-")
              + (mod_core.dim("  [" + str(data.get("tier_kind") or "?") + "]")
                 if data.get("tier_kind") else ""))
        reason = acct.get("ineligible_reason") or data.get("ineligible_reason")
        if reason:
            print("  " + mod_core.red("不可用于 Antigravity: " + str(reason)[:120]))
            vurl = acct.get("ineligible_url") or data.get("ineligible_url")
            if vurl:
                print("  " + mod_core.dim("验证链接: ") + vurl)
        if getattr(args, "raw", False):
            print(json.dumps(data.get("raw") or data, ensure_ascii=False, indent=1))
            continue
        for group in data.get("groups") or []:
            fam = group.get("family") or group["name"] or ""
            models = group.get("models") or []
            head = "  " + fam
            if models:
                head += mod_core.dim("  · " + ", ".join(models))
            elif group.get("description"):
                head += mod_core.dim("  · " + mod_render._short_group_note(group["description"]))
            print(head)
            for b in group["buckets"]:
                name = b.get("label") or b.get("short") or ""
                if b.get("disabled"):
                    print(f"    {name:<18}" + mod_core.yellow("已停用") + mod_core.dim("  " +
                          mod_render._short_disabled_reason(b.get("disabled_reason") or "")))
                    continue
                remaining = b.get("remaining_pct")
                if remaining is None:
                    print(f"    {name:<18}" + mod_core.dim("剩余 —"))
                    continue
                left = mod_render.human_countdown(b.get("reset"))
                tail = mod_core.dim(f"{left}后重置") if left else ""
                if getattr(args, "used", False):
                    shown = max(0.0, 100.0 - remaining)
                    fill = int(round(shown / 100 * 16))
                    color = mod_core.green if shown <= 50 else (mod_core.yellow if shown <= 80 else mod_core.red)
                    bar = color("█" * fill + "░" * (16 - fill))
                    print(f"    {name:<18}已用 {shown:5.1f}%   {bar}{'  ' + tail if tail else ''}")
                else:
                    fill = int(round(max(0.0, min(100.0, remaining)) / 100 * 16))
                    color = mod_core.green if remaining >= 50 else (mod_core.yellow if remaining >= 20 else mod_core.red)
                    bar = color("█" * fill + "░" * (16 - fill))
                    print(f"    {name:<18}剩余 {remaining:5.1f}%   {bar}{'  ' + tail if tail else ''}")
    print()
    return 1 if failed and len(targets) == 1 else 0



def _usage_markdown(data: dict) -> str:
    """把账本导出成可粘贴的 Markdown（总计 + 模型 + 项目 + 按天）。"""
    t = data.get("totals") or {}
    hit = data.get("cache_hit_rate")
    lines = ["# agy token 账本（近 %s 天）" % data.get("days"), "",
             "- 总 token：%s" % mod_util._fmt_tokens(data.get("total_tokens") or 0),
             "- 缓存命中率：%s" % ("—" if hit is None else "%.1f%%" % hit),
             "- 估算成本：$%.2f（缓存节省 $%.2f）" % (t.get("cost") or 0, t.get("saved") or 0),
             "- 生成次数：%s" % (t.get("runs") or 0),
             "", "## 模型", "", "| 模型 | 生成 | 输入 | 缓存读 | 输出 | 思考 | 估算 |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for m in (data.get("models") or [])[:15]:
        lines.append("| %s | %s | %s | %s | %s | %s | $%.2f |" % (
            m.get("model") or "unknown", m.get("runs") or 0, mod_util._fmt_tokens(m.get("in") or 0),
            mod_util._fmt_tokens(m.get("cached") or 0), mod_util._fmt_tokens(m.get("out") or 0),
            mod_util._fmt_tokens(m.get("thoughts") or 0), m.get("cost") or 0))
    projects = data.get("projects") or []
    if projects:
        total_tokens = sum(p.get("tokens") or 0 for p in projects) or 1
        lines += ["", "## 项目", "", "| 项目 | 生成 | Token | 占比 | 估算 |", "| --- | ---: | ---: | ---: | ---: |"]
        for p in projects[:15]:
            lines.append("| %s | %s | %s | %.1f%% | $%.2f |" % (
                p.get("name") or "—", p.get("runs") or 0, mod_util._fmt_tokens(p.get("tokens") or 0),
                (p.get("tokens") or 0) / total_tokens * 100, p.get("cost") or 0))
    days_data = data.get("days_data") or {}
    day_keys = (data.get("day_labels") or [])[-30:]
    if any((days_data.get(k) or {}).get("cost") for k in day_keys):
        lines += ["", "## 按天", "", "| 日期 | 输入 | 缓存读 | 输出 | 估算 |",
                  "| --- | ---: | ---: | ---: | ---: |"]
        for k in day_keys:
            d = days_data.get(k) or {}
            lines.append("| %s | %s | %s | %s | $%.2f |" % (
                k, mod_util._fmt_tokens(d.get("in") or 0), mod_util._fmt_tokens(d.get("cached") or 0),
                mod_util._fmt_tokens(d.get("out") or 0), d.get("cost") or 0))
    lines += ["", "> 成本按公开 API 单价估算，订阅账号实际不按 token 计费。", ""]
    return "\n".join(lines)



def cmd_usage(args) -> int:
    """agy 真实 token 账本（移植自 tokdash：解析会话库 gen_metadata）。"""
    days = max(1, min(90, getattr(args, "days", 7) or 7))
    data = mod_usage_hours.agy_token_usage(days, force=getattr(args, "fresh", False))
    if getattr(args, "md", None) is not None:
        text = _usage_markdown(data)
        if args.md == "-":
            print(text)
        else:
            out = Path(args.md).expanduser()
            out.write_text(text, encoding="utf-8")
            print(mod_core.green("  已导出 ") + str(out))
        return 0
    totals = data["totals"]
    if not totals["in"] and not totals["out"] and not totals["cached"]:
        print()
        print(mod_core.dim("  没有解析到 token 记录（会话库里没有 gen_metadata 数据）"))
        print()
        return 0
    labels = data["day_labels"]
    today_key = labels[-1] if labels else ""
    today = data["days_data"].get(today_key) or {}
    print()
    print(mod_core.bold("  agy token 账本") + mod_core.dim(f"   近 {days} 天 · 会话库 {data['files_scanned']} 份"))
    print()
    row = lambda name, d: (f"  {name:<8}" + f"输入 {mod_util._fmt_tokens(d.get('in')):>9}"
                           + f"   缓存 {mod_util._fmt_tokens(d.get('cached')):>9}"
                           + f"   输出 {mod_util._fmt_tokens(d.get('out')):>9}"
                           + f"   思考 {mod_util._fmt_tokens(d.get('thoughts')):>8}"
                           + f"   ≈${d.get('cost') or 0:>8.2f}")
    print(row("今日", today))
    print(row(f"{days} 天", totals))
    hit = data.get("cache_hit_rate")
    print()
    print("  缓存命中 " + (mod_core.green(f"{hit:.1f}%") if hit and hit >= 80 else
                          (mod_core.yellow(f"{hit:.1f}%") if hit else mod_core.dim("—")))
          + mod_core.dim(f"   ·  生成 {totals['runs']:,} 次   ·   总 token {mod_util._fmt_tokens(data['total_tokens'])}"))
    models = data.get("models") or []
    if models:
        print()
        print(mod_core.dim("  模型                                生成       输入       缓存       输出     命中   估算"))
        for m in models[:10]:
            total_in = (m["in"] or 0) + (m["cached"] or 0)
            mhit = f"{m['cached'] / total_in * 100:.0f}%" if total_in else "—"
            name = m["model"][:34]
            print(f"  {name:<34}{m['runs']:>7}{mod_util._fmt_tokens(m['in']):>11}{mod_util._fmt_tokens(m['cached']):>11}"
                  f"{mod_util._fmt_tokens(m['out']):>10}{mhit:>7}   ${m['cost']:>7.2f}")
    print()
    print(mod_core.dim("  说明：" + data["note"]))
    print()
    return 0



def cmd_import_am(args) -> int:
    """从 Antigravity-Manager（agy manager）导入账号。"""
    source = Path(args.dir).expanduser() if args.dir else mod_state.AM_STORE
    items = mod_import_am.am_accounts(source)
    if not items:
        raise SystemExit("没在 %s 找到 Antigravity-Manager 账号（accounts/*.json）" % source)
    if not args.all and not args.email:
        print(mod_core.bold("  Antigravity-Manager 账号") + mod_core.dim("  " + str(source)))
        for it in items:
            state = "禁用" if it.get("disabled") else ("封禁" if it.get("banned") else "正常")
            print("  %-34s %-16s 模型 %2d 条  %s" % (it["email"], it.get("plan") or "—",
                                                    int(it.get("models") or 0), state))
        print(mod_core.dim("\n  导入全部: agy-switch import-am --all   ·   指定账号: --email a@b.c"))
        return 0
    skipped: list[str] = []
    with mod_util.file_lock():
        store = mod_accounts.get_store()
        added = mod_import_am.import_am_accounts(store, None if args.all else args.email, source,
                                   overwrite=bool(args.overwrite), skipped=skipped)
        if added:
            mod_accounts.save_store(store)
    if not added:
        hint = ""
        if skipped:
            hint = "（已在账号库 %d 个，需要覆盖加 --overwrite）" % len(skipped)
        print(mod_core.yellow("  没有新账号可导入" + hint))
        return 0
    print(mod_core.green("✓ 已从 Antigravity-Manager 导入 %d 个账号" % len(added)))
    for email in added:
        print("  " + email)
    if skipped:
        print(mod_core.dim("  跳过已存在账号 %d 个（覆盖用 --overwrite）" % len(skipped)))
    print(mod_core.dim("  额度需刷新后显示：agy-switch quota"))
    return 0



def import_ccswitch_store(store: dict, source: Path) -> list[str]:
    """把 cc-switch 账号库里的 agy 凭据批量搬进当前账号库，返回导入的邮箱列表。"""
    data = json.loads(source.read_text("utf-8"))
    entries = data.get("accounts") or {}
    added: list[str] = []
    for _key, entry in entries.items():
        cred = entry.get("credential") if isinstance(entry, dict) else None
        if not isinstance(cred, dict) or not isinstance(cred.get("token"), dict):
            continue
        cred = json.loads(json.dumps(cred))
        claims = mod_accounts.account_claims(cred)
        if not cred.get("id_token_email") and claims.get("email"):
            cred["id_token_email"] = claims["email"]
        exp = mod_util.parse_ts((cred.get("token") or {}).get("expiry"))
        if exp and exp < mod_util.now() + 60 and (cred.get("token") or {}).get("refresh_token"):
            try:
                cred = mod_quota.refresh_credential(cred)
            except Exception:
                pass
        try:
            aid = mod_accounts.upsert_live(store, cred, touch_active=False)
        except Exception:
            continue
        added.append(mod_accounts.account_email(store["accounts"][aid]))
    return added



def cmd_import_ccswitch(args) -> int:
    """把 cc-switch 里已经加好的 agy 账号整批导入（凭据原样搬，过期就先续期）。"""
    source = Path(args.path).expanduser() if args.path else mod_state.CC_STORE
    if not source.exists():
        raise SystemExit(f"找不到 cc-switch 账号库: {source}")
    try:
        data = json.loads(source.read_text("utf-8"))
    except Exception as exc:
        raise SystemExit(f"读不了 {source}: {exc}")
    entries = data.get("accounts") or {}
    if not entries:
        raise SystemExit(f"{source} 里没有账号")
    added = updated = failed = 0
    print()
    print(mod_core.bold("  从 cc-switch 导入 agy 账号") + mod_core.dim(f"   {source}  ({len(entries)} 个)"))
    with mod_util.file_lock():
        store = mod_accounts.get_store()
        for _key, entry in entries.items():
            cred = entry.get("credential") if isinstance(entry, dict) else None
            if not isinstance(cred, dict) or not isinstance(cred.get("token"), dict):
                print("  " + mod_core.red("✗") + f" 跳过一条无法识别的记录 ({_key[:12]})")
                failed += 1
                continue
            cred = json.loads(json.dumps(cred))  # deep copy
            claims = mod_accounts.account_claims(cred)
            email = claims.get("email") or entry.get("email") or "?"
            if not cred.get("id_token_email") and claims.get("email"):
                cred["id_token_email"] = claims["email"]
            notes = []
            exp = mod_util.parse_ts((cred.get("token") or {}).get("expiry"))
            if exp and exp < mod_util.now() + 60:
                try:
                    mod_quota.refresh_credential(cred)
                    claims = mod_accounts.account_claims(cred)
                    email = claims.get("email") or email
                    notes.append("已续期")
                except mod_oauth.ReauthNeeded as exc:
                    notes.append(f"需重新登录（{exc}）")
                except Exception as exc:
                    notes.append(f"续期失败（{exc}）")
            existing_id, existing = mod_accounts.find_account(store, cred)
            existing_exp = mod_accounts.account_expiry(existing) if existing else None
            new_exp = mod_util.parse_ts((cred.get("token") or {}).get("expiry"))
            if existing and existing_exp and (not new_exp or existing_exp > new_exp + 60):
                # 本地那份更新，保留；只补身份信息
                merge_identity_only(existing, cred)
                aid, is_new = existing_id, False
                notes.append("保留本地更新的令牌")
            else:
                aid = mod_accounts.upsert_live(store, cred, touch_active=False)
                mod_accounts.enrich_identity(store["accounts"][aid])
                is_new = existing is None
            acct = store["accounts"][aid]
            needs_reauth = any(n.startswith("需重新登录") for n in notes)
            if needs_reauth:
                acct["requires_reauth"] = True
                acct["reauth_reason"] = "refresh_token 失效"
            if is_new:
                added += 1
            else:
                updated += 1
            mark = mod_core.green("+") if is_new else mod_core.cyan("↻")
            print(f"  {mark} {mod_accounts.account_label(acct):32} " + (mod_core.dim("，".join(notes)) if notes else ""))
        merged = mod_accounts.dedupe_store(store)
        mod_accounts.save_store(store)
    print()
    if merged:
        print(mod_core.dim(f"  合并了 {len(merged)} 条同一账号的重复记录"))
    print(mod_core.green(f"完成：新增 {added}，更新 {updated}，跳过 {failed}") + mod_core.dim(f"  账号库共 {len(store['accounts'])} 个"))
    print(mod_core.dim("  用 `agy-switch list` 看全部账号和额度，`agy-switch serve --open` 打开界面。"))
    print()
    return 0 if failed == 0 else 1



def merge_identity_only(acct: dict, cred: dict) -> None:
    claims = mod_accounts.account_claims(cred)
    if claims.get("email"):
        acct["email"] = claims["email"]
    if claims.get("sub"):
        acct.setdefault("sub", claims["sub"])
    if claims.get("name"):
        acct.setdefault("name", claims["name"])
    if claims.get("picture"):
        acct.setdefault("picture", claims["picture"])



def cmd_dedupe(_args) -> int:
    with mod_util.file_lock():
        store = mod_accounts.get_store()
        before = len(store["accounts"])
        merged = mod_accounts.dedupe_store(store)
        mod_accounts.save_store(store)
    print(mod_core.green("✓ 完成") + f"：合并 {len(merged)} 条，账号 {before} → {len(store['accounts'])}")
    for keep_id, removed_id in merged:
        print(mod_core.dim(f"  保留 {keep_id[:20]} ← 合并 {removed_id[:20]}"))
    return 0



def cmd_remove(args) -> int:
    with mod_util.file_lock():
        store = mod_accounts.get_store()
        target = mod_credentials.resolve_account(store, args.account)
        label = mod_accounts.account_label(target)
        if not args.yes:
            print(f"要删除 {label}？(y/N) ", end="", flush=True)
            answer = sys.stdin.readline().strip().lower()
            if answer not in ("y", "yes"):
                print("已取消")
                return 1
        store["accounts"].pop(target["id"], None)
        if store.get("active") == target["id"]:
            store["active"] = None
        mod_accounts.save_store(store)
    print(mod_core.green("✓ 已删除 ") + label + mod_core.dim("  (不影响 agy 当前登录)"))
    return 0



def ui_alive(host: str, port: int) -> bool:
    """后端存活探测：只能走公开的 /healthz。

    /api/* 从 0.11.0 起要求会话令牌，用它探测会把「正在运行」误判成「没起来」，
    进而让 `agy-switch app` 重复起服务、失败后报「后端没起来」。
    """
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/healthz", timeout=1.5) as resp:
            if resp.status != 200:
                return False
            data = json.loads(resp.read() or b"{}")
            return bool(data.get("ok"))
    except Exception:
        return False
