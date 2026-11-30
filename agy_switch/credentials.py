"""agy 凭据写入层：钥匙串、IDE 同步、会话重启。"""
from __future__ import annotations

import base64
import json
import os
import re
import shlex
import shutil
import signal
import sqlite3
import subprocess
import time
import urllib.parse
import urllib.request
from pathlib import Path

from . import accounts as mod_accounts
from . import conversations as mod_conversations
from . import core as mod_core
from . import state as mod_state
from . import switch as mod_switch
from . import usage_events as mod_usage_events
from . import usage_hours as mod_usage_hours
from . import util as mod_util



_GO_KEYRING_PREFIX = "go-keyring-base64:"


def keyring_tool() -> str | None:
    """选择可用的系统钥匙串后端（AGYCRED=none 可显式禁用）。"""
    env = os.environ.get("AGYCRED")
    if env is not None:
        raw_env = env.strip()
        if raw_env.lower() in ("", "0", "false", "none", "off"):
            return None
        if Path(raw_env).is_file():
            return raw_env
    which_agycred = shutil.which("agycred")
    if which_agycred and Path(which_agycred).is_file():
        return which_agycred
    local = mod_state.HOME / ".local" / "bin" / "agycred"
    if local.is_file():
        return str(local)
    if mod_util.is_macos():
        sec = shutil.which("security")
        if sec:
            return sec
    if not mod_util.on_wsl() and os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        stool = shutil.which("secret-tool")
        if stool:
            return stool
    return None



def credential_refresh_token(cred: dict | None) -> str:
    cred = cred if isinstance(cred, dict) else {}
    tok = cred.get("token")
    tok = tok if isinstance(tok, dict) else {}
    return str(tok.get("refresh_token") or "")



def credential_email(cred: dict | None) -> str:
    return mod_accounts.account_claims(cred or {}).get("email") or ""



def _keyring_payload(cred: dict) -> dict:
    payload = dict(cred)
    email = credential_email(cred)
    if email and not payload.get("id_token_email"):
        payload["id_token_email"] = email
    return payload


def _encode_go_keyring(payload_json: str) -> str:
    return _GO_KEYRING_PREFIX + base64.b64encode(payload_json.encode("utf-8")).decode("ascii")


def _decode_keyring_secret(raw: str) -> dict | None:
    text = (raw or "").strip()
    if not text:
        return None
    if text.startswith(_GO_KEYRING_PREFIX):
        try:
            text = base64.b64decode(text[len(_GO_KEYRING_PREFIX):]).decode("utf-8")
        except Exception:
            return None
    try:
        data = json.loads(text)
    except Exception:
        return None
    return data if isinstance(data, dict) and isinstance(data.get("token"), dict) else None



def keyring_write(cred: dict) -> str:
    """写系统钥匙串；返回 'ok' / 'skipped: ...' / '失败: ...'，任何情况都不阻断切换。"""
    tool = keyring_tool()
    if not tool:
        return "skipped: 无可用钥匙串工具"
    payload_json = mod_util.json_dumps(_keyring_payload(cred)).decode("utf-8")
    base = os.path.basename(tool)
    try:
        if base == "security":
            encoded = _encode_go_keyring(payload_json)
            # 先尽力删旧条目，再通过 security -i 的 stdin 写入，绝不把 secret 暴露到进程 argv
            subprocess.run(
                [tool, "delete-generic-password", "-s", "gemini", "-a", "antigravity"],
                capture_output=True, text=True, timeout=10)
            cmd_in = f'add-generic-password -U -s gemini -a antigravity -A -w "{encoded}"\n'
            proc = subprocess.run([tool, "-i"], input=cmd_in, capture_output=True, text=True, timeout=20)
            err = (proc.stderr or "").strip()
            failed = proc.returncode != 0 or any(
                tok in err.lower() for tok in ("error:", "seckeychain", "could not"))
            return "ok" if not failed else "失败: " + (err or f"exit {proc.returncode}")[-120:]
        if base == "secret-tool":
            encoded = _encode_go_keyring(payload_json)
            proc = subprocess.run(
                [tool, "store", "--label=Antigravity CLI",
                 "service", "gemini", "username", "antigravity",
                 "xdg:schema", "org.freedesktop.Secret.Generic"],
                input=encoded, capture_output=True, text=True, timeout=20)
            return "ok" if proc.returncode == 0 else "失败: " + (proc.stderr or "").strip()[-120:]
        proc = subprocess.run([tool, "write"], input=payload_json,
                              capture_output=True, text=True, timeout=20)
    except Exception as exc:
        return f"失败: {exc}"
    return "ok" if proc.returncode == 0 else "失败: " + (proc.stderr or "").strip()[-120:]



