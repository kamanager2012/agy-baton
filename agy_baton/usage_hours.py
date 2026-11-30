"""token 用量聚合与 24 小时视图。"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta

from . import accounts as mod_accounts
from . import calls as mod_calls
from . import quota as mod_quota
from . import quota_stats as mod_quota_stats
from . import state as mod_state
from . import usage_events as mod_usage_events
from . import util as mod_util



def _entry_mtime(item) -> float:
    try:
        return float(item[0])
    except (TypeError, ValueError, IndexError):
        return 0.0


def _trim_usage_file_cache() -> None:
    """把文件缓存压到硬上限：最近 N 个会话文件、每文件最近 N 条事件。

    解析结果仍需覆盖当前窗口；删掉的只是更老文件的缓存，需要时会重新解析，
    不会改变统计结果。这个函数在缓存写入后调用，不持有调用方锁。
    """
    with mod_state._AGY_USAGE_LOCK:
        cache = dict(mod_state._AGY_USAGE_FILE_CACHE)
    if not cache:
        return
    ordered = sorted(cache.items(), key=lambda kv: _entry_mtime(kv[1]), reverse=True)
    limit = int(getattr(mod_state, "_AGY_USAGE_CACHE_MAX_FILES", 600) or 600)
    event_limit = int(getattr(mod_state, "_AGY_USAGE_CACHE_MAX_EVENTS", 2000) or 2000)
    kept = {}
    for path, item in ordered[:max(1, limit)]:
        payload = item[2] if isinstance(item, (list, tuple)) and len(item) > 2 else None
        if isinstance(payload, dict):
            events = payload.get("events")
            if isinstance(events, list) and len(events) > event_limit:
                payload["events"] = events[-event_limit:]
        kept[path] = item
    with mod_state._AGY_USAGE_LOCK:
        mod_state._AGY_USAGE_FILE_CACHE = kept


def _usage_disk_ensure_loaded() -> None:
    """把上次解析结果读进内存缓存；只存按天聚合，事件明细按需重解析。"""
    if mod_state._USAGE_DISK["loaded"]:
        return
    mod_state._USAGE_DISK["loaded"] = True
    try:
        raw = json.loads(mod_state.USAGE_CACHE_FILE.read_text("utf-8"))
    except Exception:
        return
    if not isinstance(raw, dict) or raw.get("v") != 2:
        return
    files = raw.get("files")
    if not isinstance(files, dict):
        return
    with mod_state._AGY_USAGE_LOCK:
        for path, entry in files.items():
            if (isinstance(path, str) and isinstance(entry, list) and len(entry) == 3
                    and isinstance(entry[2], dict)):
                mod_state._AGY_USAGE_FILE_CACHE[path] = (entry[0], entry[1], entry[2])
    _trim_usage_file_cache()


def _usage_disk_save() -> None:
    """原子写回（事件不落盘，避免缓存文件膨胀；只存 days 聚合）。"""
    if not mod_state._USAGE_DISK["dirty"]:
        return
    mod_state._USAGE_DISK["dirty"] = False
    try:
        mod_state.CACHE_DIR.mkdir(parents=True, exist_ok=True)
        with mod_state._AGY_USAGE_LOCK:
            files = {}
            for path, item in mod_state._AGY_USAGE_FILE_CACHE.items():
                payload = item[2] if len(item) > 2 else None
                if not isinstance(payload, dict) or not payload.get("days"):
                    continue
                if not os.path.exists(path):
                    continue
                files[path] = [item[0], item[1], {"days": payload["days"],
                                                  "project": payload.get("project") or ""}]
        tmp = mod_state.USAGE_CACHE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"v": 2, "saved": int(mod_util.now()), "files": files},
                                  ensure_ascii=False), "utf-8")
        os.chmod(tmp, 0o600)
        os.replace(tmp, mod_state.USAGE_CACHE_FILE)
    except OSError:
        pass



def _agy_conv_dirs() -> list[str]:
    out = []
    env = os.environ.get("AGY_CONVERSATIONS_DIR")
    if env:
        out.append(os.path.expanduser(env))
    out.append(os.path.expanduser("~/.gemini/antigravity-cli/conversations"))
    return [d for d in out if os.path.isdir(d)]



def agy_token_usage(days: int = 7, force: bool = False) -> dict:
    """汇总近 N 天 agy 会话的真实 token 用量（input/output/cached/thoughts + 估价）。"""
    global _AGY_USAGE_FILE_CACHE
    _usage_disk_ensure_loaded()
    all_mode = days <= 0          # days<=0：从最早一条记录算到今天（「全部」）
    cache_key = 0 if all_mode else days
    with mod_state._AGY_USAGE_LOCK:
        hit = mod_state._AGY_USAGE_AGG.get(cache_key)
        if not force and hit and mod_util.now() - hit["ts"] < 120:
            return hit["data"]
    cutoff_ts = 0.0 if all_mode else (datetime.now() - timedelta(days=days + 2)).timestamp()
    paths = []
    for d in _agy_conv_dirs():
        try:
            for name in os.listdir(d):
                if not name.endswith(".db"):
                    continue
                full = os.path.join(d, name)
                try:
                    st = os.stat(full)
                except OSError:
                    continue
                if st.st_mtime < cutoff_ts:
                    continue
                paths.append(full)
        except OSError:
            continue
    paths.sort(key=lambda p: os.stat(p).st_mtime, reverse=True)
    parsed = 0
    failed = 0
    empty = 0
    scanned = len(paths[:600])
    day_totals: dict[str, dict] = {}
    with mod_state._AGY_USAGE_LOCK:
        file_cache = dict(mod_state._AGY_USAGE_FILE_CACHE)
    for path in paths[:600]:
        try:
            st = os.stat(path)
        except OSError:
            continue
        sig = (st.st_mtime, st.st_size)
        hit = file_cache.get(path)
        if hit and hit[0] == sig[0] and hit[1] == sig[1]:
            payload = hit[2]
        else:
            try:
                payload = mod_usage_events._load_agy_conv_usage(path)
            except Exception:
                # 兼容性降级：单份会话解析失败只算失败份数，不影响其他会话和整个用量页
                payload = False
            parsed += 1
            mod_state._USAGE_DISK["dirty"] = True
            file_cache[path] = (sig[0], sig[1], payload)
        if not payload:
            if payload is False:
                failed += 1
            else:
                empty += 1
            continue
        file_days = payload["days"]
        for date_key, dv in file_days.items():
            agg = day_totals.setdefault(date_key, {"in": 0, "out": 0, "cached": 0,
                                                   "thoughts": 0, "models": {}, "hours": [0] * 24})
            for key in ("in", "out", "cached", "thoughts"):
                agg[key] += dv.get(key, 0)
            for i, v in enumerate(dv.get("hours") or []):
                if i < 24:
                    agg["hours"][i] += v
            for model, mu in (dv.get("models") or {}).items():
                target = agg["models"].setdefault(model, {"in": 0, "out": 0, "cached": 0,
                                                          "thoughts": 0, "runs": 0})
                for key in ("in", "out", "cached", "thoughts", "runs"):
                    target[key] += mu.get(key, 0)
    with mod_state._AGY_USAGE_LOCK:
        mod_state._AGY_USAGE_FILE_CACHE = file_cache
    _trim_usage_file_cache()
    if parsed:
        _usage_disk_save()
    global _LAST_USAGE_STATS
    mod_state._LAST_USAGE_STATS = {"files_scanned": scanned, "files_parsed": parsed,
                         "files_failed": failed, "files_empty": empty,
                         "days": days, "updated": int(mod_util.now())}

    # 只保留窗口内的日期
    today = datetime.now().date()
    if all_mode:
        start = today
        if day_totals:
            try:
                start = min(datetime.strptime(k, "%Y-%m-%d").date() for k in day_totals)
            except ValueError:
                start = today
        if start > today:
            start = today
        days = (today - start).days + 1
        day_keys = [(today - timedelta(days=i)).strftime("%Y-%m-%d")
                    for i in range(days - 1, -1, -1)]
    else:
        day_keys = [(today - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(days - 1, -1, -1)]
    out_days = {}
    totals = {"in": 0, "out": 0, "cached": 0, "thoughts": 0, "cost": 0.0, "runs": 0, "saved": 0.0}
    hour_totals = [0] * 24
    model_totals: dict[str, dict] = {}
    for key in day_keys:
        dv = day_totals.get(key)
        if not dv:
            out_days[key] = {"in": 0, "out": 0, "cached": 0, "thoughts": 0,
                             "cost": 0.0, "models": {}, "hours": [0] * 24}
            continue
        cost = 0.0
        models_out = {}
        for model, mu in dv["models"].items():
            pin, pout, pcache = mod_usage_events._model_price(model)
            # gen_metadata 的输入字段不含缓存读，直接按未缓存输入计价
            mc = (mu["in"] / 1e6 * pin + mu["cached"] / 1e6 * pcache
                  + (mu["out"] + mu["thoughts"]) / 1e6 * pout)
            saved = mu["cached"] / 1e6 * max(0.0, pin - pcache)   # 缓存读比未缓存输入便宜的部分
            cost += mc
            models_out[model] = dict(mu, cost=round(mc, 4), saved=round(saved, 4))
            mt = model_totals.setdefault(model, {"in": 0, "out": 0, "cached": 0,
                                                 "thoughts": 0, "runs": 0, "cost": 0.0,
                                                 "saved": 0.0})
            for key2 in ("in", "out", "cached", "thoughts", "runs"):
                mt[key2] += mu.get(key2, 0)
            mt["cost"] += mc
            mt["saved"] += saved
            totals["saved"] = totals.get("saved", 0.0) + saved
        out_days[key] = {"in": dv["in"], "out": dv["out"], "cached": dv["cached"],
                         "thoughts": dv["thoughts"], "cost": round(cost, 4),
                         "models": models_out, "hours": dv["hours"]}
        for key2 in ("in", "out", "cached", "thoughts"):
            totals[key2] += dv[key2]
        totals["cost"] += cost
        totals["runs"] += sum(m.get("runs", 0) for m in dv["models"].values())
        for i, v in enumerate(dv["hours"]):
            hour_totals[i] += v
    project_totals: dict[str, dict] = {}
    with mod_state._AGY_USAGE_LOCK:
        cached_files = dict(mod_state._AGY_USAGE_FILE_CACHE)
    for _path, item in cached_files.items():
        payload = item[2] if len(item) > 2 else None
        if not isinstance(payload, dict):
            continue
        project = str(payload.get("project") or "").strip()
        if not project:
            continue
        pt = project_totals.setdefault(project, {"models": {}})
        for dk in day_keys:
            dv = (payload.get("days") or {}).get(dk)
            if not isinstance(dv, dict):
                continue
            for model, mu in (dv.get("models") or {}).items():
                pm = pt["models"].setdefault(model, {"in": 0, "out": 0, "cached": 0,
                                                     "thoughts": 0, "runs": 0})
                for key in ("in", "out", "cached", "thoughts", "runs"):
                    pm[key] += mu.get(key, 0)

    project_rows = []
    for proj, pd in project_totals.items():
        tok = 0
        cost = 0.0
        runs = 0
        for model, mu in pd["models"].items():
            pin, pout, pcache = mod_usage_events._model_price(model)
            tok += mu["in"] + mu["cached"] + mu["out"] + mu["thoughts"]
            cost += (mu["in"] / 1e6 * pin + mu["cached"] / 1e6 * pcache
                     + (mu["out"] + mu["thoughts"]) / 1e6 * pout)
            runs += mu.get("runs") or 0
        name = os.path.basename(proj.rstrip("/\\")) or proj
        project_rows.append({"path": proj, "name": name, "tokens": tok,
                             "cost": round(cost, 2), "runs": runs})
    project_rows.sort(key=lambda x: -x["tokens"])

    total_all = totals["in"] + totals["cached"] + totals["out"] + totals["thoughts"]
    all_models = sorted(model_totals) if model_totals else []
    data = {
        "ok": True,
        "days": days,
        "all": all_mode,
        "model_labels": {m: mod_quota.model_label(m) for m in all_models},
        "day_labels": day_keys,
        "days_data": out_days,
        "totals": {**totals, "cost": round(totals["cost"], 2),
                   "saved": round(totals.get("saved", 0.0), 2)},
        # 命中率 = 缓存读 / (未缓存输入 + 缓存读)
        "cache_hit_rate": (round(totals["cached"] / (totals["in"] + totals["cached"]) * 100, 1)
                           if (totals["in"] + totals["cached"]) else None),
        "total_tokens": total_all,
        "hour_totals": hour_totals,
        "models": sorted((dict(m, model=k, cost=round(m["cost"], 2), saved=round(m["saved"], 2))
                          for k, m in model_totals.items()),
                         key=lambda x: -(x["in"] + x["out"] + x["thoughts"])),
        "projects": project_rows[:20],
        "files_scanned": len(paths),
        "files_parsed": parsed,
        "price_version": mod_state.MODEL_PRICE_VERSION,
        "updated": int(mod_util.now()),
        "note": "token 用量来自 agy 会话库 conversations/*.db 的 gen_metadata（protobuf 逆向解析）；"
                "成本按公开 API 单价估算，订阅账号实际不按 token 计费。",
    }
    with mod_state._AGY_USAGE_LOCK:
        mod_state._AGY_USAGE_AGG[cache_key] = {"ts": mod_util.now(), "data": data}
        if len(mod_state._AGY_USAGE_AGG) > 6:      # 只保留最近 6 个窗口
            for k in sorted(mod_state._AGY_USAGE_AGG, key=lambda d: mod_state._AGY_USAGE_AGG[d]["ts"])[:-6]:
                mod_state._AGY_USAGE_AGG.pop(k, None)
    return data



def agy_token_usage_hours(hours: int = 24) -> dict:
    """滚动 N 小时（≤24）的 token 用量，输出与 agy_token_usage 同构（每小时一个桶）。"""
    hours = max(1, min(24, int(hours or 24)))
    cutoff = mod_util.now() - hours * 3600
    agy_token_usage(2)                      # 先把最近两天的会话库解析进文件缓存
    with mod_state._AGY_USAGE_LOCK:
        cache = dict(mod_state._AGY_USAGE_FILE_CACHE)
    cur = int(mod_util.now() // 3600) * 3600
    starts = [cur - (hours - 1 - i) * 3600 for i in range(hours)]
    buckets: dict[int, dict] = {}
    for _mt, _sz, payload in cache.values():
        if not payload:
            continue
        for ev in payload.get("events") or []:
            if len(ev) < 6:
                continue
            ts, model, inp, out, cached, thoughts = ev[:6]
            if ts < cutoff:
                continue
            hs = int(ts // 3600) * 3600
            b = buckets.setdefault(hs, {"in": 0, "out": 0, "cached": 0, "thoughts": 0,
                                        "runs": 0, "models": {}})
            b["in"] += inp
            b["out"] += out
            b["cached"] += cached
            b["thoughts"] += thoughts
            b["runs"] += 1
            mu = b["models"].setdefault(model, {"in": 0, "out": 0, "cached": 0,
                                                "thoughts": 0, "runs": 0})
            mu["in"] += inp
            mu["out"] += out
            mu["cached"] += cached
            mu["thoughts"] += thoughts
            mu["runs"] += 1
    labels = [datetime.fromtimestamp(h).strftime("%H:%M") for h in starts]
    days_data: dict[str, dict] = {}
    totals = {"in": 0, "out": 0, "cached": 0, "thoughts": 0, "cost": 0.0,
              "runs": 0, "saved": 0.0}
    model_totals: dict[str, dict] = {}
    hour_totals = [0] * 24
    for h, label in zip(starts, labels):
        b = buckets.get(h)
        if not b:
            days_data[label] = {"in": 0, "out": 0, "cached": 0, "thoughts": 0,
                                "cost": 0.0, "models": {}, "hours": [0] * 24}
            continue
        cost = 0.0
        models_out = {}
        for model, mu in b["models"].items():
            pin, pout, pcache = mod_usage_events._model_price(model)
            mc = (mu["in"] / 1e6 * pin + mu["cached"] / 1e6 * pcache
                  + (mu["out"] + mu["thoughts"]) / 1e6 * pout)
            saved = mu["cached"] / 1e6 * max(0.0, pin - pcache)
            cost += mc
            models_out[model] = dict(mu, cost=round(mc, 4), saved=round(saved, 4))
            mt = model_totals.setdefault(model, {"in": 0, "out": 0, "cached": 0, "thoughts": 0,
                                                 "runs": 0, "cost": 0.0, "saved": 0.0})
            for k in ("in", "out", "cached", "thoughts", "runs"):
                mt[k] += mu.get(k, 0)
            mt["cost"] += mc
            mt["saved"] += saved
            totals["saved"] += saved
        days_data[label] = {"in": b["in"], "out": b["out"], "cached": b["cached"],
                            "thoughts": b["thoughts"], "cost": round(cost, 4),
                            "models": models_out, "hours": [0] * 24}
        for k in ("in", "out", "cached", "thoughts", "runs"):
            totals[k] += b[k]
        totals["cost"] += cost
        hour_totals[datetime.fromtimestamp(h).hour] += (
            b["in"] + b["cached"] + b["out"] + b["thoughts"])
    total_all = totals["in"] + totals["cached"] + totals["out"] + totals["thoughts"]
    all_models = sorted(model_totals)
    day1 = agy_token_usage(1)              # 命中聚合缓存，给出「今日」对照口径
    d1 = (day1.get("days_data") or {}).get(datetime.now().strftime("%Y-%m-%d")) or {}
    parsed_files = sum(1 for item in cache.values() if item[2])
    failed_files = sum(1 for item in cache.values() if item[2] is False)
    return {
        "ok": True, "days": 1, "all": False, "hours": hours,
        "today": {"in": d1.get("in", 0), "out": d1.get("out", 0),
                  "cached": d1.get("cached", 0), "thoughts": d1.get("thoughts", 0),
                  "cost": d1.get("cost", 0.0)},
        "model_labels": {m: mod_quota.model_label(m) for m in all_models},
        "day_labels": labels,
        "days_data": days_data,
        "totals": {**totals, "cost": round(totals["cost"], 2),
                   "saved": round(totals["saved"], 2)},
        "cache_hit_rate": (round(totals["cached"] / (totals["in"] + totals["cached"]) * 100, 1)
                           if (totals["in"] + totals["cached"]) else None),
        "total_tokens": total_all,
        "hour_totals": hour_totals,
        "models": sorted((dict(m, model=k, cost=round(m["cost"], 2), saved=round(m["saved"], 2))
                          for k, m in model_totals.items()),
                         key=lambda x: -(x["in"] + x["out"] + x["thoughts"])),
        "files_scanned": len(cache),
        "files_parsed": parsed_files,
        "files_failed": failed_files,
        "updated": int(mod_util.now()),
        "note": "近 24 小时按会话库 gen_metadata 的逐次生成时间戳聚合，成本仍按公开 API 单价估算。",
    }



def usage_payload(store: dict, quotas: dict, days: int = 7, hours: int = 0) -> dict:
    calls = mod_calls._all_calls()
    stat_days = 1 if hours else days
    stats = mod_calls._calls_stats(calls, stat_days)
    trend = mod_quota_stats.quota_history_trend(stat_days)
    accounts = []
    for acct in store["accounts"].values():
        email = mod_accounts.account_email(acct)
        quota = quotas.get(acct["id"]) or {}
        flat = mod_quota_stats._flat_buckets(quota)
        st = stats["accounts"].get(email.lower()) or stats["accounts"].get(email) or {}
        history = trend.get(email.lower(), {})
        try:
            expired = bool(mod_accounts.account_expiry(acct) and mod_accounts.account_expiry(acct) < mod_util.now())
        except Exception:
            expired = False
        accounts.append({
            "id": acct["id"], "email": email,
            "plan": quota.get("plan") or acct.get("plan") or "",
            "ineligible_reason": acct.get("ineligible_reason") or "",
            "ineligible_code": acct.get("ineligible_code") or "",
            "ineligible_url": acct.get("ineligible_url") or "",
            # agy 客户端资格（与额度是否 200 无关，只看 loadCodeAssist.ineligibleTiers）
            "agy_eligible": (lambda q: q.get("agy_eligible") if "agy_eligible" in q
                             else acct.get("agy_eligible"))(quotas.get(acct["id"]) or {}),
            "agy_ineligible_code": (lambda q: q.get("agy_ineligible_code") or "")
                                    (quotas.get(acct["id"]) or {}) or acct.get("agy_ineligible_code") or "",
            "agy_ineligible_reason": (lambda q: q.get("agy_ineligible_reason") or "")
                                      (quotas.get(acct["id"]) or {}) or acct.get("agy_ineligible_reason") or "",
            "agy_checked_at": acct.get("agy_checked_at"),
            "requires_reauth": bool(acct.get("requires_reauth")), "expired": expired,
            "today": st.get("today", 0), "window": st.get("window", 0),
            "sessions": len(st.get("sessions", [])), "generate": st.get("generate", 0),
            "last_call_text": mod_calls._fmt_dt(st["last"]) if st.get("last") else "无",
            "days": [st.get("days", {}).get(k, 0) for k in stats["days"]],
            "models": sorted((st.get("models") or {}).items(), key=lambda kv: kv[1], reverse=True)[:5],
            "buckets": flat,
            "history": {bid: pts for bid, pts in history.items()},
            "quota_error": quota.get("error") or "",
        })
    accounts.sort(key=lambda a: (a["window"] == 0, -a["window"], a["email"]))
    if hours:
        tokens = agy_token_usage_hours(hours)
        cutoff = mod_util.now() - hours * 3600
        ev = mod_usage_events.agy_token_events(2, limit=600)
        ev = {**ev, "rows": [r for r in ev.get("rows") or [] if r.get("ts", 0) >= cutoff],
              "performance": mod_usage_events._model_performance([r for r in ev.get("rows") or [] if r.get("ts", 0) >= cutoff]),
              "total": tokens["totals"]["runs"], "days": 1}
    else:
        tokens = agy_token_usage(days)
        ev = mod_usage_events.agy_token_events(days, limit=600)
    return {
        "ok": True, "days": days, "hours": hours, "generated_at": mod_util.now(),
        "totals": stats["totals"], "day_labels": stats["days"],
        "day_counts": [stats["days_global"].get(k, 0) for k in stats["days"]],
        "accounts": accounts, "log_dir": str(mod_state.LOG_DIR), "log_files": len(mod_calls._log_files()),
        "tokens": tokens,
        "events": ev,
        "note": "调用次数来自 agy 日志；token 与成本来自会话库 gen_metadata（真实计数，成本为估算）。",
    }
