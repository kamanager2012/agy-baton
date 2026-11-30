"""agy 日志解析与调用统计。"""
from __future__ import annotations

import re
import time
from pathlib import Path

from . import net as mod_net
from . import quota as mod_quota
from . import state as mod_state
from . import util as mod_util



def _day_start(ts: float) -> float:
    lt = time.localtime(ts)
    return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))



def _fmt_dt(ts: float) -> str:
    try:
        return time.strftime("%m-%d %H:%M:%S", time.localtime(ts))
    except (ValueError, OSError):
        return ""



def _log_ts(year: int, lm: "re.Match") -> float:
    _, mo, dd, hh, mi, ss, frac = lm.groups()
    try:
        base = time.mktime((year, int(mo), int(dd), int(hh), int(mi), int(ss), 0, 0, -1))
    except (ValueError, OverflowError):
        return 0.0
    return base + int(frac) / 1e6



def _parse_log_file(path: Path) -> list:
    """解析一份 agy 运行日志：账号/模型/会话 + 每次 v1internal 调用。"""
    m = re.match(r"cli-(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})", path.name)
    year = int(m.group(1)) if m else time.localtime().tm_year
    session = path.stem
    calls = []
    email = model = conv = ""
    prompt_len = 0
    try:
        fh = path.open("r", encoding="utf-8", errors="replace")
    except OSError:
        return calls
    pending_fail = None
    with fh:
        for line in fh:
            if pending_fail is not None:
                if mod_state.LOG_LINE_RE.match(line):
                    pending_fail = None
                else:
                    cm = mod_state.LOG_ERR_CODE_RE.search(line)
                    if cm:
                        pending_fail["code"] = int(cm.group(1))
                    mm = mod_state.LOG_ERR_MSG_RE.search(line)
                    if mm:
                        pending_fail["message"] = mm.group(1)[:200]
                    sm = mod_state.LOG_ERR_STATUS_RE.search(line)
                    if sm:
                        pending_fail["http_status"] = sm.group(1)
                    if line.strip() == "}":
                        pending_fail = None
                    continue
            if "Failed to make code assist backend request" in line:
                fm = mod_state.LOG_FAIL_RE.search(line)
                if fm:
                    lm = mod_state.LOG_LINE_RE.match(line)
                    url = fm.group(1)
                    endpoint = url.split("/v1internal:")[-1] if "/v1internal:" in url else url.rsplit("/", 1)[-1]
                    endpoint = endpoint.split("?")[0]
                    fail = {
                        "ts": _log_ts(year, lm) if lm else 0.0, "session": session,
                        "account": email, "endpoint": endpoint,
                        "generate": endpoint.startswith("streamGenerateContent")
                        or endpoint.startswith("generateContent"),
                        "model": model,
                "model_label": mod_quota.model_label(model), "conversation": conv, "prompt_len": 0,
                        "failed": True, "code": None, "message": "", "http_status": "",
                    }
                    calls.append(fail)
                    pending_fail = fail
                continue
            if "URL: https://" in line:
                lm = mod_state.LOG_LINE_RE.match(line)
                if not lm:
                    continue
                um = mod_state.LOG_URL_RE.search(line)
                if not um:
                    continue
                url = um.group(1)
                endpoint = url.split("/v1internal:")[-1] if "/v1internal:" in url else url.rsplit("/", 1)[-1]
                endpoint = endpoint.split("?")[0]
                calls.append({
                    "ts": _log_ts(year, lm), "session": session, "account": email,
                    "endpoint": endpoint,
                    "generate": endpoint.startswith("streamGenerateContent")
                    or endpoint.startswith("generateContent"),
                    "model": model, "conversation": conv, "prompt_len": prompt_len,
                    "failed": False, "code": None, "message": "", "http_status": "",
                })
            elif "authenticated successfully as" in line:
                am = mod_state.LOG_AUTH_RE.search(line)
                if am:
                    email = am.group(1)
            elif "model override to backend: label=" in line:
                mm = mod_state.LOG_MODEL_RE.search(line)
                if mm:
                    model = mm.group(1)
            elif "promptLength=" in line:
                pm = mod_state.LOG_PRINT_RE.search(line)
                if pm:
                    prompt_len = int(pm.group(1) or 0)
                    conv = pm.group(3) or conv
            elif "conversation " in line and (".go:" in line):
                cm = mod_state.LOG_CONV_RE.search(line)
                if cm:
                    conv = cm.group(1)
    return calls



