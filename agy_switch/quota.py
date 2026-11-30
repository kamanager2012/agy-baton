"""凭据续期、版本探测与额度获取。"""
from __future__ import annotations

import concurrent.futures
import copy
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import threading
from pathlib import Path

from . import accounts as mod_accounts
from . import conversations as mod_conversations
from . import credentials as mod_credentials
from . import net as mod_net
from . import oauth as mod_oauth
from . import state as mod_state
from . import util as mod_util



# ---------------------------------------------------------------- refresh / quota

def refresh_credential(cred: dict) -> dict:
    tok = cred.get("token") or {}
    refresh_token = tok.get("refresh_token")
    if not refresh_token:
        raise mod_oauth.ReauthNeeded("没有 refresh_token，需要重新登录")
    status, body = mod_net.http_json(mod_state.TOKEN_ENDPOINT, form={
        "client_id": mod_state.CLIENT_ID,
        "client_secret": mod_state.CLIENT_SECRET,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    }, timeout=mod_state.REFRESH_TIMEOUT)
    if status != 200:
        msg = mod_net.error_message(body)
        if "invalid_grant" in json.dumps(body) or status in (400, 401):
            raise mod_oauth.ReauthNeeded(f"refresh_token 已失效（{msg}），需要重新登录")
        raise RuntimeError(f"续期失败: {msg}")
    tok["access_token"] = body["access_token"]
    tok["token_type"] = body.get("token_type") or "Bearer"
    expires_in = int(body.get("expires_in") or 3600)
    tok["expires_in"] = expires_in
    tok["expiry"] = mod_util.rfc3339(mod_util.now() + expires_in)
    if body.get("refresh_token"):
        tok["refresh_token"] = body["refresh_token"]
    cred["token"] = tok
    if body.get("id_token"):
        claims = mod_util.decode_jwt(body["id_token"])
        if claims.get("email"):
            cred["id_token_email"] = claims["email"]
    return cred



def prewarm_credential(store: dict, account: str) -> None:
    """进入写事务之前先把 access token 续好。

    续期是网络操作（最长 REFRESH_TIMEOUT），必须发生在全局文件锁之外：否则
    Google 一慢，所有 CLI/UI 的写操作都会跟着卡住（隔离实测可阻塞数秒到 25s）。
    失败不抛：真正切换时 ensure_fresh 还会再试一次。
    """
    try:
        target = mod_credentials.resolve_account(store, account)
    except BaseException:
        return
    exp = mod_accounts.account_expiry(target)
    if not exp or exp - mod_util.now() > mod_state.REFRESH_MARGIN:
        return
    try:
        ensure_fresh(store, target)
    except BaseException:
        pass



_REFRESH_LOCKS: dict[str, threading.Lock] = {}
_REFRESH_LOCKS_GUARD = threading.Lock()
_TOKEN_COMPARE_KEYS = ("access_token", "refresh_token", "expiry", "expiry_time", "token_type")


def _refresh_lock_for(aid: str) -> threading.Lock:
    """同一账号的续期在进程内单飞：quota 线程池/资格检查/prewarm 同时续期时只打一次 Google。"""
    key = str(aid or "")
    with _REFRESH_LOCKS_GUARD:
        lock = _REFRESH_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _REFRESH_LOCKS[key] = lock
        return lock


def _token_view(cred: dict | None) -> dict:
    return ((cred or {}).get("token") or {})


def _credential_advanced(current: dict | None, base: dict | None) -> bool:
    """磁盘上的凭据是否已被另一个进程刷新成了更新的有效凭据。

    跨进程（serve/watch/CLI 同时续期）没有 in-process 单飞锁；如果另一个进程
    已经拿到新 token，本进程再拿旧 refresh_token 去刷新可能得到 invalid_grant，
    绝不能因此把健康账号标成 requires_reauth，也不能把旧凭据覆盖回去。
    """
    cur_tok, base_tok = _token_view(current), _token_view(base)
    if not cur_tok or not base_tok:
        return False
    if str(cur_tok.get("refresh_token") or "") != str(base_tok.get("refresh_token") or ""):
        return True
    changed = any(cur_tok.get(k) != base_tok.get(k)
                  for k in ("access_token", "expiry", "expiry_time", "token_type"))
    if not changed:
        return False
    exp = mod_util.parse_ts(cur_tok.get("expiry") or cur_tok.get("expiry_time"))
    return not exp or exp > mod_util.now()


def _merge_fresh_credential(acct: dict, aid: str, cred: dict,
                            base_cred: dict) -> tuple[dict, bool]:
    """把新凭据合并进磁盘上的最新账号库，而不是把手里可能过期的整份 store 写回。

    返回 ``(最新凭据, 是否复用了别的进程刚写入的凭据)``。
    """
    with mod_util.file_lock():
        fresh = mod_accounts.load_store()
        real = (fresh.get("accounts") or {}).get(aid)
        if real:
            real_cred = real.get("credential") or {}
            if _credential_advanced(real_cred, base_cred):
                # 另一个进程/线程已经续期成功：复用它的凭据，不覆盖它。
                mod_accounts.merge_credential(acct, real_cred)
                acct["requires_reauth"] = bool(real.get("requires_reauth"))
                if not acct["requires_reauth"]:
                    acct.pop("reauth_reason", None)
                return real_cred, True
            mod_accounts.merge_credential(real, cred)
            real["requires_reauth"] = False
            real.pop("reauth_reason", None)
            real["last_refreshed_at"] = int(mod_util.now())
            mod_accounts.save_store(fresh)
            mod_accounts.merge_credential(acct, (real.get("credential") or cred))
            acct["requires_reauth"] = False
            acct.pop("reauth_reason", None)
            acct["last_refreshed_at"] = real["last_refreshed_at"]
        else:
            # 账号在续期期间被删除：不要把已删除的账号写回，只更新调用方手里的副本
            mod_accounts.merge_credential(acct, cred)
            acct["requires_reauth"] = False
            acct.pop("reauth_reason", None)
    return cred, False


