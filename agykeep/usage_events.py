"""token 事件与 protobuf 解析。"""
from __future__ import annotations

import os
import sqlite3
import urllib.request
from datetime import datetime, timedelta

from . import conversations as mod_conversations
from . import quota as mod_quota
from . import state as mod_state
from . import usage_hours as mod_usage_hours



def _model_price(model: str):
    low = (model or "").lower()
    for key, pin, pout, pcache in mod_state.MODEL_PRICES:
        if key in low:
            return pin, pout, pcache
    return 1.5, 9.0, 0.15



def _decode_proto_varint(data, offset):
    val = 0
    shift = 0
    for _ in range(mod_state._PROTO_VARINT_MAX_BYTES):
        if offset >= len(data):
            break
        b = data[offset]
        offset += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, offset
        shift += 7
    raise ValueError("varint 超过 64 位，当坏数据处理")



def _parse_proto_fields(data):
    i = 0
    fields = []
    while i < len(data):
        try:
            key, i = _decode_proto_varint(data, i)
            field_num = key >> 3
            wire_type = key & 0x7
            if wire_type == 0:
                val, i = _decode_proto_varint(data, i)
            elif wire_type == 2:
                length, i = _decode_proto_varint(data, i)
                if length < 0 or i + length > len(data):
                    break
                val = data[i:i + length]
                i += length
            elif wire_type in (1, 5):
                width = 8 if wire_type == 1 else 4
                if i + width > len(data):
                    break
                val = data[i:i + width]
                i += width
            else:
                break
        except Exception:
            break
        fields.append((field_num, wire_type, val))
    return fields



def _decode_packed_varints(data):
    values = []
    offset = 0
    while offset < len(data):
        value, offset = _decode_proto_varint(data, offset)
        values.append(value)
    return values



def _agy_gen_step(record, fallback_ts=None):
    """解一条生成记录 -> (model, input, output, cached, thoughts, ts)；解不出返回 None。"""
    model = "unknown"
    inp = out = cached = thoughts = 0
    ts = None
    for fn, wt, val in _parse_proto_fields(record):
        if fn == 19 and wt == 2:
            try:
                model = val.decode("utf-8")
            except UnicodeDecodeError:
                pass
        elif fn == 4 and wt == 2:
            for tfn, twt, tval in _parse_proto_fields(val):
                if twt != 0:
                    continue
                if tfn == 2:
                    inp = tval
                elif tfn == 3:
                    out = tval
                elif tfn == 5:
                    cached = tval
                elif tfn == 9:
                    thoughts = tval
        elif fn == 9 and wt == 2:
            for tfn, twt, tval in _parse_proto_fields(val):
                if tfn == 4 and twt == 2:
                    for stfn, stwt, stval in _parse_proto_fields(tval):
                        if stfn == 1 and stwt == 0:
                            ts = stval
    if not isinstance(ts, int) or not (mod_state._AGY_MIN_TS <= ts <= 1 << 34):
        ts = fallback_ts
    if not isinstance(ts, int) or not (mod_state._AGY_MIN_TS <= ts <= 1 << 34):
        return None
    if max(inp, out, cached, thoughts) > mod_state._AGY_MAX_TOKENS:
        return None
    if not model or len(model) > 120 or not model.isprintable():
        model = "unknown"
    return model, inp, out, cached, thoughts, ts



def _agy_step_timestamp(metadata):
    for fn, wt, val in _parse_proto_fields(metadata or b""):
        if fn != 1 or wt != 2:
            continue
        for sfn, swt, sval in _parse_proto_fields(val):
            if sfn == 1 and swt == 0 and mod_state._AGY_MIN_TS <= sval <= 1 << 34:
                return sval
    return None



def _step_timing(metadata):
    """steps.metadata -> {1: 创建, 6: 流结束, 7/8/32: 落盘} 的整秒时间戳。"""
    timing = {}
    for fn, wt, val in _parse_proto_fields(metadata or b""):
        if fn not in (1, 6, 7, 8, 32) or wt != 2:
            continue
        for sfn, swt, sval in _parse_proto_fields(val):
            if sfn == 1 and swt == 0 and mod_state._AGY_MIN_TS <= sval <= 1 << 34:
                timing[fn] = sval
                break
    return timing