def _log_files() -> list:
    try:
        return sorted(mod_state.LOG_DIR.glob("cli-*.log"))
    except OSError:
        return []



def _all_calls() -> list:
    files = _log_files()
    key = []
    for p in files:
        try:
            st = p.stat()
        except OSError:
            continue
        key.append((str(p), st.st_mtime_ns, st.st_size))
    key = tuple(key)
    with mod_state._CALLS_LOCK:
        if mod_state._CALLS_CACHE["key"] == key:
            return mod_state._CALLS_CACHE["calls"]
        calls = []
        for item in key:
            path, mtime, size = item
            cached = mod_state._LOG_FILE_CACHE.get(path)
            if cached and cached[0] == mtime and cached[1] == size:
                calls.extend(cached[2])
                continue
            parsed = _parse_log_file(Path(path))
            mod_state._LOG_FILE_CACHE[path] = (mtime, size, parsed)
            calls.extend(parsed)
        valid = {item[0] for item in key}
        for stale in [k for k in mod_state._LOG_FILE_CACHE if k not in valid]:
            mod_state._LOG_FILE_CACHE.pop(stale, None)
        calls.sort(key=lambda c: c["ts"], reverse=True)
        mod_state._CALLS_CACHE["key"] = key
        mod_state._CALLS_CACHE["calls"] = calls
        return calls



def _calls_stats(calls: list, days: int = 7) -> dict:
    """按账号汇总调用次数（只统计真正的模型生成调用）。"""
    t = mod_util.now()
    cutoff = 0.0 if days <= 0 else t - days * 86400      # days<=0：全部历史
    today0 = _day_start(t)
    day_keys = []
    if days > 0:
        for i in range(days - 1, -1, -1):
            day_keys.append(time.strftime("%m-%d", time.localtime(today0 - i * 86400)))
    accounts: dict[str, dict] = {}
    total_today = total_window = total_generate = 0
    total_failed = gen_failed = 0
    last_ts = 0.0
    for call in calls:
        if call.get("failed"):
            if call["ts"] >= cutoff:
                total_failed += 1
                acct = accounts.setdefault(call["account"] or "未知", {
                    "today": 0, "window": 0, "generate": 0, "failed": 0, "sessions": [],
                    "last": 0.0, "days": {k: 0 for k in day_keys}, "models": {},
                })
                acct["failed"] += 1
                if call["generate"]:
                    gen_failed += 1
            continue
        if not call["generate"]:
            continue
        total_generate += 1
        acct = accounts.setdefault(call["account"] or "未知", {
            "today": 0, "window": 0, "generate": 0, "failed": 0, "sessions": [],
            "last": 0.0, "days": {k: 0 for k in day_keys}, "models": {},
        })
        acct["generate"] += 1
        if call["ts"] >= cutoff:
            acct["window"] += 1
            total_window += 1
            day = time.strftime("%m-%d", time.localtime(call["ts"]))
            if day in acct["days"]:
                acct["days"][day] += 1
            if call["session"] not in acct["sessions"]:
                acct["sessions"].append(call["session"])
            if call["model"]:
                acct["models"][call["model"]] = acct["models"].get(call["model"], 0) + 1
        if call["ts"] >= today0:
            acct["today"] += 1
            total_today += 1
        if call["ts"] > acct["last"]:
            acct["last"] = call["ts"]
        if call["ts"] > last_ts:
            last_ts = call["ts"]
    totals = {
        "generate": total_generate,
        "today": total_today,
        "window": total_window,
        "failed": total_failed,
        "gen_failed": gen_failed,
        "success_rate": (round(total_generate / (total_generate + gen_failed) * 100, 1)
                         if (total_generate + gen_failed) else None),
        "success_rate_scope": "generate",
        "success_rate_note": ("生成成功率 = 生成调用 / (生成调用 + 生成失败)；"
                              "failed 含全部失败调用，gen_failed 仅生成失败"),
        "sessions": sum(len(a["sessions"]) for a in accounts.values()),
        "accounts": len(accounts),
        "last_call": last_ts,
        "last_call_text": _fmt_dt(last_ts) if last_ts else "无",
    }
    return {"accounts": accounts, "totals": totals, "days": day_keys,
            "days_global": {k: sum(a["days"].get(k, 0) for a in accounts.values()) for k in day_keys}}