def _mark_reauth(acct: dict, aid: str, exc: BaseException,
                 base_cred: dict) -> dict | None:
    """标记需要重新登录；若磁盘凭据已被别的进程刷新，则返回新凭据而不是误标。"""
    msg = str(exc)
    with mod_util.file_lock():
        fresh = mod_accounts.load_store()
        real = (fresh.get("accounts") or {}).get(aid)
        if real:
            real_cred = real.get("credential") or {}
            if _credential_advanced(real_cred, base_cred):
                mod_accounts.merge_credential(acct, real_cred)
                acct["requires_reauth"] = bool(real.get("requires_reauth"))
                if not acct["requires_reauth"]:
                    acct.pop("reauth_reason", None)
                return real_cred
            real["requires_reauth"] = True
            real["reauth_reason"] = msg
            mod_accounts.save_store(fresh)
    acct["requires_reauth"] = True
    acct["reauth_reason"] = msg
    return None


def _refresh_and_merge(store: dict, acct: dict) -> dict:
    aid = str(acct.get("id") or "")
    base_cred = copy.deepcopy(acct.get("credential") or {})
    cred = copy.deepcopy(base_cred)
    try:
        cred = refresh_credential(cred)
    except mod_oauth.ReauthNeeded as exc:
        latest = _mark_reauth(acct, aid, exc, base_cred)
        if latest is not None:
            return latest
        raise
    latest, _reused = _merge_fresh_credential(acct, aid, cred, base_cred)
    return latest


def _latest_account(aid: str) -> dict | None:
    try:
        return (mod_accounts.load_store().get("accounts") or {}).get(aid)
    except Exception:
        return None


def ensure_fresh(store: dict, acct: dict, margin: int = mod_state.REFRESH_MARGIN) -> dict:
    """保证账号的 access token 可用；返回最新凭据。

    后台/资格检查/prewarm 路径都在全局锁之外续期，避免网络 I/O 冻住所有写操作，
    并让同一账号的续期在进程内单飞，避免 quota 线程池、资格检查和 prewarm
    各刷新一次、互相覆盖。
    如果调用方已经持有全局锁（switch_to 的事务路径），就不再拿 per-account 锁，
    直接续期并只合并字段——否则「持全局锁等 per-account 锁」和「持 per-account
    锁等全局锁」会互相死锁。该路径是旧版 switch 的兼容回退，正常入口都会先
    prewarm；仍可能把一次续期网络请求带进锁内，这是已知的剩余边界。
    """
    exp = mod_accounts.account_expiry(acct)
    if exp and exp - mod_util.now() > margin:
        return acct["credential"]
    aid = str(acct.get("id") or "")
    if getattr(mod_state._LOCK_STATE, "depth", 0) > 0:
        return _refresh_and_merge(store, acct)
    with _refresh_lock_for(aid):
        # 等锁期间别的线程可能已经续好了；以磁盘上的最新凭据为准再判一次。
        latest = _latest_account(aid) or acct
        exp = mod_accounts.account_expiry(latest)
        if exp and exp - mod_util.now() > margin:
            if latest is not acct:
                mod_accounts.merge_credential(acct, latest.get("credential") or {})
            return acct["credential"]
        target = latest if latest is not acct else acct
        cred = _refresh_and_merge(store, target)
        if target is not acct:
            mod_accounts.merge_credential(acct, cred)
            acct["requires_reauth"] = False
            acct.pop("reauth_reason", None)
        return cred



_AGY_VERSION_TTL = 6 * 3600


def _launcher_target(path: Path) -> Path | None:
    """若 path 是 shell 启动器（如 agy 的 141 字节 wrapper），返回它 exec 的实体。

    只解析简单 `exec /abs/path ...`；解析失败就返回 None，仍保留启动器本身。
    """
    try:
        if path.stat().st_size > 65536:
            return None
        text = path.read_text("utf-8", errors="replace")
    except OSError:
        return None
    if not text.startswith("#!"):
        return None
    for line in text.splitlines():
        parts = line.strip().split()
        if not parts or parts[0] != "exec":
            continue
        for token in parts[1:]:
            if token.startswith("-") or token.startswith("$") or token.startswith('"$'):
                continue
            target = Path(token)
            if target.is_absolute() and target.exists():
                return target
            break
    return None


