"""本地 conversation DB 阅读器。"""
from __future__ import annotations

import glob
import json
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

from . import accounts as mod_accounts
from . import calls as mod_calls
from . import credentials as mod_credentials
from . import import_am as mod_import_am
from . import notify as mod_notify
from . import profiles as mod_profiles
from . import quota as mod_quota
from . import quota_stats as mod_quota_stats
from . import state as mod_state
from . import switch as mod_switch
from . import usage_hours as mod_usage_hours
from . import util as mod_util



def _iso_ts(value) -> float:
    """把 conversation_summaries 的 ISO/数字时间转成 Unix 时间戳（容忍纳秒）。"""
    if value is None or value == "":
        return 0.0
    if isinstance(value, (int, float)):
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0
    txt = str(value).strip()
    if txt.endswith("Z"):
        txt = txt[:-1] + "+00:00"
    m = re.match(r"^(.*?\.\d{6})\d+(.*)$", txt)
    if m:
        txt = m.group(1) + m.group(2)
    try:
        return datetime.fromisoformat(txt).timestamp()
    except ValueError:
        return 0.0



def list_conversations(limit: int = 10) -> list:
    """agy 本地对话历史（conversation_summaries.db）；切号后用 agy --continue 续接同一对话。"""
    limit = max(1, min(100, int(limit or 10)))
    t = time.time()
    with mod_state._CONV_LOCK:
        if mod_state._CONV_CACHE["rows"] and t - mod_state._CONV_CACHE["ts"] < 20:
            return mod_state._CONV_CACHE["rows"][:limit]
    rows: list = []
    if mod_state.CONVERSATION_DB.exists():
        try:
            import sqlite3
            con = sqlite3.connect(f"file:{mod_state.CONVERSATION_DB}?mode=ro", uri=True, timeout=2)
            try:
                cur = con.execute(
                    "SELECT conversation_id, title, preview, step_count, last_modified_time "
                    "FROM conversation_summaries ORDER BY last_modified_time DESC LIMIT ?",
                    (max(limit, 30),))
                for cid, title, preview, steps, mtime in cur.fetchall():
                    ts = _iso_ts(mtime)
                    rows.append({
                        "id": cid or "",
                        "short": (cid or "")[:8],
                        "title": (title or preview or "(无标题)").strip()[:80],
                        "steps": int(steps or 0),
                        "modified": ts,
                        "modified_text": mod_calls._fmt_dt(ts) if ts else "",
                    })
            finally:
                con.close()
        except Exception:
            rows = []
    with mod_state._CONV_LOCK:
        mod_state._CONV_CACHE.update({"ts": t, "rows": rows})
    return rows[:limit]



# ---------------------------------------------------------------- 会话阅读器（conversations/<id>.db）
# agy 把每轮对话写成 protobuf 步骤：type 14=用户输入、15=模型输出/工具调用、17=错误、132=工具结果。
# 只解析需要的字段，不依赖 protoc，也不改动数据库（一律 mode=ro）。

def _pb_varint(buf: bytes, i: int) -> tuple[int, int]:
    shift = val = 0
    while True:
        c = buf[i]
        i += 1
        val |= (c & 0x7F) << shift
        if not c & 0x80:
            return val, i
        shift += 7
        if shift > 63:
            raise ValueError("varint too long")



def _pb_printable(buf: bytes) -> str:
    """只有「纯文本」子串才当字符串，避免把嵌套 protobuf 误判成文本。"""
    try:
        text = buf.decode("utf-8")
    except Exception:
        return ""
    if not text.strip():
        return ""
    for ch in text:
        if not ch.isprintable() and ch not in "\n\t\r":
            return ""
    return text



def _pb_walk(buf: bytes, i: int = 0, depth: int = 0, out: dict | None = None,
             maxdepth: int = 6, path: str = "") -> dict:
    """极简 protobuf 解码：路径 -> ("t", 文本) / ("v", 整数)。"""
    out = {} if out is None else out
    while i < len(buf):
        try:
            tag, i = _pb_varint(buf, i)
        except Exception:
            return out
        fn, wt = tag >> 3, tag & 7
        if wt == 0:
            try:
                val, i = _pb_varint(buf, i)
            except Exception:
                return out
            out[path + "." + str(fn)] = ("v", val)
        elif wt == 2:
            try:
                ln, i = _pb_varint(buf, i)
            except Exception:
                return out
            if ln > len(buf) - i:
                return out
            sub = buf[i:i + ln]
            i += ln
            text = _pb_printable(sub)
            if text and len(text.strip()) >= 2:
                out[path + "." + str(fn)] = ("t", text.strip())
            elif depth < maxdepth and ln >= 2:
                _pb_walk(sub, 0, depth + 1, out, maxdepth, path + "." + str(fn))
        elif wt == 5:
            i += 4
        elif wt == 1:
            i += 8
        else:
            return out
    return out



