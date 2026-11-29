"""凭据续期、版本探测与额度获取。"""
from __future__ import annotations

import concurrent.futures
import json
import os
import re
import shutil
import subprocess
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



def ensure_fresh(store: dict, acct: dict, margin: int = mod_state.REFRESH_MARGIN) -> dict:
    """保证账号的 access token 可用；返回最新凭据。"""
    exp = mod_accounts.account_expiry(acct)
    if exp and exp - mod_util.now() > margin:
        return acct["credential"]
    try:
        cred = refresh_credential(dict(acct["credential"]))
    except mod_oauth.ReauthNeeded as exc:
        with mod_util.file_lock():
            acct["requires_reauth"] = True
            acct["reauth_reason"] = str(exc)
            mod_accounts.save_store(store)
        raise
    with mod_util.file_lock():
        mod_accounts.merge_credential(acct, cred)
        acct["requires_reauth"] = False
        acct.pop("reauth_reason", None)
        acct["last_refreshed_at"] = int(mod_util.now())
        mod_accounts.save_store(store)
    return cred



def agy_version() -> str:
    static = mod_state.CACHE_DIR / "agy-version"
    try:
        if static.exists():
            data = static.read_text("utf-8").strip()
            if data:
                return data
    except OSError:
        pass
    candidates = [
        shutil.which("agy"),
        str(mod_state.HOME / ".local" / "bin" / "agy"),
        "/usr/local/bin/agy",
    ]
    for path in candidates:
        if not path or not Path(path).exists():
            continue
        try:
            out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=20)
            text = (out.stdout or out.stderr).strip().splitlines()
            if text:
                ver = text[0].strip().lstrip("v")
                if re.fullmatch(r"\d+(\.\d+)+", ver):
                    mod_state.CACHE_DIR.mkdir(parents=True, exist_ok=True)
                    static.write_text(ver, "utf-8")
                    return ver
        except Exception:
            continue
    return "1.5.14"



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



def check_agy_eligibility(store: dict) -> dict:
    """逐个账号只调 loadCodeAssist 判定 agy 资格，并持久化；不碰额度/推理接口。"""
    checked: list[str] = []
    blocked: list[dict] = []
    failed: list[str] = []
    for acct in store["accounts"].values():
        email = mod_accounts.account_email(acct)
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
            acct["agy_check_error"] = str(exc)[:160]
            continue
        acct.pop("agy_check_error", None)
        acct["agy_eligible"] = elig["eligible"]
        acct["agy_ineligible_code"] = elig["code"]
        acct["agy_ineligible_reason"] = elig["reason"]
        acct["agy_checked_at"] = int(mod_util.now())
        checked.append(email)
        if not elig["eligible"]:
            blocked.append({"email": email, "code": elig["code"], "reason": elig["reason"]})
    mod_accounts.save_store(store)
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
            with mod_util.file_lock():
                acct["ineligible_reason"] = msg
                if code:
                    acct["ineligible_code"] = code
                if url:
                    acct["ineligible_url"] = url
                mod_accounts.save_store(store)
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
    global _QUOTA_SAVE_TS
    if not force and mod_util.now() - mod_state._QUOTA_SAVE_TS < 3:
        return
    mod_state._QUOTA_SAVE_TS = mod_util.now()
    with mod_state._quota_lock:
        payload = dict(mod_state._quota_cache)
    try:
        tmp = mod_state._QUOTA_CACHE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), "utf-8")
        os.chmod(tmp, 0o600)
        os.replace(tmp, mod_state._QUOTA_CACHE_FILE)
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
                out[acct["id"]] = {"error": str(exc), "groups": [], "plan": None, "tier": None}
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
    try:
        quota_all(mod_accounts.get_store(), force=False)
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