def _agy_binary_candidates() -> list[Path]:
    seen = set()
    out = []

    def add(path) -> None:
        if not path:
            return
        p = Path(path)
        if not p.exists() or str(p) in seen:
            return
        seen.add(str(p))
        out.append(p)

    for path in (shutil.which("agy"),
                 str(mod_state.HOME / ".local" / "bin" / "agy"),
                 str(mod_state.HOME / ".local" / "libexec" / "agy" / "agy"),
                 "/usr/local/bin/agy"):
        add(path)
        if path:
            add(_launcher_target(Path(path)))
    return out


def agy_version() -> str:
    """探测 agy 版本，缓存 6 小时；二进制更新后即使 TTL 未到也立即失效。"""
    static = mod_state.CACHE_DIR / "agy-version"
    binaries = _agy_binary_candidates()
    cached = ""
    fresh = False
    try:
        st = static.stat()
        try:
            cached = static.read_text("utf-8").strip()
        except (OSError, UnicodeDecodeError):
            cached = ""
        fresh = bool(cached) and (time.time() - st.st_mtime < _AGY_VERSION_TTL)
        if fresh:
            for binary in binaries:
                try:
                    if st.st_mtime < binary.stat().st_mtime:
                        fresh = False
                        break
                except OSError:
                    continue
        if fresh:
            return cached
    except OSError:
        pass
    for binary in binaries:
        try:
            out = subprocess.run([str(binary), "--version"], capture_output=True,
                                 text=True, timeout=20)
            text = (out.stdout or out.stderr).strip().splitlines()
            if not text:
                continue
            ver = text[0].strip().lstrip("v")
            if not re.fullmatch(r"\d+(\.\d+)+", ver):
                continue
            try:
                mod_state.CACHE_DIR.mkdir(parents=True, exist_ok=True)
                tmp = static.with_suffix(".tmp")
                tmp.write_text(ver, "utf-8")
                os.replace(tmp, static)
            except OSError:
                pass
            return ver
        except Exception:
            continue
    # 旧缓存比硬编码兜底更接近真实版本；探测失败时保留它。
    return cached or "1.5.14"



def user_agent() -> str:
    return f"agy-switch/{mod_state.VERSION} (antigravity/cli/{agy_version()})"



def _quota_family(group_name: str, index: int) -> tuple:
    """额度家族归类（移植自 tokdash _normalize_antigravity_quota_summary）。"""
    low = (group_name or "").lower()
    if "gemini" in low:
        return "Gemini", 0
    if "claude" in low or "gpt" in low or "third" in low:
        return "Claude/GPT", 1
    return group_name or f"Group {index + 1}", 2 + index



def _quota_cadence(bucket_id: str, display_name: str, window=None) -> tuple:
    """额度窗口周期归类：5h(300 分钟) / 周(10080 分钟) / 其他。

    优先用 API 返回的 window 字段（"5h" / "weekly"）——Ultra 档位的 bucketId
    与 Pro 不同，靠 id 关键字猜会漏判成「其他」。
    """
    win = str(window or "").strip().lower().replace("_", "-")
    if win in ("5h", "5-hour", "five-hour", "fivehour", "session"):
        return "5h", 300, 0
    if win in ("weekly", "week", "7d", "7-day"):
        return "周", 10080, 1
    text = (str(bucket_id or "") + " " + str(display_name or "")).lower()
    norm = text.replace("_", "-")
    if any(m in norm for m in ("5h", "5-hour", "five hour", "five-hour", "session")):
        return "5h", 300, 0
    if any(m in norm for m in ("weekly", "week", "7d")):
        return "周", 10080, 1
    return (display_name or bucket_id or "其他"), None, 2



def _bucket_label(bucket_id: str, group_name: str, display_name: str, cadence: str) -> str:
    """已知 bucket 用固定中文名；未知的（Ultra/新档位）按「分组名 + 周期」推导。"""
    if bucket_id in mod_state._BUCKET_LABELS:
        return mod_state._BUCKET_LABELS[bucket_id][0]
    cad = {"5h": "5 小时", "周": "每周"}.get(cadence, "")
    low = (group_name or "").lower()
    if "argon" in low:
        prefix = "Argon"
    elif "carbon" in low:
        prefix = "Carbon"
    elif "claude" in low or "gpt" in low or "third" in low:
        prefix = "Claude/GPT"
    elif "gemini" in low:
        prefix = "Gemini"
    else:
        prefix = group_name or "额度"
    if cad:
        return f"{prefix} {cad}"
    return display_name or prefix



def _quota_window(bucket_id: str, label: str, group_name: str, group_index: int,
                  bucket_index: int, remaining, reset, description, window) -> dict:
    """构造与 tokdash `_provider_window` 对齐的窗口结构（含 used_pct / usage_known）。"""
    family, family_order = _quota_family(group_name, group_index)
    cadence, minutes, cadence_order = _quota_cadence(bucket_id, label, window)
    used_pct = None if remaining is None else round((1.0 - remaining) * 100, 1)
    short = (label.replace("每周", "周").replace("5 小时", "5h")
             if label else f"{family} {cadence}")
    return {
        "id": bucket_id,
        "label": label,
        "title": label or f"{family} {cadence}",
        "short": short,
        "family": family,
        "cadence": cadence,
        "used_pct": used_pct,
        "remaining": remaining,
        "remaining_pct": None if remaining is None else round(remaining * 100, 1),
        "usage_known": remaining is not None,
        "window_minutes": minutes,
        "reset": reset,
        "description": description,
        "window": window,
        "family_order": family_order,
        "cadence_order": cadence_order,
        "bucket_order": bucket_index,
    }