def _pb_text(fields: dict, *paths: str) -> str:
    for path in paths:
        item = fields.get(path)
        if item and item[0] == "t" and item[1].strip():
            return item[1].strip()
    return ""



def _pb_ts(fields: dict) -> float:
    sec = fields.get(".5.1.1")
    nano = fields.get(".5.1.2")
    if sec and sec[0] == "v":
        return float(sec[1]) + (float(nano[1]) / 1e9 if nano and nano[0] == "v" else 0.0)
    return 0.0



def conversation_db_path(cid: str) -> Path | None:
    if not mod_state.CONV_ID_RE.fullmatch(str(cid or "")):
        return None
    for folder in mod_usage_hours._agy_conv_dirs():
        path = Path(folder) / (cid + ".db")
        if path.is_file():
            return path
    return None



def _conversation_summary(cid: str) -> dict:
    out = {"title": "", "steps": 0, "modified_text": "", "workspace": ""}
    if not mod_state.CONVERSATION_DB.exists():
        return out
    try:
        con = sqlite3.connect("file:%s?mode=ro" % mod_state.CONVERSATION_DB, uri=True, timeout=2)
        try:
            row = con.execute(
                "SELECT title, preview, step_count, last_modified_time, workspace_uris "
                "FROM conversation_summaries WHERE conversation_id=? LIMIT 1", (cid,)).fetchone()
        finally:
            con.close()
        if row:
            ts = _iso_ts(row[3])
            out["title"] = (row[0] or row[1] or "").strip()[:120]
            out["steps"] = int(row[2] or 0)
            out["modified_text"] = mod_calls._fmt_dt(ts) if ts else ""
            try:
                uris = json.loads(row[4] or "[]")
                if isinstance(uris, list) and uris:
                    out["workspace"] = urllib.parse.unquote(str(uris[0]).replace("file://", ""))
            except Exception:
                pass
    except Exception:
        pass
    return out



def _clip_text(text: str, limit: int = 6000) -> str:
    text = str(text or "").strip()
    return text if len(text) <= limit else text[:limit] + "\n…（已截断 %d 字）" % (len(text) - limit)



def _parse_conv_step(idx: int, step_type: int, payload: bytes | None) -> dict | None:
    if not payload:
        return None
    fields = _pb_walk(payload)
    ts = _pb_ts(fields)
    if step_type == 14:
        text = _pb_text(fields, ".19.2")
        return {"idx": idx, "role": "user", "text": _clip_text(text), "ts": ts} if text else None
    if step_type == 15:
        text = _pb_text(fields, ".20.1", ".20.3")
        tool = _pb_text(fields, ".20.7.2")
        command = _pb_text(fields, ".20.7.3")
        if not text and not tool:
            return None
        return {"idx": idx, "role": "assistant", "text": _clip_text(text),
                "tool": tool, "command": _clip_text(command, 320), "ts": ts}
    if step_type == 17:
        text = _pb_text(fields, ".24")
        return {"idx": idx, "role": "error", "text": _clip_text(text), "ts": ts} if text else None
    # 132：工具结果
    text = _pb_text(fields, ".140.2.1")
    tool = _pb_text(fields, ".5.4.2")
    if not text and not tool:
        return None
    return {"idx": idx, "role": "tool", "text": _clip_text(text, 4000), "tool": tool, "ts": ts}



