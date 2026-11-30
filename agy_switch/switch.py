"""切换与 live 状态对齐。"""
from __future__ import annotations

import os
import shlex
import subprocess
from pathlib import Path

from . import accounts as mod_accounts
from . import conversations as mod_conversations
from . import core as mod_core
from . import credentials as mod_credentials
from . import import_am as mod_import_am
from . import quota as mod_quota
from . import state as mod_state
from . import update as mod_update
from . import util as mod_util



# ---------------------------------------------------------------- 切换

def switch_to(needle: str, store: dict, *, sync: bool = True, do_refresh: bool = True,
              verbose: bool = True, force: bool = False,
              keyring: bool = True, full_sync: bool = False, restart: bool = False,
              conversation: str = "") -> dict:
    if sync:
        mod_credentials.capture_live(store)
    target = mod_credentials.resolve_account(store, needle)
    if target.get("ineligible_reason") and not force:
        # 不再硬拦：这个标记来自上一次配额检查，可能是过期快照（例如把 free-tier 地区限制
        # 误判成账号封禁）。与 AM 一致——是否真的可用，切换后由 agy 自己报错，用户可再切回。
        warn = ("该账号上次检查显示不可用（" + str(target["ineligible_reason"])[:160] + "），"
                "仍按你的要求切换；若 agy 报错可切回其他账号")
        target["_switch_warning"] = warn
        if verbose:
            print(mod_core.yellow("  注意: " + warn))
    if target.get("agy_eligible") is False:
        why = (target.get("agy_ineligible_code") or target.get("agy_ineligible_reason")
               or "地区不支持")
        w = ("该账号被 Google 标记为 agy 不可用（" + str(why)[:140] +
             "），agy 会提示 not eligible 并拒绝使用")
        prev = str(target.get("_switch_warning") or "")
        target["_switch_warning"] = (prev + "；" + w) if prev else w
        if verbose:
            print(mod_core.yellow("  注意: " + w))
    if target.get("requires_reauth"):
        raise SystemExit(
            f"{mod_accounts.account_label(target)} 需要重新登录（{target.get('reauth_reason') or 'refresh_token 失效'}）\n"
            f"  修复: agy-switch add  (选同一个 Google 账号重新授权)")
    if do_refresh:
        mod_quota.ensure_fresh(store, target)
    cred = target["credential"]
    prev_id = str(store.get("active") or "")      # 供 reconcile 判断「是不是被旧会话写回」
    mod_accounts.write_live_credential(cred)
    store["active"] = target["id"]
    target["last_switched_at"] = int(mod_util.now())
    mod_accounts.save_store(store)

    written_files = [str(mod_state.LIVE_TOKEN)]
    notes: list[str] = []
    if keyring:
        notes.append("钥匙串 " + mod_credentials.keyring_write(cred))
    if full_sync:
        extra = mod_credentials.write_full_sync_files(cred)
        written_files.extend(extra)
        notes.append(f"兼容文件 {len(extra)} 个")

    # 核对：文件凭据必须真的指向目标账号（AM 的 verify_agy_credentials 思路）
    live_now = mod_accounts.read_live_credential()
    expected = mod_credentials.credential_refresh_token(cred)
    verified = bool(expected) and mod_credentials.credential_refresh_token(live_now) == expected

    ring_verified = None
    if keyring:
        ring = mod_credentials.keyring_read()
        if ring is not None:
            ring_verified = bool(expected) and mod_credentials.credential_refresh_token(ring) == expected
            notes.append("钥匙串 " + ("核对 ✓" if ring_verified else "核对 ✗"))
            if not ring_verified:
                prev_warn = str(target.get("_switch_warning") or "")
                extra = "系统钥匙串里的凭据与目标账号不一致（文件已核对通过），agy 读文件不受影响"
                target["_switch_warning"] = (prev_warn + "；" + extra) if prev_warn else extra

    rr = {"killed": 0, "respawned": [], "total": 0}
    if restart:
        rr = mod_credentials.restart_agy_sessions(conversation=conversation)
        if rr["respawned"]:
            how = f"--conversation {conversation}" if conversation else "agy -c"
            notes.append(f"原窗口重启 {len(rr['respawned'])} 个会话（{how} 续接）")
        if rr["killed"]:
            notes.append(f"结束裸终端 agy 会话 {rr['killed']} 个")
        if rr.get("failed"):
            notes.append(f"原地重启失败 {len(rr['failed'])} 个（未另开窗口，可重试）")
        if not rr["respawned"] and not rr["killed"] and not rr.get("failed"):
            notes.append("没有运行中的 agy 会话")

    target["_switch_verified"] = verified
    target["_switch_keyring"] = ring_verified
    target["_switch_files"] = written_files
    target["_switch_restarted"] = rr
    store["last_switch"] = {"id": target["id"], "email": mod_accounts.account_email(target),
                            "ts": int(mod_util.now()), "prev_id": prev_id}
    mod_update._switch_log_append(store, target, prev_id)
    mod_accounts.save_store(store)

    if verbose:
        exp = mod_accounts.account_expiry(target)
        print(mod_core.green(mod_core.cli_tr("✓ 已切换")) + f" → {mod_core.bold(mod_accounts.account_label(target))}"
              + mod_core.dim(mod_core.cli_tr(f"   (access token {mod_util.human_left(exp)}后过期)")))
        print(mod_core.dim(mod_core.cli_tr(f"  写入: {mod_state.LIVE_TOKEN}")))
        for extra in written_files[1:]:
            print(mod_core.dim(f"        {extra}"))
        if notes:
            print(mod_core.dim("        " + " · ".join(notes)))
        print((mod_core.green(mod_core.cli_tr("  核对: ✓ 凭据一致")) if verified else mod_core.red(mod_core.cli_tr("  核对: ✗ 凭据不一致，请重试或重新授权"))))
        if keyring:
            ring_text = "✓" if ring_verified else ("✗ 不一致" if ring_verified is False else "跳过（未找到可用钥匙串工具或读不到）")
            print(mod_core.dim(mod_core.cli_tr("  钥匙串核对: ") + ring_text))
        running = mod_credentials.agy_pids()
        if restart and rr["killed"]:
            print(mod_core.green(mod_core.cli_tr(f"  已结束 {rr['killed']} 个正在跑的 agy 会话")) + mod_core.dim(mod_core.cli_tr("，新开的会话会用新账号")))
        elif running:
            print(mod_core.yellow(mod_core.cli_tr(f"  注意: 还有 {len(running)} 个 agy 会话在跑——它们不仅继续用旧账号，还会在刷新时把旧凭据写回文件、悄悄撤销这次切换（实测会发生）。")))
            print(mod_core.yellow(mod_core.cli_tr("  想立即换号：`--restart`（tmux 会话原窗口续接重启；裸终端在原窗口退出后跑 `agy -c`，同窗口同对话）")))
        else:
            print(mod_core.dim(mod_core.cli_tr("  agy 新开一个会话即生效。")))
    return target