def _group_models(description: str) -> list:
    """从 group.description 里抠出模型清单（"Models within this group: A, B, C"）。"""
    text = str(description or "")
    m = re.search(r"models within this group\s*[:：]\s*(.+)$", text, re.I | re.S)
    if not m:
        return []
    raw = m.group(1).strip().rstrip("。.")
    return [part.strip() for part in re.split(r"[,，、]", raw) if part.strip()]



def model_label(model: str) -> str:
    """模型 id → 友好名；未知的做保守美化，保留原始 id 可追溯。"""
    raw = str(model or "").strip()
    if not raw:
        return "未知模型"
    if raw in mod_state.MODEL_LABELS:
        return mod_state.MODEL_LABELS[raw]
    low = raw.lower()
    for suffix, cn in (("-xhigh", " (XHigh)"), ("-high", " (High)"),
                       ("-medium", " (Medium)"), ("-low", " (Low)")):
        if low.endswith(suffix):
            base = raw[: -len(suffix)]
            return mod_state.MODEL_LABELS.get(base, base.replace("-", " ").title()) + cn
    return raw.replace("-", " ").replace("_", " ").title()



def normalize_subscription_tier(tier) -> str:
    """订阅档位归一（对齐 AM normalize_subscription_tier，含 Ultra 内部代号 helium）。"""
    low = str(tier or "").strip().lower()
    if not low:
        return ""
    if "ultra" in low or "helium" in low:
        return "ultra"
    if "free" in low or "starter" in low:
        return "free"
    if "pro" in low or "premium" in low or "advanced" in low:
        return "pro"
    if ("enterprise" in low or "standard" in low or "business" in low
            or low.startswith("gcp_") or "vertex" in low):
        return "enterprise"
    return ""



def tier_priority(tier) -> int:
    """档位优先级（对齐 AM models::quota::tier_priority；数值越小档位越高）。

    机器码证据：antigravity_tools 函数 @0x1bf7540（189 字节，objdump 反汇编）
      len==5  逐字节比较 "ULTR"+'A'      -> 0
      len==3  逐字节比较 "PR"+'O'        -> 1
      len==10 逐字节比较 "ENTERPRIS"+"SE" -> 1
      其余（含 free / 未知）             -> 2
    输入先转大写再按长度分流比较，所以这里保持同样的语义。
    """
    t = str(tier or "").strip().upper()
    if t == "ULTRA":
        return 0
    if t in ("PRO", "ENTERPRISE"):
        return 1
    return 2



def quota_tier_kind(plan_name, tier_id) -> str:
    """档位判定：优先用 loadCodeAssist 回填的权威 tier，其次套餐名。

    ⚠️ 不要用模型列表推断档位——实测 fetchAvailableModels 对免费号与 Pro 号
    返回相同全量目录（AM 踩过这个坑），会把所有免费号判成 Pro。
    """
    for candidate in (tier_id, plan_name):
        kind = normalize_subscription_tier(candidate)
        if kind:
            return kind
    return "free"



def parse_quota(summary: dict, plan: dict | None) -> dict:
    groups = []
    for gi, group in enumerate(summary.get("groups") or []):
        gname = group.get("displayName") or ""
        gdesc = group.get("description") or ""
        models = _group_models(gdesc)
        buckets = []
        for bi, b in enumerate(group.get("buckets") or []):
            bid = b.get("bucketId") or ""
            api_window = b.get("window")
            cad_preview, _, _ = _quota_cadence(bid, b.get("displayName") or "", api_window)
            label = _bucket_label(bid, gname, b.get("displayName") or "", cad_preview)
            order = mod_state._BUCKET_LABELS.get(bid, ("", 99))[1]
            frac = b.get("remainingFraction")
            remaining = None if frac is None else max(0.0, min(1.0, float(frac)))
            row = _quota_window(bid, label, gname, gi, bi, remaining,
                                b.get("resetTime"), b.get("description"), b.get("window"))
            row["order"] = order
            # disabled = 该项当前不适用（例如周额度用尽时 5 小时额度停用），
            # 此时 remainingFraction 常为 1，直接当剩余显示会误导
            if b.get("disabled") is True:
                row["disabled"] = True
                row["disabled_reason"] = b.get("description") or ""
                row["remaining"] = None
                row["remaining_pct"] = None
                row["used_pct"] = None
                row["usage_known"] = False
            buckets.append(row)
        buckets.sort(key=lambda x: (x["cadence_order"], x["order"], x["bucket_order"]))
        if buckets:
            groups.append({
                "name": gname,
                "family": buckets[0]["family"],
                "family_order": buckets[0]["family_order"],
                "description": gdesc,
                "models": models,
                "buckets": buckets,
            })
    groups.sort(key=lambda g: (g["family_order"],
                               min([b["order"] for b in g["buckets"]] or [99])))

    plan_name = None
    tier_id = None
    if plan:
        paid = plan.get("paidTier") or {}
        current = plan.get("currentTier") or {}
        plan_name = paid.get("name") or current.get("name")
        # 与 AM 一致的优先级链：paidTier.id → paidTier.name → currentTier.id →
        # currentTier.name → allowedTiers 里的 free-tier / isDefault
        # 与 AM 一致的候选顺序：paidTier.id → name → currentTier.id → name → allowedTiers 默认档；
        # 多个候选同时存在时按 tier_priority 择优（数值小者档位高），而不是盲取第一个。
        cands = [paid.get("id"), paid.get("name"),
                 current.get("id"), current.get("name")]
        for t in plan.get("allowedTiers") or []:
            if (t or {}).get("id") == "free-tier" or (t or {}).get("isDefault"):
                cands.append((t or {}).get("id") or (t or {}).get("name"))
        cands = [str(c) for c in cands if c]
        tier_id = (min(cands, key=lambda c: tier_priority(normalize_subscription_tier(c)))
                   if cands else "free-tier")
    else:
        tier_id = "free-tier"
    has_5h = any(b.get("cadence") == "5h"
                 for g in groups for b in g.get("buckets") or [])
    return {
        "groups": groups,
        "plan": plan_name,
        "tier": tier_id,
        "tier_kind": quota_tier_kind(plan_name, tier_id),
        "tier_priority": tier_priority(normalize_subscription_tier(tier_id)),
        "has_5h": has_5h,
        "note": summary.get("description") or "",
    }