def calls_payload(days: int = 7, limit: int = 200, account: str = "", kind: str = "",
                  offset: int = 0) -> dict:
    calls = _all_calls()
    t = mod_util.now()
    cutoff = t - days * 86400
    rows = [c for c in calls if c["ts"] >= cutoff]
    if account:
        rows = [c for c in rows if (c["account"] or "").lower() == account.lower()]
    if kind == "generate":
        rows = [c for c in rows if c["generate"]]
    elif kind == "other":
        rows = [c for c in rows if not c["generate"] and not c.get("failed")]
    elif kind == "failed":
        rows = [c for c in rows if c.get("failed")]
    stats = _calls_stats(calls, days)
    total = len(rows)
    offset = max(0, min(int(offset or 0), 10 ** 7))
    out = []
    for c in rows[offset:offset + limit]:
        out.append({
            "time": _fmt_dt(c["ts"]), "ts": c["ts"],
            "account": c["account"] or "未知",
            "endpoint": c["endpoint"], "generate": c["generate"],
            "model": c["model"] or "-", "conversation": c["conversation"][:8] if c["conversation"] else "",
            "prompt_len": c["prompt_len"], "session": c["session"],
            "failed": bool(c.get("failed")), "code": c.get("code"),
            "error": c.get("message") or "", "http_status": c.get("http_status") or "",
        })
    return {
        "ok": True, "days": days, "limit": limit, "offset": offset, "total": total,
        "calls": out, "stats": stats,
        "files": len(_log_files()), "log_dir": str(mod_state.LOG_DIR),
        "generated_at": t,
    }



def agy_available_models(store: dict, acct: dict) -> dict:
    """抓取 v1internal:fetchAvailableModels 的模型级额度（每个模型的 quotaInfo）。

    这是分组额度（retrieveUserQuotaSummary）之外的第二个数据源：
    - 返回每个模型的 remainingFraction / resetTime；
    - 无 quotaInfo 的模型表示该账号没有对应权限（例如 Pro 号上的 claude 模型）；
    - 同一额度池的模型会共享相同的 remainingFraction，可据此聚合成「池」。
    注意：AM 的 demote_model_scoped_quota 会把这层数据降权/隐藏，说明它不适合
    作为主视图，只适合作为补充细节。
    """
    cred = mod_quota.ensure_fresh(store, acct)
    token = cred["token"]["access_token"]
    status, data = mod_net.http_json(mod_state.API_BASE + ":fetchAvailableModels", {}, token=token,
                             ua=mod_quota.user_agent())
    if status != 200 or not isinstance(data, dict):
        return {"ok": False, "error": f"HTTP {status}"}
    rows = []
    for mid, info in (data.get("models") or {}).items():
        qi = (info or {}).get("quotaInfo") or {}
        frac = qi.get("remainingFraction")
        rows.append({
            "model": mid,
            "label": mod_quota.model_label(mid),
            "remaining": frac,
            "used": round(1 - frac, 4) if isinstance(frac, (int, float)) else None,
            "reset": qi.get("resetTime"),
            "provider": (info or {}).get("modelProvider"),
            "max_tokens": (info or {}).get("maxTokens"),
            "tag": (info or {}).get("tagTitle"),
        })
    rows.sort(key=lambda r: (r["remaining"] is None, r["remaining"] if r["remaining"] is not None else 9))
    return {"ok": True, "count": len(rows), "rows": rows}