def keyring_read() -> dict | None:
    tool = keyring_tool()
    if not tool:
        return None
    base = os.path.basename(tool)
    try:
        if base == "security":
            proc = subprocess.run(
                [tool, "find-generic-password", "-s", "gemini", "-a", "antigravity", "-w"],
                capture_output=True, text=True, timeout=20)
        elif base == "secret-tool":
            proc = subprocess.run(
                [tool, "lookup", "service", "gemini", "username", "antigravity"],
                capture_output=True, text=True, timeout=20)
        else:
            proc = subprocess.run([tool, "read"], capture_output=True, text=True, timeout=20)
    except Exception:
        return None
    if proc.returncode != 0:
        return None
    return _decode_keyring_secret(proc.stdout)



def write_full_sync_files(cred: dict) -> list[str]:
    """AM 的 sync_agy_cli=true 附带的三个兼容文件（默认不写，--full-sync 才写）。"""
    written: list[str] = []
    token = cred.get("token") or {}
    expiry = mod_util.parse_ts(token.get("expiry"))
    expiry_ms = int((expiry or mod_util.now()) * 1000)
    email = credential_email(cred)

    try:
        mod_util.atomic_write(mod_state.JETSKI_TOKEN_PATH, mod_util.json_dumps(cred), 0o600)
        written.append(str(mod_state.JETSKI_TOKEN_PATH))
    except OSError:
        pass

    creds = {
        "access_token": token.get("access_token") or "",
        "refresh_token": token.get("refresh_token") or "",
        "token_type": token.get("token_type") or "Bearer",
        "expiry_date": expiry_ms,
    }
    if cred.get("id_token"):
        creds["id_token"] = cred["id_token"]
    creds["scope"] = mod_state.OAUTH_SCOPE
    try:
        mod_util.atomic_write(mod_state.OAUTH_CREDS_PATH, (json.dumps(creds, ensure_ascii=False, indent=2) + "\n").encode(), 0o600)
        written.append(str(mod_state.OAUTH_CREDS_PATH))
    except OSError:
        pass

    try:
        mod_util.atomic_write(mod_state.GOOGLE_ACCOUNTS_PATH,
                     (json.dumps({"active": email, "old": []}, ensure_ascii=False, indent=2) + "\n").encode(), 0o600)
        written.append(str(mod_state.GOOGLE_ACCOUNTS_PATH))
    except OSError:
        pass
    return written



def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False



def agy_pids() -> list[int]:
    pids = []
    for entry in mod_switch.agy_running():
        try:
            pids.append(int(entry.split(":", 1)[0]))
        except (ValueError, IndexError):
            continue
    return pids