def _cred_matches_account(acct: dict, cred: dict) -> bool:
    """这份凭据是不是属于这个账号：sub > 邮箱 > refresh_token 三级比对。"""
    if not isinstance(acct, dict) or not isinstance(cred, dict):
        return False
    claims = mod_accounts.account_claims(cred)
    sub = claims.get("sub")
    if sub and acct.get("sub") == sub:
        return True
    email = (claims.get("email") or "").lower()
    if email and (mod_accounts.account_email(acct) or "").lower() == email:
        return True
    rt = mod_credentials.credential_refresh_token(cred)
    return bool(rt) and mod_credentials.credential_refresh_token(acct.get("credential") or {}) == rt



def reconcile_live(store: dict, min_interval: float = 20.0, window: float = 900.0) -> dict | None:
    """旧 agy 会话把旧凭据写回时，自动纠正成切换后的账号。

    只在「live 又变回切换前那个账号」且距上次切换 15 分钟内触发；
    用户手动登录第三个账号属于正常行为，不插手。返回纠正结果或 None。
    """
    t = mod_util.now()
    if t - mod_state._RECONCILE_STATE["checked_at"] < min_interval:
        return None
    mod_state._RECONCILE_STATE["checked_at"] = t
    last = store.get("last_switch") or {}
    active, prev = str(store.get("active") or ""), str(last.get("prev_id") or "")
    if not active or not prev or active == prev:
        return None
    try:
        if t - float(last.get("ts") or 0) > window:
            return None
    except (TypeError, ValueError):
        return None
    target = store["accounts"].get(active)
    if not target or not target.get("credential"):
        return None
    live = mod_accounts.read_live_credential()
    if not live or _cred_matches_account(target, live):
        return None
    prev_acct = store["accounts"].get(prev)
    if not prev_acct:
        return None
    live_id = None
    try:
        live_id, _ = mod_accounts.find_account(store, live)
    except Exception as exc:
        mod_conversations._note_error("reconcile_find", exc)
    if live_id is None and _cred_matches_account(prev_acct, live):
        live_id = prev
    if live_id is None:
        # 凭据里没有 id_token、refresh_token 又被轮换过：用 userinfo 认一次（每个切换周期只探一次）
        stamp = str(last.get("ts"))
        if mod_state._RECONCILE_STATE.get("probed_for") != stamp:
            mod_state._RECONCILE_STATE["probed_for"] = stamp
            try:
                info = mod_accounts.fetch_userinfo(live, timeout=6)
            except Exception as exc:
                mod_conversations._note_error("reconcile_probe", exc)
                info = {}
            email = str(info.get("email") or "").lower()
            sub_id = str(info.get("sub") or "")
            for aid, acct in store["accounts"].items():
                if (sub_id and acct.get("sub") == sub_id) or (
                        email and (mod_accounts.account_email(acct) or "").lower() == email):
                    live_id = aid
                    break
    if live_id != prev:
        return None
    mod_accounts.write_live_credential(target["credential"])
    mod_conversations.audit_log("reconcile", active=mod_accounts.account_email(target), was=str(last.get("email") or ""))
    try:
        mod_import_am.notify_if_enabled(store, "切换被旧会话撤销，已自动纠正",
                          "已把凭据改回 " + mod_accounts.account_email(target) + "；建议重启正在跑的 agy",
                          tag="reconcile:%s:%s" % (active, last.get("ts")))
    except Exception:
        pass
    return {"restored": active, "reverted_to": prev}