def _merge_eligibility_flags(updates: dict[str, dict]) -> None:
    """把逐账号资格结果合并进磁盘上的最新账号库（只改标记，不覆盖并发新增/删除）。"""
    if not updates:
        return
    with mod_accounts.store_txn() as fresh:
        for aid, flags in updates.items():
            real = (fresh.get("accounts") or {}).get(aid)
            if not real:
                continue
            if "agy_check_error" in flags:
                real["agy_check_error"] = flags["agy_check_error"]
            else:
                real.pop("agy_check_error", None)
                real.update(flags)


def check_agy_eligibility(store: dict) -> dict:
    """逐个账号只调 loadCodeAssist 判定 agy 资格，并持久化；不碰额度/推理接口。

    网络调用必须在全局写锁之外：ensure_fresh 最长 12s、loadCodeAssist 最长 25s，
    6 个账号串行就是几分钟；旧实现把整个循环包在 store_txn 里，会冻住所有
    切号/设置/刷新写入，连 /api/state 轮询也跟着卡死。
    """
    checked: list[str] = []
    blocked: list[dict] = []
    failed: list[str] = []
    updates: dict[str, dict] = {}
    for acct in list(store["accounts"].values()):
        email = mod_accounts.account_email(acct)
        aid = str(acct.get("id") or "")
        try:
            cred = ensure_fresh(store, acct)
            token = ((cred.get("token") or {}).get("access_token")) or ""
            if not token:
                raise RuntimeError("没有 access_token")
            status, plan = mod_net.http_json(f"{mod_state.API_BASE}:loadCodeAssist",
                                     {"metadata": {"ideType": "ANTIGRAVITY"}},
                                     token=token, ua=user_agent())
            if status != 200:
                raise RuntimeError(mod_net.error_message(plan))
            elig = agy_eligibility_from_plan(plan)
        except Exception as exc:
            failed.append(email)
            flags = {"agy_check_error": str(exc)[:160]}
            acct["agy_check_error"] = flags["agy_check_error"]
            updates[aid] = flags
            continue
        flags = {"agy_eligible": elig["eligible"],
                 "agy_ineligible_code": elig["code"],
                 "agy_ineligible_reason": elig["reason"],
                 "agy_checked_at": int(mod_util.now())}
        acct.pop("agy_check_error", None)
        acct.update(flags)
        updates[aid] = flags
        checked.append(email)
        if not elig["eligible"]:
            blocked.append({"email": email, "code": elig["code"], "reason": elig["reason"]})
    _merge_eligibility_flags(updates)
    return {"ok": True, "checked": len(checked), "blocked": blocked, "failed": failed}



def agy_eligibility_from_plan(plan: dict | None) -> dict:
    """agy 客户端资格：loadCodeAssist.ineligibleTiers 非空时，agy 会判定账号不合格，
    弹出 "This account is not eligible for Antigravity." 并拒绝使用（acct-e 实测）。

    注意：这和「额度接口是否 200」是两回事 —— acct-e 额度 200、Pro 四池 100%，
    仍被 agy 拦。返回 {"eligible": bool, "code": str, "reason": str}。
    """
    tiers = [t for t in (plan or {}).get("ineligibleTiers") or [] if t]
    if not tiers:
        return {"eligible": True, "code": "", "reason": ""}
    loc = next((t for t in tiers
                if "UNSUPPORTED_LOCATION" in (t.get("reasonCode") or "").upper()), None)
    t0 = loc or tiers[0]
    code = (t0.get("reasonCode") or t0.get("tierId") or "").strip()
    reason = (t0.get("reasonMessage") or "").split("\n")[0].strip() or code
    return {"eligible": False, "code": code, "reason": reason}



