"""切换时间线与版本检查。"""
from __future__ import annotations

import bisect
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

from . import accounts as mod_accounts
from . import state as mod_state
from . import util as mod_util



# ---------------------------------------------------------------- 版本检查

def _switch_log_append(store: dict, target: dict, prev_id: str = "") -> None:
    """记录一次切号（时间 → 账号），请求日志据此估算每条请求属于哪个账号。

    只记本工具发起的切换；在别处重新登录 agy 不会进这条时间线，
    所以请求日志里的账号归属是「估算」，界面上要标出来。
    """
    log = store.get("switch_log")
    if not isinstance(log, list):
        log = []
    log.append({
        "ts": int(mod_util.now()),
        "id": str(target.get("id") or ""),
        "email": mod_accounts.account_email(target),
        "prev_id": str(prev_id or ""),
    })
    log.sort(key=lambda e: int(e.get("ts") or 0))
    store["switch_log"] = log[-5000:]



def request_account_timeline(store: dict) -> list[dict]:
    """切号时间线（升序），供请求日志做时间区间归属。"""
    out = []
    log = store.get("switch_log") if isinstance(store, dict) else None
    for item in log or []:
        if not isinstance(item, dict):
            continue
        try:
            ts = int(item.get("ts") or 0)
        except (TypeError, ValueError):
            continue
        if ts > 0:
            out.append({"ts": ts, "email": str(item.get("email") or ""),
                        "id": str(item.get("id") or "")})
    out.sort(key=lambda e: e["ts"])
    return out



def attribute_request_accounts(rows: list, timeline: list) -> None:
    """按切号时间给每行打上 account 字段（估算）：取时间戳之前最近一次切号。"""
    if not timeline:
        for row in rows:
            row["account"] = ""
        return
    times = [e["ts"] for e in timeline]
    for row in rows:
        try:
            ts = int(row.get("ts") or 0)
        except (TypeError, ValueError):
            ts = 0
        idx = bisect.bisect_right(times, ts) - 1
        row["account"] = timeline[idx]["email"] if idx >= 0 else ""



def _version_key(text: str) -> tuple:
    parts = []
    for p in re.split(r"[.\-+]", str(text).strip().lstrip("vV")):
        parts.append(int(p) if p.isdigit() else 0)
    return tuple(parts)



def _github_latest(timeout: float = 6.0) -> dict:
    """GitHub Releases API（公开仓库，无需凭据）；非 git 安装也能检查更新。"""
    req = urllib.request.Request(
        "https://api.github.com/repos/%s/releases/latest" % mod_state.UPDATE_REPO_SLUG,
        headers={"Accept": "application/vnd.github+json",
                 "User-Agent": "agykeep/" + mod_state.VERSION})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads((resp.read() or b"{}").decode("utf-8"))
    latest = str(payload.get("tag_name") or "").strip().lstrip("vV")
    if not latest:
        raise ValueError("latest release has no tag_name")
    return {"latest": latest, "url": payload.get("html_url") or "",
            "name": payload.get("name") or "",
            "published_at": payload.get("published_at") or "",
            "source": "github"}



def _update_from_disk() -> dict | None:
    try:
        raw = json.loads(mod_state.UPDATE_CACHE_PATH.read_text("utf-8"))
    except Exception:
        return None
    if not isinstance(raw, dict) or raw.get("current") != mod_state.VERSION:
        return None
    try:
        checked = float(raw.get("checked_at") or 0)
    except (TypeError, ValueError):
        return None
    if mod_util.now() - checked > mod_state.UPDATE_TTL:
        return None
    raw["cached"] = True
    return raw



def _update_save(data: dict) -> None:
    try:
        mod_state.CACHE_DIR.mkdir(parents=True, exist_ok=True)
        mod_state.UPDATE_CACHE_PATH.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    except OSError:
        pass