AGY_BASENAMES = frozenset({"agy", "antigravity"})


def _cmdline_is_agy(raw: bytes, pid: int | str = "") -> bool:
    """判断 /proc/<pid>/cmdline 是否真的是 agy。

    旧实现用 `(^|\\s|/)(agy|antigravity)(\\s|$)` 匹配整条 cmdline，
    `vim agy`、`tail /var/log/agy`、`python agy` 都会被当成 agy；手动
    「重启 agy 会话」会对这些 PID 直接 SIGTERM/SIGKILL。这里只认 argv[0]
    的 basename 精确等于 agy/antigravity，再用 /proc/<pid>/exe 兜底
    （处理 argv[0] 被改成别名、但仍执行同一二进制的情况）。
    """
    argv0 = raw.split(b"\x00", 1)[0].decode("utf-8", "replace").strip()
    if argv0 and os.path.basename(argv0) in AGY_BASENAMES:
        return True
    if pid:
        try:
            exe = os.readlink(f"/proc/{pid}/exe")
        except OSError:
            return False
        return os.path.basename(exe) in AGY_BASENAMES
    return False


def _ps_agy_processes() -> list[str]:
    """无 /proc 时（如 macOS）通过 ps 枚举当前用户的 agy 进程。"""
    pids: list[str] = []
    try:
        r = subprocess.run(
            ["ps", "-u", str(os.getuid()), "-o", "pid=,command="],
            capture_output=True, text=True, timeout=5)
    except Exception:
        return pids
    if r.returncode != 0:
        return pids
    self_pid = os.getpid()
    for line in (r.stdout or "").splitlines():
        raw = line.strip()
        if not raw:
            continue
        parts = raw.split(None, 1)
        if len(parts) < 2 or not parts[0].isdigit():
            continue
        pid = int(parts[0])
        if pid == self_pid:
            continue
        cmd = parts[1].strip()
        try:
            exe = shlex.split(cmd)[0]
        except ValueError:
            exe = cmd.split()[0]
        if os.path.basename(exe) not in AGY_BASENAMES:
            continue
        pids.append(f"{pid}: {cmd[:90]}")
    return pids


def agy_running() -> list[str]:
    pids = []
    try:
        for entry in os.listdir("/proc"):
            if not entry.isdigit():
                continue
            try:
                if Path(f"/proc/{entry}").stat().st_uid != os.getuid():
                    continue
                raw = Path(f"/proc/{entry}/cmdline").read_bytes()
            except OSError:
                continue
            if not _cmdline_is_agy(raw, entry):
                continue
            cmdline = raw.replace(b"\x00", b" ").decode("utf-8", "replace").strip()
            pids.append(f"{entry}: {cmdline[:90]}")
    except OSError:
        return _ps_agy_processes()
    return pids
