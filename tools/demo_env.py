#!/usr/bin/env python3
"""构建隔离的合成演示环境 / Build an isolated synthetic demo environment.

生成的账号、邮箱、token、日志、会话库全部是假数据（`@example.com` + `demo` token），
用于文档截图、UI 演示和回归复现，不读写真实账号库。

    python3 tools/demo_env.py /tmp/agy-demo
    AGY_SWITCH_HOME=/tmp/agy-demo/config ... agy-switch serve --port 3912
"""
import base64
import json
import os
import random
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/agy-demo")
CONFIG_DIR = ROOT / "config"
random.seed(20261128)
NOW = datetime.now(timezone.utc)
NOW_TS = NOW.timestamp()


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def fake_jwt(email: str) -> str:
    header = b64(json.dumps({"alg": "none", "typ": "JWT"}).encode())
    payload = b64(json.dumps({
        "email": email, "sub": "demo-" + email.split("@")[0],
        "email_verified": True, "exp": int(NOW_TS + 3600),
    }).encode())
    return f"{header}.{payload}.demo"


def bucket(bid, label, family, family_order, cadence, minutes, order, remaining, reset, desc, window):
    used = round((1.0 - remaining) * 100, 1)
    short = label.replace("每周", "周").replace("5 小时", "5h")
    return {
        "id": bid, "label": label, "title": label, "short": short, "family": family,
        "cadence": cadence, "used_pct": used, "remaining": round(remaining, 6),
        "remaining_pct": round(remaining * 100, 1), "usage_known": True,
        "window_minutes": minutes, "reset": reset, "description": desc,
        "window": window, "family_order": family_order,
        "cadence_order": 0 if cadence == "5h" else 1,
        "bucket_order": order, "order": order,
    }


GEMINI_MODELS = ["gemini-4-neon", "gemini-4-carbon", "gemini-4-argon", "gemini-3.8-flash"]
CLAUDE_MODELS = ["claude-opus-5.5", "claude-sonnet-5.5"]
# (id, email, name, plan, group, tags, gemini-5h, gemini-weekly, claude-5h, claude-weekly)
ACCOUNTS = [
    ("a1", "alice.chen@example.com", "Alice Chen", "Google AI Pro", "Work", ["daily", "primary"], 0.82, 0.71, 0.63, 0.55),
    ("a2", "bob.wang@example.com", "Bob Wang", "Google AI Pro", "Work", ["daily"], 0.44, 0.52, 0.91, 0.80),
    ("a3", "carol.liu@example.com", "Carol Liu", "Google AI Ultra", "Personal", ["backup"], 0.97, 0.88, 0.42, 0.30),
    ("a4", "dave.zhang@example.com", "Dave Zhang", "Google AI Pro", "Personal", [], 0.16, 0.09, 0.75, 0.60),
    ("a5", "erin.zhao@example.com", "Erin Zhao", "Google AI Pro", "Work", ["test"], 0.66, 0.93, 0.0, 0.12),
    ("a6", "frank.sun@example.com", "Frank Sun", "Google AI Pro", "Archive", [], 0.30, 0.22, 0.58, 0.44),
]


