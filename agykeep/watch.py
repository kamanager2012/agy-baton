"""agy 日志观察与运维命令。

合规改造后这里不再包含「额度耗尽自动切号 / 账号轮换」：官方 Antigravity
Terms 与 CLI 维护者明确把自动化账号轮换列为禁止行为。`watch` 只做本机日志
提示，不写凭据、不切账号；用户必须自己执行 `agykeep use` 手动切换。
"""
from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
import time

from . import accounts as mod_accounts
from . import calls as mod_calls
from . import core as mod_core
from . import credentials as mod_credentials
from . import quota as mod_quota
from . import state as mod_state
from . import switch as mod_switch
from . import usage_hours as mod_usage_hours
from . import util as mod_util


def watch_log_tail(paths, offsets: dict) -> list:
    """读日志新增内容，返回额度耗尽的命中行（只读，不触发任何动作）。"""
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


def cmd_watch(args) -> int:
    """只提示额度耗尽，不自动切号。"""
    print(mod_core.bold("  观察 agy 日志（只提示，不自动切号）") + mod_core.dim("  (Ctrl-C 停止)"))
    print(mod_core.dim("  额度耗尽后请手动执行 `agykeep use <账号>` 切换。"))
    print(mod_core.dim("  日志目录: " + str(mod_state.LOG_DIR)))
    offsets: dict = {}
    for path in mod_calls._log_files():
        try:
            offsets[str(path)] = path.stat().st_size
        except OSError:
            pass
    total = 0
    while True:
        hits = watch_log_tail(mod_calls._log_files(), offsets)
        if hits:
            total += len(hits)
            print(mod_core.yellow("  [%s] 额度耗尽提示 %d 条" % (
                time.strftime("%H:%M:%S"), len(hits))))
            for line in hits[-3:]:
                print(mod_core.dim("    " + line[:160]))
        if getattr(args, "once", False):
            print(mod_core.dim("  --once：本轮结束，累计命中 %d 条" % total))
            return 0
        time.sleep(max(1.0, float(getattr(args, "interval", 30.0) or 30.0)))


def cmd_tmux(args) -> int:
    """在 tmux 里启动 agy —— 以后切号可以「原窗口一键重启续接」。"""
    if not shutil.which("tmux"):
        raise SystemExit("没装 tmux：sudo apt install tmux")
    resume = ["--conversation", args.conversation] if args.conversation else ["--continue"]
    session = str(args.session or "agy")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", session):
        raise SystemExit("tmux 会话名只能包含字母、数字、点、下划线、连字符")
    from . import conversations as mod_conversations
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
        return r
    print(mod_core.green(f"✓ 已在 tmux 会话 {session} 里启动 agy"))
    print(mod_core.dim(f"  进入: tmux attach -t {session}"))
    print()
    print(mod_core.bold("  以后切换账号就是原窗口一键："))
    print("    " + mod_core.cyan("agykeep use <账号> --restart"))
    print(mod_core.dim("    （tmux 里的 agy 会在同一窗口用新账号重启并续接当前对话）"))
    return r


def cmd_doctor(_args) -> int:
    print()
    print(mod_core.bold("  agykeep 自检"))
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
        quotas = mod_quota.cached_quotas(store)
        missing = [mod_accounts.account_email(a) for a in store["accounts"].values()
                   if not quotas.get(a["id"])]
        if missing:
            print(mod_core.dim("  额度缓存          ") + "%d 个账号尚无缓存（手动刷新）" % len(missing))
        else:
            print(mod_core.green("  额度缓存          ") + "全部账号已有缓存")
    print("  额度来源          官方 agy -p /usage（手动触发）")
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
    print(mod_core.green("  自动切号          ") + "已移除（合规要求；请手动 agykeep use）")
    print()
    return 0


def cmd_version(_args) -> int:
    print(f"agykeep {mod_state.VERSION}")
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