def _tmux_panes_via_ps(target_pids: list[int]) -> dict[int, str]:
    """无 /proc 时（macOS）通过 tmux list-panes + ps 进程树归属运行中的 agy。"""
    out: dict[int, str] = {}
    tmux_bin = shutil.which("tmux")
    if not tmux_bin or not target_pids:
        return out
    try:
        tp = subprocess.run([tmux_bin, "list-panes", "-a", "-F", "#{pane_id}\t#{pane_pid}"],
                            capture_output=True, text=True, timeout=5)
        pr = subprocess.run(["ps", "-u", str(os.getuid()), "-o", "pid=,ppid="],
                            capture_output=True, text=True, timeout=5)
    except Exception:
        return out
    if tp.returncode != 0 or pr.returncode != 0:
        return out
    children: dict[int, list[int]] = {}
    for line in (pr.stdout or "").splitlines():
        parts = line.strip().split()
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            children.setdefault(int(parts[1]), []).append(int(parts[0]))
    wanted = set(target_pids)
    for line in (tp.stdout or "").splitlines():
        parts = line.strip().split("\t")
        if len(parts) != 2 or not parts[1].isdigit():
            continue
        pane_id, root_pid = parts[0], int(parts[1])
        queue = [root_pid]
        seen = set()
        while queue:
            cur = queue.pop(0)
            if cur in seen:
                continue
            seen.add(cur)
            if cur in wanted:
                out[cur] = pane_id
            for ch in children.get(cur, ()):
                if ch not in seen:
                    queue.append(ch)
    return out


def agy_tmux_panes() -> dict[int, str]:
    """哪些运行中的 agy 跑在 tmux pane 里（可以原窗口重启）。"""
    out: dict[int, str] = {}
    pids = agy_pids()
    if not os.path.isdir("/proc"):
        return _tmux_panes_via_ps(pids)
    for pid in pids:
        try:
            with open(f"/proc/{pid}/environ", "rb") as fh:
                env = fh.read().split(b"\0")
        except OSError:
            continue
        pane = ""
        for item in env:
            if item.startswith(b"TMUX_PANE="):
                pane = item.split(b"=", 1)[1].decode("utf-8", "replace")
                break
        if pane:
            out[pid] = pane
    return out



def respawn_tmux_pane(pane: str, conversation: str = "") -> bool:
    """在同一个 tmux pane 里用新凭据重启 agy（原窗口续接，不弹新窗口）。"""
    if not shutil.which("tmux"):
        return False
    pane = str(pane or "")
    if not re.fullmatch(r"%\d+", pane):
        return False
    resume = ["--conversation", conversation] if conversation else ["--continue"]
    cmd = "exec " + shlex.quote(mod_conversations.agy_binary()) + " " + " ".join(
        shlex.quote(str(item)) for item in resume)
    try:
        r = subprocess.run(["tmux", "respawn-pane", "-k", "-t", pane, cmd],
                            capture_output=True, text=True, timeout=15)
        return r.returncode == 0
    except Exception:
        return False



def herdr_exe() -> str | None:
    """herdr 可执行文件（systemd 服务的 PATH 里通常没有 ~/.local/bin）。"""
    for cand in (shutil.which("herdr"), str(mod_state.HOME / ".local/bin/herdr"), "/usr/local/bin/herdr"):
        if cand and os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None



def herdr_call(*args: str, timeout: float = 30.0) -> dict | None:
    exe = herdr_exe()
    if not exe or not mod_state.HERDR_SOCK.exists():
        return None
    try:
        proc = subprocess.run([exe, *args], capture_output=True, text=True, timeout=timeout)
        if proc.returncode != 0:
            return None
        data = json.loads(proc.stdout.strip() or "{}")
        return data if isinstance(data, dict) else None
    except Exception:
        return None



def _herdr_pane_pid(pane: str) -> int:
    data = herdr_call("pane", "process-info", "--pane", pane, timeout=10)
    info = ((data or {}).get("result") or {}).get("process_info") or {}
    procs = info.get("foreground_processes") or []
    for p in procs:
        if (p.get("name") or "") == "agy":
            return int(p.get("pid") or 0)
    # 找不到 agy 就返回 0，绝不回退到「第一个前台进程」：pane 里 agy 刚退出、
    # 用户已经开了 vim 的竞态窗口里，回退会把无关进程当成 agy 杀掉。
    return 0



