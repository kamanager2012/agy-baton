"""凭据续期、版本探测与额度获取。"""
from __future__ import annotations

import concurrent.futures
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
from . import oauth as mod_oauth
from . import state as mod_state
from . import util as mod_util



# ---------------------------------------------------------------- 官方 agy 额度 / 续期

_USAGE_TIMEOUT = 40


def _usage_env(home: Path) -> dict:
    """隔离的官方 agy 运行环境：不读写用户真实 HOME/钥匙串。"""
    env = os.environ.copy()
    home_s = str(home)
    env["HOME"] = home_s
    env["XDG_CONFIG_HOME"] = str(home / ".config")
    env["XDG_DATA_HOME"] = str(home / ".local" / "share")
    env["XDG_CACHE_HOME"] = str(home / ".cache")
    env["XDG_STATE_HOME"] = str(home / ".local" / "state")
    env["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=/tmp/agykeep-no-keyring"
    env["AGY_CLI_FORCE_FILE_TOKEN_STORAGE"] = "1"
    env["NO_COLOR"] = "1"
    for key in ("GEMINI_API_KEY", "GOOGLE_GENAI_API_KEY", "GOOGLE_GEMINI_BASE_URL",
                "GOOGLE_CLOUD_PROJECT", "GOOGLE_CLOUD_QUOTA_PROJECT"):
        env.pop(key, None)
    return env


def _usage_token_path(home: Path) -> Path:
    return home / ".gemini" / "antigravity-cli" / "antigravity-oauth-token"


def _write_usage_token(home: Path, cred: dict) -> None:
    path = _usage_token_path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    mod_util.atomic_write(path, mod_util.json_dumps(cred), 0o600)


def _read_usage_token(home: Path) -> dict | None:
    try:
        data = json.loads(_usage_token_path(home).read_text("utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("token"), dict):
        return None
    return data


def _run_usage(cred: dict) -> tuple[dict, str]:
    """在一个隔离 HOME 里运行官方 `agy -p /usage`，返回（可能续期后的凭据, 输出）。

    这是唯一的额度/续期入口：不再直接调用每日云代码 API，也不再拿
    client_id/client_secret 去 Google 换 token。
    """
    if os.environ.get("AGYKEEP_TESTING") == "1" or os.environ.get("TESTING") == "1":
        raise RuntimeError("测试模式拒绝启动官方 agy；请 mock _run_usage")
    home = Path(tempfile.mkdtemp(prefix="agykeep-usage-"))
    try:
        _write_usage_token(home, cred)
        try:
            proc = subprocess.run(
                [mod_conversations.agy_binary(), "-p", "/usage"],
                cwd=str(home), env=_usage_env(home), stdin=subprocess.DEVNULL,
                capture_output=True, text=True, timeout=_USAGE_TIMEOUT)
        except subprocess.TimeoutExpired:
            raise RuntimeError("官方 agy -p /usage 超时（%ss）" % _USAGE_TIMEOUT)
        output = (proc.stdout or "").strip()
        detail = ((proc.stderr or "").strip() or output)[-1200:]
        if proc.returncode != 0:
            low = detail.lower()
            if ("not eligible" in low or "permission_denied" in low
                    or "tos_violation" in low):
                raise RuntimeError("官方 agy 判定该账号不可用：" + detail[-500:])
            if ("login" in low or "auth" in low or "credential" in low
                    or "invalid_grant" in low or "token" in low):
                raise mod_oauth.ReauthNeeded(
                    "官方 agy 无法使用该凭据（需要重新登录）：" + detail[-500:])
            raise RuntimeError("官方 agy -p /usage 失败（退出码 %s）：%s"
                               % (proc.returncode, detail[-500:]))
        updated = _read_usage_token(home) or cred
        return updated, output
    finally:
        shutil.rmtree(home, ignore_errors=True)


def refresh_credential(cred: dict) -> dict:
    """用官方 agy 续期：跑一次隔离的 `agy -p /usage`，读回 agy 自己更新的 token。"""
    if not ((cred.get("token") or {}).get("refresh_token")):
        raise mod_oauth.ReauthNeeded("没有 refresh_token，需要重新登录")
    updated, _output = _run_usage(cred)
    if ((updated.get("token") or {}).get("access_token")
            == (cred.get("token") or {}).get("access_token")):
        # 官方 agy 在 access token 仍有效时不会重写文件；这不是失败，沿用原凭据。
        return cred
    return updated


def prewarm_credential(store: dict, account: str) -> None:
    """兼容旧调用：不再在切换前自行续期，交给官方 agy 在运行时处理。"""
    return None


def ensure_fresh(store: dict, acct: dict, margin: int = 0) -> dict:
    """兼容旧调用：只做本地检查，不发任何网络请求。

    官方 agy 会在真正调用时自行刷新 access token；这里不再替它续期。
    """
    cred = acct.get("credential") or {}
    if not ((cred.get("token") or {}).get("refresh_token")
            or (cred.get("token") or {}).get("access_token")):
        raise mod_oauth.ReauthNeeded("凭据为空，需要重新登录")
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
    """档位判定：优先用历史快照里的权威 tier，其次套餐名。

    ⚠️ 不要用模型列表推断档位——不同订阅档位可能返回相同的全量目录，
    会把免费号误判成 Pro。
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
    """不再代调 Google 内部资格接口。

    资格判定属于 Antigravity 内部接口，官方只通过 agy 运行时暴露；agykeep
    不再直接请求它。这里保留接口给 Web/CLI 一个明确答复，而不是静默失败。
    """
    return {"ok": True, "checked": 0, "blocked": [], "failed": [],
            "unsupported": "已移除直接调用 Google 内部资格接口；额度以官方 `agy -p /usage` 为准"}


def agy_eligibility_from_plan(plan: dict | None) -> dict:
    """纯函数保留：旧数据/测试里可能已有官方资格快照。"""
    tiers = [t for t in (plan or {}).get("ineligibleTiers") or [] if t]
    if not tiers:
        return {"eligible": True, "code": "", "reason": ""}
    loc = next((t for t in tiers
                if "UNSUPPORTED_LOCATION" in (t.get("reasonCode") or "").upper()), None)
    t0 = loc or tiers[0]
    code = (t0.get("reasonCode") or t0.get("tierId") or "").strip()
    reason = (t0.get("reasonMessage") or "").split("\n")[0].strip() or code
    return {"eligible": False, "code": code, "reason": reason}


def _usage_bucket_id(group_name: str, label: str) -> tuple[str, str]:
    """把官方 /usage 的中文/英文行映射回 agykeep 既有 bucket id。"""
    low = (str(group_name or "") + " " + str(label or "")).lower()
    if "argon" in low:
        base = "gemini-argon-wtu"
    elif "gemini" in low:
        base = "gemini"
    elif "claude" in low or "gpt" in low or "third" in low:
        base = "3p"
    else:
        base = re.sub(r"[^a-z0-9]+", "-", str(group_name or "quota").lower()).strip("-") or "quota"
    if "week" in low or "周" in str(label or ""):
        suffix, window = "weekly", "weekly"
    elif any(tok in low for tok in ("five", "5 hour", "5-hour", "5h", "session")) or "5 小时" in str(label or ""):
        suffix, window = "5h", "5h"
    else:
        suffix = re.sub(r"[^a-z0-9]+", "-", str(label or "bucket").lower()).strip("-")[:40] or "bucket"
        window = ""
    return f"{base}-{suffix}", window


def _usage_reset(value: str) -> str | None:
    text = str(value or "").strip()
    if not text or text.startswith("1970-") or text.startswith("0001-"):
        return None
    return text


def parse_usage_text(text: str, fetched_at: int | None = None) -> dict:
    """解析官方 `agy -p /usage` 的 TSV 输出。

    输出形如：
        Gemini Models	Weekly Limit Remaining	71%	2026-12-08T09:06:57Z
    （不同 agy 版本的列可能有增减；只认前三列，reset 缺失/1970 视为无重置。）
    """
    records: list[dict] = []
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line or "\t" not in line:
            continue
        parts = [part.strip() for part in line.split("\t")]
        if len(parts) < 3:
            continue
        group_name, label, pct = parts[0], parts[1], parts[2]
        m = re.match(r"(-?\d+(?:\.\d+)?)\s*%", pct)
        if not m:
            continue
        remaining = max(0.0, min(1.0, float(m.group(1)) / 100.0))
        bucket_id, window = _usage_bucket_id(group_name, label)
        cadence, _minutes, _order = _quota_cadence(bucket_id, label, window)
        shown_label = _bucket_label(bucket_id, group_name, label, cadence)
        records.append({
            "group": group_name or "额度",
            "label": shown_label or label,
            "bucket_id": bucket_id,
            "remaining": remaining,
            "reset": _usage_reset(parts[3] if len(parts) > 3 else ""),
            "window": window,
        })
    if not records:
        return {"groups": [], "plan": None, "tier": None, "tier_kind": "", "tier_priority": 99,
                "has_5h": False, "models": [], "note": "官方 agy /usage 没有返回可识别的额度行"}

    groups_map: dict[str, dict] = {}
    group_index: dict[str, int] = {}
    for rec in records:
        gname = rec["group"]
        if gname not in groups_map:
            group_index[gname] = len(group_index)
            family, family_order = _quota_family(gname, group_index[gname])
            groups_map[gname] = {
                "name": gname, "family": family, "family_order": family_order,
                "description": "来源：官方 agy -p /usage", "models": [], "buckets": [],
            }
        group = groups_map[gname]
        bucket_index = len(group["buckets"])
        row = _quota_window(rec["bucket_id"], rec["label"], gname, group_index[gname],
                            bucket_index, rec["remaining"], rec["reset"],
                            "来源：官方 agy -p /usage", rec["window"])
        row["order"] = mod_state._BUCKET_LABELS.get(rec["bucket_id"], ("", 99))[1]
        group["buckets"].append(row)
    groups = []
    for group in groups_map.values():
        group["buckets"].sort(key=lambda x: (x["cadence_order"], x["order"], x["bucket_order"]))
        groups.append(group)
    groups.sort(key=lambda g: (g["family_order"],
                               min([b["order"] for b in g["buckets"]] or [99])))
    has_5h = any(b.get("cadence") == "5h"
                 for g in groups for b in g.get("buckets") or [])
    return {
        "groups": groups, "plan": None, "tier": None, "tier_kind": "",
        "tier_priority": 99, "has_5h": has_5h, "models": [],
        "note": "来源：官方 agy -p /usage（不包含套餐名/内部资格字段）",
        "fetched_at": int(fetched_at or mod_util.now()),
    }


def _mark_usage_credential(acct: dict, cred: dict, persist: bool) -> None:
    if not isinstance(cred, dict) or not isinstance(cred.get("token"), dict):
        return
    mod_accounts.merge_credential(acct, cred)
    acct["last_refreshed_at"] = int(mod_util.now())
    if not persist:
        return
    aid = acct.get("id")
    if not aid:
        return
    with mod_accounts.store_txn() as fresh:
        real = (fresh.get("accounts") or {}).get(aid)
        if real:
            mod_accounts.merge_credential(real, cred)


def _mark_usage_reauth(acct: dict, reason: str, persist: bool) -> None:
    reason = str(reason or "")[:200]
    acct["requires_reauth"] = True
    acct["reauth_reason"] = reason
    if not persist:
        return
    aid = acct.get("id")
    if not aid:
        return
    with mod_accounts.store_txn() as fresh:
        real = (fresh.get("accounts") or {}).get(aid)
        if real:
            real["requires_reauth"] = True
            real["reauth_reason"] = reason


def fetch_quota(store: dict, acct: dict, persist: bool = False) -> dict:
    """通过官方 `agy -p /usage` 取额度；不再直连 Google 内部接口。"""
    cred = acct.get("credential") or {}
    if not ((cred.get("token") or {}).get("access_token")
            or (cred.get("token") or {}).get("refresh_token")):
        return {"error": "凭据为空，需要重新登录", "groups": [], "plan": None,
                "tier": None, "requires_reauth": True}
    try:
        updated, output = _run_usage(cred)
    except mod_oauth.ReauthNeeded as exc:
        _mark_usage_reauth(acct, str(exc), persist)
        return {"error": str(exc), "groups": [], "plan": None, "tier": None,
                "requires_reauth": True}
    except Exception as exc:
        return {"error": str(exc)[:500], "groups": [], "plan": None, "tier": None}

    if ((updated.get("token") or {}).get("access_token")
            and updated.get("token") != cred.get("token")):
        _mark_usage_credential(acct, updated, persist)
    parsed = parse_usage_text(output)
    if not parsed["groups"]:
        parsed["error"] = "官方 agy /usage 没有返回可识别的额度行"
    parsed["raw"] = {"source": "agy -p /usage", "output": output[-4000:]}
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
                    # 旧版缓存可能带资格预检字段；v1.5.2 已停用，读入时丢弃。
                    for stale_key in ("agy_eligible", "agy_ineligible_code",
                                      "agy_ineligible_reason", "agy_checked_at"):
                        quota.pop(stale_key, None)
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
    """不再自动刷新：额度只能由用户显式点「刷新」或 CLI 命令触发。

    官方 agy 的 /usage 是受支持的 headless 用法，但后台定时轮询会制造
    非用户发起的账号流量；为避免自动轮换/自动请求的合规风险，这里只保留
    手动路径，后台刷新恒返回 False。
    """
    return False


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
    threading.Thread(target=run, name="agykeep-verify", daemon=True).start()