def _gen_last_step(payload):
    """生成记录的 payload 里 field 20 携带 last_step_index（对应 steps.idx+1）。"""
    for fn, wt, val in _parse_proto_fields(payload or b""):
        if fn != 20 or wt != 2:
            continue
        key = raw = None
        for sfn, swt, sval in _parse_proto_fields(val):
            if sfn == 1 and swt == 2:
                key = sval
            elif sfn == 2 and swt == 2:
                raw = sval
        if key == b"last_step_index" and raw:
            try:
                return int(bytes(raw).decode("ascii"))
            except (ValueError, UnicodeDecodeError):
                return None
    return None



def _agy_project_of(blob_rows) -> str:
    """从 trajectory_metadata_blob 里取工作区路径；多轨迹时取出现最多的那个。"""
    counts: dict[str, int] = {}
    for row in blob_rows or []:
        data = row[0] if isinstance(row, (tuple, list)) and row else row
        if not isinstance(data, (bytes, bytearray)):
            continue
        m = mod_state._PROJECT_RE.search(data)
        if not m:
            continue
        try:
            raw = urllib.parse.unquote(m.group(1).decode("utf-8", "replace"))
        except Exception:
            continue
        if raw:
            counts[raw] = counts.get(raw, 0) + 1
    return max(counts, key=counts.get) if counts else ""



def _load_agy_conv_usage(path: str):
    """解析单个 conversation db -> {date: {in,out,cached,thoughts,models}}。

    返回 None = 合法但没有任何生成记录（空会话）；返回 False = 打开/查询失败。
    """
    conn = None
    blob_rows = []
    try:
        uri = "file:" + urllib.parse.quote(path) + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=1.5)
        rows = conn.execute("SELECT idx, data FROM gen_metadata ORDER BY idx ASC").fetchall()
        try:
            step_rows = conn.execute("SELECT idx, metadata FROM steps").fetchall()
        except sqlite3.Error:
            step_rows = []
        try:
            blob_rows = conn.execute("SELECT data FROM trajectory_metadata_blob").fetchall()
        except sqlite3.Error:
            blob_rows = []
    except Exception:
        return False
    finally:
        if conn is not None:
            conn.close()
    step_ts = {}
    step_timing = {}
    for idx, meta in step_rows:
        try:
            t = _agy_step_timestamp(meta)
        except Exception:
            t = None
        if t:
            step_ts[int(idx)] = t
        try:
            step_timing[int(idx)] = _step_timing(meta)
        except Exception:
            step_timing[int(idx)] = {}
    days: dict[str, dict] = {}
    events = []
    prev_persist = None
    for idx, data in rows:
        if not data:
            continue
        fields = _parse_proto_fields(data)
        refs = []
        for fn, wt, val in fields:
            if fn == 2 and wt == 2:
                try:
                    refs.extend(_decode_packed_varints(val))
                except ValueError:
                    pass
        fallback = next((step_ts[r] for r in refs if step_ts.get(r)), None)
        for fn, wt, val in fields:
            if fn != 1 or wt != 2:
                continue
            try:
                step = _agy_gen_step(val, fallback_ts=fallback)
            except Exception:
                step = None
            if not step:
                continue
            model, inp, out, cached, thoughts, ts = step
            # 本条请求的步骤时间：创建 / 流结束 / 落盘
            total = ttft = None
            last_step = _gen_last_step(val)
            timing = step_timing.get(last_step + 1 if last_step is not None else -1) or {}
            start = timing.get(1) or ts
            persist = max((timing.get(k) for k in (7, 8, 32) if timing.get(k)), default=None)
            if persist and 0.2 <= persist - start <= 3600:
                total = persist - start
                if prev_persist and 0 <= start - prev_persist <= 600:
                    ttft = start - prev_persist
            if persist:
                prev_persist = persist
            elif start:
                prev_persist = start
            events.append((start, model, inp, out, cached, thoughts, total, ttft))
            date_key = datetime.fromtimestamp(start).strftime("%Y-%m-%d")
            day = days.setdefault(date_key, {"in": 0, "out": 0, "cached": 0,
                                             "thoughts": 0, "models": {}, "hours": [0] * 24})
            hour = datetime.fromtimestamp(start).hour
            day["in"] += inp
            day["out"] += out
            day["cached"] += cached
            day["thoughts"] += thoughts
            day["hours"][hour] += inp + out + thoughts
            mu = day["models"].setdefault(model, {"in": 0, "out": 0, "cached": 0,
                                                  "thoughts": 0, "runs": 0})
            mu["in"] += inp
            mu["out"] += out
            mu["cached"] += cached
            mu["thoughts"] += thoughts
            mu["runs"] += 1
    if not days:
        return None
    return {"days": days, "events": events, "project": _agy_project_of(blob_rows)}