def _herdr_agy_details() -> dict[int, dict]:
    """pid -> {pane,cwd,title,status}：herdr agent list 里跑着的 agy。

    `cwd` 来自 herdr 自己记录的工作区——systemd 服务带 PrivateTmp 时读
    /proc/<pid>/cwd 会 EACCES，这个字段是兜底来源（这不影响普通 shell）。
    """
    data = herdr_call("agent", "list")
    agents = ((data or {}).get("result") or {}).get("agents") or []
    out: dict[int, dict] = {}
    for a in agents:
        if (a.get("agent") or "") != "agy":
            continue
        pane = a.get("pane_id") or ""
        if not pane:
            continue
        pid = _herdr_pane_pid(pane)
        if pid:
            out[pid] = {"pane": pane,
                        "cwd": a.get("cwd") or a.get("foreground_cwd") or "",
                        "title": a.get("terminal_title_stripped") or "",
                        "status": a.get("agent_status") or ""}
    return out



def herdr_agy_panes() -> dict[int, str]:
    """pid -> herdr pane_id：当前在 herdr 里跑着的 agy。"""
    return {pid: d["pane"] for pid, d in _herdr_agy_details().items() if d.get("pane")}



def _tmux_pane_cwd(pane: str) -> str:
    """tmux pane 的当前路径（tmux 自己维护，不依赖 /proc 权限）。"""
    if not pane or not shutil.which("tmux"):
        return ""
    try:
        res = subprocess.run(["tmux", "display-message", "-p", "-t", pane,
                              "#{pane_current_path}"],
                             capture_output=True, text=True, timeout=3)
    except Exception:
        return ""
    return (res.stdout or "").strip() if res.returncode == 0 else ""



def _proc_cwd_with_fallbacks(pid: int, herdr: dict | None = None,
                             tmux: dict | None = None) -> str:
    """agy 进程的工作目录：/proc 优先，读不到时用 herdr/tmux 自带的信息兜底。"""
    cwd = _pane_cwd(pid)
    if cwd:
        return cwd
    hd = herdr if herdr is not None else _herdr_agy_details()
    if pid in hd and hd[pid].get("cwd"):
        return hd[pid]["cwd"]
    tp = tmux if tmux is not None else agy_tmux_panes()
    if pid in tp:
        return _tmux_pane_cwd(tp[pid])
    return ""



def _resume_args(cmdline: list[str], conversation: str = "") -> list[str]:
    """保留原启动参数（如 --dangerously-skip-permissions），去掉旧续接参数后重加续接。"""
    args: list[str] = []
    skip = False
    for tok in cmdline[1:]:
        if skip:
            skip = False
            continue
        if tok in ("-c", "--continue"):
            continue
        if tok == "--conversation":
            skip = True
            continue
        if tok.startswith("--conversation="):
            continue
        args.append(tok)
    args += ["--conversation", conversation] if conversation else ["--continue"]
    return args



def _conversation_project(path: str) -> str:
    """读取会话库记录的工作区路径（按 mtime/size 缓存，重启时批量匹配用）。"""
    try:
        st = os.stat(path)
    except OSError:
        return ""
    with mod_state._CONV_PROJECT_LOCK:
        hit = mod_state._CONV_PROJECT_CACHE.get(path)
    if hit and hit[0] == st.st_mtime and hit[1] == float(st.st_size):
        return hit[2]
    project = ""
    try:
        conn = sqlite3.connect("file:" + urllib.parse.quote(path) + "?mode=ro",
                               uri=True, timeout=0.5)
        try:
            project = mod_usage_events._agy_project_of(conn.execute(
                "SELECT data FROM trajectory_metadata_blob").fetchall())
        finally:
            conn.close()
    except sqlite3.Error:
        project = ""
    with mod_state._CONV_PROJECT_LOCK:
        mod_state._CONV_PROJECT_CACHE[path] = (st.st_mtime, float(st.st_size), project)
    return project