def build_store():
    accounts = {}
    for i, (aid, email, name, plan, group, tags, *_rest) in enumerate(ACCOUNTS):
        cred = {
            "token": {
                "access_token": "ya29.demo." + aid,
                "token_type": "Bearer",
                "refresh_token": "1//demo-refresh-" + aid,
                "expiry": iso(NOW + timedelta(minutes=45)),
                "expires_in": 3599,
            },
            "auth_method": "oauth",
            "id_token": fake_jwt(email),
            "id_token_email": email,
        }
        accounts[aid] = {
            "id": aid, "created_at": iso(NOW - timedelta(days=40 - i * 3)),
            "email": email, "name": name, "sub": "demo-" + email.split("@")[0],
            "picture": "", "plan": plan, "credential": cred,
            "authenticated_at": iso(NOW - timedelta(days=3)),
            "last_synced_at": iso(NOW - timedelta(minutes=12 + i)),
            "requires_reauth": False,
            "last_switched_at": iso(NOW - timedelta(days=2, hours=i)),
            "last_refreshed_at": iso(NOW - timedelta(minutes=12 + i)),
            "_switch_verified": True, "_switch_files": [], "_switch_killed": 0, "_switch_restarted": 0,
            "agy_eligible": aid != "a6",
            "agy_ineligible_code": "" if aid != "a6" else "UNSUPPORTED_LOCATION",
            "agy_ineligible_reason": "" if aid != "a6" else "Antigravity is not available in your country or region.",
            "agy_checked_at": iso(NOW - timedelta(hours=5)),
            "tags": tags, "group": group, "sort_order": i, "priority": 10 + i * 10,
        }
    return {"version": 1, "active": "a1", "accounts": accounts,
            "settings": {"keyring": False, "full_sync": False, "restart_after_switch": False,
                         "notify": False, "auto_switch": False, "auto_switch_quota": False,
                         "language": "zh", "auto_switch_strategy": "best",
                         "auto_switch_threshold": 0.0, "auto_switch_cooldown": 600,
                         "auto_switch_max_hops": 3, "auto_switch_idle_only": True,
                         "auto_switch_idle_seconds": 120, "auto_switch_reserve": 0.0},
            "last_switch": {"ts": NOW_TS - 7200, "email": "alice.chen@example.com"}}


def build_quotas():
    out = {}
    for i, (aid, _email, _name, plan, _group, _tags, g5, gw, c5, cw) in enumerate(ACCOUNTS):
        models = []
        for m in GEMINI_MODELS:
            models.append({"model": m, "label": m, "remaining": round(gw, 4),
                           "reset": iso(NOW + timedelta(days=2 + i % 3)),
                           "provider": "GOOGLE", "max_tokens": 1000000, "tag": "Gemini"})
        for m in CLAUDE_MODELS:
            models.append({"model": m, "label": m, "remaining": round(cw, 4),
                           "reset": iso(NOW + timedelta(days=2 + i % 3)),
                           "provider": "ANTHROPIC", "max_tokens": 200000, "tag": "Claude"})
        groups = [
            {"name": "Gemini Models", "family": "Gemini", "family_order": 0,
             "description": "Models within this group: Gemini 4 Neon, Gemini 4 Carbon, Gemini 4 Argon, Gemini 3.8 Flash",
             "models": GEMINI_MODELS, "buckets": [
                 bucket("gemini-5h", "Gemini 5 小时", "Gemini", 0, "5h", 300, 0, g5,
                        iso(NOW + timedelta(minutes=95 + i * 13)),
                        "You have used some of your 5-hour limit, it will fully refresh soon.", "5h"),
                 bucket("gemini-weekly", "Gemini 每周", "Gemini", 0, "周", 10080, 1, gw,
                        iso(NOW + timedelta(days=3, hours=6 + i)),
                        "You have used some of your weekly limit, it will fully refresh in a few days.", "weekly"),
             ]},
            {"name": "Claude and GPT models", "family": "Claude/GPT", "family_order": 1,
             "description": "Models within this group: Claude Opus 5.5, Claude Sonnet 5.5",
             "models": CLAUDE_MODELS, "buckets": [
                 bucket("3p-5h", "Claude/GPT 5 小时", "Claude/GPT", 1, "5h", 300, 0, c5,
                        iso(NOW + timedelta(minutes=140 + i * 17)),
                        "You have used some of your 5-hour limit, it will fully refresh soon.", "5h"),
                 bucket("3p-weekly", "Claude/GPT 每周", "Claude/GPT", 1, "周", 10080, 1, cw,
                        iso(NOW + timedelta(days=4, hours=3 + i)),
                        "You have used some of your weekly limit, it will fully refresh in a few days.", "weekly"),
             ]},
        ]
        pro = "Pro" in plan
        out[aid] = {"groups": groups, "plan": plan,
                    "tier": "g1-pro-tier" if pro else "g1-ultra-tier",
                    "tier_kind": "pro" if pro else "ultra",
                    "tier_priority": 2 if pro else 1,
                    "has_5h": True, "note": "", "models": models,
                    "fetched_at": iso(NOW),
                    "agy_eligible": aid != "a6",
                    "agy_ineligible_code": "" if aid != "a6" else "UNSUPPORTED_LOCATION",
                    "agy_ineligible_reason": "" if aid != "a6" else "Antigravity is not available in your country or region.",
                    "_ts": NOW_TS + 3600}
    return out