def _update_git_tags(src: Path) -> tuple[str, str]:
    latest, err = "", ""
    try:
        if not src.exists():
            return "", "源码目录不存在: " + str(src)
        res = subprocess.run(["git", "-C", str(src), "ls-remote", "--tags", "--refs", "origin"],
                             capture_output=True, text=True, timeout=15)
        if res.returncode == 0:
            tags = []
            for line in (res.stdout or "").splitlines():
                ref = line.rsplit("\t", 1)[-1].strip()
                m = re.fullmatch(r"refs/tags/v?(\d+(?:\.\d+)+)", ref)
                if m:
                    tags.append(m.group(1))
            if tags:
                latest = max(tags, key=_version_key)
        else:
            err = (res.stderr or "").strip()[:160]
    except Exception as exc:
        err = str(exc)[:160]
    return latest, err



def detect_upgrade_hint(prefix: str | None = None) -> str:
    """按当前安装方式给出升级命令（uv tool / pipx / git 源码安装）。"""
    norm = (prefix if prefix is not None else sys.prefix).replace("\\", "/").lower()
    if "/uv/tools/agykeep" in norm or norm.endswith("/uv/tools/agykeep"):
        return "uv tool upgrade agykeep"
    if "/pipx/venvs/agykeep" in norm or norm.endswith("/pipx/venvs/agykeep"):
        return "pipx upgrade agykeep"
    for legacy in ("agy-baton", "agy-switch"):
        if f"/uv/tools/{legacy}" in norm or norm.endswith(f"/uv/tools/{legacy}"):
            return "uv tool install agykeep"
        if f"/pipx/venvs/{legacy}" in norm or norm.endswith(f"/pipx/venvs/{legacy}"):
            return "pipx install agykeep"
    return "git pull && ./install.sh --upgrade"


def check_update(repo: Path | None = None, force: bool = False) -> dict:
    """检查最新版本：默认走 GitHub Releases API（6 小时缓存），失败回退 git tag。

    repo 参数保留给测试/离线自建仓库：显式传入时只走 git ls-remote，不联网 GitHub。
    """
    current = mod_state.VERSION
    latest, error, url, name, published, source = "", "", "", "", "", "github"
    with mod_state._UPDATE_LOCK:
        hit = mod_state._UPDATE_CACHE.get("data")
        if (repo is None and not force and hit and mod_util.now() - mod_state._UPDATE_CACHE["ts"] < mod_state.UPDATE_TTL):
            return hit
    if repo is None and not force:
        disk = _update_from_disk()
        if disk:
            with mod_state._UPDATE_LOCK:
                mod_state._UPDATE_CACHE.update({"ts": mod_util.now(), "data": disk})
            return disk
    if repo is None:
        try:
            gh = _github_latest()
            latest, url, name = gh["latest"], gh["url"], gh["name"]
            published, source = gh["published_at"], gh["source"]
        except Exception as exc:
            error = "GitHub API: " + str(exc)[:140]
    if not latest:
        repo_latest, repo_err = _update_git_tags(repo or mod_state.SRC_DIR)
        if repo_latest:
            latest = repo_latest
            source = "git"
            error = "" if repo is not None else error
        else:
            error = (error + "; " if error else "") + (repo_err or "")
    result = {
        "current": current,
        "latest": latest,
        "has_update": bool(latest) and _version_key(latest) > _version_key(current),
        "repo": mod_state.UPDATE_REPO_SLUG,
        "url": url or ("https://github.com/%s/releases" % mod_state.UPDATE_REPO_SLUG),
        "name": name,
        "published_at": published,
        "source": source,
        "upgrade_hint": detect_upgrade_hint(),
        "error": error,
        "checked_at": int(mod_util.now()),
        "cached": False,
    }
    if repo is None:
        with mod_state._UPDATE_LOCK:
            mod_state._UPDATE_CACHE.update({"ts": mod_util.now(), "data": result})
        _update_save(result)
    return result