def _pane_cwd(pid: int) -> str:
    """运行中 agy 进程的工作目录（/proc 优先，macOS 等无 /proc 环境回退 lsof）。"""
    try:
        return os.readlink("/proc/%d/cwd" % int(pid))
    except (OSError, ValueError):
        pass
    lsof = shutil.which("lsof")
    if not lsof:
        return ""
    try:
        res = subprocess.run(
            [lsof, "-a", "-p", str(int(pid)), "-d", "cwd", "-Fn"],
            capture_output=True, text=True, timeout=5)
        if res.returncode == 0:
            for line in (res.stdout or "").splitlines():
                if line.startswith("n") and len(line) > 1:
                    return line[1:].strip()
    except Exception:
        pass
    return ""


def _proc_cmdline(pid: int) -> list[str]:
    """读取进程 argv 列表（/proc 优先，无 /proc 回退 ps）。"""
    try:
        with open("/proc/%d/cmdline" % int(pid), "rb") as fh:
            return [x.decode("utf-8", "replace") for x in fh.read().split(b"\0") if x]
    except OSError:
        pass
    try:
        res = subprocess.run(
            ["ps", "-p", str(int(pid)), "-o", "command="],
            capture_output=True, text=True, timeout=5)
        if res.returncode == 0 and (res.stdout or "").strip():
            return shlex.split(res.stdout.strip())
    except Exception:
        pass
    return []



def conversation_for_cwd(cwd: str, limit: int = 120) -> str:
    """给某个工作目录找最近一次 agy 会话 ID，用于切号后精确续接。

    `agy --continue` 的语义是「最近一次对话」（全局），多窗口时可能续错；
    这里按会话库里记录的工作区路径匹配，匹配不到才回退 --continue。
    """
    if not cwd:
        return ""
    try:
        cwd = os.path.realpath(cwd)
    except OSError:
        return ""
    if not cwd:
        return ""
    home_raw = str(mod_state.HOME).rstrip("/")
    try:
        home_real = os.path.realpath(home_raw).rstrip("/") if home_raw else ""
    except OSError:
        home_real = home_raw
    broad_roots = {"", "/", home_raw, home_real}
    best_key: tuple | None = None
    best_id = ""
    scanned = 0
    for directory in mod_usage_hours._agy_conv_dirs():
        try:
            names = [f for f in os.listdir(directory) if f.endswith(".db")]
        except OSError:
            continue
        paths = []
        for name in names:
            path = os.path.join(directory, name)
            try:
                paths.append((os.stat(path).st_mtime, path))
            except OSError:
                continue
        paths.sort(reverse=True)
        for mtime, path in paths:
            scanned += 1
            if scanned > limit:
                break
            project = _conversation_project(path)
            if not project:
                continue
            try:
                project_norm = os.path.realpath(project).rstrip("/")
            except OSError:
                project_norm = project.rstrip("/")
            project_raw = project.rstrip("/")
            if cwd == project_norm or cwd == project_raw:
                rank = 2          # 工作区完全一致，最可靠
                match_len = len(project_norm)
            elif cwd.startswith(project_norm + "/") and project_norm not in broad_roots:
                rank = 1          # cwd 在项目子目录里；HOME/根目录太宽泛，不参与
                match_len = len(project_norm)
            elif cwd.startswith(project_raw + "/") and project_raw not in broad_roots:
                rank = 1
                match_len = len(project_raw)
            else:
                continue
            key = (rank, match_len, mtime)
            if best_key is None or key > best_key:
                best_key, best_id = key, os.path.basename(path)[:-3]
            if rank == 2:
                break
        if best_key and best_key[0] == 2 or scanned > limit:
            break
    return best_id



