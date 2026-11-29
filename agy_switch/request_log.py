"""请求日志读取与聚合。"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta

from . import conversations as mod_conversations
from . import quota as mod_quota
from . import state as mod_state
from . import update as mod_update
from . import usage_events as mod_usage_events
from . import usage_hours as mod_usage_hours



def _req_iso_ts(text):
    """transcript 的 created_at（RFC3339，UTC）-> epoch 秒。"""
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None



def _req_duration_ms(raw):
    """google.protobuf.Duration -> 毫秒（缺失/负数/坏数据返回 None）。"""
    if not raw:
        return None
    secs = nanos = 0
    seen = False
    try:
        fields = mod_usage_events._parse_proto_fields(raw)
    except ValueError:
        return None
    for num, wire, val in fields:
        if num == 1 and wire == 0:
            secs = val
            seen = True
        elif num == 2 and wire == 0:
            nanos = val
            seen = True
    if not seen:
        return None
    ms = secs * 1000 + nanos // 1_000_000
    return ms if ms >= 0 else None



def _req_step_generation(metadata):
    """steps.metadata 字段 20 的 generation 引用（字段 3；protobuf 会省掉 0）。"""
    try:
        fields = mod_usage_events._parse_proto_fields(metadata or b"")
    except ValueError:
        return None
    for num, wire, val in fields:
        if num == 20 and wire != 2:
            continue
        if num != 20 or wire != 2:
            continue
        index = 0
        try:
            for inner_num, inner_wire, inner_val in mod_usage_events._parse_proto_fields(val):
                if inner_num == 3 and inner_wire == 0:
                    index = inner_val
        except ValueError:
            return None
        return index
    return None



def _req_model_id_of(display: str) -> str:
    """agy 的显示名（`Gemini 3.8 Flash (High)`）-> 定价表能对上的 id。"""
    text = (display or "").strip()
    if not text:
        return ""
    if " " not in text:
        return text
    return "-".join(text.lower().replace(" (", "-").replace("(", " ").replace(")", " ").split())



def _req_generation(data):
    """gen_metadata.data -> (model_id, first_token_ms, latency_ms)。

    字段 1 = response；response 字段 19 = 模型 ID、21 = 档位 ID/显示名，
    字段 11 = 首字耗时、12 = 流式输出耗时（google.protobuf.Duration，毫秒精度）。
    """
    payload = None
    try:
        for num, wire, val in mod_usage_events._parse_proto_fields(data or b""):
            if num == 1 and wire == 2:
                payload = val
                break
    except ValueError:
        return "", None, None
    if payload is None:
        return "", None, None
    first = stream = None
    model_ids = []
    try:
        for num, wire, val in mod_usage_events._parse_proto_fields(payload):
            if num == 11 and wire == 2:
                first = _req_duration_ms(val)
            elif num == 12 and wire == 2:
                stream = _req_duration_ms(val)
            elif num in (19, 21) and wire == 2:
                try:
                    model_ids.append(val.decode("utf-8", "replace").strip())
                except Exception:
                    pass
    except ValueError:
        pass
    model = ""
    for cand in model_ids:   # 优先已经是 id 的值（不带空格），显示名随后转换
        if cand and cand.lower() != "unknown" and " " not in cand:
            model = cand
            break
    if not model:
        for cand in model_ids:
            if cand and cand.lower() != "unknown":
                model = _req_model_id_of(cand)
                break
    latency = None
    if first is not None and stream is not None:
        latency = first + stream
        if latency <= 0:
            latency = None
    return model, first, latency



def _req_chunks(items, size):
    for i in range(0, len(items), size):
        yield items[i:i + size]



def _trim_req_file_cache() -> None:
    """请求日志文件缓存也限制数量；调用方不能持锁。"""
    with mod_state._REQ_LOCK:
        cache = mod_state._REQ_FILE_CACHE
        if len(cache) <= mod_state._REQ_CACHE_MAX_FILES:
            return
        def sig_key(item):
            sig = item[1][0] if isinstance(item, (list, tuple)) and item else None
            return sig[0] if isinstance(sig, (list, tuple)) and sig else 0
        ordered = sorted(cache.items(), key=sig_key, reverse=True)
        cache.clear()
        cache.update(ordered[:mod_state._REQ_CACHE_MAX_FILES])


def _request_transcript_path(path: str) -> str:
    conv = os.path.splitext(os.path.basename(path))[0]
    root = os.path.dirname(os.path.dirname(os.path.abspath(path)))  # antigravity-cli 根
    return os.path.join(root, "brain", conv, ".system_generated", "logs",
                        "transcript_full.jsonl")


def _load_agy_conv_requests(path: str):
    """一个会话 = transcript_full.jsonl（token/时间）+ 原生库（模型与精确耗时）。

    和 cc-switch 的 `session_usage_agy` 同源：transcript 里的 input_tokens 是新增输入
    （不含缓存命中），cache_read_tokens 是缓存命中；模型与首字/总耗时来自
    steps.metadata 字段 20 引用的 gen_metadata 行（字段 11/12，毫秒精度）。
    """
    conv = os.path.splitext(os.path.basename(path))[0]
    tpath = _request_transcript_path(path)
    try:
        tst = os.stat(tpath)
    except OSError:
        return False
    dst = None
    try:
        dst = os.stat(path)
    except OSError:
        pass
    sig = (tst.st_mtime_ns, tst.st_size,
           (dst.st_mtime_ns, dst.st_size) if dst else None)
    with mod_state._REQ_LOCK:
        cached = mod_state._REQ_FILE_CACHE.get(path)
    if cached and cached[0] == sig:
        return cached[1]

    events = []
    try:
        with open(tpath, "rb") as fh:
            for raw in fh:
                try:
                    row = json.loads(raw)
                except (ValueError, TypeError):
                    continue
                if not isinstance(row, dict):
                    continue
                if row.get("type") != "PLANNER_RESPONSE" or row.get("status") != "DONE":
                    continue
                step = row.get("step_index")
                inp = row.get("input_tokens")
                out = row.get("output_tokens")
                if not isinstance(step, int) or step < 0:
                    continue
                if not isinstance(inp, int) or not isinstance(out, int):
                    continue
                ts = _req_iso_ts(row.get("created_at"))
                if ts is None:
                    continue
                cached_tokens = row.get("cache_read_tokens")
                events.append((step, ts, inp, out,
                               cached_tokens if isinstance(cached_tokens, int) else 0))
    except OSError:
        return False
    if not events:
        with mod_state._REQ_LOCK:
            mod_state._REQ_FILE_CACHE[path] = (sig, [])
        _trim_req_file_cache()
        return []

    steps = {}
    generations = {}
    if dst is not None:
        try:
            con = sqlite3.connect("file:" + path + "?mode=ro", uri=True, timeout=0)
        except sqlite3.Error:
            con = None
        if con is not None:
            try:
                indices = [e[0] for e in events]
                gen_refs = {}
                for chunk in _req_chunks(indices, 400):
                    query = ("SELECT idx, step_type, metadata FROM steps WHERE idx IN (%s)"
                             % ",".join("?" * len(chunk)))
                    for idx, stype, meta in con.execute(query, chunk):
                        steps[idx] = (stype, meta)
                wanted = []
                for step, (_stype, meta) in steps.items():
                    if _stype != 15:
                        continue
                    ref = _req_step_generation(meta)
                    if ref is None:
                        continue
                    gen_refs[step] = ref
                    wanted.append(ref)
                unique = list(dict.fromkeys(wanted))
                gen_rows = {}
                for chunk in _req_chunks(unique, 400):
                    query = ("SELECT idx, data FROM gen_metadata WHERE idx IN (%s)"
                             % ",".join("?" * len(chunk)))
                    for idx, data in con.execute(query, chunk):
                        gen_rows[idx] = data
                for step, ref in gen_refs.items():
                    generations[step] = _req_generation(gen_rows.get(ref))
            except sqlite3.Error:
                pass
            finally:
                con.close()

    rows = []
    for step, ts, inp, out, cached_tokens in events:
        model, first, latency = generations.get(step, ("", None, None))
        pin, pout, pcache = mod_usage_events._model_price(model or "")
        input_cost = inp * pin / 1_000_000.0
        output_cost = out * pout / 1_000_000.0
        read_cost = cached_tokens * pcache / 1_000_000.0
        write_cost = 0.0
        cost = input_cost + output_cost + read_cost + write_cost
        cacheable = inp + cached_tokens
        hit = round(cached_tokens / cacheable * 100.0, 1) if cacheable > 0 else None
        speed = None
        if latency is not None and latency >= 1000 and out >= 200:
            speed = round(out / (latency / 1000.0), 1)
        label = mod_quota.model_label(model) if model else "未知模型"
        rows.append({
            "ts": int(ts),
            "request_id": "agy:%s:%s" % (conv, step),
            "status": 200,
            "model": model,
            "model_label": label,
            "request_model": label if label != model else "",
            "input": inp,
            "output": out,
            "cached": cached_tokens,
            "cache_write": 0,
            "cost": round(cost, 6),
            "input_cost": round(input_cost, 6),
            "output_cost": round(output_cost, 6),
            "read_cost": round(read_cost, 6),
            "write_cost": 0.0,
            "hit_rate": hit,
            "speed": speed,
            "first": first,
            "total": latency,
            "conv": conv,
            "step": step,
            "project": "",
        })
    rows.sort(key=lambda r: r["ts"], reverse=True)
    with mod_state._REQ_LOCK:
        mod_state._REQ_FILE_CACHE[path] = (sig, rows)
    _trim_req_file_cache()
    return rows



def _req_aggregate(rows) -> dict:
    total = len(rows)
    cost = sum(r["cost"] for r in rows)
    fresh = sum(r["input"] for r in rows)
    output = sum(r["output"] for r in rows)
    cached = sum(r["cached"] for r in rows)
    cacheable = fresh + cached
    filtered = [r for r in rows if r.get("speed")]
    speed = None
    if filtered:
        speed = round(sum(r["output"] for r in filtered) /
                      (sum(r["total"] for r in filtered) / 1000.0), 1)
    firsts = [r["first"] for r in rows if r.get("first") is not None]
    totals = [r["total"] for r in rows if r.get("total") is not None]
    return {
        "requests": total,
        "cost": round(cost, 2),
        "avg_cost": round(cost / total, 4) if total else 0,
        "fresh_input": fresh,
        "output": output,
        "cached": cached,
        "tokens": fresh + output + cached,
        "hit_rate": round(cached / cacheable * 100.0, 1) if cacheable else None,
        "speed": speed,
        "first_median_ms": int(mod_conversations._percentile(firsts, 0.5)) if firsts else None,
        "duration_median_ms": int(mod_conversations._percentile(totals, 0.5)) if totals else None,
        # 会话日志只记录 PLANNER_RESPONSE + status=DONE 的请求，失败请求不在样本里，
        # 因此成功率不可计算；不要用 100% 占位（会被误读成全部成功）。
        "success_rate": None,
        "success_rate_scope": "unavailable",
        "success_rate_note": "会话日志只含已完成请求，无法统计失败率",
    }



def agy_request_log(days: int = 7, page: int = 1, size: int = 50, model: str = "",
                    status: int = 0, account: str = "",
                    switch_log: list | None = None) -> dict:
    """逐请求日志（时间倒序）：token/成本来自会话日志，首字与总耗时来自原生库精确字段。"""
    days = max(0, min(3650, int(days)))
    size = max(1, min(500, int(size)))
    page = max(1, int(page))
    cutoff = 0.0 if days <= 0 else (datetime.now() - timedelta(days=days)).timestamp()
    paths = []
    for folder in mod_usage_hours._agy_conv_dirs():
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            if not name.endswith(".db"):
                continue
            paths.append(os.path.join(folder, name))
    rows = []
    skipped_files = 0
    for path in paths:
        # 请求日志按天过滤；transcript 的 mtime 早于 cutoff 时，文件内所有事件
        # 都不可能进入窗口，直接跳过，避免 >600 个会话时每页重复解析旧文件。
        if cutoff:
            try:
                # 预留 1 小时余量，防止 cp -p/备份恢复把 mtime 回拨导致漏行；
                # 多解析少量文件只会浪费一点 CPU，结果仍由 rows 的 ts 过滤决定。
                if os.stat(_request_transcript_path(path)).st_mtime < cutoff - 3600:
                    continue
            except OSError:
                pass
        try:
            data = _load_agy_conv_requests(path)
        except Exception:
            # 单个会话文件格式变化/损坏不能拖垮整页；跳过并计数，界面提示存在降级
            data = False
            skipped_files += 1
        if data:
            rows.extend(data)
    rows = [r for r in rows if r["ts"] >= cutoff]
    models = sorted({r["model"] for r in rows if r["model"]})
    if model:
        rows = [r for r in rows if r["model"] == model]
    if status:
        rows = [r for r in rows if r.get("status") == status]
    account_options: list = []
    # 注意别原地改 _REQ_FILE_CACHE 里的行：复制一份再打账号标记
    rows = [dict(r) for r in rows]
    attributed = switch_log is not None
    if attributed:
        mod_update.attribute_request_accounts(rows, switch_log or [])
        counts: dict = {}
        for r in rows:
            email = r.get("account") or ""
            if email:
                counts[email] = counts.get(email, 0) + 1
        account_options = [{"email": email, "count": count}
                           for email, count in sorted(counts.items(),
                                                      key=lambda kv: (-kv[1], kv[0].lower()))]
        if account:
            rows = [r for r in rows if (r.get("account") or "") == account]
    else:
        for r in rows:
            r["account"] = ""
    rows.sort(key=lambda r: r["ts"], reverse=True)
    total = len(rows)
    pages = max(1, (total + size - 1) // size)
    page = min(page, pages)
    start = (page - 1) * size
    paged = rows[start:start + size]
    today0 = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    week0 = today0 - 6 * 86400
    overall = _req_aggregate(rows)
    day = sum(1 for r in rows if r["ts"] >= today0)
    week = sum(1 for r in rows if r["ts"] >= week0)
    by_model = {}
    for r in rows:
        item = by_model.setdefault(r["model"] or "unknown",
                                   {"model": r["model"], "model_label": r["model_label"],
                                    "rows": []})
        item["rows"].append(r)
    model_stats = []
    for item in by_model.values():
        agg = _req_aggregate(item["rows"])
        agg["model"] = item["model"]
        agg["model_label"] = item["model_label"]
        model_stats.append(agg)
    model_stats.sort(key=lambda m: m["requests"], reverse=True)
    provider_stats = [dict(_req_aggregate(rows),
                           provider=  mod_state._REQ_PROVIDER_LABEL,
                           short=mod_state._REQ_PROVIDER_SHORT,
                           hint=mod_state._REQ_PROVIDER_HINT)]
    return {
        "ok": True, "days": days, "page": page, "size": size, "pages": pages,
        "total": total, "status": status,
        "account": account, "account_options": account_options,
        "skipped_files": skipped_files,
        "warnings": ({"skipped_files": skipped_files} if skipped_files else {}),
        "status_options": [200],
        "models": models,
        "model_options": [{"id": m["model"], "label": m["model_label"]}
                          for m in model_stats if m["model"]],
        "model_stats": model_stats,
        "provider_stats": provider_stats,
        "rows": paged,
        "stats": {
            "today": day, "week": week, "cost": overall["cost"],
            "avg_cost": overall["avg_cost"], "avg_hit": overall["hit_rate"],
            "avg_speed": overall["speed"], "suppliers": 1,
            "status_note": "会话日志不含 HTTP 状态码",
        },
        "note": "数据来源：agy 会话日志（brain/<会话>/.system_generated/logs/transcript_full.jsonl）"
                "的 token 与时间，加上原生会话库（steps + gen_metadata）记录的模型和毫秒级首字/流式耗时——"
                "每个模型请求一行。缓存写入 agy 不记录（—）；成本按公开价目表折算（非官方账单）。"
                "速度 / 首字 / 总耗时来自会话日志，不是代理实测，界面统一标 ≈。"
                "「账号」是按本工具的切号历史（时间区间）估算的——会话日志本身不记录账号，"
                "在别处重新登录 agy 的切换无法归属，显示为 —。",
    }