def _model_performance(rows: list[dict]) -> list[dict]:
    grouped: dict[str, dict] = {}
    for row in rows:
        model = str(row.get("model") or "unknown")
        item = grouped.setdefault(model, {"model": model, "samples": 0, "speeds": [], "durations": []})
        item["samples"] += 1
        if row.get("speed"):
            item["speeds"].append(float(row["speed"]))
        if row.get("dur"):
            item["durations"].append(float(row["dur"]))
    out = []
    for model, item in grouped.items():
        out.append({
            "model": model,
            "samples": item["samples"],
            "speed_samples": len(item["speeds"]),
            "p50_tps": mod_conversations._percentile(item["speeds"], 0.5),
            "p95_tps": mod_conversations._percentile(item["speeds"], 0.95),
            "p50_seconds": mod_conversations._percentile(item["durations"], 0.5),
            "p95_seconds": mod_conversations._percentile(item["durations"], 0.95),
        })
    out.sort(key=lambda x: (-x["samples"], x["model"]))
    return out



def agy_token_events(days: int = 7, limit: int = 200) -> dict:
    """逐请求明细（时间倒序）：每次生成的模型、token、成本、缓存命中率。"""
    global _AGY_USAGE_FILE_CACHE
    cutoff = 0.0 if days <= 0 else (datetime.now() - timedelta(days=days)).timestamp()
    agg = mod_usage_hours.agy_token_usage(days)          # 复用文件缓存，拿到已解析的结果
    rows = []
    with mod_state._AGY_USAGE_LOCK:
        cache = dict(mod_state._AGY_USAGE_FILE_CACHE)
    items = sorted(cache.items(), key=lambda kv: kv[1][0], reverse=True)
    for path, (_mt, _sz, payload) in items:
        if _mt < cutoff or not payload:
            continue
        if "events" not in payload:
            try:
                st = os.stat(path)
            except OSError:
                cache.pop(path, None)
                continue
            if st.st_mtime < cutoff:
                continue
            payload = _load_agy_conv_usage(path)
            cache[path] = (st.st_mtime, st.st_size, payload)
            if not payload:
                continue
        for ev in payload.get("events") or []:
            # 事件元组以 6 个统计字段开头，后面可能追加耗时字段；按长度取，别写死等号右边。
            if len(ev) < 6:
                continue
            ts, model, inp, out, cached, thoughts = ev[:6]
            total = ev[6] if len(ev) > 6 else None
            ttft = ev[7] if len(ev) > 7 else None
            if ts < cutoff:
                continue
            pin, pout, pcache = _model_price(model)
            cost = (inp / 1e6 * pin + cached / 1e6 * pcache
                    + (out + thoughts) / 1e6 * pout)
            total_in = inp + cached
            rows.append({
                "ts": int(ts),
                "time": datetime.fromtimestamp(ts).strftime("%m-%d %H:%M:%S"),
                "model": model, "model_label": mod_quota.model_label(model),
                "input": inp, "output": out, "cached": cached, "thoughts": thoughts,
                "cost": round(cost, 4),
                "hit_rate": round(cached / total_in * 100, 1) if total_in else None,
                "tokens": inp + cached + out + thoughts,
                "dur": round(total, 1) if total else None,
                "gap": round(ttft, 1) if ttft else None,
                "speed": (round((out + thoughts) / total) if total and total > 0.2
                          and (out + thoughts) >= 100 else None),
            })
        if len(rows) >= max(200, limit):
            break
    with mod_state._AGY_USAGE_LOCK:
        mod_state._AGY_USAGE_FILE_CACHE = cache
    mod_usage_hours._trim_usage_file_cache()
    rows.sort(key=lambda r: r["ts"], reverse=True)
    return {
        "ok": True,
        "days": days,
        "total": int((agg.get("totals") or {}).get("runs") or len(rows)),
        "rows": rows[:max(1, limit)],
        "performance": _model_performance(rows),
        "cost_by_day": agg.get("days_data") and {
            k: round(v.get("cost") or 0, 2) for k, v in agg["days_data"].items()},
        "note": "逐请求数据来自会话库 gen_metadata + steps。成本按公开价目表折算（非官方账单），"
                "agy 不记录缓存写入。总耗时 ≈ 创建到落盘，速度 ≈ 输出 ÷ 总耗时；"
                "「间隔」= 上一条落盘到本条创建，含工具/等待时间，仅供参考。"
                "agy 不记录真实首字（需要代理请求，项目明确不做）；带 ≈ 的均为步骤时间戳估算，精度到秒。",
    }