def _herdr_pane_has_agent(pane: str) -> bool:
    """herdr 是否仍把这个 pane 记成 agent（刚杀完 agy 的一小段时间里会残留）。"""
    data = herdr_call("agent", "list", timeout=10)
    agents = ((data or {}).get("result") or {}).get("agents") or []
    return any((a.get("pane_id") or "") == pane for a in agents)


def herdr_restart_pane(pane: str, pid: int, conversation: str = "") -> dict | None:
    """在同一个 herdr pane 里原地重启 agy（续接对话），不新开窗口。"""
    cmdline = _proc_cmdline(pid)
    args = _resume_args(cmdline, conversation)
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        pass
    deadline = time.time() + 8.0
    while time.time() < deadline and _pid_alive(pid):
        time.sleep(0.2)
    if _pid_alive(pid):
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    # 等 pane 回到 shell 提示符，并且 herdr 侧旧 agent 身份已释放。
    # herdr agent start 要求 pane 已经回到交互提示符；只等 agy 进程退出不够，
    # 曾经因为旧 agent 状态还没清掉，agent start 直接报错，随后被误判成
    # 裸终端而另开窗口。这里两个条件都满足后再留一点 settle 时间。
    deadline = time.time() + 12.0
    while time.time() < deadline:
        info = ((herdr_call("pane", "process-info", "--pane", pane, timeout=10) or {})
                .get("result") or {}).get("process_info") or {}
        procs = info.get("foreground_processes") or []
        fg_name = (procs[0].get("name") or "") if procs else ""
        if procs and fg_name != "agy" and not _herdr_pane_has_agent(pane):
            break
        time.sleep(0.2)
    time.sleep(0.4)
    # agent start 偶发在 herdr 尚未就绪时立即失败；重试几次，避免直接退化成新窗口。
    started = None
    attempts = 0
    for attempt in range(3):
        attempts = attempt + 1
        started = herdr_call("agent", "start", "agy", "--kind", "agy", "--pane", pane,
                             "--", *args, timeout=90)
        if started is not None:
            break
        time.sleep(0.8)
    return {"ok": started is not None, "pane": pane, "args": args, "data": started,
            "attempts": attempts}



