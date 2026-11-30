"""额度历史、燃尽与推荐。"""
from __future__ import annotations

import json
import os

from . import accounts as mod_accounts
from . import render as mod_render
from . import state as mod_state
from . import util as mod_util



def record_quota_history(store: dict, quotas: dict, min_interval: float = 120.0) -> None:
    t = mod_util.now()
    rows = []
    for aid, quota in (quotas or {}).items():
        acct = store["accounts"].get(aid)
        if not acct or not isinstance(quota, dict) or quota.get("error"):
            continue
        buckets = {}
        for group in quota.get("groups") or []:
            for b in group.get("buckets") or []:
                if b.get("id") and b.get("remaining") is not None:
                    buckets[b["id"]] = round(float(b["remaining"]), 4)
        if not buckets:
            continue
        if mod_state._LAST_SNAP.get(aid) and t - mod_state._LAST_SNAP[aid] < min_interval:
            continue
        rows.append({"ts": round(t, 1), "id": aid, "email": mod_accounts.account_email(acct),
                     "plan": quota.get("plan") or "", "buckets": buckets})
    if not rows:
        return
    with mod_state._SNAP_LOCK:
        try:
            mod_state.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            fd = os.open(str(mod_state.QUOTA_HISTORY_PATH),
                         os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as fh:
                for row in rows:
                    fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            try:
                if mod_state.QUOTA_HISTORY_PATH.stat().st_size > 2_000_000:
                    lines = mod_state.QUOTA_HISTORY_PATH.read_text("utf-8").splitlines()[-3000:]
                    mod_util.atomic_write(mod_state.QUOTA_HISTORY_PATH, "\n".join(lines) + "\n", 0o600)
            except OSError:
                pass
            for row in rows:
                mod_state._LAST_SNAP[row["id"]] = t
        except OSError:
            return



def quota_history_trend(days: int = 7) -> dict:
    out: dict[str, dict] = {}
    if not mod_state.QUOTA_HISTORY_PATH.exists():
        return out
    cutoff = 0.0 if days <= 0 else mod_util.now() - days * 86400
    try:
        with mod_state.QUOTA_HISTORY_PATH.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                ts = float(row.get("ts") or 0)
                if ts < cutoff:
                    continue
                key = (row.get("email") or row.get("id") or "").lower()
                if not key:
                    continue
                acct = out.setdefault(key, {})
                for bid, rem in (row.get("buckets") or {}).items():
                    acct.setdefault(bid, []).append([round(ts, 1), rem])
    except OSError:
        return out
    for buckets in out.values():
        for bid, points in buckets.items():
            points.sort(key=lambda x: x[0])
            if len(points) > 240:
                del points[:-240]
    return out



def quota_burn(hours: float = 6.0) -> dict:
    """按 quota_history.jsonl 估算每个账号各窗口的消耗速度与耗尽时间。

    返回 {account_id: {bucket_id: {"per_hour": 每小时掉几个百分点,
                                   "eta": 预计多少秒后耗尽, "samples": n}}}
    规则：只看最近 hours 小时；额度回升视为重置，只保留回升之后的点；
    至少 3 个点、跨度 ≥ 15 分钟才算，避免噪声。
    """
    out: dict[str, dict] = {}
    path = mod_state.QUOTA_HISTORY_PATH
    try:
        st = path.stat()
        key = (st.st_mtime_ns, st.st_size)
    except OSError:
        return out
    with mod_state._SNAP_LOCK:
        if mod_state._BURN_CACHE.get("key") == key and mod_util.now() - mod_state._BURN_CACHE.get("ts", 0) < 60:
            return mod_state._BURN_CACHE["data"]
    cutoff = mod_util.now() - hours * 3600
    series: dict[tuple, list] = {}
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                try:
                    ts = float(row.get("ts") or 0)
                except (TypeError, ValueError):
                    continue
                if ts < cutoff:
                    continue
                aid = row.get("id") or ""
                for bid, val in (row.get("buckets") or {}).items():
                    try:
                        v = float(val)
                    except (TypeError, ValueError):
                        continue
                    series.setdefault((aid, bid), []).append((ts, v))
    except OSError:
        return out
    for (aid, bid), pts in series.items():
        pts.sort()
        start = 0
        for i in range(1, len(pts)):
            if pts[i][1] > pts[i - 1][1] + 0.005:      # 额度回升 = 重置
                start = i
        pts = pts[start:]
        if len(pts) < 3:
            continue
        span = pts[-1][0] - pts[0][0]
        if span < 900:
            continue
        drop = pts[0][1] - pts[-1][1]
        if drop <= 0.001:
            continue
        rate = drop / span                             # 每秒掉多少（0..1）
        out.setdefault(aid, {})[bid] = {
            "per_hour": round(rate * 3600 * 100, 1),
            "eta": int(round(pts[-1][1] / rate)) if rate > 0 else None,
            "samples": len(pts),
            "span": int(span),
        }
    with mod_state._SNAP_LOCK:
        mod_state._BURN_CACHE.update({"key": key, "ts": mod_util.now(), "data": out})
    return out



def _short_left(sec: float) -> str:
    m = int(max(0, sec) // 60)
    if m < 60:
        return f"{m}m"
    h, m = divmod(m, 60)
    if h < 48:
        return f"{h}h{m:02d}m" if m else f"{h}h"
    return f"{h // 24}d{h % 24}h"



def _annotate_burn(flat: list, rates: dict) -> list:
    """把「预计多久耗尽」挂到额度桶上；只在重置前真的会用完时才提示。"""
    t = mod_util.now()
    for b in flat:
        r = (rates or {}).get(b.get("id"))
        if not r:
            continue
        eta = r.get("eta")
        if not eta or eta <= 0 or eta > 30 * 86400:
            continue
        reset_ts = mod_util.parse_ts(b.get("reset")) if b.get("reset") else 0
        if reset_ts and reset_ts <= t + eta:            # 先到重置，不会耗尽
            continue
        b["burn_eta"] = int(eta)
        b["burn_per_hour"] = r.get("per_hour")
        b["burn_text"] = mod_util.human_left(t + eta)
        b["burn_short"] = _short_left(eta)
    return flat



def _flat_buckets(quota: dict) -> list:
    out = []
    groups = (quota.get("groups") if isinstance(quota, dict) else None) or []
    for group in groups:
        if not isinstance(group, dict):
            continue
        for b in group.get("buckets") or []:
            if not isinstance(b, dict):
                continue
            out.append({
                "id": b.get("id"), "label": b.get("label") or b.get("id") or "",
                "group": group.get("name") or "",
                "models": group.get("models") or [],
                "group_description": group.get("description") or "",
                "family": b.get("family") or group.get("family") or "",
                "cadence": b.get("cadence") or "",
                "remaining": b.get("remaining"),
                "remaining_pct": b.get("remaining_pct"),
                "used_pct": b.get("used_pct"),
                "usage_known": b.get("usage_known", b.get("remaining") is not None),
                "window_minutes": b.get("window_minutes"),
                "reset": b.get("reset"),
                "reset_in": mod_render.human_countdown(b.get("reset")),
                "window": b.get("window"), "description": b.get("description"),
                "family_order": b.get("family_order", 9),
                "order": b.get("order", 99),
                "disabled": bool(b.get("disabled")),
                "disabled_reason": b.get("disabled_reason") or "",
                "group_description": group.get("description") or "",
                "models": group.get("models") or [],
            })
    out.sort(key=lambda b: (b["family_order"], b["order"], b["label"]))
    return out



def _family_score(bucket_map: dict, ids: tuple):
    vals = [bucket_map[i] for i in ids if i in bucket_map and bucket_map[i] is not None]
    return min(vals) if vals else None



def _clean_priority(value):
    """1–100 的整数，其他一律视为未设置。"""
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    return n if 1 <= n <= 100 else None



def _clean_tags(value) -> list[str]:
    if not isinstance(value, list):
        return []
    out = []
    seen = set()
    for item in value:
        tag = str(item or "").strip()[:24]
        key = tag.casefold()
        if tag and key not in seen:
            seen.add(key)
            out.append(tag)
        if len(out) >= 8:
            break
    return out



def _clean_group(value) -> str:
    return str(value or "").strip()[:40]



def _clean_sort_order(value) -> int:
    try:
        return max(0, min(1_000_000, int(value)))
    except (TypeError, ValueError):
        return 0



def reorder_accounts(store: dict, ordered_ids: list[str]) -> None:
    accounts = store.get("accounts") or {}
    if (len(ordered_ids) != len(set(ordered_ids))
            or set(ordered_ids) != set(accounts)):
        raise ValueError("账号顺序必须恰好包含全部账号且不能重复")
    for index, aid in enumerate(ordered_ids):
        accounts[aid]["sort_order"] = index
    for aid, acct in accounts.items():
        acct.setdefault("sort_order", _clean_sort_order(acct.get("sort_order")))



def account_priority(acct: dict, family: str = "") -> int:
    """账号优先级：数字越小越优先；族级设置优先于默认，都没设就是 50。"""
    fam = (family or "").lower()
    if fam in ("gemini", "claude"):
        got = _clean_priority((acct or {}).get("priority_" + fam))
        if got is not None:
            return got
    return _clean_priority((acct or {}).get("priority")) or mod_state.DEFAULT_PRIORITY



def plan_monthly_usd(plan: str) -> float | None:
    """订阅月费（美元）。只认已知套餐；不认识的返回 None，别乱折算。"""
    key = (plan or "").strip().lower()
    if not key:
        return None
    if "ultra" in key:
        return mod_state.PLAN_PRICES["ultra"]
    if "pro" in key:
        return mod_state.PLAN_PRICES["pro"]
    return None



def quota_week_value(quota: dict) -> dict | None:
    """按订阅价折算「本周剩余额度」的参考价值（不是 Google 官方计价）。

    取 Gemini / Claude 两个周额度里更紧的那个：真正限制你的是它。
    """
    price = plan_monthly_usd((quota or {}).get("plan") or "")
    if not price:
        return None
    rems = []
    for b in _flat_buckets(quota or {}):
        if not str(b.get("id") or "").endswith("-weekly"):
            continue
        rem = b.get("remaining")
        if isinstance(rem, (int, float)) and not isinstance(rem, bool):
            rems.append(float(rem))
    if not rems:
        return None
    rem = min(rems)
    value = price / mod_state.WEEKS_PER_MONTH * rem
    return {"plan_usd": price, "weekly_remaining": round(rem, 4),
            "weekly_value_usd": round(value, 2),
            "weekly_value_cny": round(value * mod_state.USD_CNY_RATE, 2),
            "token_equivalent": int(value / mod_state.TOKEN_REFERENCE_USD_PER_M * 1_000_000),
            "price_version": mod_state.MODEL_PRICE_VERSION, "estimated_at": int(mod_util.now())}



def recommend_account(store: dict, quotas: dict) -> dict:
    """对齐 AM「最佳账号推荐」：分别挑 Gemini / Claude 余量最高的账号。"""
    candidates = []
    for acct in store["accounts"].values():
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
        bmap = {}
        for b in _flat_buckets(quota):
            if b["remaining"] is not None:
                bmap[b["id"]] = float(b["remaining"])
        if not bmap:
            continue
        gemini = _family_score(bmap, mod_state.SCORE_BUCKETS_GEMINI)
        claude = _family_score(bmap, mod_state.SCORE_BUCKETS_CLAUDE)
        if gemini is None and claude is None:
            # Ultra/新档位的 bucketId 与 Pro 不同；无法映射到任一已知族时
            # 不参与推荐，避免后面的 overall 对空序列取 min。
            continue
        candidates.append({
            "id": acct["id"], "email": mod_accounts.account_email(acct),
            "plan": quota.get("plan") or acct.get("plan") or "",
            "gemini": gemini,
            "claude": claude,
            "pg": account_priority(acct, "gemini"),
            "pc": account_priority(acct, "claude"),
            "buckets": bmap,
        })

    def best(field):
        pool = [c for c in candidates if c.get(field) is not None]
        if not pool:
            return None
        # 余量按 10 个百分点分档；同档内优先级小的胜出，最后才比精确余量
        pkey = "p" + field[0]
        pool.sort(key=lambda c: (-int(c[field] * 10), c[pkey], -c[field]))
        top = dict(pool[0])
        top["score"] = round(top[field] * 100, 1)
        top["priority"] = top.pop(pkey)
        top.pop("pg", None)
        top.pop("pc", None)
        top["bucket_map"] = top.pop("buckets")
        top["family"] = field
        return top

    gemini, claude = best("gemini"), best("claude")
    # overall 不能是「单科最高」：双族都在时按两族最短的那块板排序，
    # 避免 Gemini 100/Claude 0 的偏科账号压过 90/90 的均衡账号。
    balanced_pool = [c for c in candidates
                     if c.get("gemini") is not None and c.get("claude") is not None]
    pool = balanced_pool or candidates
    overall = None
    if pool:
        top = max(
            pool,
            key=lambda c: (
                min([c[family] for family in ("gemini", "claude") if c.get(family) is not None]),
                sum(c[family] for family in ("gemini", "claude") if c.get(family) is not None)
                / max(1, sum(1 for family in ("gemini", "claude") if c.get(family) is not None)),
                -min(c["pg"], c["pc"]),
            ),
        )
        top = dict(top)
        top["priority"] = min(top.pop("pg"), top.pop("pc"))
        top.pop("pg", None)
        top.pop("pc", None)
        top["bucket_map"] = top.pop("buckets")
        top["score"] = round(
            min([top[family] for family in ("gemini", "claude") if top.get(family) is not None]) * 100,
            1,
        )
        top["family"] = "overall"
        overall = top
    return {"gemini": gemini, "claude": claude, "overall": overall, "candidates": len(candidates)}