def read_conversation(cid: str, before: int | None = None, limit: int = 120) -> dict:
    """读取一个 agy 会话的内容（倒序取最近 limit 条相关步骤，再正序返回）。"""
    limit = max(10, min(400, int(limit or 120)))
    path = conversation_db_path(cid)
    if path is None:
        return {"ok": False, "id": str(cid or ""), "error": "找不到该对话的数据库文件"}
    messages: list[dict] = []
    max_idx = -1
    has_more = False
    next_before = 0
    try:
        con = sqlite3.connect("file:%s?mode=ro" % path, uri=True, timeout=3)
        try:
            max_idx = con.execute("SELECT COALESCE(MAX(idx), -1) FROM steps").fetchone()[0]
            hi = max_idx if before is None else min(int(before) - 1, max_idx)
            if hi >= 0:
                rows = con.execute(
                    "SELECT idx, step_type, length(step_payload) FROM steps "
                    "WHERE idx <= ? AND step_type IN (14,15,17,132) ORDER BY idx DESC LIMIT ?",
                    (hi, limit * 6)).fetchall()
                rows = [r for r in rows if r[2] and 0 < r[2] <= 600_000]
                candidate = rows[:limit * 3]
                picked: list[dict] = []
                if candidate:
                    ids = [r[0] for r in candidate]
                    payloads: dict[int, bytes] = {}
                    for chunk_start in range(0, len(ids), 200):
                        chunk = ids[chunk_start:chunk_start + 200]
                        marks = ",".join("?" for _ in chunk)
                        for ridx, payload in con.execute(
                                "SELECT idx, step_payload FROM steps WHERE idx IN (%s)" % marks, chunk):
                            payloads[ridx] = payload
                    for ridx, stype, _plen in candidate:
                        item = _parse_conv_step(ridx, stype, payloads.get(ridx))
                        if item:
                            picked.append(item)
                        if len(picked) >= limit:
                            break
                messages = list(reversed(picked))
                if messages:
                    next_before = messages[0]["idx"]
                    has_more = bool(rows) and (len(rows) > len(candidate) or next_before > 0)
        finally:
            con.close()
    except Exception as exc:
        return {"ok": False, "id": cid, "error": "读取对话失败：%s" % exc}
    summary = _conversation_summary(cid)
    return {
        "ok": True,
        "id": cid,
        "short": cid[:8],
        "title": summary["title"] or "(无标题)",
        "workspace": summary["workspace"],
        "modified_text": summary["modified_text"],
        "steps_total": max_idx + 1 if max_idx >= 0 else 0,
        "summary_steps": summary["steps"],
        "db_size": path.stat().st_size,
        "messages": messages,
        "has_more": has_more,
        "next_before": next_before,
    }



def agy_binary() -> str:
    return shutil.which("agy") or str(mod_state.HOME / ".local" / "bin" / "agy")



def _linux_terminal_argv(script: str) -> list[tuple[str, list[str]]]:
    """Linux 桌面/WSLg 下可尝试的终端启动参数（终端间 CLI 差异较大）。"""
    return [
        ("x-terminal-emulator", ["-e", "bash", "-lc", script]),
        ("gnome-terminal", ["--", "bash", "-lc", script]),
        ("konsole", ["-e", "bash", "-lc", script]),
        ("xfce4-terminal", ["-x", "bash", "-lc", script]),
        ("xterm", ["-e", "bash", "-lc", script]),
        ("alacritty", ["-e", "bash", "-lc", script]),
        ("kitty", ["bash", "-lc", script]),
        ("wezterm", ["start", "--", "bash", "-lc", script]),
    ]


def _wt_candidates() -> list[str]:
    """Windows Terminal 路径（WSLg 场景下弹真终端窗口跑 agy）。"""
    out = []
    wt = shutil.which("wt.exe")
    if wt:
        out.append(wt)
    out += sorted(glob.glob("/mnt/c/Users/*/AppData/Local/Microsoft/WindowsApps/wt.exe"))
    seen = []
    for path in out:
        if path not in seen and os.path.isfile(path):
            seen.append(path)
    return seen



def _reap_async(proc: subprocess.Popen) -> None:
    """后台等待子进程退出，避免长期运行 serve 时关闭的终端留下僵尸进程 (<defunct>)。"""
    if proc.poll() is None:
        threading.Thread(target=proc.wait, daemon=True).start()