def restart_agy_sessions(grace: float = 3.0, conversation: str = "",
                         respawn_bare: bool = True, kill_bare: bool = True,
                         targets: list | None = None) -> dict:
    """让新账号立即生效。

    herdr 里的会话 → 在同一个 pane 结束 agy 后 `herdr agent start agy --continue` 原地重启
    （真正"原地重启"，不新开窗口；保留原来的启动参数如 --dangerously-skip-permissions）。
    tmux 里的会话 → respawn-pane：同一个 pane/窗口里重启并续接。
    裸终端里的会话 → 结束进程后，自动在新 Windows Terminal 标签里跑
    `agy -c / --conversation <ID>` 续接（respawn_bare，失败时返回 fallback 命令）。
    没有任何会话 → 也开一个新窗口续接，而不是"点了没反应"。
    `targets` 非空时只处理选中的会话（UI 的"只重启选中"），每项形如
    {"kind": "herdr|tmux|bare", "pane": "...", "pid": 123}。
    """
    pids = agy_pids()
    selected = None
    if targets:
        selected = set()
        for item in targets:
            if not isinstance(item, dict):
                continue
            selected.add((str(item.get("kind") or ""), str(item.get("pane") or ""),
                          str(item.get("pid") or "")))

    def picked(kind: str, pane: str, pid: int) -> bool:
        if selected is None:
            return True
        return (kind, pane, str(pid)) in selected or (kind, pane, "") in selected

    targeted_bare = bool(selected is not None and any(k == "bare" for k, _p, _pid in selected))
    respawned: list = []
    failed: list = []
    resolved: dict[int, str] = {}

    def conv_for(pid: int, kind: str = "", pane: str = "") -> str:
        """显式指定优先；否则按该进程的 cwd 找最近一次会话，避免 --continue 串项目。"""
        if conversation:
            return conversation
        if pid not in resolved:
            cwd = _pane_cwd(pid)
            if not cwd and kind == "herdr":
                cwd = (herdr_map.get(pid) or {}).get("cwd") or ""
            if not cwd and kind == "tmux":
                cwd = _tmux_pane_cwd(pane)
            resolved[pid] = conversation_for_cwd(cwd)
        return resolved[pid]

    herdr_map = _herdr_agy_details()
    tmux_map = agy_tmux_panes()
    pane_pids = set(herdr_map) | set(tmux_map)

    # 1) herdr：在同一个 pane 里原地重启（用户就是这么用 agy 的）
    for pid, info in list(herdr_map.items()):
        pane = info.get("pane") or ""
        if pid not in pids or not picked("herdr", pane, pid):
            continue
        res = herdr_restart_pane(pane, pid, conv_for(pid, "herdr", pane)) or {}
        if res.get("ok"):
            respawned.append(pane)
            pids.remove(pid)
        else:
            failed.append({"kind": "herdr", "pane": pane, "pid": pid,
                           "attempts": res.get("attempts"),
                           "error": "herdr agent start failed"})
    # 2) tmux：原窗口 respawn
    for pid, pane in list(tmux_map.items()):
        if pid not in pids or not picked("tmux", pane, pid):
            continue
        if respawn_tmux_pane(pane, conv_for(pid, "tmux", pane)):
            respawned.append(pane)
            pids.remove(pid)
        else:
            failed.append({"kind": "tmux", "pane": pane, "pid": pid,
                           "error": "tmux respawn failed"})
    if not kill_bare or (selected is not None and not targeted_bare):
        # 自动切号只动 tmux/herdr 里的会话；裸终端里正在跑的 agy 不替用户杀
        return {"killed": 0, "respawned": respawned, "terminal": {}, "failed": failed,
                "total": len(agy_pids()) + len(respawned), "targeted": selected is not None}
    # 关键：已经在 herdr/tmux 里处理过的 pid 不再当作裸终端。
    # 原地重启失败时只报告失败，绝不退化成“杀掉 + 另开新窗口”。
    bare = [pid for pid in pids if pid not in pane_pids and picked("bare", "", pid)]
    bare_conv = conv_for(bare[0]) if bare else ""
    bare_cwd = _proc_cwd_with_fallbacks(bare[0], herdr_map, tmux_map) if bare else ""
    for pid in bare:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    deadline = time.time() + grace
    while time.time() < deadline and any(_pid_alive(pid) for pid in bare):
        time.sleep(0.15)
    for pid in bare:
        if _pid_alive(pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    terminal: dict = {}
    if respawn_bare:
        if selected is None:
            # 裸终端无法原地重启：有裸会话就开一个窗口续接；一个会话都没有时才兜底开窗口。
            # 只有 herdr/tmux 原地重启失败时（bare 为空、pane_pids 非空）不开新窗口。
            if bare or (not respawned and not pane_pids):
                terminal = mod_conversations.open_terminal(conversation=bare_conv or conversation, cwd=bare_cwd)
        elif targeted_bare:
            terminal = mod_conversations.open_terminal(conversation=bare_conv or conversation, cwd=bare_cwd)
    return {"killed": len(bare), "respawned": respawned, "terminal": terminal, "failed": failed,
            "resolved": {str(pid): conv for pid, conv in resolved.items() if conv},
            "total": len(agy_pids()) + len(respawned), "targeted": selected is not None}



def agy_running_sessions(fresh: bool = False) -> dict:
    """运行中的 agy 会话：herdr/tmux/裸终端 + cwd + 推断出的会话 ID 和标题。

    重启弹窗用：让用户看到"哪几个窗口会被重启"，并支持只重启选中的会话。
    读取 /proc 与 pane 信息，成本偏高，5 秒缓存。
    """
    t = time.time()
    with mod_state._AGY_SESSIONS_LOCK:
        hit = mod_state._AGY_SESSIONS_CACHE.get("data")
        if hit and not fresh and t - mod_state._AGY_SESSIONS_CACHE["ts"] < 5.0:
            return hit
    pids = agy_pids()
    herdr = _herdr_agy_details()
    tmux = agy_tmux_panes()
    convs: dict = {}
    rows = []
    for pid in sorted(pids):
        kind, pane = "bare", ""
        if pid in herdr:
            kind, pane = "herdr", herdr[pid]["pane"]
        elif pid in tmux:
            kind, pane = "tmux", tmux[pid]
        cwd = _proc_cwd_with_fallbacks(pid, herdr, tmux)
        conv = conversation_for_cwd(cwd)
        title, modified = "", 0
        if conv:
            if not convs:
                convs = {c["id"]: c for c in mod_conversations.list_conversations(300)}
            item = convs.get(conv) or {}
            title = item.get("title") or ""
            modified = item.get("modified") or 0
        rows.append({
            "kind": kind, "pane": pane, "pid": pid, "cwd": cwd,
            "conversation": conv, "title": title, "modified": modified,
            "restartable": bool(pane),
        })
    data = {"running": rows, "running_count": len(rows)}
    with mod_state._AGY_SESSIONS_LOCK:
        mod_state._AGY_SESSIONS_CACHE.update({"ts": t, "data": data})
    return data



def conversation_cwd(cid: str) -> str:
    """会话 ID → 它记录的工作区路径，用于在新窗口里 cd 回同一个项目。"""
    cid = str(cid or "").strip()
    if not mod_state.CONV_ID_RE.match(cid):
        return ""
    for directory in mod_usage_hours._agy_conv_dirs():
        path = os.path.join(directory, cid + ".db")
        if os.path.isfile(path):
            return _conversation_project(path)
    return ""



def capture_live(store: dict, silent: bool = True) -> str | None:
    """把 agy 当前的 live 凭据收回账号库（切走前必做，否则 agy 刷新出的新 token 会丢）。"""
    cred = mod_accounts.read_live_credential()
    if not cred:
        return None
    aid = mod_accounts.upsert_live(store, cred, touch_active=True)
    if not silent:
        print(mod_core.dim(f"已同步当前登录: {mod_accounts.account_label(store['accounts'][aid])}"))
    return aid



def resolve_account(store: dict, needle: str) -> dict:
    accounts = list(store["accounts"].values())
    if not accounts:
        raise SystemExit("账号库是空的：先运行 `agy-switch import` 或 `agy-switch add`")
    needle = (needle or "").strip()
    if not needle:
        raise SystemExit("缺少账号参数")
    # 精确 id 优先：账号 id 可能是纯数字（Google sub），不能当序号
    if needle in store["accounts"]:
        return store["accounts"][needle]
    if needle.isdigit() and len(needle) <= 3:
        idx = int(needle)
        if 1 <= idx <= len(accounts):
            return accounts[idx - 1]
        raise SystemExit(f"序号超出范围（1-{len(accounts)}）；也可以用邮箱或账号 id 指定")
    low = needle.lower()
    matches = [
        a for a in accounts
        if a["id"] == needle
        or a["id"].lower().startswith(low)
        or (mod_accounts.account_email(a) or "").lower() == low
        or (mod_accounts.account_email(a) or "").lower().startswith(low)
        or (a.get("name") or "").lower() == low
    ]
    if not matches:
        raise SystemExit(f"找不到账号: {needle}")
    if len(matches) > 1:
        exact = [a for a in matches if a["id"] == needle or (mod_accounts.account_email(a) or "").lower() == low]
        if len(exact) == 1:
            return exact[0]
        raise SystemExit("匹配到多个账号，请写完整邮箱或 id: " + ", ".join(mod_accounts.account_label(a) for a in matches))
    return matches[0]