def _persist_quota_flags(store: dict, acct: dict, flags: dict, persist: bool) -> None:
    """把额度探测得到的可用性标记写回账号库。

    不能整份 save_store(store)：这是额度线程手里的快照，整份写回会覆盖另一个
    进程刚新增/修改的账号（隔离实测会丢号）。persist=True 时在事务里只合并
    这几个字段；临时/测试用的 store 只改内存，绝不碰真实账号库。
    """
    acct.update(flags)
    for key in ("ineligible_reason", "ineligible_code", "ineligible_url"):
        acct.pop(key, None)
    if not persist:
        return
    aid = acct.get("id")
    with mod_accounts.store_txn() as fresh:
        real = (fresh.get("accounts") or {}).get(aid)
        if not real:
            return
        real.update(flags)
        for key in ("ineligible_reason", "ineligible_code", "ineligible_url"):
            real.pop(key, None)



def _persist_ineligible_flags(store: dict, acct: dict, flags: dict, persist: bool) -> None:
    """只把 403/验证相关的字段合并进最新账号库，不整份写回额度线程的旧快照。"""
    acct.update(flags)
    if not persist:
        return
    aid = acct.get("id")
    with mod_accounts.store_txn() as fresh:
        real = (fresh.get("accounts") or {}).get(aid)
        if not real:
            return
        for key, value in flags.items():
            if value:
                real[key] = value


def fetch_quota(store: dict, acct: dict, persist: bool = False) -> dict:
    try:
        cred = ensure_fresh(store, acct)
    except mod_oauth.ReauthNeeded as exc:
        return {"error": str(exc), "groups": [], "plan": None, "tier": None, "requires_reauth": True}
    token = (cred.get("token") or {}).get("access_token")
    if not token:
        return {"error": "没有 access_token", "groups": [], "plan": None, "tier": None}

    def call(method: str, payload: dict):
        return mod_net.http_json(f"{mod_state.API_BASE}:{method}", payload, token=token, ua=user_agent())

    status, summary = call("retrieveUserQuotaSummary", {})
    if status == 401:
        try:
            cred = ensure_fresh(store, acct, margin=10 ** 9)
        except mod_oauth.ReauthNeeded as exc:
            return {"error": str(exc), "groups": [], "plan": None, "tier": None, "requires_reauth": True}
        token = cred["token"]["access_token"]
        status, summary = call("retrieveUserQuotaSummary", {})
    if status != 200:
        msg = mod_net.error_message(summary)
        if status == 403:
            # 403 的 body 只有一句 "Verify your account to continue."，
            # 结构化原因（reasonCode / 验证链接）在 loadCodeAssist 的 ineligibleTiers 里。
            code = url = None
            try:
                c_status, c_data = call("loadCodeAssist", {"metadata": {"ideType": "ANTIGRAVITY"}})
                if c_status == 200:
                    plan_data = c_data or {}
                    tiers = [t for t in plan_data.get("ineligibleTiers") or [] if t]
                    # 只有人机验证是「用户可操作」的原因，优先用它给出验证链接；
                    # 其余（地区/免费层下线等）以配额接口的报错为准，避免把
                    # "free-tier 在你所在地区不可用" 误读成整个账号不可用。
                    valid = [t for t in tiers
                             if "VALIDATION_REQUIRED" in (t.get("reasonCode") or "").upper()]
                    t0 = (valid or tiers or [None])[0]
                    if t0:
                        code = (t0.get("reasonCode") or "").strip() or None
                        url = (t0.get("validationUrl") or t0.get("validationUrl") or "").strip() or None
                        if valid:
                            detail = (t0.get("reasonMessage") or t0.get("validationErrorMessage") or msg).strip()
                            msg = (code + "：" if code else "") + detail.split("\n")[0].strip()
                        elif code and code not in msg:
                            msg = msg + "（" + code + "）"
            except Exception:
                pass
            flags = {"ineligible_reason": msg}
            if code:
                flags["ineligible_code"] = code
            if url:
                flags["ineligible_url"] = url
            _persist_ineligible_flags(store, acct, flags, persist)
            return {
                "error": (f"HTTP {status} " if status else "") + msg,
                "groups": [], "plan": None, "tier": None, "ineligible": True,
                "ineligible_code": code, "ineligible_url": url,
            }
        return {
            "error": (f"HTTP {status} " if status else "") + msg,
            "groups": [],
            "plan": None,
            "tier": None,
            "ineligible": status == 403,
        }
    status_plan, plan = call("loadCodeAssist", {"metadata": {"ideType": "ANTIGRAVITY"}})
    if status_plan != 200:
        return {
            "error": (f"HTTP {status_plan} " if status_plan else "") + mod_net.error_message(plan),
            "groups": [],
            "plan": None,
            "tier": None,
        }
    parsed = parse_quota(summary, plan if status_plan == 200 else None)
    # 模型级额度：AM 的 demote_model_scoped_quota 会降权这层，因此只作补充展示。
    try:
        m_status, m_data = call("fetchAvailableModels", {})
        if m_status == 200 and isinstance(m_data, dict):
            mrows = []
            for mid, info in (m_data.get("models") or {}).items():
                qi = (info or {}).get("quotaInfo") or {}
                frac = qi.get("remainingFraction")
                if frac is None:
                    continue
                mrows.append({"model": mid, "label": model_label(mid),
                              "remaining": round(float(frac), 4), "reset": qi.get("resetTime")})
            mrows.sort(key=lambda r: r["remaining"])
            parsed["models"] = mrows
    except Exception as exc:
        parsed["models_error"] = str(exc)[:120]
    parsed["fetched_at"] = int(mod_util.now())
    # 保留原始响应，供 `quota --raw` 核对新档位（Ultra）或字段变更
    parsed["raw"] = {"summary": summary, "codeAssist": plan}
    # 账号可用性以配额接口为准：retrieveUserQuotaSummary 返回 200 且有分组，说明账号有有效许可。
    # loadCodeAssist 的 ineligibleTiers 描述的是「某个 tier（通常是 free-tier）在你所在地区不可用」，
    # 付费账号依然有 paidTier、配额也正常 —— 实测 acct-e 即如此（AM 同样完全忽略该字段）。
    # 因此这里绝不能把它当成账号级封禁；只保留一条排查用的 advisory，并清掉历史遗留标记。
    advisory = [t for t in (plan or {}).get("ineligibleTiers") or [] if t]
    if advisory:
        a0 = advisory[0]
        parsed["ineligible_advisory"] = ((a0.get("reasonCode") or "") + "：" +
            (a0.get("reasonMessage") or "").split("\n")[0].strip()).strip("：")
    elig = agy_eligibility_from_plan(plan)
    parsed["agy_eligible"] = elig["eligible"]
    parsed["agy_ineligible_code"] = elig["code"]
    parsed["agy_ineligible_reason"] = elig["reason"]
    flags = {"agy_eligible": elig["eligible"],
             "agy_ineligible_code": elig["code"],
             "agy_ineligible_reason": elig["reason"],
             "agy_checked_at": int(mod_util.now())}
    dirty = any(acct.get(k) != v for k, v in flags.items())
    dirty = dirty or any(k in acct for k in
                         ("ineligible_reason", "ineligible_code", "ineligible_url"))
    if dirty:
        _persist_quota_flags(store, acct, flags, persist)
    if parsed.get("plan"):
        acct["plan"] = parsed["plan"]
    return parsed