def open_terminal(conversation: str = "", cwd: str = "") -> dict:
    """弹一个真终端跑 `agy -c / --conversation <ID>`。

    优先 Windows Terminal（WSLg），再尝试常见 Linux 终端；UI 拿不到用户 TTY，
    所以由服务端 spawn 真终端。命令行模板固定、conversation 走 UUID 校验，
    cwd 用 shlex.quote，杜绝注入。失败时返回 fallback 命令供复制。
    """
    resume = ["--continue"]
    if conversation:
        if not mod_state.CONV_ID_RE.match(conversation):
            return {"ok": False, "error": "conversation id 不合法", "fallback": "agy -c"}
        resume = ["--conversation", conversation]
    workdir = cwd or str(mod_state.HOME)
    if not os.path.isdir(workdir):
        return {"ok": False, "error": f"目录不存在: {workdir}", "fallback": "agy " + " ".join(resume)}
    agy_exe = shlex.quote(agy_binary())
    script = "cd " + shlex.quote(workdir) + " && exec " + agy_exe + " " + " ".join(
        shlex.quote(part) for part in resume)
    last_err = ""
    if mod_util.is_macos() and shutil.which("osascript"):
        # macOS 终端：通过 osascript argv 传递 shell 命令，避免 AppleScript 字符串注入
        mac_cmd = "cd " + shlex.quote(workdir) + " && " + agy_exe + " " + " ".join(
            shlex.quote(part) for part in resume)
        use_iterm = (
            os.environ.get("TERM_PROGRAM") == "iTerm.app"
            and (os.path.isdir("/Applications/iTerm.app")
                 or os.path.isdir(os.path.expanduser("~/Applications/iTerm.app"))))
        app_name = "iTerm.app" if use_iterm else "Terminal.app"
        apple_script = (
            'on run argv\n'
            'tell application "iTerm"\n'
            'activate\n'
            'create window with default profile command (item 1 of argv)\n'
            'end tell\n'
            'end run'
            if use_iterm else
            'on run argv\n'
            'tell application "Terminal"\n'
            'activate\n'
            'do script (item 1 of argv)\n'
            'end tell\n'
            'end run'
        )
        try:
            proc = subprocess.Popen(["osascript", "-e", apple_script, mac_cmd],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    start_new_session=True)
            time.sleep(0.3)
            rc = proc.poll()
            if rc is None or rc == 0:
                if rc is None:
                    _reap_async(proc)
                return {"ok": True, "terminal": app_name,
                        "command": "agy " + " ".join(resume), "cwd": workdir}
            last_err = f"osascript 退出码 {rc}"
        except OSError as exc:
            last_err = str(exc)
    bash_args = ["bash", "-lc", script]
    last_err = last_err if mod_util.is_macos() else ""
    if not mod_util.is_macos():
        for wt in _wt_candidates():
            attempts = (
                ["new-tab", "--title=agy"] + bash_args,
                ["new-tab"] + bash_args,
            )
            for args in attempts:
                try:
                    proc = subprocess.Popen([wt] + args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    time.sleep(0.8)
                    rc = proc.poll()
                    if rc is None or rc == 0:
                        if rc is None:
                            _reap_async(proc)
                        return {"ok": True, "wt": wt,
                                "command": "agy " + " ".join(resume), "cwd": workdir}
                    last_err = f"wt.exe 退出码 {rc}"
                except OSError as exc:
                    last_err = str(exc)
    # Linux 桌面 / WSLg / macOS 无 osascript 时兜底常见终端
    for exe_name, argv in _linux_terminal_argv(script):
        exe = shutil.which(exe_name)
        if not exe:
            continue
        try:
            proc = subprocess.Popen([exe] + argv, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, start_new_session=True)
            time.sleep(0.8)
            rc = proc.poll()
            if rc is None or rc == 0:
                if rc is None:
                    _reap_async(proc)
                return {"ok": True, "terminal": exe,
                        "command": "agy " + " ".join(resume), "cwd": workdir}
            last_err = f"{exe_name} 退出码 {rc}"
        except OSError as exc:
            last_err = str(exc)
    return {"ok": False, "error": last_err or "找不到可用的终端（Windows Terminal / x-terminal-emulator / gnome-terminal / konsole / xterm）",
            "fallback": "agy " + " ".join(resume)}



def agy_daemon_status() -> dict:
    """agy 的后台守护进程（remote-control，默认 inactive）；活动时会缓存旧凭据，需 stop/start。"""
    t = time.time()
    with mod_state._DAEMON_LOCK:
        if mod_state._DAEMON_CACHE["data"] and t - mod_state._DAEMON_CACHE["ts"] < 15:
            return mod_state._DAEMON_CACHE["data"]
    data = {
        "active": False, "unit_state": "", "raw": "",
        "unit": "antigravity-cli-daemon.service",
        "checked_at": t, "checked_text": mod_calls._fmt_dt(t),
        "agy_version": mod_quota.agy_version(),
    }
    try:
        r = subprocess.run([agy_binary(), "remote-control", "status"],
                           capture_output=True, text=True, timeout=8)
        out = ((r.stdout or "") + (r.stderr or "")).strip()
        data["raw"] = out[:400]
        low = out.lower()
        if "daemon status: active" in low or "daemon status: running" in low:
            data["active"] = True
        elif "daemon status: inactive" in low or "not running" in low:
            data["active"] = False
    except Exception as exc:
        data["error"] = str(exc)
    if not mod_util.is_macos() and shutil.which("systemctl"):
        try:
            r = subprocess.run(["systemctl", "--user", "is-active", data["unit"]],
                               capture_output=True, text=True, timeout=5)
            data["unit_state"] = ((r.stdout or "") + (r.stderr or "")).strip()
        except Exception:
            data["unit_state"] = ""
    with mod_state._DAEMON_LOCK:
        mod_state._DAEMON_CACHE.update({"ts": t, "data": data})
    return data



def agy_daemon_status_cached() -> dict:
    """Web 用非阻塞版本：`agy remote-control status` 冷启动要 5~6 秒，不能挂在请求里。

    有缓存先返回（最多旧 120 秒）；过期就起后台线程刷新，本次仍返回旧值。
    """
    t = time.time()
    with mod_state._DAEMON_LOCK:
        cached = mod_state._DAEMON_CACHE["data"]
        ts = mod_state._DAEMON_CACHE["ts"]
    if cached is not None and t - ts < 120:
        return cached
    started = False
    with mod_state._DAEMON_REFRESH_LOCK:
        if not mod_state._DAEMON_REFRESHING["on"]:
            mod_state._DAEMON_REFRESHING["on"] = True
            started = True
    if started:
        def _worker():
            try:
                agy_daemon_status()
            except Exception:
                pass
            finally:
                with mod_state._DAEMON_REFRESH_LOCK:
                    mod_state._DAEMON_REFRESHING["on"] = False
        threading.Thread(target=_worker, daemon=True).start()
    if cached is not None:
        return cached
    return {"active": False, "unit_state": "", "raw": "", "pending": True,
            "unit": "antigravity-cli-daemon.service", "checked_at": 0,
            "checked_text": "—", "agy_version": mod_quota.agy_version()}



def restart_agy_daemon() -> dict:
    """stop + start agy remote-control 守护进程，让它重新读取当前凭据。

    守护进程未运行时不做任何事（避免误启动一个会长期缓存凭据的后台服务）。
    """
    status = agy_daemon_status()
    if not status.get("active"):
        return {"ok": True, "skipped": True,
                "reason": "remote-control 守护进程未运行，无需重启",
                "steps": [], "daemon": status}
    steps = []
    for action in ("stop", "start"):
        try:
            r = subprocess.run([agy_binary(), "remote-control", action],
                               capture_output=True, text=True, timeout=30)
            steps.append({
                "action": action, "code": r.returncode,
                "out": ((r.stdout or "") + (r.stderr or "")).strip()[:200],
            })
        except Exception as exc:
            steps.append({"action": action, "error": str(exc)})
    time.sleep(1.0)
    with mod_state._DAEMON_LOCK:
        mod_state._DAEMON_CACHE.update({"ts": 0.0, "data": None})
    status = agy_daemon_status()
    ok = all(isinstance(x.get("code"), int) and x["code"] == 0 for x in steps) or status.get("active")
    return {"ok": bool(ok), "steps": steps, "daemon": status}



def state_payload(store: dict, force_quota: bool = False, allow_background: bool = True) -> dict:
    if not store["accounts"]:
        quotas, quota_pending = {}, False
    elif force_quota:
        quotas, quota_pending = mod_quota.quota_all(store, force=True), False
    else:
        quotas = mod_quota.cached_quotas(store)
        quota_pending = bool(mod_quota.quota_stale_ids(store))
        if quota_pending and allow_background:
            mod_quota.refresh_quota_in_background()
    mod_quota_stats.record_quota_history(store, quotas)
    try:
        mod_switch.reconcile_live(store)
    except Exception as exc:
        _note_error("reconcile", exc)
    burn = mod_quota_stats.quota_burn()
    live = mod_accounts.read_live_credential()
    live_claims = mod_accounts.account_claims(live) if live else {}
    live_email = live_claims.get("email") or ""
    live_token = ((live or {}).get("token") or {}).get("access_token") or ""
    live_exp = mod_util.parse_ts(((live or {}).get("token") or {}).get("expiry")) if live else None
    calls = mod_calls._all_calls()
    stats = mod_calls._calls_stats(calls, 7)
    accounts = []
    for acct in store["accounts"].values():
        exp = mod_accounts.account_expiry(acct)
        email = mod_accounts.account_email(acct)
        cred = acct.get("credential") or {}
        token = (cred.get("token") or {}).get("access_token") or ""
        st = stats["accounts"].get(email.lower()) or {}
        accounts.append({
            "id": acct["id"],
            "email": email,
            "name": acct.get("name") or "",
            "plan": acct.get("plan") or "",
            "quota": quotas.get(acct["id"], {}),
            "quota_flat": mod_quota_stats._annotate_burn(mod_quota_stats._flat_buckets(quotas.get(acct["id"], {})),
                                         burn.get(acct["id"]) or {}),
            "weekly_value": mod_quota_stats.quota_week_value(quotas.get(acct["id"], {}) or {}),
            "models_flat": (quotas.get(acct["id"], {}) or {}).get("models") or [],
            "quota_tier_kind": (quotas.get(acct["id"], {}) or {}).get("tier_kind") or "unknown",
            "quota_has_5h": bool((quotas.get(acct["id"], {}) or {}).get("has_5h", True)),
            "is_live": bool(live_email) and email.lower() == live_email.lower(),
            "active": store.get("active") == acct["id"],
            # agy 客户端资格（与额度是否 200 无关，只看 loadCodeAssist.ineligibleTiers）
            "agy_eligible": (lambda q: q.get("agy_eligible") if "agy_eligible" in q
                             else acct.get("agy_eligible"))(quotas.get(acct["id"]) or {}),
            "agy_ineligible_code": (lambda q: q.get("agy_ineligible_code") or "")
                                    (quotas.get(acct["id"]) or {}) or acct.get("agy_ineligible_code") or "",
            "agy_ineligible_reason": (lambda q: q.get("agy_ineligible_reason") or "")
                                      (quotas.get(acct["id"]) or {}) or acct.get("agy_ineligible_reason") or "",
            "agy_checked_at": acct.get("agy_checked_at"),
            "expires_at": exp,
            "expires_text": (("已过期" if exp < mod_util.now() else mod_util.human_left(exp) + "后过期") if exp else "未知"),
            "expired": bool(exp and exp < mod_util.now()),
            "requires_reauth": bool(acct.get("requires_reauth")),
            "ineligible_reason": acct.get("ineligible_reason") or "",
            "ineligible_code": acct.get("ineligible_code") or "",
            "ineligible_url": acct.get("ineligible_url") or "",
            "disabled": bool(acct.get("disabled")),
            "authenticated_at": acct.get("authenticated_at"),
            "created_at": acct.get("created_at"),
            "last_switched_at": acct.get("last_switched_at"),
            "last_refreshed_at": acct.get("last_refreshed_at"),
            "switch_meta": {
                "files": len(acct.get("_switch_files") or []),
                "killed": acct.get("_switch_killed"),
                "restarted": acct.get("_switch_restarted"),
                "verified": acct.get("_switch_verified"),
            },
            "project_id": (((quotas.get(acct["id"], {}) or {}).get("raw") or {})
                           .get("codeAssist") or {}).get("cloudaicompanionProject") or "",
            "token_hint": (token[:12] + "…") if token else "",
            "has_refresh_token": bool((cred.get("token") or {}).get("refresh_token")),
            "calls": {
                "today": st.get("today", 0), "window": st.get("window", 0),
                "failed": st.get("failed", 0),
                "sessions": len(st.get("sessions", [])),
                "last": st.get("last", 0),
                "last_text": mod_calls._fmt_dt(st["last"]) if st.get("last") else "无",
            },
            "label": acct.get("custom_label") or "",
            "tags": mod_quota_stats._clean_tags(acct.get("tags")),
            "group": mod_quota_stats._clean_group(acct.get("group")),
            "sort_order": mod_quota_stats._clean_sort_order(acct.get("sort_order")),
            "priority": mod_quota_stats.account_priority(acct),
            "priority_gemini": mod_quota_stats._clean_priority(acct.get("priority_gemini")) or "",
            "priority_claude": mod_quota_stats._clean_priority(acct.get("priority_claude")) or "",
        })
    accounts.sort(key=lambda a: (not a["is_live"], a.get("sort_order", 0), a["email"].lower()))
    running_pids = mod_switch.agy_running()
    last = store.get("last_switch") or {}
    reverted = None
    if last.get("email") and running_pids:
        reverted = {
            "expected": last["email"], "actual": live_email,
            "ts": last.get("ts") or 0,
            "active": live_email.lower() != str(last["email"]).lower(),
        }
    if reverted and reverted.get("active") and reverted.get("ts"):
        try:
            mod_import_am.notify_if_enabled(store, "切换已被旧会话撤销",
                              "期望 " + str(reverted.get("expected")) + "，实际写回 " + str(reverted.get("actual")),
                              tag="revert:%s:%s" % (reverted.get("expected"), reverted.get("ts")))
        except Exception:
            pass
    return {
        "agy_version": mod_quota.agy_version(),
        "storage": "file",
        "platform": mod_util.platform_tag(),
        "lite_version": mod_state.VERSION,
        "live": {
            "email": live_email,
            "expires_text": (("已过期" if live_exp < mod_util.now() else mod_util.human_left(live_exp) + "后过期") if live_exp else ""),
            "expires_at": live_exp,
            "known": bool(live_email),
            "token_hint": (live_token[:12] + "…") if live_token else "",
            "auth_method": (live or {}).get("auth_method") or "",
        },
        "active": store.get("active"),
        "switch_reverted": reverted,
        "accounts": accounts,
        "running": bool(running_pids),
        "running_count": len(running_pids),
        "settings": mod_notify.load_settings(store),
        "quota_pending": quota_pending,
        "recommend": mod_quota_stats.recommend_account(store, quotas),
        "conversations": list_conversations(8),
        "daemon": agy_daemon_status_cached() if allow_background else agy_daemon_status(),
        "calls": {
            "total": stats["totals"]["generate"],
            "today": stats["totals"]["today"],
            "week": stats["totals"]["window"],
            "failed": stats["totals"]["failed"],
            "gen_failed": stats["totals"]["gen_failed"],
            "success_rate": stats["totals"]["success_rate"],
            "success_rate_scope": stats["totals"]["success_rate_scope"],
            "success_rate_note": stats["totals"]["success_rate_note"],
            "sessions": stats["totals"]["sessions"],
            "last_text": stats["totals"]["last_call_text"],
            "days": [stats["days_global"].get(k, 0) for k in stats["days"]],
            "files": len(mod_calls._log_files()),
        },
    }



def _host_name(value: str) -> str:
    host = (value or "").strip().lower()
    if not host:
        return ""
    if host.startswith("["):
        return host.split("]", 1)[0] + "]"
    if host.count(":") == 1:
        return host.rsplit(":", 1)[0]
    return host



def host_allowed(value: str) -> bool:
    return _host_name(value) in mod_state.LOCAL_HOSTNAMES



def origin_allowed(value: str) -> bool:
    value = (value or "").strip()
    if not value:
        return False
    try:
        parts = urllib.parse.urlsplit(value)
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and host_allowed(parts.netloc)



def fetch_site_allowed(value: str, *, api: bool = True) -> bool:
    """Sec-Fetch-Site 校验。

    页面导航（api=False）放行 same-site：从同站另一个本地端口（DSH 面板、文档页）
    点链接过来属于正常操作。API 仍只允许 same-origin/none，防止同站其它页面发起请求。
    """
    value = (value or "").strip().lower()
    if value in ("", "same-origin", "none"):
        return True
    return (not api) and value == "same-site"



def security_headers() -> dict:
    return {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer",
        "Cross-Origin-Resource-Policy": "same-origin",
        # 页面内含联脚本/内联事件，只能放行 unsafe-inline；其余外部资源全部禁止
        "Content-Security-Policy": ("default-src 'self'; script-src 'self' 'unsafe-inline'; "
                                    "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                                    "connect-src 'self'; font-src 'self' data:; object-src 'none'; "
                                    "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"),
        "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    }



def _note_error(kind: str, exc: BaseException) -> None:
    """记录被吞掉的异常：进 stderr/journal 并计数，/api/health 的 errors 能看到。"""
    mod_state._ERROR_COUNTS[kind] = mod_state._ERROR_COUNTS.get(kind, 0) + 1
    try:
        print("agy-switch warn " + json.dumps(
            {"kind": kind, "error": ("%s: %s" % (type(exc).__name__, exc))[:180]},
            ensure_ascii=False), file=sys.stderr, flush=True)
    except Exception:
        pass



_AUDIT_SECRET_KEYS = {
    "token", "access_token", "refresh_token", "id_token", "authorization",
    "cookie", "set-cookie", "password", "secret", "client_secret",
}


def audit_log(event: str, **fields) -> None:
    """把切换/删除/导入/重启等敏感操作写入 stderr → journal，供事后核查。

    邮箱/账号 id 保留用于追责；token/authorization 等秘密字段一律脱敏，
    避免调用方未来把凭据误传进审计日志。
    """
    rec = {"ts": int(time.time()), "event": event}
    for key, val in fields.items():
        if str(key).lower() in _AUDIT_SECRET_KEYS:
            rec[key] = "[redacted]"
            continue
        if val is None or val == "" or val is False:
            continue
        rec[key] = str(val)[:180]
    try:
        print("agy-switch audit " + json.dumps(rec, ensure_ascii=False),
              file=sys.stderr, flush=True)
    except Exception:
        pass



def _record_request(status: int, ms: float) -> None:
    """记录一次 API 请求的耗时与状态码（环形保留最近 500 个样本）。"""
    with mod_state._METRICS_LOCK:
        key = str(status)
        mod_state._METRICS["requests"][key] = mod_state._METRICS["requests"].get(key, 0) + 1
        samples = mod_state._METRICS["latency"]
        samples.append(round(float(ms), 1))
        if len(samples) > 500:
            del samples[:100]



def _percentile(values: list, q: float) -> float | None:
    if not values:
        return None
    vs = sorted(values)
    idx = min(len(vs) - 1, max(0, int(round(q * (len(vs) - 1)))))
    return round(float(vs[idx]), 1)



def _http_metrics() -> dict:
    with mod_state._METRICS_LOCK:
        req = dict(mod_state._METRICS["requests"])
        lat = list(mod_state._METRICS["latency"])
        watch = dict(mod_state._METRICS["watch"])
    return {
        "requests": req,
        "requests_total": sum(req.values()),
        "latency_ms": {"p50": _percentile(lat, 0.5), "p95": _percentile(lat, 0.95),
                       "max": max(lat) if lat else None, "samples": len(lat)},
        "watch": watch,
    }



def health_payload() -> dict:
    store_ok = True
    accounts = 0
    try:
        st = mod_accounts.load_store()
        accounts = len(st.get("accounts") or {})
    except BaseException as exc:
        _note_error("store", exc)
        store_ok = False
    try:
        running = len(mod_credentials.agy_pids())
    except Exception:
        running = -1
    try:
        free_gb = round(shutil.disk_usage(str(mod_state.HOME)).free / (1024 ** 3), 1)
    except OSError:
        free_gb = -1
    try:
        profiles = mod_profiles.profile_list()
        profile_count = len(profiles)
        profile_running = sum(1 for p in profiles if p.get("status") == "running")
    except Exception:
        profile_count = profile_running = -1
    return {
        "ok": store_ok,
        "version": mod_state.VERSION,
        "uptime": int(mod_util.now() - mod_state.STARTED_AT),
        "pid": os.getpid(),
        "accounts": accounts,
        "profiles": profile_count,
        "profiles_running": profile_running,
        "store_ok": store_ok,
        "errors": dict(mod_state._ERROR_COUNTS),
        "http": _http_metrics(),
        "store_mtime": mod_accounts._store_mtime_ns(),
        "agy_running": running,
        "config_dir": str(mod_state.CONFIG_DIR),
        "disk_free_gb": free_gb,
        "quota_refresh": {
            "fail_streak": int(mod_state._QUOTA_REFRESH.get("fail_streak") or 0),
            "last_error": mod_state._QUOTA_REFRESH.get("last_error") or "",
            "retry_in": max(0, int(float(mod_state._QUOTA_REFRESH.get("retry_not_before") or 0.0) - mod_util.now())),
        },
        "switch_check": dict(mod_state._SWITCH_CHECK),
        "usage": dict(mod_state._LAST_USAGE_STATS),
    }