def pb_varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def pb(num: int, wire: int, payload) -> bytes:
    tag = pb_varint((num << 3) | wire)
    if wire == 0:
        return tag + pb_varint(int(payload))
    if wire == 2:
        if isinstance(payload, str):
            payload = payload.encode()
        return tag + pb_varint(len(payload)) + payload
    raise ValueError(wire)


def ts_body(sec: float) -> bytes:
    whole = int(sec)
    return pb(1, 0, whole) + pb(2, 0, int(round((sec - whole) * 1e9)))


def step_meta(start: float, end: float, persist: float) -> bytes:
    return (pb(1, 2, ts_body(start)) + pb(6, 2, ts_body(end)) +
            pb(7, 2, ts_body(persist)) + pb(8, 2, ts_body(persist)) + pb(32, 2, ts_body(persist)))


def duration_msg(ms: int) -> bytes:
    return pb(1, 0, int(ms) // 1000) + pb(2, 0, (int(ms) % 1000) * 1_000_000)


def gen_record(model: str, inp: int, out: int, cached: int, thoughts: int, ts: int, ref: int,
               first_ms: int = 0, stream_ms: int = 0, last_step: int = 0) -> bytes:
    usage = pb(2, 0, inp) + pb(3, 0, out) + pb(5, 0, cached) + pb(9, 0, thoughts)
    clock = pb(4, 2, pb(1, 0, int(ts)))
    meta = pb(20, 2, pb(1, 2, b"last_step_index") + pb(2, 2, str(last_step).encode()))
    timing = pb(11, 2, duration_msg(first_ms)) + pb(12, 2, duration_msg(stream_ms))
    response_meta = pb(19, 2, model) + pb(21, 2, model.replace("-", " ").title())
    step = response_meta + timing + pb(4, 2, usage) + pb(9, 2, clock) + meta
    return pb(1, 2, step) + pb(2, 2, pb_varint(ref))


def gen_step_meta(step: int, ref: int, start: float, end: float, persist: float) -> bytes:
    ref_msg = (pb(1, 2, b"demo-step-" + str(step).encode()) + pb(2, 0, step) + pb(3, 0, ref))
    return step_meta(start, end, persist) + pb(20, 2, ref_msg)


CONV_TITLES = [
    ("11111111-1111-4111-8111-111111111111", "Reverse-engineering the agy quota API"),
    ("22222222-2222-4222-8222-222222222222", "Fix WSL cross-drive workspace matching"),
    ("33333333-3333-4333-8333-333333333333", "Design the account switcher UI"),
    ("44444444-4444-4444-8444-444444444444", "Token usage ledger prototype"),
    ("55555555-5555-4555-8555-555555555555", "Auto-switch on 429 backoff"),
    ("66666666-6666-4666-8666-666666666666", "Write bilingual release notes"),
]


def build_usage_db(path: Path, conv_idx: int, days_ago: int, events) -> None:
    """原生会话库（模型 + 毫秒级首字/流式耗时）与 brain transcript（token 账本）。"""
    con = sqlite3.connect(str(path))
    try:
        con.execute("CREATE TABLE gen_metadata(idx INTEGER, data BLOB, size INTEGER)")
        con.execute("CREATE TABLE steps(idx INTEGER, step_type INTEGER, metadata BLOB)")
        con.execute("CREATE TABLE trajectory_metadata_blob(data BLOB)")
        for i, (model, inp, out, cached, thoughts, ts, dur) in enumerate(events):
            first_ms = random.randint(1200, min(9000, max(1500, int(dur * 600))))
            stream_ms = max(300, int(dur * 1000) - first_ms)
            data = gen_record(model, inp, out, cached, thoughts, ts, i,
                              first_ms=first_ms, stream_ms=stream_ms, last_step=i - 1)
            con.execute("INSERT INTO gen_metadata(idx, data, size) VALUES (?,?,?)", (i, data, len(data)))
            con.execute("INSERT INTO steps(idx, step_type, metadata) VALUES (?,?,?)",
                        (i, 15, gen_step_meta(i, i, ts, ts + dur, ts + dur + 0.2)))
        project = ["alpha", "beta", "gamma"][conv_idx % 3]
        con.execute("INSERT INTO trajectory_metadata_blob(data) VALUES (?)",
                    (b"\x12#file:///home/demo/projects/" + project.encode(),))
        con.commit()
    finally:
        con.close()
    stamp = NOW_TS - days_ago * 86400
    os.utime(path, (stamp, stamp))


def build_transcript(conv_dir: Path, cid: str, days_ago: int, events) -> None:
    """会话日志：一个模型请求一行，token 都在这里（与 cc-switch 的 agy 导入同源）。"""
    logs = conv_dir.parent / "brain" / cid / ".system_generated" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    lines = []
    for step, (model, inp, out, cached, thoughts, ts, _dur) in enumerate(events):
        created = datetime.fromtimestamp(ts, tz=timezone.utc)
        lines.append(json.dumps({
            "step_index": step, "source": "MODEL", "type": "PLANNER_RESPONSE",
            "status": "DONE", "created_at": iso(created),
            "input_tokens": inp, "output_tokens": out,
            "cache_read_tokens": cached, "thinking": "" if not thoughts else "thinking...",
        }, ensure_ascii=False))
    path = logs / "transcript_full.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    stamp = NOW_TS - days_ago * 86400
    os.utime(path, (stamp, stamp))


def build_conversations(gemini: Path) -> None:
    conv_dir = gemini / "antigravity-cli" / "conversations"
    conv_dir.mkdir(parents=True, exist_ok=True)
    models = GEMINI_MODELS + CLAUDE_MODELS
    for idx, (cid, _title) in enumerate(CONV_TITLES):
        events = []
        ts = NOW_TS - 3600 * 2 - idx * 86400 - idx * 3600
        for j in range(18 + idx * 5):
            inp = random.randint(700, 6000)
            out = random.randint(80, 900)
            thoughts = random.randint(0, 300)
            dur = round(min(90.0, max(2.0, (out + thoughts) / random.uniform(60.0, 260.0))), 2)
            events.append((models[(j + idx) % len(models)], inp, out,
                           int(inp * random.uniform(0.2, 0.85)), thoughts, int(ts), dur))
            ts += dur + random.uniform(1.5, 28.0)
        build_usage_db(conv_dir / f"{cid}.db", idx, idx + 1, events)
        build_transcript(conv_dir, cid, idx + 1, events)


def build_logs(gemini: Path) -> None:
    log_dir = gemini / "antigravity-cli" / "log"
    log_dir.mkdir(parents=True, exist_ok=True)
    models = GEMINI_MODELS + CLAUDE_MODELS
    emails = [a[1] for a in ACCOUNTS]
    for day in range(7):
        day_dt = NOW - timedelta(days=6 - day)
        prefix = day_dt.strftime("%m%d")
        count = 22 + day * 5
        account = emails[day % len(emails)]
        lines = [f'I{prefix} 09:12:0{day}.123456 1555123 main.go:88] authenticated successfully as {account}',
                 f'I{prefix} 09:12:1{day}.223456 1555123 backend.go:120] Propagating selected model override to backend: label="{models[day % len(models)]}"']
        for i in range(count):
            sec = 12 * 60 + i * 137
            hh, mm, ss = 10 + sec // 3600, (sec % 3600) // 60, sec % 60
            cid = CONV_TITLES[i % len(CONV_TITLES)][0]
            model = models[(i + day) % len(models)]
            lines.append(f'I{prefix} {hh:02d}:{mm:02d}:{ss:02d}.{300000 + i:06d} 1555123 chat.go:401] propagating: promptLength={random.randint(400, 5200)}, model="{model}", conversationID="{cid}"')
            if i % 41 == 17:
                lines.append(f'E{prefix} {hh:02d}:{mm:02d}:{ss:02d}.{400000 + i:06d} 1555123 http.go:210] Failed to make code assist backend request (https://daily-cloudcode-pa.googleapis.com/v1internal:streamGenerateContent?alt=sse)')
                lines += ['    {', '      "error": {', '        "code": 429,',
                          '        "message": "Resource has been exhausted (e.g. check quota).",',
                          '        "status": "RESOURCE_EXHAUSTED"', '      }', '    }']
            else:
                endpoint = "streamGenerateContent" if i % 4 else "loadCodeAssist"
                lines.append(f'I{prefix} {hh:02d}:{mm:02d}:{ss:02d}.{500000 + i:06d} 1555123 http.go:88] URL: https://daily-cloudcode-pa.googleapis.com/v1internal:{endpoint}?alt=sse')
        (log_dir / f"cli-{day_dt.strftime('%Y%m%d_%H%M%S')}.log").write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_summaries(gemini: Path) -> None:
    db = gemini / "antigravity-cli" / "conversation_summaries.db"
    if db.exists():
        db.unlink()
    con = sqlite3.connect(str(db))
    try:
        con.execute("CREATE TABLE conversation_summaries(conversation_id TEXT, title TEXT, preview TEXT, step_count INTEGER, last_modified_time TEXT)")
        for i, (cid, title) in enumerate(CONV_TITLES):
            con.execute("INSERT INTO conversation_summaries VALUES (?,?,?,?,?)",
                        (cid, title, "", 12 + i * 7, iso(NOW - timedelta(hours=6 + i * 9))))
        con.commit()
    finally:
        con.close()


def build_quota_history() -> None:
    rows = []
    for hour in range(0, 7 * 24, 6):
        ts = NOW_TS - hour * 3600
        for i, (aid, email, _name, plan, _g, _t, g5, gw, c5, cw) in enumerate(ACCOUNTS):
            decay = min(0.9, hour * 0.004)
            rows.append({"ts": round(ts, 1), "id": aid, "email": email, "plan": plan,
                         "buckets": {"gemini-5h": round(max(0.02, g5 - decay), 4),
                                     "gemini-weekly": round(max(0.01, gw - decay * 0.35), 4),
                                     "3p-5h": round(max(0.0, c5 - decay * 0.6), 4),
                                     "3p-weekly": round(max(0.0, cw - decay * 0.2), 4)}})
    (CONFIG_DIR / "quota_history.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")


def main() -> None:
    gemini = ROOT / "gemini"
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    (gemini / "antigravity-cli").mkdir(parents=True, exist_ok=True)
    store = build_store()
    (CONFIG_DIR / "accounts.json").write_text(json.dumps(store, ensure_ascii=False, indent=1), encoding="utf-8")
    (CONFIG_DIR / "quota_cache.json").write_text(json.dumps(build_quotas(), ensure_ascii=False), encoding="utf-8")
    live = store["accounts"]["a1"]["credential"]
    (gemini / "antigravity-cli" / "antigravity-oauth-token").write_text(json.dumps(live, ensure_ascii=False), encoding="utf-8")
    build_logs(gemini)
    build_conversations(gemini)
    build_summaries(gemini)
    build_quota_history()
    print("demo root:", ROOT)
    for key, val in {
        "AGY_SWITCH_HOME": CONFIG_DIR,
        "AGY_GEMINI_DIR": gemini,
        "AGY_SWITCH_LIVE": gemini / "antigravity-cli" / "antigravity-oauth-token",
        "AGY_LOG_DIR": gemini / "antigravity-cli" / "log",
        "AGY_CONVERSATIONS_DIR": gemini / "antigravity-cli" / "conversations",
        "AGY_CONVERSATION_DB": gemini / "antigravity-cli" / "conversation_summaries.db",
    }.items():
        print(f"  {key}={val}")


main()