def _quota_cache_ensure_loaded() -> None:
    """进程内缓存为空时，从磁盘补一次（CLI/MCP 进程能直接看到 serve 拉过的额度）。"""
    global _QUOTA_CACHE_LOADED
    with mod_state._quota_lock:
        if mod_state._QUOTA_CACHE_LOADED:
            return
        mod_state._QUOTA_CACHE_LOADED = True
        if mod_state._quota_cache:
            return
        try:
            data = json.loads(mod_state._QUOTA_CACHE_FILE.read_text("utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(data, dict):
            for aid, quota in data.items():
                if isinstance(quota, dict):
                    mod_state._quota_cache.setdefault(aid, quota)



def _quota_cache_save(force: bool = False) -> None:
    """把进程内额度缓存原子写盘。

    旧实现用固定 `.tmp` 名，且节流检查在锁外：额度线程池里两个线程可以同时
    通过检查、同时写同一个临时文件，再各自 os.replace，可能产生半截 JSON。
    现在节流判断和快照复制都在锁内，临时文件用 mkstemp 唯一命名，写满并 fsync
    后再 os.replace；并发写盘互不影响，最坏也是最后一个完整快照生效。
    """
    global _QUOTA_SAVE_TS
    with mod_state._quota_lock:
        if not force and mod_util.now() - mod_state._QUOTA_SAVE_TS < 3:
            return
        mod_state._QUOTA_SAVE_TS = mod_util.now()
        payload = dict(mod_state._quota_cache)
    tmp = ""
    try:
        mod_state._QUOTA_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".quota_cache.", suffix=".tmp",
                                   dir=str(mod_state._QUOTA_CACHE_FILE.parent))
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
                fh.flush()
                os.fsync(fh.fileno())
            os.chmod(tmp, 0o600)
            os.replace(tmp, mod_state._QUOTA_CACHE_FILE)
        finally:
            if tmp and os.path.exists(tmp):
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
    except OSError:
        pass



def quota_for(store: dict, acct: dict, force: bool = False) -> dict:
    aid = acct["id"]
    _quota_cache_ensure_loaded()
    with mod_state._quota_lock:
        cached = mod_state._quota_cache.get(aid)
        fresh = cached and not force and mod_util.now() - cached.get("_ts", 0) < mod_state.QUOTA_TTL
        # 旧版本缓存没有模型级额度字段，命中时视为过期，补偿一次拉取
        stale_schema = cached is not None and "models" not in (cached or {})
        if fresh and not stale_schema:
            return cached
    data = fetch_quota(store, acct, persist=True)
    data["_ts"] = mod_util.now()
    with mod_state._quota_lock:
        mod_state._quota_cache[aid] = data
    _quota_cache_save()
    return data



def quota_all(store: dict, force: bool = False, account_ids=None) -> dict[str, dict]:
    accounts = list(store["accounts"].values())
    if account_ids is not None:
        wanted = set(account_ids)
        accounts = [a for a in accounts if a["id"] in wanted]
    if not accounts:
        return {}
    out: dict[str, dict] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, len(accounts))) as pool:
        futures = {pool.submit(quota_for, store, a, force): a for a in accounts}
        for fut in concurrent.futures.as_completed(futures):
            acct = futures[fut]
            try:
                out[acct["id"]] = fut.result()
            except Exception as exc:
                out[acct["id"]] = {"error": str(exc), "groups": [], "plan": None,
                                   "tier": None, "_ts": mod_util.now()}
    return out



def cached_quotas(store: dict) -> dict:
    """只读额度缓存，不发任何网络请求（进程内没有时读磁盘缓存）。"""
    _quota_cache_ensure_loaded()
    ids = [a["id"] for a in store["accounts"].values()]
    with mod_state._quota_lock:
        return {aid: mod_state._quota_cache[aid] for aid in ids if aid in mod_state._quota_cache}



def quota_stale_ids(store: dict) -> list:
    _quota_cache_ensure_loaded()
    t = mod_util.now()
    with mod_state._quota_lock:
        stale = []
        for acct in store["accounts"].values():
            c = mod_state._quota_cache.get(acct["id"])
            if not c or t - c.get("_ts", 0) >= mod_state.QUOTA_TTL or "models" not in c:
                stale.append(acct["id"])
        return stale



def refresh_quota_in_background() -> bool:
    """后台刷新过期额度，立刻返回。

    /api/state 以前同步拉 7 个账号的额度，冷启动要 10~20 秒，整个界面卡在加载中。
    现在先给缓存（可能过期），刷新交给后台线程，前端 4 秒后再取一次。
    连续失败时按 30s→5min 指数退避，避免接口挂了还跟着 UI 轮询反复打 Google。
    """
    with mod_state._QUOTA_REFRESH_LOCK:
        if mod_state._QUOTA_REFRESH["running"]:
            return True
        if mod_util.now() < float(mod_state._QUOTA_REFRESH["retry_not_before"] or 0.0):
            return False
        if mod_util.now() - mod_state._QUOTA_REFRESH["started_at"] < 5:
            return False
        mod_state._QUOTA_REFRESH["running"] = True
        mod_state._QUOTA_REFRESH["started_at"] = mod_util.now()
    threading.Thread(target=_quota_refresh_worker, daemon=True).start()
    return True



def _quota_refresh_worker() -> None:
    started = mod_util.now()
    try:
        results = quota_all(mod_accounts.get_store(), force=False)
        # fetch_quota 把失败收进 {"error": ...} 而不是抛异常，旧实现因此永远走不到
        # 下面的退避分支：Google 接口挂了，UI 每 4 秒轮询仍然每轮都打上游。
        # 只把「本轮真的打了网络、且全部失败」认定为上游/网络故障：
        # - 403 ineligible 是账号级状态，不是上游挂了，不能退避；
        # - quota_for 命中的 TTL 缓存失败结果（_ts 很旧）本轮根本没发请求，也不能算。
        failures = [r for r in results.values()
                    if isinstance(r, dict) and r.get("error")
                    and not r.get("requires_reauth") and not r.get("ineligible")
                    and float(r.get("_ts") or 0) >= started - 1.0]
        if results and len(failures) == len(results):
            sample = str(failures[0].get("error") or "")[:120]
            raise RuntimeError("额度刷新全部失败（%d 个账号）：%s" % (len(failures), sample))
    except Exception as exc:
        mod_conversations._note_error("quota_refresh", exc)
        with mod_state._QUOTA_REFRESH_LOCK:
            streak = int(mod_state._QUOTA_REFRESH["fail_streak"] or 0) + 1
            mod_state._QUOTA_REFRESH["fail_streak"] = streak
            delay = min(300.0, 30.0 * (2 ** min(streak - 1, 4)))
            mod_state._QUOTA_REFRESH["retry_not_before"] = mod_util.now() + delay
            mod_state._QUOTA_REFRESH["last_error"] = str(exc)[:160]
    else:
        with mod_state._QUOTA_REFRESH_LOCK:
            mod_state._QUOTA_REFRESH["fail_streak"] = 0
            mod_state._QUOTA_REFRESH["retry_not_before"] = 0.0
            mod_state._QUOTA_REFRESH["last_error"] = ""
    finally:
        with mod_state._QUOTA_REFRESH_LOCK:
            mod_state._QUOTA_REFRESH["running"] = False



def verify_switch_async(email: str) -> None:
    """切换后异步跑一次 `agy models`，确认 agy 真的认这份凭据（不阻塞响应）。"""
    def run() -> None:
        ok, detail = False, ""
        try:
            proc = subprocess.run([mod_conversations.agy_binary(), "models"], capture_output=True,
                                  text=True, timeout=25)
            ok = proc.returncode == 0
            if not ok:
                detail = ((proc.stderr or proc.stdout or "").strip()
                          or ("退出码 %d" % proc.returncode))[-200:]
        except subprocess.TimeoutExpired:
            detail = "agy models 超时（25s）"
        except Exception as exc:
            detail = str(exc)[:200]
        with mod_state._SWITCH_CHECK_LOCK:
            mod_state._SWITCH_CHECK.update(ts=mod_util.now(), email=str(email or ""), ok=ok, detail=detail)
        mod_conversations.audit_log("switch_verify", email=email, ok=ok, detail=detail)
    threading.Thread(target=run, name="agy-switch-verify", daemon=True).start()
