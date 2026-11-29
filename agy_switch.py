#!/usr/bin/env python3
"""agy-switch — Antigravity CLI (agy) 订阅账号一键切换.

agy 在 WSL / 原生 Linux 上把官方登录凭据存成一个明文 JSON 文件:
    ~/.gemini/antigravity-cli/antigravity-oauth-token
所以「切号」= 先把当前 live 凭据收回本地账号库，再把目标账号的凭据原子写回该文件。
不需要反向代理，也不改 agy 本身。

用法:
    agy-switch status               # 当前状态
    agy-switch list                 # 账号列表 + 额度
    agy-switch use <账号>           # 一键切换，并在当前终端续接同一段对话
    agy-switch add                  # 浏览器 OAuth 添加新账号（不打断 agy 当前登录）
    agy-switch import               # 把 agy 当前登录收录进账号库
    agy-switch refresh [账号]       # 用 refresh_token 离线续期
    agy-switch quota [账号]         # 查额度 / 套餐
    agy-switch remove <账号>
    agy-switch serve [--open]       # 一键切换 Web UI (http://127.0.0.1:3799)
    agy-switch run <账号> -- <args> # 用私有 --gemini_dir 并行跑另一个账号
    agy-switch doctor               # 环境自检
"""
from __future__ import annotations

import argparse
import base64
import bisect
import concurrent.futures
import contextlib
import fcntl
import hashlib
import http.server
import json
import os
import platform
import re
import glob
import secrets
import shlex
import shutil
import sqlite3
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

VERSION = "1.2.1"
STARTED_AT = time.time()
TOKEN_HEADER = "X-Agy-Switch-Token"

CLI_LANG = "zh"
CLI_EN = {
    "当前状态": "Current status", "账号": "Accounts", "套餐": "Plan", "凭据": "Credential",
    "额度": "Quota", "存储: 文件凭据": "Storage: file credentials",
    "当前 agy 登录:": "Current agy login:", "未登录 / 读不到凭据": "Not logged in / credentials unreadable",
    "注意:": "Warning:", "个 agy 进程在跑，切号只影响之后新开的会话": "agy processes are running; switching affects only new sessions",
    "账号库是空的。运行 `agy-switch import` 收录当前登录，或 `agy-switch add` 添加新账号。":
        "The account library is empty. Run `agy-switch import` to capture the current login or `agy-switch add` to add an account.",
    "不可用": "Unavailable", "agy不可用": "agy unavailable", "需重新登录": "Re-login required",
    "使用中": "In use", "已过期": "Expired", "缓存": "Cached", "不可用:": "Unavailable:",
    "agy 资格:": "agy eligibility:", "切换: agy-switch use <序号|邮箱>      界面: agy-switch serve --open":
        "Switch: agy-switch use <index|email>      UI: agy-switch serve --open",
    "写入:": "Written to:", "核对:": "Verification:", "凭据一致": "Credentials match",
    "凭据不一致，请重试或重新授权": "Credentials mismatch; retry or re-authorize",
    "钥匙串核对:": "Keyring verification:", "不一致": "Mismatch",
    "跳过（没装 agycred 或读不到）": "Skipped (agycred missing or unreadable)",
    "已结束": "Stopped", "个正在跑的 agy 会话": " running agy sessions",
    "新开的会话会用新账号": "New sessions will use the new account",
    "想立即换号：": "To switch immediately: ",
    "tmux 会话原窗口续接重启；裸终端在原窗口退出后跑 `agy -c`，同窗口同对话":
        "tmux sessions restart and resume in place; for bare terminals, exit and run `agy -c` in the same window",
    "agy 新开一个会话即生效。": "The new account takes effect in a new agy session.",
    "未选择账号": "No account selected", "今日": "Today", "切号开": "Auto-switch on",
    "切号关": "Auto-switch off", "已过期": "Expired", "刚刚": "Just now",
    "分钟": "m", "小时": "h", "分": "m", "天": "d", "分钟前": "m ago",
    "小时前": "h ago", "天前": "d ago", "已刷新": "Refreshed",
    "分钟后刷新": "m until refresh", "小时后刷新": "h until refresh", "天后刷新": "d until refresh",
    "错误:": "Error:", "需要重新登录": "Re-authentication required", "已取消": "Cancelled",
    "内部错误:": "Internal error:", "找不到": "Not found", "没有": "No",
    "一键切到第": "Switch directly to #", "看账号 + 额度": "Show accounts + quotas",
    "打开一键切换界面": "Open the switcher UI", "启动一键切换 Web UI": "Start the switcher Web UI",
    "当前状态": "Current status", "一键切号": "Switch account", "一键切换账号": "Switch account", "切换账号": "Switch account", "个": "",
    "浏览器 OAuth 添加账号": "Add an account with browser OAuth", "收录 agy 当前登录": "Capture current agy login",
    "离线续期 refresh_token": "Refresh credentials offline", "单独查额度/套餐": "Fetch quota/plan",
    "查模型级额度": "Fetch model quotas", "删除账号": "Delete account", "启动后台 UI": "Start background UI",
    "环境自检": "Environment check", "读取本地对话": "Read a local conversation",
    "列出本地对话": "List local conversations", "定时盯额度并自动切号": "Watch quota and auto-switch",
    "MCP stdio 服务": "MCP stdio server", "管理并行 agy 实例": "Manage parallel agy instances",
    "用私有 --gemini_dir 并行运行另一个账号": "Run another account in an isolated --gemini_dir",
    "在 tmux 里启动 agy": "Start agy inside tmux", "显示单行状态": "Show one-line status",
    "输出 JSON": "Output JSON", "输出原始额度": "Output raw quota", "刷新额度": "Refresh quota",
    "切换后续接对话": "Resume conversation after switching", "结束后重启 agy": "Restart agy afterwards",
    "指定会话": "Specific conversation", "只切号": "Switch only", "交互选择账号": "Choose an account interactively",
    "账号不存在": "Account not found", "找不到账号": "Account not found", "已切换": "Switched",
    "切换完成": "Switch complete", "核对": "Verified", "凭据一致": "Credentials match",
    "失败": "Failed", "成功": "OK", "跳过": "Skipped", "已启用": "Enabled", "已停用": "Disabled",
    "已删除": "Deleted", "已导入": "Imported", "已导出": "Exported", "已保存": "Saved",
    "正在": "In progress", "请": "Please", "确认": "Confirm", "取消": "Cancel",
    "Antigravity CLI (agy) 订阅账号一键切换": "One-click account switching for Antigravity CLI (agy)",
    "`status` 的别名（AM CLI 风格）": "Alias of `status` (AM CLI style)",
    "`list` 的别名（AM CLI 风格）": "Alias of `list` (AM CLI style)",
    "`use` 的别名（AM CLI 风格）": "Alias of `use` (AM CLI style)",
    "`switch` 的短别名": "Short alias of `switch`",
    "单行状态（可接到 agy 的 statusLine）": "One-line status (for agy statusLine)",
    "输出 JSON（同 ls --json）": "Output JSON (same as ls --json)",
    "强制 ANSI 颜色": "Force ANSI colors", "不查额度（更快）": "Skip quota lookup (faster)",
    "账号列表（含额度）": "Account list (with quotas)",
    "序号 / 邮箱 / id 前缀（不写则进入交互选择）": "Index / email / ID prefix (interactive picker if omitted)",
    "自动挑当前最优账号（按 5H + 周额度综合余量），与账号参数互斥": "Pick the best account by combined 5H + weekly quota; mutually exclusive with account",
    "不先把当前登录收回账号库": "Do not capture the current login first",
    "不检查 access token 是否快过期": "Do not check whether the access token is near expiry",
    "切换后跑一次 agy models 验证": "Run `agy models` after switching to verify",
    "即使账号被 Google 判定不可用也切": "Switch even if Google marks the account unavailable",
    "抢占式：结束正在跑的 agy 会话并在原窗口重启续接（会中断当前回合）": "Force: stop running agy sessions and restart/resume in place (interrupts the current turn)",
    "同时写 IDE/语言服务兼容凭据（jetski-standalone / oauth_creds / google_accounts）": "Also write IDE/language-service credentials (jetski-standalone / oauth_creds / google_accounts)",
    "同步写入系统钥匙串（与 Antigravity-Manager 一致，默认开）": "Sync to the system keyring (matches Antigravity-Manager; on by default)",
    "不写系统钥匙串": "Do not write the system keyring",
    "切完在当前终端续接最近对话（交互终端已默认如此，非交互须显式）": "Resume the latest conversation in the current terminal after switching",
    "切完在当前终端续接指定对话（ID 见 conversations）": "Resume a specific conversation after switching (see conversations)",
    "只切账号，不启动 agy（脚本/自动化用）": "Switch only; do not start agy (for scripts/automation)",
    "自检：账号库 / 实时凭据 / 可续期性 / 环境": "Check account store / live credentials / refreshability / environment",
    "同时验证额度接口（需要网络）": "Also verify the quota API (requires network)",
    "备份账号库/登录流程/额度历史（0600 tar.gz）": "Back up accounts/login flows/quota history (0600 tar.gz)",
    "输出文件（默认 ~/.config/agy-switch/backups/）": "Output file (default ~/.config/agy-switch/backups/)",
    "从备份恢复数据（会覆盖，须 --force）": "Restore data from backup (overwrites; requires --force)",
    "backup 生成的 tar.gz": "tar.gz produced by backup", "确认覆盖当前账号库": "Confirm overwriting the current account library",
    "阅读某个 agy 会话的内容（默认最近一次）": "Read an agy conversation (latest by default)",
    "完整 ID / 前缀（默认最近一次）": "Full ID / prefix (latest by default)",
    "最多显示多少条消息（默认 120）": "Maximum messages to display (default 120)",
    "列出 agy 本地对话（切号后续接用）": "List local agy conversations for resume after switching",
    "显示条数（默认 15）": "Number of rows (default 15)", "添加完立刻切换过去": "Switch immediately after adding",
    "收录 agy 当前登录（或指定凭据文件 / --ide）": "Capture current agy login (or a credential file / --ide)",
    "凭据 JSON 路径（默认收录 agy 当前登录）": "Credential JSON path (capture current agy login by default)",
    "收录 Antigravity IDE 的登录 (~/.gemini/jetski-standalone-oauth-token)": "Capture Antigravity IDE login (~/.gemini/jetski-standalone-oauth-token)",
    "不写则全部续期": "Refresh all if omitted", "真实 token 账本（解析 agy 会话库）": "Real token ledger (parses agy conversation stores)",
    "统计天数（默认 7）": "Number of days (default 7)", "跳过缓存重新扫描": "Rescan without cache",
    "导出 Markdown（不写路径则输出到 stdout）": "Export Markdown (stdout if no path)",
    "查模型级额度（fetchAvailableModels 的 quotaInfo）": "Fetch model quotas (fetchAvailableModels quotaInfo)",
    "账号邮箱（缺省用当前账号）": "Account email (current account if omitted)", "查额度 / 套餐": "Fetch quota / plan",
    "用 120 秒缓存": "Use the 120-second cache", "显示已用占比（默认剩余）": "Show used percentage (remaining by default)",
    "输出服务端原始响应（排查新档位/字段变化）": "Output raw server response (for new tiers/field changes)",
    "从 Antigravity-Manager（agy manager）导入账号": "Import accounts from Antigravity-Manager (agy manager)",
    "导入全部账号": "Import all accounts", "只导入指定邮箱，可重复": "Import only the specified email; repeatable",
    "Antigravity-Manager 数据目录（默认 ~/.antigravity_tools）": "Antigravity-Manager data directory (default ~/.antigravity_tools)",
    "用 AM 的凭据覆盖账号库里已有账号": "Overwrite existing accounts with AM credentials",
    "整批导入 cc-switch 里已有的 agy 账号": "Import all existing agy accounts from cc-switch",
    "默认 ~/.cc-switch/agy_accounts.json": "Default ~/.cc-switch/agy_accounts.json",
    "合并账号库里重复的同一 Google 账号": "Merge duplicate Google accounts",
    "删除账号（不动 agy 当前登录）": "Delete account (does not change agy login)",
    "以桌面应用窗口打开（--app 模式）": "Open as a desktop app window (--app mode)",
    "安装桌面/开始菜单启动器与图标": "Install desktop/Start Menu launcher and icons",
    "安装后立刻打开窗口": "Open the window immediately after installation",
    "用哪个浏览器开窗口（默认自动）": "Browser used for the app window (auto by default)",
    "窗口尺寸，如 1280,900": "Window size, e.g. 1280,900", "等待窗口关闭（默认后台）": "Wait for the window to close (background by default)",
    "启动一键切换 Web UI": "Start the switcher Web UI", "自动打开浏览器": "Open the browser automatically",
    "在 tmux 里启动 agy（之后切号可原窗口一键重启续接）": "Start agy in tmux (later switches can restart/resume in place)",
    "要续接的对话 ID（默认 --continue 最近对话）": "Conversation ID to resume (latest with --continue)",
    "tmux 会话名（默认 agy）": "tmux session name (default agy)", "不接管当前终端，后台启动": "Start in the background without taking over the terminal",
    "-- 之后的参数原样传给 agy": "Arguments after -- are passed unchanged to agy",
    "列出并行实例": "List parallel instances", "后台启动并行实例": "Start a parallel instance in the background",
    "停止并行实例": "Stop a parallel instance", "克隆共享配置到实例": "Clone shared configuration into an instance",
    "MCP stdio 服务：给 Claude Code / Codex 之类编排器查号、挑号、切号": "MCP stdio server for Claude Code / Codex orchestrators to inspect, pick, and switch accounts",
    "打印 MCP 客户端配置片段": "Print MCP client configuration",
    "跑一次 agy_status，检查账号库可读": "Run agy_status once to check account-store readability",
    "盯 agy 日志：额度耗尽时自动切到余量最多的账号": "Watch agy logs and auto-switch to the account with most quota on exhaustion",
    "扫描间隔秒（默认 30）": "Scan interval in seconds (default 30)",
    "两次自动切换的最小间隔秒（默认读取设置）": "Minimum seconds between auto-switches (from settings by default)",
    "连续自动切换上限（默认读取设置）": "Consecutive auto-switch limit (from settings by default)",
    "命中时先强制刷新额度再选号": "Force a quota refresh before picking on a match",
    "只打印打算切到谁，不动凭据": "Print the target without changing credentials", "只扫一轮就退出": "Scan once and exit",
    "版本": "Version"
}


def cli_tr(text) -> str:
    value = str(text)
    if CLI_LANG != "en":
        return value
    for zh in sorted(CLI_EN, key=len, reverse=True):
        value = value.replace(zh, CLI_EN[zh])
    return value


class LocalizedHelpFormatter(argparse.RawDescriptionHelpFormatter):
    def _split_lines(self, text, width):
        return super()._split_lines(cli_tr(text), width)

    def _fill_text(self, text, width, indent):
        return super()._fill_text(cli_tr(text), width, indent)


def resolve_cli_language(argv: list[str]) -> str:
    for i, arg in enumerate(argv):
        if arg == "--lang" and i + 1 < len(argv):
            return argv[i + 1] if argv[i + 1] in ("zh", "en") else "zh"
        if arg.startswith("--lang="):
            value = arg.split("=", 1)[1]
            return value if value in ("zh", "en") else "zh"
        if not arg.startswith("-"):
            break
    try:
        data = json.loads(STORE_PATH.read_text("utf-8"))
        lang = (data.get("settings") or {}).get("language")
        return lang if lang in ("zh", "en") else "zh"
    except Exception:
        return "zh"


# ---------------------------------------------------------------- 常量

HOME = Path.home()
CONFIG_DIR = Path(os.environ.get("AGY_SWITCH_HOME", HOME / ".config" / "agy-switch"))
CACHE_DIR = Path(os.environ.get("AGY_SWITCH_CACHE", HOME / ".cache" / "agy-switch"))
STORE_PATH = CONFIG_DIR / "accounts.json"
LOCK_PATH = CONFIG_DIR / "lock"
BACKUP_DIR = CONFIG_DIR / "backups"
CC_STORE = Path(os.environ.get("CC_SWITCH_STORE", HOME / ".cc-switch" / "agy_accounts.json"))
AM_STORE = Path(os.environ.get("AGY_AM_DIR", HOME / ".antigravity_tools"))
SRC_DIR = Path(os.environ.get("AGY_SRC_DIR", HOME / "agy-switch"))
POWERSHELL_EXE = Path("/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe")
PROFILE_DIR = CONFIG_DIR / "profiles"

GEMINI_DIR = Path(os.environ.get("AGY_GEMINI_DIR", HOME / ".gemini"))
CLI_DIR = GEMINI_DIR / "antigravity-cli"
LIVE_TOKEN = Path(
    os.environ.get("AGY_SWITCH_LIVE", CLI_DIR / "antigravity-oauth-token")
)
IDE_TOKEN = GEMINI_DIR / "jetski-standalone-oauth-token"
SHARED_CONFIG = GEMINI_DIR / "config"

# agy 内置的安装型 OAuth 客户端（从 agy 1.5.14 二进制里提取；refresh_token 只有
# 用它自己的 client 才能续期，换成别的 client 会 invalid_client）
CLIENT_ID = "1071006060591-tmhssin2h21lcre235vtolojh4g403ep.apps.googleusercontent.com"
CLIENT_SECRET = base64.b64decode(
    "R09DU1BYLUs1OEZXUjQ4NkxkTEoxbUxCOHNYQzR6NnFEQWY=").decode()
SCOPES = [
    "openid",
    "https://www.googleapis.com/auth/cloud-platform",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
    "https://www.googleapis.com/auth/cclog",
    "https://www.googleapis.com/auth/experimentsandconfigs",
    "https://www.googleapis.com/auth/aicode",
]
AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
API_BASE = "https://daily-cloudcode-pa.googleapis.com/v1internal"
CALLBACK_PATH = "/oauth-callback"
HTTP_TIMEOUT = 25
MAX_BODY_BYTES = 1 << 20         # 单次 API 请求体上限（本地管理面，没有大上传场景）
REFRESH_TIMEOUT = 12            # 续期单独超时：别让 25s 的通用值把全局锁/界面拖住
REFRESH_MARGIN = 180          # access token 剩余少于此秒数就先续期
QUOTA_TTL = 120               # 额度缓存秒数
LOGIN_TIMEOUT = 600

COLOR = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def c(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if COLOR else text


def dim(t):  return c(t, "2")
def bold(t): return c(t, "1")
def green(t): return c(t, "32")
def yellow(t): return c(t, "33")
def red(t):  return c(t, "31")
def cyan(t): return c(t, "36")


# ---------------------------------------------------------------- 小工具

def now() -> float:
    return time.time()


def rfc3339(ts: float) -> str:
    """Go time.RFC3339Nano 能解析的带纳秒本地时间，例如 2026-11-23T13:33:19.107793615+08:00"""
    dt = datetime.fromtimestamp(ts).astimezone()
    nanos = int(round((ts - int(ts)) * 1_000_000_000))
    if nanos >= 1_000_000_000:
        nanos -= 1_000_000_000
    off = dt.strftime("%z")
    return f"{dt:%Y-%m-%dT%H:%M:%S}.{nanos:09d}{off[:3]}:{off[3:]}"


def parse_ts(value) -> float | None:
    if not value:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    s = re.sub(r"(\.\d{6})\d+", r"\1", s)          # 纳秒 -> 微秒，fromisoformat 才吃
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(s).timestamp()
    except ValueError:
        return None


def human_left(ts: float | None) -> str:
    if not ts:
        return "-"
    delta = ts - now()
    if delta <= 0:
        return cli_tr("已过期")
    m = int(delta // 60)
    if m < 60:
        return cli_tr(f"{m} 分钟")
    h, m = divmod(m, 60)
    if h < 48:
        return cli_tr(f"{h} 小时 {m} 分")
    return cli_tr(f"{h // 24} 天 {h % 24} 小时")


def human_ago(ts: float | None) -> str:
    if not ts:
        return "-"
    delta = now() - ts
    if delta < 60:
        return cli_tr("刚刚")
    m = int(delta // 60)
    if m < 60:
        return cli_tr(f"{m} 分钟前")
    h = m // 60
    if h < 48:
        return cli_tr(f"{h} 小时前")
    return cli_tr(f"{h // 24} 天前")


def human_reset(iso: str | None) -> str:
    ts = parse_ts(iso)
    if not ts:
        return ""
    delta = ts - now()
    if delta <= 0:
        return cli_tr("已刷新")
    m = int(delta // 60)
    if m < 60:
        return cli_tr(f"{m} 分钟后刷新")
    h, m = divmod(m, 60)
    if h < 48:
        return cli_tr(f"{h} 小时 {m} 分后刷新")
    return cli_tr(f"{h // 24} 天后刷新")


def b64url_decode(data: str) -> bytes:
    data = data.strip()
    data += "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data.encode("ascii"))


def decode_jwt(token: str) -> dict:
    try:
        parts = token.split(".")
        if len(parts) < 2:
            return {}
        return json.loads(b64url_decode(parts[1]))
    except Exception:
        return {}


def short_id(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]


_LOCK_GUARD = threading.RLock()
_LOCK_STATE = threading.local()


@contextmanager
def file_lock():
    """进程内可重入（RLock + 线程深度计数），跨进程用 flock 串行。

    重入场景：cmd_use 持锁调 switch_to -> ensure_fresh 内部再拿锁保存凭据。
    flock 只在深度 0 时获取/释放，同线程重入不会自锁。
    """
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    depth = getattr(_LOCK_STATE, "depth", 0)
    if depth == 0:
        _LOCK_GUARD.acquire()
        fd = os.open(LOCK_PATH, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
        except BaseException:
            os.close(fd)
            _LOCK_GUARD.release()
            raise
        _LOCK_STATE.fd = fd
    _LOCK_STATE.depth = depth + 1
    try:
        yield
    finally:
        _LOCK_STATE.depth -= 1
        if _LOCK_STATE.depth == 0:
            fd = _LOCK_STATE.fd
            _LOCK_STATE.fd = None
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)
                _LOCK_GUARD.release()


def atomic_write(path: Path, data: bytes, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".agy-switch-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
        try:
            dfd = os.open(str(path.parent), os.O_DIRECTORY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
        except OSError:
            pass
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def json_dumps(obj) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


# ---------------------------------------------------------------- 账号库

def empty_store() -> dict:
    return {"version": 1, "active": None, "accounts": {}}


def _normalize_store(data: dict) -> dict:
    """把磁盘上的账号库收敛成可用形状：手改坏、旧格式、半截写入都不让上层崩。"""
    data.setdefault("version", 1)
    if not isinstance(data.get("active"), str) or not data.get("active"):
        data["active"] = None
    accounts = data.get("accounts")
    fixed: dict = {}
    dropped = 0
    if isinstance(accounts, dict):
        for aid, acct in accounts.items():
            if not isinstance(aid, str) or not isinstance(acct, dict):
                dropped += 1
                continue
            if not isinstance(acct.get("id"), str) or not acct.get("id"):
                acct["id"] = aid
            cred = acct.get("credential")
            if cred is not None and not isinstance(cred, dict):
                acct.pop("credential", None)
            elif isinstance(cred, dict) and not isinstance(cred.get("token"), dict):
                cred["token"] = {}
            acct["tags"] = _clean_tags(acct.get("tags"))
            acct["group"] = _clean_group(acct.get("group"))
            acct["sort_order"] = _clean_sort_order(acct.get("sort_order"))
            fixed[aid] = acct
    data["accounts"] = fixed
    log = data.get("switch_log")
    clean_log = []
    if isinstance(log, list):
        for item in log:
            if not isinstance(item, dict):
                continue
            try:
                ts = int(item.get("ts") or 0)
            except (TypeError, ValueError):
                continue
            if ts <= 0:
                continue
            clean_log.append({"ts": ts, "id": str(item.get("id") or ""),
                              "email": str(item.get("email") or ""),
                              "prev_id": str(item.get("prev_id") or "")})
    clean_log.sort(key=lambda e: e["ts"])
    data["switch_log"] = clean_log[-5000:]
    if not isinstance(data.get("settings"), dict):
        data.pop("settings", None)
    if not isinstance(data.get("last_switch"), dict):
        data.pop("last_switch", None)
    if dropped:
        _note_error("store_normalize", ValueError("丢弃 %d 条格式错误的账号" % dropped))
    return data


def load_store() -> dict:
    if not STORE_PATH.exists():
        return empty_store()
    try:
        data = json.loads(STORE_PATH.read_text("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("顶层不是对象")
    except Exception as exc:
        return _recover_store(exc)
    return _normalize_store(data)


def _recover_store(exc: Exception) -> dict:
    """账号库损坏时从 .bak 自动恢复；损坏文件留档，不静默丢数据。"""
    bak = STORE_PATH.with_name(STORE_PATH.name + ".bak")
    try:
        data = json.loads(bak.read_text("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("备份顶层不是对象")
    except Exception:
        raise SystemExit(
            f"账号库损坏且 .bak 不可用: {STORE_PATH}: {exc}\n"
            f"  备份: {bak}\n"
            f"  修复: agy-switch restore <备份文件> --force，或重新 import")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    corrupt = STORE_PATH.with_name(STORE_PATH.name + f".corrupt-{stamp}")
    try:
        os.replace(STORE_PATH, corrupt)
    except OSError:
        pass
    atomic_write(STORE_PATH, json_dumps(data), 0o600)
    try:
        print(f"agy-switch: 账号库损坏，已从 .bak 自动恢复（损坏文件留档: {corrupt}）",
              file=sys.stderr, flush=True)
    except Exception:
        pass
    return _normalize_store(data)


def _store_mtime_ns() -> int:
    try:
        return STORE_PATH.stat().st_mtime_ns
    except OSError:
        return -1


_STORE_CACHE: dict | None = None
_STORE_MTIME_NS = -1


def save_store(store: dict) -> None:
    """统一在锁内写账号库；写前保留上一版 .bak，写入用原子替换。"""
    global _STORE_MTIME_NS
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    with file_lock():
        try:
            if STORE_PATH.exists():
                bak = STORE_PATH.with_name(STORE_PATH.name + ".bak")
                shutil.copy2(STORE_PATH, bak)
                os.chmod(bak, 0o600)
        except OSError:
            pass
        atomic_write(STORE_PATH, json_dumps(store), 0o600)
        _STORE_MTIME_NS = _store_mtime_ns()


def get_store() -> dict:
    """服务端进程内规范 store：单实例缓存 + mtime 失效重载。

    HTTP 是多线程的，各自 load_store() 会拿到不同快照导致丢更新；
    统一从这里取同一个 dict，配合 save_store 的锁，跨进程（CLI）写入也能通过
    mtime 变化被感知并重载。
    """
    global _STORE_CACHE, _STORE_MTIME_NS
    if _STORE_CACHE is not None and _store_mtime_ns() == _STORE_MTIME_NS:
        return _STORE_CACHE
    with file_lock():
        if _STORE_CACHE is None or _store_mtime_ns() != _STORE_MTIME_NS:
            _STORE_CACHE = load_store()
            _STORE_MTIME_NS = _store_mtime_ns()
    return _STORE_CACHE


@contextmanager
def store_txn():
    """账号库写事务：文件锁内重新读盘 → 修改 → 原子写回。

    修复跨进程「读-改-写」丢更新：不能拿进程内旧缓存覆盖别的进程刚写的账号。
    """
    global _STORE_CACHE, _STORE_MTIME_NS
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    with file_lock():
        _STORE_CACHE = load_store()
        _STORE_MTIME_NS = _store_mtime_ns()
        yield _STORE_CACHE
        save_store(_STORE_CACHE)
        _STORE_MTIME_NS = _store_mtime_ns()


def secure_paths() -> None:
    """收紧数据目录/文件权限（兼容历史遗留的 0755/0644，防止同机其他用户读到邮箱）。"""
    for path in (CONFIG_DIR, PROFILE_DIR, BACKUP_DIR):
        try:
            path.mkdir(parents=True, exist_ok=True)
            os.chmod(path, 0o700)
        except OSError:
            pass
    for path in (STORE_PATH, LOCK_PATH, LOGIN_FLOWS_PATH, QUOTA_HISTORY_PATH):
        try:
            if path.exists():
                os.chmod(path, 0o600)
        except OSError:
            pass


def _prune_backup_archives(keep: int = 10) -> None:
    """只留最近 N 个 tar.gz 数据备份，避免 backups/ 无限增长。"""
    try:
        files = [p for p in BACKUP_DIR.glob("*.tar.gz") if p.is_file()]
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return
    for old in files[keep:]:
        try:
            old.unlink()
        except OSError:
            pass


def backup_config(out_path: str = "") -> Path:
    """备份账号库/登录流程/额度历史为 0600 tar.gz（恢复用）。"""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = Path(out_path).expanduser() if out_path else BACKUP_DIR / f"agy-switch-{stamp}.tar.gz"
    out.parent.mkdir(parents=True, exist_ok=True)
    targets = [p for p in (STORE_PATH, LOGIN_FLOWS_PATH, QUOTA_HISTORY_PATH) if p.exists()]
    if not targets:
        raise SystemExit("没有可备份的数据（账号库为空）")
    with tarfile.open(out, "w:gz") as tar:
        for path in targets:
            tar.add(str(path), arcname=path.name)
    os.chmod(out, 0o600)
    _prune_backup_archives()
    return out


def restore_config(archive: str, *, force: bool = False) -> dict:
    """从 tar.gz 恢复数据；只接受白名单文件名，恢复前自动备份当前数据。"""
    global _STORE_CACHE, _STORE_MTIME_NS
    src = Path(archive).expanduser()
    if not src.exists():
        raise SystemExit(f"备份文件不存在: {src}")
    allowed = {STORE_PATH.name, LOGIN_FLOWS_PATH.name, QUOTA_HISTORY_PATH.name}
    with tarfile.open(src, "r:gz") as tar:
        members = tar.getmembers()
        bad = [m.name for m in members if m.name not in allowed or not m.isfile()]
        if bad:
            raise SystemExit("备份内容异常（只接受 agy-switch 数据文件）: " + ", ".join(bad[:5]))
        payloads = {}
        for member in members:
            fh = tar.extractfile(member)
            payloads[member.name] = fh.read() if fh else b""
    if STORE_PATH.name not in payloads:
        raise SystemExit("备份里没有 accounts.json，拒绝恢复")
    try:
        json.loads(payloads[STORE_PATH.name].decode("utf-8"))
    except Exception as exc:
        raise SystemExit(f"备份里的 accounts.json 无法解析: {exc}")
    if not force:
        raise SystemExit("恢复会覆盖当前账号库；确认请加 --force（会先自动备份当前数据）")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    safety = backup_config(str(BACKUP_DIR / f"pre-restore-{stamp}.tar.gz"))
    for name, data in payloads.items():
        atomic_write(CONFIG_DIR / name, data, 0o600)
    _STORE_CACHE = None
    _STORE_MTIME_NS = -1
    return {"ok": True, "restored": sorted(payloads), "safety_backup": str(safety)}


def account_claims(cred: dict) -> dict:
    claims = {}
    id_token = cred.get("id_token")
    if isinstance(id_token, str) and id_token:
        claims.update(decode_jwt(id_token))
    if not claims.get("email"):
        email = cred.get("id_token_email") or (
            cred.get("token", {}).get("id_token_email")
            if isinstance(cred.get("token"), dict) else ""
        )
        if email:
            claims.setdefault("email", email)
    return claims


def account_email(acct: dict) -> str:
    if acct.get("email"):
        return acct["email"]
    claims = account_claims(acct.get("credential") or {})
    return claims.get("email") or ""


def account_label(acct: dict) -> str:
    return account_email(acct) or acct.get("name") or acct.get("id", "")[:10]


def account_expiry(acct: dict) -> float | None:
    tok = (acct.get("credential") or {}).get("token") or {}
    return parse_ts(tok.get("expiry")) or parse_ts(tok.get("expiry_time"))


def merge_credential(acct: dict, cred: dict) -> None:
    acct["credential"] = cred
    claims = account_claims(cred)
    if claims.get("email"):
        acct["email"] = claims["email"]
    if claims.get("sub"):
        acct["sub"] = claims["sub"]
    if claims.get("name"):
        acct.setdefault("name", claims["name"])
    if claims.get("picture"):
        acct.setdefault("picture", claims["picture"])
    if not acct.get("authenticated_at"):
        acct["authenticated_at"] = int(now())


def find_account(store: dict, cred: dict) -> tuple[str | None, dict | None]:
    """按 sub 优先、其次邮箱，找到账号库里对应的条目。"""
    claims = account_claims(cred)
    sub = claims.get("sub")
    email = (claims.get("email") or "").lower()
    if sub:
        for aid, acct in store["accounts"].items():
            if acct.get("sub") == sub:
                return aid, acct
    if email:
        for aid, acct in store["accounts"].items():
            if (account_email(acct) or "").lower() == email:
                return aid, acct
    return None, None


def dedupe_store(store: dict) -> list[tuple[str, str]]:
    """同一个 Google 账号（sub 或邮箱相同）只留一条，保留令牌最新、信息最全的那条。"""
    groups: dict[str, list[str]] = {}
    for aid, acct in list(store["accounts"].items()):
        key = (account_email(acct) or acct.get("sub") or "").strip().lower() or aid
        groups.setdefault(key, []).append(aid)

    def score(aid: str):
        acct = store["accounts"][aid]
        return (
            bool(acct.get("sub")),
            account_expiry(acct) or 0.0,
            bool((acct.get("credential") or {}).get("token", {}).get("refresh_token")),
            acct.get("authenticated_at") or 0,
        )

    merged: list[tuple[str, str]] = []
    for ids in groups.values():
        if len(ids) < 2:
            continue
        ranked = sorted(ids, key=score, reverse=True)
        keep_id = ranked[0]
        keep = store["accounts"][keep_id]
        for other_id in ranked[1:]:
            other = store["accounts"].pop(other_id)
            for field in ("sub", "email", "name", "picture"):
                if not keep.get(field) and other.get(field):
                    keep[field] = other[field]
            keep["tags"] = _clean_tags(list(keep.get("tags") or []) + list(other.get("tags") or []))
            if not keep.get("group") and other.get("group"):
                keep["group"] = _clean_group(other.get("group"))
            keep["sort_order"] = min(_clean_sort_order(keep.get("sort_order")),
                                     _clean_sort_order(other.get("sort_order")))
            if store.get("active") == other_id:
                store["active"] = keep_id
            merged.append((keep_id, other_id))
    return merged


def upsert_live(store: dict, cred: dict, touch_active: bool = True) -> str:
    """把一份凭据收进账号库，返回账号 id。"""
    claims = account_claims(cred)
    sub, email = claims.get("sub"), (claims.get("email") or "").lower()
    aid, acct = find_account(store, cred)
    created = acct is None
    if acct is None:
        if sub:
            aid = sub
        elif email:
            aid = "email:" + email
        else:
            aid = "cred:" + short_id(json.dumps(cred.get("token", {}), sort_keys=True))
        acct = {"id": aid, "created_at": int(now()),
                "sort_order": max((_clean_sort_order(a.get("sort_order"))
                                   for a in store["accounts"].values()), default=-1) + 1}
        store["accounts"][aid] = acct
    merge_credential(acct, cred)
    acct.setdefault("created_at", int(now()))
    acct["last_synced_at"] = int(now())
    acct["requires_reauth"] = False
    if created and not acct.get("sub"):
        enrich_identity(acct)
    if touch_active:
        store["active"] = aid
    return aid


ACCOUNT_EXPORT_FIELDS = (
    "email", "name", "picture", "sub", "custom_label", "tags", "group", "sort_order",
    "priority", "priority_gemini", "priority_claude", "disabled", "disabled_reason",
    "created_at", "authenticated_at", "last_switched_at", "last_refreshed_at",
    "last_quota_at", "last_synced_at", "plan", "project_id", "imported_from",
    "switch_meta", "requires_reauth", "reauth_reason",
)


def export_store_payload(store: dict, include_creds: bool = True) -> dict:
    accounts = []
    for aid, acct in (store.get("accounts") or {}).items():
        row = {"id": aid}
        for key in ACCOUNT_EXPORT_FIELDS:
            if key in acct:
                row[key] = acct[key]
        if not row.get("email"):
            row["email"] = account_email(acct)
        if include_creds:
            row["credential"] = acct.get("credential") or {}
        accounts.append(row)
    return {
        "ok": True,
        "format": "agy-switch",
        "version": 1,
        "exported_at": now(),
        "creds": include_creds,
        "active": store.get("active"),
        "settings": store.get("settings") or {},
        "last_switch": store.get("last_switch") or None,
        "account_order": [aid for _, (aid, _) in sorted(
            enumerate((store.get("accounts") or {}).items()),
            key=lambda pair: (_clean_sort_order(pair[1][1].get("sort_order")), pair[0]))],
        "accounts": accounts,
    }


def parse_store_payload(raw: str) -> dict:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON 解析失败: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("format") != "agy-switch":
        raise ValueError("不是 agy-switch 全状态导出文件")
    if payload.get("version") != 1:
        raise ValueError("不支持的全状态导出版本")
    if not isinstance(payload.get("accounts"), list):
        raise ValueError("导出文件缺少 accounts 数组")
    if not isinstance(payload.get("settings", {}), dict):
        raise ValueError("导出文件 settings 格式错误")
    order = payload.get("account_order", [])
    if not isinstance(order, list) or any(not isinstance(x, str) for x in order):
        raise ValueError("导出文件 account_order 必须是字符串数组")
    active = payload.get("active")
    if active is not None and not isinstance(active, str):
        raise ValueError("导出文件 active 必须是字符串或 null")
    return payload


def _valid_credential(cred) -> bool:
    if not isinstance(cred, dict) or not isinstance(cred.get("token"), dict):
        return False
    tok = cred["token"]
    return bool(tok.get("refresh_token") or tok.get("access_token"))


def _import_identity(item: dict) -> dict:
    cred = item.get("credential")
    has_cred = _valid_credential(cred)
    claims = account_claims(cred) if has_cred else {}
    cred_sub = claims.get("sub") if isinstance(claims.get("sub"), str) else ""
    cred_email = str(claims.get("email") or "").strip().lower()
    file_sub = item.get("sub") if isinstance(item.get("sub"), str) else ""
    file_email = str(item.get("email") or "").strip().lower()
    if cred_sub and file_sub and cred_sub != file_sub:
        raise ValueError("账号 sub 与凭据身份不一致")
    if cred_email and file_email and cred_email != file_email:
        raise ValueError("账号邮箱与凭据身份不一致")
    raw_aid = item.get("id")
    if raw_aid is not None and not isinstance(raw_aid, str):
        raise ValueError("账号 id 必须是字符串")
    sub = cred_sub or file_sub
    email = cred_email or file_email
    aid = str(raw_aid or "").strip() or sub or ("email:" + email if email else "")
    return {"cred": cred, "has_cred": has_cred, "cred_sub": cred_sub,
            "cred_email": cred_email, "sub": sub, "email": email, "aid": aid,
            "label": file_email or str(raw_aid or "") or "未知账号"}


def _find_account_identity(accounts: dict, sub: str, email: str):
    for aid, acct in accounts.items():
        if sub and acct.get("sub") == sub:
            return aid, acct
    if email:
        for aid, acct in accounts.items():
            if (account_email(acct) or "").strip().lower() == email:
                return aid, acct
    return None, None


def _import_account_match(store: dict, ident: dict):
    accounts = store.get("accounts") or {}
    aid, acct = _find_account_identity(accounts, ident["cred_sub"], ident["cred_email"])
    if acct is not None:
        if ident["aid"] and ident["aid"] != aid and ident["aid"] in accounts:
            raise ValueError("账号 ID 与凭据身份冲突")
        return aid, acct
    if ident["has_cred"] and (ident["cred_sub"] or ident["cred_email"]):
        if ident["aid"] and ident["aid"] in accounts:
            raise ValueError("账号 ID 已被其他凭据身份使用")
        return None, None
    aid, acct = _find_account_identity(accounts, ident["sub"], ident["email"])
    if acct is not None:
        return aid, acct
    if ident["aid"] in accounts:
        return ident["aid"], accounts[ident["aid"]]
    return None, None


def import_store_payload(store: dict, payload: dict, *, mode: str = "merge",
                         overwrite: bool = False) -> dict:
    if mode not in ("merge", "replace"):
        raise ValueError("导入模式必须是 merge 或 replace")
    if not isinstance(overwrite, bool):
        raise ValueError("overwrite 必须是布尔值")
    items = payload.get("accounts") or []
    if mode == "replace" and not payload.get("creds"):
        raise ValueError("完整覆盖需要包含登录凭据；不含凭据的文件只能合并导入")
    if mode == "replace" and not items:
        raise ValueError("完整覆盖文件没有账号，已拒绝清空账号库")

    idents = []
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("导入文件包含无效账号记录")
        ident = _import_identity(item)
        if mode == "replace" and not ident["has_cred"]:
            raise ValueError("完整覆盖文件包含缺少凭据的账号，已拒绝部分覆盖")
        if mode == "replace" and not ident["aid"]:
            raise ValueError("完整覆盖文件包含无法识别身份的账号，已拒绝部分覆盖")
        if ident["aid"]:
            key = ("sub:" + ident["sub"] if ident["sub"] else
                   "email:" + ident["email"] if ident["email"] else "id:" + ident["aid"])
            if key in seen:
                raise ValueError("导入文件包含重复账号身份")
            seen.add(key)
        idents.append(ident)
    if mode == "replace" and len(seen) != len(items):
        raise ValueError("完整覆盖文件账号身份不完整，已拒绝部分覆盖")

    result = {"added": [], "updated": [], "skipped": [], "missing_creds": [],
              "total": len(items), "mode": mode}
    target = empty_store() if mode == "replace" else store
    for item, ident in zip(items, idents):
        aid, acct = _import_account_match(target, ident)
        if acct is None and not ident["has_cred"]:
            result["missing_creds"].append(ident["label"])
            continue
        if acct is not None and not overwrite and mode == "merge":
            result["skipped"].append(ident["label"])
            continue
        if acct is None:
            acct = {"id": ident["aid"], "created_at": int(item.get("created_at") or now())}
            target["accounts"][ident["aid"]] = acct
            merge_credential(acct, ident["cred"])
            result["added"].append(ident["label"])
        else:
            if ident["has_cred"] and (overwrite or mode == "replace"):
                merge_credential(acct, ident["cred"])
            result["updated"].append(ident["label"])
        for key in ACCOUNT_EXPORT_FIELDS:
            if key not in item or key in ("email", "sub"):
                continue
            if key == "tags":
                acct[key] = _clean_tags(item[key])
            elif key == "group":
                acct[key] = _clean_group(item[key])
            elif key == "sort_order":
                acct[key] = _clean_sort_order(item[key])
            else:
                acct[key] = item[key]
        if ident["email"]:
            acct["email"] = ident["email"]
        if ident["sub"]:
            acct["sub"] = ident["sub"]
    if mode == "replace":
        if len(target["accounts"]) != len(items):
            raise ValueError("完整覆盖文件账号身份不完整，已拒绝部分覆盖")
        order = payload.get("account_order") or []
        ordered = {aid: target["accounts"][aid] for aid in order if aid in target["accounts"]}
        for aid, acct in target["accounts"].items():
            if aid not in ordered:
                ordered[aid] = acct
        target["accounts"] = ordered
        target["settings"] = dict(payload.get("settings") or {})
        active = payload.get("active")
        target["active"] = active if active in target["accounts"] else None
        if isinstance(payload.get("last_switch"), dict):
            target["last_switch"] = payload["last_switch"]
        store.clear()
        store.update(target)
    result["active"] = store.get("active")
    result["settings_restored"] = mode == "replace"
    return result


def fetch_userinfo(cred: dict, timeout: int = HTTP_TIMEOUT) -> dict:
    """用 access token 补 sub/name/picture（导入老凭据时没有 id_token，只有邮箱）。"""
    token = (cred.get("token") or {}).get("access_token")
    if not token:
        return {}
    req = urllib.request.Request(
        "https://www.googleapis.com/oauth2/v3/userinfo",
        headers={"Authorization": "Bearer " + token, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read() or b"{}")
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def enrich_identity(acct: dict) -> None:
    if acct.get("sub") and acct.get("name"):
        return
    info = fetch_userinfo(acct.get("credential") or {})
    if info.get("sub"):
        acct["sub"] = info["sub"]
    if info.get("email"):
        acct["email"] = info["email"]
    if info.get("name"):
        acct["name"] = info["name"]
    if info.get("picture"):
        acct["picture"] = info["picture"]


def read_live_credential(attempts: int = 4) -> dict | None:
    """读 agy 当前凭据。

    agy 在刷新 token 时会重写这个文件，中间存在极短的空窗期（文件被 unlink 后重建）。
    实测撞上过一次：状态显示「未登录」但文件 1 秒后就在。因此这里做短重试，
    避免把瞬时状态误判成未登录。
    """
    for i in range(attempts):
        try:
            if LIVE_TOKEN.exists():
                data = json.loads(LIVE_TOKEN.read_text("utf-8"))
                if (isinstance(data, dict) and isinstance(data.get("token"), dict)
                        and (data["token"].get("refresh_token") or data["token"].get("access_token"))):
                    return data
        except (OSError, ValueError):
            pass
        if i + 1 < attempts:
            time.sleep(0.08 * (i + 1))
    return None


def backup_live() -> None:
    if not LIVE_TOKEN.exists():
        return
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    try:
        shutil.copy2(LIVE_TOKEN, BACKUP_DIR / f"antigravity-oauth-token.{stamp}")
    except OSError:
        pass
    backups = sorted(BACKUP_DIR.glob("antigravity-oauth-token.*"))
    for old in backups[:-20]:
        try:
            old.unlink()
        except OSError:
            pass


def write_live_credential(cred: dict) -> None:
    backup_live()
    atomic_write(LIVE_TOKEN, json_dumps(cred), 0o600)


# ---------------------------------------------------------------- 切换写入层（移植自 Antigravity-Manager 的 agy 切换模块）
#
# 参考：Antigravity-Manager src-tauri/src/modules/integration.rs
#   on_account_switch(target_ide = Some("agy")) 分支：
#     1. write_to_system_keyring()     → Secret Service(service=gemini, username=antigravity,
#                                        login 集合 + default 集合)，失败不阻断
#     2. write_to_file_credentials(_, sync_agy_cli = true)
#          → ~/.gemini/antigravity-cli/antigravity-oauth-token        (CLI 主凭据)
#          → ~/.gemini/jetski-standalone-oauth-token                  (IDE/语言服务回退)
#          → ~/.gemini/oauth_creds.json                               (Gemini CLI 兼容)
#          → ~/.gemini/google_accounts.json                           ({active, old})
#     3. 读回钥匙串核对 refresh_token（verify_agy_credentials）
#     4. 若 agy 在跑，明确提示「运行中的会话可能继续用旧凭据并写回」
# 反代/代理/调度/托盘等模块全部不要。

GEMINI_DIR = LIVE_TOKEN.parent.parent
JETSKI_TOKEN_PATH = GEMINI_DIR / "jetski-standalone-oauth-token"
OAUTH_CREDS_PATH = GEMINI_DIR / "oauth_creds.json"
GOOGLE_ACCOUNTS_PATH = GEMINI_DIR / "google_accounts.json"
OAUTH_SCOPE = ("https://www.googleapis.com/auth/userinfo.email openid "
               "https://www.googleapis.com/auth/cloud-platform "
               "https://www.googleapis.com/auth/userinfo.profile")


def keyring_tool() -> str | None:
    candidate = os.environ.get("AGYCRED") or shutil.which("agycred")
    if candidate and Path(candidate).is_file():
        return candidate
    local = HOME / ".local" / "bin" / "agycred"
    return str(local) if local.is_file() else None


def credential_refresh_token(cred: dict | None) -> str:
    cred = cred if isinstance(cred, dict) else {}
    tok = cred.get("token")
    tok = tok if isinstance(tok, dict) else {}
    return str(tok.get("refresh_token") or "")


def credential_email(cred: dict | None) -> str:
    return account_claims(cred or {}).get("email") or ""


def _keyring_payload(cred: dict) -> dict:
    payload = dict(cred)
    email = credential_email(cred)
    if email and not payload.get("id_token_email"):
        payload["id_token_email"] = email
    return payload


def keyring_write(cred: dict) -> str:
    """写系统钥匙串；返回 'ok' / 'skipped: ...' / '失败: ...'，任何情况都不阻断切换。"""
    tool = keyring_tool()
    if not tool:
        return "skipped: 没装 agycred"
    try:
        proc = subprocess.run([tool, "write"], input=json_dumps(_keyring_payload(cred)).decode("utf-8"),
                              capture_output=True, text=True, timeout=20)
    except Exception as exc:
        return f"失败: {exc}"
    return "ok" if proc.returncode == 0 else "失败: " + (proc.stderr or "").strip()[-120:]


def keyring_read() -> dict | None:
    tool = keyring_tool()
    if not tool:
        return None
    try:
        proc = subprocess.run([tool, "read"], capture_output=True, text=True, timeout=20)
    except Exception:
        return None
    if proc.returncode != 0:
        return None
    try:
        data = json.loads(proc.stdout)
    except Exception:
        return None
    return data if isinstance(data, dict) and isinstance(data.get("token"), dict) else None


def write_full_sync_files(cred: dict) -> list[str]:
    """AM 的 sync_agy_cli=true 附带的三个兼容文件（默认不写，--full-sync 才写）。"""
    written: list[str] = []
    token = cred.get("token") or {}
    expiry = parse_ts(token.get("expiry"))
    expiry_ms = int((expiry or now()) * 1000)
    email = credential_email(cred)

    try:
        atomic_write(JETSKI_TOKEN_PATH, json_dumps(cred), 0o600)
        written.append(str(JETSKI_TOKEN_PATH))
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
    creds["scope"] = OAUTH_SCOPE
    try:
        atomic_write(OAUTH_CREDS_PATH, (json.dumps(creds, ensure_ascii=False, indent=2) + "\n").encode(), 0o600)
        written.append(str(OAUTH_CREDS_PATH))
    except OSError:
        pass

    try:
        atomic_write(GOOGLE_ACCOUNTS_PATH,
                     (json.dumps({"active": email, "old": []}, ensure_ascii=False, indent=2) + "\n").encode(), 0o600)
        written.append(str(GOOGLE_ACCOUNTS_PATH))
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
    for entry in agy_running():
        try:
            pids.append(int(entry.split(":", 1)[0]))
        except (ValueError, IndexError):
            continue
    return pids


def agy_tmux_panes() -> dict[int, str]:
    """哪些运行中的 agy 跑在 tmux pane 里（可以原窗口重启）。"""
    out: dict[int, str] = {}
    for pid in agy_pids():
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
    resume = ["--conversation", conversation] if conversation else ["--continue"]
    cmd = f"exec {agy_binary()} " + " ".join(resume)
    try:
        r = subprocess.run(["tmux", "respawn-pane", "-k", "-t", pane, cmd],
                            capture_output=True, text=True, timeout=15)
        return r.returncode == 0
    except Exception:
        return False


HERDR_SOCK = HOME / ".config/herdr/herdr.sock"


def herdr_exe() -> str | None:
    """herdr 可执行文件（systemd 服务的 PATH 里通常没有 ~/.local/bin）。"""
    for cand in (shutil.which("herdr"), str(HOME / ".local/bin/herdr"), "/usr/local/bin/herdr"):
        if cand and os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def herdr_call(*args: str, timeout: float = 30.0) -> dict | None:
    exe = herdr_exe()
    if not exe or not HERDR_SOCK.exists():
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
    return int(procs[0].get("pid") or 0) if procs else 0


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


_CONV_PROJECT_CACHE: dict[str, tuple[float, float, str]] = {}
_CONV_PROJECT_LOCK = threading.Lock()


def _conversation_project(path: str) -> str:
    """读取会话库记录的工作区路径（按 mtime/size 缓存，重启时批量匹配用）。"""
    try:
        st = os.stat(path)
    except OSError:
        return ""
    with _CONV_PROJECT_LOCK:
        hit = _CONV_PROJECT_CACHE.get(path)
    if hit and hit[0] == st.st_mtime and hit[1] == float(st.st_size):
        return hit[2]
    project = ""
    try:
        conn = sqlite3.connect("file:" + urllib.parse.quote(path) + "?mode=ro",
                               uri=True, timeout=0.5)
        try:
            project = _agy_project_of(conn.execute(
                "SELECT data FROM trajectory_metadata_blob").fetchall())
        finally:
            conn.close()
    except sqlite3.Error:
        project = ""
    with _CONV_PROJECT_LOCK:
        _CONV_PROJECT_CACHE[path] = (st.st_mtime, float(st.st_size), project)
    return project


def _pane_cwd(pid: int) -> str:
    """运行中 agy 进程的工作目录（/proc，取不到返回空串）。"""
    try:
        return os.readlink("/proc/%d/cwd" % int(pid))
    except (OSError, ValueError):
        return ""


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
    home = str(HOME)
    best_key: tuple | None = None
    best_id = ""
    scanned = 0
    for directory in _agy_conv_dirs():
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
            project = project.rstrip("/")
            if cwd == project:
                rank = 2          # 工作区完全一致，最可靠
            elif cwd.startswith(project + "/") and project not in ("", "/", home):
                rank = 1          # cwd 在项目子目录里；HOME/根目录太宽泛，不参与
            else:
                continue
            key = (rank, len(project), mtime)
            if best_key is None or key > best_key:
                best_key, best_id = key, os.path.basename(path)[:-3]
            if rank == 2:
                break
        if best_key and best_key[0] == 2 or scanned > limit:
            break
    return best_id


def herdr_restart_pane(pane: str, pid: int, conversation: str = "") -> dict | None:
    """在同一个 herdr pane 里原地重启 agy（续接对话），不新开窗口。"""
    try:
        with open("/proc/%d/cmdline" % pid, "rb") as fh:
            cmdline = [x.decode("utf-8", "replace") for x in fh.read().split(b"\0") if x]
    except OSError:
        cmdline = []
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
    # 等 pane 回到 shell 提示符，且 herdr 释放旧 agent 身份
    deadline = time.time() + 12.0
    while time.time() < deadline:
        info = ((herdr_call("pane", "process-info", "--pane", pane, timeout=10) or {})
                .get("result") or {}).get("process_info") or {}
        procs = info.get("foreground_processes") or []
        fg_name = (procs[0].get("name") or "") if procs else ""
        if procs and fg_name != "agy":
            break
        time.sleep(0.25)
    time.sleep(0.3)
    started = herdr_call("agent", "start", "agy", "--kind", "agy", "--pane", pane,
                         "--", *args, timeout=90)
    return {"ok": started is not None, "pane": pane, "args": args, "data": started}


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

    # 1) herdr：在同一个 pane 里原地重启（用户就是这么用 agy 的）
    for pid, info in list(herdr_map.items()):
        pane = info.get("pane") or ""
        if pid not in pids or not picked("herdr", pane, pid):
            continue
        if (herdr_restart_pane(pane, pid, conv_for(pid, "herdr", pane)) or {}).get("ok"):
            respawned.append(pane)
            pids.remove(pid)
    # 2) tmux：原窗口 respawn
    for pid, pane in list(tmux_map.items()):
        if pid not in pids or not picked("tmux", pane, pid):
            continue
        if respawn_tmux_pane(pane, conv_for(pid, "tmux", pane)):
            respawned.append(pane)
            pids.remove(pid)
    if not kill_bare or (selected is not None and not targeted_bare):
        # 自动切号只动 tmux/herdr 里的会话；裸终端里正在跑的 agy 不替用户杀
        return {"killed": 0, "respawned": respawned, "terminal": {},
                "total": len(agy_pids()) + len(respawned), "targeted": selected is not None}
    bare = [pid for pid in pids if picked("bare", "", pid)]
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
            if not respawned:      # 没有可原地重启的会话（或本来就没有会话）→ 开新窗口
                terminal = open_terminal(conversation=bare_conv or conversation, cwd=bare_cwd)
        elif targeted_bare:
            terminal = open_terminal(conversation=bare_conv or conversation, cwd=bare_cwd)
    return {"killed": len(bare), "respawned": respawned, "terminal": terminal,
            "resolved": {str(pid): conv for pid, conv in resolved.items() if conv},
            "total": len(agy_pids()) + len(respawned), "targeted": selected is not None}


_AGY_SESSIONS_CACHE: dict = {"ts": 0.0, "data": None}
_AGY_SESSIONS_LOCK = threading.Lock()


def agy_running_sessions(fresh: bool = False) -> dict:
    """运行中的 agy 会话：herdr/tmux/裸终端 + cwd + 推断出的会话 ID 和标题。

    重启弹窗用：让用户看到"哪几个窗口会被重启"，并支持只重启选中的会话。
    读取 /proc 与 pane 信息，成本偏高，5 秒缓存。
    """
    t = time.time()
    with _AGY_SESSIONS_LOCK:
        hit = _AGY_SESSIONS_CACHE.get("data")
        if hit and not fresh and t - _AGY_SESSIONS_CACHE["ts"] < 5.0:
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
                convs = {c["id"]: c for c in list_conversations(300)}
            item = convs.get(conv) or {}
            title = item.get("title") or ""
            modified = item.get("modified") or 0
        rows.append({
            "kind": kind, "pane": pane, "pid": pid, "cwd": cwd,
            "conversation": conv, "title": title, "modified": modified,
            "restartable": bool(pane),
        })
    data = {"running": rows, "running_count": len(rows)}
    with _AGY_SESSIONS_LOCK:
        _AGY_SESSIONS_CACHE.update({"ts": t, "data": data})
    return data


def conversation_cwd(cid: str) -> str:
    """会话 ID → 它记录的工作区路径，用于在新窗口里 cd 回同一个项目。"""
    cid = str(cid or "").strip()
    if not CONV_ID_RE.match(cid):
        return ""
    for directory in _agy_conv_dirs():
        path = os.path.join(directory, cid + ".db")
        if os.path.isfile(path):
            return _conversation_project(path)
    return ""


def capture_live(store: dict, silent: bool = True) -> str | None:
    """把 agy 当前的 live 凭据收回账号库（切走前必做，否则 agy 刷新出的新 token 会丢）。"""
    cred = read_live_credential()
    if not cred:
        return None
    aid = upsert_live(store, cred, touch_active=True)
    if not silent:
        print(dim(f"已同步当前登录: {account_label(store['accounts'][aid])}"))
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
        or (account_email(a) or "").lower() == low
        or (account_email(a) or "").lower().startswith(low)
        or (a.get("name") or "").lower() == low
    ]
    if not matches:
        raise SystemExit(f"找不到账号: {needle}")
    if len(matches) > 1:
        exact = [a for a in matches if a["id"] == needle or (account_email(a) or "").lower() == low]
        if len(exact) == 1:
            return exact[0]
        raise SystemExit("匹配到多个账号，请写完整邮箱或 id: " + ", ".join(account_label(a) for a in matches))
    return matches[0]


# ---------------------------------------------------------------- HTTP

class BodyTooLarge(Exception):
    """请求体超过上限；由 HTTP 层转成 413，而不是静默丢掉。"""


def http_json(url: str, payload: dict | None = None, token: str | None = None,
              ua: str | None = None, timeout: int = HTTP_TIMEOUT,
              form: dict | None = None) -> tuple[int, dict]:
    headers = {"Accept": "application/json"}
    data = None
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    else:
        data = json.dumps(payload if payload is not None else {}).encode()
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    if ua:
        headers["User-Agent"] = ua
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            try:
                return resp.status, json.loads(raw or b"{}")
            except json.JSONDecodeError:
                return resp.status, {"_raw": raw[:2000].decode("utf-8", "replace")}
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            body = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            body = {"_raw": raw[:2000].decode("utf-8", "replace")}
        return exc.code, body
    except Exception as exc:  # 网络层
        return 0, {"_error": str(exc)}


def error_message(body: dict) -> str:
    err = body.get("error")
    if isinstance(err, dict):
        return err.get("message") or err.get("status") or json.dumps(err, ensure_ascii=False)[:300]
    if isinstance(err, str):
        return body.get("error_description") or err
    return body.get("_error") or json.dumps(body, ensure_ascii=False)[:300]


# ---------------------------------------------------------------- OAuth

class ReauthNeeded(Exception):
    pass


def build_auth_url(redirect_uri: str, state: str, challenge: str) -> str:
    params = {
        "client_id": CLIENT_ID,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "access_type": "offline",
        "prompt": "select_account consent",
    }
    return AUTH_ENDPOINT + "?" + urllib.parse.urlencode(params)


def exchange_code(code: str, redirect_uri: str, verifier: str) -> dict:
    status, body = http_json(
        TOKEN_ENDPOINT, form={
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
            "code": code,
            "code_verifier": verifier,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        })
    if status != 200 or not body.get("access_token"):
        raise RuntimeError(f"换取令牌失败: {error_message(body)}")
    if not body.get("refresh_token"):
        raise RuntimeError("Google 没有返回 refresh_token，请重试并在授权页勾选全部权限")
    expires_in = int(body.get("expires_in") or 3600)
    cred = {
        "token": {
            "access_token": body["access_token"],
            "token_type": body.get("token_type") or "Bearer",
            "refresh_token": body["refresh_token"],
            "expiry": rfc3339(now() + expires_in),
            "expires_in": expires_in,
        },
        "auth_method": "consumer",
    }
    claims = decode_jwt(body.get("id_token") or "")
    email = claims.get("email")
    if email:
        cred["id_token_email"] = email
    return cred


LOGIN_FLOWS_PATH = CONFIG_DIR / "login_flows.json"
# 进行中的浏览器登录流程：state -> LoginFlow。持久化到磁盘，服务重启后仍可继续/手动完成。
LOGIN_FLOWS: dict[str, "LoginFlow"] = {}
LOGIN_LOCK = threading.Lock()


def _save_login_flows() -> None:
    try:
        payload = {"flows": {k: f.to_dict() for k, f in LOGIN_FLOWS.items()}}
        atomic_write(LOGIN_FLOWS_PATH, json_dumps(payload), 0o600)
    except (OSError, TypeError, ValueError):
        pass


def _prune_login_flows() -> None:
    cutoff = now() - LOGIN_TIMEOUT
    stale = [k for k, f in LOGIN_FLOWS.items() if f.created < cutoff and f.result is None]
    for k in stale:
        LOGIN_FLOWS.pop(k, None)
    if stale:
        _save_login_flows()


def _load_login_flows() -> None:
    """服务重启后恢复进行中的登录流程。

    - 原端口空闲：重新监听，浏览器回调仍能自动完成；
    - 原端口被占/不可用：保留 verifier，用户可粘贴回调地址手动完成。
    """
    try:
        data = json.loads(LOGIN_FLOWS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    restored = 0
    for rec in (data.get("flows") or {}).values():
        try:
            if now() - float(rec.get("created") or 0) > LOGIN_TIMEOUT:
                continue
            flow = LoginFlow(restore=rec)
            if flow.state and flow.verifier:
                LOGIN_FLOWS[flow.state] = flow
                restored += 1
        except Exception:
            continue
    if restored:
        print(dim(f"  恢复 {restored} 个未完成的浏览器登录流程"))


class LoginFlow:
    """本机随机端口接 OAuth 回调，完成一次浏览器登录。"""

    def __init__(self, restore: dict | None = None):
        self.result: dict | None = None
        self.error: str | None = None
        self.closed = False
        self.listener_ok = False
        self.sock: socket.socket | None = None
        self.thread: threading.Thread | None = None
        if restore:
            self.state = str(restore.get("state") or "")
            self.verifier = str(restore.get("verifier") or "")
            self.created = float(restore.get("created") or now())
            port = int(restore.get("port") or 0)
            self.port = port
            self.redirect_uri = str(restore.get("redirect_uri") or
                                    f"http://127.0.0.1:{port}{CALLBACK_PATH}")
            if port:
                try:
                    self._bind(port)
                except OSError:
                    self.sock = None
                else:
                    self.listener_ok = True
                    self.thread = threading.Thread(target=self._serve, daemon=True)
                    self.thread.start()
            return

        self.state = secrets.token_urlsafe(24)
        self.verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")
        self.challenge = base64.urlsafe_b64encode(
            hashlib.sha256(self.verifier.encode()).digest()).decode().rstrip("=")
        self.created = now()
        self._bind(0)
        self.listener_ok = True
        self.redirect_uri = f"http://127.0.0.1:{self.port}{CALLBACK_PATH}"
        self.thread = threading.Thread(target=self._serve, daemon=True)

    def _bind(self, port: int) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", port))
        sock.listen(4)
        sock.settimeout(1.0)
        self.sock = sock
        self.port = sock.getsockname()[1]

    def to_dict(self) -> dict:
        return {"state": self.state, "verifier": self.verifier,
                "redirect_uri": self.redirect_uri, "port": self.port,
                "created": self.created}

    def persist(self) -> None:
        with LOGIN_LOCK:
            LOGIN_FLOWS[self.state] = self
            _save_login_flows()

    def forget(self) -> None:
        with LOGIN_LOCK:
            LOGIN_FLOWS.pop(self.state, None)
            _save_login_flows()

    @property
    def auth_url(self) -> str:
        return build_auth_url(self.redirect_uri, self.state, self.challenge if hasattr(self, "challenge")
                              else base64.urlsafe_b64encode(
                                  hashlib.sha256(self.verifier.encode()).digest()).decode().rstrip("="))

    def start(self) -> "LoginFlow":
        if self.thread is not None and not self.thread.is_alive():
            self.thread.start()
        self.persist()
        return self

    def exchange(self, code: str) -> dict:
        """用 PKCE verifier 兑换 code；手动粘贴回调地址与自动回调共用。"""
        self.result = exchange_code(code, self.redirect_uri, self.verifier)
        return self.result

    def _serve(self):
        deadline = self.created + LOGIN_TIMEOUT
        while now() < deadline and self.result is None and self.error is None:
            try:
                conn, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                self._handle(conn)
            except Exception as exc:  # 单个请求出错不影响继续等
                self.error = str(exc)
            finally:
                try:
                    conn.close()
                except OSError:
                    pass
        self.closed = True
        try:
            if self.sock is not None:
                self.sock.close()
        except OSError:
            pass

    def _handle(self, conn: socket.socket):
        conn.settimeout(10)
        raw = b""
        while b"\r\n\r\n" not in raw and len(raw) < 16384:
            chunk = conn.recv(4096)
            if not chunk:
                break
            raw += chunk
        head = raw.split(b"\r\n", 1)[0].decode("latin-1", "replace")
        parts = head.split(" ")
        if len(parts) < 2 or not parts[1].startswith(CALLBACK_PATH):
            self._respond(conn, 404, "Not Found", "404")
            return
        query = urllib.parse.urlsplit(parts[1]).query
        params = dict(urllib.parse.parse_qsl(query))
        if params.get("state") != self.state:
            self._respond(conn, 400, "Bad Request", "state 不匹配，请重新添加账号")
            return
        if params.get("error"):
            self.error = params.get("error_description") or params.get("error")
            self._respond(conn, 200, "登录已取消", self.error)
            return
        code = params.get("code")
        if not code:
            self._respond(conn, 400, "Bad Request", "回调里没有 code")
            return
        try:
            self.exchange(code)
            self._respond(conn, 200, "登录成功", "可以关闭这个页面，回到 agy-switch 了。")
        except Exception as exc:
            self.error = str(exc)
            self._respond(conn, 500, "登录失败", str(exc))

    @staticmethod
    def _respond(conn: socket.socket, status: int, title: str, detail: str):
        html = (
            "<!doctype html><meta charset='utf-8'><title>" + title + "</title>"
            "<body style='background:#0b0e14;color:#e6e6e6;font-family:system-ui;"
            "display:flex;align-items:center;justify-content:center;height:100vh'>"
            "<div style='text-align:center'><h2>" + title + "</h2><p style='color:#9aa4b2'>"
            + detail + "</p></div></body>"
        ).encode("utf-8")
        reason = {200: "OK", 400: "Bad Request", 404: "Not Found", 500: "Internal Server Error"}.get(status, "OK")
        conn.sendall(
            f"HTTP/1.1 {status} {reason}\r\nContent-Type: text/html; charset=utf-8\r\n"
            f"Content-Length: {len(html)}\r\nConnection: close\r\n\r\n".encode() + html)

    def poll(self) -> tuple[str, dict | None]:
        if self.result is not None:
            return "ok", self.result
        if self.error is not None:
            return "error", {"error": self.error}
        if self.closed:
            return "error", {"error": "登录超时或已中断"}
        return "pending", None


# ---------------------------------------------------------------- refresh / quota

def refresh_credential(cred: dict) -> dict:
    tok = cred.get("token") or {}
    refresh_token = tok.get("refresh_token")
    if not refresh_token:
        raise ReauthNeeded("没有 refresh_token，需要重新登录")
    status, body = http_json(TOKEN_ENDPOINT, form={
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    }, timeout=REFRESH_TIMEOUT)
    if status != 200:
        msg = error_message(body)
        if "invalid_grant" in json.dumps(body) or status in (400, 401):
            raise ReauthNeeded(f"refresh_token 已失效（{msg}），需要重新登录")
        raise RuntimeError(f"续期失败: {msg}")
    tok["access_token"] = body["access_token"]
    tok["token_type"] = body.get("token_type") or "Bearer"
    expires_in = int(body.get("expires_in") or 3600)
    tok["expires_in"] = expires_in
    tok["expiry"] = rfc3339(now() + expires_in)
    if body.get("refresh_token"):
        tok["refresh_token"] = body["refresh_token"]
    cred["token"] = tok
    if body.get("id_token"):
        claims = decode_jwt(body["id_token"])
        if claims.get("email"):
            cred["id_token_email"] = claims["email"]
    return cred


def prewarm_credential(store: dict, account: str) -> None:
    """进入写事务之前先把 access token 续好。

    续期是网络操作（最长 REFRESH_TIMEOUT），必须发生在全局文件锁之外：否则
    Google 一慢，所有 CLI/UI 的写操作都会跟着卡住（隔离实测可阻塞数秒到 25s）。
    失败不抛：真正切换时 ensure_fresh 还会再试一次。
    """
    try:
        target = resolve_account(store, account)
    except BaseException:
        return
    exp = account_expiry(target)
    if not exp or exp - now() > REFRESH_MARGIN:
        return
    try:
        ensure_fresh(store, target)
    except BaseException:
        pass


def ensure_fresh(store: dict, acct: dict, margin: int = REFRESH_MARGIN) -> dict:
    """保证账号的 access token 可用；返回最新凭据。"""
    exp = account_expiry(acct)
    if exp and exp - now() > margin:
        return acct["credential"]
    try:
        cred = refresh_credential(dict(acct["credential"]))
    except ReauthNeeded as exc:
        with file_lock():
            acct["requires_reauth"] = True
            acct["reauth_reason"] = str(exc)
            save_store(store)
        raise
    with file_lock():
        merge_credential(acct, cred)
        acct["requires_reauth"] = False
        acct.pop("reauth_reason", None)
        acct["last_refreshed_at"] = int(now())
        save_store(store)
    return cred


def agy_version() -> str:
    static = CACHE_DIR / "agy-version"
    try:
        if static.exists():
            data = static.read_text("utf-8").strip()
            if data:
                return data
    except OSError:
        pass
    candidates = [
        shutil.which("agy"),
        str(HOME / ".local" / "bin" / "agy"),
        "/usr/local/bin/agy",
    ]
    for path in candidates:
        if not path or not Path(path).exists():
            continue
        try:
            out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=20)
            text = (out.stdout or out.stderr).strip().splitlines()
            if text:
                ver = text[0].strip().lstrip("v")
                if re.fullmatch(r"\d+(\.\d+)+", ver):
                    CACHE_DIR.mkdir(parents=True, exist_ok=True)
                    static.write_text(ver, "utf-8")
                    return ver
        except Exception:
            continue
    return "1.5.14"


def user_agent() -> str:
    return f"agy-switch/{VERSION} (antigravity/cli/{agy_version()})"


_BUCKET_LABELS = {
    "gemini-5h": ("Gemini 5 小时", 1),
    "gemini-weekly": ("Gemini 每周", 2),
    "gemini-argon-wtu-weekly": ("Argon 每周", 3),
    "3p-5h": ("Claude/GPT 5 小时", 4),
    "3p-weekly": ("Claude/GPT 每周", 5),
}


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
    if bucket_id in _BUCKET_LABELS:
        return _BUCKET_LABELS[bucket_id][0]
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


# 模型友好名（移植自 Antigravity-Manager src/config/modelConfig.ts，CC BY-NC-SA 4.0）
MODEL_LABELS = {
    "gemini-3.8-flash": "Gemini 3.8 Flash",
    "gemini-3.8-flash-tiered": "Gemini 3.8 Flash",
    "gemini-3.8-flash-high": "Gemini 3.8 Flash (High)",
    "gemini-3.8-flash-medium": "Gemini 3.8 Flash (Medium)",
    "gemini-3.8-flash-low": "Gemini 3.8 Flash (Low)",
    "gemini-4-neon": "Gemini 4 Neon",
    "gemini-4-neon-xhigh": "Gemini 4 Neon (XHigh)",
    "gemini-4-neon-high": "Gemini 4 Neon (High)",
    "gemini-4-neon-medium": "Gemini 4 Neon (Medium)",
    "gemini-4-neon-low": "Gemini 4 Neon (Low)",
    "gemini-4-carbon": "Gemini 4 Carbon",
    "gemini-4-carbon-xhigh": "Gemini 4 Carbon (XHigh)",
    "gemini-4-carbon-high": "Gemini 4 Carbon (High)",
    "gemini-4-carbon-medium": "Gemini 4 Carbon (Medium)",
    "gemini-4-carbon-low": "Gemini 4 Carbon (Low)",
    "gemini-4-argon": "Gemini 4 Argon",
    "gemini-4-argon-xhigh": "Gemini 4 Argon (XHigh)",
    "gemini-4-argon-high": "Gemini 4 Argon (High)",
    "gemini-4-argon-medium": "Gemini 4 Argon (Medium)",
    "gemini-4-argon-low": "Gemini 4 Argon (Low)",
    "gemini-pro-orchestrator-g1-pro": "Orchestrator (Argon)",
    "gemini-4-hydrogen": "Gemini 4 Hydrogen",
    "gemini-4-hydrogen-xhigh": "Gemini 4 Hydrogen (XHigh)",
    "gemini-4-hydrogen-high": "Gemini 4 Hydrogen (High)",
    "gemini-4-hydrogen-medium": "Gemini 4 Hydrogen (Medium)",
    "gemini-4-hydrogen-low": "Gemini 4 Hydrogen (Low)",
    "gemini-3.1-pro": "Gemini 3.1 Pro",
    "gemini-3.1-pro-high": "Gemini 3.1 Pro High",
    "gemini-3.1-pro-low": "Gemini 3.1 Pro Low",
    "gemini-3.5-flash-lite": "Gemini 3.5 Flash Lite",
    "gemini-3.1-flash-lite": "Gemini 3.1 Flash Lite",
    "gemini-3.1-flash-image": "Gemini 3.1 Flash Image",
    "gemini-3-pro-image": "Gemini 3 Image",
    "claude-opus-5-5": "Claude Opus 5.5",
    "claude-opus-5-5-high": "Claude Opus 5.5 (High)",
    "claude-opus-5-5-medium": "Claude Opus 5.5 (Medium)",
    "claude-opus-5-5-low": "Claude Opus 5.5 (Low)",
    "claude-sonnet-5-5": "Claude Sonnet 5.5",
    "claude-sonnet-5-5-high": "Claude Sonnet 5.5 (High)",
    "claude-sonnet-5-5-medium": "Claude Sonnet 5.5 (Medium)",
    "claude-sonnet-5-5-low": "Claude Sonnet 5.5 (Low)",
    "claude-sonnet-4-6": "Claude Sonnet 4.6",
    "claude-opus-4-6": "Claude Opus 4.6",
    "claude-opus-4-6-thinking": "Claude Opus 4.6 (Thinking)",
    "gpt-oss-120b": "GPT-OSS 120B",
    "gpt-oss-120b-medium": "GPT-OSS 120B (Medium)",
}
_EFFORT_SUFFIX = ("-xhigh", "-high", "-medium", "-low", "-tiered")


def model_label(model: str) -> str:
    """模型 id → 友好名；未知的做保守美化，保留原始 id 可追溯。"""
    raw = str(model or "").strip()
    if not raw:
        return "未知模型"
    if raw in MODEL_LABELS:
        return MODEL_LABELS[raw]
    low = raw.lower()
    for suffix, cn in (("-xhigh", " (XHigh)"), ("-high", " (High)"),
                       ("-medium", " (Medium)"), ("-low", " (Low)")):
        if low.endswith(suffix):
            base = raw[: -len(suffix)]
            return MODEL_LABELS.get(base, base.replace("-", " ").title()) + cn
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
    """档位判定：优先用 loadCodeAssist 回填的权威 tier，其次套餐名。

    ⚠️ 不要用模型列表推断档位——实测 fetchAvailableModels 对免费号与 Pro 号
    返回相同全量目录（AM 踩过这个坑），会把所有免费号判成 Pro。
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
            order = _BUCKET_LABELS.get(bid, ("", 99))[1]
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
    """逐个账号只调 loadCodeAssist 判定 agy 资格，并持久化；不碰额度/推理接口。"""
    checked: list[str] = []
    blocked: list[dict] = []
    failed: list[str] = []
    for acct in store["accounts"].values():
        email = account_email(acct)
        try:
            cred = ensure_fresh(store, acct)
            token = ((cred.get("token") or {}).get("access_token")) or ""
            if not token:
                raise RuntimeError("没有 access_token")
            status, plan = http_json(f"{API_BASE}:loadCodeAssist",
                                     {"metadata": {"ideType": "ANTIGRAVITY"}},
                                     token=token, ua=user_agent())
            if status != 200:
                raise RuntimeError(error_message(plan))
            elig = agy_eligibility_from_plan(plan)
        except Exception as exc:
            failed.append(email)
            acct["agy_check_error"] = str(exc)[:160]
            continue
        acct.pop("agy_check_error", None)
        acct["agy_eligible"] = elig["eligible"]
        acct["agy_ineligible_code"] = elig["code"]
        acct["agy_ineligible_reason"] = elig["reason"]
        acct["agy_checked_at"] = int(now())
        checked.append(email)
        if not elig["eligible"]:
            blocked.append({"email": email, "code": elig["code"], "reason": elig["reason"]})
    save_store(store)
    return {"ok": True, "checked": len(checked), "blocked": blocked, "failed": failed}


def agy_eligibility_from_plan(plan: dict | None) -> dict:
    """agy 客户端资格：loadCodeAssist.ineligibleTiers 非空时，agy 会判定账号不合格，
    弹出 "This account is not eligible for Antigravity." 并拒绝使用（acct-e 实测）。

    注意：这和「额度接口是否 200」是两回事 —— acct-e 额度 200、Pro 四池 100%，
    仍被 agy 拦。返回 {"eligible": bool, "code": str, "reason": str}。
    """
    tiers = [t for t in (plan or {}).get("ineligibleTiers") or [] if t]
    if not tiers:
        return {"eligible": True, "code": "", "reason": ""}
    loc = next((t for t in tiers
                if "UNSUPPORTED_LOCATION" in (t.get("reasonCode") or "").upper()), None)
    t0 = loc or tiers[0]
    code = (t0.get("reasonCode") or t0.get("tierId") or "").strip()
    reason = (t0.get("reasonMessage") or "").split("\n")[0].strip() or code
    return {"eligible": False, "code": code, "reason": reason}


def _persist_quota_flags(store: dict, acct: dict, flags: dict, persist: bool) -> None:
    """把额度探测得到的可用性标记写回账号库。

    不能整份 save_store(store)：这是额度线程手里的快照，整份写回会覆盖另一个
    进程刚新增/修改的账号（隔离实测会丢号）。persist=True 时在事务里只合并
    这几个字段；临时/测试用的 store 只改内存，绝不碰真实账号库。
    """
    acct.update(flags)
    for key in ("ineligible_reason", "ineligible_code", "ineligible_url"):
        acct.pop(key, None)
    if not persist:
        return
    aid = acct.get("id")
    with store_txn() as fresh:
        real = (fresh.get("accounts") or {}).get(aid)
        if not real:
            return
        real.update(flags)
        for key in ("ineligible_reason", "ineligible_code", "ineligible_url"):
            real.pop(key, None)


def fetch_quota(store: dict, acct: dict, persist: bool = False) -> dict:
    try:
        cred = ensure_fresh(store, acct)
    except ReauthNeeded as exc:
        return {"error": str(exc), "groups": [], "plan": None, "tier": None, "requires_reauth": True}
    token = (cred.get("token") or {}).get("access_token")
    if not token:
        return {"error": "没有 access_token", "groups": [], "plan": None, "tier": None}

    def call(method: str, payload: dict):
        return http_json(f"{API_BASE}:{method}", payload, token=token, ua=user_agent())

    status, summary = call("retrieveUserQuotaSummary", {})
    if status == 401:
        try:
            cred = ensure_fresh(store, acct, margin=10 ** 9)
        except ReauthNeeded as exc:
            return {"error": str(exc), "groups": [], "plan": None, "tier": None, "requires_reauth": True}
        token = cred["token"]["access_token"]
        status, summary = call("retrieveUserQuotaSummary", {})
    if status != 200:
        msg = error_message(summary)
        if status == 403:
            # 403 的 body 只有一句 "Verify your account to continue."，
            # 结构化原因（reasonCode / 验证链接）在 loadCodeAssist 的 ineligibleTiers 里。
            code = url = None
            try:
                c_status, c_data = call("loadCodeAssist", {"metadata": {"ideType": "ANTIGRAVITY"}})
                if c_status == 200:
                    plan_data = c_data or {}
                    tiers = [t for t in plan_data.get("ineligibleTiers") or [] if t]
                    # 只有人机验证是「用户可操作」的原因，优先用它给出验证链接；
                    # 其余（地区/免费层下线等）以配额接口的报错为准，避免把
                    # "free-tier 在你所在地区不可用" 误读成整个账号不可用。
                    valid = [t for t in tiers
                             if "VALIDATION_REQUIRED" in (t.get("reasonCode") or "").upper()]
                    t0 = (valid or tiers or [None])[0]
                    if t0:
                        code = (t0.get("reasonCode") or "").strip() or None
                        url = (t0.get("validationUrl") or t0.get("validationUrl") or "").strip() or None
                        if valid:
                            detail = (t0.get("reasonMessage") or t0.get("validationErrorMessage") or msg).strip()
                            msg = (code + "：" if code else "") + detail.split("\n")[0].strip()
                        elif code and code not in msg:
                            msg = msg + "（" + code + "）"
            except Exception:
                pass
            with file_lock():
                acct["ineligible_reason"] = msg
                if code:
                    acct["ineligible_code"] = code
                if url:
                    acct["ineligible_url"] = url
                save_store(store)
            return {
                "error": (f"HTTP {status} " if status else "") + msg,
                "groups": [], "plan": None, "tier": None, "ineligible": True,
                "ineligible_code": code, "ineligible_url": url,
            }
        return {
            "error": (f"HTTP {status} " if status else "") + msg,
            "groups": [],
            "plan": None,
            "tier": None,
            "ineligible": status == 403,
        }
    status_plan, plan = call("loadCodeAssist", {"metadata": {"ideType": "ANTIGRAVITY"}})
    if status_plan != 200:
        return {
            "error": (f"HTTP {status_plan} " if status_plan else "") + error_message(plan),
            "groups": [],
            "plan": None,
            "tier": None,
        }
    parsed = parse_quota(summary, plan if status_plan == 200 else None)
    # 模型级额度：AM 的 demote_model_scoped_quota 会降权这层，因此只作补充展示。
    try:
        m_status, m_data = call("fetchAvailableModels", {})
        if m_status == 200 and isinstance(m_data, dict):
            mrows = []
            for mid, info in (m_data.get("models") or {}).items():
                qi = (info or {}).get("quotaInfo") or {}
                frac = qi.get("remainingFraction")
                if frac is None:
                    continue
                mrows.append({"model": mid, "label": model_label(mid),
                              "remaining": round(float(frac), 4), "reset": qi.get("resetTime")})
            mrows.sort(key=lambda r: r["remaining"])
            parsed["models"] = mrows
    except Exception as exc:
        parsed["models_error"] = str(exc)[:120]
    parsed["fetched_at"] = int(now())
    # 保留原始响应，供 `quota --raw` 核对新档位（Ultra）或字段变更
    parsed["raw"] = {"summary": summary, "codeAssist": plan}
    # 账号可用性以配额接口为准：retrieveUserQuotaSummary 返回 200 且有分组，说明账号有有效许可。
    # loadCodeAssist 的 ineligibleTiers 描述的是「某个 tier（通常是 free-tier）在你所在地区不可用」，
    # 付费账号依然有 paidTier、配额也正常 —— 实测 acct-e 即如此（AM 同样完全忽略该字段）。
    # 因此这里绝不能把它当成账号级封禁；只保留一条排查用的 advisory，并清掉历史遗留标记。
    advisory = [t for t in (plan or {}).get("ineligibleTiers") or [] if t]
    if advisory:
        a0 = advisory[0]
        parsed["ineligible_advisory"] = ((a0.get("reasonCode") or "") + "：" +
            (a0.get("reasonMessage") or "").split("\n")[0].strip()).strip("：")
    elig = agy_eligibility_from_plan(plan)
    parsed["agy_eligible"] = elig["eligible"]
    parsed["agy_ineligible_code"] = elig["code"]
    parsed["agy_ineligible_reason"] = elig["reason"]
    flags = {"agy_eligible": elig["eligible"],
             "agy_ineligible_code": elig["code"],
             "agy_ineligible_reason": elig["reason"],
             "agy_checked_at": int(now())}
    dirty = any(acct.get(k) != v for k, v in flags.items())
    dirty = dirty or any(k in acct for k in
                         ("ineligible_reason", "ineligible_code", "ineligible_url"))
    if dirty:
        _persist_quota_flags(store, acct, flags, persist)
    if parsed.get("plan"):
        acct["plan"] = parsed["plan"]
    return parsed


_quota_cache: dict[str, dict] = {}
_quota_lock = threading.Lock()
_QUOTA_CACHE_FILE = CONFIG_DIR / "quota_cache.json"
_QUOTA_CACHE_LOADED = False
_QUOTA_SAVE_TS = 0.0


def _quota_cache_ensure_loaded() -> None:
    """进程内缓存为空时，从磁盘补一次（CLI/MCP 进程能直接看到 serve 拉过的额度）。"""
    global _QUOTA_CACHE_LOADED
    with _quota_lock:
        if _QUOTA_CACHE_LOADED:
            return
        _QUOTA_CACHE_LOADED = True
        if _quota_cache:
            return
        try:
            data = json.loads(_QUOTA_CACHE_FILE.read_text("utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(data, dict):
            for aid, quota in data.items():
                if isinstance(quota, dict):
                    _quota_cache.setdefault(aid, quota)


def _quota_cache_save(force: bool = False) -> None:
    global _QUOTA_SAVE_TS
    if not force and now() - _QUOTA_SAVE_TS < 3:
        return
    _QUOTA_SAVE_TS = now()
    with _quota_lock:
        payload = dict(_quota_cache)
    try:
        tmp = _QUOTA_CACHE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), "utf-8")
        os.chmod(tmp, 0o600)
        os.replace(tmp, _QUOTA_CACHE_FILE)
    except OSError:
        pass


def quota_for(store: dict, acct: dict, force: bool = False) -> dict:
    aid = acct["id"]
    _quota_cache_ensure_loaded()
    with _quota_lock:
        cached = _quota_cache.get(aid)
        fresh = cached and not force and now() - cached.get("_ts", 0) < QUOTA_TTL
        # 旧版本缓存没有模型级额度字段，命中时视为过期，补偿一次拉取
        stale_schema = cached is not None and "models" not in (cached or {})
        if fresh and not stale_schema:
            return cached
    data = fetch_quota(store, acct, persist=True)
    data["_ts"] = now()
    with _quota_lock:
        _quota_cache[aid] = data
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
                out[acct["id"]] = {"error": str(exc), "groups": [], "plan": None, "tier": None}
    return out


_QUOTA_REFRESH_LOCK = threading.Lock()
_QUOTA_REFRESH = {"running": False, "started_at": 0.0, "fail_streak": 0,
                  "retry_not_before": 0.0, "last_error": ""}


def cached_quotas(store: dict) -> dict:
    """只读额度缓存，不发任何网络请求（进程内没有时读磁盘缓存）。"""
    _quota_cache_ensure_loaded()
    ids = [a["id"] for a in store["accounts"].values()]
    with _quota_lock:
        return {aid: _quota_cache[aid] for aid in ids if aid in _quota_cache}


def quota_stale_ids(store: dict) -> list:
    _quota_cache_ensure_loaded()
    t = now()
    with _quota_lock:
        stale = []
        for acct in store["accounts"].values():
            c = _quota_cache.get(acct["id"])
            if not c or t - c.get("_ts", 0) >= QUOTA_TTL or "models" not in c:
                stale.append(acct["id"])
        return stale


def refresh_quota_in_background() -> bool:
    """后台刷新过期额度，立刻返回。

    /api/state 以前同步拉 7 个账号的额度，冷启动要 10~20 秒，整个界面卡在加载中。
    现在先给缓存（可能过期），刷新交给后台线程，前端 4 秒后再取一次。
    连续失败时按 30s→5min 指数退避，避免接口挂了还跟着 UI 轮询反复打 Google。
    """
    with _QUOTA_REFRESH_LOCK:
        if _QUOTA_REFRESH["running"]:
            return True
        if now() < float(_QUOTA_REFRESH["retry_not_before"] or 0.0):
            return False
        if now() - _QUOTA_REFRESH["started_at"] < 5:
            return False
        _QUOTA_REFRESH["running"] = True
        _QUOTA_REFRESH["started_at"] = now()
    threading.Thread(target=_quota_refresh_worker, daemon=True).start()
    return True


def _quota_refresh_worker() -> None:
    try:
        quota_all(get_store(), force=False)
    except Exception as exc:
        _note_error("quota_refresh", exc)
        with _QUOTA_REFRESH_LOCK:
            streak = int(_QUOTA_REFRESH["fail_streak"] or 0) + 1
            _QUOTA_REFRESH["fail_streak"] = streak
            delay = min(300.0, 30.0 * (2 ** min(streak - 1, 4)))
            _QUOTA_REFRESH["retry_not_before"] = now() + delay
            _QUOTA_REFRESH["last_error"] = str(exc)[:160]
    else:
        with _QUOTA_REFRESH_LOCK:
            _QUOTA_REFRESH["fail_streak"] = 0
            _QUOTA_REFRESH["retry_not_before"] = 0.0
            _QUOTA_REFRESH["last_error"] = ""
    finally:
        with _QUOTA_REFRESH_LOCK:
            _QUOTA_REFRESH["running"] = False


_SWITCH_CHECK: dict = {"ts": 0, "email": "", "ok": None, "detail": ""}
_SWITCH_CHECK_LOCK = threading.Lock()


def verify_switch_async(email: str) -> None:
    """切换后异步跑一次 `agy models`，确认 agy 真的认这份凭据（不阻塞响应）。"""
    def run() -> None:
        ok, detail = False, ""
        try:
            proc = subprocess.run([agy_binary(), "models"], capture_output=True,
                                  text=True, timeout=25)
            ok = proc.returncode == 0
            if not ok:
                detail = ((proc.stderr or proc.stdout or "").strip()
                          or ("退出码 %d" % proc.returncode))[-200:]
        except subprocess.TimeoutExpired:
            detail = "agy models 超时（25s）"
        except Exception as exc:
            detail = str(exc)[:200]
        with _SWITCH_CHECK_LOCK:
            _SWITCH_CHECK.update(ts=now(), email=str(email or ""), ok=ok, detail=detail)
        audit_log("switch_verify", email=email, ok=ok, detail=detail)
    threading.Thread(target=run, name="agy-switch-verify", daemon=True).start()


# ---------------------------------------------------------------- 切换

def switch_to(needle: str, store: dict, *, sync: bool = True, do_refresh: bool = True,
              verbose: bool = True, force: bool = False,
              keyring: bool = True, full_sync: bool = False, restart: bool = False,
              conversation: str = "") -> dict:
    if sync:
        capture_live(store)
    target = resolve_account(store, needle)
    if target.get("ineligible_reason") and not force:
        # 不再硬拦：这个标记来自上一次配额检查，可能是过期快照（例如把 free-tier 地区限制
        # 误判成账号封禁）。与 AM 一致——是否真的可用，切换后由 agy 自己报错，用户可再切回。
        warn = ("该账号上次检查显示不可用（" + str(target["ineligible_reason"])[:160] + "），"
                "仍按你的要求切换；若 agy 报错可切回其他账号")
        target["_switch_warning"] = warn
        if verbose:
            print(yellow("  注意: " + warn))
    if target.get("agy_eligible") is False:
        why = (target.get("agy_ineligible_code") or target.get("agy_ineligible_reason")
               or "地区不支持")
        w = ("该账号被 Google 标记为 agy 不可用（" + str(why)[:140] +
             "），agy 会提示 not eligible 并拒绝使用")
        prev = str(target.get("_switch_warning") or "")
        target["_switch_warning"] = (prev + "；" + w) if prev else w
        if verbose:
            print(yellow("  注意: " + w))
    if target.get("requires_reauth"):
        raise SystemExit(
            f"{account_label(target)} 需要重新登录（{target.get('reauth_reason') or 'refresh_token 失效'}）\n"
            f"  修复: agy-switch add  (选同一个 Google 账号重新授权)")
    if do_refresh:
        ensure_fresh(store, target)
    cred = target["credential"]
    prev_id = str(store.get("active") or "")      # 供 reconcile 判断「是不是被旧会话写回」
    write_live_credential(cred)
    store["active"] = target["id"]
    target["last_switched_at"] = int(now())
    save_store(store)

    written_files = [str(LIVE_TOKEN)]
    notes: list[str] = []
    if keyring:
        notes.append("钥匙串 " + keyring_write(cred))
    if full_sync:
        extra = write_full_sync_files(cred)
        written_files.extend(extra)
        notes.append(f"兼容文件 {len(extra)} 个")

    # 核对：文件凭据必须真的指向目标账号（AM 的 verify_agy_credentials 思路）
    live_now = read_live_credential()
    expected = credential_refresh_token(cred)
    verified = bool(expected) and credential_refresh_token(live_now) == expected

    ring_verified = None
    if keyring:
        ring = keyring_read()
        if ring is not None:
            ring_verified = bool(expected) and credential_refresh_token(ring) == expected
            notes.append("钥匙串 " + ("核对 ✓" if ring_verified else "核对 ✗"))
            if not ring_verified:
                prev_warn = str(target.get("_switch_warning") or "")
                extra = "系统钥匙串里的凭据与目标账号不一致（文件已核对通过），agy 读文件不受影响"
                target["_switch_warning"] = (prev_warn + "；" + extra) if prev_warn else extra

    rr = {"killed": 0, "respawned": [], "total": 0}
    if restart:
        rr = restart_agy_sessions(conversation=conversation)
        if rr["respawned"]:
            how = f"--conversation {conversation}" if conversation else "agy -c"
            notes.append(f"原窗口重启 {len(rr['respawned'])} 个会话（{how} 续接）")
        if rr["killed"]:
            notes.append(f"结束裸终端 agy 会话 {rr['killed']} 个")
        if not rr["respawned"] and not rr["killed"]:
            notes.append("没有运行中的 agy 会话")

    target["_switch_verified"] = verified
    target["_switch_keyring"] = ring_verified
    target["_switch_files"] = written_files
    target["_switch_restarted"] = rr
    store["last_switch"] = {"id": target["id"], "email": account_email(target),
                            "ts": int(now()), "prev_id": prev_id}
    _switch_log_append(store, target, prev_id)
    save_store(store)

    if verbose:
        exp = account_expiry(target)
        print(green(cli_tr("✓ 已切换")) + f" → {bold(account_label(target))}"
              + dim(cli_tr(f"   (access token {human_left(exp)}后过期)")))
        print(dim(cli_tr(f"  写入: {LIVE_TOKEN}")))
        for extra in written_files[1:]:
            print(dim(f"        {extra}"))
        if notes:
            print(dim("        " + " · ".join(notes)))
        print((green(cli_tr("  核对: ✓ 凭据一致")) if verified else red(cli_tr("  核对: ✗ 凭据不一致，请重试或重新授权"))))
        if keyring:
            ring_text = "✓" if ring_verified else ("✗ 不一致" if ring_verified is False else "跳过（没装 agycred 或读不到）")
            print(dim(cli_tr("  钥匙串核对: ") + ring_text))
        running = agy_pids()
        if restart and rr["killed"]:
            print(green(cli_tr(f"  已结束 {rr['killed']} 个正在跑的 agy 会话")) + dim(cli_tr("，新开的会话会用新账号")))
        elif running:
            print(yellow(cli_tr(f"  注意: 还有 {len(running)} 个 agy 会话在跑——它们不仅继续用旧账号，还会在刷新时把旧凭据写回文件、悄悄撤销这次切换（实测会发生）。")))
            print(yellow(cli_tr("  想立即换号：`--restart`（tmux 会话原窗口续接重启；裸终端在原窗口退出后跑 `agy -c`，同窗口同对话）")))
        else:
            print(dim(cli_tr("  agy 新开一个会话即生效。")))
    return target


_RECONCILE_STATE = {"checked_at": 0.0}


def _cred_matches_account(acct: dict, cred: dict) -> bool:
    """这份凭据是不是属于这个账号：sub > 邮箱 > refresh_token 三级比对。"""
    if not isinstance(acct, dict) or not isinstance(cred, dict):
        return False
    claims = account_claims(cred)
    sub = claims.get("sub")
    if sub and acct.get("sub") == sub:
        return True
    email = (claims.get("email") or "").lower()
    if email and (account_email(acct) or "").lower() == email:
        return True
    rt = credential_refresh_token(cred)
    return bool(rt) and credential_refresh_token(acct.get("credential") or {}) == rt


def reconcile_live(store: dict, min_interval: float = 20.0, window: float = 900.0) -> dict | None:
    """旧 agy 会话把旧凭据写回时，自动纠正成切换后的账号。

    只在「live 又变回切换前那个账号」且距上次切换 15 分钟内触发；
    用户手动登录第三个账号属于正常行为，不插手。返回纠正结果或 None。
    """
    t = now()
    if t - _RECONCILE_STATE["checked_at"] < min_interval:
        return None
    _RECONCILE_STATE["checked_at"] = t
    last = store.get("last_switch") or {}
    active, prev = str(store.get("active") or ""), str(last.get("prev_id") or "")
    if not active or not prev or active == prev:
        return None
    try:
        if t - float(last.get("ts") or 0) > window:
            return None
    except (TypeError, ValueError):
        return None
    target = store["accounts"].get(active)
    if not target or not target.get("credential"):
        return None
    live = read_live_credential()
    if not live or _cred_matches_account(target, live):
        return None
    prev_acct = store["accounts"].get(prev)
    if not prev_acct:
        return None
    live_id = None
    try:
        live_id, _ = find_account(store, live)
    except Exception as exc:
        _note_error("reconcile_find", exc)
    if live_id is None and _cred_matches_account(prev_acct, live):
        live_id = prev
    if live_id is None:
        # 凭据里没有 id_token、refresh_token 又被轮换过：用 userinfo 认一次（每个切换周期只探一次）
        stamp = str(last.get("ts"))
        if _RECONCILE_STATE.get("probed_for") != stamp:
            _RECONCILE_STATE["probed_for"] = stamp
            try:
                info = fetch_userinfo(live, timeout=6)
            except Exception as exc:
                _note_error("reconcile_probe", exc)
                info = {}
            email = str(info.get("email") or "").lower()
            sub_id = str(info.get("sub") or "")
            for aid, acct in store["accounts"].items():
                if (sub_id and acct.get("sub") == sub_id) or (
                        email and (account_email(acct) or "").lower() == email):
                    live_id = aid
                    break
    if live_id != prev:
        return None
    write_live_credential(target["credential"])
    audit_log("reconcile", active=account_email(target), was=str(last.get("email") or ""))
    try:
        notify_if_enabled(store, "切换被旧会话撤销，已自动纠正",
                          "已把凭据改回 " + account_email(target) + "；建议重启正在跑的 agy",
                          tag="reconcile:%s:%s" % (active, last.get("ts")))
    except Exception:
        pass
    return {"restored": active, "reverted_to": prev}


def agy_running() -> list[str]:
    pids = []
    try:
        for entry in os.listdir("/proc"):
            if not entry.isdigit():
                continue
            try:
                cmdline = Path(f"/proc/{entry}/cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", "replace")
            except OSError:
                continue
            if re.search(r"(^|\s|/)(agy|antigravity)(\s|$)", cmdline) and "agy-switch" not in cmdline:
                pids.append(f"{entry}: {cmdline.strip()[:90]}")
    except OSError:
        pass
    return pids


# ---------------------------------------------------------------- 渲染

def _fmt_tokens(n) -> str:
    """tokdash 风格紧凑数字：1.38B / 255.4M / 12.3k。"""
    try:
        n = float(n or 0)
    except (TypeError, ValueError):
        return "0"
    for unit, div in (("B", 1e9), ("M", 1e6), ("k", 1e3)):
        if abs(n) >= div:
            return f"{n / div:.2f}{unit}" if unit == "B" else f"{n / div:.1f}{unit}"
    return str(int(n))


def human_countdown(reset) -> str:
    """紧凑倒计时：4h42m / 6d13h / 23m / 即将重置（对齐 AM 的 formatTimeRemaining）。"""
    if not reset:
        return ""
    try:
        txt = str(reset).strip()
        if txt.endswith("Z"):
            txt = txt[:-1] + "+00:00"
        dt = datetime.fromisoformat(txt)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.now().astimezone().tzinfo)
        left = (dt - datetime.now().astimezone()).total_seconds()
    except (ValueError, TypeError):
        return ""
    if left <= 0:
        return "即将重置"
    days = int(left // 86400)
    hours = int(left % 86400 // 3600)
    mins = int(left % 3600 // 60)
    if days:
        return f"{days}d{hours}h"
    if hours:
        return f"{hours}h{mins}m"
    return f"{max(1, mins)}m"


def _short_group_note(description: str) -> str:
    """把 Argon 这类分组说明压成一句中文。"""
    text = str(description or "")
    low = text.lower()
    if "argon" in low and ("separate" in low or "ultra" in low):
        return "Argon 额度独立计费：Pro 计划单独计算，Ultra 才并入 Gemini 大桶"
    return text.strip()[:72]


def _short_disabled_reason(reason: str) -> str:
    """把「周额度用尽导致 5h 停用」翻成一句中文，其它情况回退原文。"""
    low = str(reason or "").lower()
    if "weekly limit" in low and "does not currently apply" in low:
        return "周额度已用尽，5 小时额度暂不适用"
    return str(reason or "").strip()[:64]


def _fmt_reset_short(reset) -> str:
    """重置时间显示成 MM-DD HH:MM（tokdash 风格）。"""
    if not reset:
        return ""
    try:
        txt = str(reset).strip()
        if txt.endswith("Z"):
            txt = txt[:-1] + "+00:00"
        dt = datetime.fromisoformat(txt)
        if dt.tzinfo is not None:
            dt = dt.astimezone()
        return dt.strftime("%m-%d %H:%M")
    except (ValueError, TypeError):
        return str(reset)[:16]


def quota_bar_tokdash(used_pct, width: int = 16) -> str:
    """`[█████░░░░░░░░░░░]  34.0%` —— 已用占比填充（移植自 tokdash 摘要输出）。"""
    if used_pct is None:
        return dim("[" + "?" * width + "]") + dim("   n/a")
    filled = int(round(max(0.0, min(100.0, used_pct)) / 100 * width))
    color = green if used_pct <= 50 else (yellow if used_pct <= 80 else red)
    return color("█" * filled + "░" * (width - filled)) + f" {used_pct:5.1f}%"


def bucket_bar(frac: float) -> str:
    if frac is None:
        return dim("n/a")
    width = 10
    filled = int(round(frac * width))
    color = green if frac >= 0.5 else (yellow if frac >= 0.2 else red)
    return color("█" * filled + "░" * (width - filled)) + f" {frac * 100:5.1f}%"


def render_state(store: dict, quotas: dict[str, dict] | None = None) -> None:
    live = read_live_credential()
    live_claims = account_claims(live) if live else {}
    live_email = live_claims.get("email") or ""
    active_id = store.get("active")
    accounts = list(store["accounts"].values())
    quotas = quotas or {}

    print()
    print(bold(cli_tr("  Antigravity 账号")) + dim(cli_tr(f"   agy {agy_version()}  存储: 文件凭据")))
    if live:
        exp = parse_ts(((live.get("token") or {}).get("expiry")))
        print(cli_tr("  当前 agy 登录: ") + green(live_email or "?") + dim(cli_tr(f"   token {human_left(exp)}后过期")))
        active_acct = store["accounts"].get(store.get("active")) if store.get("active") else None
        if active_acct and live_email and account_email(active_acct).lower() != live_email.lower():
            print("  " + red(cli_tr(f"注意: agy 文件被改成 {live_email}，不是上次切换的 {account_email(active_acct)}"))
                  + dim(cli_tr("\n        可能是仍在跑的旧 agy 会话写回了自己的凭据；"
                        "用 `agy-switch use <账号> --restart` 覆盖回来")))
    else:
        print(cli_tr("  当前 agy 登录: ") + yellow(cli_tr("未登录 / 读不到凭据")))
    running = agy_running()
    if running:
        print("  " + yellow(cli_tr(f"注意: 有 {len(running)} 个 agy 进程在跑，切号只影响之后新开的会话")))
    print()

    if not accounts:
        print(dim(cli_tr("  账号库是空的。运行 `agy-switch import` 收录当前登录，或 `agy-switch add` 添加新账号。")))
        print()
        return

    header = cli_tr(f"  {'':2} {'账号':32} {'套餐':16} {'凭据':14} {'额度'}")
    print(dim(header))
    print(dim("  " + "─" * 96))
    for idx, acct in enumerate(accounts, 1):
        email = account_label(acct)
        is_live = bool(live_email) and email.lower() == live_email.lower()
        mark = green("●") if is_live else (dim("○") if acct.get("id") == active_id else " ")
        exp = account_expiry(acct)
        expires = human_left(exp) if exp else "?"
        q = quotas.get(acct["id"]) or {}
        plan = (q.get("plan") or "").replace("Google AI ", "") or "-"
        agy_bad = acct.get("agy_eligible") is False
        if acct.get("ineligible_reason"):
            status = red(cli_tr("不可用"))
        elif agy_bad:
            status = red(cli_tr("agy不可用"))
        elif acct.get("requires_reauth"):
            status = red(cli_tr("需重新登录"))
        elif is_live:
            status = green(cli_tr("使用中"))
        elif exp and exp < now():
            status = yellow(cli_tr("已过期"))
        else:
            status = dim(cli_tr("缓存"))
        print(f"  {mark} {idx:<2} {email[:32]:32} {plan[:16]:16} {status:14} " +
              dim(f"token {expires}"))
        groups = q.get("groups") or []
        if acct.get("ineligible_reason"):
            print("        " + red(cli_tr("不可用: ") + str(acct["ineligible_reason"])[:110]))
        elif agy_bad:
            print("        " + red(cli_tr("agy 资格: ") + str(acct.get("agy_ineligible_code") or "") + " " +
                                   str(acct.get("agy_ineligible_reason") or "")[:100]))
        elif q.get("error"):
            print("        " + red(cli_tr("额度: ") + str(q["error"])[:100]))
        for group in groups:
            for bucket in group["buckets"]:
                if bucket["remaining"] is None:
                    continue
                bar = bucket_bar(bucket["remaining"])
                reset = human_reset(bucket.get("reset"))
                print(f"        {bucket['label']:16} {bar}   {dim(reset)}")
        print()
    print(dim(cli_tr("  切换: agy-switch use <序号|邮箱>      界面: agy-switch serve --open")))
    print()


# ---------------------------------------------------------------- Web UI

STATE_HTML = r"""<!doctype html>
<html lang="zh-CN"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Antigravity 账号切换</title>
<link rel="icon" href='data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 64 64%22%3E%3Crect width=%2264%22 height=%2264%22 rx=%2214%22 fill=%22%232563eb%22/%3E%3Cpath d=%22M32 13 L47 46 H40.5 L32 26.5 L23.5 46 H17 Z%22 fill=%22%23fff%22/%3E%3Ccircle cx=%2246%22 cy=%2220%22 r=%225%22 fill=%22%2334d399%22/%3E%3C/svg%3E'>
<script>
window.__AGY_TOKEN__ = "__AGY_TOKEN_VALUE__";
try {
  var qs = new URLSearchParams(location.search).get('theme');
  var _days = new URLSearchParams(location.search).get('days');
  if (_days) window.__usageDays = (_days === 'all' ? 0 : +_days);
  window.__settingsTab = new URLSearchParams(location.search).get('settab');
  if (qs === 'light' || qs === 'dark') { localStorage.setItem('agy_theme', qs); }
  var saved = localStorage.getItem('agy_theme');
  if (!saved) saved = matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  document.documentElement.dataset.theme = saved;
} catch (e) {}
</script>
<style>
  /* 设计语言移植自 Antigravity-Manager v5.0.4 (CC BY-NC-SA 4.0)：
     StatsCard / AccountDonutGauge / QuotaItem / GroupQuotaCard / BestAccounts */
  :root{--bg:#0b0f17;--panel:#111827;--panel2:#172033;--line:rgba(148,163,184,.14);--text:#e8edf6;--muted:#93a1b5;
        --green:#34d399;--amber:#fbbf24;--red:#fb7185;--blue:#60a5fa;--blueb:#3b82f6;--cyan:#22d3ee;
        /* 主题语义层：两套主题都覆盖，组件规则统一引用 */
        --surface:#111827;--surface2:#172033;--surface3:rgba(148,163,184,.10);
        --text2:#cbd5e1;--text3:#aeb9cb;--muted2:#93a1b5;--muted3:#7f8da3;
        --track:rgba(148,163,184,.16);--hover:rgba(148,163,184,.07);
        --card-border:rgba(148,163,184,.15);--header-bg:rgba(11,15,23,.78);
        --body-glow:#152036;--shadow:0 1px 2px rgba(0,0,0,.35),0 10px 28px -18px rgba(0,0,0,.6);
        --ring:rgba(96,165,250,.45);--radius:14px;--mono:ui-monospace,SFMono-Regular,Menlo,monospace}
  html[data-theme="light"]{
        --bg:#f4f6fb;--panel:#ffffff;--panel2:#f7f9fd;--line:rgba(15,23,42,.09);--text:#111c2e;--muted:#64748b;
        --surface:#ffffff;--surface2:#f7f9fd;--surface3:rgba(15,23,42,.045);
        --text2:#2f3f55;--text3:#41526a;--muted2:#5b6b80;--muted3:#6f7e93;
        --track:rgba(15,23,42,.08);--hover:rgba(15,23,42,.035);
        --card-border:rgba(15,23,42,.08);--header-bg:rgba(255,255,255,.82);
        --body-glow:#e6edfb;--shadow:0 1px 2px rgba(15,23,42,.05),0 10px 28px -18px rgba(15,23,42,.16);
        --green:#059669;--amber:#b45309;--red:#e11d48;--blue:#2563eb;--blueb:#1d4ed8;--cyan:#0e7490;
        --ring:rgba(37,99,235,.35)}
  *{box-sizing:border-box}
  body{margin:0;background:radial-gradient(1100px 520px at 18% -8%,var(--body-glow) 0%,var(--bg) 55%) fixed;
       color:var(--text);font:14px/1.55 -apple-system,"Segoe UI",Roboto,"Noto Sans SC",sans-serif;
       -webkit-font-smoothing:antialiased;-moz-osx-font-smoothing:grayscale}
  ::selection{background:rgba(59,130,246,.28)}
  button:focus-visible,select:focus-visible,input:focus-visible,a:focus-visible{outline:2px solid var(--ring);outline-offset:1px}
  .wrap{max-width:1240px;margin:0 auto;padding:0 20px 60px}
  header{position:sticky;top:0;z-index:20;backdrop-filter:blur(12px);background:var(--header-bg);
         border-bottom:1px solid var(--line);margin:0 -20px;padding:10px 20px}
  .head-in{max-width:1240px;margin:0 auto;display:flex;align-items:center;gap:16px;flex-wrap:wrap}
  .brand{font-weight:700;font-size:16px;display:flex;align-items:center;gap:8px}
  .brand .dot{width:9px;height:9px;border-radius:50%;background:var(--green);box-shadow:0 0 12px var(--green)}
  .badge{font-size:11px;color:var(--muted);border:1px solid var(--line);border-radius:20px;padding:1px 9px}
  nav.tabs{display:flex;gap:3px;background:var(--surface3);border:1px solid var(--line);border-radius:12px;padding:4px;margin:0 auto}
  nav.tabs a{color:var(--muted);text-decoration:none;padding:5px 14px;border-radius:9px;font-size:13px;white-space:nowrap;transition:.15s}
  nav.tabs a:hover{color:var(--text)}
  nav.tabs a.active{background:var(--blueb);color:#fff;box-shadow:0 2px 8px rgba(37,99,235,.35)}
  .head-actions{margin-left:auto;display:flex;gap:8px;flex-wrap:wrap}
  button{font:inherit;cursor:pointer;border-radius:10px;border:1px solid var(--line);background:var(--panel2);
         color:var(--text);padding:6px 13px;transition:.15s}
  button:hover{border-color:var(--line);background:var(--hover)}
  button.primary{background:var(--blueb);border-color:var(--blueb);color:#fff;box-shadow:0 4px 14px rgba(37,99,235,.25)}
  button.primary:hover{background:var(--blue)}
  button.warn{color:#fbbf24;border-color:rgba(245,158,11,.35);background:rgba(245,158,11,.08)}
  button.warn:hover{background:rgba(245,158,11,.15)}
  button.danger{color:#fb7185;border-color:rgba(244,63,94,.35);background:rgba(244,63,94,.07)}
  button.danger:hover{background:rgba(244,63,94,.13)}
  button:disabled{opacity:.5;cursor:default}
  .hidden{display:none !important}
  main{padding-top:18px}
  .page{display:none}
  .page.active{display:block}
  h2{font-size:14.5px;margin:0 0 14px;font-weight:700;display:flex;align-items:center;gap:8px}
  h2 .sub{font-size:11.5px;color:var(--muted);font-weight:400}
  .grid{display:grid;gap:14px}
  .grid>*{min-width:0}
  .stat-row{grid-template-columns:repeat(auto-fit,minmax(230px,1fr))}
  .card{background:var(--panel);border:1px solid var(--card-border);border-radius:var(--radius);padding:15px 16px;
        box-shadow:var(--shadow);min-width:0}
  .chart-scroll{width:100%;max-width:100%;overflow-x:auto;overflow-y:hidden;padding-bottom:4px}
  .chart-scroll.monthly-chart{overflow:visible}
  .chart-scroll.monthly-chart .tokbars,.chart-scroll.monthly-chart .bars{width:100%;min-width:0}
  .stat .label{color:var(--muted);font-size:12px}
  .stat .value{font-size:24px;font-weight:700;margin-top:2px}
  .stat .desc{color:var(--muted);font-size:11.5px;margin-top:2px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .two{grid-template-columns:1.05fr .95fr}
  @media(max-width:900px){.two{grid-template-columns:1fr}}
  .three{grid-template-columns:repeat(3,1fr)}
  @media(max-width:1000px){.three{grid-template-columns:1fr}}
  /* ---- AM StatsCard ---- */
  .statc{display:flex;align-items:center;gap:14px;padding:16px 18px}
  .statc .ico{width:44px;height:44px;border-radius:12px;flex:none;display:flex;align-items:center;justify-content:center}
  .statc .ico svg{width:22px;height:22px}
  .statc .stx{flex:1;min-width:0}
  .statc .st-t{color:var(--muted);font-size:12px}
  .statc .st-v{font-size:20px;font-weight:800;margin-top:1px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;
               letter-spacing:-.3px;word-break:break-all}
  .statc .st-d{color:var(--muted);font-size:11.5px;margin-top:2px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .i-emerald{background:rgba(16,185,129,.12);color:#34d399}
  .i-blue{background:rgba(59,130,246,.12);color:#60a5fa}
  .i-cyan{background:rgba(6,182,212,.12);color:#22d3ee}
  .i-amber{background:rgba(245,158,11,.12);color:#fbbf24}
  .i-rose{background:rgba(244,63,94,.12);color:#fb7185}
  .t-emerald{color:#34d399}.t-amber{color:#fbbf24}.t-rose{color:#fb7185}.t-cyan{color:#22d3ee}.t-blue{color:#60a5fa}.t-gray{color:#9aa0ac}
  /* ---- AM AccountDonutGauge ---- */
  .donut{position:relative;border-radius:50%;flex:none}
  .donut svg{display:block}
  .donut .center{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;pointer-events:none}
  .donut .center b{font-size:28px;line-height:1;font-weight:900;font-family:ui-monospace,Menlo,monospace}
  .donut .center span{font-size:10px;color:var(--muted);margin-top:4px;font-weight:500}
  .legend{display:flex;flex-direction:column;gap:8px;font-size:12.5px;min-width:0}
  .legend .row{display:flex;align-items:center;gap:8px;color:var(--muted)}
  .legend .row b{color:var(--text);margin-left:auto;font-weight:700;font-family:ui-monospace,Menlo,monospace}
  .sw{width:9px;height:9px;border-radius:3px;flex:none}
  /* ---- AM QuotaItem 配额胶囊 ---- */
  .qpill{position:relative;height:22px;display:flex;align-items:center;gap:6px;margin:5px 0;
         padding:0 7px;border-radius:7px;border:1px solid rgba(255,255,255,.06);background:var(--hover);overflow:hidden}
  .qpill .fill{position:absolute;top:0;bottom:0;left:0;opacity:.18;transition:width .7s ease}
  .qpill .lab,.qpill .badgep,.qpill .rst{position:relative;z-index:1}
  .qpill .lab{font-size:10px;font-family:ui-monospace,Menlo,monospace;color:#c4cad3;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .qpill .badgep{font-size:9.5px;font-weight:700;font-family:ui-monospace,Menlo,monospace;padding:1px 7px;border-radius:999px;border:1px solid}
  .qpill .rst{margin-left:auto;font-size:9.5px;font-family:ui-monospace,Menlo,monospace;color:#60a5fa;white-space:nowrap}
  /* ---- AM GroupQuotaCard 胶囊：底部强调线 + 一行三栏 ---- */
  .qpill{position:relative;height:22px;display:flex;align-items:center;gap:7px;margin:3.5px 0;
         padding:0 7px;border-radius:6px;border:1px solid rgba(255,255,255,.055);
         background:rgba(255,255,255,.045);overflow:hidden}
  .qpill .qbar{position:absolute;left:0;bottom:0;height:2.5px;border-radius:0 999px 999px 0;transition:width .7s ease-out}
  .qpill .qlab,.qpill .qtime,.qpill .qval{position:relative;z-index:1}
  .qpill .qlab{flex:1;min-width:0;display:flex;align-items:center;gap:4px;font-size:10px;font-weight:700;
              color:#d5dbe6;white-space:nowrap;overflow:hidden}
  .qpill .qlab b{font-size:9px;font-weight:600;color:#aeb8c8;flex:none}
  .qpill .qdot{width:5px;height:5px;border-radius:50%;flex:none}
  .qpill .qtime{width:60px;flex:none;font-size:9.5px;font-family:ui-monospace,Menlo,monospace;
                color:#5b9bd5;display:flex;align-items:center;gap:2px;white-space:nowrap}
  .qpill .qtime.soon{color:#34d399}
  .qpill .qval{width:34px;flex:none;text-align:right;font-size:10px;font-weight:700;
               font-family:ui-monospace,Menlo,monospace}
  .qpill.off{border-color:rgba(245,158,11,.28);background:rgba(245,158,11,.06)}
  .qpill.off .qlab{color:#b0a998}
  .qpill.off .qval{color:#d8a44a;width:38px}
  .qpill.off .qtime{color:#8a7f63}
  .qdot.c-emerald{background:#10b981}.qdot.c-amber{background:#f59e0b}
  .qdot.c-rose{background:#f43f5e}.qdot.c-gray{background:#6b7280}
  .qval.emerald{color:#34d399}.qval.amber{color:#fbbf24}.qval.rose{color:#fb7185}.qval.gray{color:var(--text3)}
  .tabs2{display:inline-flex;gap:3px;padding:3px;border-radius:10px;background:var(--hover);border:1px solid var(--line)}
  .tabs2 button{padding:6px 12px;font-size:12.5px;border:0;border-radius:7px;background:transparent;color:var(--text3);cursor:pointer}
  .tabs2 button:hover{color:#e6ebf5}
  .tabs2 button.on{background:rgba(59,130,246,.22);color:#bfdbfe;font-weight:600}
  .imp-row{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:11px 13px;
           border:1px solid var(--line);border-radius:10px;background:rgba(255,255,255,.035)}
  .ta{width:100%;min-height:120px;padding:9px 11px;border-radius:9px;border:1px solid var(--line);
      background:#0d1119;color:var(--text);font-family:ui-monospace,Menlo,monospace;font-size:12px;resize:vertical}
  .mgrid{display:flex;flex-direction:column;gap:3px}
  .mscroll{max-height:300px;overflow:auto;padding-right:4px}
  .prio{display:flex;gap:10px;align-items:flex-end;flex-wrap:wrap;margin:8px 0 4px}
  .prio label{display:flex;flex-direction:column;gap:4px;font-size:11px;color:var(--muted)}
  .prio input{width:92px;padding:6px 8px;border-radius:8px;border:1px solid var(--line);
              background:#0d1119;color:var(--text);font-size:12px}
  .mgrid .mrow{display:grid;grid-template-columns:1fr auto 58px;gap:10px;align-items:center;
               padding:4px 8px;border-radius:6px;background:rgba(255,255,255,.035);font-size:12px}
  .mgrid .mn{color:#c3ccd9;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .mgrid .mv{font-family:ui-monospace,Menlo,monospace;font-weight:700;text-align:right;min-width:38px}
  .mgrid .mv.emerald{color:#34d399}.mgrid .mv.amber{color:#fbbf24}.mgrid .mv.rose{color:#fb7185}.mgrid .mv.gray{color:var(--text3)}
  .mgrid .mr{color:var(--muted3);font-size:11px;font-family:ui-monospace,Menlo,monospace;text-align:right}
  .selbar{display:flex;align-items:center;gap:7px;padding:4px 10px;border-radius:9px;
          background:rgba(59,130,246,.12);border:1px solid rgba(59,130,246,.32);font-size:12px}
  .selbar b{color:#bfdbfe;font-weight:600}
  .selbar button{padding:3px 9px;font-size:11.5px}
  .acctchk{accent-color:#3b82f6;width:13px;height:13px;cursor:pointer}
  table td{padding:9px 10px}
  .listfoot{padding:12px 4px 2px;font-size:12px}
  .lrow1{display:flex;align-items:center;gap:10px;padding:5px 0}
  .lrow1 .lnm{width:118px;flex:none;font-size:11.5px;color:var(--text2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .lrow1 .ltr{flex:1;height:5px;border-radius:99px;background:var(--track);overflow:hidden}
  .lrow1 .ltr i{display:block;height:100%;border-radius:99px}
  .lrow1 .lpc{width:42px;flex:none;text-align:right;font-size:11px;font-weight:700;font-family:ui-monospace,Menlo,monospace}
  .lrow1 .lrs{width:66px;flex:none;text-align:right;font-size:10px;color:var(--muted3);font-family:ui-monospace,Menlo,monospace}
  .verbtn{margin-left:8px;padding:2px 9px;font-size:11px;border-radius:7px;cursor:pointer;
          background:rgba(59,130,246,.16);border:1px solid rgba(59,130,246,.42);color:#bfdbfe}
  .verbtn:hover{background:rgba(59,130,246,.26)}
  .linelig{display:inline-block;padding:6px 10px;border-radius:8px;font-size:11.5px;
           background:rgba(244,63,94,.10);border:1px solid rgba(244,63,94,.30);color:#fda4af}
  .lbar{margin:3px 0}
  .lbar .ln{display:flex;justify-content:space-between;align-items:baseline;margin-bottom:3px}
  .lbar .nm{font-size:11.5px;font-weight:600;color:var(--text2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .lbar .pc{font-size:11px;font-weight:700;font-family:ui-monospace,Menlo,monospace;flex:none;margin-left:8px}
  .lbar .tr{height:4px;border-radius:99px;background:var(--track);overflow:hidden}
  .lbar .tr i{display:block;height:100%;border-radius:99px}
  .lbar .rs{text-align:right;font-size:9.5px;color:var(--muted3);margin-top:1px;font-family:ui-monospace,Menlo,monospace}
  .acct{padding:15px 16px 11px;display:flex;flex-direction:column;min-height:172px;
        border-color:var(--card-border);box-shadow:var(--shadow);position:relative}
  .acct-del{position:absolute;top:8px;right:8px;width:25px;height:25px;display:grid;place-items:center;
            border:0;border-radius:7px;background:transparent;color:var(--muted3);cursor:pointer;
            opacity:.38;transition:.15s;z-index:2}
  .acct-del:hover{background:rgba(244,63,94,.16);color:#fda4af;opacity:1}
  .acct:hover .acct-del,.acct-del:focus-visible{opacity:1}
  @media (hover:none){.acct-del{opacity:.8}}
  html[data-theme="light"] .acct-del:hover{background:rgba(225,29,72,.10);color:#be123c}
  /* 行内二次确认（删除账号）：贴着触发按钮弹出，不再用浏览器原生 confirm */
  .confirm-pop{position:fixed;z-index:120;width:272px;max-width:calc(100vw - 16px);
               background:var(--panel);border:1px solid var(--line);border-radius:14px;
               box-shadow:0 18px 48px rgba(0,0,0,.45);padding:14px 15px 12px;
               animation:cpIn .14s ease-out}
  @keyframes cpIn{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:none}}
  .confirm-pop::before{content:"";position:absolute;top:-5px;right:18px;width:9px;height:9px;
                       background:var(--panel);border-left:1px solid var(--line);
                       border-top:1px solid var(--line);transform:rotate(45deg)}
  .confirm-pop.above::before{top:auto;bottom:-5px;border:0;border-right:1px solid var(--line);
                             border-bottom:1px solid var(--line);transform:rotate(45deg)}
  .confirm-pop .cp-h{font-size:13px;font-weight:700;color:var(--text);margin-bottom:6px}
  .confirm-pop .cp-b{font-size:12px;line-height:1.65;color:var(--muted);word-break:break-word}
  .confirm-pop .cp-email{color:var(--text2);font-weight:600;word-break:break-all}
  .confirm-pop .cp-acts{display:flex;justify-content:flex-end;gap:8px;margin-top:13px}
  .confirm-pop button{padding:5px 13px;font-size:12px;border-radius:8px;border:1px solid var(--line);
                      background:var(--panel2);color:var(--text2);cursor:pointer;transition:.14s}
  .confirm-pop button:hover{background:var(--hover)}
  .confirm-pop .cp-ok{background:rgba(244,63,94,.12);border-color:rgba(244,63,94,.36);
                      color:#fda4af;font-weight:600}
  .confirm-pop .cp-ok:hover{background:rgba(244,63,94,.24);color:#fecdd3}
  html[data-theme="light"] .confirm-pop .cp-ok{color:#be123c}
  .confirm-pop button:focus-visible{outline:2px solid var(--ring);outline-offset:1px}
  .acct .mbars{display:flex;flex-direction:column;gap:14px;margin-top:14px}
  .quota-value{margin-top:10px;padding:5px 8px;border-radius:8px;background:rgba(34,211,238,.08);
               border:1px solid rgba(34,211,238,.22);color:#a5f3fc;font-size:10.5px;font-family:ui-monospace,Menlo,monospace}
  html[data-theme="light"] .quota-value{background:rgba(8,145,178,.07);border-color:rgba(8,145,178,.20);color:#0e7490}
  .acct .mbar .ln{display:flex;justify-content:space-between;align-items:baseline;margin-bottom:6px}
  .acct .mbar .nm{font-size:13px;font-weight:600;color:var(--text2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .acct .mbar .pc{font-size:13px;font-weight:700;font-family:ui-monospace,Menlo,monospace;flex:none;margin-left:8px}
  .acct .mbar .tr{height:6px;border-radius:99px;background:var(--track);overflow:hidden}
  .acct .mbar .tr i{display:block;height:100%;border-radius:99px}
  .acct .mbar .rs{text-align:right;font-size:10.5px;color:var(--muted2);margin-top:5px;
                  font-family:ui-monospace,Menlo,monospace}
  .acct .card-foot{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;
                   gap:6px 8px;margin-top:auto;padding-top:14px}
  .acct .card-foot .when{font-size:10.5px;color:var(--muted3);line-height:1.45;white-space:nowrap}
  .acct .card-foot .acctchk{margin-right:2px}
  .acct .card-foot .icos{margin-left:auto}
  .icos{display:flex;gap:1px;flex:none;align-items:center}
  .icos .switchbtn{width:auto;min-width:48px;padding:0 8px;font-size:11.5px;font-weight:600;
                   background:rgba(59,130,246,.16);color:#93c5fd}
  .icos .switchbtn:hover{background:rgba(59,130,246,.28);color:#dbeafe}
  .icos .switchbtn:disabled{background:rgba(16,185,129,.12);color:#6ee7b7}
  .icobtn{width:27px;height:27px;display:grid;place-items:center;border:0;background:transparent;
          color:#8b98ad;border-radius:7px;cursor:pointer;transition:.15s}
  .icobtn:hover{background:rgba(255,255,255,.09);color:#e6ebf5}
  .icobtn.danger:hover{background:rgba(244,63,94,.16);color:#fda4af}
  .icobtn:disabled{opacity:.45;cursor:default}
  .b-emerald{background:#10b981}.b-amber{background:#f59e0b}.b-rose{background:#f43f5e}.b-gray{background:#6b7280}
  .qminis{display:flex;gap:5px;flex-wrap:wrap}
  .qmini{position:relative;display:inline-flex;align-items:center;gap:5px;height:18px;padding:0 7px;
         border-radius:5px;border:1px solid rgba(255,255,255,.06);background:rgba(255,255,255,.045);
         overflow:hidden;font-size:10px;font-family:ui-monospace,Menlo,monospace}
  .qmini i{position:absolute;left:0;bottom:0;height:2px;background:currentColor;opacity:.85}
  .qmini em{font-style:normal;color:var(--text3);position:relative;z-index:1;white-space:nowrap}
  .qmini b{font-weight:700;position:relative;z-index:1;min-width:24px;text-align:right}
  .qmini b.emerald{color:#34d399}.qmini b.amber{color:#fbbf24}.qmini b.rose{color:#fb7185}.qmini b.gray{color:var(--text3)}
  .qmini.off em{color:#b0a998}
  .qmini.off b{color:#fbbf24;min-width:auto}
  .rowacts{display:flex;gap:5px}
  .rowacts button{padding:3px 9px;font-size:11.5px;border-radius:6px;border:1px solid rgba(255,255,255,.09);
        background:var(--hover);color:#c3ccd9;cursor:pointer}
  .rowacts button:hover{background:rgba(255,255,255,.10);color:#fff}
  .rowacts button.primary{background:rgba(59,130,246,.16);border-color:rgba(59,130,246,.4);color:#93c5fd}
  .rowacts button.danger{background:rgba(244,63,94,.08);border-color:rgba(244,63,94,.28);color:#fda4af}
  .rowacts button:disabled{opacity:.5;cursor:default}
  .acct-acts{display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-top:11px;padding-top:10px;border-top:1px solid var(--line)}
  .acct-acts button{display:flex;align-items:center;justify-content:center;gap:4px;padding:5px 4px;
        font-size:11.5px;font-weight:600;border-radius:7px;border:1px solid rgba(255,255,255,.08);
        background:rgba(255,255,255,.045);color:#c3ccd9;cursor:pointer;transition:.15s}
  .acct-acts button:hover{background:rgba(255,255,255,.09);color:#fff}
  .acct-acts button.primary{background:rgba(59,130,246,.16);border-color:rgba(59,130,246,.42);color:#93c5fd}
  .acct-acts button.primary:hover{background:rgba(59,130,246,.28);color:#dbeafe}
  .acct-acts button.danger{background:rgba(244,63,94,.08);border-color:rgba(244,63,94,.3);color:#fda4af}
  .acct-acts button.danger:hover{background:rgba(244,63,94,.2)}
  .acct-acts button:disabled{opacity:.55;cursor:default}
  /* ---- 旧版配额行（保留给非卡片场景，如详情弹窗）---- */
  .qrow{margin:4px 0}
  .qrow .qhead{display:flex;justify-content:space-between;align-items:baseline;gap:8px}
  .qrow .qhead .name{font-size:11.5px;color:var(--text3);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .qrow .qhead .val{font-size:12px;font-weight:700;font-family:ui-monospace,Menlo,monospace}
  .qrow .qtrack{height:3px;border-radius:999px;background:rgba(255,255,255,.09);margin-top:5px;overflow:hidden}
  .qrow .qfill{display:block;height:100%;border-radius:999px;transition:width .7s ease}
  .qrow .qreset{font-size:9.5px;color:var(--muted3);margin-top:1px;text-align:right;line-height:1.35}
  .qrow .qreset.soon{color:#34d399}
  .qrow.off .name{color:#a9a396}
  .qrow.off .val{color:#fbbf24}
  .val.emerald{color:#34d399}.val.amber{color:#fbbf24}.val.rose{color:#fb7185}.val.gray{color:var(--text3)}
  .qpill.off{border-color:rgba(245,158,11,.28);background:rgba(245,158,11,.06)}
  .qpill.off .lab{color:#a9a396}
  .qpill.off .rst{color:#d8a44a}
  .badgep.off{background:rgba(245,158,11,.14);border-color:rgba(245,158,11,.38);color:#fbbf24}
  .qnote{margin:6px 0 2px;font-size:10.5px;color:#8b93a3;display:flex;align-items:center;gap:5px}
  .qnote:before{content:"";width:3px;height:11px;border-radius:2px;background:#3f4a5c}
  .fam .fl .fmodels{margin-left:6px;font-weight:400;font-size:10px;color:#6f7787;
                    overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:78%}
  .qpill .rst.soon{color:#34d399}
  .c-emerald{background:var(--green)}.c-amber{background:var(--amber)}.c-rose{background:var(--red)}.c-gray{background:#6b7280}
  .badgep.emerald{background:rgba(16,185,129,.15);border-color:rgba(16,185,129,.4);color:#6ee7b7}
  .badgep.amber{background:rgba(245,158,11,.15);border-color:rgba(245,158,11,.4);color:#fcd34d}
  .badgep.rose{background:rgba(244,63,94,.15);border-color:rgba(244,63,94,.4);color:#fda4af}
  .badgep.gray{background:rgba(107,114,128,.15);border-color:rgba(107,114,128,.4);color:var(--text3)}
  .badgep.cyan{background:rgba(6,182,212,.15);border-color:rgba(6,182,212,.4);color:#67e8f9}
  /* ---- AM GroupQuotaCard 家族分组 ---- */
  .fam{margin:6px 0}
  .fam .fl{font-size:11px;color:var(--muted);font-weight:600;margin-bottom:2px;display:flex;align-items:center;gap:5px}
  .fam .fl .dotm{width:7px;height:7px;border-radius:50%;flex:none}
  .fam .dotm.emerald{background:var(--green)}.fam .dotm.cyan{background:var(--cyan)}.fam .dotm.rose{background:var(--red)}.fam .dotm.amber{background:var(--amber)}
  /* ---- AM BestAccounts 家族头带 ---- */
  .famhead{display:flex;align-items:center;justify-content:space-between;padding:9px 12px;border-radius:12px;margin-bottom:12px;border:1px solid}
  .famhead .ft{font-size:12px;font-weight:700;display:flex;align-items:center;gap:6px}
  .famhead.emerald{background:rgba(16,185,129,.08);border-color:rgba(16,185,129,.3);color:#6ee7b7}
  .famhead.cyan{background:rgba(6,182,212,.08);border-color:rgba(6,182,212,.3);color:#67e8f9}
  /* ---- AM avatar ---- */
  .avatar.sm{width:30px;height:30px;border-radius:8px;font-size:13px}
  .seg{display:flex;gap:2px;background:var(--surface3);border:1px solid var(--line);border-radius:11px;padding:3px;flex-wrap:wrap}
  .seg button{border:none;background:transparent;padding:4px 11px;border-radius:8px;font-size:12px;color:var(--muted)}
  .seg button:hover{color:var(--text)}
  .seg button.on{background:var(--blueb);color:#fff}
  .seg button b{font-family:ui-monospace,Menlo,monospace;font-weight:700;margin-left:4px;opacity:.85}
  .vtoggle{display:flex;gap:2px;background:rgba(255,255,255,.06);border:1px solid var(--line);border-radius:11px;padding:3px}
  .vtoggle button{padding:4px 12px;border:none;background:transparent;border-radius:8px;font-size:12px;color:var(--muted)}
  .vtoggle button.on{background:var(--blueb);color:#fff}
  tr.live-row td{background:rgba(16,185,129,.05)}
  .urlbox{background:var(--surface2);border:1px solid var(--line);border-radius:9px;padding:10px 12px;
          font-size:11px;word-break:break-all;color:var(--text3);max-height:76px;overflow:auto;
          display:block;width:100%;box-sizing:border-box}
  .acct .top .avatar{width:30px;height:30px;border-radius:9px;font-size:13px}
  .curpill{flex:none;display:inline-block;font-size:10px;padding:1px 7px;border-radius:999px;
           border:1px solid rgba(96,165,250,.45);background:rgba(59,130,246,.12);color:var(--blue);vertical-align:middle}
  .avatar{width:38px;height:38px;border-radius:11px;flex:none;display:flex;align-items:center;justify-content:center;
          font-weight:800;font-size:16px;color:#fff;font-family:ui-monospace,Menlo,monospace}
  .av-0{background:linear-gradient(135deg,#2563eb,#4f46e5)}
  .av-1{background:linear-gradient(135deg,#059669,#10b981)}
  .av-2{background:linear-gradient(135deg,#d97706,#f59e0b)}
  .av-3{background:linear-gradient(135deg,#db2777,#f43f5e)}
  .av-4{background:linear-gradient(135deg,#0891b2,#06b6d4)}
  .av-5{background:linear-gradient(135deg,#7c3aed,#a855f7)}
  .meta{font-size:12px;color:var(--muted);display:flex;gap:12px;flex-wrap:wrap}
  button.ghost{background:transparent;border:1px solid var(--line);color:var(--text3)}
  button.ghost:hover{color:var(--text);border-color:var(--line)}
  .tag{display:inline-block;font-size:10.5px;padding:1px 8px;border-radius:999px;border:1px solid var(--line);
       color:var(--muted);background:var(--hover);vertical-align:middle}
  .tag.bad{border-color:rgba(244,63,94,.4);color:#fb7185;background:rgba(244,63,94,.12)}
  .tag.warn{border-color:rgba(245,158,11,.45);color:#f59e0b;background:rgba(245,158,11,.12)}
  .tag.info{border-color:rgba(6,182,212,.4);color:#22d3ee;background:rgba(6,182,212,.1)}
  .tag.ok{border-color:rgba(16,185,129,.4);color:#34d399;background:rgba(16,185,129,.12)}
  .tag.live{color:#062;background:var(--green);border-color:var(--green);font-weight:700}
  .tag.warn{color:#fbbf24;border-color:rgba(245,158,11,.4);background:rgba(245,158,11,.1)}
  .card.disabled-card{opacity:.55;filter:saturate(.6)}
  .acct-grid{grid-template-columns:repeat(auto-fill,minmax(288px,1fr));gap:12px}
  .acct .top{display:flex;align-items:center;gap:10px;padding-right:24px}
  .acct .email{font-weight:600;font-size:13px;color:var(--text2);display:flex;align-items:center;gap:6px;min-width:0}
  .acct .email>span.em{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
  .acct .tags{display:none}
  .acct .top>div{min-width:0}
  .acct .plan{display:none}
  .acct .foot{display:flex;align-items:center;gap:8px;margin-top:12px;padding-top:11px;border-top:1px solid var(--line)}
  .acct .foot .exp{font-size:11.5px;color:var(--muted);margin-right:auto}
  .acct .btns{display:flex;gap:6px}
  .acct .btns button{padding:4px 11px;font-size:12px}
  .acct.bad-card{}
  .acct .inelig{margin:14px 0 0;padding:10px 12px;border-radius:9px;display:flex;flex-direction:column;gap:3px;
        background:rgba(244,63,94,.09);border:1px solid rgba(244,63,94,.26);color:#fda4af;align-self:flex-start}
  .acct .inelig b{font-size:11.5px}
  .acct .inelig span{font-size:10.5px;color:#d99aa6;line-height:1.45}
  .acct.live-card{}
  .toolbar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:12px}
  .toolbar select,.toolbar input{background:var(--panel2);border:1px solid var(--line);color:var(--text);
        border-radius:9px;padding:6px 11px;font:inherit;font-size:13px;outline:none}
  .chips{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px}
  .chip{font-size:12px;color:var(--muted);background:var(--panel);border:1px solid var(--line);
        border-radius:20px;padding:3px 12px}
  .chip b{color:var(--text);font-weight:600}
  table{width:100%;border-collapse:collapse;font-size:12.5px}
  .table-wrap{width:100%;overflow-x:auto;-webkit-overflow-scrolling:touch}
  .table-wrap table{min-width:640px}
  th{color:var(--muted);font-weight:500;text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);white-space:nowrap}
  td{padding:7px 10px;border-bottom:1px solid var(--hover);white-space:nowrap;color:var(--text2)}
  tr:hover td{background:var(--hover)}
  td.wraptd{white-space:normal;word-break:break-all}
  .mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px}
  .num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
  .is-nil{color:var(--muted3)}
  /* ---- 请求日志（对齐 cc-switch 用量页） ---- */
  .req-tabs{display:inline-flex;gap:3px;padding:4px;margin:0 0 14px;background:var(--surface3);
            border:1px solid var(--line);border-radius:12px;flex-wrap:wrap}
  .req-tab{display:inline-flex;align-items:center;gap:7px;padding:6px 13px;border-radius:9px;border:1px solid transparent;
           background:transparent;color:var(--muted);font-size:13px;font-weight:600;transition:.15s}
  .req-tab:hover{color:var(--text);background:var(--hover)}
  .req-tab.on{color:#fff;background:linear-gradient(135deg,var(--blueb),var(--blue));border-color:transparent;
              box-shadow:0 8px 18px -12px rgba(37,99,235,.9)}
  .req-count{display:inline-block;padding:0 6px;border-radius:20px;background:var(--surface3);border:1px solid var(--line);
             font-size:11px;font-weight:600;color:var(--muted);font-variant-numeric:tabular-nums;line-height:17px}
  .req-tab.on .req-count{background:rgba(255,255,255,.2);border-color:transparent;color:#fff}
  .req-bar{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:9px 10px;margin:0 0 12px;
           background:var(--panel);border:1px solid var(--card-border);border-radius:12px;box-shadow:var(--shadow)}
  .req-bar-filters{display:flex;gap:8px;flex-wrap:wrap}
  .req-sel{height:32px;padding:0 9px;border:1px solid var(--line);border-radius:9px;background:var(--panel2);
           color:var(--text2);font:inherit;font-size:12.5px;transition:.15s}
  .req-sel:hover{border-color:var(--muted3);color:var(--text)}
  .req-bar-right{display:flex;align-items:center;gap:10px;margin-left:auto;flex-wrap:wrap}
  .req-sum{font-size:12px;color:var(--muted);white-space:nowrap}
  .req-sum b{color:var(--text2);font-weight:600;font-variant-numeric:tabular-nums}
  .req-btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;height:32px;padding:0 12px;
           border-radius:9px;border:1px solid var(--line);background:var(--panel2);color:var(--text2);
           font-size:12.5px;font-weight:600;transition:.15s}
  .req-btn:hover{background:var(--hover);color:var(--text)}
  .req-btn-primary{border-color:transparent;color:#fff;background:linear-gradient(135deg,var(--blueb),var(--blue));
                   box-shadow:0 8px 18px -12px rgba(37,99,235,.9)}
  .req-btn-primary:hover{color:#fff;filter:brightness(1.06);background:linear-gradient(135deg,var(--blueb),var(--blue))}
  .req-colicons{font-size:13px;line-height:1;opacity:.75}
  .req-colpick{position:relative}
  .req-colmenu{position:absolute;right:0;top:calc(100% + 6px);z-index:40;display:none;flex-direction:column;gap:1px;
               min-width:148px;padding:7px;background:var(--panel);border:1px solid var(--card-border);
               border-radius:11px;box-shadow:0 18px 40px -20px rgba(0,0,0,.55)}
  .req-colmenu.open{display:flex}
  .req-colitem{display:flex;align-items:center;gap:8px;padding:5px 8px;border-radius:7px;font-size:12.5px;
               color:var(--text2);cursor:pointer;white-space:nowrap}
  .req-colitem:hover{background:var(--hover)}
  .req-colitem input{margin:0;accent-color:var(--blueb)}
  .req-colitem.locked{opacity:.7;cursor:default}
  .req-card{padding:0;overflow:hidden}
  .req-card .table-wrap{overflow-x:auto}
  .req-table{min-width:100%;border-collapse:separate;border-spacing:0}
  .req-table thead th{padding:10px 9px;border-bottom:1px solid var(--line);background:var(--panel2);
                      color:var(--muted);font-size:11.5px;font-weight:600;letter-spacing:.02em;white-space:nowrap}
  .req-table td{padding:8px 9px;border-bottom:1px solid var(--line);color:var(--text2);
                font-size:12px;line-height:1.45;white-space:nowrap}
  .req-table tbody tr:last-child td{border-bottom:none}
  .req-row{cursor:pointer}
  .req-row td{transition:background .12s}
  .req-row:hover td{background:var(--hover)}
  .req-table th.req-grp,.req-table td.req-grp{position:relative;padding-left:17px}
  .req-table th.req-grp::before,.req-table td.req-grp::before{content:'';position:absolute;left:8px;top:9px;bottom:9px;
                width:1px;background:var(--track)}
  .req-app{display:inline-flex;align-items:center;gap:7px;white-space:nowrap}
  .req-dot{width:9px;height:9px;border-radius:3px;flex:none;
           background:linear-gradient(135deg,#7cc4ff,var(--blueb));box-shadow:0 0 0 3px rgba(59,130,246,.13)}
  .req-prov{color:var(--muted);font-size:12px;cursor:help}
  .req-acct{font-size:11.5px;color:var(--text2);max-width:190px;overflow:hidden;
            text-overflow:ellipsis;cursor:help}
  .req-model{font-size:12px;color:var(--text2)}
  .req-cost{color:var(--text);font-weight:600}
  .req-code{display:inline-block;padding:0 7px;border-radius:20px;border:1px solid rgba(52,211,153,.28);
            background:rgba(16,185,129,.10);color:var(--green);font-size:11px;font-weight:600;
            font-variant-numeric:tabular-nums;line-height:17px}
  .req-help{display:inline-flex;align-items:center;justify-content:center;width:12px;height:12px;border-radius:50%;
            border:1px solid var(--line);color:var(--muted);font-size:9px;font-weight:700;cursor:help;vertical-align:1px}
  .req-empty{padding:30px 0 !important;text-align:center;color:var(--muted) !important;font-size:12.5px}
  .req-warn{margin:10px 0;padding:9px 12px;border-radius:10px;font-size:12px;line-height:1.6;
            border:1px solid rgba(245,158,11,.32);background:rgba(245,158,11,.08);color:var(--amber)}
  .req-pager{display:flex;align-items:center;gap:9px;flex-wrap:wrap;padding:9px 14px;border-top:1px solid var(--line);
             background:var(--panel2);font-size:12px;color:var(--muted)}
  .req-pager select{height:29px;padding:0 7px;border-radius:8px;border:1px solid var(--line);
                    background:var(--panel);color:var(--text2);font-size:12px}
  .req-pager-gap{flex:1}
  .req-nav{width:29px;height:29px;border-radius:8px;border:1px solid var(--line);background:var(--panel);
           color:var(--text2);font-size:15px;line-height:1;transition:.15s}
  .req-nav:hover:not(:disabled){background:var(--hover);color:var(--text)}
  .req-nav:disabled{opacity:.4;cursor:default}
  .req-pagein{width:46px;height:29px;text-align:center;border-radius:8px;border:1px solid var(--line);
              background:var(--panel);color:var(--text2);font-size:12px;font-variant-numeric:tabular-nums}
  .req-pages{font-variant-numeric:tabular-nums}
  .req-note{margin-top:12px;padding:10px 12px;border:1px solid var(--line);border-radius:11px;
            background:var(--panel2);color:var(--muted);font-size:11.5px;line-height:1.7}
  .req-skel{padding:14px}
  .req-skel-head,.req-skel-row{border-radius:8px;
      background:linear-gradient(90deg,var(--surface3) 0%,var(--hover) 45%,var(--surface3) 90%);
      background-size:220% 100%;animation:reqshimmer 1.15s linear infinite}
  .req-skel-head{height:32px;margin-bottom:10px}
  .req-skel-row{height:29px;margin-bottom:6px}
  .req-skel-row:last-child{margin-bottom:0}
  .req-skel-row:nth-child(2n){opacity:.7}
  @keyframes reqshimmer{from{background-position:130% 0}to{background-position:-30% 0}}
  /* 请求详情抽屉 */
  .req-drawer-bg{position:fixed;inset:0;z-index:60;background:rgba(8,12,20,.42);backdrop-filter:blur(2px);
                 animation:reqfade .16s ease-out}
  .req-drawer{position:fixed;top:0;right:0;bottom:0;z-index:61;width:400px;max-width:94vw;display:flex;
              flex-direction:column;background:var(--panel);border-left:1px solid var(--card-border);
              box-shadow:-30px 0 60px -30px rgba(0,0,0,.6);animation:reqslide .18s ease-out;outline:none}
  .req-drawer-head{display:flex;align-items:flex-start;gap:10px;padding:16px 18px 12px;
                   border-bottom:1px solid var(--line)}
  .req-drawer-t{font-size:14px;font-weight:700}
  .req-drawer-sub{margin-top:3px;max-width:300px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;
                  color:var(--muted);font-size:11.5px}
  .req-x{margin-left:auto;width:26px;height:26px;flex:none;border-radius:8px;border:1px solid var(--line);
         background:var(--panel2);color:var(--muted);font-size:12px;line-height:1;transition:.15s}
  .req-x:hover{background:var(--hover);color:var(--text)}
  .req-drawer-body{flex:1;overflow:auto;display:flex;flex-direction:column;gap:16px;padding:14px 18px 18px}
  .req-dsec h3{margin:0 0 7px;color:var(--muted);font-size:11.5px;font-weight:600;letter-spacing:.03em}
  .req-dlist{margin:0;border:1px solid var(--line);border-radius:11px;overflow:hidden;background:var(--panel)}
  .req-drow{display:flex;align-items:center;gap:12px;padding:6px 11px;border-bottom:1px solid var(--line);font-size:12.5px}
  .req-drow:last-child{border-bottom:none}
  .req-drow dt{flex:none;width:82px;color:var(--muted)}
  .req-drow dd{flex:1;margin:0;text-align:right;color:var(--text2);font-variant-numeric:tabular-nums;
               overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .req-drow dd.strong{color:var(--text);font-weight:700}
  .req-drow dd.nil{color:var(--muted3)}
  .req-drow dd.req-id{font-size:11px}
  .req-drawer-foot{display:flex;gap:8px;padding:12px 18px;border-top:1px solid var(--line);background:var(--panel2)}
  .req-drawer-foot .req-btn{flex:1}
  @keyframes reqfade{from{opacity:0}to{opacity:1}}
  @keyframes reqslide{from{transform:translateX(18px);opacity:.5}to{transform:none;opacity:1}}
  html[data-theme="light"] .req-code{background:rgba(5,150,105,.08);border-color:rgba(5,150,105,.24);color:#047857}
  html[data-theme="light"] .req-drawer-bg{background:rgba(15,23,42,.28)}
  @media(max-width:820px){
    .req-sum{display:none}
    .req-bar-right{margin-left:0}
    .req-drawer{width:100%}
    .req-tab{padding:5px 10px;font-size:12.5px}
  }
  .muted{color:var(--muted)}
  .kv{display:grid;grid-template-columns:130px 1fr;gap:6px 14px;font-size:12.5px}
  .kv span:nth-child(odd){color:var(--muted)}
  .kv span:nth-child(even){word-break:break-all}
  .bars{display:flex;align-items:flex-end;gap:5px;height:96px;padding-top:6px}
  .bars .col{flex:1;display:flex;flex-direction:column;align-items:center;gap:5px;min-width:0}
  .bars .col i{width:100%;background:linear-gradient(180deg,#3b82f6,#1d4ed8);border-radius:5px 5px 2px 2px;min-height:2px}
  .bars .col b{font-size:10px;color:var(--muted);font-weight:400;white-space:nowrap}
  .switch-row{display:flex;align-items:center;gap:12px;padding:11px 0;border-bottom:1px solid var(--hover)}
  .switch-row:last-child{border-bottom:none}
  .switch-row .t{font-size:13px}
  .switch-row .d{font-size:11.5px;color:var(--muted);margin-top:1px}
  .switch-row .ctrl{margin-left:auto}
  .toggle{position:relative;width:42px;height:23px;padding:0;flex:none;border-radius:20px;background:#0d1119;border:1px solid var(--line);cursor:pointer;transition:.15s}
  .toggle::after{content:"";position:absolute;top:2px;left:2px;width:17px;height:17px;border-radius:50%;background:#5b6577;transition:.15s}
  .toggle.on{background:rgba(16,185,129,.2);border-color:rgba(16,185,129,.5)}
  .toggle.on::after{left:21px;background:var(--green)}
  .tab-dot{display:inline-block;width:6px;height:6px;margin-left:5px;border-radius:50%;
           background:var(--amber);vertical-align:1px;box-shadow:0 0 0 2px var(--panel)}
  .conn-banner{position:fixed;left:50%;bottom:18px;transform:translateX(-50%);z-index:90;
               display:flex;align-items:center;gap:10px;max-width:92vw;padding:10px 14px;
               border-radius:12px;background:rgba(190,45,45,.95);color:#fff;font-size:12.5px;
               box-shadow:0 14px 34px rgba(0,0,0,.35)}
  .conn-banner.hide{display:none}
  .conn-banner button{border:1px solid rgba(255,255,255,.42);background:rgba(255,255,255,.14);
                      color:#fff;border-radius:8px;padding:4px 10px;font-size:12px;cursor:pointer}
  .conn-banner button:hover{background:rgba(255,255,255,.24)}
  .upd-status{font-size:12px;color:var(--muted);margin-left:8px}
  .upd-status a{color:var(--blue);text-decoration:none}
  .upd-status a:hover{text-decoration:underline}
  .toast{position:fixed;left:50%;bottom:26px;transform:translateX(-50%) translateY(20px);opacity:0;pointer-events:none;
         background:#20222b;border:1px solid rgba(255,255,255,.16);color:var(--text);padding:9px 16px;border-radius:11px;
         box-shadow:0 10px 30px rgba(0,0,0,.5);transition:.2s;z-index:60;max-width:80vw;font-size:13px}
  .toast.show{opacity:1;transform:translateX(-50%) translateY(0)}
  .toast.err{border-color:rgba(244,63,94,.5);color:#ffb4b4}
  .overlay{position:fixed;inset:0;background:rgba(4,6,10,.72);backdrop-filter:blur(2px);z-index:50;
           display:flex;align-items:center;justify-content:center;padding:20px}
  .modal{width:min(680px,94vw);max-height:86vh;overflow:auto;background:var(--panel);border:1px solid var(--line);
         border-radius:18px;padding:20px 22px;box-shadow:0 24px 80px rgba(0,0,0,.6)}
  .modal h3{margin:0 0 12px;font-size:15px}
  .modal .close{float:right;margin-top:-4px}
  /* 重启会话选择器（运行中会话勾选 + 历史会话搜索续接） */
  .modal.rp{width:min(840px,96vw);max-height:88vh}
  .rp-sec{margin-top:15px}
  .rp-h{display:flex;align-items:center;gap:8px;font-size:12px;font-weight:700;color:var(--muted);
        letter-spacing:.02em;margin-bottom:8px}
  .rp-h .n{font-weight:600;color:var(--muted2);font-variant-numeric:tabular-nums}
  .rp-h .grow{flex:1}
  .rp-list{display:flex;flex-direction:column;gap:7px;max-height:236px;overflow:auto}
  .rp-row{display:flex;align-items:center;gap:10px;padding:9px 11px;border:1px solid var(--line);
          border-radius:11px;background:var(--panel2);cursor:pointer;transition:.14s}
  .rp-row:hover{border-color:var(--muted2)}
  .rp-row input{flex:none;accent-color:var(--blueb);width:14px;height:14px}
  .rp-kind{flex:none;font-size:10.5px;font-weight:700;padding:1px 7px;border-radius:20px;
           background:var(--surface3);color:var(--muted);text-transform:lowercase}
  .rp-kind.herdr{color:var(--blue);background:rgba(96,165,250,.12)}
  .rp-kind.tmux{color:var(--amber);background:rgba(245,158,11,.12)}
  .rp-main{min-width:0;flex:1;display:flex;flex-direction:column;gap:2px}
  .rp-main b{font-size:12.5px;font-weight:600;color:var(--text);overflow:hidden;
             text-overflow:ellipsis;white-space:nowrap}
  .rp-main span{font-size:11.5px;color:var(--muted);overflow:hidden;
                text-overflow:ellipsis;white-space:nowrap}
  .rp-pid{flex:none;font-size:10.5px;color:var(--muted2);font-variant-numeric:tabular-nums}
  .rp-search{width:100%;height:32px;padding:0 10px;border-radius:9px;border:1px solid var(--line);
             background:var(--panel2);color:var(--text2);font-size:12px;margin-bottom:8px;outline:none}
  .rp-search:focus{border-color:var(--ring)}
  .rp-convs{display:flex;flex-direction:column;gap:6px;max-height:210px;overflow:auto}
  .rp-crow button{width:100%;text-align:left;padding:8px 11px;border:1px solid var(--line);
                  border-radius:10px;background:var(--panel2);cursor:pointer;transition:.14s}
  .rp-crow button:hover{background:var(--hover);border-color:var(--card-border)}
  .rp-crow .t{display:block;font-size:12.5px;color:var(--text);font-weight:600;
              overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .rp-crow .d{display:block;font-size:11px;color:var(--muted);margin-top:2px}
  .rp-crow .d .mono{font-size:10.5px}
  .rp-empty{padding:14px;border:1px dashed var(--line);border-radius:10px;color:var(--muted);
            font-size:12px;text-align:center}
  .rp-foot{display:flex;gap:9px;justify-content:flex-end;margin-top:16px;padding-top:14px;
           border-top:1px solid var(--line);flex-wrap:wrap}
  .rp-foot .am-btn-ghost,.rp-foot .am-btn-primary{font-size:12.5px}
  .modal.conv{width:min(920px,96vw);max-height:90vh;display:flex;flex-direction:column;padding:18px 22px}
  .conv-head{display:flex;align-items:flex-start;gap:12px;flex-wrap:wrap;padding-bottom:10px;border-bottom:1px solid var(--line)}
  .conv-head .t{font-weight:650;font-size:14.5px}
  .conv-head .d{color:var(--muted);font-size:11.5px;margin-top:2px;font-family:ui-monospace,Menlo,monospace}
  .conv-tools{display:flex;gap:8px;flex-wrap:wrap;margin-left:auto}
  .conv-search{display:flex;gap:8px;align-items:center;margin:10px 0 2px}
  .conv-search input{flex:1;background:var(--input);border:1px solid var(--line);border-radius:9px;
                     padding:8px 11px;color:var(--text);font-size:12px}
  .conv-body{overflow:auto;padding:10px 2px 4px;flex:1;min-height:120px}
  .conv-msg{border:1px solid var(--line);border-radius:11px;padding:9px 12px;margin-bottom:9px;
            background:rgba(255,255,255,.03)}
  .conv-msg.user{border-color:rgba(99,102,241,.45);background:rgba(99,102,241,.08)}
  .conv-msg.assistant{border-color:rgba(16,185,129,.32)}
  .conv-msg.tool{opacity:.92}
  .conv-msg.error{border-color:rgba(244,63,94,.45);background:rgba(244,63,94,.07)}
  .conv-msg .mh{display:flex;gap:8px;align-items:center;color:var(--muted);font-size:11px;margin-bottom:4px}
  .conv-msg .mh b{color:var(--text);font-size:11.5px}
  .conv-msg .mt{white-space:pre-wrap;word-break:break-word;font-size:12.5px;line-height:1.5;
                font-family:ui-monospace,Menlo,monospace;max-height:280px;overflow:auto}
  .conv-msg .mc{color:var(--muted);font-size:11px;margin-top:4px;font-family:ui-monospace,Menlo,monospace;
                word-break:break-all;opacity:.85}
  .modal .code{background:#0d1119;border:1px solid var(--line);border-radius:9px;padding:9px 12px;
        font-family:ui-monospace,Menlo,monospace;font-size:11.5px;word-break:break-all;color:#a9b6cc}
  /* ---- 用量统计：token 账本 ---- */
  .tokbars{display:flex;align-items:flex-end;gap:6px;height:124px;padding-top:6px}
  .tokbars .col{flex:1;display:flex;flex-direction:column;align-items:center;gap:5px;
                min-width:0;height:100%;justify-content:flex-end}
  .tokbars .stack{width:100%;display:flex;flex-direction:column-reverse;align-items:stretch;
                  gap:1px;border-radius:5px 5px 2px 2px;overflow:hidden}
  .tokbars .stack i{display:block;width:100%}
  .bars .col b.cv{color:#22d3ee;font-size:9.5px;font-family:ui-monospace,Menlo,monospace}
  .seg-in{background:#3b82f6}.seg-cache{background:#22d3ee}.seg-out{background:#a855f7}
  .legend-row{display:flex;gap:14px;align-items:center;font-size:11.5px;color:var(--muted);margin-top:10px}
  .legend-row .lg{display:flex;align-items:center;gap:5px}
  .legend-row .lg i{width:9px;height:9px;border-radius:2px;display:inline-block}
  .heat{display:grid;grid-template-columns:repeat(24,1fr);gap:3px;margin-top:6px}
  .heat .hcell{height:46px;border-radius:3px;background:var(--blue)}
  .heat-x{display:flex;justify-content:space-between;font-size:10px;color:var(--muted);margin-top:5px}
  /* ---- tokdash 额度条：已用占比 ---- */
  .ubar{margin:6px 0}
  .uhead{display:flex;align-items:center;gap:8px;font-size:10.5px;
         font-family:ui-monospace,Menlo,monospace;margin-bottom:3px}
  .uname{color:#c4cad3;min-width:98px}
  .uval{font-weight:700}
  .urem{color:var(--muted)}
  .ureset{margin-left:auto;color:#60a5fa}
  .uburn{color:#f59e0b;font-size:11px;margin-left:6px;white-space:nowrap}
  .utrack{height:7px;border-radius:999px;background:var(--track);overflow:hidden}
  .utrack i{display:block;height:100%;border-radius:999px;transition:width .6s}
  .qacct{padding:10px 0;border-bottom:1px solid var(--hover)}
  .qacct:last-child{border-bottom:none}
  .qacct-h{display:flex;align-items:center;gap:8px;margin-bottom:2px}
  .qacct-h .em{font-weight:650;font-size:12.5px}
  .cardhead{display:flex;align-items:center}
  .spark{display:block}
  .notice{font-size:11.5px;color:var(--muted);border-left:2px solid rgba(255,255,255,.14);padding-left:10px;margin-top:10px;line-height:1.6}
  .empty{color:var(--muted);font-size:12.5px;padding:16px 0;text-align:center}
  a{color:var(--blue)}
  /* ---- AM 风格仪表盘 ---- */
  .am-dash-head{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin:6px 0 16px}
  .am-hello{margin:0;font-size:23px;font-weight:800;letter-spacing:-.01em}
  .am-hello .wave{font-weight:400}
  .am-head-actions{display:flex;gap:8px;align-items:center}
  .am-btn-ghost{padding:8px 14px;border-radius:11px;border:1px solid var(--line);background:var(--panel);
                color:var(--text);font-size:13px;cursor:pointer}
  .am-btn-ghost:hover{border-color:var(--muted2)}
  .am-btn-primary{padding:8px 16px;border-radius:11px;border:0;background:var(--blue);color:#fff;
                  font-size:13px;font-weight:600;cursor:pointer;box-shadow:0 2px 10px -4px var(--blue)}
  .am-btn-primary:hover{background:var(--blueb)}
  .am-btn-primary[disabled]{opacity:.55;cursor:not-allowed}
  .am-stat-row{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}
  .am-stat-row.cols-5{grid-template-columns:repeat(5,minmax(0,1fr))}
  @media (max-width:1100px){.am-stat-row.cols-5{grid-template-columns:repeat(2,minmax(0,1fr))}}
  @media (max-width:900px){.am-stat-row{grid-template-columns:repeat(2,minmax(0,1fr))}}
  .am-stat{background:var(--panel);border:1px solid var(--card-border);border-radius:16px;padding:16px 18px 14px;
           box-shadow:var(--shadow);display:flex;flex-direction:column;gap:2px}
  .am-stat-top{margin-bottom:8px}
  .am-stat-ico{display:inline-flex;align-items:center;justify-content:center;width:30px;height:30px;border-radius:9px}
  .am-stat-ico svg{width:16px;height:16px}
  .am-stat-ico.blue{background:rgba(59,130,246,.14);color:#3b82f6}
  .am-stat-ico.green{background:rgba(16,185,129,.14);color:#10b981}
  .am-stat-ico.cyan{background:rgba(6,182,212,.14);color:#06b6d4}
  .am-stat-ico.amber{background:rgba(245,158,11,.16);color:#f59e0b}
  .am-stat-val{font-size:30px;font-weight:800;line-height:1.15;letter-spacing:-.02em;
               font-variant-numeric:tabular-nums;color:var(--text)}
  .am-stat-label{font-size:13px;color:var(--muted);margin-top:2px}
  .am-stat-sub{font-size:11.5px;color:var(--muted3);margin-top:6px}
  .am-stat-sub.ok{color:var(--green)}
  .am-stat-sub.warn{color:var(--amber)}
  .am-2col{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:12px}
  @media (max-width:900px){.am-2col{grid-template-columns:1fr}}
  .am-panel{background:var(--panel);border:1px solid var(--card-border);border-radius:16px;padding:16px 18px 16px;
            box-shadow:var(--shadow);display:flex;flex-direction:column;gap:12px}
  .am-panel-h{display:flex;align-items:center;gap:7px;font-size:14px;font-weight:700;color:var(--text)}
  .am-panel-h svg{width:15px;height:15px;color:var(--green)}
  .am-2col .am-panel:last-child .am-panel-h svg{color:var(--blue)}
  .am-cur-mail{display:flex;align-items:center;gap:8px;font-size:13px;color:var(--text2);
               background:var(--surface2);border:1px solid var(--line);border-radius:10px;padding:9px 11px}
  .am-cur-mail svg{width:14px;height:14px;color:var(--muted)}
  .am-bar{display:flex;flex-direction:column;gap:6px}
  .am-bar-ln{display:flex;justify-content:space-between;align-items:baseline;font-size:12.5px;color:var(--text2)}
  .am-bar-ln .nm{font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .am-bar-ln .pcs{display:flex;gap:14px;align-items:baseline;font-size:11.5px;color:var(--muted2);
                  font-family:ui-monospace,Menlo,monospace}
  .am-bar-ln .pv{font-size:12.5px;font-weight:700}
  .am-bar-tr{height:7px;border-radius:99px;background:var(--track);overflow:hidden}
  .am-bar-tr i{display:block;height:100%;border-radius:99px}
  .am-btn-line{width:100%;padding:9px;border-radius:11px;border:1px solid var(--line);background:var(--panel);
               color:var(--text2);font-size:13px;cursor:pointer;margin-top:4px}
  .am-btn-line:hover{border-color:var(--muted2);color:var(--text)}
  .am-best{display:flex;align-items:center;gap:10px;padding:11px 13px;border-radius:12px;font-size:13px}
  .am-best .lbl{font-size:12px;font-weight:600;flex:none}
  .am-best .mail{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:600}
  .am-best .chip{flex:none;padding:3px 9px;border-radius:999px;font-size:11.5px;font-weight:700;background:#10b981;color:#fff}
  .am-best.green{background:rgba(16,185,129,.10);border:1px solid rgba(16,185,129,.22);color:#059669}
  .am-best.blue{background:rgba(59,130,246,.10);border:1px solid rgba(59,130,246,.22);color:#2563eb}
  .am-best.blue .chip{background:#3b82f6}
  .am-cta-row{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:14px}
  @media (max-width:900px){.am-cta-row{grid-template-columns:1fr}}
  .am-cta{display:flex;align-items:center;justify-content:space-between;padding:13px 18px;border-radius:14px;
          font-size:13.5px;font-weight:600;text-decoration:none;border:1px solid transparent;transition:.15s}
  .am-cta svg{width:16px;height:16px;opacity:.8}
  .am-cta.indigo{background:rgba(99,102,241,.10);border-color:rgba(99,102,241,.20);color:#6366f1}
  .am-cta.indigo:hover{background:rgba(99,102,241,.16)}
  .am-cta.purple{background:rgba(168,85,247,.10);border-color:rgba(168,85,247,.20);color:#a855f7}
  .am-cta.purple:hover{background:rgba(168,85,247,.16)}
  .seg{display:inline-flex;background:var(--surface2);border:1px solid var(--line);border-radius:11px;padding:3px;gap:2px}
  .seg-btn{border:0;background:transparent;color:var(--muted);font-size:12.5px;padding:6px 12px;border-radius:8px;cursor:pointer}
  .seg-btn:hover{color:var(--text)}
  .seg-btn.on{background:var(--blue);color:#fff;font-weight:600}
  .set-row{display:flex;align-items:center;justify-content:space-between;gap:16px;
           background:var(--surface2);border:1px solid var(--line);border-radius:11px;padding:12px 14px;margin-top:8px}
  .set-txt{min-width:0}
  .set-txt .t{font-size:13.5px;font-weight:600;color:var(--text)}
  .set-txt .d{font-size:11.5px;color:var(--muted3);margin-top:3px;line-height:1.45}
  .set-txt .dep{display:block;margin-top:4px;font-size:11px;color:var(--amber)}
  .set-ctrl{flex:none;display:flex;align-items:center;gap:8px;font-size:12.5px;color:var(--text2)}
  .set-ctrl input,.set-ctrl select{max-width:150px;padding:5px 8px;border-radius:8px;border:1px solid var(--line);background:var(--panel2);color:var(--text);font:inherit;font-size:12px}
  .am-btn-ghost.warn{border-color:rgba(245,158,11,.35);color:var(--amber)}
  .am-btn-ghost.danger{border-color:rgba(244,63,94,.35);color:var(--red)}
  .am-page-title{margin:0;font-size:21px;font-weight:800;letter-spacing:-.01em}
  .am-page-sub{font-size:12.5px;color:var(--muted);margin-top:3px}
  tr.row-failed td{background:rgba(244,63,94,.06)}
  .dash-extra{display:grid;grid-template-columns:1.15fr 1.15fr 1fr;gap:12px;margin-top:12px}
  @media (max-width:1000px){.dash-extra{grid-template-columns:1fr}}
  .sub-inline{font-size:11px;font-weight:400;color:var(--muted3);margin-left:2px}
  .dash-usage-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px 14px}
  .dash-usage-grid>div{display:flex;flex-direction:column;gap:1px}
  .dash-usage-grid b{font-size:19px;font-weight:800;letter-spacing:-.01em;font-variant-numeric:tabular-nums}
  .dash-usage-grid span{font-size:11px;color:var(--muted3)}
  .dash-extra .bars{height:82px}
  /* ---- 浅色主题组件修正 ---- */
  html[data-theme="light"] .tag.bad{color:#be123c;border-color:rgba(225,29,72,.28);background:rgba(225,29,72,.07)}
  html[data-theme="light"] .tag.ok{color:#047857;border-color:rgba(5,150,105,.28);background:rgba(5,150,105,.07)}
  html[data-theme="light"] .tag.info{color:#0e7490;border-color:rgba(8,145,178,.28);background:rgba(8,145,178,.07)}
  html[data-theme="light"] .tag.warn{color:#b45309;border-color:rgba(217,119,6,.28);background:rgba(217,119,6,.07)}
  html[data-theme="light"] .tag.live{color:#047857;border-color:rgba(5,150,105,.32);background:rgba(5,150,105,.10)}
  html[data-theme="light"] .curpill{color:#1d4ed8;border-color:rgba(37,99,235,.30);background:rgba(37,99,235,.07)}
  html[data-theme="light"] .tabs2 button.on{background:#e6efff;color:#1d4ed8}
  html[data-theme="light"] tr.live-row td{background:rgba(5,150,105,.045)}
  html[data-theme="light"] .linelig{color:#be123c;background:rgba(225,29,72,.05);border-color:rgba(225,29,72,.20)}
  html[data-theme="light"] .acct .inelig{color:#be123c;background:rgba(225,29,72,.045);border-color:rgba(225,29,72,.20)}
  html[data-theme="light"] .i-rose{background:rgba(225,29,72,.09);color:#be123c}
  html[data-theme="light"] button.danger{color:#be123c;border-color:rgba(225,29,72,.28);background:rgba(225,29,72,.05)}
  html[data-theme="light"] .icobtn.danger:hover{background:rgba(225,29,72,.10);color:#be123c}
  /* —— AM 对齐：生态健康 / 族卡 / 窗口矩阵 —— */
  .eco-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:9px}
  .eco-cell{background:var(--surface2);border:1px solid var(--card-border);border-radius:11px;padding:9px 11px}
  .eco-cell b{display:block;font-size:20px;font-weight:700;letter-spacing:-.02em;line-height:1.25}
  .eco-cell .l{display:block;font-size:11.5px;color:var(--muted);margin-top:3px}
  .eco-cell .s{display:block;font-size:10.5px;color:var(--muted3);margin-top:2px;line-height:1.35}
  .eco-cell .ok{color:var(--green)}.eco-cell .warn{color:var(--amber)}.eco-cell .bad{color:var(--red)}
  .famcard .fhead{display:flex;align-items:center;gap:9px;margin-bottom:10px}
  .famcard .fhead .nm{font-weight:600;font-size:13.5px}
  .famcard .fhead .badge{margin-left:auto;font-size:11px;font-weight:600;padding:3px 10px;border-radius:99px;border:1px solid}
  .famcard .badge.sufficient{background:rgba(16,185,129,.14);border-color:rgba(16,185,129,.35);color:#6ee7b7}
  .famcard .badge.tight{background:rgba(245,158,11,.14);border-color:rgba(245,158,11,.35);color:#fcd34d}
  .famcard .badge.empty{background:rgba(244,63,94,.14);border-color:rgba(244,63,94,.35);color:#fda4af}
  .famcard .fmetrics{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin:6px 0 8px}
  .famcard .fmetric{background:var(--surface2);border-radius:10px;padding:8px 10px}
  .famcard .fmetric b{display:block;font-size:18px;font-weight:700;letter-spacing:-.02em}
  .famcard .fmetric span{font-size:11px;color:var(--muted)}
  .famcard .fmodels{font-size:11.5px;color:var(--muted);line-height:1.5;word-break:break-word}
  .famcard .fnote{font-size:11.5px;margin-top:6px}
  .mrow{display:flex;align-items:center;gap:9px;padding:6px 0;font-size:12px}
  .mrow .mnm{width:150px;flex:none;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:var(--text2)}
  .mrow .mtr{flex:1;height:6px;border-radius:99px;background:var(--track);overflow:hidden}
  .mrow .mtr i{display:block;height:100%;border-radius:99px;background:linear-gradient(90deg,#3b82f6,#06b6d4)}
  .mrow b{width:54px;text-align:right;font-family:ui-monospace,Menlo,monospace;font-size:11.5px}
  .mrow .mcost{width:64px;text-align:right;color:var(--cyan);font-family:ui-monospace,Menlo,monospace;font-size:11px}
  .heat13{display:grid;grid-template-columns:repeat(var(--weeks,13),minmax(0,1fr));
          grid-template-rows:repeat(7,minmax(0,1fr));gap:clamp(1px,.35vw,4px);
          width:100%;max-width:1040px;aspect-ratio:var(--weeks,13)/7;margin:8px auto 6px}
  .heat13 .hcell13{border-radius:4px;width:100%;height:100%;min-width:0}
  .hcell13{display:inline-block;width:13px;height:13px;border-radius:3px}
  .hcell13.lv0{background:var(--track)}
  .hcell13.lv1{background:rgba(16,185,129,.22)}
  .hcell13.lv2{background:rgba(16,185,129,.45)}
  .hcell13.lv3{background:rgba(16,185,129,.68)}
  .hcell13.lv4{background:rgba(16,185,129,.95)}
  .legend-row .hcell13{margin:0 1px}
  .frow{display:flex;align-items:center;gap:9px;padding:5px 0}
  .frow .fw{width:46px;flex:none;font-size:11px;color:var(--muted)}
  .frow .ftr{flex:1;height:5px;border-radius:99px;background:var(--track);overflow:hidden}
  .frow .ftr i{display:block;height:100%;border-radius:99px}
  .frow .fp{width:44px;flex:none;text-align:right;font-size:11.5px;font-weight:700;font-family:ui-monospace,Menlo,monospace}
  .frow .fr{width:86px;flex:none;text-align:right;font-size:10px;color:var(--muted3);
            font-family:ui-monospace,Menlo,monospace;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .mwfam{display:flex;align-items:center;gap:9px;padding:3px 0;font-size:11.5px;flex-wrap:wrap}
  .mwfam .nm{width:62px;flex:none;color:var(--text2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .mw{display:inline-flex;align-items:baseline;gap:3px;font-family:ui-monospace,Menlo,monospace;font-size:10.5px;color:var(--muted3)}
  .mw b{font-size:11.5px}
  .mw b.emerald{color:#34d399}.mw b.amber{color:#fbbf24}.mw b.rose{color:#fb7185}.mw b.gray{color:var(--text3)}
  .mw i{font-style:normal;font-size:10px;color:var(--muted3)}
  .pbadge{font-size:9.5px;font-weight:700;padding:1px 7px;border-radius:6px;background:rgba(59,130,246,.16);
          color:#bfdbfe;border:1px solid rgba(59,130,246,.35);letter-spacing:.05em;white-space:nowrap}
  .achips{display:flex;gap:4px;flex-wrap:wrap;margin-top:5px}
  .achip{font-size:10px;padding:1px 7px;border-radius:99px;background:var(--surface3);
         border:1px solid var(--card-border);color:var(--muted2);white-space:nowrap;line-height:1.7}
</style></head>
<body>
<header><div class="head-in">
  <div class="brand"><span class="dot"></span>Antigravity 账号切换
    <span class="badge" id="ver">agy <span id="agyver">__AGY_VERSION__</span> · v__APP_BUILD__</span></div>
  <nav class="tabs" id="tabs">
    <a href="#/dashboard" data-page="dashboard">仪表盘</a>
    <a href="#/accounts" data-page="accounts">账号</a>
    <a href="#/requests" data-page="requests">请求日志</a>
    <a href="#/usage" data-page="usage">用量统计</a>
    <a href="#/settings" data-page="settings">设置</a>
  </nav>
  <div class="head-actions">
    <button class="ghost" id="themeBtn" onclick="toggleTheme()" title="切换明暗主题">浅色</button>
    <button class="ghost hidden" id="restartBtn" onclick="openRestartPicker(this)">重启 agy 会话</button>
  </div>
</div></header>
<div class="wrap"><main>
  <section class="page active" id="page-dashboard"></section>
  <section class="page" id="page-accounts"></section>
  <section class="page" id="page-requests"></section>
  <section class="page" id="page-usage"></section>
  <section class="page" id="page-settings"></section>
</main></div>
<div class="toast" id="toast"></div>
<div class="conn-banner hide" id="connBanner">
  <span class="mono" id="connBannerText"></span>
  <button onclick="retryConn()">重试 / Retry</button>
</div>
<div id="modal-root"></div>
<script>
const APP_VERSION = "__APP_BUILD__";
/* ============================== 基础工具 ============================== */
const $ = s => document.querySelector(s);
const $$ = s => Array.from(document.querySelectorAll(s));
const esc = s => String(s === null || s === undefined ? '' : s).replace(/[&<>"']/g,
  c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const pct = x => (x === null || x === undefined) ? '—' : Math.round(x * 100) + '%';
const pct1 = x => (x === null || x === undefined) ? '—' : (Math.round(x * 1000) / 10) + '%';
const cls = x => (x === null || x === undefined) ? '' : (x >= 0.5 ? '' : x >= 0.2 ? 'mid' : 'low');

let UI_LANG = 'zh';
try { UI_LANG = localStorage.getItem('agy_language') || 'zh'; } catch (e) {}
const EN_TEXT = {
  'Antigravity 账号切换': 'Antigravity Account Switcher',
  '仪表盘': 'Dashboard', '账号': 'Accounts', '请求日志': 'Request Logs',
  '用量统计': 'Usage', '设置': 'Settings', '浅色': 'Light', '深色': 'Dark',
  '切换明暗主题': 'Toggle light/dark theme', '重启 agy 会话': 'Restart agy sessions',
  '你好，': 'Hello, ', '用户': 'User', '添加账号': 'Add account', '刷新配额': 'Refresh quotas',
  '个账号': ' accounts', '未知': 'Unknown', '综合加权': 'Weighted', '5H 滚动': '5H rolling',
  '7 天周配额': '7-day weekly quota', '周配额': 'Weekly quota',
  '暂无模型额度数据': 'No model quota data', '无冷却 / 无熔断': 'No cooldown / no circuit breaker',
  '刷新所有': 'Refresh all', '导出': 'Export', '检测资格': 'Check eligibility',
  '智能选号': 'Smart pick', '账号生态健康': 'Account ecosystem health',
  '账号总数': 'Total accounts', '正常': 'Healthy', '额度紧张 (<20%)': 'Low quota (<20%)',
  '停用/未知': 'Disabled/unknown', '无权限': 'No access', '可用账号': 'Available accounts',
  '健康可用率': 'Healthy availability', '资产率': 'Asset rate',
  '可用账号综合加权': 'Weighted available quota', '风控': 'Risk control',
  '需处理风控 / 重新登录': 'Risk review / re-login required',
  '冷却 · 熔断': 'Cooldown · Circuit breaker', '5H 冷却 / 周额度耗尽': '5H cooldown / weekly quota exhausted',
  '当前账号': 'Current account', '未检测到 agy 登录凭据': 'No agy credentials detected',
  '最佳账号推荐': 'Best account recommendations', '用于 Gemini': 'For Gemini',
  '用于 Claude': 'For Claude', '一键切换最佳': 'Switch to best', '已跳过': 'Skipped',
  '查看所有账号': 'View all accounts', '导出账号数据': 'Export account data',
  '对话续接': 'Conversation resume', '切号不丢历史': 'Switch without losing history',
  'agy 本地会话库': 'Local agy conversation store', '阅读': 'Read',
  '开新会话': 'New session', '复制命令': 'Copy command', '查看全部对话': 'View all conversations',
  '切换账号后运行': 'After switching, run',
  '即可在新账号下继续同一段对话；历史不随账号变化。': 'to continue the same conversation under the new account. History is account-independent.',
  '搜索邮箱': 'Search email', '列表': 'List', '卡片': 'Grid', '全部': 'All',
  '导出账号凭据 JSON（可用于备份/迁移）': 'Export account credentials JSON (for backup/migration)',
  '重新拉取 loadCodeAssist，判定哪些账号 agy 可用（不刷额度、不做推理）': 'Re-check loadCodeAssist to determine agy eligibility (no quota refresh or inference)',
  '按当前额度挑余量最高的可用账号并切换': 'Switch to the available account with the most quota',
  '无': 'None', '账号详情': 'Account details', '刷新此账号额度': 'Refresh quota',
  '停用此账号（不再参与推荐）': 'Disable account (exclude from recommendations)',
  '切换': 'Switch', '切换到此账号': 'Switch to this account', '复制切号命令': 'Copy switch command',
  '上移': 'Move up', '下移': 'Move down', '删除账号': 'Delete account',
  '显示第 ': 'Showing ', ' 到 ': ' to ', ' 条，共 ': ' records, total ', ' 条': ' records', '共 ': 'Total ',
  '可用': 'Available', '低配额': 'Low quota', '异常': 'Issues', '模型': 'Models', '池': 'Pools',
  '全部分组': 'All groups', '全部标签': 'All tags', '导出所选': 'Export selected',
  '删除所选': 'Delete selected', '取消': 'Cancel', '刷新所选': 'Refresh selected',
  '显示第': 'Showing ', '条': ' records', '已筛选': 'filtered',
  '没有符合条件的账号': 'No accounts match the filters', '清除筛选': 'Clear filters',
  '暂无账号，先添加账号': 'No accounts yet. Add one first.', '账号详情': 'Account details',
  '刷新此账号额度': 'Refresh quota', '停用此账号': 'Disable account', '启用此账号': 'Enable account',
  '切换到此账号': 'Switch to this account', '复制切号命令': 'Copy switch command',
  '删除账号': 'Delete account', '当前使用中': 'In use', '上移': 'Move up', '下移': 'Move down',
  '额度刷新中': 'Refreshing quota…', '本周剩余额度 ≈': 'Remaining weekly quota ≈',
  '按订阅价折算，非官方计价': 'Estimated from subscription price; not official billing',
  '价格表': 'Price table', '备注与停用': 'Notes and disable', '自定义备注（如：工作号/备用）': 'Custom note (e.g. Work / Backup)',
  '需重新登录': 'Re-login required', '关闭': 'Close', '套餐': 'Plan', 'agy 资格': 'agy eligibility',
  '未检测（刷新额度后更新）': 'Not checked (refresh quota to update)', '凭据到期': 'Credential expiry',
  '后过期': ' remaining', '显示完整': 'Show full', '复制': 'Copy', '已保存': 'Saved',
  '最近调用': 'Last call', '额度拉取失败：': 'Quota fetch failed:',
  'refresh_token 已失效（Bad Request），需要重新登录': 'refresh_token is invalid (Bad Request); re-login required',
  '还没有额度数据，点「刷新额度」拉取': 'No quota data yet. Click Refresh quota to fetch.',
  '停用的账号不再参与「最佳账号推荐」；切换仍可用（手动指定）。':
    'Disabled accounts are excluded from recommendations; manual switching is still available.',
  '保存备注': 'Save note', '停用账号': 'Disable account', '取消停用': 'Enable account',
  '分组（如：工作 / 备用）': 'Group (e.g. Work / Backup)', '标签，逗号分隔': 'Tags, comma-separated',
  '保存分组/标签': 'Save group/tags', '切换并续接': 'Switch and resume',
  '切换并原地续接': 'Switch and resume in place', '仅切换': 'Switch only',
  '开新会话(本账号)': 'New session (this account)', '复制「切换并续接」命令': 'Copy switch and resume command',
  '重新授权登录': 'Re-authorize', '时间线': 'Timeline', '创建时间': 'Created',
  '授权时间': 'Authorized', '上次切换': 'Last switch', '上次刷新额度': 'Last quota refresh',
  '上次切换记录': 'Last switch record', '同步文件数': 'Synced files', '结束旧进程': 'Old processes stopped',
  '重启会话': 'Restarted sessions', '凭据核对': 'Credential verification', '一致': 'Consistent',
  '未核对': 'Not verified', '配额详情': 'Quota details', '默认': 'Default',
  '保存优先级': 'Save priority', '数字越小越优先：余量相差不到 10 个百分点时按优先级决胜。族级留空则跟随默认。':
    'Lower numbers have higher priority. Within a 10-point quota band, priority decides. Leave family priority blank to inherit the default.',
  '模型级额度': 'Model quotas', '有权限': 'available', '输入': 'Input', '缓存读': 'Cached read',
  '输出': 'Output', '思考': 'Reasoning', '命中': 'Hit', '估算': 'Est.', '项目': 'Project',
  '占比': 'Share', '模型性能': 'Model performance', '最近最多 200 条样本 · 估算': 'Last 200 samples · estimated',
  '样本': 'Samples', 'p50 耗时': 'p50 duration', '暂无性能样本': 'No performance samples',
  '请求级明细与失败排查在': 'Request-level details and failure troubleshooting are in',
  '每个账号的额度在': 'Account quotas are in', '今日 Token': 'Today Tokens',
  '缓存命中率': 'Cache hit rate', '估算成本': 'Est. cost', '缓存节省': 'Cache savings',
  '按 API 单价': 'At API prices', '今日 $': 'Today $', '生成': 'Runs', '峰值': 'Peak',
  '今日': 'Today', '24 小时': '24 hours', '概览': 'Overview', '明细': 'Details',
  '按天': 'By day', '按公开 API 价估算': 'Estimated at public API prices',
  '来自 agy 会话库 gen_metadata · 成本按公开 API 单价估算，订阅账号实际不按 token 计费':
    'From agy conversation-store gen_metadata · Cost is estimated at public API prices; subscription accounts are not billed per token',
  'token 用量来自 agy 会话库 conversations/*.db 的 gen_metadata（protobuf 逆向解析）；成本按公开 API 单价估算，订阅账号实际不按 token 计费。':
    'Token usage comes from gen_metadata in agy conversation-store conversations/*.db files (protobuf reverse parsing); costs are estimated at public API prices, while subscription accounts are not billed per token.',
  '成本 · ': 'Cost · ', ' 次 · $': ' · $', '缓存读按更低价计 · 命中 ': 'Cached reads use the lower rate · Hit ',
  ' 天合计 $': ' days total $', '0 时': '00:00', '6 时': '06:00', '12 时': '12:00',
  '18 时': '18:00', '23 时': '23:00', '暂无模型数据': 'No model data',
  '合计': 'Total', '按小时': 'By hour', '按日': 'By day', '按月': 'By month',
  '24 小时分布': '24-hour distribution', '全部模型': 'All models', '少': 'Less', '多': 'More',
  '首次统计约 1 秒，之后走磁盘缓存': 'First scan ~1s, then disk cache', '近': 'Last ',
  '天': ' days', '个小时': ' hours', '活跃点阵': 'Activity matrix',
  '13 周活跃点阵': '13-week activity matrix', '活跃': 'active',
  '模型生态占比': 'Model mix', 'Top 5 · 按 token': 'Top 5 · by token',
  '分模型 Token 吞吐': 'Per-model token throughput', '当前区间过长': 'Current range is too long',
  '切到近 7 / 30 天查看': 'Switch to 7/30 days', '加载中…': 'Loading…',
  '加载失败': 'Load failed', '重试': 'Retry', '没有请求日志': 'No request records',
  '正在加载请求日志…': 'Loading request log…', '正在加载用量统计…': 'Loading usage…',
  '来自 agy 运行日志 · 账号按日志里的登录身份归属 · 日志 ':
    'From agy runtime logs · Accounts attributed by login identity · Logs ',
  '今日调用': "Today's calls", '最近一次': 'Last', '失败调用': 'Failed calls',
  '会话': 'sessions', '天调用': ' days calls', '失败': 'Failed',
  '时间': 'Time', '类型': 'Type', '状态': 'Status',
  '无失败': 'No failures', '成功率': 'Success rate', '生成失败': 'Failed generations',
  '全部账号': 'All accounts', '全部调用': 'All calls', '模型生成': 'Model generation',
  '鉴权/模型列表等': 'Auth/model list etc', '仅看失败': 'Failures only', '今天': 'Today',
  '每页': ' per page', '刷新': 'Refresh', '本页': 'Page', '日志': 'logs', '份': ' files',
  '首页': 'First', '上一页': 'Previous', '下一页': 'Next', '末页': 'Last', '跳转': 'Jump',
  '第 ': 'Page ', ' 页 · 共 ': ' of ', ' 条': ' records', '页': 'Page',
  '数据来源：': 'Data source: ', '数据来源': 'Data source',
  '账号按该日志里的登录身份归属': 'Accounts are attributed by the login identity in each log',
  '修改即时保存 · 只有「关于」与版本信息是只读的': 'Changes save instantly. Only About and version information are read-only.',
  '通用': 'General', '高级': 'Advanced', '关于': 'About', '运行环境': 'Runtime environment',
  '只读': 'Read-only', 'agy 版本': 'agy version', 'agy-switch 版本': 'agy-switch version',
  '界面与 CLI 默认语言': 'Interface and CLI default language',
  'Antigravity CLI 主程序版本': 'Antigravity CLI version',
  '本工具（精简版）版本': 'Lite version', '凭据存储': 'Credential storage',
  '文件': 'File', 'WSL 检测': 'WSL detected',
  'agy 的登录凭据所在位置': 'Where agy stores its login credentials', '当前登录': 'Current login',
  'agy 正在使用的账号': 'Account currently used by agy', '未登录': 'Not logged in',
  '当前凭据的令牌指纹': 'Fingerprint of the current credential', '运行中会话': 'Running sessions',
  '进程内缓存旧凭据，切换后需重启': 'Credentials are cached in-process; restart after switching',
  '调用日志': 'Call logs', '解析自 agy 运行日志': 'Parsed from agy runtime logs', '最近': 'Last',
  '维护操作': 'Maintenance', '刷新全部额度': 'Refresh all quotas',
  '重新向 Google 拉取 5h / 周配额': 'Fetch 5h/weekly quotas from Google again', '立即刷新': 'Refresh now',
  '系统通知': 'System notifications',
  '切号完成 / 配额不足 / 切换被旧会话撤销时弹 Windows 通知': 'Windows notifications for switches, low quota, and reverted switches',
  '原地重启：herdr/tmux 在同一个 pane 里续接；裸终端才开新窗口': 'Restart in place for herdr/tmux; bare terminals open a new window',
  '清空额度快照': 'Clear quota snapshots', '删除本地 quota_history.jsonl（用量趋势重置）': 'Delete local quota_history.jsonl (resets usage trends)',
  '清空': 'Clear', '重新扫描日志': 'Rescan logs', '重新扫描': 'Rescan', '重启': 'Restart',
  '清空解析缓存，重新统计请求日志': 'Clear parser cache and recount request logs',
  '账号设置': 'Account settings', '修改立即生效，无需保存': 'Changes apply immediately',
  '同步写入系统钥匙串': 'Sync to system keyring',
  '与 Antigravity-Manager 行为一致；WSL 下 agy 读文件，写钥匙串无副作用': 'Matches Antigravity-Manager; agy reads files under WSL, so keyring writes have no effect',
  '同时写 IDE / 语言服务兼容凭据': 'Write IDE/language-service compatible credentials',
  '切换后自动结束旧 agy 会话': 'End old agy sessions after switching',
  '让新账号立刻生效（会中断正在跑的会话）': 'Make the new account effective immediately (interrupts running sessions)',
  '额度耗尽自动切号': 'Auto-switch on quota exhaustion',
  '盯 agy 日志：429 时自动切到余量最多的号（只重启 tmux/herdr 会话）': 'Watch agy logs: on 429, switch to the account with most quota (restarts tmux/herdr only)',
  '额度阈值触发': 'Quota threshold trigger',
  '日志没等到 429 时，5H 额度低于阈值也自动切（与日志触发共用策略）': 'Also switch when 5H quota falls below the threshold before a 429 appears',
  '触发阈值': 'Trigger threshold', '5H 剩余低于此比例时触发；0% 表示完全耗尽': 'Trigger below this 5H remaining ratio; 0% means fully exhausted',
  '选号策略': 'Selection strategy', '最佳余量 / 账号优先级 / 按优先级轮换候选': 'Best quota / account priority / round-robin by priority',
  '最佳余量': 'Best quota', '优先级优先': 'Priority first', '优先级轮换': 'Priority round-robin',
  '冷却时间': 'Cooldown', '两次自动切换的最小间隔（秒）': 'Minimum seconds between auto-switches',
  '连续切换上限': 'Consecutive switch limit', '仍无额度时停止自动切号（次）': 'Stop after this many switches without quota',
  '仍无额度时停止自动切换（次）': 'Stop after this many switches without quota',
  '周额度保留': 'Weekly quota reserve', '候选账号周额度低于此比例时不切（%）': 'Skip candidates below this weekly quota ratio',
  '仅空闲时切换': 'Switch only when idle', 'agy 近期仍有日志输出时等待，避免中断当前回合': 'Wait for recent agy output to finish to avoid interrupting the current turn',
  '空闲判定窗口': 'Idle detection window', '最近多少秒没有 agy 日志输出才算空闲（秒）': 'Seconds without agy log output before considered idle',
  '账号库': 'Account library', '账号数量': 'Account count', '已收进本地账号库的账号': 'Accounts stored in the local library',
  '当前活跃账号': 'Active account', '切换/登录时记录的活跃账号': 'Active account recorded on switch/login',
  '导出账号库': 'Export account library', '导出 JSON（含凭据，注意保管）': 'Export JSON (contains credentials; keep safe)',
  '后台服务与对话': 'Background services and conversations', 'agy 的账号缓存 / 重启边界': 'agy credential cache / restart boundary',
  'remote-control 守护进程': 'remote-control daemon', '个': ' ',
  'stop + start remote-control daemon，让它重新读取当前凭据': 'stop + start remote-control daemon so it reloads current credentials',
  '检查于': 'Checked at', '未运行': 'Not running', '运行中': 'Running', '当前 agy 会话': 'Current agy sessions',
  '每个会话在进程内缓存旧账号': 'Each session caches its account in memory', '重启 agy 后台守护进程': 'Restart agy background daemon',
  '一条命令切换并续接': 'Switch and resume with one command',
  '切号 → 当前终端直接续接最近对话（不再结束任何会话）': 'Switch account → resume the latest conversation in the current terminal (no sessions ended)',
  'tmux 模式': 'tmux mode', '把 agy 跑进 tmux 后，切号 + --restart 在同一窗口重启并续接': 'After running agy in tmux, switch + --restart restarts and resumes in the same window',
  '列出本地对话': 'List local conversations', '查看 conversation_summaries.db 里的历史会话与完整 ID': 'View history and full IDs from conversation_summaries.db',
  '查看对话': 'View conversations', '并行实例': 'Parallel instances', '独立登录与历史，共享 MCP / Skills': 'Isolated login/history, shared MCP/Skills',
  '正在加载并行实例…': 'Loading parallel instances…',
  '还没有并行实例；可先用 CLI「agy-switch run <账号>」创建。': 'No parallel instances yet. Create one with `agy-switch run <account>`.',
  '常用命令': 'Common commands', '检查更新': 'Check for updates',
  '对比 git 远端最新 tag（不自动升级）': 'Compare the latest remote git tag (no auto-upgrade)', '检查': 'Check',
  '项目地址': 'Project URL', '打开': 'Open', '开源协议': 'License',
  '非商业 · 署名 · 相同方式共享': 'Non-commercial · Attribution · ShareAlike',
  '只保留切号与用量相关能力：':
    'Based on the REA reverse-engineering review, only account switching and usage-related capabilities are retained: ',
  '仪表盘 / 账号 / 请求日志 / 用量统计 / 设置': 'Dashboard / Accounts / Request Logs / Usage / Settings',
  '；反代（proxy）、中转站（apikey.fun）、User Tokens、安全风控等模块全部不移植。':
    '; proxy, relay (apikey.fun), User Tokens, risk-control, and similar modules are intentionally not ported.',
  '视觉与信息结构参考 Antigravity-Manager（CC BY-NC-SA 4.0）；本工具以 CC BY-NC-SA 4.0 发布，非商业使用。请求日志/用量统计改用本机 agy 日志、会话库与额度快照 —— agy 本地不记录 token 计数，所以统计维度是「逐条调用审计 + token 账本 + 额度消耗」。':
    'Visual design and information architecture reference Antigravity-Manager (MIT). This tool is released under CC BY-NC-SA 4.0 for non-commercial use. Request Logs and Usage use local agy logs, the conversation store and quota snapshots instead; the statistics cover per-call audit, the token ledger, and quota consumption.',
  '精简版': 'Lite', 'GitHub（开源仓库）': 'GitHub (public repository)',
  '序号|邮箱': 'index|email',
  '语言': 'Language', '中文': '中文', 'English': 'English'
};
const EN_KEYS = Object.keys(EN_TEXT).sort((a, b) => b.length - a.length);
const ORIGINAL_TEXT = new WeakMap();
const ORIGINAL_ATTRS = new WeakMap();
function trText(value) {
  let text = String(value == null ? '' : value);
  if (UI_LANG !== 'en') return text;
  for (const key of EN_KEYS) text = text.split(key).join(EN_TEXT[key]);
  return text;
}
function trElement(el) {
  if (!el || el.nodeType !== 1) return;
  if (el.matches('script,style,code,pre,.mono,.em,[data-no-i18n]')) return;
  const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    if (node.parentElement && node.parentElement.closest('script,style,code,pre,.mono,.em,[data-no-i18n]')) continue;
    if (!ORIGINAL_TEXT.has(node)) ORIGINAL_TEXT.set(node, node.nodeValue);
    const original = ORIGINAL_TEXT.get(node);
    const translated = UI_LANG === 'en' ? trText(original) : original;
    if (translated !== node.nodeValue) node.nodeValue = translated;
  }
  for (const target of [el, ...Array.from(el.querySelectorAll('*'))]) {
    if (target.matches('script,style,code,pre,.mono,.em,[data-no-i18n]')) continue;
    let attrs = ORIGINAL_ATTRS.get(target);
    if (!attrs) { attrs = {}; ORIGINAL_ATTRS.set(target, attrs); }
    for (const attr of ['placeholder', 'title', 'aria-label', 'alt']) {
      if (!target.hasAttribute(attr)) continue;
      if (!(attr in attrs)) attrs[attr] = target.getAttribute(attr);
      const translated = UI_LANG === 'en' ? trText(attrs[attr]) : attrs[attr];
      if (translated !== target.getAttribute(attr)) target.setAttribute(attr, translated);
    }
  }
}
function applyLanguage(lang) {
  UI_LANG = lang === 'en' ? 'en' : 'zh';
  try { localStorage.setItem('agy_language', UI_LANG); } catch (e) {}
  document.documentElement.lang = UI_LANG === 'en' ? 'en' : 'zh-CN';
  document.title = UI_LANG === 'en' ? 'Antigravity Account Switcher' : 'Antigravity 账号切换';
  trElement(document.body);
}
function syncLanguageFromState() {
  const lang = STATE.data && STATE.data.settings && STATE.data.settings.language;
  if (lang === 'en' || lang === 'zh') applyLanguage(lang);
}
async function setLanguage(lang) {
  applyLanguage(lang);
  try {
    const r = await postJSON('/api/settings', { language: lang });
    STATE.data.settings = r.settings;
    if (location.hash.includes('#/settings')) renderSettings();
  } catch (e) { toast('保存失败：' + e.message, true); }
}
const langObserver = new MutationObserver(records => {
  for (const record of records) {
    if (record.type === 'characterData' && record.target.parentElement) {
      trElement(record.target.parentElement);
      continue;
    }
    for (const node of record.addedNodes) {
      if (node.nodeType === 1) trElement(node);
      else if (node.nodeType === 3 && node.parentElement) trElement(node.parentElement);
    }
  }
});
document.addEventListener('DOMContentLoaded', () => {
  applyLanguage(UI_LANG);
  langObserver.observe(document.body, { childList: true, characterData: true, subtree: true });
});

let CONN_RETRY_TIMER = 0;
function showConnBanner(msg) {
  const el = $('#connBanner');
  if (!el) return;
  const text = $('#connBannerText');
  if (text) text.textContent = msg || L('与本地服务断开，正在重试…', 'Lost connection to the local service, retrying…');
  el.classList.remove('hide');
  if (!CONN_RETRY_TIMER) {
    CONN_RETRY_TIMER = setInterval(function () {
      if (!document.hidden) refreshState(false, { keepPage: true }).catch(function () {});
    }, 5000);
  }
}
function hideConnBanner() {
  const el = $('#connBanner');
  if (el) el.classList.add('hide');
  if (CONN_RETRY_TIMER) { clearInterval(CONN_RETRY_TIMER); CONN_RETRY_TIMER = 0; }
}
function retryConn() {
  hideConnBanner();
  refreshState(false, { keepPage: true }).catch(function () {});
}
window.addEventListener('error', function (ev) {
  const t = Date.now();
  if (window.__agyErrAt && t - window.__agyErrAt < 8000) return;
  window.__agyErrAt = t;
  try { toast(L('页面脚本异常：', 'Page script error: ') + (ev.message || 'unknown'), true); } catch (e) {}
});
window.addEventListener('unhandledrejection', function (ev) {
  const t = Date.now();
  if (window.__agyErrAt && t - window.__agyErrAt < 8000) return;
  window.__agyErrAt = t;
  const msg = (ev.reason && (ev.reason.message || ev.reason)) || 'unknown';
  try { toast(L('页面异步异常：', 'Unhandled page error: ') + msg, true); } catch (e) {}
});
async function api(path, opts) {
  opts = opts || {};
  const headers = new Headers(opts.headers || {});
  headers.set('X-Agy-Switch-Token', window.__AGY_TOKEN__ || '');
  let r;
  try {
    r = await fetch(path, Object.assign({}, opts, { headers: headers }));
  } catch (e) {
    showConnBanner();
    throw new Error(L('无法连接本地服务：', 'Cannot reach the local service: ') + e.message);
  }
  hideConnBanner();
  let j = null;
  try { j = await r.json(); } catch (e) { j = { error: '响应不是 JSON (HTTP ' + r.status + ')' }; }
  if (r.status === 401) {
    // 服务重启会换发页面令牌；旧窗口自动重载一次拿新令牌（15 秒内不重试，避免循环）
    let last = 0;
    try { last = Number(sessionStorage.getItem('agy_auth_reload') || 0); } catch (e) {}
    if (!last || Date.now() - last > 15000) {
      try { sessionStorage.setItem('agy_auth_reload', String(Date.now())); } catch (e) {}
      location.reload();
      throw new Error('会话令牌已更新，正在重新载入…');
    }
  }
  if (!r.ok || (j && j.error && j.ok === false)) throw new Error((j && j.error) || ('HTTP ' + r.status));
  return j;
}
function postJSON(path, body) {
  return api(path, { method: 'POST', headers: { 'Content-Type': 'application/json' },
                     body: JSON.stringify(body || {}) });
}
let toastTimer = 0;
function toast(msg, isErr) {
  const el = $('#toast');
  el.textContent = msg;
  el.className = 'toast show' + (isErr ? ' err' : '');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.className = 'toast'; }, 3400);
}
function resetText(iso) {
  if (!iso) return '';
  const t = Date.parse(iso);
  if (!isFinite(t)) return '';
  const left = t - Date.now();
  if (left <= 0) return '即将重置';
  const m = Math.floor(left / 60000);
  if (m < 60) return m + ' 分钟后刷新';
  const h = Math.floor(m / 60), d = Math.floor(h / 24);
  if (d >= 1) return d + ' 天 ' + (h % 24) + ' 小时后刷新';
  return h + ' 小时 ' + (m % 60) + ' 分钟后刷新';
}
function resetCompact(iso) {
  if (!iso) return '';
  const t = Date.parse(iso);
  if (!isFinite(t)) return '';
  const left = t - Date.now();
  if (left <= 0) return '即将重置';
  const d = Math.floor(left / 86400000);
  const h = Math.floor(left % 86400000 / 3600000);
  const m = Math.floor(left % 3600000 / 60000);
  if (d) return d + 'd' + h + 'h';
  if (h) return h + 'h' + m + 'm';
  return Math.max(1, m) + 'm';
}
function barHTML(x) {
  if (x === null || x === undefined) return '<div class="bar"><i style="width:0%"></i></div>';
  return '<div class="bar"><i class="' + cls(x) + '" style="width:' + Math.max(2, Math.round(x * 100)) + '%"></i></div>';
}
function sparkline(points, w, h, color) {
  if (!points || points.length < 2) return '<span class="muted" style="font-size:11px">暂无快照</span>';
  w = w || 132; h = h || 30;
  const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
  const x0 = Math.min.apply(null, xs), x1 = Math.max.apply(null, xs);
  const y0 = 0, y1 = Math.max.apply(null, ys.concat([0.05]));
  const px = x => (x1 === x0) ? 0 : 2 + (x - x0) / (x1 - x0) * (w - 4);
  const py = y => h - 2 - (y - y0) / (y1 - y0) * (h - 4);
  const pts = points.map(p => px(p[0]).toFixed(1) + ',' + py(p[1]).toFixed(1)).join(' ');
  return '<svg class="spark" width="' + w + '" height="' + h + '" viewBox="0 0 ' + w + ' ' + h + '">' +
    '<polyline fill="none" stroke="' + (color || '#5b8cff') + '" stroke-width="1.6" points="' + pts + '"/></svg>';
}
function statusOf(a) {
  if (a.ineligible_reason) return { cls: 'bad', text: '不可用' };
  if (a.expired) return { cls: 'bad', text: '凭据过期' };
  if (a.requires_reauth) return { cls: 'bad', text: '需重新登录' };
  if (a.disabled) return { cls: 'warn', text: '已停用' };
  const qerr = (a.quota || {}).error;
  if (qerr) return { cls: 'warn', text: '额度拉取失败' };
  const vals = (a.quota_flat || []).map(b => b.remaining).filter(v => v !== null && v !== undefined);
  if (!vals.length) return { cls: 'warn', text: '额度未知' };
  const min = Math.min.apply(null, vals);
  if (min !== null && min === 0) return { cls: 'warn', text: '部分额度用尽' };
  if (min !== null && min < 0.2) return { cls: 'warn', text: '额度紧张' };
  return { cls: 'info', text: '正常' };
}
function keyBuckets(a) {
  const want = ['gemini-5h', 'gemini-weekly', '3p-5h', '3p-weekly'];
  const out = [];
  for (const id of want) {
    const b = (a.quota_flat || []).find(x => x.id === id);
    if (b) out.push(b);
  }
  if (!out.length) out.push.apply(out, (a.quota_flat || []).slice(0, 3));
  return out;
}
/* ---- 组件（移植 Antigravity-Manager） ---- */
const ICONS = {
  users: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
  activity: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
  terminal: '<polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/>',
  mail: '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 7-10 6L2 7"/>',
  gauge: '<path d="M12 14l4-4"/><path d="M3.34 19a10 10 0 1 1 17.32 0"/>',
  sparkles: '<path d="m12 3 1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M5 19h.01"/>',
  alert: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
  check: '<path d="M4.5 12.5l5 5L20 6.5"/>',
  arrow: '<path d="M5 12h14"/><path d="m13 6 6 6-6 6"/>',
  download: '<path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M4 21h16"/>'
};
function go(page) { location.hash = '#/' + page; }
function icon(name) {
  return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" ' +
         'stroke-linecap="round" stroke-linejoin="round">' + (ICONS[name] || '') + '</svg>';
}
function shortDisabled(reason) {
  const low = String(reason || '').toLowerCase();
  if (low.indexOf('weekly limit') >= 0 && low.indexOf('does not currently apply') >= 0)
    return '周额度用尽';
  return String(reason || '').slice(0, 28);
}
function shortGroupNote(desc) {
  const low = String(desc || '').toLowerCase();
  if (low.indexOf('argon') >= 0 && (low.indexOf('separate') >= 0 || low.indexOf('ultra') >= 0))
    return 'Argon 额度独立：Pro 单独计算，Ultra 并入 Gemini 大桶';
  return String(desc || '').slice(0, 90);
}
/* 额度口径：剩余 / 已用 可切换，选择记在 localStorage */
let QUOTA_MODE = 'remaining';
try { QUOTA_MODE = localStorage.getItem('agy_quota_mode') || 'remaining'; } catch (e) {}
// 深链接覆盖：#/usage?qmode=used
(function () {
  const mq = (location.hash.match(/qmode=(used|remaining)/) || [])[1];
  if (mq) { QUOTA_MODE = mq; try { localStorage.setItem('agy_quota_mode', mq); } catch (e) {} }
})();
function setQuotaMode(m) {
  QUOTA_MODE = (m === 'used') ? 'used' : 'remaining';
  try { localStorage.setItem('agy_quota_mode', QUOTA_MODE); } catch (e) {}
  loadPage(ROUTE || 'dashboard');
}
function quotaSeg(extra) {
  const on = QUOTA_MODE;
  return '<span class="seg" style="margin-left:auto' + (extra || '') + '">' +
    '<button class="' + (on === 'remaining' ? 'on' : '') + '" onclick="setQuotaMode(\'remaining\')">剩余</button>' +
    '<button class="' + (on === 'used' ? 'on' : '') + '" onclick="setQuotaMode(\'used\')">已用</button></span>';
}
/* 按当前口径折算 —— 颜色始终表示健康度（绿好红差），与口径无关 */
function qParts(remainingPct, usedPct) {
  const rem = (remainingPct === null || remainingPct === undefined) ? null : remainingPct;
  const used = (usedPct === null || usedPct === undefined)
    ? (rem === null ? null : 100 - rem) : usedPct;
  if (QUOTA_MODE === 'used') {
    if (used === null) return { pct: null, text: '已用 —', cls: 'gray', fill: 0 };
    return { pct: used, text: '已用 ' + used.toFixed(1) + '%',
             cls: used <= 50 ? 'emerald' : used <= 80 ? 'amber' : 'rose', fill: used };
  }
  if (rem === null) return { pct: null, text: '剩余 —', cls: 'gray', fill: 0 };
  return { pct: rem, text: '剩余 ' + rem.toFixed(1) + '%',
           cls: rem >= 50 ? 'emerald' : rem >= 20 ? 'amber' : 'rose', fill: rem };
}
function quotaColor(p) { return p == null ? 'gray' : p >= 50 ? 'emerald' : p >= 20 ? 'amber' : 'rose'; }
function quotaPill(label, remaining, reset, usedPct, windowMin, disabled, disabledReason, burnText) {
  // 复刻 AM GroupQuotaCard:22px 胶囊 + 底部 2.5px 强调进度线 + 名称/重置/百分比一行
  const win = windowMin ? (windowMin >= 10080 ? '周配额' : '5H') : '';
  const clean = String(label || '').replace(/\s*(5\s*小时|每周|5H|周配额)\s*$/, '').trim();
  if (disabled) {
    return '<div class="qpill off" title="' + esc(disabledReason || '当前不适用') + '">' +
      '<span class="qlab">' + esc(clean) + (win ? '<b>' + win + '</b>' : '') + '</span>' +
      '<span class="qtime">—</span>' +
      '<span class="qval">停用</span></div>';
  }
  const remPct = remaining == null ? null : Math.round(remaining * 100 * 10) / 10;
  const usedCalc = remPct == null ? null : Math.round((100 - remPct) * 10) / 10;
  const v = qParts(remPct, usedCalc);
  const c = v.cls;
  const cd = reset ? resetCompact(reset) : '';
  const soon = cd === '即将重置' || (cd && cd.endsWith('m') && !cd.includes('h') && !cd.includes('d'));
  const title = label + (remPct == null ? '：额度未知'
      : '：剩余 ' + remPct + '% · 已用 ' + usedCalc + '%')
    + (windowMin ? ' · 窗口 ' + (windowMin >= 10080 ? '每周' : windowMin / 60 + ' 小时') : '')
    + (reset ? ' · ' + new Date(Date.parse(reset)).toLocaleString() : '')
    + (burnText ? ' · 预计 ' + burnText + '后耗尽' : '');
  return '<div class="qpill" title="' + esc(title) + '">' +
    '<i class="qbar c-' + c + '" style="width:' + Math.max(0, Math.min(100, v.fill)) + '%"></i>' +
    '<span class="qlab"><span class="qdot c-' + c + '"></span>' + esc(clean) +
      (win ? '<b>' + win + '</b>' : '') + '</span>' +
    '<span class="qtime' + (soon ? ' soon' : '') + '">' + (cd ? 'R: ' + esc(cd) : '—') + '</span>' +
    '<span class="qval ' + c + '">' + (v.pct == null ? '—' : Math.round(v.pct) + '%') + '</span>' +
    '</div>';
}
let acctMode = 'pool';  // model | pool —— 默认池视图：2 族 × 2 窗口（5H + 周），与 AM 账号行一致
function fmtWhen(ts) {
  if (!ts) return '—';
  const d = new Date(Number(ts) * 1000);
  if (isNaN(d.getTime())) return '—';
  return d.toLocaleString('zh-CN', { hour12: false });
}
function shortQuotaLabel(label) {
  const t = String(label || '');
  const fam = t.indexOf('Argon') >= 0 ? 'A' : (t.indexOf('Claude') >= 0 ? 'C' : (t.indexOf('Gemini') >= 0 ? 'G' : t.slice(0, 1)));
  const win = (t.indexOf('5 小时') >= 0 || t.indexOf('5H') >= 0) ? '5H' : (t.indexOf('每') >= 0 ? '周' : '');
  return fam + (win ? win : '');
}
function modelBlocks(a) {
  const ms = a.models_flat || [];
  if (!ms.length) {
    return '<div class="qnote">暂无模型级额度，点右上「刷新额度」后显示</div>';
  }
  const LIMIT = 8;
  const shown = ms.slice(0, LIMIT);
  const rest = ms.length - shown.length;
  return '<div class="fam">' + shown.map(m =>
    quotaPill(m.label, m.remaining, m.reset, null, null, false, null)).join('') +
    (rest > 0 ? '<div class="qnote">还有 ' + rest + ' 个模型（' + ms.length + ' 个有权限）</div>' : '') +
    '</div>';
}
function bucketRow(b) {
  // 族名已经显示在组标题里，胶囊里只留窗口名（5H / 周配额），避免「Gemini」重复两次
  const short = String(b.label || '').replace(/^\s*(Gemini|Claude\/GPT|Claude|GPT)\s+/i, '');
  return quotaPill(short, b.remaining, b.reset, b.used_pct, b.window_minutes,
                   b.disabled, b.disabled_reason, b.burn_text);
}
const FAMILY_ORDER = ['Gemini', 'Claude/GPT'];
const FAMILY_DOT = { 'Gemini': 'emerald', 'Claude/GPT': 'cyan', 'Claude / GPT': 'cyan' };
function familyGroups(a) {
  const q = (a && a.quota_flat) || [];
  const out = [];
  q.forEach(b => {
    const name = b.family || b.group || '其他';
    let g = out.find(x => x.name === name);
    if (!g) {
      g = { name, dot: FAMILY_DOT[name] || 'rose', items: [] };
      out.push(g);
    }
    g.items.push(b);
  });
  out.sort((x, y) => {
    const ix = FAMILY_ORDER.indexOf(x.name), iy = FAMILY_ORDER.indexOf(y.name);
    return (ix < 0 ? 9 : ix) - (iy < 0 ? 9 : iy);
  });
  return out;
}
function familyBlocks(a, opts) {
  const hideModels = !!(opts && opts.hideModels);
  return familyGroups(a).map(f => {
    const models = (f.items[0] && f.items[0].models) || [];
    const gdesc = (f.items[0] && f.items[0].group_description) || '';
    const sub = hideModels ? '' : (models.length ? models.join(', ') : (gdesc ? shortGroupNote(gdesc) : ''));
    return '<div class="fam"><div class="fl"><span class="dotm ' + f.dot + '"></span>' +
      esc(famTitle(a, f.name)) +
      (sub ? '<span class="fmodels">' + esc(sub) + '</span>' : '') + '</div>' +
      f.items.map(bucketRow).join('') + '</div>';
  }).join('');
}
/* Ultra 档位只有周额度、没有 5 小时窗口 —— 明确提示，避免误以为数据缺失 */
function quotaTierNote(a) {
  if (!a || a.quota_has_5h !== false) return '';
  const hasWeekly = (a.quota_flat || []).some(b => b.cadence === '周');
  if (!hasWeekly) return '';
  return '<div class="qnote">该档位按周额度计算，没有 5 小时窗口' +
    (a.quota_tier_kind === 'ultra' ? '（Ultra）' : '') + '</div>';
}
async function exportAccounts() {
  const include = confirm('导出完整账号库？\n确定 = 含登录凭据、备注、优先级、停用状态、顺序与设置（等同账号密码）\n取消 = 仅元数据，不含登录凭据');
  try {
    const r = await api('/api/export' + (include ? '' : '?creds=0'));
    const blob = new Blob([JSON.stringify(r, null, 2)], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'agy-switch-accounts-' + new Date().toISOString().slice(0, 10) + '.json';
    a.click();
    URL.revokeObjectURL(a.href);
    toast('已导出 ' + (r.accounts || []).length + ' 个账号' + (include ? '（含凭据）' : '（不含凭据）'));
  } catch (e) { toast('导出失败：' + e.message, true); }
}
function toggleTheme() {
  const cur = document.documentElement.dataset.theme === 'light' ? 'dark' : 'light';
  document.documentElement.dataset.theme = cur;
  try { localStorage.setItem('agy_theme', cur); } catch (e) {}
  syncThemeBtn();
}
function syncThemeBtn() {
  const b = document.getElementById('themeBtn');
  if (!b) return;
  b.textContent = document.documentElement.dataset.theme === 'light' ? '深色' : '浅色';
}
document.addEventListener('DOMContentLoaded', syncThemeBtn);
function copySwitchCmd(email) {
  const cmd = 'agy-switch use ' + email + ' --restart -c';
  navigator.clipboard.writeText(cmd).then(
    () => toast('已复制：' + cmd),
    () => toast('复制失败：' + cmd)
  );
}
function shortAgyReason(a) {
  const code = String(a.agy_ineligible_code || '');
  if (code === 'UNSUPPORTED_LOCATION') return 'UNSUPPORTED_LOCATION · 账号所在地区不支持 Antigravity';
  if (code === 'VALIDATION_REQUIRED') return 'VALIDATION_REQUIRED · 需要先完成 Google 身份验证';
  return code || String(a.agy_ineligible_reason || '') || '未知原因';
}
function shortInelig(reason, code) {
  const r = String(reason || ''), c = String(code || '');
  if (c === 'VALIDATION_REQUIRED' || r.indexOf('VALIDATION_REQUIRED') >= 0)
    return '该 Google 账号需要先完成身份验证，验证后才能使用 Antigravity';
  if (c === 'SUBSCRIPTION_REQUIRED' || r.indexOf('SUBSCRIPTION_REQUIRED') >= 0)
    return '该账号没有有效的 Antigravity 订阅许可证（需要 Google AI Pro / Ultra 等付费档位）';
  if (c === 'UNSUPPORTED_LOCATION' || r.indexOf('UNSUPPORTED_LOCATION') >= 0)
    return 'Google 判定该账号所在地区不支持 Antigravity，切换会被拒绝';
  return r.length > 90 ? r.slice(0, 90) + '…' : r;
}
function verifyBtn(a) {
  if (!a.ineligible_url) return '';
  return '<button class="verbtn" onclick="openVerify(this)" data-url="' +
    esc(a.ineligible_url) + '" title="打开 Google 验证页面">去验证 ↗</button>';
}
function openVerify(btn) {
  const url = btn.dataset.url;
  if (!url) return;
  window.open(url, '_blank', 'noopener');
  toast('已打开 Google 验证页面，完成验证后点「刷新额度」');
}
function donutSVG(total, segs, label) {
  const size = 138, sw = 10, r = (size - sw) / 2, c = 2 * Math.PI * r;
  let acc = 0, out = '';
  if (total > 0) segs.forEach(sg => {
    if (sg.value <= 0) return;
    const frac = sg.value / total;
    out += '<circle cx="' + size / 2 + '" cy="' + size / 2 + '" r="' + r + '" fill="none" stroke="' + sg.color +
      '" stroke-width="' + sw + '" stroke-dasharray="' + (frac * c).toFixed(2) + ' ' + c.toFixed(2) +
      '" stroke-dashoffset="' + (-acc).toFixed(2) + '"/>';
    acc += frac * c;
  });
  return '<div class="donut" style="width:' + size + 'px;height:' + size + 'px">' +
    '<svg width="' + size + '" height="' + size + '" style="transform:rotate(-90deg)">' +
    '<circle cx="' + size / 2 + '" cy="' + size / 2 + '" r="' + r + '" fill="none" stroke="rgba(255,255,255,.07)" stroke-width="' + sw + '"/>' +
    out + '</svg>' +
    '<div class="center"><b>' + total + '</b><span>' + esc(label || '') + '</span></div></div>';
}
function statc(iconName, color, title, value, desc) {
  return '<div class="card statc"><div class="ico i-' + color + '">' + icon(iconName) + '</div>' +
    '<div class="stx"><div class="st-t">' + esc(title) + '</div>' +
    '<div class="st-v t-' + color + '">' + value + '</div>' +
    (desc ? '<div class="st-d">' + desc + '</div>' : '') + '</div></div>';
}
function avIndex(id) {
  let h = 0;
  String(id || '').split('').forEach(ch => { h = (h * 31 + ch.charCodeAt(0)) % 997; });
  return h % 6;
}
function avatarOf(a) {
  const ch = (a.email || a.id || '?').trim().charAt(0).toUpperCase();
  return '<div class="avatar av-' + avIndex(a.id || a.email) + '">' + esc(ch) + '</div>';
}
const STATE = { data: null, calls: null, usage: null };
let ROUTE = 'dashboard';
let accountFilter = 'all';
let accountSearch = '';
let accountGroup = '';
let accountTag = '';
let accountView = 'grid';
try { accountView = localStorage.getItem('agy_accounts_view') || 'grid'; } catch (e) {}
function setView(v) { accountView = v; try { localStorage.setItem('agy_accounts_view', v); } catch (e) {} renderAccounts(); }

/* ============================== 路由 ============================== */
function currentRoute() {
  let h = (location.hash || '#/dashboard').replace(/^#\/?/, '').split('?')[0];
  if (h === 'calls') h = 'requests';
  return ['dashboard', 'accounts', 'requests', 'usage', 'settings'].indexOf(h) >= 0 ? h : 'dashboard';
}
function showPage(page) {
  ROUTE = page;
  $$('.page').forEach(el => el.classList.toggle('active', el.id === 'page-' + page));
  $$('nav.tabs a').forEach(a => a.classList.toggle('active', a.dataset.page === page));
  window.scrollTo({ top: 0 });
  loadPage(page);
}
async function loadPage(page) {
  if (page === 'dashboard') await renderDashboard();
  else if (page === 'accounts') await renderAccounts();
  else if (page === 'requests') await loadRequests();
  else if (page === 'usage') await loadUsage();
  else if (page === 'settings') await renderSettings();
  const qv = location.hash.split('?')[1] || '';
  const cvm = /conv=([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/.exec(qv);
  if (cvm && !window.__convOpened) {
    window.__convOpened = 1;
    setTimeout(() => openConversation(cvm[1]), 300);
  }
}
async function boot() {
  try {
    STATE.data = await api('/api/state');
    syncLanguageFromState();
    renderShell();
    showPage(currentRoute());
    setTimeout(function () { autoCheckUpdate(); }, 2500);
  } catch (e) {
    $('#page-dashboard').innerHTML = '<div class="card">加载失败：' + esc(e.message) + '</div>';
  }
}
function renderShell() {
  const st = STATE.data;
  if (!st) return;
  $('#agyver').textContent = st.agy_version || '?';
  const rb = $('#restartBtn');
  if (rb) rb.classList.toggle('hidden', !st.running);
  if (rb && st.running) rb.textContent = '重启 agy 会话 (' + (st.running_count || 1) + ')';
}
window.addEventListener('hashchange', () => showPage(currentRoute()));
document.addEventListener('click', e => {
  const a = e.target.closest('a[data-page]');
  if (a) { e.preventDefault(); location.hash = '#/' + a.dataset.page; }
});

/* ============================== 族聚合 / 生态健康 ============================== */
const TIER_NAMES = { pro: 'Pro', ultra: 'Ultra', free: 'Free', enterprise: 'Enterprise' };
function tierKind(a) {
  const t = String((a && a.quota_tier_kind) || '').toLowerCase();
  if (['pro', 'ultra', 'free', 'enterprise'].indexOf(t) >= 0) return t;
  // 额度还没拉回来时先按套餐名兜底，避免筛选/徽标短暂全空
  const p = String((a && a.plan) || '').toLowerCase();
  if (p.indexOf('ultra') >= 0) return 'ultra';
  if (p.indexOf('enterprise') >= 0) return 'enterprise';
  if (p.indexOf('free') >= 0) return 'free';
  if (/\bpro\b/.test(p)) return 'pro';
  return '';
}
function tierOf(a) { return TIER_NAMES[tierKind(a)] || ''; }
function isAbnormal(a) {
  return !!(a && (a.ineligible_reason || a.requires_reauth || a.expired || a.agy_eligible === false));
}
function isWeeklyBucket(b) { return !!(b && (b.window_minutes >= 10080 || b.cadence === '周')); }
/* 族标题：从模型列表取版本号，对齐 AM 的「Gemini 4 / 3.8」「Claude 5.5 / GPT」 */
function famTitle(a, fam) {
  const models = ((famBuckets(a, fam)[0] || {}).models) || [];
  if (!models.length) return fam;
  if (fam === 'Gemini') {
    const vs = [];
    models.forEach(m => {
      const r = /Gemini\s+([0-9]+(?:\.[0-9]+)?)/i.exec(m);
      if (r && vs.indexOf(r[1]) < 0) vs.push(r[1]);
    });
    if (vs.length) return 'Gemini ' + vs.slice(0, 2).join(' / ');
  }
  if (fam === 'Claude/GPT') {
    const vs = [];
    models.forEach(m => {
      const r = /Claude\s+\w+\s+([0-9]+(?:\.[0-9]+)?)/i.exec(m);
      if (r && vs.indexOf(r[1]) < 0) vs.push(r[1]);
    });
    const hasGpt = models.some(m => /gpt/i.test(m));
    return 'Claude' + (vs.length ? ' ' + vs[0] : '') + (hasGpt ? ' / GPT' : '');
  }
  return fam;
}
function famBuckets(a, fam) {
  return ((a && a.quota_flat) || []).filter(b => (b.family || b.group) === fam);
}
/* 综合加权：周额度熔断直接判 0，否则取 5H 与周额度较小者（保守口径） */
function famWeighted(a, fam) {
  const bs = famBuckets(a, fam);
  const wk = bs.find(isWeeklyBucket), h5 = bs.find(b => !isWeeklyBucket(b));
  const w = wk && wk.remaining != null ? wk.remaining : null;
  const h = h5 && h5.remaining != null ? h5.remaining : null;
  if (w === 0) return 0;
  if (w == null && h == null) return null;
  if (w == null) return h;
  if (h == null) return w;
  return Math.min(h, w);
}
function famRow(b) {
  const weekly = isWeeklyBucket(b);
  const p = b.remaining == null ? null : Math.round(b.remaining * 100);
  const cls = quotaColor(p);
  const cd = b.reset ? resetCompact(b.reset) : '';
  return '<div class="frow">' +
    '<span class="fw">' + (weekly ? '周配额' : '5H') + '</span>' +
    '<span class="ftr"><i class="b-' + cls + '" style="width:' +
      (b.disabled || p == null ? 0 : Math.max(1.5, p)) + '%"></i></span>' +
    '<b class="fp ' + cls + '">' + (b.disabled ? '停用' : (p == null ? '—' : p + '%')) + '</b>' +
    '<span class="fr" title="' + esc(b.disabled_reason || '') + '">' +
      (b.disabled ? esc(shortDisabled(b.disabled_reason || '')) : (cd ? 'R: ' + esc(cd) : '')) + '</span>' +
    '</div>';
}
function famAgg(usable, fam) {
  const mean = xs => xs.length ? xs.reduce((x, y) => x + y, 0) / xs.length : null;
  const pick = weekly => usable.map(a => {
    const b = famBuckets(a, fam).find(x => isWeeklyBucket(x) === weekly);
    return b && b.remaining != null ? b.remaining : null;
  }).filter(v => v != null);
  const tripped = usable.filter(a => {
    const b = famBuckets(a, fam).find(isWeeklyBucket);
    return b && b.remaining === 0;
  }).length;
  const cooling = usable.filter(a => {
    const bs = famBuckets(a, fam), wk = bs.find(isWeeklyBucket), h5 = bs.find(b => !isWeeklyBucket(b));
    return h5 && h5.remaining === 0 && wk && wk.remaining > 0;
  }).length;
  const models = [];
  usable.forEach(a => famBuckets(a, fam).forEach(b => (b.models || []).forEach(m => {
    if (models.indexOf(m) < 0) models.push(m);
  })));
  return {
    h5: mean(pick(false)), weekly: mean(pick(true)),
    weighted: mean(usable.map(a => famWeighted(a, fam)).filter(v => v != null)),
    tripped: tripped, cooling: cooling, models: models
  };
}
function famBadge(v) {
  const en = UI_LANG === 'en';
  if (v == null) return [en ? 'Unknown' : '未知', 'tight'];
  if (v >= 0.5) return [en ? 'Sufficient' : '充足', 'sufficient'];
  if (v >= 0.2) return [en ? 'Tight' : '偏紧', 'tight'];
  if (v > 0) return [en ? 'Low' : '紧张', 'tight'];
  return [en ? 'Exhausted' : '熔断', 'empty'];
}
function ecoMetrics(accs, usable) {
  const total = accs.length, ok = usable.length;
  const risk = accs.filter(isAbnormal).length;
  const ws = usable.map(a => {
    const vs = ['Gemini', 'Claude/GPT'].map(f => famWeighted(a, f)).filter(v => v != null);
    return vs.length ? Math.min.apply(null, vs) : null;
  }).filter(v => v != null);
  return {
    total: total, ok: ok,
    rate: total ? ok / total : null,
    risk: risk,
    disabled: accs.filter(a => a.disabled).length,
    asset: ws.length ? ws.reduce((x, y) => x + y, 0) / ws.length : null
  };
}

/* ============================== 仪表盘 ============================== */
function renderDashboard() {
  const st = STATE.data;
  if (!st) return;
  const accs = st.accounts || [];
  const usable = accs.filter(a => !a.ineligible_reason && !a.disabled && a.agy_eligible !== false);
  const agyBlocked = accs.filter(a => a.agy_eligible === false);
  const liveAcct = accs.find(a => a.is_live) || null;
  const rec = st.recommend || {};

  // ---- 与 AM 一致：按「每个账号最优先的 Gemini / Claude 模型」取剩余比例 ----
  function pickBars(a) {
    const ms = a.models_flat || [];
    const pick = re => ms.find(m => re.test(m.label || ''));
    return {
      g: pick(/Gemini.*(Neon|Argon)/i) || pick(/Gemini.*Pro/i) || pick(/^Gemini/i) || null,
      c: pick(/Claude/i) || null,
    };
  }
  function pickPools(a) {
    const q = a.quota_flat || [];
    const g = q.find(b => /gemini/i.test(b.id || '') && !/weekly|周/.test(b.id || ''));
    const c = q.find(b => /(3p|claude)/i.test(b.id || '') && !/weekly|周/.test(b.id || ''));
    return { g, c };
  }
  const bestOf = key => usable.slice().sort((x, y) => {
    const bx = pickBars(x)[key], by = pickBars(y)[key];
    return (by ? by.remaining : -1) - (bx ? bx.remaining : -1);
  })[0] || null;
  // 优先用后端推荐（5H+周额度取小、带优先级决胜），拿不到再退回前端粗排
  const recAcct = k => { const r = rec[k]; return r ? (usable.find(a => a.id === r.id) || null) : null; };
  const bestG = recAcct('gemini') || bestOf('g'), bestC = recAcct('claude') || bestOf('c');
  const bestOverall = recAcct('overall') || usable.slice().sort((x, y) => {
    const ax = (pickBars(x).g || {}).remaining, ay = (pickBars(y).g || {}).remaining;
    return (ay || 0) - (ax || 0);
  })[0] || null;
  const pct = v => v == null ? '—' : Math.round(v * 100) + '%';
  const pctNum = v => v == null ? 0 : Math.round(v * 100);

  const greetingName = (liveAcct && liveAcct.name) ? liveAcct.name
    : (liveAcct ? String(liveAcct.email || '').split('@')[0] : '用户');

  // ---- 生态健康（对齐 AM：可用/健康可用率/资产率/风控）----
  const ecoCls = a => a.ineligible_reason ? 'bad'
    : (a.disabled ? 'off'
    : (Math.min.apply(null, (a.quota_flat || []).map(b => b.remaining).filter(v => v != null).concat([1])) < 0.2 ? 'warn' : 'ok'));
  const ecoBuckets = { ok: 0, warn: 0, bad: 0, off: 0 };
  accs.forEach(a => { ecoBuckets[ecoCls(a)] += 1; });
  const ecoLegend = [['ok', '正常', 'var(--green)'], ['warn', '额度紧张 (&lt;20%)', 'var(--amber)'],
                     ['off', '停用/未知', '#94a3b8'], ['bad', '无权限', 'var(--red)']]
    .map(([k, label, color]) =>
      '<div class="row"><span class="sw" style="background:' + color + '"></span>' + label +
      '<b>' + ecoBuckets[k] + '</b></div>').join('');
  const eco = ecoMetrics(accs, usable);
  const ecoTone = v => v == null ? '' : (v >= 0.5 ? 'ok' : v >= 0.2 ? 'warn' : 'bad');
  const famCooling = usable.filter(a => ['Gemini', 'Claude/GPT'].some(f => {
    const bs = famBuckets(a, f), wk = bs.find(isWeeklyBucket), h5 = bs.find(b => !isWeeklyBucket(b));
    return h5 && h5.remaining === 0 && wk && wk.remaining > 0;
  })).length;
  const famTripped = usable.filter(a => ['Gemini', 'Claude/GPT'].some(f => {
    const b = famBuckets(a, f).find(isWeeklyBucket);
    return b && b.remaining === 0;
  })).length;
  const ecoPanel = '<div class="am-panel">' +
    '<div class="am-panel-h">' + icon('gauge') + '<span>账号生态健康</span>' +
      '<span class="sub-inline">' + accs.length + ' 个账号 · ' + usable.length + ' 可用</span></div>' +
    '<div style="display:flex;gap:18px;align-items:center;flex-wrap:wrap">' +
      donutSVG(accs.length, [
        { value: ecoBuckets.ok, color: '#10b981' },
        { value: ecoBuckets.warn, color: '#f59e0b' },
        { value: ecoBuckets.off, color: '#94a3b8' },
        { value: ecoBuckets.bad, color: '#f43f5e' }], '账号总数') +
      '<div class="legend" style="min-width:132px">' + ecoLegend + '</div>' +
      '<div class="eco-grid" style="flex:1;min-width:330px">' +
        '<div class="eco-cell"><b class="ok">' + eco.ok + '/' + eco.total + '</b><span class="l">可用账号</span>' +
          '<span class="s">健康可用率 ' + pct(eco.rate) + '</span></div>' +
        '<div class="eco-cell"><b class="' + ecoTone(eco.asset) + '">' + pct(eco.asset) + '</b><span class="l">资产率</span>' +
          '<span class="s">可用账号综合加权</span></div>' +
        '<div class="eco-cell"><b class="' + (eco.risk ? 'bad' : 'ok') + '">' + (eco.risk ? eco.risk + ' 异常' : '全绿') +
          '</b><span class="l">风控</span><span class="s">' +
          (eco.risk ? '需处理风控 / 重新登录' : '✓ 零风控异常账号') + '</span></div>' +
        '<div class="eco-cell"><b>' + famCooling + ' · ' + famTripped + '</b><span class="l">冷却 · 熔断</span>' +
          '<span class="s">5H 冷却 / 周额度耗尽</span></div>' +
      '</div>' +
    '</div></div>';
  // ---- 族卡（综合加权 / 5H / 周 + 充足度徽标）----
  const famCard = (name, tone, iconName) => {
    const ag = famAgg(usable, name);
    const ref = usable.find(a => famBuckets(a, name).length) || null;
    const badge = famBadge(ag.weighted);
    const ms = ag.models.slice(0, 4);
    const extra = [];
    if (ag.cooling) extra.push(UI_LANG === 'en' ? '5H cooldown × ' + ag.cooling : '5H 冷却 ' + ag.cooling + ' 个');
    if (ag.tripped) extra.push(UI_LANG === 'en' ? 'Weekly quota exhausted × ' + ag.tripped : '周额度熔断 ' + ag.tripped + ' 个');
    return '<div class="am-panel famcard">' +
      '<div class="fhead"><span class="am-stat-ico ' + tone + '">' + icon(iconName) + '</span>' +
        '<span class="nm">' + esc(ref ? famTitle(ref, name) : name) + (UI_LANG === 'en' ? ' models' : ' 模型') + '</span>' +
        '<span class="badge ' + badge[1] + '">' + badge[0] + '</span></div>' +
      '<div class="fmetrics">' +
        '<div class="fmetric"><b>' + pct(ag.weighted) + '</b><span>综合加权</span></div>' +
        '<div class="fmetric"><b>' + pct(ag.h5) + '</b><span>5H 滚动</span></div>' +
        '<div class="fmetric"><b>' + pct(ag.weekly) + '</b><span>7 天周配额</span></div>' +
      '</div>' +
      '<div class="fmodels">' + (ms.length
        ? (UI_LANG === 'en'
          ? 'Includes ' + esc(ms.join(' · ')) + (ag.models.length > ms.length ? ' and ' + ag.models.length + ' models' : '')
          : '包含 ' + esc(ms.join(' · ')) + (ag.models.length > ms.length ? ' 等 ' + ag.models.length + ' 个模型' : ''))
        : (UI_LANG === 'en' ? 'No model quota data yet' : '暂无模型额度数据')) + '</div>' +
      '<div class="fnote" style="color:' + (extra.length ? 'var(--amber)' : 'var(--green)') + '">' +
        (extra.length ? extra.join(' · ') : '✓ 无冷却 / 无熔断') + '</div>' +
      '</div>';
  };

  // 当前账号：与 AM 一致，2 个族 × 2 个窗口（5H + 周），带倒计时
  function famPills(a) {
    return familyGroups(a).map(f =>
      '<div class="fam"><div class="fl"><span class="dotm ' + f.dot + '"></span>' + esc(famTitle(a, f.name)) + '</div>' +
      f.items.map(famRow).join('') + '</div>').join('');
  }
  const curPanel = '<div class="am-panel">' +
    '<div class="am-panel-h">' + ICO.check + '<span>当前账号</span>' +
      (liveAcct && tierOf(liveAcct) ? '<span class="pbadge">' + tierOf(liveAcct) + '</span>' : '') +
      '<span class="sub-inline" style="margin-left:auto">agy CLI</span></div>' +
    (liveAcct ?
      '<div class="am-cur-mail">' + icon('mail') + '<span>' + esc(liveAcct.email) + '</span></div>' +
      ((liveAcct.quota_flat || []).length
        ? famPills(liveAcct)
        : '<div class="muted" style="font-size:12px">额度刷新中…</div>') +
      '<button class="am-btn-line" onclick="go(\'accounts\')">' + (UI_LANG === 'en' ? 'Switch account' : '切换账号') + '</button>'
      : '<div class="empty">未检测到 agy 登录凭据</div>') +
    '</div>';

  const bestRow = (b, tone, label) => {
    if (!b) return '<div class="am-best ' + tone + '"><span class="lbl">' + label + '</span><span class="muted">暂无可用账号</span></div>';
    const bar = pickBars(b)[tone === 'green' ? 'g' : 'c'];
    return '<div class="am-best ' + tone + '">' +
      '<span class="lbl">' + label + '</span>' +
      '<span class="mail">' + esc(b.email) + '</span>' +
      '<span class="chip">' + pctNum(bar ? bar.remaining : null) + '%</span></div>';
  };
  const recPanel = '<div class="am-panel">' +
    '<div class="am-panel-h">' + ICO.swap + '<span>最佳账号推荐</span></div>' +
    bestRow(bestG, 'green', '用于 Gemini') +
    bestRow(bestC, 'blue', '用于 Claude') +
    '<button class="am-btn-primary" ' + (bestOverall ? 'data-id="' + esc(bestOverall.id) + '" onclick="switchTo(this.dataset.id, this)"' : 'disabled') +
      '>一键切换最佳</button>' +
    (agyBlocked.length
      ? '<div class="muted" style="font-size:11px;margin-top:9px;line-height:1.5">' + (UI_LANG === 'en' ? 'Skipped ' : '已跳过 ') + agyBlocked.length +
        (UI_LANG === 'en' ? ' agy-ineligible accounts: ' : ' 个 agy 不可用账号：') + esc(agyBlocked.map(a => a.email).join('、')) + '</div>'
      : '') +
    '</div>';

  const ctaBars = '<div class="am-cta-row">' +
    '<a class="am-cta indigo" href="#/accounts"><span>查看所有账号</span>' + icon('arrow') + '</a>' +
    '<a class="am-cta purple" href="javascript:void(0)" onclick="exportAccounts()"><span>导出账号数据</span>' + icon('download') + '</a>' +
    '<a class="am-cta" href="#/usage"><span>用量统计</span>' + icon('arrow') + '</a>' +
    '<a class="am-cta" href="#/requests"><span>请求日志</span>' + icon('arrow') + '</a>' +
    '</div>';

  const rv = st.switch_reverted;
  const revertBanner = (rv && rv.active)
    ? '<div class="notice" style="border-color:#5b2525;color:var(--red);margin-bottom:14px">' +
      '<b>切换已被旧会话撤销</b>：你切到 <b>' + esc(rv.expected) + '</b>，但运行中的旧 agy 会话把凭据写回了 ' +
      esc(rv.actual || '未知账号') + '。想让新账号立即生效：把 agy 跑进 tmux 后点「重启 agy 会话」可原窗口续接重启；' +
      '裸终端在原窗口退出后运行 <span class="mono">agy -c</span>。</div>'
    : '';

  $('#page-dashboard').innerHTML = revertBanner +
    '<div class="am-dash-head">' +
      '<h1 class="am-hello">你好，' + esc(greetingName) + '</h1>' +
      '<div class="am-head-actions">' +
        '<button class="am-btn-ghost" onclick="addAccount()">＋ 添加账号</button>' +
        '<button class="am-btn-primary" onclick="refreshQuota(this)">刷新配额</button>' +
      '</div>' +
    '</div>' +
    ecoPanel +
    '<div class="am-2col" style="margin-top:12px">' + curPanel + recPanel + '</div>' +
    '<div class="am-2col" style="margin-top:12px">' +
      famCard('Gemini', 'green', 'sparkles') + famCard('Claude/GPT', 'cyan', 'gauge') + '</div>' +
    ctaBars +
    dashConvSection();
}


function dashConvSection() {
  const st = STATE.data || {};
  const convs = st.conversations || [];
  if (!convs.length) return '';
  const rows = convs.slice(0, 3).map(c =>
    '<div class="switch-row"><div><div class="t">' + esc(c.title || '(无标题)') + '</div>' +
    '<div class="d">' + esc(c.modified_text) + ' · ' + c.steps + ' 步 · 会话 ' + esc(c.short) + '</div></div>' +
    '<div class="ctrl"><button onclick="openConversation(\'' + esc(c.id) + '\')">阅读</button>' +
    '<button onclick="openTerminal(\'' + esc(c.id) + '\', this)">开新会话</button>' +
    '<button onclick="copyCmd(\'agy --conversation ' + esc(c.id) + '\')">复制命令</button></div></div>').join('');
  return '<div class="am-panel" style="margin-top:12px">' +
    '<div class="am-panel-h">' + icon('mail') + '<span>对话续接</span>' +
    '<span class="sub-inline">切号不丢历史 · agy 本地会话库</span></div>' + rows +
    '<div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:4px">' +
      '<button class="am-btn-ghost" onclick="openTerminal(\'\', this)">' + (UI_LANG === 'en' ? 'New session (resume latest)' : '开新会话（续接最近对话）') + '</button>' +
      '<button class="am-btn-ghost" onclick="showConversations()">查看全部对话</button></div>' +
    '<div class="notice" style="margin-top:2px">' + (UI_LANG === 'en' ? 'After switching, run ' : '切换账号后运行 ') +
    '<span class="mono">agy -c</span>' + (UI_LANG === 'en' ? ' or ' : ' 或 ') +
    '<span class="mono">agy --conversation &lt;ID&gt;</span>' +
    (UI_LANG === 'en'
      ? ' to continue the same conversation under the new account; history is account-independent.</div>'
      : ' 即可在新账号下继续同一段对话；历史不随账号变化。</div>') +
    '</div>';
}

const ICO = {
  info: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 11v5.5"/><circle cx="12" cy="7.8" r=".9" fill="currentColor" stroke="none"/></svg>',
  swap: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 8h13l-3-3"/><path d="M20 16H7l3 3"/></svg>',
  copy: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5.5A1.5 1.5 0 0 1 6.5 4H15"/></svg>',
  trash: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16"/><path d="M9.5 7V5.2A1.2 1.2 0 0 1 10.7 4h2.6a1.2 1.2 0 0 1 1.2 1.2V7"/><path d="M6.5 7l.9 12.2A1.3 1.3 0 0 0 8.7 20.5h6.6a1.3 1.3 0 0 0 1.3-1.3L17.5 7"/></svg>',
  check: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 12.5l5 5L20 6.5"/></svg>',
  retry: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/></svg>',
  pause: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 5v14"/><path d="M15 5v14"/></svg>',
  play: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M7 4.5v15l12-7.5z"/></svg>'
};
function twoLine(s) {
  const t = String(s || '');
  const i = t.indexOf(' ');
  return i > 0 ? esc(t.slice(0, i)) + '<br>' + esc(t.slice(i + 1)) : esc(t);
}
function quotaValueLine(a) {
  const v = a && a.weekly_value;
  if (!v) return '';
  return '<div class="quota-value" title="按订阅价折算，非官方计价 · 价格表 ' + esc(v.price_version || '') + '">' +
    '≈ $' + Number(v.weekly_value_usd || 0).toFixed(2) + ' · ¥' + Number(v.weekly_value_cny || 0).toFixed(2) +
    ' · ≈' + fmtTokens(v.token_equivalent) + ' tok</div>';
}
// AM 卡片主体：两个代表模型（Gemini 旗舰 / Claude）各一条「名称+百分比+横条+R 倒计时」
function amModelBars(a) {
  const ms = a.models_flat || [];
  const pick = re => ms.find(m => re.test(m.label || ''));
  const g = pick(/Gemini.*(Neon|Argon)/i) || pick(/Gemini.*Pro/i) || pick(/^Gemini/i);
  const c = pick(/Claude/i);
  const rows = [g, c].filter(Boolean);
  if (!rows.length) {
    // 模型级额度暂未取到（刚刷新/接口抖动）时，不要退回整块池视图 —— 那会让同一屏出现两种卡片风格。
    // 用池额度取前两条，保持卡片结构一致。
    const q = (a.quota_flat || []).filter(b => b.remaining != null && !b.disabled).slice(0, 2);
    if (!q.length) return quotaValueLine(a) + '<div class="mbars"><div class="muted" style="font-size:12px">额度刷新中…</div></div>';
    return quotaValueLine(a) + '<div class="mbars">' + q.map(b => {
      const p = Math.round((b.remaining || 0) * 100);
      const cls = quotaColor(p);
      return '<div class="mbar"><div class="ln"><span class="nm">' + esc(b.label) + '</span>' +
        '<span class="pc ' + cls + '">' + p + '%</span></div>' +
        '<div class="tr"><i class="b-' + cls + '" style="width:' + Math.max(1.5, p) + '%"></i></div>' +
        '<div class="rs">' + (b.reset ? 'R: ' + resetCompact(b.reset) : 'R: —') + '</div></div>';
    }).join('') + '</div>';
  }
  return quotaValueLine(a) + '<div class="mbars">' + rows.map(m => {
    const p = Math.round((m.remaining || 0) * 100);
    const cls = quotaColor(p);
    const name = String(m.label || '').replace(/\s*\((?:X?High|Medium|Low|Tiered[^)]*)\)\s*$/i, '');
    return '<div class="mbar">' +
      '<div class="ln"><span class="nm">' + esc(name) + '</span>' +
        '<span class="pc ' + cls + '">' + p + '%</span></div>' +
      '<div class="tr"><i class="b-' + cls + '" style="width:' + Math.max(1.5, p) + '%"></i></div>' +
      '<div class="rs">' + (m.reset ? 'R: ' + resetCompact(m.reset) : 'R: —') + '</div>' +
      '</div>';
  }).join('') + '</div>';
}

/* ---- AM 对齐：每账号 4 个窗口（2 族 × 5H/周）+ 模型芯片 + 行内操作 ---- */
function miniWindows(a) {
  const fams = familyGroups(a);
  if (!fams.length) return '<span class="muted">—</span>';
  return fams.map(f => {
    const cells = f.items.map(b => {
      const win = isWeeklyBucket(b) ? '周' : '5H';
      const p = (b.disabled || b.remaining == null) ? null : Math.round(b.remaining * 100);
      const cls = quotaColor(p);
      const cd = b.reset ? resetCompact(b.reset) : '';
      return '<span class="mw">' + win + ' <b class="' + cls + '">' +
        (b.disabled || p == null ? '—' : p + '%') + '</b>' +
        (cd ? ' <i>' + esc(cd) + '</i>' : '') + '</span>';
    }).join('');
    return '<div class="mwfam"><span class="dotm ' + f.dot + '"></span>' +
      '<span class="nm">' + esc(f.name) + '</span>' + cells + '</div>';
  }).join('');
}
function orgBadges(a) {
  const out = [];
  if (a.group) out.push('<span class="tag info">' + esc(a.group) + '</span>');
  (a.tags || []).slice(0, 3).forEach(t => out.push('<span class="tag">' + esc(t) + '</span>'));
  return out.join('');
}
function acctChips(a) {
  const out = [];
  familyGroups(a).forEach(f => ((f.items[0] && f.items[0].models) || []).forEach(m => {
    if (out.indexOf(m) < 0) out.push(m);
  }));
  if (!out.length) return '';
  const show = out.slice(0, 3);
  return '<div class="achips">' + show.map(m => '<span class="achip">' + esc(m) + '</span>').join('') +
    (out.length > show.length ? '<span class="achip">+' + (out.length - show.length) + '</span>' : '') + '</div>';
}
async function refreshOne(id, btn) {
  if (btn) btn.disabled = true;
  try {
    await postJSON('/api/quota/refresh?id=' + encodeURIComponent(id), {});
    toast('已刷新该账号额度');
    await refreshState();
  } catch (e) { toast('刷新失败：' + e.message, true); }
  if (btn) btn.disabled = false;
}
async function toggleDisabledRow(id, value, btn) {
  try {
    await postJSON('/api/account/update', { id: id, disabled: value });
    toast(value ? '已停用（不再参与推荐）' : '已恢复');
    await refreshState();
  } catch (e) { toast('操作失败：' + e.message, true); if (btn) btn.disabled = false; }
}

function renderAccounts() {
  const st = STATE.data;
  if (!st) return;
  const prevSearch = $('#acctSearch');
  const keepSearchFocus = !!prevSearch && document.activeElement === prevSearch;
  const searchSelStart = keepSearchFocus ? prevSearch.selectionStart : accountSearch.length;
  const searchSelEnd = keepSearchFocus ? prevSearch.selectionEnd : accountSearch.length;
  const qv = location.hash.split('?')[1] || '';
  if (qv.indexOf('view=list') >= 0) accountView = 'list';
  const am = /add=(oauth|live|ccswitch|batch|am)/.exec(qv);
  if (am) setTimeout(() => addAccount(am[1]), 80);
  const cvm = /conv=([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/.exec(qv);
  if (cvm && !window.__convOpened) { window.__convOpened = 1; setTimeout(() => openConversation(cvm[1]), 500); }
  const dm = /detail=([^&]+)/.exec(qv);
  if (dm) {
    let id = decodeURIComponent(dm[1]);
    const target = (st.accounts || []).find(x => x.id === id || x.email === id || x.id.indexOf(id) === 0);
    if (target) setTimeout(() => showDetail(target.id), 60);
  }
  const fm = /filter=(all|ok|low|bad|fail)/.exec(qv);
  if (fm) accountFilter = fm[1];
  if (qv.indexOf('mode=model') >= 0) acctMode = 'model';
  else if (qv.indexOf('mode=pool') >= 0) acctMode = 'pool';
  else if (qv.indexOf('view=grid') >= 0) accountView = 'grid';
  let accs = (st.accounts || []).slice();
  if (accountSearch) {
    const q = accountSearch.toLowerCase();
    accs = accs.filter(a =>
      (a.email || '').toLowerCase().indexOf(q) >= 0 ||
      (a.label || '').toLowerCase().indexOf(q) >= 0 ||
      (a.group || '').toLowerCase().indexOf(q) >= 0 ||
      (a.tags || []).join(' ').toLowerCase().indexOf(q) >= 0 ||
      (a.plan || '').toLowerCase().indexOf(q) >= 0);
  }
  const agyBad = a => a.agy_eligible === false;
  const searchBase = accs.slice();  // 筛选计数基于「搜索后的全集」，不受当前状态筛选影响
  if (accountFilter === 'low') {
    accs = accs.filter(a => ['额度紧张', '部分额度用尽'].includes(statusOf(a).text));
  } else if (accountFilter === 'fail') {
    accs = accs.filter(a => ['额度拉取失败', '额度未知', '已停用'].includes(statusOf(a).text));
  } else if (accountFilter === 'bad') {
    accs = accs.filter(isAbnormal);
  } else if (accountFilter.indexOf('tier:') === 0) {
    const tk = accountFilter.slice(5);
    accs = accs.filter(a => tierKind(a) === tk);
  } else if (accountFilter === 'ok') {
    // 「可用」= 没被封/没停用/不需要重登/agy 可调度；额度紧张仍算可用（低配额是它的子集）
    accs = accs.filter(a => !a.ineligible_reason && !a.disabled && !a.requires_reauth && !agyBad(a));
  }
  if (accountGroup) accs = accs.filter(a => a.group === accountGroup);
  if (accountTag) accs = accs.filter(a => (a.tags || []).indexOf(accountTag) >= 0);
  const visibleIds = new Set(accs.map(a => a.id));
  for (const id of Array.from(acctSel)) {
    if (!visibleIds.has(id)) acctSel.delete(id);
  }
  const cards = accs.map(a => {
    const s = statusOf(a);
    const body = a.ineligible_reason
      ? '<div class="inelig"><b>⛔ 账号无权限</b><span>' +
          esc(shortInelig(a.ineligible_reason, a.ineligible_code)) + '</span>' + verifyBtn(a) + '</div>'
      : (acctMode === 'pool'
          ? quotaValueLine(a) + (familyGroups(a).length
              ? familyBlocks(a, { hideModels: true })
              : '<div class="fam"><div class="muted" style="font-size:12px;padding:8px 0">额度刷新中…</div></div>')
          : amModelBars(a));
    const when = (a.calls && a.calls.last_text) ? twoLine(a.calls.last_text) : '从未使用';
    const icos =
      '<button class="icobtn" title="账号详情" data-id="' + esc(a.id) + '" onclick="showDetail(this.dataset.id)">' + ICO.info + '</button>' +
      '<button class="icobtn" title="刷新此账号额度" data-id="' + esc(a.id) + '" onclick="refreshOne(this.dataset.id, this);event.stopPropagation()">' + ICO.retry + '</button>' +
      '<button class="icobtn" title="' + (a.disabled ? '启用此账号' : '停用此账号（不再参与推荐）') + '" data-id="' + esc(a.id) + '" data-off="' + (a.disabled ? '0' : '1') + '" onclick="toggleDisabledRow(this.dataset.id, this.dataset.off === \'1\', this);event.stopPropagation()">' + (a.disabled ? ICO.play : ICO.pause) + '</button>' +
      (a.is_live
        ? '<button class="icobtn switchbtn" disabled title="当前使用中">当前</button>'
        : '<button class="icobtn switchbtn" title="切换到此账号" data-id="' + esc(a.id) + '" onclick="switchTo(this.dataset.id, this)">切换</button>') +
      '<button class="icobtn" title="复制切号命令" data-email="' + esc(a.email) + '" onclick="copySwitchCmd(this.dataset.email);event.stopPropagation()">' + ICO.copy + '</button>' +
      '<button class="icobtn" title="上移" onclick="moveAccount(\'' + esc(a.id) + '\', -1);event.stopPropagation()">↑</button>' +
      '<button class="icobtn" title="下移" onclick="moveAccount(\'' + esc(a.id) + '\', 1);event.stopPropagation()">↓</button>';
    return '<div class="card acct' + (a.is_live ? ' live-card' : '') +
      (a.ineligible_reason ? ' bad-card' : '') + (a.disabled ? ' disabled-card' : '') + '">' +
      '<button class="acct-del" title="删除账号（不会退出 agy 当前登录）" data-id="' + esc(a.id) +
        '" data-email="' + esc(a.email) + '" onclick="event.stopPropagation();removeAccount(this)">' +
        ICO.trash + '</button>' +
      '<div class="top" title="' + esc((a.plan || '') + ' · ' + (a.expires_text || '')) + '">' + avatarOf(a) +
        '<div style="min-width:0;flex:1"><div class="email"><span class="em">' + esc(a.email) + '</span>' +
          (tierOf(a) ? '<span class="pbadge">' + tierOf(a) + '</span>' : '') +
          (burnSoon(a) ? '<span class="tag warn" title="按最近几小时的消耗速度估算，重置前会用完">≈' +
            esc(burnSoon(a)) + '</span>' : '') +
          (a.is_live ? '<span class="curpill">当前</span>' : '') +
          (a.agy_eligible === false ? '<span class="tag bad" style="white-space:nowrap" title="' + esc(a.agy_ineligible_reason || a.agy_ineligible_code || '') + '">agy 不可用</span>' : '') +
          '</div>' + orgBadges(a) + acctChips(a) + '</div>' +
      '</div>' + body +
      '<div class="card-foot"><input type="checkbox" class="acctchk" data-id="' + esc(a.id) + '"' +
        (acctSel.has(a.id) ? ' checked' : '') +
        ' onchange="toggleAcctSel(\'' + esc(a.id) + '\', this.checked)" onclick="event.stopPropagation()">' +
        '<span class="when">' + when + '</span>' +
        '<span class="icos">' + icos + '</span></div></div>';
  }).join('');

  // AM 风格：搜索结果上的筛选计数（基于搜索后的全集，选中某筛选时其他计数不跟着变 0）
  const cnt = f => {
    if (f === 'ok') return searchBase.filter(a => !a.ineligible_reason && !a.disabled && !a.requires_reauth && a.agy_eligible !== false).length;
    if (f === 'low') return searchBase.filter(a => ['额度紧张', '部分额度用尽'].includes(statusOf(a).text)).length;
    if (f === 'fail') return searchBase.filter(a => ['额度拉取失败', '额度未知', '已停用'].includes(statusOf(a).text)).length;
    if (f === 'bad') return searchBase.filter(isAbnormal).length;
    if (f.indexOf('tier:') === 0) {
      const tk = f.slice(5);
      return searchBase.filter(a => tierKind(a) === tk).length;
    }
    return searchBase.length;
  };
  const names = { all: '全部', ok: '可用', low: '低配额', bad: '异常' };
  const segChips = ['all', 'ok', 'low', 'bad'].map(f =>
    '<button class="' + (accountFilter === f ? 'on' : '') + '" onclick="accountFilter=\'' + f +
    '\';renderAccounts()">' + names[f] + '<b>' + cnt(f) + '</b></button>').join('');
  const tierChips = [['pro', 'Pro'], ['ultra', 'Ultra'], ['enterprise', 'Enterprise'], ['free', 'Free']].map(([k, label]) =>
    '<button class="' + (accountFilter === 'tier:' + k ? 'on' : '') + '" onclick="accountFilter=\'tier:' + k +
    '\';renderAccounts()">' + label + '<b>' + cnt('tier:' + k) + '</b></button>').join('');
  function accountRow(a) {
    const s = statusOf(a);
    const bars = a.ineligible_reason
      ? '<div class="linelig" title="' + esc(a.ineligible_reason) + '">⛔ ' +
        esc(shortInelig(a.ineligible_reason, a.ineligible_code)) + verifyBtn(a) + '</div>'
      : quotaValueLine(a) + miniWindows(a);
    const when = (a.calls && a.calls.last_text) ? twoLine(a.calls.last_text) : '从未使用';
    return '<tr' + (a.is_live ? ' class="live-row"' : '') + (a.disabled ? ' style="opacity:.55"' : '') + '>' +
      '<td style="width:34px;padding-left:14px"><input type="checkbox" class="acctchk" data-id="' + esc(a.id) + '"' +
        (acctSel.has(a.id) ? ' checked' : '') +
        ' onchange="toggleAcctSel(\'' + esc(a.id) + '\', this.checked)" onclick="event.stopPropagation()"></td>' +
      '<td><div style="display:flex;align-items:center;gap:9px;min-width:0">' +
        avatarOf(a).replace('class="avatar', 'class="avatar sm') +
        '<div style="min-width:0"><div style="font-weight:600;display:flex;align-items:center;gap:6px" ' +
          'title="' + esc((a.plan || '') + ' · ' + (a.expires_text || '')) + '">' +
          esc(a.email) +
          (a.is_live ? '<span class="tag live">当前</span>' : '') +
          (a.ineligible_reason ? '<span class="tag bad">403</span>' : '') +
          (a.agy_eligible === false ? '<span class="tag bad" style="white-space:nowrap" title="' + esc(a.agy_ineligible_reason || a.agy_ineligible_code || '') + '">agy 不可用</span>' : '') +
          (!a.is_live && !a.ineligible_reason ? '<span class="tag ' + s.cls + '">' + s.text + '</span>' : '') +
          (tierOf(a) ? '<span class="pbadge">' + tierOf(a) + '</span>' : '') +
        '</div>' + orgBadges(a) + acctChips(a) + '</div></div></td>' +
      '<td style="width:40%">' + bars + '</td>' +
      '<td class="muted" style="font-size:11px;line-height:1.45">' + when + '</td>' +
      '<td><div class="icos">' +
        '<button class="icobtn" title="账号详情" data-id="' + esc(a.id) + '" onclick="showDetail(this.dataset.id)">' + ICO.info + '</button>' +
        '<button class="icobtn" title="刷新此账号额度" data-id="' + esc(a.id) + '" onclick="refreshOne(this.dataset.id, this)">' + ICO.retry + '</button>' +
        '<button class="icobtn" title="' + (a.disabled ? '启用此账号' : '停用此账号') + '" data-id="' + esc(a.id) + '" data-off="' + (a.disabled ? '0' : '1') + '" onclick="toggleDisabledRow(this.dataset.id, this.dataset.off === \'1\', this)">' + (a.disabled ? ICO.play : ICO.pause) + '</button>' +
        (a.is_live ? '<button class="icobtn switchbtn" disabled title="当前使用中">当前</button>'
          : '<button class="icobtn switchbtn" title="切换到此账号" data-id="' + esc(a.id) + '" onclick="switchTo(this.dataset.id, this)">切换</button>') +
        '<button class="icobtn" title="复制切号命令" data-email="' + esc(a.email) + '" onclick="copySwitchCmd(this.dataset.email)">' + ICO.copy + '</button>' +
        '<button class="icobtn" title="上移" onclick="moveAccount(\'' + esc(a.id) + '\', -1)">↑</button>' +
        '<button class="icobtn" title="下移" onclick="moveAccount(\'' + esc(a.id) + '\', 1)">↓</button>' +
        '<button class="icobtn danger" title="删除账号" data-id="' + esc(a.id) + '" data-email="' + esc(a.email) + '" onclick="removeAccount(this)">' + ICO.trash + '</button>' +
      '</div></td></tr>';
  }
  const groups = Array.from(new Set((st.accounts || []).map(a => a.group).filter(Boolean))).sort();
  const tags = Array.from(new Set((st.accounts || []).flatMap(a => a.tags || []))).sort();
  const emptyHTML = (st.accounts || []).length
    ? '<div class="card empty">没有符合条件的账号 <button onclick="accountSearch=\'\';accountFilter=\'all\';accountGroup=\'\';accountTag=\'\';renderAccounts()">清除筛选</button></div>'
    : '<div class="card empty">暂无账号，先添加账号 <button class="primary" onclick="addAccount()">＋ 添加账号</button></div>';
  const listTable = accs.length ?
    '<div class="card" style="padding:4px 0 0"><div class="table-wrap"><table><thead><tr>' +
    '<th style="width:34px;padding-left:14px"><input type="checkbox" class="acctchk" ' +
      (accs.length && accs.every(a => acctSel.has(a.id)) ? 'checked' : '') +
      ' onchange="selectAllAccts(this.checked)"></th><th>邮箱</th>' +
    '<th style="width:40%">模型配额</th><th>最后使用</th><th style="width:120px">操作</th></tr></thead><tbody>' +
    accs.map(accountRow).join('') + '</tbody></table></div></div>'
    : emptyHTML;
  $('#page-accounts').innerHTML =
    '<div class="toolbar">' +
      '<input id="acctSearch" placeholder="搜索邮箱…" value="' + esc(accountSearch) +
        '" oninput="accountSearch=this.value;renderAccounts()" ' +
        'style="flex:1;min-width:150px;max-width:260px;background:var(--panel2);border:1px solid var(--line);' +
        'border-radius:9px;padding:6px 11px;color:var(--text);font:inherit;font-size:13px;outline:none">' +
      '<select onchange="accountGroup=this.value;renderAccounts()"><option value="">全部分组</option>' +
        groups.map(g => '<option value="' + esc(g) + '"' + (accountGroup === g ? ' selected' : '') + '>' + esc(g) + '</option>').join('') + '</select>' +
      '<select onchange="accountTag=this.value;renderAccounts()"><option value="">全部标签</option>' +
        tags.map(t => '<option value="' + esc(t) + '"' + (accountTag === t ? ' selected' : '') + '>' + esc(t) + '</option>').join('') + '</select>' +
      '<div class="vtoggle">' +
        '<button class="' + (accountView === 'list' ? 'on' : '') + '" onclick="setView(\'list\')">列表</button>' +
        '<button class="' + (accountView === 'grid' ? 'on' : '') + '" onclick="setView(\'grid\')">卡片</button>' +
      '</div>' +
      '<div class="seg">' + segChips + '</div>' +
      '<div class="seg" title="按订阅档位筛选">' + tierChips + '</div>' +
      '<div style="flex:1"></div>' +
      '<div class="seg">' +
        '<button class="' + (acctMode === 'model' ? 'on' : '') + '" onclick="acctMode=\'model\';renderAccounts()">模型</button>' +
        '<button class="' + (acctMode === 'pool' ? 'on' : '') + '" onclick="acctMode=\'pool\';renderAccounts()">池</button>' +
      '</div>' +
      (acctSel.size ? '<div class="selbar"><b>已选 ' + acctSel.size + '</b>' +
        '<button onclick="refreshSelectedQuotas(this)">刷新所选</button>' +
        '<button onclick="batchExportAccts()">导出所选</button>' +
        '<button class="danger" onclick="batchDeleteAccts(this)">删除所选</button>' +
        '<button onclick="acctSel.clear();renderAccounts()">取消</button></div>' : '') +
      '<button onclick="exportAccounts()" title="导出账号凭据 JSON（可用于备份/迁移）">导出</button>' +
      '<button onclick="checkEligibility(this)" title="重新拉取 loadCodeAssist，判定哪些账号 agy 可用（不刷额度、不做推理）">检测资格</button>' +
      ((STATE.data && STATE.data.recommend && STATE.data.recommend.overall)
        ? '<button onclick="useBestAccount(this)" title="按当前额度挑余量最高的可用账号并切换">智能选号</button>' : '') +
      '<button onclick="refreshQuota(this)">刷新所有</button>' +
      '<button class="primary" onclick="addAccount()">＋ 添加账号</button>' +
    '</div>' +
    (accountView === 'list' ? listTable :
      '<div class="grid acct-grid">' + (cards || emptyHTML) + '</div>') +
    '<div class="listfoot muted">显示第 1 到 ' + accs.length + ' 条，共 ' + (st.accounts || []).length + ' 条' +
      (accountFilter !== 'all' || accountSearch || accountGroup || accountTag ? '（已筛选）' : '') + '</div>';
  const si = $('#acctSearch');
  if (si && keepSearchFocus) {
    si.focus();
    si.setSelectionRange(searchSelStart, searchSelEnd);
  }
}

async function showDetail(id) {
  const st = STATE.data;
  const a = (st.accounts || []).find(x => x.id === id);
  if (!a) return;
  const s = statusOf(a);
  showModal('<h3 style="display:flex;align-items:center;gap:10px">' + avatarOf(a) + '<span style="word-break:break-all">' +
    esc(a.email) + '</span><span class="tag ' + s.cls + '">' + s.text + '</span>' +
    '<button class="close" style="margin-left:auto" onclick="closeModal()">关闭</button></h3>' +
    '<div class="kv">' +
    '<span>账号 ID</span><span class="mono">' + esc(a.id) + '</span>' +
    '<span>套餐</span><span>' + esc(a.plan || '未知') + '</span>' +
    '<span>agy 资格</span><span' + (a.agy_eligible === false ? ' title="' + esc(a.agy_ineligible_reason || '') + '"' : '') + '>' +
      (a.agy_eligible === false
        ? '<b style="color:#fb7185">不可用（agy 会拒绝）</b> ' + esc(shortAgyReason(a))
        : (a.agy_eligible === true ? '✓ 可调度' : '未检测（刷新额度后更新）')) + '</span>' +
    '<span>凭据到期</span><span>' + esc(a.expires_text) + (a.expires_at ? '（' + new Date(a.expires_at * 1000).toLocaleString() + '）' : '') + '</span>' +
    '<span>access token</span><span><span class="mono" id="tokView">' + esc(a.token_hint || '—') + '</span> ' +
      '<button style="padding:2px 8px;font-size:11px" onclick="revealToken(\'' + esc(a.id) + '\')">显示完整</button> ' +
      '<button style="padding:2px 8px;font-size:11px" onclick="copyToken(\'' + esc(a.id) + '\')">复制</button></span>' +
    '<span>refresh token</span><span>' + (a.has_refresh_token ? '已保存' : '无') + '</span>' +
    '<span>最近调用</span><span>' + esc(a.calls ? a.calls.last_text : '无') + '</span>' +
    '</div>' +
    (a.ineligible_reason ? '<div class="notice" style="border-color:#5b2525;color:var(--red)">' +
        '<b>不可用原因</b>（' + esc(a.ineligible_code || '未知') + '）<br>' +
        esc(shortInelig(a.ineligible_reason, a.ineligible_code)) + verifyBtn(a) + '</div>' : '') +
    ((a.quota || {}).error ? '<div class="notice" style="border-color:#5b4a1d;color:var(--amber)">额度拉取失败：' + esc((a.quota || {}).error) + '</div>' : '') +
    '<h2 style="margin-top:16px">时间线</h2>' +
    '<div class="kv">' +
    '<span>创建时间</span><span>' + fmtWhen(a.created_at) + '</span>' +
    '<span>授权时间</span><span>' + fmtWhen(a.authenticated_at) + '</span>' +
    '<span>上次切换</span><span>' + fmtWhen(a.last_switched_at) + '</span>' +
    '<span>上次刷新额度</span><span>' + fmtWhen(a.last_refreshed_at) + '</span>' +

    '</div>' +
    ((a.switch_meta && (a.switch_meta.files || a.switch_meta.killed))
      ? '<h2 style="margin-top:16px">上次切换记录</h2><div class="kv">' +
        '<span>同步文件数</span><span>' + (a.switch_meta.files || 0) + '</span>' +
        '<span>结束旧进程</span><span>' + (a.switch_meta.killed ? '是' : '否') + '</span>' +
        '<span>重启会话</span><span>' + (a.switch_meta.restarted && a.switch_meta.restarted.total
            ? '是（' + a.switch_meta.restarted.total + ' 个 pane）' : '否') + '</span>' +
        '<span>凭据核对</span><span>' + (a.switch_meta.verified ? '✓ 一致' : '未核对') + '</span></div>' : '') +
    '<h2 style="margin-top:16px">配额详情</h2>' +
    '<div class="kv" style="margin-bottom:6px">' +
      '<span>GCP Project ID</span><span class="mono">' + esc(a.project_id || '—') + '</span>' +
    '</div>' +
    (a.weekly_value ?
      '<div class="kv" style="margin-bottom:6px"><span>本周剩余额度 ≈</span><span>$' +
      Number(a.weekly_value.weekly_value_usd).toFixed(2) + ' / ¥' +
      Number(a.weekly_value.weekly_value_cny || 0).toFixed(2) + ' / ≈' +
      fmtTokens(a.weekly_value.token_equivalent) + ' tok' +
      ' <span class="qnote" style="display:inline">（按订阅价折算，非官方计价 · 价格表 ' +
      esc(a.weekly_value.price_version || '') + '）</span></span></div>' : '') +
    '<div class="prio">' +
      '<label>默认<input id="pDef" type="number" min="1" max="100" value="' + (a.priority || 50) + '"></label>' +
      '<label>Gemini<input id="pGem" type="number" min="1" max="100" placeholder="跟随默认" value="' + esc(a.priority_gemini) + '"></label>' +
      '<label>Claude<input id="pCla" type="number" min="1" max="100" placeholder="跟随默认" value="' + esc(a.priority_claude) + '"></label>' +
      '<button onclick="savePriority(\'' + esc(a.id) + '\')">保存优先级</button>' +
    '</div>' +
    '<div class="qnote">1–100，数字越小越优先：余量相差不到 10 个百分点时按优先级决胜。族级留空则跟随默认。</div>' +
    ((a.quota_flat || []).length ? (a.quota_flat || []).map(b =>
      '<div class="qrow"><div class="qhead"><span class="name">' + esc(b.label) +
      '</span><span class="val">' + pct1(b.remaining) + (b.reset ? ' · ' + resetText(b.reset) : '') + '</span></div>' +
      barHTML(b.remaining) + '</div>').join('')
      : '<div class="empty">还没有额度数据，点「刷新额度」拉取</div>') +
    ((a.models_flat || []).length
      ? '<h2 style="margin-top:16px">模型级额度 <span class="sub">' + (a.models_flat || []).length + ' 个有权限</span></h2>' +
        '<div class="mgrid mscroll">' + (a.models_flat || []).map(m =>
          '<div class="mrow" title="' + esc(m.id || '') + '"><span class="mn">' + esc(m.label) + '</span>' +
          '<span class="mv ' + quotaColor(Math.round((m.remaining || 0) * 100)) + '">' + Math.round((m.remaining || 0) * 100) + '%</span>' +
          '<span class="mr" title="' + esc(m.reset ? new Date(Date.parse(m.reset)).toLocaleString() : '') + '">' +
            (m.reset ? resetCompact(m.reset) : '—') + '</span></div>').join('') +
        '</div>' : '') +
    '<h2 style="margin-top:16px">备注与停用</h2>' +
    '<div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">' +
      '<input id="labelInput" value="' + esc(a.label || '') + '" placeholder="自定义备注（如：工作号/备用）" ' +
        'style="flex:1;min-width:180px;padding:7px 10px;border-radius:8px;border:1px solid var(--line);background:#0d1119;color:var(--text)">' +
      '<button onclick="saveLabel(\'' + esc(a.id) + '\')">保存备注</button>' +
      '<button class="' + (a.disabled ? '' : 'warn') + '" onclick="toggleDisabled(\'' + esc(a.id) + '\', ' + (a.disabled ? 'false' : 'true') + ', this)">' +
        (a.disabled ? '取消停用' : '停用账号') + '</button>' +
    '</div>' +
    '<div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:8px">' +
      '<input id="groupInput" value="' + esc(a.group || '') + '" placeholder="分组（如：工作 / 备用）" ' +
        'style="width:160px;padding:7px 10px;border-radius:8px;border:1px solid var(--line);background:#0d1119;color:var(--text)">' +
      '<input id="tagsInput" value="' + esc((a.tags || []).join(', ')) + '" placeholder="标签，逗号分隔" ' +
        'style="flex:1;min-width:180px;padding:7px 10px;border-radius:8px;border:1px solid var(--line);background:#0d1119;color:var(--text)">' +
      '<button onclick="saveOrganization(\'' + esc(a.id) + '\')">保存分组/标签</button>' +
    '</div>' +
    '<div class="notice">停用的账号不再参与「最佳账号推荐」；切换仍可用（手动指定）。</div>' +
    '<div style="margin-top:16px;display:flex;gap:8px;flex-wrap:wrap">' +
      (a.is_live ? '' : '<button class="primary" onclick="closeModal();switchTo(\'' + esc(a.id) + '\', null, true)">切换并续接</button>') +
      ((a.is_live || !st.running_count) ? '' : '<button class="warn" title="会结束正在跑的 agy 会话：当前回合中断，随后在新账号下续接同一段对话" onclick="closeModal();switchTo(\'' + esc(a.id) + '\', null, false, true)">切换并原地续接</button>') +
      (a.is_live ? '' : '<button onclick="closeModal();switchTo(\'' + esc(a.id) + '\')">仅切换</button>') +
      '<button onclick="openTerminal(\'\', this)">开新会话(本账号)</button>' +
      '<button onclick="copyCmd(\'agy-switch use ' + esc(a.email) + ' -c\')">复制「切换并续接」命令</button>' +
      '<button onclick="closeModal();addAccount()">重新授权登录</button>' +
    '</div>');
}
function fallbackCopy(text) {
  const ta = document.createElement('textarea');
  ta.value = text;
  document.body.appendChild(ta);
  ta.select();
  try { document.execCommand('copy'); toast('已复制：' + text); }
  catch (e) { toast('复制失败，请手动复制：' + text, true); }
  document.body.removeChild(ta);
}
function copyCmd(text) {
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(text).then(() => toast('已复制：' + text), () => fallbackCopy(text));
  } else { fallbackCopy(text); }
}
async function showConversations() {
  try {
    const r = await api('/api/conversations?limit=30');
    const rows = (r.conversations || []).map(c =>
      '<tr><td class="mono">' + esc(c.short) + '</td><td>' + esc(c.title || '') + '</td><td>' + c.steps +
      '</td><td>' + esc(c.modified_text) + '</td><td><button onclick="openConversation(\'' + esc(c.id) + '\')">阅读</button> ' +
      '<button onclick="openTerminal(\'' + esc(c.id) + '\')">开新会话</button> ' +
      '<button onclick="copyCmd(\'agy --conversation ' + esc(c.id) + '\')">复制命令</button></td></tr>').join('');
    $('#modal-root').innerHTML = '<div class="overlay" onclick="if(event.target===this)closeModal()">' +
      '<div class="modal"><button class="close" onclick="closeModal()">✕</button>' +
      '<h3>agy 本地对话（' + (r.conversations || []).length + '）</h3>' +
      '<div class="notice" style="margin-top:0">历史保存在 <span class="mono">conversations/&lt;ID&gt;.db</span>，与账号无关；' +
      '切到新账号后运行复制的命令即可继续该对话（最近一次也可用 <span class="mono">agy -c</span>）。</div>' +
      '<table><thead><tr><th>ID</th><th>标题</th><th>步数</th><th>最后活跃</th><th></th></tr></thead><tbody>' + rows + '</tbody></table>' +
      '</div></div>';
  } catch (e) { toast('读取对话失败：' + e.message, true); }
}
let CONV_STATE = null;

async function openConversation(id, before) {
  try {
    const q = '/api/conversation?id=' + encodeURIComponent(id) + (before ? '&before=' + before : '') + '&limit=120';
    const r = await api(q);
    if (!r.ok) { toast(r.error || '读取失败', true); return; }
    if (!CONV_STATE || CONV_STATE.id !== id) {
      CONV_STATE = { id: id, messages: [] };
    }
    CONV_STATE.meta = r;
    CONV_STATE.title = r.title || '(无标题)';
    CONV_STATE.has_more = !!r.has_more;
    CONV_STATE.next_before = r.next_before || 0;
    CONV_STATE.messages = before ? (r.messages || []).concat(CONV_STATE.messages) : (r.messages || []);
    renderConversation(!!before);
  } catch (e) {
    toast('读取对话失败：' + e.message, true);
  }
}

function convRoleLabel(role) {
  return { user: '你', assistant: 'agy', tool: '工具结果', error: '错误' }[role] || role || '?';
}

function renderConversation(keepScroll) {
  const c = CONV_STATE;
  if (!c) return;
  const m = c.meta || {};
  const prevBody = keepScroll ? $('#convBody') : null;
  const prevH = prevBody ? prevBody.scrollHeight : 0;
  const prevT = prevBody ? prevBody.scrollTop : 0;
  const rows = (c.messages || []).map(msg => {
    const role = msg.role || 'assistant';
    const tool = msg.tool ? '<span class="chip">' + esc(msg.tool) + '</span>' : '';
    let when = '';
    if (msg.ts) {
      try { when = new Date(msg.ts * 1000).toLocaleTimeString('zh-CN', { hour12: false }); } catch (e) {}
    }
    const search = (((msg.text || '') + ' ' + (msg.tool || '') + ' ' + (msg.command || '')).toLowerCase());
    return '<div class="conv-msg ' + esc(role) + '" data-text="' + esc(search) + '">' +
      '<div class="mh"><b>' + convRoleLabel(role) + '</b>' + tool +
      (when ? '<span>' + when + '</span>' : '') + '<span>#' + msg.idx + '</span></div>' +
      (msg.text ? '<div class="mt">' + esc(msg.text) + '</div>' : '') +
      (msg.command ? '<div class="mc">' + esc(msg.command) + '</div>' : '') +
      '</div>';
  }).join('');
  const head = '<div class="conv-head"><div style="min-width:0">' +
    '<div class="t">' + esc(c.title) + '</div>' +
    '<div class="d">' + esc(String(m.id || '').slice(0, 8)) + ' · ' + (m.steps_total || 0) + ' 步 · 当前显示 ' +
      (c.messages || []).length + ' 条 · ' + esc(m.modified_text || '') +
      (m.workspace ? ' · ' + esc(m.workspace) : '') + '</div></div>' +
    '<div class="conv-tools">' +
      '<button class="am-btn-ghost" onclick="openTerminal(\'' + esc(m.id || '') + '\', this)">开新会话</button>' +
      '<button class="am-btn-ghost" onclick="copyCmd(\'agy --conversation ' + esc(m.id || '') + '\')">复制续接命令</button>' +
      '<button class="am-btn-ghost" onclick="closeConv()">关闭</button>' +
    '</div></div>' +
    '<div class="conv-search"><input id="convFilter" placeholder="过滤消息内容…" oninput="filterConv()"></div>';
  const more = (c.has_more && c.next_before)
    ? '<div style="text-align:center;margin:2px 0 10px"><button class="am-btn-ghost" onclick="loadOlderConv(this)">加载更早的消息</button></div>'
    : '';
  $('#modal-root').innerHTML = '<div class="overlay" onclick="if(event.target===this)closeConv()">' +
    '<div class="modal conv">' + head +
    '<div class="conv-body" id="convBody">' + more +
    (rows || '<div class="empty">这个会话还没有可显示的文本消息</div>') + '</div></div></div>';
  const body = $('#convBody');
  if (body) {
    if (keepScroll) body.scrollTop = body.scrollHeight - prevH + prevT;
    else body.scrollTop = 0;
  }
}

function filterConv() {
  const box = $('#convFilter');
  const q = ((box && box.value) || '').trim().toLowerCase();
  document.querySelectorAll('#convBody .conv-msg').forEach(el => {
    el.style.display = (!q || (el.dataset.text || '').includes(q)) ? '' : 'none';
  });
}

async function loadOlderConv(btn) {
  if (!CONV_STATE || !CONV_STATE.has_more || !CONV_STATE.next_before) return;
  if (btn) { btn.disabled = true; btn.textContent = '加载中…'; }
  await openConversation(CONV_STATE.id, CONV_STATE.next_before);
}

function closeConv() { CONV_STATE = null; closeModal(); }

async function openTerminal(conv, btn) {
  if (btn) btn.disabled = true;
  try {
    const r = await postJSON('/api/terminal/open', conv ? { conversation: conv } : {});
    if (r.ok) toast('已开新终端会话' + (r.command ? '：' + r.command : ''));
    else { if (r.fallback) copyCmd(r.fallback); toast('开终端失败：' + (r.error || '未知'), true); }
  } catch (e) {
    copyCmd('agy -c');
    toast('开终端失败：' + e.message + '，已复制命令', true);
  }
  if (btn) btn.disabled = false;
}
async function restartDaemon(btn) {
  if (btn) btn.disabled = true;
  try {
    const r = await postJSON('/api/agy/daemon/restart', {});
    if (r.skipped) toast(r.reason || '守护进程未运行，无需重启');
    else toast(r.ok ? '守护进程已重启' : '重启完成，但状态未确认', !r.ok);
    await refreshState();
  } catch (e) { toast('重启守护进程失败：' + e.message, true); }
  if (btn) btn.disabled = false;
}
async function revealToken(id) {
  try {
    const r = await api('/api/account/token?id=' + encodeURIComponent(id));
    const el = $('#tokView');
    if (el) el.textContent = r.access_token || '—';
    if (r.access_token) toast('已显示 access token（仅本机可见）');
  } catch (e) { toast('读取失败：' + e.message, true); }
}
async function copyToken(id) {
  try {
    const r = await api('/api/account/token?id=' + encodeURIComponent(id));
    if (!r.access_token) return toast('没有 access token', true);
    await navigator.clipboard.writeText(r.access_token);
    toast('access token 已复制');
  } catch (e) { toast('复制失败：' + e.message, true); }
}
async function saveLabel(id) {
  const el = document.getElementById('labelInput');
  if (!el) return;
  try {
    const r = await postJSON('/api/account/update', { id: id, label: el.value });
    toast('备注已保存：' + (r.label || '（空）'));
    await refreshState();
  } catch (e) { toast('保存失败：' + e.message, true); }
}
async function saveOrganization(id) {
  const group = ($('#groupInput') || {}).value || '';
  const tags = (($('#tagsInput') || {}).value || '').split(',').map(x => x.trim()).filter(Boolean);
  try {
    await postJSON('/api/account/update', { id, group, tags });
    toast('分组/标签已保存');
    await refreshState();
    showDetail(id);
  } catch (e) { toast('保存失败：' + e.message, true); }
}
async function savePriority(id) {
  const pick = (sel) => { const el = $(sel); const v = el ? el.value.trim() : ''; return v === '' ? null : Number(v); };
  const body = { id: id, priority: pick('#pDef'), priority_gemini: pick('#pGem'), priority_claude: pick('#pCla') };
  for (const k of ['priority', 'priority_gemini', 'priority_claude']) {
    const v = body[k];
    if (v !== null && (!Number.isInteger(v) || v < 1 || v > 100)) { toast('优先级必须是 1–100 的整数', true); return; }
  }
  try {
    const r = await postJSON('/api/account/update', body);
    toast('优先级已保存（默认 ' + r.priority + '）');
    await refreshState();
  } catch (e) { toast('保存失败：' + e.message, true); }
}
async function toggleDisabled(id, value, btn) {
  try {
    await postJSON('/api/account/update', { id: id, disabled: value });
    toast(value ? '已停用（不再参与推荐）' : '已恢复');
    await refreshState();
    showDetail(id);
  } catch (e) { toast('操作失败：' + e.message, true); if (btn) btn.disabled = false; }
}
let acctSel = new Set();
function toggleAcctSel(id, on) {
  if (on) acctSel.add(id); else acctSel.delete(id);
  renderAccounts();
}
function selectAllAccts(on) {
  const ids = $$('#page-accounts .acctchk').map(el => el.dataset.id).filter(Boolean);
  acctSel = new Set(on ? ids : []);
  renderAccounts();
}
async function moveAccount(id, delta) {
  const visible = $$('#page-accounts .acctchk').map(el => el.dataset.id).filter(Boolean);
  const index = visible.indexOf(id);
  const target = visible[index + delta];
  if (index < 0 || !target) return;
  const order = (STATE.data.accounts || []).map(a => a.id);
  const from = order.indexOf(id), to = order.indexOf(target);
  if (from < 0 || to < 0) return;
  [order[from], order[to]] = [order[to], order[from]];
  try {
    await postJSON('/api/account/order', { order });
    await refreshState();
  } catch (e) { toast('排序失败：' + e.message, true); }
}
async function refreshSelectedQuotas(btn) {
  const ids = Array.from(acctSel);
  if (!ids.length) return;
  const old = btn ? btn.textContent : '';
  if (btn) { btn.disabled = true; btn.textContent = '刷新中…'; }
  try {
    const r = await postJSON('/api/quota/refresh', { ids });
    toast('已刷新 ' + (r.count || ids.length) + ' 个账号');
    await refreshState();
  } catch (e) { toast('刷新失败：' + e.message, true); }
  if (btn) { btn.disabled = false; btn.textContent = old; }
}
let CONFIRM_POP = null;
let CONFIRM_CLEANUP = null;
function closeConfirmPop() {
  if (CONFIRM_POP) { CONFIRM_POP.remove(); CONFIRM_POP = null; }
  if (CONFIRM_CLEANUP) { CONFIRM_CLEANUP(); CONFIRM_CLEANUP = null; }
}
function confirmAction(anchor, opts) {
  // 贴着触发按钮的二次确认；不挡整页、不打断当前操作。Esc/点空白取消，默认聚焦「取消」
  closeConfirmPop();
  opts = opts || {};
  const pop = document.createElement('div');
  pop.className = 'confirm-pop';
  pop.setAttribute('role', 'dialog');
  pop.innerHTML = '<div class="cp-h"></div>' +
    '<div class="cp-b">' + (opts.html || '') + '</div>' +
    '<div class="cp-acts"><button type="button" class="cp-cancel"></button>' +
    '<button type="button" class="cp-ok"></button></div>';
  pop.querySelector('.cp-h').textContent = opts.title || '';
  pop.querySelector('.cp-cancel').textContent = opts.cancelText || L('取消', 'Cancel');
  pop.querySelector('.cp-ok').textContent = opts.confirmText || L('确定', 'Confirm');
  document.body.appendChild(pop);
  const place = function () {
    if (!anchor || !anchor.isConnected) { closeConfirmPop(); return; }
    const r = anchor.getBoundingClientRect();
    const w = pop.offsetWidth, h = pop.offsetHeight, pad = 10;
    let left = r.right - w;
    let top = r.bottom + 8;
    const above = top + h > window.innerHeight - pad;
    if (above) top = r.top - h - 8;
    pop.classList.toggle('above', above);
    left = Math.max(pad, Math.min(left, window.innerWidth - w - pad));
    top = Math.max(pad, Math.min(top, window.innerHeight - h - pad));
    pop.style.left = left + 'px';
    pop.style.top = top + 'px';
  };
  place();
  CONFIRM_POP = pop;
  const finish = function (ok) {
    closeConfirmPop();
    if (ok) { if (opts.onConfirm) opts.onConfirm(); }
    else if (opts.onCancel) opts.onCancel();
  };
  pop.querySelector('.cp-cancel').onclick = function (e) { e.stopPropagation(); finish(false); };
  pop.querySelector('.cp-ok').onclick = function (e) { e.stopPropagation(); finish(true); };
  const onDown = function (e) { if (!pop.contains(e.target)) finish(false); };
  const onKey = function (e) { if (e.key === 'Escape') { e.stopPropagation(); finish(false); } };
  const onReflow = function () { place(); };
  setTimeout(function () { document.addEventListener('mousedown', onDown, true); }, 0);
  document.addEventListener('keydown', onKey);
  window.addEventListener('scroll', onReflow, true);
  window.addEventListener('resize', onReflow);
  CONFIRM_CLEANUP = function () {
    document.removeEventListener('mousedown', onDown, true);
    document.removeEventListener('keydown', onKey);
    window.removeEventListener('scroll', onReflow, true);
    window.removeEventListener('resize', onReflow);
  };
  pop.querySelector('.cp-cancel').focus();
}
async function batchDeleteAccts(btn) {
  const ids = Array.from(acctSel);
  if (!ids.length) return;
  confirmAction(btn, {
    title: L('删除所选账号', 'Delete selected accounts'),
    html: L('把选中的 ', 'Remove the ') + '<b>' + ids.length + '</b>' +
      L(' 个账号从账号库删除？<br>不会退出 agy 当前登录。',
        ' selected account(s) from the library?<br>This does not sign out agy.'),
    confirmText: L('删除', 'Delete'),
    onConfirm: async function () {
      let ok = 0;
      for (const id of ids) {
        try { await postJSON('/api/remove', { id }); ok++; } catch (e) {}
      }
      acctSel.clear();
      toast(L('已删除 ', 'Deleted ') + ok + L(' 个账号', ' account(s)'));
      await refreshState();
    },
  });
}
async function batchExportAccts() {
  const ids = new Set(Array.from(acctSel));
  if (!ids.size) return;
  if (!confirm('导出所选账号？\n导出文件包含登录凭据，等同账号密码，请妥善保管。')) return;
  const emails = new Set(((STATE.data && STATE.data.accounts) || []).filter(a => ids.has(a.id)).map(a => a.email));
  const r = await api('/api/export');
  const picked = (r.accounts || []).filter(a => emails.has(a.email));
  const blob = new Blob([JSON.stringify({ accounts: picked }, null, 2)], { type: 'application/json' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'agy-switch-selected-' + new Date().toISOString().slice(0, 10) + '.json';
  a.click();
  URL.revokeObjectURL(a.href);
  toast('已导出 ' + picked.length + ' 个账号');
}
function removeAccount(btn) {
  const id = btn.dataset.id, email = btn.dataset.email;
  confirmAction(btn, {
    title: L('删除账号', 'Delete account'),
    html: L('把 <span class="cp-email">', 'Remove <span class="cp-email">') + esc(email) +
      L('</span> 从账号库删除？<br>不会退出 agy 当前登录，只是不再管理这个账号。',
        '</span> from the account library?<br>This does not sign out agy; it just stops managing this account.'),
    confirmText: L('删除', 'Delete'),
    onConfirm: async function () {
      try {
        await postJSON('/api/remove', { id: id });
        toast(L('已删除 ', 'Deleted ') + email);
        await refreshState();
      } catch (e) { toast(L('删除失败：', 'Delete failed: ') + e.message, true); }
    },
  });
}

/* ============================== 请求日志 ============================== */
const L = (zh, en) => UI_LANG === 'en' ? en : zh;
const REQ = { tab: 'logs', days: 7, model: '', status: '', account: '', size: 20, page: 1, data: null, cols: null, detail: null };
let REQ_PROVIDER = '';
let REQ_PROVIDER_TITLE = '';
let REQ_HIT_HELP = '';
let REQ_HIT_BODY = '';
let REQ_SPEED_HELP = '';
let REQ_TTFT_HELP = '';
let REQ_DUR_HELP = '';
let REQ_ACCT_HELP = '';
let REQ_ACCT_BODY = '';
let REQ_NOTE = '';
/* 这些文案要在渲染时按当前语言取，不能在脚本加载时求值（那时 UI_LANG 还没定）。 */
function reqSyncText() {
  REQ_PROVIDER = L('会话日志', 'session log');
  REQ_PROVIDER_TITLE = L(
    'Antigravity · 会话日志\n没开路由时从客户端的会话日志读取，分不出具体是哪家供应商',
    'Antigravity · session log\nWithout routing this comes from the client session log, so the concrete provider is unknown.');
  REQ_HIT_HELP = L('命中率怎么算', 'How the hit rate is calculated');
  REQ_HIT_BODY = L(
    '缓存命中 ÷（新增输入 + 缓存写入 + 缓存命中）。agy 不记录缓存写入，按「新增输入 + 缓存命中」计算。',
    'Cache hit ÷ (new input + cache write + cache hit). agy does not record cache writes, so it is computed from new input + cache hit.');
  REQ_SPEED_HELP = L(
    '每秒输出多少 token，从首字算到结束。只算输出不少于 200 token 的请求；思考过程不外露的模型是近似值。带 ≈ 的是没开路由时从 agy 本地会话日志读出的耗时：等首字的时间也算在内，所以偏低。',
    'Output tokens per second, from first token to end. Only requests with at least 200 output tokens; models that hide thinking get an approximation. ≈ means duration read from the local agy session log without routing: first-token wait is included, so it is a lower bound.');
  REQ_TTFT_HELP = L(
    '从请求创建到开始输出。带 ≈ 的是没开路由时从 agy 本地会话日志读出的，不是代理实测；含客户端和上游排队时间。',
    'Time from request start to first output. ≈ means read from the local agy session log without routing, not measured by a proxy; client and upstream queueing time is included.');
  REQ_DUR_HELP = L(
    '从请求创建到本轮输出结束。带 ≈ 的是没开路由时从 agy 本地会话日志读出的。',
    'Time from request start to the end of this output. ≈ means read from the local agy session log without routing.');
  REQ_ACCT_HELP = L('账号归属怎么来的', 'How accounts are attributed');
  REQ_ACCT_BODY = L(
    '按本工具的切号历史做时间区间估算：一条请求属于它时间戳之前最近一次切换到的账号。会话日志本身不记录账号，' +
      '在别处重新登录 agy 造成的切换无法归属；这里只是估算，不是计费凭证。',
    'Estimated from this tool\'s account-switch history: a request belongs to the account most recently switched to before its timestamp. ' +
      'The session log itself has no account field; switches made outside this tool cannot be attributed. This is an estimate, not a billing record.');
  REQ_NOTE = L(
    '数据来源：agy 会话日志（brain/<会话>/.system_generated/logs/transcript_full.jsonl）的 token 与时间，加上原生会话库的毫秒级首字 / 流式耗时——每个模型请求一行。' +
      '缓存命中是会话日志里的 cache_read，新增输入不含缓存；缓存写入 agy 不记录（—）；成本按公开价目表折算，不是官方账单。' +
      '速度 / 首字 / 总耗时来自本地会话日志、不是代理实测，带 ≈；速度只估输出不少于 200 token、耗时不少于 1 秒的请求。' +
      '「账号」列是按本工具切号历史的时间区间估算，会话日志不含账号，外部切换无法归属。',
    'Source: tokens and timestamps from the agy session log (brain/<session>/.system_generated/logs/transcript_full.jsonl), plus millisecond first-token / streaming durations from the native conversation store — one row per model request. ' +
      'Cache hit is cache_read from the session log; new input excludes cache. agy does not record cache writes (—). Costs are estimated from a public price table, not an official bill. ' +
      'Speed / TTFT / duration come from the local session log, not a proxy, hence ≈; speed is only estimated for requests with at least 200 output tokens and at least 1 second of duration. ' +
      'The Account column is estimated from this tool\'s switch history; the session log has no account field and external switches cannot be attributed.');
}

function reqPad2(n) { return String(n).padStart(2, '0'); }
function reqTime(ts) {
  const d = new Date(ts * 1000), now = new Date();
  const clock = reqPad2(d.getHours()) + ':' + reqPad2(d.getMinutes());
  if (d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() && d.getDate() === now.getDate()) {
    return clock + ':' + reqPad2(d.getSeconds());
  }
  return reqPad2(d.getMonth() + 1) + '-' + reqPad2(d.getDate()) + ' ' + clock;
}
function reqFullTime(ts) {
  const d = new Date(ts * 1000), p = reqPad2;
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' +
    p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds());
}
function reqMoney(v) {
  if (v === null || v === undefined) return '—';
  const n = Number(v);
  if (Math.abs(n) < 0.01) return '$' + Number(n.toFixed(4));
  if (Math.abs(n) < 1) return '$' + Number(n.toFixed(3));
  return '$' + n.toFixed(2).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
}
function reqTok(v) {
  if (v === null || v === undefined) return '—';
  const n = Number(v), abs = Math.abs(n);
  if (abs < 10000) return Math.round(n).toLocaleString('en-US');
  const units = [[1e9, 'B'], [1e6, 'M'], [1e3, 'K']];
  for (let i = 0; i < units.length; i++) {
    if (abs >= units[i][0]) {
      let scaled = Number((n / units[i][0]).toPrecision(3));
      if (Math.abs(scaled) >= 1000 && i > 0) { scaled = Number((n / units[i - 1][0]).toPrecision(3)); i -= 1; }
      return scaled + units[i][1];
    }
  }
  return String(n);
}
function reqHelpMark(title, body) {
  return ' <span class="req-help" title="' + esc(title + '\n' + body) + '">?</span>';
}
function reqHit(rate) {
  if (rate === null || rate === undefined) return '—';
  const percent = Math.max(0, Math.min(100, Number(rate)));
  if (percent >= 99.95) return '100%';
  return (Math.floor(percent * 10) / 10).toFixed(1) + '%';
}
function reqSpeed(v) {
  if (v === null || v === undefined) return '—';
  const n = Number(v);
  return (n >= 1 ? Math.round(n).toString() : n.toFixed(1)) + 'tok/s';
}
function reqSecs(ms) {
  if (ms === null || ms === undefined) return '—';
  return (Number(ms) / 1000).toFixed(1) + 's';
}
/* ---- 请求日志的列：与 cc-switch 的 requestLogColumns 对齐，时间锁死，其余可开关，状态码默认关 ---- */
const REQ_COLS = [
  ['time', 0], ['app', 0], ['provider', 0], ['account', 0], ['model', 0],
  ['cost', 1], ['input', 1], ['output', 1], ['cached', 1], ['cacheWrite', 1], ['hitRate', 1],
  ['speed', 2], ['first', 2], ['total', 2], ['status', 3],
];
const REQ_COLS_KEY = 'agy_switch_req_cols_v1';
function reqColsLoad() {
  const out = {};
  REQ_COLS.forEach(function (c) { out[c[0]] = c[0] !== 'status' && c[0] !== 'account'; });
  try {
    const saved = JSON.parse(localStorage.getItem(REQ_COLS_KEY) || 'null');
    if (saved && typeof saved === 'object') {
      Object.keys(out).forEach(function (k) { if (k in saved) out[k] = !!saved[k]; });
    }
  } catch (e) { /* 存储坏了就用默认 */ }
  out.time = true;
  return out;
}
function reqColsSave() { try { localStorage.setItem(REQ_COLS_KEY, JSON.stringify(REQ.cols)); } catch (e) {} }
function reqColVisible(id) { return id === 'time' || !!((REQ.cols || {})[id]); }
function setReqCol(id, on) {
  if (id === 'time') return;
  REQ.cols[id] = !!on; reqColsSave(); renderRequests();
}
function reqColLabels() {
  return {
    time: [L('时间', 'Time'), ''],
    app: [L('应用', 'App'), ''],
    provider: [L('供应商', 'Provider'), ''],
    account: [L('账号', 'Account'), REQ_ACCT_HELP + '\n' + REQ_ACCT_BODY],
    model: [L('模型', 'Model'), ''],
    cost: [L('成本', 'Cost'), ''],
    input: [L('新增输入', 'New input'), ''],
    output: [L('输出', 'Output'), ''],
    cached: [L('缓存命中', 'Cache hit'), ''],
    cacheWrite: [L('缓存写入', 'Cache write'), L('agy 不记录缓存写入', 'agy does not record cache writes')],
    hitRate: [L('命中率', 'Hit rate'), REQ_HIT_HELP + '\n' + REQ_HIT_BODY],
    speed: [L('速度', 'Speed'), REQ_SPEED_HELP],
    first: [L('首字', 'TTFT'), REQ_TTFT_HELP],
    total: [L('总耗时', 'Duration'), REQ_DUR_HELP],
    status: [L('状态码', 'Status'), L('会话日志导入的行统一记为 200', 'Session-log rows are recorded as 200')],
  };
}
function reqTab(id, label, count) {
  return '<button class="req-tab' + (REQ.tab === id ? ' on' : '') + '" onclick="setReqTab(\'' + id + '\')">' +
    '<span>' + label + '</span>' +
    (count === null || count === undefined ? '' : '<span class="req-count">' + Number(count).toLocaleString('en-US') + '</span>') +
    '</button>';
}
function setReqTab(tab) { REQ.tab = tab; if (REQ.data) renderRequests(); else loadRequests(); }
function reqSkeleton() {
  let rows = '';
  for (let i = 0; i < 8; i++) rows += '<div class="req-skel-row"></div>';
  return '<div class="card req-skel"><div class="req-skel-head"></div>' + rows + '</div>';
}
async function loadRequests(page) {
  if (page) REQ.page = page;
  const host = $('#page-requests');
  if (host && !REQ.data) host.innerHTML = reqSkeleton();
  const q = '/api/requests?days=' + REQ.days + '&page=' + REQ.page + '&size=' + REQ.size +
    (REQ.model ? '&model=' + encodeURIComponent(REQ.model) : '') +
    (REQ.status ? '&status=' + encodeURIComponent(REQ.status) : '') +
    (REQ.account ? '&account=' + encodeURIComponent(REQ.account) : '');
  try {
    REQ.data = await api(q);
  } catch (e) {
    if (host) host.innerHTML = '<div class="card empty">' + L('加载失败：', 'Load failed: ') + esc(e.message) +
      ' <button onclick="loadRequests()">' + L('重试', 'Retry') + '</button></div>';
    return;
  }
  renderRequests();
}
function reqVisibleCols() {
  let lastGroup = 0;
  const out = [];
  REQ_COLS.forEach(function (c) {
    if (!reqColVisible(c[0])) return;
    out.push({ id: c[0], group: c[1], grp: c[1] > 0 && c[1] !== lastGroup });
    lastGroup = c[1];
  });
  return out;
}
function reqThead(cols) {
  const labels = reqColLabels();
  return cols.map(function (c) {
    const lab = labels[c.id], help = lab[1];
    const cls = (c.group > 0 ? 'num' : '') + (c.grp ? ' req-grp' : '');
    let inner = lab[0];
    if (help) inner += reqHelpMark(lab[0], help);
    return '<th class="' + cls + '"' + (help ? ' title="' + esc(help) + '"' : '') + '>' + inner + '</th>';
  }).join('');
}
function reqCell(id, r, full) {
  const cacheable = (r.input || 0) + (r.cached || 0);
  const hitTitle = cacheable
    ? L('缓存命中 ', 'Cache hit ') + Number(r.cached || 0).toLocaleString('en-US') +
      L(' / 可缓存输入 ', ' / cacheable input ') + Number(cacheable).toLocaleString('en-US')
    : '';
  const est = function (v) { return v === null || v === undefined ? '—' : '≈' + reqSecs(v); };
  switch (id) {
    case 'time': return '<td class="mono" title="' + full + '">' + reqTime(r.ts) + '</td>';
    case 'app': return '<td><span class="req-app"><i class="req-dot"></i>Antigravity</span></td>';
    case 'provider': return '<td><span class="req-prov" title="' + esc(REQ_PROVIDER_TITLE) + '">' + REQ_PROVIDER + '</span></td>';
    case 'account': return '<td class="req-acct" title="' + esc(REQ_ACCT_BODY) + '">' +
      (r.account ? esc(r.account) : '<span class="is-nil">—</span>') + '</td>';
    case 'model': return '<td class="mono req-model" title="' + esc(r.model_label || r.model) + '">' + esc(r.model || '—') + '</td>';
    case 'cost': return '<td class="num req-cost">' + reqMoney(r.cost) + '</td>';
    case 'input': return '<td class="num" title="' + Number(r.input || 0).toLocaleString('en-US') + '">' + reqTok(r.input) + '</td>';
    case 'output': return '<td class="num" title="' + Number(r.output || 0).toLocaleString('en-US') + '">' + reqTok(r.output) + '</td>';
    case 'cached': return '<td class="num' + ((r.cached || 0) > 0 ? '' : ' is-nil') + '" title="' + hitTitle + '">' +
      ((r.cached || 0) > 0 ? reqTok(r.cached) : '—') + '</td>';
    case 'cacheWrite': return '<td class="num is-nil" title="' + esc(L('agy 不记录缓存写入', 'agy does not record cache writes')) + '">—</td>';
    case 'hitRate': return '<td class="num' + (r.hit_rate === null ? ' is-nil' : '') + '" title="' + hitTitle + '">' + reqHit(r.hit_rate) + '</td>';
    case 'speed': return '<td class="num">' + (r.speed === null || r.speed === undefined ? '<span class="is-nil">—</span>' : '≈' + reqSpeed(r.speed)) + '</td>';
    case 'first': return '<td class="num">' + (r.first === null || r.first === undefined ? '<span class="is-nil">—</span>' : est(r.first)) + '</td>';
    case 'total': return '<td class="num">' + (r.total === null || r.total === undefined ? '<span class="is-nil">—</span>' : est(r.total)) + '</td>';
    case 'status': return '<td class="num"><span class="req-code">' + (r.status || 200) + '</span></td>';
  }
  return '<td></td>';
}
function reqLogRows(d, cols) {
  const rows = d.rows || [];
  if (!rows.length) {
    return '<tr><td colspan="' + cols.length + '" class="req-empty">' + L('这个窗口没有请求记录', 'No request records in this window') + '</td></tr>';
  }
  return rows.map(function (r, i) {
    const full = reqFullTime(r.ts);
    const cells = cols.map(function (c) {
      const html = reqCell(c.id, r, full);
      return c.grp ? html.replace('class="', 'class="req-grp ') : html;
    }).join('');
    return '<tr class="req-row" onclick="reqOpenDetail(' + i + ')" title="' +
      esc(L('点击查看请求详情', 'Click for request details')) + '">' + cells + '</tr>';
  }).join('');
}
function reqPager(d) {
  const pages = Math.max(1, d.pages || 1), total = d.total || 0;
  const opts = [20, 50, 100].map(function (n) {
    return '<option value="' + n + '"' + (REQ.size === n ? ' selected' : '') + '>' +
      L('每页 ' + n + ' 条', n + ' / page') + '</option>';
  }).join('');
  return '<div class="req-pager">' +
    '<span>' + L('共 ' + total.toLocaleString('en-US') + ' 条', total.toLocaleString('en-US') + ' records') + '</span>' +
    '<select onchange="REQ.size=+this.value;REQ.page=1;loadRequests()">' + opts + '</select>' +
    '<div class="req-pager-gap"></div>' +
    '<button class="req-nav" ' + (REQ.page <= 1 ? 'disabled' : '') +
      ' onclick="loadRequests(' + (REQ.page - 1) + ')" aria-label="' + L('上一页', 'Previous page') + '">‹</button>' +
    '<input class="req-pagein" type="number" min="1" max="' + pages + '" value="' + REQ.page + '"' +
      ' onchange="var n=parseInt(this.value,10);if(n>=1&&n<=' + pages + ')loadRequests(n)">' +
    '<span class="req-pages">/ ' + pages + '</span>' +
    '<button class="req-nav" ' + (REQ.page >= pages ? 'disabled' : '') +
      ' onclick="loadRequests(' + (REQ.page + 1) + ')" aria-label="' + L('下一页', 'Next page') + '">›</button>' +
    '</div>';
}
function reqStatsTable(kind, list) {
  const nameTh = kind === 'provider'
    ? L('供应商', 'Provider')
    : L('模型', 'Model');
  const body = (list || []).map(function (m) {
    const name = kind === 'provider'
      ? '<span class="req-prov" title="' + esc(REQ_PROVIDER_TITLE) + '">' + esc(m.provider) + '</span>'
      : '<span class="mono req-model" title="' + esc(m.model) + '">' + esc(m.model) + '</span>';
    return '<tr>' +
      '<td>' + name + '</td>' +
      '<td class="num">' + Number(m.requests || 0).toLocaleString('en-US') + '</td>' +
      '<td class="num req-cost">' + reqMoney(m.cost) + '</td>' +
      '<td class="num" title="' + Number(m.tokens || 0).toLocaleString('en-US') + '">' + reqTok(m.tokens) + '</td>' +
      '<td class="num" title="' + L('会话日志只含已完成请求，无法统计失败率', 'Request logs only contain completed requests; failure rate is unavailable') + '">' +
        (m.success_rate === null || m.success_rate === undefined ? '<span class="is-nil">—</span>' : reqHit(m.success_rate)) + '</td>' +
      '<td class="num">' + (m.speed === null || m.speed === undefined ? '<span class="is-nil">—</span>' : '≈' + reqSpeed(m.speed)) + '</td>' +
      '<td class="num">' + (m.first_median_ms === null || m.first_median_ms === undefined ? '<span class="is-nil">—</span>' : '≈' + reqSecs(m.first_median_ms)) + '</td>' +
      '</tr>';
  }).join('') || '<tr><td colspan="7" class="req-empty">' + L('没有数据', 'No data') + '</td></tr>';
  return '<div class="card req-card"><div class="table-wrap"><table class="req-table"><thead><tr>' +
    '<th>' + nameTh + '</th>' +
    '<th class="num">' + L('请求数', 'Requests') + ' ↓</th>' +
    '<th class="num">' + L('成本', 'Cost') + '</th>' +
    '<th class="num">' + L('Tokens', 'Tokens') + '</th>' +
    '<th class="num">' + L('成功率', 'Success rate') + '</th>' +
    '<th class="num">' + L('速度', 'Speed') + '</th>' +
    '<th class="num">' + L('首字', 'TTFT') + '</th>' +
    '</tr></thead><tbody>' + body + '</tbody></table></div></div>';
}
function reqOpenDetail(i) {
  const r = ((REQ.data || {}).rows || [])[i];
  if (!r) return;
  REQ.detail = r; document.body.style.overflow = 'hidden'; renderRequests();
  const drawer = document.querySelector('.req-drawer');
  if (drawer) drawer.focus();
}
function reqCloseDetail() {
  REQ.detail = null; document.body.style.overflow = ''; renderRequests();
}
function reqOpenConvFromDetail() {
  const conv = REQ.detail && REQ.detail.conv;
  reqCloseDetail();
  if (conv) openConversation(conv);
}
function reqDetailRow(label, value, cls) {
  return '<div class="req-drow"><dt>' + label + '</dt><dd' + (cls ? ' class="' + cls + '"' : '') + '>' + value + '</dd></div>';
}
function reqDetailHtml(r) {
  const money = function (v) { return v === null || v === undefined ? '—' : '$' + Number(v).toFixed(4); };
  const num = function (v) { return Number(v || 0).toLocaleString('en-US'); };
  const basic = [
    reqDetailRow(L('时间', 'Time'), esc(reqFullTime(r.ts))),
    reqDetailRow(L('应用', 'App'), 'Antigravity'),
    reqDetailRow(L('供应商', 'Provider'), REQ_PROVIDER),
    reqDetailRow(L('模型', 'Model'), esc(r.model || '—'), 'mono'),
  ];
  if (r.account) {
    basic.push(reqDetailRow(L('账号（估算）', 'Account (est.)'), esc(r.account) +
      ' <span class="req-help" title="' + esc(REQ_ACCT_BODY) + '">?</span>'));
  }
  if (r.request_model && r.request_model !== r.model) {
    basic.push(reqDetailRow(L('请求模型', 'Requested model'), esc(r.request_model), 'mono'));
  }
  basic.push(reqDetailRow(L('请求 ID', 'Request ID'), esc(r.request_id || '—'), 'mono req-id'));
  const tokens = [
    reqDetailRow(L('新增输入', 'New input'), num(r.input)),
    reqDetailRow(L('输出', 'Output'), num(r.output)),
    reqDetailRow(L('缓存命中', 'Cache hit'), num(r.cached)),
    reqDetailRow(L('缓存写入', 'Cache write'), num(r.cache_write)),
  ];
  const costs = [
    reqDetailRow(L('新增输入', 'New input'), money(r.input_cost)),
    reqDetailRow(L('输出', 'Output'), money(r.output_cost)),
    reqDetailRow(L('缓存命中', 'Cache hit'), money(r.read_cost)),
    reqDetailRow(L('缓存写入', 'Cache write'), money(r.write_cost)),
    reqDetailRow(L('合计', 'Total'), esc(reqMoney(r.cost)), 'strong'),
  ];
  let speedText = '—';
  if (r.speed !== null && r.speed !== undefined) speedText = '≈' + reqSpeed(r.speed);
  else if ((r.output || 0) < 200) speedText = L('输出不足 200 token，不估速', 'Under 200 output tokens, not estimated');
  const perf = [
    reqDetailRow(L('速度', 'Speed'), speedText),
    reqDetailRow(L('首字', 'TTFT'), r.first === null || r.first === undefined ? '—' : '≈' + reqSecs(r.first),
      r.first === null || r.first === undefined ? 'mono nil' : 'mono'),
    reqDetailRow(L('总耗时', 'Duration'), r.total === null || r.total === undefined ? '—' : '≈' + reqSecs(r.total),
      r.total === null || r.total === undefined ? 'mono nil' : 'mono'),
  ];
  const sec = function (title, rows) {
    return '<section class="req-dsec"><h3>' + title + '</h3><dl class="req-dlist">' + rows.join('') + '</dl></section>';
  };
  return '<div class="req-drawer-bg" onclick="reqCloseDetail()"></div>' +
    '<aside class="req-drawer" tabindex="-1" role="dialog" aria-modal="true">' +
      '<div class="req-drawer-head"><div><div class="req-drawer-t">' + L('请求详情', 'Request details') + '</div>' +
        '<div class="req-drawer-sub">' + esc(r.model || '') + ' · ' + esc(reqFullTime(r.ts)) + '</div></div>' +
        '<button class="req-x" onclick="reqCloseDetail()" aria-label="' + L('关闭', 'Close') + '">✕</button></div>' +
      '<div class="req-drawer-body">' +
        sec(L('基本信息', 'Basics'), basic) + sec(L('Tokens', 'Tokens'), tokens) +
        sec(L('成本', 'Cost'), costs) + sec(L('性能', 'Performance'), perf) +
      '</div>' +
      '<div class="req-drawer-foot">' +
        '<button class="req-btn" onclick="reqCloseDetail()">' + L('关闭', 'Close') + '</button>' +
        '<button class="req-btn req-btn-primary" onclick="reqOpenConvFromDetail()">' + L('打开会话', 'Open conversation') + '</button>' +
      '</div>' +
    '</aside>';
}
function toggleReqCols(ev) {
  if (ev) ev.stopPropagation();
  const menu = $('#reqColMenu');
  if (menu) menu.classList.toggle('open');
}
function closeReqCols() {
  const menu = $('#reqColMenu');
  if (menu) menu.classList.remove('open');
}
document.addEventListener('click', function () { closeReqCols(); });
document.addEventListener('keydown', function (ev) {
  if (ev.key === 'Escape') {
    if (REQ.detail) reqCloseDetail();
    closeReqCols();
  }
});
function reqColMenuHtml() {
  const labels = reqColLabels();
  return REQ_COLS.map(function (c) {
    const id = c[0], locked = id === 'time';
    return '<label class="req-colitem' + (locked ? ' locked' : '') + '">' +
      '<input type="checkbox" ' + (reqColVisible(id) ? 'checked' : '') + (locked ? ' disabled' : '') +
      ' onchange="setReqCol(\'' + id + '\',this.checked)"> <span>' + labels[id][0] + '</span></label>';
  }).join('');
}
function renderRequests() {
  reqSyncText();
  if (!REQ.cols) REQ.cols = reqColsLoad();
  const d = REQ.data || { rows: [], stats: {}, model_stats: [], provider_stats: [], pages: 1, total: 0, model_options: [] };
  const total = d.total || 0;
  const cols = reqVisibleCols();
  const modelOpts = (d.model_options || []).map(function (m) {
    return '<option value="' + esc(m.id) + '"' + (REQ.model === m.id ? ' selected' : '') + '>' + esc(m.label) + '</option>';
  }).join('');
  const rangeOpts = [[1, L('今天', 'Today')], [7, L('近 7 天', 'Last 7 days')], [30, L('近 30 天', 'Last 30 days')], [0, L('全部', 'All time')]]
    .map(function (x) {
      return '<option value="' + x[0] + '"' + (REQ.days === x[0] ? ' selected' : '') + '>' + x[1] + '</option>';
    }).join('');
  const statusOpts = '<option value="">' + L('全部状态码', 'All status codes') + '</option>' +
    '<option value="200"' + (String(REQ.status) === '200' ? ' selected' : '') + '>200</option>';
  const accountOpts = (d.account_options || []).map(function (a) {
    return '<option value="' + esc(a.email) + '"' + (REQ.account === a.email ? ' selected' : '') + '>' +
      esc(a.email) + ' (' + Number(a.count || 0).toLocaleString('en-US') + ')</option>';
  }).join('');
  const rangeLabel = REQ.days === 0 ? L('全部时间', 'all time') : L('近 ' + REQ.days + ' 天', 'last ' + REQ.days + ' days');
  const stats = d.stats || {};
  const speedTxt = stats.avg_speed ? '≈' + Math.round(stats.avg_speed) + 'tok/s' : '—';
  const tabs = '<div class="req-tabs">' +
    reqTab('logs', L('请求日志', 'Request Logs'), total) +
    reqTab('providers', L('供应商', 'Providers'), (d.provider_stats || []).length) +
    reqTab('models', L('模型', 'Models'), (d.model_stats || []).length) +
    '</div>';
  let body = '';
  if (REQ.tab === 'providers') {
    body = reqStatsTable('provider', d.provider_stats);
  } else if (REQ.tab === 'models') {
    body = reqStatsTable('model', d.model_stats);
  } else {
    body = '<div class="req-bar">' +
        '<div class="req-bar-filters">' +
          '<select class="req-sel" onchange="REQ.model=this.value;REQ.page=1;loadRequests()">' +
            '<option value="">' + L('全部模型', 'All models') + '</option>' + modelOpts + '</select>' +
          '<select class="req-sel" onchange="REQ.days=+this.value;REQ.page=1;loadRequests()">' + rangeOpts + '</select>' +
          '<select class="req-sel" onchange="REQ.status=this.value;REQ.page=1;loadRequests()">' + statusOpts + '</select>' +
          ((d.account_options || []).length
            ? '<select class="req-sel" onchange="REQ.account=this.value;REQ.page=1;loadRequests()">' +
                '<option value="">' + L('全部账号', 'All accounts') + '</option>' + accountOpts + '</select>'
            : '') +
        '</div>' +
        '<div class="req-bar-right">' +
          '<span class="req-sum">' + esc(L('窗口 ' + rangeLabel, 'window ' + rangeLabel)) + '</span>' +
          '<span class="req-sum"><b>' + speedTxt + '</b> ' + L('已估速度', 'est. speed') + '</span>' +
          '<span class="req-sum"><b>' + reqHit(stats.avg_hit) + '</b> ' + L('命中率', 'hit rate') + '</span>' +
          '<div class="req-colpick">' +
            '<button class="req-btn" onclick="toggleReqCols(event)" aria-haspopup="true">' +
              '<span class="req-colicons">☰</span>' + L('显示的列', 'Columns') + '</button>' +
            '<div class="req-colmenu" id="reqColMenu">' + reqColMenuHtml() + '</div>' +
          '</div>' +
          '<button class="req-btn req-btn-primary" onclick="loadRequests(REQ.page)">' + L('刷新', 'Refresh') + '</button>' +
        '</div>' +
      '</div>' +
      (d.skipped_files
        ? '<div class="req-warn">' + L(
            '有 ' + d.skipped_files + ' 个会话文件无法解析（agy 数据格式可能已变化），已跳过；其余数据正常。',
            d.skipped_files + ' conversation file(s) could not be parsed (the agy data format may have changed) and were skipped; other data is unaffected.') +
          ' ' + L('建议更新 agy-switch 后重试。', 'Update agy-switch and retry.') + '</div>'
        : '') +
      '<div class="card req-card"><div class="table-wrap ' + (REQ.detail ? 'has-drawer' : '') + '">' +
        '<table class="req-table"><thead><tr>' + reqThead(cols) + '</tr></thead>' +
        '<tbody>' + reqLogRows(d, cols) + '</tbody></table>' +
        reqPager(d) + '</div>' +
      '</div>';
  }
  const y = window.scrollY;
  $('#page-requests').innerHTML =
    '<div class="am-dash-head">' +
      '<div><h1 class="am-page-title">' + L('请求日志', 'Request Logs') + '</h1>' +
        '<div class="am-page-sub">' + L('逐请求账本 · 来自 agy 会话日志 · 一条模型请求一行',
          'Per-request ledger · from the agy session log · one row per model request') + '</div></div>' +
    '</div>' + tabs + body +
    (REQ.tab === 'logs' ? '<div class="req-note">' + esc(REQ_NOTE) + '</div>' : '') +
    (REQ.detail ? reqDetailHtml(REQ.detail) : '');
  window.scrollTo(0, y);
}

/* ============================== 用量统计 ============================== */
const USAGE_RANGES = [
  { key: 'd1', label: '今日', days: 1 },
  { key: 'h24', label: '24 小时', days: 1, hours: 24 },
  { key: 'd7', label: '近 7 天', days: 7 },
  { key: 'd14', label: '近 14 天', days: 14 },
  { key: 'd30', label: '近 30 天', days: 30 },
  { key: 'd90', label: '近 90 天', days: 90 },
  { key: 'd180', label: '近 180 天', days: 180 },
  { key: 'd360', label: '近 360 天', days: 360 },
];
const USAGE = { key: 'd7', days: 7, hours: 0, allQuota: false, logAll: false };
let USAGE_TAB = 'overview';
function setUsageTab(t) {
  USAGE_TAB = (t === 'detail') ? 'detail' : 'overview';
  if (USAGE.data) renderUsage();
}
(function () {
  const m = /#\/usage\?([^#]*)/.exec(location.hash) || [];
  const q = new URLSearchParams(m[1] || '');
  const hours = Math.round(Number(q.get('hours') || 0));
  const rawDays = q.get('days');
  if (isFinite(hours) && hours > 0) {
    USAGE.key = 'h24'; USAGE.days = 1; USAGE.hours = Math.max(1, Math.min(24, hours));
    return;
  }
  if (String(rawDays || '').toLowerCase() === 'all') { USAGE.key = 'all'; USAGE.days = 0; return; }
  const n = rawDays ? Number(rawDays) : Number(window.__usageDays || 7);
  if (isFinite(n) && n > 0) {
    USAGE.days = Math.min(3650, Math.round(n));
    const hit = USAGE_RANGES.find(r => !r.hours && r.days === USAGE.days);
    USAGE.key = hit ? hit.key : 'd' + USAGE.days;
  }
})();
function fmtTokens(n) {
  n = Number(n || 0);
  const units = [[1e9, 'B'], [1e6, 'M'], [1e3, 'k']];
  for (const [div, unit] of units) {
    if (Math.abs(n) >= div) return (n / div).toFixed(2) + unit;
  }
  return String(Math.round(n));
}
function fmtDT(iso) {
  if (!iso) return '';
  const t = Date.parse(iso);
  if (!isFinite(t)) return String(iso).slice(0, 16);
  const d = new Date(t);
  const p = x => String(x).padStart(2, '0');
  return (d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
}
/* 额度条：剩余% 为主 + 紧凑倒计时（填充=剩余，绿≥50 黄≥20 红<20） */
function quotaUsedBar(b) {
  if (b.disabled) {
    return '<div class="ubar" title="' + esc(b.disabled_reason || '') + '">' +
      '<div class="uhead"><span class="uname">' + esc(b.label || b.short || b.id) + '</span>' +
      '<span class="uval t-amber">已停用</span>' +
      '<span class="ureset">' + esc(shortDisabled(b.disabled_reason)) + '</span></div>' +
      '<div class="utrack"><i class="c-amber" style="width:0%"></i></div></div>';
  }
  const remain = (b.remaining_pct === undefined) ? null : b.remaining_pct;
  const used = (b.used_pct === undefined) ? null : b.used_pct;
  const v = qParts(remain, used);
  const cd = b.reset_in || resetCompact(b.reset);
  const soon = cd === '即将重置';
  const title = (remain === null ? '额度未知'
      : '剩余 ' + remain.toFixed(1) + '% · 已用 ' + (used === null ? 100 - remain : used).toFixed(1) + '%') +
      (b.window_minutes ? ' · 窗口 ' + (b.window_minutes >= 10080 ? '每周' : b.window_minutes / 60 + ' 小时') : '') +
      (b.reset ? ' · ' + new Date(Date.parse(b.reset)).toLocaleString() : '');
  return '<div class="ubar" title="' + esc(title) + '">' +
    '<div class="uhead"><span class="uname">' + esc(b.label || b.short || b.id) + '</span>' +
    '<span class="uval t-' + v.cls + '">' + esc(v.text) + '</span>' +
    (b.burn_text ? '<span class="uburn" title="按最近几小时的消耗速度估算">≈' +
      esc(b.burn_text) + '后耗尽</span>' : '') +
    (cd ? '<span class="ureset' + (soon ? ' soon' : '') + '">' + esc(cd) + '后重置</span>' : '') + '</div>' +
    '<div class="utrack"><i class="c-' + v.cls + '" style="width:' + Math.max(0, Math.min(100, v.fill)) + '%"></i></div>' +
    '</div>';
}
function familyBlocksUsed(buckets) {
  const groups = [];
  const order = ['Gemini', 'Claude/GPT'];
  (buckets || []).forEach(b => {
    const fam = b.family || b.group || '其他';
    let g = groups.find(x => x.name === fam);
    if (!g) { g = { name: fam, items: [] }; groups.push(g); }
    g.items.push(b);
  });
  groups.sort((a, b) => {
    const ia = order.indexOf(a.name), ib = order.indexOf(b.name);
    return (ia < 0 ? 9 : ia) - (ib < 0 ? 9 : ib);
  });
  return groups.map(g => {
    const models = (g.items[0] && g.items[0].models) || [];
    const gdesc = (g.items[0] && g.items[0].group_description) || '';
    const sub = models.length ? models.join(', ') : (gdesc ? shortGroupNote(gdesc) : '');
    // Ultra：没有 5h 桶时不渲染空的 5 小时行
    return '<div class="fam"><div class="fl"><span class="dotm ' +
      (g.name === 'Gemini' ? 'emerald' : g.name === 'Claude/GPT' ? 'cyan' : 'rose') + '"></span>' +
      esc(g.name) + (sub ? '<span class="fmodels">' + esc(sub) + '</span>' : '') + '</div>' +
      g.items.map(b => quotaUsedBar(b)).join('') + '</div>';
  }).join('');
}
function burnSoon(a) {
  const list = ((a && a.quota_flat) || []).filter(b => b.burn_eta && b.burn_short);
  if (!list.length) return '';
  list.sort((x, y) => x.burn_eta - y.burn_eta);
  return list[0].burn_short;
}
function useBestAccount(btn) {
  const rec = STATE.data && STATE.data.recommend && STATE.data.recommend.overall;
  if (!rec) { toast('没有可用账号'); return; }
  toast('智能选号：' + rec.email + '（综合余量 ' + rec.score + '%）');
  switchTo(rec.id, btn);
}
function setUsageRange(key) {
  const r = USAGE_RANGES.find(x => x.key === key);
  if (!r) return;
  USAGE.key = r.key;
  USAGE.days = r.days;
  USAGE.hours = r.hours || 0;
  loadUsage();
}
async function loadUsage() {
  const pageEl = $('#page-usage');
  if (pageEl && !USAGE.data) pageEl.innerHTML = '<div class="card empty">正在加载用量统计…</div>';
  try {
    USAGE.data = await api('/api/usage?' + (USAGE.hours ? 'hours=' + USAGE.hours : 'days=' + (USAGE.days === 0 ? 'all' : USAGE.days)));
  } catch (e) {
    if (pageEl) pageEl.innerHTML = '<div class="card empty">加载失败：' + esc(e.message) +
      ' <button onclick="loadUsage()">重试</button></div>';
    return;
  }
  renderUsage();
}
function renderUsage() {
  const d = USAGE.data;
  if (!d) return;
  const ev = d.events || {};
  const t = d.totals || {};
  const tk = d.tokens || {};
  const tt = tk.totals || {};
  const hoursMode = !!tk.hours;
  const tdays = tk.days_data || {};
  const labels = tk.day_labels || [];
  const todayKey = labels.length ? labels[labels.length - 1] : '';
  const today = hoursMode
    ? (tk.today || { in: 0, cached: 0, out: 0, thoughts: 0, cost: 0 })
    : (tdays[todayKey] || {});
  const rangeName = hoursMode ? '近 24 小时'
    : (tk.all ? '全部' : (USAGE.days === 1 ? '今日' : '近 ' + USAGE.days + ' 天'));

  // ---- 趋势桶：31 天以上按月聚合，保留每日活跃点阵
  const monthlyChart = !hoursMode && labels.length > 30;
  const xlab = k => hoursMode ? String(k).slice(0, 2) : String(k).slice(-2);
  const chartRows = [];
  if (monthlyChart) {
    const byMonth = new Map();
    labels.forEach(k => {
      const v = tdays[k] || {};
      const key = k.slice(0, 7);
      let row = byMonth.get(key);
      if (!row) {
        row = { key, label: key.slice(5) + '月', in: 0, cached: 0, out: 0,
                thoughts: 0, cost: 0, models: {} };
        byMonth.set(key, row);
      }
      row.in += v.in || 0;
      row.cached += v.cached || 0;
      row.out += v.out || 0;
      row.thoughts += v.thoughts || 0;
      row.cost += v.cost || 0;
      Object.entries(v.models || {}).forEach(([model, mu]) => {
        const target = row.models[model] || (row.models[model] = { in: 0, cached: 0, out: 0, thoughts: 0 });
        target.in += mu.in || 0;
        target.cached += mu.cached || 0;
        target.out += mu.out || 0;
        target.thoughts += mu.thoughts || 0;
      });
    });
    chartRows.push(...byMonth.values());
  } else {
    labels.forEach(k => {
      const v = tdays[k] || {};
      chartRows.push({ key: k, label: xlab(k), in: v.in || 0, cached: v.cached || 0,
                       out: v.out || 0, thoughts: v.thoughts || 0, cost: v.cost || 0,
                       models: v.models || {} });
    });
  }
  const dayTotals = chartRows.map(v => (v.in || 0) + (v.cached || 0) + (v.out || 0) + (v.thoughts || 0));
  const maxDayTok = Math.max.apply(null, dayTotals.concat([1]));
  const chartWidth = monthlyChart ? 0 : labels.length * 22;
  const chartClass = monthlyChart ? 'chart-scroll monthly-chart' : 'chart-scroll';
  const chartStyle = chartWidth ? ' style="width:' + chartWidth + 'px"' : '';
  const tokBars = chartRows.map((v, i) => {
    const tot = dayTotals[i] || 0;
    const H = 92;
    const h = tot ? Math.max(3, Math.round(tot / maxDayTok * H)) : 0;
    const seg = (val, cls) => tot ? '<i class="' + cls + '" style="height:' +
      Math.max(1, Math.round(val / tot * h)) + 'px"></i>' : '';
    return '<div class="col" title="' + v.key + '：' + fmtTokens(tot) + ' token">' +
      '<div class="stack">' + seg(v.in, 'seg-in') + seg(v.cached, 'seg-cache') +
      seg((v.out || 0) + (v.thoughts || 0), 'seg-out') + '</div>' +
      '<b>' + esc(v.label) + '</b></div>';
  }).join('');

  // ---- 24 小时热力
  const hours = tk.hour_totals || new Array(24).fill(0);
  const maxHour = Math.max.apply(null, hours.concat([1]));
  const heat = hours.map((v, i) =>
    '<div class="hcell" title="' + i + ' 点：' + fmtTokens(v) + ' token" style="opacity:' +
    (v ? (0.18 + 0.82 * v / maxHour).toFixed(2) : 0.06) + '"></div>').join('');

  // ---- 模型明细
  const modelRows = (tk.models || []).slice(0, 12).map(m => {
    const totIn = (m.in || 0) + (m.cached || 0);
    const hit = totIn ? (m.cached / totIn * 100) : 0;
    return '<tr><td title="' + esc(m.model || '') + '">' +
      esc((tk.model_labels || {})[m.model] || m.model || 'unknown') + '</td>' +
      '<td class="mono">' + (m.runs || 0) + '</td>' +
      '<td class="mono">' + fmtTokens(m.in) + '</td>' +
      '<td class="mono">' + fmtTokens(m.cached) + '</td>' +
      '<td class="mono">' + fmtTokens(m.out) + '</td>' +
      '<td class="mono">' + fmtTokens(m.thoughts) + '</td>' +
      '<td class="mono ' + (hit >= 80 ? 't-emerald' : hit >= 50 ? 't-amber' : 't-rose') + '">' +
        hit.toFixed(0) + '%</td>' +
      '<td class="mono t-cyan">$' + (m.cost || 0).toFixed(2) + '</td></tr>';
  }).join('');

  const perfRows = (ev.performance || []).slice(0, 12).map(p =>
    '<tr><td title="' + esc(p.model) + '">' + esc((tk.model_labels || {})[p.model] || p.model) + '</td>' +
    '<td class="mono">' + (p.samples || 0) + '</td>' +
    '<td class="mono">' + (p.p50_tps == null ? '—' : Math.round(p.p50_tps)) + '</td>' +
    '<td class="mono">' + (p.p95_tps == null ? '—' : Math.round(p.p95_tps)) + '</td>' +
    '<td class="mono">' + (p.p50_seconds == null ? '—' : p.p50_seconds.toFixed(1) + 's') + '</td></tr>').join('');

  // ---- 项目排行
  const projList = tk.projects || [];
  const projTotal = projList.reduce((a, p) => a + (p.tokens || 0), 0) || 1;
  const projRows = projList.slice(0, 10).map(p =>
    '<tr><td title="' + esc(p.path || '') + '">' + esc(p.name || '—') + '</td>' +
    '<td class="mono">' + (p.runs || 0) + '</td>' +
    '<td class="mono">' + fmtTokens(p.tokens) + '</td>' +
    '<td class="mono">' + ((p.tokens || 0) / projTotal * 100).toFixed(1) + '%</td>' +
    '<td class="mono t-cyan">$' + (p.cost || 0).toFixed(2) + '</td></tr>').join('');

  // ---- 成本趋势（与 token 趋势同桶）
  const costVals = chartRows.map(v => v.cost || 0);
  const maxCost = Math.max.apply(null, costVals.concat([1]));
  const showCostLabel = chartRows.length <= 14;
  const costBars = chartRows.map((v, i) => {
    const value = costVals[i] || 0;
    return '<div class="col" title="' + v.key + '：$' + value.toFixed(2) + '">' +
      '<b class="cv">' + (showCostLabel ? (value >= 100 ? '$' + Math.round(value) : value >= 1 ? '$' + value.toFixed(0) : '') : '') + '</b>' +
      '<i style="height:' + Math.max(2, Math.round(value / maxCost * 74)) + 'px"></i>' +
      '<b>' + esc(v.label) + '</b></div>';
  }).join('');

  // ---- 逐请求明细（用量页「明细」用）
  const evRowArr = (ev.rows || []).map(r =>
    '<tr><td class="mono">' + esc(r.time) + '</td>' +
    '<td title="' + esc(r.model || '') + '">' + esc(r.model_label || r.model || '') + '</td>' +
    '<td class="mono t-cyan">$' + (r.cost || 0).toFixed(4) + '</td>' +
    '<td class="mono">' + (r.input || 0).toLocaleString() + '</td>' +
    '<td class="mono">' + (r.output || 0).toLocaleString() + '</td>' +
    '<td class="mono">' + fmtTokens(r.cached) + '</td>' +
    '<td class="mono muted">—</td>' +
    '<td class="mono ' + ((r.hit_rate || 0) >= 90 ? 't-emerald' : (r.hit_rate || 0) >= 60 ? 't-amber' : 't-rose') + '">' +
      (r.hit_rate === null || r.hit_rate === undefined ? '—' : r.hit_rate.toFixed(1) + '%') + '</td>' +
    '<td class="mono">' + (r.speed ? '≈' + r.speed + ' tok/s' : '—') + '</td>' +
    '<td class="mono">' + (r.gap ? '≈' + r.gap + 's' : '—') + '</td>' +
    '<td class="mono">' + (r.dur ? '≈' + r.dur + 's' : '—') + '</td></tr>');
  const evRows = evRowArr.slice(0, 30).join('');

  // ---- 额度（tokdash 显示模型：已用% + 剩余 + 重置）
  const maxUsed = a => Math.max.apply(null, (a.buckets || [])
    .map(b => b.used_pct === null || b.used_pct === undefined ? -1 : b.used_pct).concat([-1]));
  let quotaAccs = (d.accounts || []).filter(a => (a.buckets || []).length);
  quotaAccs.sort((x, y) => maxUsed(y) - maxUsed(x));
  const withUsage = quotaAccs.filter(a => maxUsed(a) >= 1);
  const shownAccs = USAGE.allQuota ? quotaAccs : (withUsage.length ? withUsage : quotaAccs);
  const hiddenCount = quotaAccs.length - shownAccs.length;
  const quotaAccounts = shownAccs.map(a =>
    '<div class="qacct"><div class="qacct-h"><span class="em">' + esc(a.email) + '</span>' +
    '<span class="tag ' + (a.quota_error ? 'bad' : 'info') + '">' + esc(a.plan || '未知套餐') + '</span></div>' +
    familyBlocksUsed(a.buckets) + '</div>').join('');

  // ---- 账号调用表
  const callRows = (d.accounts || []).map(a => {
    const hm = a.history || {};
    const pick = ['gemini-5h', 'gemini-weekly', '3p-5h', '3p-weekly'].filter(id => hm[id] && hm[id].length > 1)[0];
    const points = pick ? hm[pick] : null;
    return '<tr><td class="wraptd"><div style="font-weight:600">' + esc(a.email) + '</div>' +
      '<div class="muted" style="font-size:11px">' + esc(a.plan || '') + '</div></td>' +
      '<td class="mono">' + a.today + '</td><td class="mono">' + a.window + '</td>' +
      '<td class="mono">' + a.sessions + '</td>' +
      '<td class="muted">' + esc(a.last_call_text) + '</td>' +
      '<td style="min-width:140px">' + sparkline(points, 128, 28) + '</td></tr>';
  }).join('');

  const hitRate = tk.cache_hit_rate;
  const unitCost = tk.total_tokens ? (tt.cost || 0) / tk.total_tokens * 1e6 : 0;
  // ---- 模型生态占比（Top 5）
  const mlabels = tk.model_labels || {};
  const allModels = tk.models || [];
  const allTok = allModels.reduce((x, m) => x + (m.in || 0) + (m.cached || 0) + (m.out || 0) + (m.thoughts || 0), 0);
  const modelShare = allModels.slice(0, 5).map(m => {
    const tok = (m.in || 0) + (m.cached || 0) + (m.out || 0) + (m.thoughts || 0);
    const p = allTok ? tok / allTok * 100 : 0;
    return '<div class="mrow"><span class="mnm" title="' + esc(m.model || '') + '">' +
      esc(mlabels[m.model] || m.model || 'unknown') + '</span>' +
      '<span class="mtr"><i style="width:' + p.toFixed(1) + '%"></i></span>' +
      '<b>' + p.toFixed(1) + '%</b><span class="mcost">$' + (m.cost || 0).toFixed(2) + '</span></div>';
  }).join('') || '<div class="empty">暂无模型数据</div>';
  // ---- 分模型吞吐（Top 3，与趋势桶同粒度）
  const top3 = allModels.slice(0, 3).map(m => m.model);
  const segCls = ['seg-in', 'seg-cache', 'seg-out'];
  const modelStack = chartRows.length <= 31 ? chartRows.map(row => {
    const dm = row.models || {};
    const vals = top3.map(mm => {
      const v = dm[mm] || {};
      return (v.in || 0) + (v.cached || 0) + (v.out || 0) + (v.thoughts || 0);
    });
    const tot = vals.reduce((x, y) => x + y, 0);
    const h = tot ? Math.max(3, Math.round(tot / maxDayTok * 92)) : 0;
    return '<div class="col" title="' + row.key + '：' + fmtTokens(tot) + ' token"><div class="stack">' +
      vals.map((v, i) => v ? '<i class="' + segCls[i] + '" style="height:' +
        Math.max(1, Math.round(v / tot * h)) + 'px"></i>' : '').join('') +
      '</div><b>' + esc(row.label) + '</b></div>';
  }).join('') : '';
  const modelLegend = top3.map((mm, i) =>
    '<span class="lg"><i class="' + segCls[i] + '"></i>' + esc(mlabels[mm] || mm) + '</span>').join('');
  const todayOnly = USAGE.days === 1 && !hoursMode;
  const shareCard = '<div class="card"><h2>模型生态占比 <span class="sub">Top 5 · 按 token</span></h2>' +
    modelShare +
    '<div class="legend-row"><span class="muted">合计 $' + (tt.cost || 0).toFixed(2) +
    ' · 缓存节省 $' + (tt.saved || 0).toFixed(2) + '</span></div></div>';
  const thrCard = '<div class="card"><h2>分模型 Token 吞吐 <span class="sub">Top 3 · ' +
    (monthlyChart ? '按月' : hoursMode ? '按小时' : '按天') + '</span></h2>' +
    (modelStack
      ? '<div class="' + chartClass + '"><div class="tokbars"' + chartStyle + '>' + modelStack + '</div></div><div class="legend-row">' + modelLegend + '</div>'
      : '<div class="empty">当前区间过长（' + labels.length + ' 天），切到近 7 / 30 天查看</div>') +
    '</div>';
  // ---- 13 周活跃点阵
  let heat13 = '';
  if (!hoursMode && labels.length > 30) {
    const vals = labels.map(k => {
      const v = tdays[k] || {};
      return (v.in || 0) + (v.cached || 0) + (v.out || 0) + (v.thoughts || 0);
    });
    const maxV = Math.max.apply(null, vals.concat([1]));
    const maxLg = Math.log10(1 + maxV);
    const lvl = v => v === 0 ? 0 : Math.min(4, Math.max(1, Math.ceil(Math.log10(1 + v) / maxLg * 4)));
    const firstDow = labels.length ? (new Date(labels[0] + 'T00:00:00').getDay() + 6) % 7 : 0;
    const cells = labels.map((k, i) => {
      const idx = i + firstDow;
      return '<div class="hcell13 lv' + lvl(vals[i]) + '" style="grid-column:' + (Math.floor(idx / 7) + 1) +
        ';grid-row:' + (idx % 7 + 1) + '" title="' + k + '：' + fmtTokens(vals[i]) + ' token"></div>';
    }).join('');
    const weeks = Math.ceil((labels.length + firstDow) / 7);
    const activeDays = vals.filter(v => v > 0).length;
    heat13 = '<div class="card" style="margin-top:14px">' +
      '<h2>' + (labels.length <= 98 ? '13 周活跃点阵' : '活跃点阵') +
        ' <span class="sub">近 ' + labels.length + ' 天 · 活跃 ' + activeDays + ' 天</span></h2>' +
      '<div class="heat13" style="--weeks:' + weeks + '">' + cells + '</div>' +
      '<div class="legend-row"><span class="muted">少</span>' +
        '<span class="hcell13 lv0"></span><span class="hcell13 lv1"></span><span class="hcell13 lv2"></span>' +
        '<span class="hcell13 lv3"></span><span class="hcell13 lv4"></span>' +
        '<span class="muted">多</span><span class="muted" style="margin-left:auto">首次统计约 1 秒，之后走磁盘缓存</span></div></div>';
  }
  const usageStat = (iconName, tone, val, label, sub, subOk) =>
    '<div class="am-stat">' +
      '<div class="am-stat-top"><span class="am-stat-ico ' + tone + '">' + icon(iconName) + '</span></div>' +
      '<div class="am-stat-val">' + val + '</div>' +
      '<div class="am-stat-label">' + label + '</div>' +
      (sub ? '<div class="am-stat-sub ' + (subOk ? 'ok' : '') + '">' + sub + '</div>' : '') +
    '</div>';
  const tabBar = '<div class="seg" style="margin:0 0 14px">' +
    [['overview', '概览'], ['detail', '明细']].map(p =>
      '<button class="seg-btn' + (USAGE_TAB === p[0] ? ' on' : '') +
      '" onclick="setUsageTab(\'' + p[0] + '\')">' + p[1] + '</button>').join('') + '</div>';
  const rangeSeg = USAGE_RANGES.map(r =>
    '<button class="seg-btn' + (USAGE.key === r.key ? ' on' : '') + '" onclick="setUsageRange(\'' + r.key + '\')">' +
    r.label + '</button>').join('');
  $('#page-usage').innerHTML =
    '<div class="am-dash-head">' +
      '<div><h1 class="am-page-title">用量统计</h1>' +
      '<div class="am-page-sub">来自 agy 会话库 gen_metadata · 成本按公开 API 单价估算，订阅账号实际不按 token 计费</div></div>' +
      '<div class="am-head-actions"><span class="seg">' + rangeSeg + '</span>' +
      '<button class="am-btn-primary" onclick="loadUsage()">刷新</button></div>' +
    '</div>' +
    tabBar +
    '<div class="am-stat-row cols-4">' +
      (todayOnly ? usageStat('activity', 'blue', fmtTokens((today.in || 0) + (today.cached || 0) + (today.out || 0) + (today.thoughts || 0)),
        '今日 Token', '输入 ' + fmtTokens(today.in) +
        ' · 缓存 ' + fmtTokens(today.cached) + ' · 输出 ' + fmtTokens(today.out)) : '') +
      (todayOnly ? '' : usageStat('gauge', 'cyan', fmtTokens(tk.total_tokens), (tk.all ? '全部' : rangeName) + ' Token',
        '生成 ' + (tt.runs || 0).toLocaleString() + ' 次 · $' + unitCost.toFixed(2) + ' / 1M')) +
      usageStat('sparkles', (hitRate && hitRate >= 80) ? 'green' : 'amber',
        hitRate === null || hitRate === undefined ? '—' : hitRate.toFixed(1) + '%',
        '缓存命中率', '缓存读 ' + fmtTokens(tt.cached) + ' / 输入 ' + fmtTokens(tt.in), hitRate >= 80) +
      usageStat('terminal', 'amber', '$' + (tt.cost || 0).toFixed(2), '估算成本',
        (todayOnly ? '今日 $' + (today.cost || 0).toFixed(2) + ' · ' : '') + '按 API 单价') +
      usageStat('download', 'green', '$' + (tt.saved || 0).toFixed(2), '缓存节省',
        '缓存读按更低价计 · 命中 ' + (hitRate === null || hitRate === undefined ? '—' : hitRate.toFixed(1) + '%'), true) +
    '</div>' +
    (USAGE_TAB === 'overview' ? (
    ((USAGE.days === 1 && !hoursMode) ? '' : '<div class="grid two" style="margin-top:14px">' +
      '<div class="card"><h2>' + (monthlyChart ? '按月 token' : hoursMode ? '按小时 token' : '按日 token') + ' <span class="sub">' +
        (hoursMode ? '近 24 小时 · ' + labels.length + ' 个小时' : (tk.all ? '全部 ' + labels.length + ' 天' : '近 ' + (tk.days || USAGE.days) + ' 天')) + '</span></h2>' +
        '<div class="' + chartClass + '"><div class="tokbars"' + chartStyle + '>' + (tokBars || '<div class="empty">暂无数据</div>') + '</div></div>' +
        '<div class="legend-row"><span class="lg"><i class="seg-in"></i>输入</span>' +
        '<span class="lg"><i class="seg-cache"></i>缓存读</span>' +
        '<span class="lg"><i class="seg-out"></i>输出+思考</span>' +
        '<span class="muted" style="margin-left:auto">峰值 ' + fmtTokens(maxDayTok) + '</span></div></div>' +
      '<div class="card"><h2>成本 · ' + (monthlyChart ? '按月' : hoursMode ? '按小时' : '按天') + ' <span class="sub">按公开 API 价估算</span></h2>' +
        '<div class="' + chartClass + '"><div class="bars"' + chartStyle + '>' + (costBars || '<div class="empty">暂无数据</div>') + '</div></div>' +
        '<div class="legend-row"><span class="muted">峰值 $' + maxCost.toFixed(2) + '</span>' +
        '<span class="muted" style="margin-left:auto">' +
        (tk.all ? '全部' : (hoursMode ? '24 小时' : USAGE.days + ' 天')) + '合计 $' +
        costVals.reduce((a, b) => a + b, 0).toFixed(2) + '</span></div></div>') +
    '</div>' +
    (hoursMode ? '' : '<div class="grid" style="margin-top:14px"><div class="card">' +
      '<h2>24 小时分布 <span class="sub">全部模型</span></h2>' +
      '<div class="heat">' + heat + '</div>' +
      '<div class="heat-x"><span>0 时</span><span>6 时</span><span>12 时</span><span>18 时</span><span>23 时</span></div>' +
      '<div class="notice">' + esc(tk.note || '') + '</div></div></div>') +
    '<div class="' + (todayOnly ? 'grid' : 'grid two') + '" style="margin-top:14px">' +
      shareCard + (todayOnly ? '' : thrCard) +
    '</div>' + heat13
    ) : '') +
    (USAGE_TAB === 'detail' ? (
    '<div class="card" style="margin-top:14px;padding:4px 0 0">' +
      '<div class="cardhead"><h2 style="margin:12px 14px 6px">模型明细 <span class="sub">真实 token 计数</span></h2></div>' +
      '<div class="table-wrap"><table><thead><tr><th>模型</th><th>生成</th><th>输入</th><th>缓存读</th><th>输出</th><th>思考</th><th>命中</th><th>估算</th></tr></thead>' +
      '<tbody>' + (modelRows || '<tr><td colspan="8" class="empty">暂无 token 记录</td></tr>') + '</tbody></table></div></div>' +
    '<div class="card" style="margin-top:14px;padding:4px 0 0">' +
      '<div class="cardhead"><h2 style="margin:12px 14px 6px">模型性能 <span class="sub">最近最多 200 条样本 · 估算</span></h2></div>' +
      '<div class="table-wrap"><table><thead><tr><th>模型</th><th>样本</th><th>p50 tok/s</th><th>p95 tok/s</th><th>p50 耗时</th></tr></thead>' +
      '<tbody>' + (perfRows || '<tr><td colspan="5" class="empty">暂无性能样本</td></tr>') + '</tbody></table></div></div>' +
    (projRows ? '<div class="card" style="margin-top:14px;padding:4px 0 0">' +
      '<div class="cardhead"><h2 style="margin:12px 14px 6px">项目排行 <span class="sub">按工作区聚合</span></h2></div>' +
      '<div class="table-wrap"><table><thead><tr><th>项目</th><th>生成</th><th>Token</th><th>占比</th><th>估算</th></tr></thead>' +
      '<tbody>' + projRows + '</tbody></table></div></div>' : '') +
    '<div class="card" style="margin-top:14px"><div class="notice">'
      + '逐条调用与失败排查在 <a href="#/requests" style="color:var(--cyan)">请求日志</a>；'
      + '每个账号的额度在 <a href="#/accounts" style="color:var(--cyan)">账号</a>。</div></div>'
    ) : '');
}

/* ============================== 设置 ============================== */
let SETTINGS_TAB = (window.__settingsTab === 'account' || window.__settingsTab === 'advanced' ||
  window.__settingsTab === 'about') ? window.__settingsTab : 'general';
function setSettingsTab(t) { SETTINGS_TAB = t; renderSettings(); }
function renderSettings() {
  const st = STATE.data;
  if (!st) return;
  const cfg = st.settings || {};
  // 额度阈值触发是「额度耗尽自动切号」的附加条件：总开关关闭时该开关不生效。
  const quotaInert = !!cfg.auto_switch_quota && !cfg.auto_switch;
  const live = st.live || {};
  const daemon = st.daemon || {};
  const row = (title, desc, ctrl) =>
    '<div class="set-row"><div class="set-txt"><div class="t">' + title + '</div>' +
    (desc ? '<div class="d">' + desc + '</div>' : '') + '</div><div class="set-ctrl">' + ctrl + '</div></div>';
  const toggle = (key, label) => '<button type="button" class="toggle' + (cfg[key] ? ' on' : '') +
    '" role="switch" aria-checked="' + (cfg[key] ? 'true' : 'false') + '" aria-label="' + esc(label) +
    '" data-key="' + key + '" onclick="toggleSetting(this)"></button>';
  const tabs = [['general', '通用'], ['account', '账号'], ['advanced', '高级'], ['about', '关于']]
    .map(p => '<button class="seg-btn' + (SETTINGS_TAB === p[0] ? ' on' : '') +
      '" onclick="setSettingsTab(\'' + p[0] + '\')">' + p[1] + '</button>').join('');

  let body = '';
  if (SETTINGS_TAB === 'general') {
    body =
      '<div class="am-panel"><div class="am-panel-h">' + icon('gauge') + '<span>运行环境</span>' +
        '<span class="sub-inline">只读</span></div>' +
        row('语言', '界面与 CLI 默认语言', '<select onchange="setLanguage(this.value)"><option value="zh"' + (cfg.language !== 'en' ? ' selected' : '') + '>中文</option><option value="en"' + (cfg.language === 'en' ? ' selected' : '') + '>English</option></select>') +
        row('agy 版本', 'Antigravity CLI 主程序版本', '<b class="mono">' + esc(st.agy_version) + '</b>') +
        row('agy-switch 版本', '本工具（精简版）版本', '<b class="mono">v' + esc(st.lite_version) + '</b>') +
        row('凭据存储', 'agy 的登录凭据所在位置', '<span>' + trText('文件') + (UI_LANG === 'en' ? ' (' : '（') + esc(st.storage || trText('WSL 检测')) + (UI_LANG === 'en' ? ')' : '）') + '</span>') +
        row('当前登录', 'agy 正在使用的账号', '<span>' + esc(live.email || '未登录') + '<span class="muted"> · ' + esc(live.expires_text || '') + '</span></span>') +
        row('access token', '当前凭据的令牌指纹', '<span class="mono">' + esc(live.token_hint || '—') + '</span>') +
        row('运行中会话', '进程内缓存旧凭据，切换后需重启', '<b>' + (st.running_count || 0) + '</b> 个') +
        row('调用日志', '解析自 agy 运行日志', (st.calls ? st.calls.files : 0) + ' 份 · 最近 ' + esc((st.calls || {}).last_text || '无')) +
      '</div>' +
      '<div class="am-panel" style="margin-top:12px"><div class="am-panel-h">' + icon('terminal') + '<span>维护操作</span></div>' +
        row('刷新全部额度', '重新向 Google 拉取 5h / 周配额', '<button class="am-btn-ghost" onclick="refreshQuota(this)">立即刷新</button>') +
        row('系统通知', '切号完成 / 配额不足 / 切换被旧会话撤销时弹 Windows 通知', toggle('notify', '系统通知')) +
        row('重启 agy 会话', '原地重启：herdr/tmux 在同一个 pane 里续接；裸终端才开新窗口', '<button class="am-btn-ghost warn" onclick="openRestartPicker(this)">重启 (' + (st.running_count || 0) + ')</button>') +
        row('清空额度快照', '删除本地 quota_history.jsonl（用量趋势重置）', '<button class="am-btn-ghost danger" onclick="clearHistory(this)">清空</button>') +
        row('重新扫描日志', '清空解析缓存，重新统计请求日志', '<button class="am-btn-ghost" onclick="reloadAll(this)">重新扫描</button>') +
      '</div>';
  } else if (SETTINGS_TAB === 'account') {
    body =
      '<div class="am-panel"><div class="am-panel-h">' + icon('users') + '<span>账号设置</span>' +
        '<span class="sub-inline">修改立即生效，无需保存</span></div>' +
        row('同步写入系统钥匙串', '与 Antigravity-Manager 行为一致；WSL 下 agy 读文件，写钥匙串无副作用', toggle('keyring', '同步写入系统钥匙串')) +
        row('同时写 IDE / 语言服务兼容凭据', 'jetski-standalone / oauth_creds.json / google_accounts.json', toggle('full_sync', '同时写 IDE / 语言服务兼容凭据')) +
        row('切换后自动结束旧 agy 会话', '让新账号立刻生效（会中断正在跑的会话）', toggle('restart_after_switch', '切换后自动结束旧 agy 会话')) +
        row('额度耗尽自动切号', '盯 agy 日志：429 时自动切到余量最多的号（只重启 tmux/herdr 会话）', toggle('auto_switch', '额度耗尽自动切号')) +
        row('额度阈值触发', '日志没等到 429 时，5H 额度低于阈值也自动切（与日志触发共用策略）' +
            (quotaInert ? '<span class="dep">' + L('未生效：需先开启「额度耗尽自动切号」', 'Inactive: enable “Auto-switch when quota depletes” first') + '</span>' : ''),
            toggle('auto_switch_quota', '额度阈值触发') +
            (quotaInert ? '<span class="badge">' + L('未生效', 'Inactive') + '</span>' : '')) +
        row('触发阈值', '5H 剩余低于此比例时触发；0% 表示完全耗尽', '<input type="number" min="0" max="50" step="1" value="' + Math.round((cfg.auto_switch_threshold || 0) * 100) + '" onchange="saveSetting(\'auto_switch_threshold\', Number(this.value)/100, this)">') +
        row('选号策略', '最佳余量 / 账号优先级 / 按优先级轮换候选', '<select onchange="saveSetting(\'auto_switch_strategy\', this.value, this)">' +
          [['best', '最佳余量'], ['priority', '优先级优先'], ['round_robin', '优先级轮换']].map(p => '<option value="' + p[0] + '"' + (cfg.auto_switch_strategy === p[0] ? ' selected' : '') + '>' + p[1] + '</option>').join('') + '</select>') +
        row('冷却时间', '两次自动切换的最小间隔（秒）', '<input type="number" min="30" max="7200" step="30" value="' + (cfg.auto_switch_cooldown || 600) + '" onchange="saveSetting(\'auto_switch_cooldown\', Number(this.value), this)">') +
        row('连续切换上限', '仍无额度时停止自动切换（次）', '<input type="number" min="1" max="20" step="1" value="' + (cfg.auto_switch_max_hops || 3) + '" onchange="saveSetting(\'auto_switch_max_hops\', Number(this.value), this)">') +
        row('周额度保留', '候选账号周额度低于此比例时不切（%）', '<input type="number" min="0" max="50" step="1" value="' + Math.round((cfg.auto_switch_reserve || 0) * 100) + '" onchange="saveSetting(\'auto_switch_reserve\', Number(this.value)/100, this)">') +
        row('仅空闲时切换', 'agy 近期仍有日志输出时等待，避免中断当前回合', toggle('auto_switch_idle_only', '仅空闲时切换')) +
        row('空闲判定窗口', '最近多少秒没有 agy 日志输出才算空闲（秒）', '<input type="number" min="10" max="1800" step="10" value="' + (cfg.auto_switch_idle_seconds || 120) + '" onchange="saveSetting(\'auto_switch_idle_seconds\', Number(this.value), this)">') +
      '</div>' +
      '<div class="am-panel" style="margin-top:12px"><div class="am-panel-h">' + icon('swap') + '<span>账号库</span></div>' +
        row('账号数量', '已收进本地账号库的账号', '<b>' + ((st.accounts || []).length) + '</b> 个') +
        row('当前活跃账号', '切换/登录时记录的活跃账号', '<span>' + esc((st.active && (st.accounts || []).find(a => a.id === st.active) || {}).email || live.email || '—') + '</span>') +
        row('导出账号库', '导出 JSON（含凭据，注意保管）', '<button class="am-btn-ghost" onclick="exportAccounts()">导出</button>') +
      '</div>';
  } else if (SETTINGS_TAB === 'advanced') {
    body =
      '<div class="am-panel"><div class="am-panel-h">' + icon('terminal') + '<span>后台服务与对话</span>' +
        '<span class="sub-inline">agy 的账号缓存 / 重启边界</span></div>' +
        row('remote-control 守护进程', 'systemd <span class="mono">' + esc(daemon.unit_state || 'inactive') + '</span> · 检查于 ' + esc(daemon.checked_text || '—'),
            (daemon.active ? '<b style="color:var(--amber)">运行中</b>' : '<span class="muted">未运行</span>')) +
        row('当前 agy 会话', '每个会话在进程内缓存旧账号', (st.running_count || 0) + ' 个') +
        row('重启 agy 后台守护进程', 'stop + start remote-control daemon，让它重新读取当前凭据', '<button class="am-btn-ghost warn" onclick="restartDaemon(this)"' +
            (daemon.active ? '' : ' disabled title="守护进程未运行"') + '>' + (daemon.active ? '重启守护进程' : '未运行') + '</button>') +
        row('一条命令切换并续接', '切号 → 当前终端直接续接最近对话（不再结束任何会话）', '<button class="am-btn-ghost" onclick="copyCmd(\'agy-switch use &lt;序号|邮箱&gt;\')">复制命令</button>') +
        row('tmux 模式', '把 agy 跑进 tmux 后，切号 + --restart 在同一窗口重启并续接', '<button class="am-btn-ghost" onclick="copyCmd(\'agy-switch tmux\')">复制命令</button>') +
        row('列出本地对话', '查看 conversation_summaries.db 里的历史会话与完整 ID', '<button class="am-btn-ghost" onclick="showConversations()">查看对话</button>') +
      '</div>' +
      '<div class="am-panel" style="margin-top:12px"><div class="am-panel-h">' + icon('users') + '<span>并行实例</span>' +
        '<span class="sub-inline">独立登录与历史，共享 MCP / Skills</span></div><div id="profilesPanel" class="empty">正在加载并行实例…</div></div>' +
      '<div class="am-panel" style="margin-top:12px"><div class="am-panel-h">' + icon('info') + '<span>常用命令</span></div>' +
        '<div class="code mono" style="padding:12px 14px">agy-switch status<br>agy-switch conversations<br>agy-switch switch &lt;' + trText('序号|邮箱') + '&gt; --restart -c<br>agy-switch ls --no-quota<br>agy-switch serve --open</div>' +
      '</div>';
  } else {
    body =
      '<div class="am-panel"><div class="am-panel-h">' + icon('info') + '<span>关于 agy-switch</span></div>' +
        '<div class="notice" style="margin-top:0">只保留切号与用量相关能力：<b>仪表盘 / 账号 / 请求日志 / 用量统计 / 设置</b>；' +
        '反代（proxy）、中转站（apikey.fun）、User Tokens、安全风控等模块全部不移植。</div>' +
        '<div class="notice">视觉与信息结构参考 Antigravity-Manager（CC BY-NC-SA 4.0）；本工具以 CC BY-NC-SA 4.0 发布，非商业使用。' +
        '请求日志/用量统计改用本机 agy 日志、会话库与额度快照 —— agy 本地不记录 token 计数，所以统计维度是「逐条调用审计 + token 账本 + 额度消耗」。</div>' +
        row('agy 版本', '', '<span class="mono">' + esc(st.agy_version) + '</span>') +
        row('agy-switch 版本', '精简版', '<span class="mono">v' + esc(st.lite_version) + '</span>') +
        row('检查更新', 'GitHub Releases 最新版本（不自动升级）',
            '<button class="am-btn-ghost" onclick="checkUpdate(this)">检查</button>' +
            '<span id="updStatus" class="upd-status"></span>') +
        row('项目地址', 'GitHub（开源仓库）', '<a class="am-btn-ghost" href="https://github.com/kamanager2012/agy-switch" target="_blank" rel="noopener">打开</a>') +
        row('开源协议', 'CC BY-NC-SA 4.0', '<span>非商业 · 署名 · 相同方式共享</span>') +
      '</div>';
  }

  $('#page-settings').innerHTML =
    '<div class="am-dash-head">' +
      '<div><h1 class="am-page-title">设置</h1>' +
      '<div class="am-page-sub">修改即时保存 · 只有「关于」与版本信息是只读的</div></div>' +
      '<div class="am-head-actions"><span class="seg">' + tabs + '</span></div>' +
    '</div>' + body;
  if (SETTINGS_TAB === 'advanced') loadProfilesPanel();
}
async function loadProfilesPanel() {
  const panel = $('#profilesPanel');
  if (!panel) return;
  try {
    const r = await api('/api/profiles');
    const rows = r.profiles || [];
    panel.innerHTML = rows.length ? rows.map(p => {
      const running = p.status === 'running';
      return '<div class="set-row"><div class="set-txt"><div class="t">' + esc(p.label) +
        ' <span class="tag ' + (running ? 'ok' : '') + '">' + (running ? '运行中' : '已停止') + '</span></div>' +
        '<div class="d">' + esc(p.config_mode === 'cloned' ? '独立配置' : '共享配置') +
        (p.pid ? ' · PID ' + p.pid : '') + '</div></div><div class="set-ctrl">' +
        '<button class="am-btn-ghost" data-account="' + esc(p.account_id || p.profile_id) + '" data-action="' + (running ? 'stop' : 'start') + '" onclick="profileAction(this)">' + (running ? '停止' : '启动') + '</button>' +
        (!running ? '<button class="am-btn-ghost" data-account="' + esc(p.account_id || p.profile_id) + '" data-action="clone" onclick="profileAction(this)">克隆配置</button>' : '') +
        '</div></div>';
    }).join('') : '<div class="empty">还没有并行实例；可先用 CLI「agy-switch run &lt;账号&gt;」创建。</div>';
  } catch (e) {
    panel.innerHTML = '<div class="empty">加载失败：' + esc(e.message) + '</div>';
  }
}
async function profileAction(btn) {
  const account = btn.dataset.account;
  const action = btn.dataset.action;
  const endpoint = action === 'start' ? '/api/profiles/start' : action === 'stop' ? '/api/profiles/stop' : '/api/profiles/config/clone';
  const old = btn.textContent;
  btn.disabled = true;
  btn.textContent = '处理中…';
  try {
    await postJSON(endpoint, { account });
    toast('实例操作完成');
    await loadProfilesPanel();
  } catch (e) { toast('实例操作失败：' + e.message, true); }
  btn.disabled = false;
  btn.textContent = old;
}
async function saveSetting(key, value, btn) {
  const old = btn ? btn.value : '';
  if (btn) btn.disabled = true;
  try {
    const r = await postJSON('/api/settings', { [key]: value });
    STATE.data.settings = r.settings;
    toast('已保存设置');
  } catch (e) {
    if (btn) btn.value = old;
    toast('保存失败：' + e.message, true);
  }
  if (btn) btn.disabled = false;
}
async function toggleSetting(el) {
  const key = el.dataset.key;
  const value = !el.classList.contains('on');
  el.classList.toggle('on', value);
  el.setAttribute('aria-checked', value ? 'true' : 'false');
  try {
    const r = await postJSON('/api/settings', { [key]: value });
    STATE.data.settings = r.settings;
    if (key === 'auto_switch' || key === 'auto_switch_quota') renderSettings();
    toast('已保存设置');
  } catch (e) {
    el.classList.toggle('on', !value);
    el.setAttribute('aria-checked', value ? 'false' : 'true');
    toast('保存失败：' + e.message, true);
  }
}
async function clearHistory(btn) {
  if (!confirm('清空本地额度快照？（不影响账号，只是用量趋势重置）')) return;
  try {
    const r = await postJSON('/api/quota/history/clear', {});
    toast('已清空 ' + Math.round((r.removed_bytes || 0) / 1024) + ' KB 快照');
    await refreshState();
  } catch (e) { toast('清空失败：' + e.message, true); }
}
async function reloadAll(btn) {
  btn.disabled = true;
  try { await refreshState(true); toast('已重新扫描'); }
  finally { btn.disabled = false; }
}

/* ============================== 全局动作 ============================== */
async function refreshState(force, opts) {
  opts = opts || {};
  STATE.data = await api('/api/state' + (force ? '?force=1' : ''));
  syncLanguageFromState();
  // 后端升级后自动重载，避免窗口停在上一个版本的界面上
  const sv = STATE.data && STATE.data.app_version;
  if (sv && APP_VERSION && sv !== APP_VERSION) {
    location.reload(true);
    return;
  }
  renderShell();
  if (!opts.keepPage) await loadPage(ROUTE);
  // 额度在后台刷新：先显示缓存，4 秒后再取一次，最多重试 15 次（约 1 分钟）
  if (STATE.data && STATE.data.quota_pending) {
    window.__quotaRetry = (window.__quotaRetry || 0) + 1;
    if (window.__quotaRetry <= 15 && !window.__quotaTimer) {
      window.__quotaTimer = setTimeout(() => {
        window.__quotaTimer = null;
        refreshState(false, { keepPage: opts.keepPage }).catch(() => {});
      }, 4000);
    }
  } else {
    window.__quotaRetry = 0;
  }
}
function markUpdateBadge(latest) {
  const link = document.querySelector('a[data-page="settings"]');
  if (!link || link.querySelector('.tab-dot')) return;
  link.insertAdjacentHTML('beforeend',
    '<span class="tab-dot" title="' + esc(L('有新版本 v' + latest, 'New version v' + latest)) + '"></span>');
}
function updStatusHtml(r) {
  if (!r) return '';
  if (!r.latest) {
    return esc(L('检查失败：', 'Check failed: ')) + esc(r.error || '—');
  }
  const rel = String(r.url || '');
  const link = rel.indexOf('https://github.com/') === 0
    ? ' <a href="' + esc(rel) + '" target="_blank" rel="noopener">' + esc(L('打开 Release', 'Open release')) + '</a>' : '';
  const cmd = ' <button class="am-btn-ghost" style="padding:3px 9px;font-size:11.5px" onclick="copyCmd(\'' +
    esc(r.upgrade_hint || 'git pull && ./install.sh --upgrade') + '\')">' + esc(L('复制升级命令', 'Copy upgrade command')) + '</button>';
  if (r.has_update) {
    return '<b style="color:var(--amber)">' + esc(L('发现新版本 v' + r.latest, 'New version v' + r.latest)) + '</b>' +
      ' · ' + esc(L('当前 v' + r.current, 'current v' + r.current)) + link + cmd;
  }
  const when = r.checked_at ? new Date(r.checked_at * 1000).toLocaleTimeString('zh-CN', { hour12: false }) : '';
  return esc(L('已是最新 v' + r.current, 'Up to date (v' + r.current + ')')) +
    (when ? ' · ' + esc(L('检查于 ', 'checked at ') + when) : '') + link;
}
async function checkUpdate(btn) {
  const old = btn ? btn.textContent : '';
  const st0 = $('#updStatus');
  if (btn) { btn.disabled = true; btn.textContent = L('检查中…', 'Checking…'); }
  if (st0) st0.textContent = '';
  try {
    const r = await api('/api/update/check?force=1');
    const st = $('#updStatus');
    if (st) st.innerHTML = updStatusHtml(r);
    if (!r.latest) {
      toast(L('检查失败：', 'Check failed: ') + (r.error || L('拿不到远端版本', 'no remote version')), true);
    } else if (r.has_update) {
      toast(L('发现新版本 v' + r.latest + '（当前 v' + r.current + '）', 'New version v' + r.latest + ' (current v' + r.current + ')'));
      markUpdateBadge(r.latest);
    } else {
      toast(L('已是最新版本 v' + r.current, 'Already up to date (v' + r.current + ')'));
    }
    try {
      localStorage.setItem('agy_update_check', JSON.stringify({
        ts: Date.now(), latest: r.latest, has_update: r.has_update, url: r.url,
      }));
    } catch (e) {}
  } catch (e) {
    toast(L('检查失败：', 'Check failed: ') + e.message, true);
  }
  if (btn) { btn.disabled = false; btn.textContent = old; }
}
async function autoCheckUpdate() {
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem('agy_update_check') || 'null'); } catch (e) {}
  if (saved && saved.has_update && saved.latest) markUpdateBadge(saved.latest);
  const stale = !saved || !saved.ts || (Date.now() - saved.ts > 24 * 3600 * 1000);
  if (!stale) return;
  try {
    const r = await api('/api/update/check');
    try {
      localStorage.setItem('agy_update_check', JSON.stringify({
        ts: Date.now(), latest: r.latest, has_update: r.has_update, url: r.url,
      }));
    } catch (e) {}
    if (r.has_update) {
      markUpdateBadge(r.latest);
      toast(L('发现新版本 v' + r.latest + '，可在「设置 → 关于」查看',
              'New version v' + r.latest + ' — see Settings → About'));
    }
  } catch (e) { /* 静默：更新检查失败不打扰正常使用 */ }
}

async function refreshQuota(btn) {
  if (btn) btn.disabled = true;
  try {
    const r = await postJSON('/api/quota/refresh', {});
    toast('已刷新 ' + r.count + ' 个账号额度');
    await refreshState();
  } catch (e) { toast('刷新失败：' + e.message, true); }
  if (btn) btn.disabled = false;
}
async function checkSwitchHealth(email, startedAt) {
  // 后端切完会用新凭据跑一次 `agy models`；这里轮询结果，失败才提示
  for (let i = 0; i < 15; i++) {
    await new Promise(r => setTimeout(r, 2000));
    let h;
    try { h = await api('/api/health'); } catch (e) { return; }
    const c = h.switch_check || {};
    if (!c.ts || c.ts < (startedAt - 2)) continue;
    if (email && c.email && c.email !== email) continue;
    if (c.ok === false) toast('切换后自检失败：agy 没跑通（' + (c.detail || '未知原因') + '）', true);
    return;
  }
}
async function switchTo(id, btn, resume, restart) {
  if (restart && !confirm('会结束正在跑的 agy 会话：当前回合中断，随后在新账号下续接同一段对话。继续？')) return;
  if (btn) btn.disabled = true;
  const startedAt = Date.now() / 1000;
  try {
    const r = await postJSON('/api/switch', { id: id, resume: !!resume, restart: !!restart });
    const rr = r.restarted || {};
    let msg = '已切换到 ' + (r.email || id);
    if (rr.respawned && rr.respawned.length) msg += '（已原地重启 ' + rr.respawned.length + ' 个会话并续接）';
    else if (r.running) msg += '（' + r.running + ' 个旧会话会写回旧凭据、可能撤销这次切换）';
    if (r.resume && r.resume.ok) msg += '，已在新终端续接' + (r.resume.title ? '「' + r.resume.title + '」' : '最近对话');
    else if (resume && r.resume && !r.resume.ok) msg += '；自动续接失败：' + (r.resume.error || '未知原因') + '，可手动运行 ' + (r.resume.fallback || 'agy -c');
    toast(msg);
    if (r.warning) toast(r.warning, true);
    await refreshState();
    checkSwitchHealth(r.email, startedAt);
  } catch (e) {
    toast('切换失败：' + e.message, true);
    if (btn) btn.disabled = false;
  }
}
async function checkEligibility(btn) {
  if (btn) btn.disabled = true;
  try {
    const r = await postJSON('/api/eligibility/check', {});
    let msg = '已检测 ' + (r.checked || 0) + ' 个账号';
    const blocked = r.blocked || [];
    if (blocked.length) msg += '；agy 不可用：' + blocked.map(b => b.email).join('、');
    else msg += '，全部 agy 可调度';
    if ((r.failed || []).length) msg += '；失败 ' + r.failed.length + ' 个：' + r.failed.join('、');
    toast(msg, blocked.length > 0);
    await refreshState();
  } catch (e) { toast('检测资格失败：' + e.message, true); }
  if (btn) btn.disabled = false;
}
let RP_STATE = null;

async function restartAgy(btn) { return openRestartPicker(btn); }

async function openRestartPicker(btn) {
  if (btn) btn.disabled = true;
  try {
    RP_STATE = await api('/api/agy/sessions?limit=80');
  } catch (e) {
    toast(L('读取会话失败：', 'Failed to load sessions: ') + e.message, true);
    if (btn) btn.disabled = false;
    return;
  }
  if (btn) btn.disabled = false;
  rpRender('');
}

function rpKindLabel(kind) {
  if (kind === 'herdr') return 'herdr';
  if (kind === 'tmux') return 'tmux';
  return L('裸终端', 'terminal');
}
function rpShortCwd(cwd) {
  if (!cwd) return L('未知目录', 'unknown dir');
  const parts = String(cwd).split('/').filter(Boolean);
  return parts.length ? parts.slice(-2).join('/') : String(cwd);
}
function rpConvRows(filter) {
  const list = (RP_STATE && RP_STATE.conversations) || [];
  const q = String(filter || '').trim().toLowerCase();
  const rows = list.filter(c => !q || String(c.title || '').toLowerCase().includes(q) ||
                                String(c.id || '').toLowerCase().includes(q))
    .map(c =>
      '<div class="rp-crow"><button onclick="rpResume(\'' + esc(c.id) + '\', this)">' +
      '<span class="t">' + esc(c.title || '(无标题)') + '</span>' +
      '<span class="d"><span class="mono">' + esc(c.short || '') + '</span> · ' +
      esc(c.modified_text || '') + ' · ' + (c.steps || 0) + ' steps</span></button></div>').join('');
  return rows || '<div class="rp-empty">' + L('没有匹配的历史会话', 'No matching conversations') + '</div>';
}
function rpRender(filter) {
  const d = RP_STATE || { running: [], conversations: [] };
  const running = d.running || [];
  const runRows = running.map(s => {
    const conv = s.conversation
      ? (esc(s.title || '') + (s.title ? ' ' : '') +
         '<span class="mono">' + esc(String(s.conversation).slice(0, 8)) + '</span>')
      : L('按目录自动匹配', 'auto-match by directory');
    return '<label class="rp-row"><input type="checkbox" class="rp-chk" checked ' +
      'data-kind="' + esc(s.kind) + '" data-pane="' + esc(s.pane) + '" data-pid="' + s.pid + '" ' +
      'onchange="rpUpdateCount()">' +
      '<span class="rp-kind ' + esc(s.kind) + '">' + rpKindLabel(s.kind) + '</span>' +
      '<span class="rp-main"><b>' + esc(rpShortCwd(s.cwd)) + '</b><span>' + conv + '</span></span>' +
      '<span class="rp-pid">pid ' + s.pid + (s.restartable ? '' : ' · ' + L('新窗口', 'new window')) + '</span>' +
      '</label>';
  }).join('');
  const runBlock = running.length ? runRows :
    '<div class="rp-empty">' + L('没有检测到运行中的 agy 会话；点「全部重启」会新开一个窗口续接。',
                                 'No running agy session. "Restart all" opens a new window to continue.') + '</div>';
  const html =
    '<div class="overlay" onclick="if(event.target===this)closeModal()">' +
    '<div class="modal rp"><button class="close" onclick="closeModal()">✕</button>' +
    '<h3>' + L('重启 agy 会话', 'Restart agy sessions') + '</h3>' +
    '<div class="notice" style="margin-top:0">' +
      L('切换账号后，正在运行的 agy 仍缓存旧凭据；重启会用新账号继续原来的对话。未完成的回合会中断，历史保留。',
        'Running agy processes keep the old credentials after switching; restarting resumes each conversation under the new account. In-flight turns are interrupted, history is kept.') +
    '</div>' +
    '<div class="rp-sec"><div class="rp-h"><span>' + L('正在运行', 'Running') + '</span>' +
      '<span class="n">' + running.length + '</span><span class="grow"></span>' +
      '<span class="n">' + L('取消勾选可跳过某个窗口', 'uncheck to skip a window') + '</span></div>' +
      '<div class="rp-list" id="rpList">' + runBlock + '</div></div>' +
    '<div class="rp-sec"><div class="rp-h"><span>' + L('续接历史会话', 'Resume a saved conversation') + '</span>' +
      '<span class="grow"></span><span class="n">' + L('点一条 → 新窗口打开（使用当前账号）', 'click one → opens in a new window with the current account') + '</span></div>' +
      '<input class="rp-search" id="rpSearch" placeholder="' + L('搜索标题或会话 ID…', 'Search title or conversation ID…') + '" ' +
        'oninput="rpFilterConvs(this.value)">' +
      '<div class="rp-convs" id="rpConvs">' + rpConvRows(filter) + '</div></div>' +
    '<div class="rp-foot">' +
      '<button class="am-btn-ghost" onclick="closeModal()">' + L('取消', 'Cancel') + '</button>' +
      '<button class="am-btn-ghost warn" id="rpSelBtn" onclick="rpRestartSelected(this)">' +
        L('只重启选中', 'Restart selected') + ' (' + running.length + ')</button>' +
      '<button class="am-btn-primary" onclick="rpRestartAll(this)">' +
        L('全部重启', 'Restart all') + ' (' + running.length + ')</button>' +
    '</div></div></div>';
  $('#modal-root').innerHTML = html;
  rpUpdateCount();
}
function rpFilterConvs(value) {
  const box = $('#rpConvs');
  if (box) box.innerHTML = rpConvRows(value);
}
function rpTargets() {
  return Array.from(document.querySelectorAll('.rp-chk:checked')).map(el => ({
    kind: el.dataset.kind, pane: el.dataset.pane || '', pid: Number(el.dataset.pid || 0),
  }));
}
function rpUpdateCount() {
  const btn = $('#rpSelBtn');
  if (!btn) return;
  const n = rpTargets().length;
  btn.textContent = L('只重启选中', 'Restart selected') + ' (' + n + ')';
  btn.disabled = n === 0;
}
async function rpRestartSelected(btn) {
  const targets = rpTargets();
  if (!targets.length) return;
  await rpDoRestart(btn, targets);
}
async function rpRestartAll(btn) { await rpDoRestart(btn, null); }
async function rpDoRestart(btn, targets) {
  if (btn) btn.disabled = true;
  try {
    const r = await postJSON('/api/agy/restart', targets ? { targets: targets } : {});
    const term = r.terminal || {};
    const parts = [];
    if ((r.respawned || []).length) parts.push(L('原地重启 ' + r.respawned.length + ' 个会话（herdr / tmux 原窗口）',
                                                  r.respawned.length + ' session(s) restarted in place'));
    if (r.count) parts.push(L('结束 ' + r.count + ' 个旧会话', r.count + ' old session(s) stopped'));
    if (term.ok) parts.push(L('已在新窗口打开 agy ' + (term.command || 'agy -c') + ' 续接',
                              'opened a new window: ' + (term.command || 'agy -c')));
    else if (term.fallback) { copyCmd(term.fallback); parts.push(L('新窗口打开失败，已复制命令：' + term.fallback,
                                                                  'could not open a window; command copied: ' + term.fallback)); }
    else if (!targets && !r.count && !(r.respawned || []).length) parts.push(L('没有运行中的会话', 'no running sessions'));
    toast(parts.join(L('，', ', ')) || L('完成', 'done'));
    closeModal();
    await refreshState();
  } catch (e) { toast(L('重启失败：', 'Restart failed: ') + e.message, true); }
  if (btn) btn.disabled = false;
}
async function rpResume(conv, btn) {
  if (btn) btn.disabled = true;
  try {
    const r = await postJSON('/api/terminal/open', { conversation: conv });
    if (r.ok) {
      toast(L('已在新窗口打开并续接该会话', 'Opened the conversation in a new window'));
      closeModal();
    } else if (r.fallback) {
      copyCmd(r.fallback);
      toast(L('新窗口打开失败，已复制命令：', 'Could not open a window; command copied: ') + r.fallback, true);
    } else {
      toast(L('打开失败：', 'Open failed: ') + (r.error || 'unknown error'), true);
    }
  } catch (e) { toast(L('打开失败：', 'Open failed: ') + e.message, true); }
  if (btn) btn.disabled = false;
}
let addTab = 'oauth';
async function addAccount(tab) {
  addTab = tab || addTab || 'oauth';
  let src = { live_email: '', ccswitch: [], am: { accounts: [] } };
  try { src = await api('/api/import/sources'); } catch (e) {}
  const tabBtn = (key, text) => '<button class="' + (addTab === key ? 'on' : '') +
    '" onclick="addAccount(\'' + key + '\')">' + text + '</button>';
  let pane = '';
  if (addTab === 'oauth') {
    pane = '<p class="muted" style="font-size:12.5px;margin:2px 0 12px">用 Google 登录一个新账号，授权后自动导入。</p>' +
      '<button class="primary" onclick="startAddFlow()">开始 Google 登录</button>';
  } else if (addTab === 'live') {
    pane = src.live_email
      ? '<div class="imp-row"><div><b>' + esc(src.live_email) + '</b>' +
        '<div class="muted" style="font-size:11.5px">agy 当前登录凭据</div></div>' +
        '<button class="primary" onclick="importApply(\'live\', this)">导入</button></div>'
      : '<div class="empty">没有检测到 agy 当前登录（先在 agy 里登录）</div>';
  } else if (addTab === 'am') {
    const amDir = (src.am && src.am.dir) || '';
    const amList = (src.am && src.am.accounts) || [];
    pane = amList.length
      ? '<p class="muted" style="font-size:12.5px;margin:2px 0 10px">读取自 <span class="mono">' +
          esc(amDir) + '</span>，只搬账号凭据（不搬反代/中转配置）。</p>' +
        '<div class="imp-list">' + amList.map(a => {
          const tags = [a.plan || '—', (a.models || 0) + ' 模型'];
          if (a.disabled) tags.push('已禁用');
          if (a.banned) tags.push('已封禁');
          if (a.validation_blocked) tags.push('需验证');
          return '<div class="imp-row"><div style="min-width:0"><b class="mono">' + esc(a.email) + '</b>' +
            '<div class="muted" style="font-size:11.5px">' + esc(tags.join(' · ')) + '</div></div>' +
            '<button class="am-btn-ghost" data-email="' + esc(a.email) + '"' +
            ' onclick="importApply(\'am\', this)">导入</button></div>';
        }).join('') + '</div>' +
        '<div style="margin-top:12px"><button class="primary" onclick="importApply(\'am\', this)">全部导入（' + amList.length + '）</button></div>'
      : '<div class="empty">没有检测到 Antigravity-Manager 账号库（' + esc(amDir || '~/.antigravity_tools') + '）</div>';
  } else if (addTab === 'ccswitch') {
    pane = (src.ccswitch && src.ccswitch.length)
      ? '<div class="imp-row"><div><b>cc-switch 账号库</b>' +
        '<div class="muted mono" style="font-size:11px;word-break:break-all">' + esc(src.ccswitch[0]) + '</div></div>' +
        '<button class="primary" onclick="importApply(\'ccswitch\', this)">全部导入</button></div>'
      : '<div class="empty">没有检测到 cc-switch 的 agy 账号库</div>';
  } else if (addTab === 'full') {
    pane = '<p class="muted" style="font-size:12.5px;margin:2px 0 10px">粘贴 agy-switch 全状态导出文件，可恢复备注、优先级、停用状态、顺序、设置与当前账号。</p>' +
      '<textarea id="fullJson" class="ta" placeholder=\'{"format":"agy-switch","version":1,"accounts":[...]}\'></textarea>' +
      '<div style="display:flex;gap:8px;align-items:center;margin-top:10px;flex-wrap:wrap">' +
      '<select id="fullMode"><option value="merge">合并导入（保留本机现有账号）</option><option value="replace">完整覆盖（替换整个账号库）</option></select>' +
      '<label style="font-size:12px;color:var(--muted)"><input id="fullOverwrite" type="checkbox"> 允许更新同号账号</label>' +
      '<button onclick="previewFullImport(this)">检查文件</button>' +
      '<button class="primary" onclick="importFullApply(this)">开始导入</button></div>' +
      '<div id="fullPreview" class="notice" style="display:none"></div>';
  } else {
    pane = '<p class="muted" style="font-size:12.5px;margin:2px 0 10px">粘贴单个或批量账号凭据 JSON；完整账号库恢复请用上方「完整恢复」。</p>' +
      '<textarea id="batchJson" class="ta" placeholder=\'[{"token":{"access_token":"ya29...","refresh_token":"1//..."},"id_token_email":"user@example.com"}]\'></textarea>' +
      '<div style="margin-top:10px"><button class="primary" onclick="importApply(\'batch\', this)">导入</button></div>';
  }
  showModal('<h3>添加 Antigravity 账号<button class="close" onclick="closeModal()">关闭</button></h3>' +
    '<div class="tabs2" style="margin-bottom:14px">' +
      tabBtn('oauth', '登录新账号') + tabBtn('live', '从 agy 导入') +
      tabBtn('ccswitch', '从 cc-switch 导入') + tabBtn('am', '从 AM 导入') +
      tabBtn('full', '完整恢复') + tabBtn('batch', '批量粘贴') +
    '</div>' + pane);
}
async function startAddFlow() {
  try {
    const r = await postJSON('/api/add/start', {});
    showModal('<h3>登录新账号<button class="close" onclick="closeModal()">关闭</button></h3>' +
      '<p class="muted" style="font-size:12.5px">在浏览器里完成 Google 授权，成功后自动导入。</p>' +
      '<input class="urlbox mono" readonly spellcheck="false" autocomplete="off" onclick="this.select()"' +
        ' title="点一下全选；地址很长，请用「复制链接」而不是拖选，避免把换行一起复制走" value="' + esc(r.auth_url) + '">' +
      '<div style="display:flex;gap:8px;margin-top:12px;flex-wrap:wrap">' +
        '<button class="primary" data-url="' + esc(r.auth_url) + '" onclick="window.open(this.dataset.url,\'_blank\')">打开授权页</button>' +
        '<button data-url="' + esc(r.auth_url) + '" onclick="copyCmd(this.dataset.url)">复制链接</button>' +
        '<button onclick="startAddFlow()" title="旧链接 10 分钟后过期，或粘贴出错时重新生成一条">重新生成链接</button>' +
      '</div>' +
      '<p class="muted" style="font-size:12px;margin-top:10px">等待授权中…（最多 10 分钟）</p>' +
      '<div id="cbHint" class="muted" style="font-size:12px;margin-top:8px;display:none"></div>' +
      '<div style="margin-top:12px;border-top:1px solid var(--line);padding-top:12px">' +
        '<div class="muted" style="font-size:12px;margin-bottom:6px">浏览器回调没有自动完成？（例如地址栏停在 ' +
          '<span class="mono">127.0.0.1:端口/oauth-callback...</span>）把整条地址粘贴到这里，手动完成登录：</div>' +
        '<input id="cbUrl" class="ta" style="min-height:38px;height:38px" placeholder="http://127.0.0.1:xxxxx/oauth-callback?state=...&code=...">' +
        '<div style="margin-top:8px"><button class="primary" data-flow="' + esc(r.flow_id) + '" onclick="completeAddFlow(this.dataset.flow)">粘贴完成登录</button></div>' +
      '</div>');
    pollAdd(r.flow_id);
  } catch (e) { toast('启动登录失败：' + e.message, true); }
}
function fullImportBody(dryRun) {
  const json = (($('#fullJson') || {}).value || '').trim();
  if (!json) { toast('先粘贴全状态导出文件', true); return null; }
  return {
    kind: 'full', json,
    mode: (($('#fullMode') || {}).value || 'merge'),
    overwrite: !!(( $('#fullOverwrite') || {}).checked),
    dry_run: !!dryRun
  };
}
async function previewFullImport(btn) {
  const body = fullImportBody(true);
  if (!body) return;
  const old = btn ? btn.textContent : '';
  if (btn) { btn.disabled = true; btn.textContent = '检查中…'; }
  try {
    const r = await postJSON('/api/import/apply', body);
    const box = $('#fullPreview');
    if (box) {
      box.style.display = '';
      box.innerHTML = '共 ' + r.total + ' 个账号：新增 ' + (r.added || []).length +
        '，更新 ' + (r.updated || []).length + '，跳过 ' + (r.skipped || []).length +
        '，缺凭据 ' + (r.missing_creds || []).length + '。' +
        (r.mode === 'replace' ? '完整覆盖会恢复设置和当前账号。' : '合并导入不会改变本机设置和当前账号。');
    }
  } catch (e) {
    const box = $('#fullPreview');
    if (box) { box.style.display = ''; box.textContent = '检查失败：' + e.message; }
  }
  if (btn) { btn.disabled = false; btn.textContent = old; }
}
async function importFullApply(btn) {
  const body = fullImportBody(false);
  if (!body) return;
  if (body.mode === 'replace' && !confirm('完整覆盖会替换整个账号库、设置和当前账号。确定继续？')) return;
  if (body.mode === 'merge' && !confirm('按当前选项合并导入全状态账号库？')) return;
  const old = btn ? btn.textContent : '';
  if (btn) { btn.disabled = true; btn.textContent = '导入中…'; }
  try {
    const r = await postJSON('/api/import/apply', body);
    closeModal();
    toast('导入完成：新增 ' + (r.added || []).length + '，更新 ' + (r.updated || []).length +
      '，跳过 ' + (r.skipped || []).length + '，缺凭据 ' + (r.missing_creds || []).length);
    await refreshState();
  } catch (e) {
    toast('导入失败：' + e.message, true);
    if (btn) { btn.disabled = false; btn.textContent = old; }
  }
}
async function importApply(kind, btn) {
  const body = { kind };
  if (kind === 'am' && btn && btn.dataset && btn.dataset.email) {
    body.emails = [btn.dataset.email];
  }
  if (kind === 'batch') {
    body.json = (($('#batchJson') || {}).value || '').trim();
    if (!body.json) { toast('先粘贴 JSON', true); return; }
  }
  const old = btn ? btn.textContent : '';
  if (btn) { btn.disabled = true; btn.textContent = '导入中…'; }
  try {
    const r = await postJSON('/api/import/apply', body);
    const list = r.added || [];
    const skip = r.skipped || [];
    closeModal();
    toast(list.length
      ? '已导入：' + list.join('、') + (skip.length ? '（跳过已存在 ' + skip.length + ' 个）' : '')
      : (skip.length ? '没有新增：' + skip.length + ' 个账号已在本机账号库' : '没有新增账号'));
    await refreshState();
  } catch (e) {
    toast('导入失败：' + e.message, true);
    if (btn) { btn.disabled = false; btn.textContent = old; }
  }
}
function pollAdd(flow) {
  let tries = 0;
  const timer = setInterval(async () => {
    tries++;
    try {
      const r = await api('/api/add/poll?flow=' + encodeURIComponent(flow));
      if (r.status === 'ok') {
        clearInterval(timer);
        closeModal();
        toast('已添加 ' + (r.email || '账号'));
        await refreshState();
      } else if (r.status === 'error') {
        clearInterval(timer);
        const hint = $('#cbHint');
        if (hint) {
          hint.style.display = 'block';
          hint.style.color = 'var(--amber)';
          hint.textContent = '自动登录未完成：' + (r.error || '') + '。可以重新登录，或把地址栏里的回调地址粘贴到下方手动完成。';
        } else {
          closeModal();
          toast('登录失败：' + (r.error || ''), true);
        }
      } else if (r.manual) {
        const hint = $('#cbHint');
        if (hint) {
          hint.style.display = 'block';
          hint.textContent = '暂时没收到浏览器回调（服务重启过或浏览器没回来）。可以继续等，或把地址栏里的回调地址粘贴到下方手动完成。';
        }
      } else if (tries > 400) { clearInterval(timer); }
    } catch (e) {
      clearInterval(timer);
      const hint = $('#cbHint');
      if (hint) { hint.style.display = 'block'; hint.style.color = 'var(--amber)'; hint.textContent = '轮询失败：' + e.message; }
    }
  }, 1500);
}
async function completeAddFlow(flow) {
  const el = $('#cbUrl');
  const url = ((el && el.value) || '').trim();
  if (!url) { toast('先把浏览器地址栏里的回调 URL 粘贴进来', true); return; }
  try {
    const r = await postJSON('/api/add/complete', { flow, url });
    closeModal();
    toast('已添加 ' + (r.email || '账号'));
    await refreshState(true);
  } catch (e) { toast('完成登录失败：' + e.message, true); }
}

/* ============================== 弹窗 / 定时刷新 ============================== */
function showModal(html) {
  $('#modal-root').innerHTML = '<div class="overlay" onclick="if(event.target===this)closeModal()">' +
    '<div class="modal">' + html + '</div></div>';
}
function closeModal() { $('#modal-root').innerHTML = ''; }
setInterval(() => {
  if (document.hidden) return;
  // 请求日志/用量页不跟着心跳重绘：翻页和滚动位置不该被后台刷新打断
  refreshState(false, { keepPage: ROUTE === 'requests' || ROUTE === 'usage' }).catch(() => {});
}, 30000);
boot();
</script></body></html>
"""


# ---------------------------------------------------------------- 请求日志 / 用量 / 设置
# REA 分析 Antigravity-Manager v5.0.4 后：精简版保留「仪表盘/账号/请求日志/用量统计/设置」，
# 数据源换成本机 agy 运行日志 + 额度快照（agy 本地不落 token 计数，详见 docs/design/am-rea.md）。

LOG_DIR = Path(os.environ.get("AGY_LOG_DIR", HOME / ".gemini" / "antigravity-cli" / "log"))
QUOTA_HISTORY_PATH = CONFIG_DIR / "quota_history.jsonl"
CONVERSATION_DB = Path(os.environ.get(
    "AGY_CONVERSATION_DB",
    HOME / ".gemini" / "antigravity-cli" / "conversation_summaries.db"))
LOG_LINE_RE = re.compile(r"^([IWEF])(\d{2})(\d{2}) (\d{2}):(\d{2}):(\d{2})\.(\d{6})")
LOG_URL_RE = re.compile(r"URL: (https://\S+)")
LOG_AUTH_RE = re.compile(r"authenticated successfully as ([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+)")
LOG_MODEL_RE = re.compile(r'Propagating selected model override to backend: label="([^"]+)"')
LOG_PRINT_RE = re.compile(r'promptLength=(\d+)(?:, model="([^"]*)")?, conversationID="([^"]*)"')
LOG_CONV_RE = re.compile(r"conversation ([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})")
LOG_FAIL_RE = re.compile(r"Failed to make code assist backend request \((https://\S+?)\)")
LOG_ERR_CODE_RE = re.compile(r'"code"\s*:\s*(\d+)')
LOG_ERR_MSG_RE = re.compile(r'"message"\s*:\s*"([^"]*)"')
LOG_ERR_STATUS_RE = re.compile(r'"status"\s*:\s*"([^"]*)"')

_CALLS_LOCK = threading.Lock()
_CALLS_CACHE = {"key": None, "calls": []}
_LOG_FILE_CACHE: dict[str, tuple] = {}
_SNAP_LOCK = threading.Lock()
_LAST_SNAP: dict[str, float] = {}

DEFAULT_SETTINGS = {
    "keyring": True, "full_sync": False, "restart_after_switch": False,
    "notify": True, "auto_switch": False, "auto_switch_quota": True,
    "language": "zh",
    "auto_switch_threshold": 0.0, "auto_switch_cooldown": 600,
    "auto_switch_max_hops": 3, "auto_switch_strategy": "best",
    "auto_switch_idle_only": True, "auto_switch_idle_seconds": 120,
    "auto_switch_reserve": 0.0,
}
SCORE_BUCKETS_GEMINI = ("gemini-5h", "gemini-weekly")
SCORE_BUCKETS_CLAUDE = ("3p-5h", "3p-weekly")


_SETTING_LABELS_ZH = {
    "keyring": "同步写入系统钥匙串", "full_sync": "同时写 IDE 兼容凭据",
    "restart_after_switch": "切换后自动结束旧会话", "notify": "系统通知",
    "auto_switch": "额度耗尽自动切号", "auto_switch_quota": "额度阈值触发",
    "language": "界面语言",
    "auto_switch_threshold": "触发阈值", "auto_switch_cooldown": "冷却时间",
    "auto_switch_max_hops": "连续切换上限", "auto_switch_strategy": "选号策略",
    "auto_switch_idle_only": "仅空闲时切换", "auto_switch_idle_seconds": "空闲判定窗口",
    "auto_switch_reserve": "周额度保留",
}
_SETTING_RULES_ZH = {
    "auto_switch_threshold": "需要 0–50% 之间的数字（例如 5 表示 5%）",
    "auto_switch_reserve": "需要 0–50% 之间的数字（例如 10 表示保留 10%）",
    "auto_switch_cooldown": "需要 30–7200 之间的整数秒",
    "auto_switch_max_hops": "需要 1–20 之间的整数",
    "auto_switch_idle_seconds": "需要 10–1800 之间的整数秒",
    "auto_switch_strategy": "只能是 best / priority / round_robin",
    "language": "只能是 zh 或 en",
}


def friendly_setting_error(key: str) -> str:
    """把设置校验的原始异常换成给用户看的消息（不暴露英文 Python 异常）。"""
    label = _SETTING_LABELS_ZH.get(key, key)
    rule = _SETTING_RULES_ZH.get(key)
    if rule:
        return f"「{label}」{rule}"
    return f"「{label}」需要布尔值" if key in DEFAULT_SETTINGS and isinstance(
        DEFAULT_SETTINGS.get(key), bool) else f"「{label}」的值无效"


def _coerce_setting(key: str, value):
    if key in ("auto_switch_threshold", "auto_switch_reserve"):
        number = float(value)
        if not 0 <= number <= 0.5:
            raise ValueError(key + " 必须在 0–50% 之间")
        return round(number, 4)
    if key in ("auto_switch_cooldown", "auto_switch_max_hops", "auto_switch_idle_seconds"):
        number = int(value)
        limits = {"auto_switch_cooldown": (30, 7200),
                  "auto_switch_max_hops": (1, 20),
                  "auto_switch_idle_seconds": (10, 1800)}
        low, high = limits[key]
        if not low <= number <= high:
            raise ValueError(key + " 超出允许范围")
        return number
    if key == "auto_switch_strategy":
        choice = str(value)
        if choice not in ("best", "priority", "round_robin"):
            raise ValueError("未知自动切号策略")
        return choice
    if key == "language":
        choice = str(value)
        if choice not in ("zh", "en"):
            raise ValueError("language 必须是 zh 或 en")
        return choice
    if isinstance(value, bool):
        return value
    raise ValueError(key + " 必须是布尔值")


def load_settings(store: dict) -> dict:
    out = dict(DEFAULT_SETTINGS)
    saved = store.get("settings") if isinstance(store.get("settings"), dict) else {}
    for key in DEFAULT_SETTINGS:
        if key not in saved:
            continue
        try:
            out[key] = _coerce_setting(key, saved[key])
        except (TypeError, ValueError):
            pass
    return out


# ---------------------------------------------------------------- 系统通知

_NOTIFY_LOCK = threading.Lock()
_NOTIFY_SEEN: dict[str, float] = {}


def _xml_escape(text: str) -> str:
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&apos;"))


def notify(title: str, body: str, tag: str | None = None, ttl: float = 6 * 3600) -> bool:
    """发一条系统通知。WSL 下走 Windows Toast，其他 Linux 用 notify-send。
    同一 tag 在 ttl 内只提醒一次，避免 30 秒轮询刷屏。返回是否真的发出。"""
    key = tag or (str(title) + "|" + str(body))
    with _NOTIFY_LOCK:
        last = _NOTIFY_SEEN.get(key)
        if last is not None and now() - last < ttl:
            return False
        _NOTIFY_SEEN[key] = now()
    title, body = str(title)[:120], str(body)[:400]
    threading.Thread(target=_send_notification, args=(title, body), daemon=True).start()
    return True


def _send_notification(title: str, body: str) -> None:
    """真正发通知（在后台线程跑，PowerShell 启动慢也不阻塞 UI 请求）。"""
    try:
        if POWERSHELL_EXE.exists():
            xml = ('<toast><visual><binding template="ToastGeneric"><text>%s</text><text>%s</text>'
                   '</binding></visual></toast>' % (_xml_escape(title), _xml_escape(body)))
            ps = ('$ErrorActionPreference = "Stop";'
                  '[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;'
                  '[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null;'
                  '$xml = New-Object Windows.Data.Xml.Dom.XmlDocument;'
                  "$xml.LoadXml('%s');"
                  '$toast = [Windows.UI.Notifications.ToastNotification]::new($xml);'
                  '[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("Antigravity 账号切换").Show($toast)'
                  % xml.replace("'", "''"))
            enc = base64.b64encode(ps.encode("utf-16-le")).decode()
            subprocess.run([str(POWERSHELL_EXE), "-NoProfile", "-NonInteractive",
                            "-EncodedCommand", enc], capture_output=True, timeout=25)
            return
        if shutil.which("notify-send"):
            subprocess.run(["notify-send", "-a", "agy-switch", title, body],
                           capture_output=True, timeout=10)
    except Exception as exc:
        _note_error("notify", exc)


def notify_if_enabled(store: dict, title: str, body: str, tag: str | None = None,
                      ttl: float = 6 * 3600) -> bool:
    try:
        if not load_settings(store).get("notify", True):
            return False
    except Exception:
        pass
    return notify(title, body, tag=tag, ttl=ttl)


# ---------------------------------------------------------------- Antigravity-Manager 导入

def am_last_plan(data: dict) -> str:
    q = data.get("quota") or {}
    tier = str(q.get("subscription_tier") or "").upper()
    raw = str(q.get("raw_tier") or "").lower()
    if tier == "PRO" or "pro" in raw:
        return "Google AI Pro"
    if tier == "ULTRA" or "ultra" in raw:
        return "Google AI Ultra"
    return tier.title() if tier else ""


def am_accounts(source: Path | None = None) -> list[dict]:
    """列出 Antigravity-Manager(~/.antigravity_tools) 账号库里的账号（只读，不碰它的配置）。"""
    root = source or AM_STORE
    accounts_dir = root / "accounts"
    files = sorted(accounts_dir.glob("*.json")) if accounts_dir.is_dir() else []
    out: list[dict] = []
    for f in files:
        try:
            data = json.loads(f.read_text("utf-8"))
        except Exception:
            continue
        tok = data.get("token") or {}
        q = data.get("quota") or {}
        email = str(tok.get("email") or data.get("email") or "").strip().lower()
        if not email:
            continue
        models = q.get("models")
        out.append({
            "file": str(f),
            "email": email,
            "name": data.get("name") or "",
            "plan": am_last_plan(data),
            "models": len(models) if isinstance(models, list) else 0,
            "quota_updated": int(q.get("last_updated") or 0),
            "banned": bool(data.get("banned")),
            "disabled": bool(data.get("disabled")),
            "validation_blocked": bool(data.get("validation_blocked")),
            "has_refresh_token": bool(tok.get("refresh_token")),
            "_data": data,
        })
    return out


def am_account_to_credential(item: dict) -> dict | None:
    """把 AM 的单账号 JSON 转成本工具的 credential 结构（只搬账号凭据）。"""
    data = item.get("_data") or {}
    tok = data.get("token") or {}
    if not tok.get("access_token") and not tok.get("refresh_token"):
        return None
    try:
        expiry = (rfc3339(float(tok["expiry_timestamp"])) if tok.get("expiry_timestamp")
                  else rfc3339(now() + int(tok.get("expires_in") or 3000)))
    except Exception:
        expiry = rfc3339(now() + 3000)
    cred = {
        "token": {
            "access_token": tok.get("access_token") or "",
            "token_type": tok.get("token_type") or "Bearer",
            "refresh_token": tok.get("refresh_token") or "",
            "expiry": expiry,
            "expires_in": int(tok.get("expires_in") or 3600),
        },
        "auth_method": "consumer",
        "id_token_email": item.get("email") or "",
    }
    if tok.get("id_token"):
        cred["id_token"] = tok["id_token"]
    return cred


def import_am_accounts(store: dict, emails: list[str] | None = None,
                       source: Path | None = None, skip_banned: bool = True,
                       overwrite: bool = False, skipped: list | None = None) -> list[str]:
    """从 Antigravity-Manager 批量导入账号凭据，返回本次导入的邮箱列表。

    默认跳过账号库里已有的账号：AM 的 token 可能比本工具刷新过的更旧，覆盖会把好凭据换成旧凭据
    （需要强制覆盖时传 overwrite=True）。"""
    want = {str(e).strip().lower() for e in (emails or []) if str(e).strip()}
    added: list[str] = []
    for item in am_accounts(source):
        if want and item["email"] not in want:
            continue
        if skip_banned and item.get("banned"):
            continue
        cred = am_account_to_credential(item)
        if not cred:
            continue
        if not overwrite:
            _aid, existing = find_account(store, cred)
            if existing is not None:
                if skipped is not None:
                    skipped.append(item["email"])
                continue
        try:
            aid = upsert_live(store, cred, touch_active=False)
        except Exception:
            continue
        acct = store["accounts"][aid]
        acct["imported_from"] = "antigravity-manager"
        if item.get("plan"):
            acct["plan"] = item["plan"]
        if item.get("quota_updated"):
            acct["last_quota_at"] = int(item["quota_updated"])
        if item.get("disabled"):
            acct["disabled"] = True
        added.append(account_email(acct))
    return added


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
        "ts": int(now()),
        "id": str(target.get("id") or ""),
        "email": account_email(target),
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


UPDATE_REPO_SLUG = "kamanager2012/agy-switch"
UPDATE_TTL = 6 * 3600
UPDATE_CACHE_PATH = CACHE_DIR / "update-check.json"
_UPDATE_LOCK = threading.Lock()
_UPDATE_CACHE: dict = {"ts": 0.0, "data": None}


def _github_latest(timeout: float = 6.0) -> dict:
    """GitHub Releases API（公开仓库，无需凭据）；非 git 安装也能检查更新。"""
    req = urllib.request.Request(
        "https://api.github.com/repos/%s/releases/latest" % UPDATE_REPO_SLUG,
        headers={"Accept": "application/vnd.github+json",
                 "User-Agent": "agy-switch/" + VERSION})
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
        raw = json.loads(UPDATE_CACHE_PATH.read_text("utf-8"))
    except Exception:
        return None
    if not isinstance(raw, dict) or raw.get("current") != VERSION:
        return None
    try:
        checked = float(raw.get("checked_at") or 0)
    except (TypeError, ValueError):
        return None
    if now() - checked > UPDATE_TTL:
        return None
    raw["cached"] = True
    return raw


def _update_save(data: dict) -> None:
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        UPDATE_CACHE_PATH.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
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


def check_update(repo: Path | None = None, force: bool = False) -> dict:
    """检查最新版本：默认走 GitHub Releases API（6 小时缓存），失败回退 git tag。

    repo 参数保留给测试/离线自建仓库：显式传入时只走 git ls-remote，不联网 GitHub。
    """
    current = VERSION
    latest, error, url, name, published, source = "", "", "", "", "", "github"
    with _UPDATE_LOCK:
        hit = _UPDATE_CACHE.get("data")
        if (repo is None and not force and hit and now() - _UPDATE_CACHE["ts"] < UPDATE_TTL):
            return hit
    if repo is None and not force:
        disk = _update_from_disk()
        if disk:
            with _UPDATE_LOCK:
                _UPDATE_CACHE.update({"ts": now(), "data": disk})
            return disk
    if repo is None:
        try:
            gh = _github_latest()
            latest, url, name = gh["latest"], gh["url"], gh["name"]
            published, source = gh["published_at"], gh["source"]
        except Exception as exc:
            error = "GitHub API: " + str(exc)[:140]
    if not latest:
        repo_latest, repo_err = _update_git_tags(repo or SRC_DIR)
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
        "repo": UPDATE_REPO_SLUG,
        "url": url or ("https://github.com/%s/releases" % UPDATE_REPO_SLUG),
        "name": name,
        "published_at": published,
        "source": source,
        "upgrade_hint": "git pull && ./install.sh --upgrade",
        "error": error,
        "checked_at": int(now()),
        "cached": False,
    }
    if repo is None:
        with _UPDATE_LOCK:
            _UPDATE_CACHE.update({"ts": now(), "data": result})
        _update_save(result)
    return result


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
                if LOG_LINE_RE.match(line):
                    pending_fail = None
                else:
                    cm = LOG_ERR_CODE_RE.search(line)
                    if cm:
                        pending_fail["code"] = int(cm.group(1))
                    mm = LOG_ERR_MSG_RE.search(line)
                    if mm:
                        pending_fail["message"] = mm.group(1)[:200]
                    sm = LOG_ERR_STATUS_RE.search(line)
                    if sm:
                        pending_fail["http_status"] = sm.group(1)
                    if line.strip() == "}":
                        pending_fail = None
                    continue
            if "Failed to make code assist backend request" in line:
                fm = LOG_FAIL_RE.search(line)
                if fm:
                    lm = LOG_LINE_RE.match(line)
                    url = fm.group(1)
                    endpoint = url.split("/v1internal:")[-1] if "/v1internal:" in url else url.rsplit("/", 1)[-1]
                    endpoint = endpoint.split("?")[0]
                    fail = {
                        "ts": _log_ts(year, lm) if lm else 0.0, "session": session,
                        "account": email, "endpoint": endpoint,
                        "generate": endpoint.startswith("streamGenerateContent")
                        or endpoint.startswith("generateContent"),
                        "model": model,
                "model_label": model_label(model), "conversation": conv, "prompt_len": 0,
                        "failed": True, "code": None, "message": "", "http_status": "",
                    }
                    calls.append(fail)
                    pending_fail = fail
                continue
            if "URL: https://" in line:
                lm = LOG_LINE_RE.match(line)
                if not lm:
                    continue
                um = LOG_URL_RE.search(line)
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
                am = LOG_AUTH_RE.search(line)
                if am:
                    email = am.group(1)
            elif "model override to backend: label=" in line:
                mm = LOG_MODEL_RE.search(line)
                if mm:
                    model = mm.group(1)
            elif "promptLength=" in line:
                pm = LOG_PRINT_RE.search(line)
                if pm:
                    prompt_len = int(pm.group(1) or 0)
                    conv = pm.group(3) or conv
            elif "conversation " in line and (".go:" in line):
                cm = LOG_CONV_RE.search(line)
                if cm:
                    conv = cm.group(1)
    return calls


def _log_files() -> list:
    try:
        return sorted(LOG_DIR.glob("cli-*.log"))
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
    with _CALLS_LOCK:
        if _CALLS_CACHE["key"] == key:
            return _CALLS_CACHE["calls"]
        calls = []
        for item in key:
            path, mtime, size = item
            cached = _LOG_FILE_CACHE.get(path)
            if cached and cached[0] == mtime and cached[1] == size:
                calls.extend(cached[2])
                continue
            parsed = _parse_log_file(Path(path))
            _LOG_FILE_CACHE[path] = (mtime, size, parsed)
            calls.extend(parsed)
        valid = {item[0] for item in key}
        for stale in [k for k in _LOG_FILE_CACHE if k not in valid]:
            _LOG_FILE_CACHE.pop(stale, None)
        calls.sort(key=lambda c: c["ts"], reverse=True)
        _CALLS_CACHE["key"] = key
        _CALLS_CACHE["calls"] = calls
        return calls


def _calls_stats(calls: list, days: int = 7) -> dict:
    """按账号汇总调用次数（只统计真正的模型生成调用）。"""
    t = now()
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
    t = now()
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
        "files": len(_log_files()), "log_dir": str(LOG_DIR),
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
    cred = ensure_fresh(store, acct)
    token = cred["token"]["access_token"]
    status, data = http_json(API_BASE + ":fetchAvailableModels", {}, token=token,
                             ua=user_agent())
    if status != 200 or not isinstance(data, dict):
        return {"ok": False, "error": f"HTTP {status}"}
    rows = []
    for mid, info in (data.get("models") or {}).items():
        qi = (info or {}).get("quotaInfo") or {}
        frac = qi.get("remainingFraction")
        rows.append({
            "model": mid,
            "label": model_label(mid),
            "remaining": frac,
            "used": round(1 - frac, 4) if isinstance(frac, (int, float)) else None,
            "reset": qi.get("resetTime"),
            "provider": (info or {}).get("modelProvider"),
            "max_tokens": (info or {}).get("maxTokens"),
            "tag": (info or {}).get("tagTitle"),
        })
    rows.sort(key=lambda r: (r["remaining"] is None, r["remaining"] if r["remaining"] is not None else 9))
    return {"ok": True, "count": len(rows), "rows": rows}


def record_quota_history(store: dict, quotas: dict, min_interval: float = 120.0) -> None:
    t = now()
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
        if _LAST_SNAP.get(aid) and t - _LAST_SNAP[aid] < min_interval:
            continue
        rows.append({"ts": round(t, 1), "id": aid, "email": account_email(acct),
                     "plan": quota.get("plan") or "", "buckets": buckets})
    if not rows:
        return
    with _SNAP_LOCK:
        try:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            fd = os.open(str(QUOTA_HISTORY_PATH),
                         os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as fh:
                for row in rows:
                    fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            try:
                if QUOTA_HISTORY_PATH.stat().st_size > 2_000_000:
                    lines = QUOTA_HISTORY_PATH.read_text("utf-8").splitlines()[-3000:]
                    atomic_write(QUOTA_HISTORY_PATH, "\n".join(lines) + "\n", 0o600)
            except OSError:
                pass
            for row in rows:
                _LAST_SNAP[row["id"]] = t
        except OSError:
            return


def quota_history_trend(days: int = 7) -> dict:
    out: dict[str, dict] = {}
    if not QUOTA_HISTORY_PATH.exists():
        return out
    cutoff = 0.0 if days <= 0 else now() - days * 86400
    try:
        with QUOTA_HISTORY_PATH.open("r", encoding="utf-8", errors="replace") as fh:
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


_BURN_CACHE: dict = {"key": None, "ts": 0.0, "data": {}}


def quota_burn(hours: float = 6.0) -> dict:
    """按 quota_history.jsonl 估算每个账号各窗口的消耗速度与耗尽时间。

    返回 {account_id: {bucket_id: {"per_hour": 每小时掉几个百分点,
                                   "eta": 预计多少秒后耗尽, "samples": n}}}
    规则：只看最近 hours 小时；额度回升视为重置，只保留回升之后的点；
    至少 3 个点、跨度 ≥ 15 分钟才算，避免噪声。
    """
    out: dict[str, dict] = {}
    path = QUOTA_HISTORY_PATH
    try:
        st = path.stat()
        key = (st.st_mtime_ns, st.st_size)
    except OSError:
        return out
    with _SNAP_LOCK:
        if _BURN_CACHE.get("key") == key and now() - _BURN_CACHE.get("ts", 0) < 60:
            return _BURN_CACHE["data"]
    cutoff = now() - hours * 3600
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
    with _SNAP_LOCK:
        _BURN_CACHE.update({"key": key, "ts": now(), "data": out})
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
    t = now()
    for b in flat:
        r = (rates or {}).get(b.get("id"))
        if not r:
            continue
        eta = r.get("eta")
        if not eta or eta <= 0 or eta > 30 * 86400:
            continue
        reset_ts = parse_ts(b.get("reset")) if b.get("reset") else 0
        if reset_ts and reset_ts <= t + eta:            # 先到重置，不会耗尽
            continue
        b["burn_eta"] = int(eta)
        b["burn_per_hour"] = r.get("per_hour")
        b["burn_text"] = human_left(t + eta)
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
                "reset_in": human_countdown(b.get("reset")),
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


DEFAULT_PRIORITY = 50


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
    return _clean_priority((acct or {}).get("priority")) or DEFAULT_PRIORITY


PLAN_PRICES = {"ultra": 250.0, "pro": 20.0}
WEEKS_PER_MONTH = 4.345
USD_CNY_RATE = 7.2
MODEL_PRICE_VERSION = "2026-11-27"
TOKEN_REFERENCE_USD_PER_M = 1.5


def plan_monthly_usd(plan: str) -> float | None:
    """订阅月费（美元）。只认已知套餐；不认识的返回 None，别乱折算。"""
    key = (plan or "").strip().lower()
    if not key:
        return None
    if "ultra" in key:
        return PLAN_PRICES["ultra"]
    if "pro" in key:
        return PLAN_PRICES["pro"]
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
    value = price / WEEKS_PER_MONTH * rem
    return {"plan_usd": price, "weekly_remaining": round(rem, 4),
            "weekly_value_usd": round(value, 2),
            "weekly_value_cny": round(value * USD_CNY_RATE, 2),
            "token_equivalent": int(value / TOKEN_REFERENCE_USD_PER_M * 1_000_000),
            "price_version": MODEL_PRICE_VERSION, "estimated_at": int(now())}


def recommend_account(store: dict, quotas: dict) -> dict:
    """对齐 AM「最佳账号推荐」：分别挑 Gemini / Claude 余量最高的账号。"""
    candidates = []
    for acct in store["accounts"].values():
        if acct.get("requires_reauth") or acct.get("ineligible_reason") or acct.get("disabled"):
            continue
        if acct.get("agy_eligible") is False:
            continue
        exp = account_expiry(acct)
        if exp and exp < now():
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
        candidates.append({
            "id": acct["id"], "email": account_email(acct),
            "plan": quota.get("plan") or acct.get("plan") or "",
            "gemini": _family_score(bmap, SCORE_BUCKETS_GEMINI),
            "claude": _family_score(bmap, SCORE_BUCKETS_CLAUDE),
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
    overall = None
    for cand in (gemini, claude):
        if cand and (overall is None or cand["score"] > overall["score"]):
            overall = cand
    return {"gemini": gemini, "claude": claude, "overall": overall, "candidates": len(candidates)}


# ---------------------------------------------------------------- agy token 账本
# 移植自 tokdash (cognitally) core/collectors/gemini.py：
# agy 把每次生成的用量写在 conversations/<uuid>.db 的 gen_metadata 表里（protobuf，无官方 schema）。
# 字段号（逆向所得，带上下界校验防错位）：
#   data 字段 1 = 单次生成记录；19 = 模型名；4 = {2 输入(不含缓存), 3 输出, 5 缓存读, 9 思考}
#   9 -> 4 -> 1 = 生成开始时间（Unix 秒）
_PROTO_VARINT_MAX_BYTES = 10
_AGY_MAX_TOKENS = 100_000_000       # 单次生成 token 上界，超了就是解析错位
_AGY_MIN_TS = 1_577_836_800         # 2020-01-01

# 每百万 token 美元估价（估算用：订阅账号不按 token 计费，这里回答"按 API 价大约值多少"）
MODEL_PRICES = [
    ("claude-opus", 15.0, 75.0, 1.50),
    ("claude-sonnet", 3.0, 15.0, 0.30),
    ("claude-haiku", 0.8, 4.0, 0.08),
    ("gpt", 2.5, 10.0, 1.25),
    ("pro", 2.0, 12.0, 0.20),
    ("gemini", 1.5, 9.0, 0.15),
]


def _model_price(model: str):
    low = (model or "").lower()
    for key, pin, pout, pcache in MODEL_PRICES:
        if key in low:
            return pin, pout, pcache
    return 1.5, 9.0, 0.15


def _decode_proto_varint(data, offset):
    val = 0
    shift = 0
    for _ in range(_PROTO_VARINT_MAX_BYTES):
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
    if not isinstance(ts, int) or not (_AGY_MIN_TS <= ts <= 1 << 34):
        ts = fallback_ts
    if not isinstance(ts, int) or not (_AGY_MIN_TS <= ts <= 1 << 34):
        return None
    if max(inp, out, cached, thoughts) > _AGY_MAX_TOKENS:
        return None
    if not model or len(model) > 120 or not model.isprintable():
        model = "unknown"
    return model, inp, out, cached, thoughts, ts


def _agy_step_timestamp(metadata):
    for fn, wt, val in _parse_proto_fields(metadata or b""):
        if fn != 1 or wt != 2:
            continue
        for sfn, swt, sval in _parse_proto_fields(val):
            if sfn == 1 and swt == 0 and _AGY_MIN_TS <= sval <= 1 << 34:
                return sval
    return None


def _step_timing(metadata):
    """steps.metadata -> {1: 创建, 6: 流结束, 7/8/32: 落盘} 的整秒时间戳。"""
    timing = {}
    for fn, wt, val in _parse_proto_fields(metadata or b""):
        if fn not in (1, 6, 7, 8, 32) or wt != 2:
            continue
        for sfn, swt, sval in _parse_proto_fields(val):
            if sfn == 1 and swt == 0 and _AGY_MIN_TS <= sval <= 1 << 34:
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


_PROJECT_RE = re.compile(rb'file://([^\x00-\x1f"\\]{1,300})')


def _agy_project_of(blob_rows) -> str:
    """从 trajectory_metadata_blob 里取工作区路径；多轨迹时取出现最多的那个。"""
    counts: dict[str, int] = {}
    for row in blob_rows or []:
        data = row[0] if isinstance(row, (tuple, list)) and row else row
        if not isinstance(data, (bytes, bytearray)):
            continue
        m = _PROJECT_RE.search(data)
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
            "p50_tps": _percentile(item["speeds"], 0.5),
            "p95_tps": _percentile(item["speeds"], 0.95),
            "p50_seconds": _percentile(item["durations"], 0.5),
            "p95_seconds": _percentile(item["durations"], 0.95),
        })
    out.sort(key=lambda x: (-x["samples"], x["model"]))
    return out


def agy_token_events(days: int = 7, limit: int = 200) -> dict:
    """逐请求明细（时间倒序）：每次生成的模型、token、成本、缓存命中率。"""
    global _AGY_USAGE_FILE_CACHE
    cutoff = 0.0 if days <= 0 else (datetime.now() - timedelta(days=days)).timestamp()
    agg = agy_token_usage(days)          # 复用文件缓存，拿到已解析的结果
    rows = []
    with _AGY_USAGE_LOCK:
        cache = dict(_AGY_USAGE_FILE_CACHE)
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
                "model": model, "model_label": model_label(model),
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
    with _AGY_USAGE_LOCK:
        _AGY_USAGE_FILE_CACHE = cache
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


_REQ_LOCK = threading.Lock()
_REQ_FILE_CACHE: dict[str, tuple] = {}   # 会话库路径 -> ((transcript/DB 签名), rows)

_REQ_PROVIDER_LABEL = "Antigravity · 会话日志"
_REQ_PROVIDER_SHORT = "会话日志"
_REQ_PROVIDER_HINT = "没开路由时从客户端的会话日志读取，分不出具体是哪家供应商"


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
        fields = _parse_proto_fields(raw)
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
        fields = _parse_proto_fields(metadata or b"")
    except ValueError:
        return None
    for num, wire, val in fields:
        if num == 20 and wire != 2:
            continue
        if num != 20 or wire != 2:
            continue
        index = 0
        try:
            for inner_num, inner_wire, inner_val in _parse_proto_fields(val):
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
        for num, wire, val in _parse_proto_fields(data or b""):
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
        for num, wire, val in _parse_proto_fields(payload):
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


def _load_agy_conv_requests(path: str):
    """一个会话 = transcript_full.jsonl（token/时间）+ 原生库（模型与精确耗时）。

    和 cc-switch 的 `session_usage_agy` 同源：transcript 里的 input_tokens 是新增输入
    （不含缓存命中），cache_read_tokens 是缓存命中；模型与首字/总耗时来自
    steps.metadata 字段 20 引用的 gen_metadata 行（字段 11/12，毫秒精度）。
    """
    conv = os.path.splitext(os.path.basename(path))[0]
    root = os.path.dirname(os.path.dirname(os.path.abspath(path)))  # antigravity-cli 根
    tpath = os.path.join(root, "brain", conv, ".system_generated", "logs",
                         "transcript_full.jsonl")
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
    with _REQ_LOCK:
        cached = _REQ_FILE_CACHE.get(path)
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
        with _REQ_LOCK:
            _REQ_FILE_CACHE[path] = (sig, [])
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
        pin, pout, pcache = _model_price(model or "")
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
        label = model_label(model) if model else "未知模型"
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
    with _REQ_LOCK:
        _REQ_FILE_CACHE[path] = (sig, rows)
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
        "first_median_ms": int(_percentile(firsts, 0.5)) if firsts else None,
        "duration_median_ms": int(_percentile(totals, 0.5)) if totals else None,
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
    for folder in _agy_conv_dirs():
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
        attribute_request_accounts(rows, switch_log or [])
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
                           provider=  _REQ_PROVIDER_LABEL,
                           short=_REQ_PROVIDER_SHORT,
                           hint=_REQ_PROVIDER_HINT)]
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


_AGY_USAGE_LOCK = threading.Lock()
_LAST_USAGE_STATS: dict = {}
_AGY_USAGE_FILE_CACHE: dict[str, tuple] = {}   # path -> (mtime, size, days)
_AGY_USAGE_AGG: dict[int, dict] = {}   # days -> {"ts": float, "data": dict}（多键，避免 7/91 天来回切换反复重算）

USAGE_CACHE_FILE = CACHE_DIR / "usage-cache.json"
_USAGE_DISK = {"loaded": False, "dirty": False}


def _usage_disk_ensure_loaded() -> None:
    """把上次解析结果读进内存缓存；只存按天聚合，事件明细按需重解析。"""
    if _USAGE_DISK["loaded"]:
        return
    _USAGE_DISK["loaded"] = True
    try:
        raw = json.loads(USAGE_CACHE_FILE.read_text("utf-8"))
    except Exception:
        return
    if not isinstance(raw, dict) or raw.get("v") != 2:
        return
    files = raw.get("files")
    if not isinstance(files, dict):
        return
    with _AGY_USAGE_LOCK:
        for path, entry in files.items():
            if (isinstance(path, str) and isinstance(entry, list) and len(entry) == 3
                    and isinstance(entry[2], dict)):
                _AGY_USAGE_FILE_CACHE[path] = (entry[0], entry[1], entry[2])


def _usage_disk_save() -> None:
    """原子写回（事件不落盘，避免缓存文件膨胀；只存 days 聚合）。"""
    if not _USAGE_DISK["dirty"]:
        return
    _USAGE_DISK["dirty"] = False
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        with _AGY_USAGE_LOCK:
            files = {}
            for path, item in _AGY_USAGE_FILE_CACHE.items():
                payload = item[2] if len(item) > 2 else None
                if not isinstance(payload, dict) or not payload.get("days"):
                    continue
                if not os.path.exists(path):
                    continue
                files[path] = [item[0], item[1], {"days": payload["days"],
                                                  "project": payload.get("project") or ""}]
        tmp = USAGE_CACHE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"v": 2, "saved": int(now()), "files": files},
                                  ensure_ascii=False), "utf-8")
        os.chmod(tmp, 0o600)
        os.replace(tmp, USAGE_CACHE_FILE)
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
    with _AGY_USAGE_LOCK:
        hit = _AGY_USAGE_AGG.get(cache_key)
        if not force and hit and now() - hit["ts"] < 120:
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
    with _AGY_USAGE_LOCK:
        file_cache = dict(_AGY_USAGE_FILE_CACHE)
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
                payload = _load_agy_conv_usage(path)
            except Exception:
                # 兼容性降级：单份会话解析失败只算失败份数，不影响其他会话和整个用量页
                payload = False
            parsed += 1
            _USAGE_DISK["dirty"] = True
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
    with _AGY_USAGE_LOCK:
        _AGY_USAGE_FILE_CACHE = file_cache
    if parsed:
        _usage_disk_save()
    global _LAST_USAGE_STATS
    _LAST_USAGE_STATS = {"files_scanned": scanned, "files_parsed": parsed,
                         "files_failed": failed, "files_empty": empty,
                         "days": days, "updated": int(now())}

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
            pin, pout, pcache = _model_price(model)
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
    with _AGY_USAGE_LOCK:
        cached_files = dict(_AGY_USAGE_FILE_CACHE)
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
            pin, pout, pcache = _model_price(model)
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
        "model_labels": {m: model_label(m) for m in all_models},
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
        "price_version": MODEL_PRICE_VERSION,
        "updated": int(now()),
        "note": "token 用量来自 agy 会话库 conversations/*.db 的 gen_metadata（protobuf 逆向解析）；"
                "成本按公开 API 单价估算，订阅账号实际不按 token 计费。",
    }
    with _AGY_USAGE_LOCK:
        _AGY_USAGE_AGG[cache_key] = {"ts": now(), "data": data}
        if len(_AGY_USAGE_AGG) > 6:      # 只保留最近 6 个窗口
            for k in sorted(_AGY_USAGE_AGG, key=lambda d: _AGY_USAGE_AGG[d]["ts"])[:-6]:
                _AGY_USAGE_AGG.pop(k, None)
    return data


def agy_token_usage_hours(hours: int = 24) -> dict:
    """滚动 N 小时（≤24）的 token 用量，输出与 agy_token_usage 同构（每小时一个桶）。"""
    hours = max(1, min(24, int(hours or 24)))
    cutoff = now() - hours * 3600
    agy_token_usage(2)                      # 先把最近两天的会话库解析进文件缓存
    with _AGY_USAGE_LOCK:
        cache = dict(_AGY_USAGE_FILE_CACHE)
    cur = int(now() // 3600) * 3600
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
            pin, pout, pcache = _model_price(model)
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
        "model_labels": {m: model_label(m) for m in all_models},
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
        "updated": int(now()),
        "note": "近 24 小时按会话库 gen_metadata 的逐次生成时间戳聚合，成本仍按公开 API 单价估算。",
    }


def usage_payload(store: dict, quotas: dict, days: int = 7, hours: int = 0) -> dict:
    calls = _all_calls()
    stat_days = 1 if hours else days
    stats = _calls_stats(calls, stat_days)
    trend = quota_history_trend(stat_days)
    accounts = []
    for acct in store["accounts"].values():
        email = account_email(acct)
        quota = quotas.get(acct["id"]) or {}
        flat = _flat_buckets(quota)
        st = stats["accounts"].get(email.lower()) or stats["accounts"].get(email) or {}
        history = trend.get(email.lower(), {})
        try:
            expired = bool(account_expiry(acct) and account_expiry(acct) < now())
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
            "last_call_text": _fmt_dt(st["last"]) if st.get("last") else "无",
            "days": [st.get("days", {}).get(k, 0) for k in stats["days"]],
            "models": sorted((st.get("models") or {}).items(), key=lambda kv: kv[1], reverse=True)[:5],
            "buckets": flat,
            "history": {bid: pts for bid, pts in history.items()},
            "quota_error": quota.get("error") or "",
        })
    accounts.sort(key=lambda a: (a["window"] == 0, -a["window"], a["email"]))
    if hours:
        tokens = agy_token_usage_hours(hours)
        cutoff = now() - hours * 3600
        ev = agy_token_events(2, limit=600)
        ev = {**ev, "rows": [r for r in ev.get("rows") or [] if r.get("ts", 0) >= cutoff],
              "performance": _model_performance([r for r in ev.get("rows") or [] if r.get("ts", 0) >= cutoff]),
              "total": tokens["totals"]["runs"], "days": 1}
    else:
        tokens = agy_token_usage(days)
        ev = agy_token_events(days, limit=600)
    return {
        "ok": True, "days": days, "hours": hours, "generated_at": now(),
        "totals": stats["totals"], "day_labels": stats["days"],
        "day_counts": [stats["days_global"].get(k, 0) for k in stats["days"]],
        "accounts": accounts, "log_dir": str(LOG_DIR), "log_files": len(_log_files()),
        "tokens": tokens,
        "events": ev,
        "note": "调用次数来自 agy 日志；token 与成本来自会话库 gen_metadata（真实计数，成本为估算）。",
    }


_CONV_LOCK = threading.Lock()
_CONV_CACHE: dict = {"ts": 0.0, "rows": []}
_DAEMON_LOCK = threading.Lock()
_DAEMON_CACHE: dict = {"ts": 0.0, "data": None}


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
    with _CONV_LOCK:
        if _CONV_CACHE["rows"] and t - _CONV_CACHE["ts"] < 20:
            return _CONV_CACHE["rows"][:limit]
    rows: list = []
    if CONVERSATION_DB.exists():
        try:
            import sqlite3
            con = sqlite3.connect(f"file:{CONVERSATION_DB}?mode=ro", uri=True, timeout=2)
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
                        "modified_text": _fmt_dt(ts) if ts else "",
                    })
            finally:
                con.close()
        except Exception:
            rows = []
    with _CONV_LOCK:
        _CONV_CACHE.update({"ts": t, "rows": rows})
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
    if not CONV_ID_RE.fullmatch(str(cid or "")):
        return None
    for folder in _agy_conv_dirs():
        path = Path(folder) / (cid + ".db")
        if path.is_file():
            return path
    return None


def _conversation_summary(cid: str) -> dict:
    out = {"title": "", "steps": 0, "modified_text": "", "workspace": ""}
    if not CONVERSATION_DB.exists():
        return out
    try:
        con = sqlite3.connect("file:%s?mode=ro" % CONVERSATION_DB, uri=True, timeout=2)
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
            out["modified_text"] = _fmt_dt(ts) if ts else ""
            try:
                uris = json.loads(row[4] or "[]")
                if isinstance(uris, list) and uris:
                    out["workspace"] = str(uris[0]).replace("file://", "")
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
    return shutil.which("agy") or str(HOME / ".local" / "bin" / "agy")


CONV_ID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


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


def open_terminal(conversation: str = "", cwd: str = "") -> dict:
    """弹一个 Windows Terminal 新标签跑 `agy -c / --conversation <ID>`。

    UI 拿不到用户 TTY，所以由服务端 spawn 真终端；命令行模板固定、
    conversation 走 UUID 校验，杜绝注入。失败时返回 fallback 命令供复制。
    """
    resume = ["--continue"]
    if conversation:
        if not CONV_ID_RE.match(conversation):
            return {"ok": False, "error": "conversation id 不合法", "fallback": "agy -c"}
        resume = ["--conversation", conversation]
    workdir = cwd or str(HOME)
    if not os.path.isdir(workdir):
        return {"ok": False, "error": f"目录不存在: {workdir}", "fallback": "agy " + " ".join(resume)}
    script = "cd " + shlex.quote(workdir) + " && exec agy " + " ".join(resume)
    bash_args = ["bash", "-lc", script]
    last_err = ""
    for wt in _wt_candidates():
        attempts = (
            ["new-tab", "--title=agy"] + bash_args,
            ["new-tab"] + bash_args,
        )
        for args in attempts:
            try:
                proc = subprocess.Popen([wt] + args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                time.sleep(0.8)
                if proc.poll() is None or proc.poll() == 0:
                    return {"ok": True, "wt": wt,
                            "command": "agy " + " ".join(resume), "cwd": workdir}
                last_err = f"wt.exe 退出码 {proc.returncode}"
            except OSError as exc:
                last_err = str(exc)
    return {"ok": False, "error": last_err or "找不到 Windows Terminal (wt.exe)",
            "fallback": "agy " + " ".join(resume)}


def agy_daemon_status() -> dict:
    """agy 的后台守护进程（remote-control，默认 inactive）；活动时会缓存旧凭据，需 stop/start。"""
    t = time.time()
    with _DAEMON_LOCK:
        if _DAEMON_CACHE["data"] and t - _DAEMON_CACHE["ts"] < 15:
            return _DAEMON_CACHE["data"]
    data = {
        "active": False, "unit_state": "", "raw": "",
        "unit": "antigravity-cli-daemon.service",
        "checked_at": t, "checked_text": _fmt_dt(t),
        "agy_version": agy_version(),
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
    try:
        r = subprocess.run(["systemctl", "--user", "is-active", data["unit"]],
                           capture_output=True, text=True, timeout=5)
        data["unit_state"] = ((r.stdout or "") + (r.stderr or "")).strip()
    except Exception:
        data["unit_state"] = ""
    with _DAEMON_LOCK:
        _DAEMON_CACHE.update({"ts": t, "data": data})
    return data


_DAEMON_REFRESH_LOCK = threading.Lock()
_DAEMON_REFRESHING = {"on": False}


def agy_daemon_status_cached() -> dict:
    """Web 用非阻塞版本：`agy remote-control status` 冷启动要 5~6 秒，不能挂在请求里。

    有缓存先返回（最多旧 120 秒）；过期就起后台线程刷新，本次仍返回旧值。
    """
    t = time.time()
    with _DAEMON_LOCK:
        cached = _DAEMON_CACHE["data"]
        ts = _DAEMON_CACHE["ts"]
    if cached is not None and t - ts < 120:
        return cached
    started = False
    with _DAEMON_REFRESH_LOCK:
        if not _DAEMON_REFRESHING["on"]:
            _DAEMON_REFRESHING["on"] = True
            started = True
    if started:
        def _worker():
            try:
                agy_daemon_status()
            except Exception:
                pass
            finally:
                with _DAEMON_REFRESH_LOCK:
                    _DAEMON_REFRESHING["on"] = False
        threading.Thread(target=_worker, daemon=True).start()
    if cached is not None:
        return cached
    return {"active": False, "unit_state": "", "raw": "", "pending": True,
            "unit": "antigravity-cli-daemon.service", "checked_at": 0,
            "checked_text": "—", "agy_version": agy_version()}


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
    with _DAEMON_LOCK:
        _DAEMON_CACHE.update({"ts": 0.0, "data": None})
    status = agy_daemon_status()
    ok = all(isinstance(x.get("code"), int) and x["code"] == 0 for x in steps) or status.get("active")
    return {"ok": bool(ok), "steps": steps, "daemon": status}


def state_payload(store: dict, force_quota: bool = False, allow_background: bool = True) -> dict:
    if not store["accounts"]:
        quotas, quota_pending = {}, False
    elif force_quota:
        quotas, quota_pending = quota_all(store, force=True), False
    else:
        quotas = cached_quotas(store)
        quota_pending = bool(quota_stale_ids(store))
        if quota_pending and allow_background:
            refresh_quota_in_background()
    record_quota_history(store, quotas)
    try:
        reconcile_live(store)
    except Exception as exc:
        _note_error("reconcile", exc)
    burn = quota_burn()
    live = read_live_credential()
    live_claims = account_claims(live) if live else {}
    live_email = live_claims.get("email") or ""
    live_token = ((live or {}).get("token") or {}).get("access_token") or ""
    live_exp = parse_ts(((live or {}).get("token") or {}).get("expiry")) if live else None
    calls = _all_calls()
    stats = _calls_stats(calls, 7)
    accounts = []
    for acct in store["accounts"].values():
        exp = account_expiry(acct)
        email = account_email(acct)
        cred = acct.get("credential") or {}
        token = (cred.get("token") or {}).get("access_token") or ""
        st = stats["accounts"].get(email.lower()) or {}
        accounts.append({
            "id": acct["id"],
            "email": email,
            "name": acct.get("name") or "",
            "plan": acct.get("plan") or "",
            "quota": quotas.get(acct["id"], {}),
            "quota_flat": _annotate_burn(_flat_buckets(quotas.get(acct["id"], {})),
                                         burn.get(acct["id"]) or {}),
            "weekly_value": quota_week_value(quotas.get(acct["id"], {}) or {}),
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
            "expires_text": (("已过期" if exp < now() else human_left(exp) + "后过期") if exp else "未知"),
            "expired": bool(exp and exp < now()),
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
                "last_text": _fmt_dt(st["last"]) if st.get("last") else "无",
            },
            "label": acct.get("custom_label") or "",
            "tags": _clean_tags(acct.get("tags")),
            "group": _clean_group(acct.get("group")),
            "sort_order": _clean_sort_order(acct.get("sort_order")),
            "priority": account_priority(acct),
            "priority_gemini": _clean_priority(acct.get("priority_gemini")) or "",
            "priority_claude": _clean_priority(acct.get("priority_claude")) or "",
        })
    accounts.sort(key=lambda a: (not a["is_live"], a.get("sort_order", 0), a["email"].lower()))
    running_pids = agy_running()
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
            notify_if_enabled(store, "切换已被旧会话撤销",
                              "期望 " + str(reverted.get("expected")) + "，实际写回 " + str(reverted.get("actual")),
                              tag="revert:%s:%s" % (reverted.get("expected"), reverted.get("ts")))
        except Exception:
            pass
    return {
        "agy_version": agy_version(),
        "storage": "file",
        "lite_version": VERSION,
        "live": {
            "email": live_email,
            "expires_text": (("已过期" if live_exp < now() else human_left(live_exp) + "后过期") if live_exp else ""),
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
        "settings": load_settings(store),
        "quota_pending": quota_pending,
        "recommend": recommend_account(store, quotas),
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
            "files": len(_log_files()),
        },
    }


LOCAL_HOSTNAMES = {"127.0.0.1", "localhost", "[::1]", "::1"}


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
    return _host_name(value) in LOCAL_HOSTNAMES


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


_ERROR_COUNTS: dict[str, int] = {}


def _note_error(kind: str, exc: BaseException) -> None:
    """记录被吞掉的异常：进 stderr/journal 并计数，/api/health 的 errors 能看到。"""
    _ERROR_COUNTS[kind] = _ERROR_COUNTS.get(kind, 0) + 1
    try:
        print("agy-switch warn " + json.dumps(
            {"kind": kind, "error": ("%s: %s" % (type(exc).__name__, exc))[:180]},
            ensure_ascii=False), file=sys.stderr, flush=True)
    except Exception:
        pass


def audit_log(event: str, **fields) -> None:
    """把切换/删除/导入/重启等敏感操作写入 stderr → journal，供事后核查。"""
    rec = {"ts": int(time.time()), "event": event}
    for key, val in fields.items():
        if val is None or val == "" or val is False:
            continue
        rec[key] = str(val)[:180]
    try:
        print("agy-switch audit " + json.dumps(rec, ensure_ascii=False),
              file=sys.stderr, flush=True)
    except Exception:
        pass


_METRICS_LOCK = threading.Lock()
_METRICS = {"requests": {}, "latency": [], "watch": {}}


def _record_request(status: int, ms: float) -> None:
    """记录一次 API 请求的耗时与状态码（环形保留最近 500 个样本）。"""
    with _METRICS_LOCK:
        key = str(status)
        _METRICS["requests"][key] = _METRICS["requests"].get(key, 0) + 1
        samples = _METRICS["latency"]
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
    with _METRICS_LOCK:
        req = dict(_METRICS["requests"])
        lat = list(_METRICS["latency"])
        watch = dict(_METRICS["watch"])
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
        st = load_store()
        accounts = len(st.get("accounts") or {})
    except BaseException as exc:
        _note_error("store", exc)
        store_ok = False
    try:
        running = len(agy_pids())
    except Exception:
        running = -1
    try:
        free_gb = round(shutil.disk_usage(str(HOME)).free / (1024 ** 3), 1)
    except OSError:
        free_gb = -1
    try:
        profiles = profile_list()
        profile_count = len(profiles)
        profile_running = sum(1 for p in profiles if p.get("status") == "running")
    except Exception:
        profile_count = profile_running = -1
    return {
        "ok": store_ok,
        "version": VERSION,
        "uptime": int(now() - STARTED_AT),
        "pid": os.getpid(),
        "accounts": accounts,
        "profiles": profile_count,
        "profiles_running": profile_running,
        "store_ok": store_ok,
        "errors": dict(_ERROR_COUNTS),
        "http": _http_metrics(),
        "store_mtime": _store_mtime_ns(),
        "agy_running": running,
        "config_dir": str(CONFIG_DIR),
        "disk_free_gb": free_gb,
        "quota_refresh": {
            "fail_streak": int(_QUOTA_REFRESH.get("fail_streak") or 0),
            "last_error": _QUOTA_REFRESH.get("last_error") or "",
            "retry_in": max(0, int(float(_QUOTA_REFRESH.get("retry_not_before") or 0.0) - now())),
        },
        "switch_check": dict(_SWITCH_CHECK),
        "usage": dict(_LAST_USAGE_STATS),
    }


class LocalHTTPServer(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64


class UIHandler(http.server.BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(30)

    server_version = "agy-switch/" + VERSION
    flows = LOGIN_FLOWS
    flows_lock = LOGIN_LOCK

    def version_string(self) -> str:
        return "agy-switch"

    def log_message(self, fmt, *args):  # 静音；_send 只记失败/变更请求
        pass

    def _guard(self, *, api: bool) -> bool:
        """本地 API 防护：Host 白名单（防 DNS rebinding）+ CSRF 头校验 + 会话令牌。"""
        if not host_allowed(self.headers.get("Host") or ""):
            self._json({"error": "禁止访问：Host 不受信任"}, 403)
            return False
        if not fetch_site_allowed(self.headers.get("Sec-Fetch-Site") or "", api=api):
            self._json({"error": "禁止跨站访问"}, 403)
            return False
        origin = self.headers.get("Origin") or ""
        if origin and not origin_allowed(origin):
            self._json({"error": "禁止跨站访问"}, 403)
            return False
        if api:
            token = (self.headers.get(TOKEN_HEADER) or "").strip()
            expect = getattr(self.server, "agy_token", "") or ""
            if not token:
                self._json({"error": "未授权：缺少访问令牌（请在 UI 页面内操作）"}, 401)
                return False
            if not (expect and secrets.compare_digest(token, expect)):
                # 服务重启会换发令牌，旧页面拿的是上一进程的令牌
                self._json({"error": "未授权：令牌已失效（服务重启过），刷新页面即可"}, 401)
                return False
        return True

    def _send(self, status: int, body: bytes, ctype: str):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for key, val in security_headers().items():
            self.send_header(key, val)
        self.end_headers()
        cost_ms = (time.perf_counter() - getattr(self, "_t0", time.perf_counter())) * 1000
        log_all = os.environ.get("AGY_SWITCH_HTTP_LOG") == "all"
        if log_all or status >= 400 or getattr(self, "command", "") == "POST" or cost_ms >= 800:
            try:
                print("agy-switch http %s %s %s %.0fms" % (
                    getattr(self, "command", "-"),
                    (getattr(self, "path", "") or "").split("?", 1)[0], status, cost_ms),
                    file=sys.stderr, flush=True)
            except Exception:
                pass
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, data, status: int = 200):
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")
        try:
            _record_request(status, (time.perf_counter() - getattr(self, "_t0", time.perf_counter())) * 1000.0)
        except Exception:
            pass

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        if length > MAX_BODY_BYTES:
            raise BodyTooLarge("请求体 %d 字节，超过上限 %d" % (length, MAX_BODY_BYTES))
        try:
            return json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return {}

    def do_GET(self):
        self._t0 = time.perf_counter()
        path = urllib.parse.urlsplit(self.path)
        try:
            if path.path == "/healthz":
                if not self._guard(api=False):
                    return
                self._json({"ok": True, "version": VERSION,
                            "uptime": int(now() - STARTED_AT)})
                return
            if not self._guard(api=path.path.startswith("/api/")):
                return
            if path.path in ("/", "/index.html"):
                html = (STATE_HTML.replace("__AGY_VERSION__", agy_version())
                                    .replace("__APP_BUILD__", VERSION)
                                    .replace("__AGY_TOKEN_VALUE__", getattr(self.server, "agy_token", "")))
                self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
            elif path.path == "/api/health":
                self._json(health_payload())
            elif path.path == "/api/state":
                force = "force=1" in (path.query or "")
                with file_lock():
                    store = get_store()
                    capture_live(store)
                    save_store(store)
                payload = state_payload(store, force_quota=force)
                payload["app_version"] = VERSION
                self._json(payload)
            elif path.path == "/api/calls":
                qs = dict(urllib.parse.parse_qsl(path.query or ""))
                try:
                    days = max(1, min(90, int(qs.get("days", "7"))))
                    limit = max(1, min(2000, int(qs.get("limit", "200"))))
                    offset = max(0, min(10 ** 7, int(qs.get("offset", "0"))))
                except ValueError:
                    days, limit, offset = 7, 200, 0
                self._json(calls_payload(days=days, limit=limit, offset=offset,
                                         account=(qs.get("account") or "").strip(),
                                         kind=(qs.get("kind") or "").strip()))
            elif path.path == "/api/requests":
                qs = dict(urllib.parse.parse_qsl(path.query or ""))
                try:
                    raw_days = (qs.get("days") or "7").strip().lower()
                    days = 0 if raw_days in ("all", "0", "全部") else max(1, min(3650, int(raw_days)))
                    page = max(1, int(qs.get("page", "1")))
                    size = max(1, min(500, int(qs.get("size", "50"))))
                except ValueError:
                    days, page, size = 7, 1, 50
                try:
                    status = int(qs.get("status") or 0)
                except ValueError:
                    status = 0
                with file_lock():
                    store = get_store()
                timeline = request_account_timeline(store)
                self._json(agy_request_log(days=days, page=page, size=size,
                                           model=(qs.get("model") or "").strip(), status=status,
                                           account=(qs.get("account") or "").strip(),
                                           switch_log=timeline))
            elif path.path == "/api/usage":
                qs = dict(urllib.parse.parse_qsl(path.query or ""))
                hours = 0
                try:
                    raw_days = (qs.get("days") or "7").strip().lower()
                    days = 0 if raw_days in ("all", "0", "全部") else max(1, min(3650, int(raw_days)))
                    raw_hours = (qs.get("hours") or "").strip()
                    if raw_hours:
                        hours = max(1, min(24, int(raw_hours)))
                except ValueError:
                    days, hours = 7, 0
                with file_lock():
                    store = get_store()
                    capture_live(store)
                    save_store(store)
                quotas = cached_quotas(store)
                if store["accounts"] and quota_stale_ids(store):
                    refresh_quota_in_background()
                self._json(usage_payload(store, quotas, days=days, hours=hours))
            elif path.path == "/api/settings":
                with file_lock():
                    store = get_store()
                self._json({
                    "ok": True,
                    "settings": load_settings(store),
                    "daemon": agy_daemon_status_cached(),
                    "accounts": len(store["accounts"]),
                })
            elif path.path == "/api/account/token":
                qs = dict(urllib.parse.parse_qsl(path.query or ""))
                aid = qs.get("id") or ""
                with file_lock():
                    store = get_store()
                acct = store["accounts"].get(aid)
                if not acct:
                    return self._json({"error": "账号不存在"}, 404)
                cred = acct.get("credential") or {}
                tok = (cred.get("token") or {}).get("access_token") or ""
                audit_log("token_view", id=aid, email=account_email(acct))
                self._json({
                    "ok": True, "id": aid, "email": account_email(acct),
                    "access_token": tok,
                    "expires_at": account_expiry(acct),
                    "expires_text": human_left(account_expiry(acct)) if account_expiry(acct) else "",
                    "token_type": (cred.get("token") or {}).get("token_type") or "",
                    "scope": cred.get("scope") or "",
                    "auth_method": cred.get("auth_method") or "",
                    "has_refresh_token": bool((cred.get("token") or {}).get("refresh_token")),
                    "id_token_email": cred.get("id_token_email") or "",
                })
            elif path.path == "/api/agy/sessions":
                qs = dict(urllib.parse.parse_qsl(path.query or ""))
                try:
                    limit = max(5, min(200, int(qs.get("limit", "60"))))
                except ValueError:
                    limit = 60
                sessions = agy_running_sessions(fresh=(qs.get("force") or "") == "1")
                self._json({
                    "ok": True,
                    **sessions,
                    "conversations": list_conversations(limit),
                    "agy_version": agy_version(),
                    "can_restart": bool(sessions.get("running_count")),
                })
            elif path.path == "/api/conversations":
                qs = dict(urllib.parse.parse_qsl(path.query or ""))
                try:
                    limit = max(1, min(100, int(qs.get("limit", "20"))))
                except ValueError:
                    limit = 20
                self._json({
                    "ok": True, "db": str(CONVERSATION_DB),
                    "exists": CONVERSATION_DB.exists(),
                    "conversations": list_conversations(limit),
                })
            elif path.path == "/api/conversation":
                qs = dict(urllib.parse.parse_qsl(path.query or ""))
                cid = (qs.get("id") or "").strip()
                if not cid:
                    return self._json({"ok": False, "error": "缺少 id"}, 400)
                before = qs.get("before")
                try:
                    before_idx = int(before) if before else None
                except ValueError:
                    before_idx = None
                try:
                    limit = max(10, min(400, int(qs.get("limit", "120"))))
                except ValueError:
                    limit = 120
                data = read_conversation(cid, before=before_idx, limit=limit)
                if not data.get("ok"):
                    # 与 token / add-poll 等路由保持一致：资源不存在返回 404
                    return self._json(data, 404)
                self._json(data)
            elif path.path == "/api/profiles":
                self._json({"ok": True, "profiles": profile_list()})
            elif path.path == "/api/agy/daemon":
                self._json({"ok": True, "daemon": agy_daemon_status()})
            elif path.path == "/api/export":
                qs = dict(urllib.parse.parse_qsl(path.query or ""))
                with_creds = qs.get("creds", "1").lower() not in ("0", "false", "no")
                with file_lock():
                    store = get_store()
                self._json(export_store_payload(store, include_creds=with_creds))
            elif path.path == "/api/update/check":
                qs = dict(urllib.parse.parse_qsl(path.query or ""))
                self._json(dict(ok=True, **check_update(force=(qs.get("force") or "") == "1")))
            elif path.path == "/api/import/sources":
                live_email = ""
                try:
                    cred = read_live_credential()
                    if cred:
                        live_email = account_claims(cred).get("email") or ""
                except Exception:
                    pass
                am_rows = []
                try:
                    am_rows = [{k: v for k, v in it.items() if not k.startswith("_")}
                               for it in am_accounts()]
                except Exception:
                    am_rows = []
                self._json({"live_email": live_email,
                            "live_path": str(LIVE_TOKEN),
                            "ccswitch": [str(CC_STORE)] if CC_STORE.exists() else [],
                            "am": {"dir": str(AM_STORE), "accounts": am_rows}})
            elif path.path == "/api/add/poll":
                flow_id = dict(urllib.parse.parse_qsl(path.query)).get("flow", "")
                with self.flows_lock:
                    flow = self.flows.get(flow_id)
                if not flow:
                    return self._json({"error": "登录流程不存在或已结束"}, 404)
                status, data = flow.poll()
                if status == "ok":
                    with store_txn() as store:
                        aid = upsert_live(store, data, touch_active=False)
                        save_store(store)
                    flow.forget()
                    acct = store["accounts"][aid]
                    return self._json({"status": "ok", "email": account_email(acct), "id": aid})
                if status == "error":
                    flow.forget()
                    return self._json({"status": "error", "error": data.get("error")})
                # 回调监听已不可用，或等待超过 2 分钟：提示可以粘贴回调地址手动完成
                manual = (not flow.listener_ok) or (now() - flow.created > 120)
                return self._json({"status": "pending", "manual": manual})
            else:
                self._json({"error": "not found"}, 404)
        except SystemExit as exc:
            self._json({"error": str(exc)}, 400)
        except Exception as exc:
            _note_error("http_get", exc)
            audit_log("http_error", method="GET", path=path.path,
                      error="%s: %s" % (type(exc).__name__, exc))
            self._json({"error": "内部错误（详情见服务日志）"}, 500)

    def do_POST(self):
        self._t0 = time.perf_counter()
        path = urllib.parse.urlsplit(self.path).path
        try:
            if not self._guard(api=True):
                return
            if (self.headers.get("Content-Length") or "0").strip() not in ("0", ""):
                ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if ctype != "application/json":
                    self._json({"error": "Content-Type 必须是 application/json"}, 415)
                    return
            if path == "/api/switch":
                payload = self._body()
                try:
                    prewarm_credential(get_store(), str(payload.get("id") or ""))
                except Exception:
                    pass
                with store_txn() as store:
                    settings = load_settings(store)
                    keyring = bool(payload["keyring"]) if "keyring" in payload else settings["keyring"]
                    full_sync = bool(payload["full_sync"]) if "full_sync" in payload else settings["full_sync"]
                    restart = bool(payload["restart"]) if "restart" in payload else settings["restart_after_switch"]
                    conv_hint = str(payload.get("conversation") or "").strip()
                    if not CONV_ID_RE.match(conv_hint):
                        conv_hint = ""
                    target = switch_to(payload.get("id", ""), store, verbose=False,
                                       keyring=keyring, full_sync=full_sync, restart=restart,
                                       conversation=conv_hint)
                    save_store(store)
                audit_log("switch", id=target.get("id"), email=account_email(target),
                          restarted=bool(target.get("_switch_restarted")))
                verify_switch_async(account_email(target))
                rr = target.get("_switch_restarted") or {}
                try:
                    notify_if_enabled(store, "已切换账号",
                                      account_email(target) + "（agy 新会话生效）",
                                      tag="switch:" + account_email(target), ttl=60)
                except Exception:
                    pass
                running_now = len(agy_pids())
                warn_text = target.get("_switch_warning") or ""
                if running_now and not rr:
                    warn_text = (warn_text + "；" if warn_text else "") + (
                        "还有 %d 个 agy 会话在用旧账号，点右上「重启 agy 会话」后新账号才生效" % running_now)
                resume = {}
                if bool(payload.get("resume")) and not rr:
                    conv = str(payload.get("conversation") or "").strip()
                    if conv and not CONV_ID_RE.match(conv):
                        resume = {"ok": False, "error": "conversation 需要完整 UUID",
                                  "fallback": "agy -c"}
                    else:
                        if not conv:
                            rows = list_conversations(1)
                            conv = rows[0]["id"] if rows else ""
                        if conv:
                            detail = read_conversation(conv, limit=1) or {}
                            resume = open_terminal(conversation=conv,
                                                   cwd=(detail.get("workspace") or ""))
                            resume["conversation"] = conv
                            resume["title"] = detail.get("title") or ""
                            resume.setdefault("fallback", "agy --conversation " + conv)
                        else:
                            resume = {"ok": False, "error": "本地没有可续接的对话",
                                      "fallback": "agy -c"}
                self._json({"ok": True, "email": account_email(target), "id": target["id"],
                            "verified": bool(target.get("_switch_verified")),
                            "warning": warn_text,
                            "running": running_now, "restarted": rr, "resume": resume})
            elif path == "/api/account/update":
                body = self._body()
                aid = body.get("id") or ""
                label = body.get("label")
                disabled = body.get("disabled")
                tags = _clean_tags(body.get("tags")) if "tags" in body else None
                group = _clean_group(body.get("group")) if "group" in body else None
                sort_order = _clean_sort_order(body.get("sort_order")) if "sort_order" in body else None
                if "tags" in body and (not isinstance(body.get("tags"), list)
                                       or any(not isinstance(t, str) for t in body.get("tags", []))):
                    self._json({"error": "tags 必须是字符串数组"}, 400)
                    return
                if "group" in body and body.get("group") is not None and not isinstance(body.get("group"), str):
                    self._json({"error": "group 必须是字符串或 null"}, 400)
                    return
                if isinstance(label, str):
                    label = label.strip()[:40]
                prios = {}
                for _k in ("priority", "priority_gemini", "priority_claude"):
                    if _k not in body:
                        continue
                    _raw = body.get(_k)
                    if _raw in (None, ""):
                        prios[_k] = None
                        continue
                    _n = _clean_priority(_raw)
                    if _n is None:
                        return self._json({"error": _k + " 必须是 1–100 的整数"}, 400)
                    prios[_k] = _n
                with store_txn() as store:
                    acct = store["accounts"].get(aid)
                    if not acct:
                        return self._json({"error": "账号不存在"}, 404)
                    if label is not None:
                        if label:
                            acct["custom_label"] = label
                        else:
                            acct.pop("custom_label", None)
                    if tags is not None:
                        acct["tags"] = tags
                    if group is not None:
                        if group:
                            acct["group"] = group
                        else:
                            acct.pop("group", None)
                    if sort_order is not None:
                        acct["sort_order"] = sort_order
                    if disabled is not None:
                        if bool(disabled):
                            acct["disabled"] = True
                        else:
                            acct.pop("disabled", None)
                    for _k, _v in prios.items():
                        if _v is None:
                            acct.pop(_k, None)
                        else:
                            acct[_k] = _v
                    save_store(store)
                    self._json({
                        "ok": True, "id": aid,
                        "label": acct.get("custom_label") or "",
                        "tags": _clean_tags(acct.get("tags")),
                        "group": _clean_group(acct.get("group")),
                        "sort_order": _clean_sort_order(acct.get("sort_order")),
                        "disabled": bool(acct.get("disabled")),
                        "priority": account_priority(acct),
                    })
            elif path == "/api/account/order":
                body = self._body()
                order = body.get("order")
                if (not isinstance(order, list) or not order
                        or any(not isinstance(aid, str) or not aid for aid in order)):
                    self._json({"error": "order 必须是非空账号 ID 数组"}, 400)
                    return
                with store_txn() as store:
                    try:
                        reorder_accounts(store, order)
                    except ValueError as exc:
                        self._json({"error": str(exc)}, 400)
                        return
                audit_log("account_order", count=len(order))
                self._json({"ok": True, "order": order})
            elif path == "/api/profiles/start":
                body = self._body()
                needle = str(body.get("account") or body.get("id") or "").strip()
                if not needle:
                    self._json({"error": "缺少账号"}, 400)
                    return
                conv = str(body.get("conversation") or "").strip()
                args = ["--conversation", conv] if CONV_ID_RE.match(conv) else []
                result = profile_start(needle, args)
                audit_log("profile_start", account=needle, pid=result.get("pid"))
                self._json(result)
            elif path == "/api/profiles/stop":
                body = self._body()
                needle = str(body.get("account") or body.get("id") or "").strip()
                if not needle:
                    self._json({"error": "缺少账号"}, 400)
                    return
                result = profile_stop(needle)
                audit_log("profile_stop", account=needle, stopped=result.get("stopped"))
                self._json(result)
            elif path == "/api/profiles/config/clone":
                body = self._body()
                needle = str(body.get("account") or body.get("id") or "").strip()
                force = body.get("force", False)
                if not needle or not isinstance(force, bool):
                    self._json({"error": "参数错误"}, 400)
                    return
                try:
                    result = profile_clone_config(needle, force=force)
                except ValueError as exc:
                    self._json({"error": str(exc)}, 409)
                    return
                audit_log("profile_clone_config", account=needle)
                self._json(result)
            elif path == "/api/terminal/open":
                body = self._body()
                conv = (body.get("conversation") or "").strip()
                cwd = (body.get("cwd") or "").strip()
                if not cwd and conv:
                    # 指定会话时优先 cd 回它记录的工作区，文件工具的相对路径才是对的
                    cwd = conversation_cwd(conv)
                self._json(open_terminal(conversation=conv, cwd=cwd))
            elif path == "/api/agy/daemon/restart":
                self._json(restart_agy_daemon())
            elif path == "/api/agy/restart":
                body = self._body()
                conv = (body.get("conversation") or "").strip()
                raw_targets = body.get("targets")
                targets = raw_targets if isinstance(raw_targets, list) else None
                rr = restart_agy_sessions(conversation=conv if CONV_ID_RE.match(conv) else "",
                                          targets=targets)
                audit_log("restart_agy", conversation=conv or "", killed=rr["killed"],
                          respawned=len(rr.get("respawned") or []),
                          targets=len(targets or []))
                self._json({"ok": True, "count": rr["killed"], "respawned": rr["respawned"],
                            "terminal": rr.get("terminal") or {}, "total": rr["total"],
                            "resolved": rr.get("resolved") or {},
                            "targeted": bool(rr.get("targeted"))})
            elif path == "/api/remove":
                payload = self._body()
                with store_txn() as store:
                    aid = payload.get("id")
                    if aid not in store["accounts"]:
                        return self._json({"error": "账号不存在"}, 404)
                    account = store["accounts"].pop(aid)
                    if store.get("active") == aid:
                        store["active"] = None
                    save_store(store)
                audit_log("remove_account", id=aid, email=account_email(account))
                self._json({"ok": True, "email": account_email(account)})
            elif path == "/api/eligibility/check":
                with store_txn() as store:
                    result = check_agy_eligibility(store)
                self._json(result)
            elif path == "/api/quota/refresh":
                qs = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                one = (qs.get("id") or [""])[0].strip()
                body = self._body()
                ids = body.get("ids") if isinstance(body, dict) else None
                with file_lock():
                    store = get_store()
                if one:
                    acct = store["accounts"].get(one)
                    if not acct:
                        return self._json({"error": "账号不存在"}, 404)
                    quotas = {one: quota_for(store, acct, force=True)}
                elif ids is not None:
                    if (not isinstance(ids, list) or not ids or len(ids) > 200
                            or any(not isinstance(aid, str) or not aid for aid in ids)):
                        self._json({"error": "ids 必须是 1–200 个账号 ID"}, 400)
                        return
                    ids = list(dict.fromkeys(ids))
                    missing = [aid for aid in ids if aid not in store["accounts"]]
                    if missing:
                        self._json({"error": "账号不存在: " + ", ".join(missing[:3])}, 404)
                        return
                    quotas = quota_all(store, force=True, account_ids=ids)
                else:
                    quotas = quota_all(store, force=True)
                record_quota_history(store, quotas, min_interval=0)
                low = []
                try:
                    for aid, q in quotas.items():
                        if not isinstance(q, dict) or q.get("error"):
                            continue
                        acct = store["accounts"].get(aid) or {}
                        for b in _flat_buckets(q):
                            rem = b.get("remaining")
                            if rem is not None and float(rem) < 0.2:
                                low.append((account_email(acct), b.get("label") or "", float(rem)))
                                break
                    for mail, label, rem in low[:3]:
                        notify_if_enabled(store, "额度不足",
                                          "%s 的 %s 仅剩 %d%%" % (mail, label or "额度", round(rem * 100)),
                                          tag="low:" + mail)
                except Exception:
                    pass
                self._json({"ok": True, "count": len(quotas), "low": [x[0] for x in low]})
            elif path == "/api/settings":
                payload = self._body()
                updates = {}
                for key in DEFAULT_SETTINGS:
                    if key not in payload:
                        continue
                    try:
                        updates[key] = _coerce_setting(key, payload[key])
                    except (TypeError, ValueError):
                        self._json({"error": friendly_setting_error(key)}, 400)
                        return
                with store_txn() as store:
                    settings = load_settings(store)
                    settings.update(updates)
                    store["settings"] = settings
                audit_log("settings", keys=",".join(sorted(updates)))
                self._json({"ok": True, "settings": settings})
            elif path == "/api/quota/history/clear":
                removed = 0
                try:
                    if QUOTA_HISTORY_PATH.exists():
                        removed = QUOTA_HISTORY_PATH.stat().st_size
                        QUOTA_HISTORY_PATH.unlink()
                except OSError:
                    pass
                with _SNAP_LOCK:
                    _LAST_SNAP.clear()
                self._json({"ok": True, "removed_bytes": removed})
            elif path == "/api/import/apply":
                body = self._body()
                if body.get("kind") == "full":
                    try:
                        payload = parse_store_payload(str(body.get("json") or ""))
                        mode = str(body.get("mode") or "merge")
                        overwrite = bool(body.get("overwrite"))
                        if body.get("dry_run"):
                            with file_lock():
                                store = load_store()
                            result = import_store_payload(store, payload, mode=mode, overwrite=overwrite)
                        else:
                            with store_txn() as store:
                                result = import_store_payload(store, payload, mode=mode, overwrite=overwrite)
                            audit_log("import", kind="full", mode=mode,
                                      added=len(result["added"]), updated=len(result["updated"]))
                    except ValueError as exc:
                        self._json({"error": str(exc)}, 400)
                        return
                    self._json({"ok": True, **result})
                    return

                skipped: list[str] = []

                def _apply():
                    added = []
                    with store_txn() as store:
                        if body.get("kind") == "live":
                            aid = capture_live(store, silent=True)
                            if aid:
                                added.append(account_email(store["accounts"][aid]))
                        elif body.get("kind") == "ccswitch":
                            # 安全：HTTP 层不接受请求指定路径，只读固定来源
                            paths = [CC_STORE] if CC_STORE.exists() else []
                            for p in paths:
                                try:
                                    added.extend(import_ccswitch_store(store, p))
                                except Exception as exc:
                                    added.append("错误: " + str(exc)[:80])
                        elif body.get("kind") == "am":
                            emails = body.get("emails") or []
                            if isinstance(emails, str):
                                emails = [emails]
                            added.extend(import_am_accounts(store, emails or None,
                                                            overwrite=bool(body.get("overwrite")),
                                                            skipped=skipped))
                        elif body.get("kind") == "batch":
                            raw = (body.get("json") or "").strip()
                            try:
                                payload = json.loads(raw)
                            except json.JSONDecodeError as exc:
                                raise SystemExit(f"JSON 解析失败: {exc}")
                            items = payload if isinstance(payload, list) else [payload]
                            for item in items:
                                if not isinstance(item, dict):
                                    continue
                                cred = item.get("credential") if "credential" in item else item
                                if not isinstance(cred, dict) or not isinstance(cred.get("token"), dict):
                                    continue
                                aid = upsert_live(store, cred, touch_active=False)
                                added.append(account_email(store["accounts"][aid]))
                        save_store(store)
                    return added

                added = _apply()
                audit_log("import", kind=body.get("kind") or "", added=len(added))
                self._json({"ok": True, "added": added, "skipped": skipped})
            elif path == "/api/add/complete":
                body = self._body()
                flow_id = str(body.get("flow") or "")
                url = str(body.get("url") or "").strip()
                with self.flows_lock:
                    flow = self.flows.get(flow_id)
                if not flow:
                    return self._json({"error": "登录流程不存在或已超时，请重新点「登录新账号」再试"}, 404)
                params = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
                if params.get("state") and params.get("state") != flow.state:
                    return self._json({"error": "state 不匹配：这条回调地址不属于当前登录流程"}, 400)
                code = params.get("code") or ""
                if not code:
                    return self._json({"error": "URL 里没有 code 参数，请复制浏览器地址栏里的完整回调地址"}, 400)
                try:
                    cred = flow.exchange(code)
                except Exception as exc:
                    flow.forget()
                    return self._json({"error": "兑换失败：" + str(exc)}, 400)
                with store_txn() as store:
                    aid = upsert_live(store, cred, touch_active=False)
                    save_store(store)
                flow.forget()
                acct = store["accounts"][aid]
                return self._json({"ok": True, "email": account_email(acct), "id": aid})
            elif path == "/api/add/start":
                with self.flows_lock:
                    _prune_login_flows()
                flow = LoginFlow().start()  # start() 内部持久化
                with self.flows_lock:
                    self.flows[flow.state] = flow
                    for key in list(self.flows)[:-5]:
                        old = self.flows.pop(key)
                        try:
                            if old.sock is not None:
                                old.sock.close()
                        except OSError:
                            pass
                    _save_login_flows()
                self._json({"flow_id": flow.state, "auth_url": flow.auth_url,
                            "expires_in": LOGIN_TIMEOUT})
            else:
                self._json({"error": "not found"}, 404)
        except SystemExit as exc:
            self._json({"error": str(exc)}, 400)
        except ReauthNeeded as exc:
            self._json({"error": str(exc)}, 400)
        except BodyTooLarge as exc:
            self._json({"error": str(exc)}, 413)
        except Exception as exc:
            _note_error("http_post", exc)
            audit_log("http_error", method="POST", path=path,
                      error="%s: %s" % (type(exc).__name__, exc))
            self._json({"error": "内部错误（详情见服务日志）"}, 500)


def _prewarm_usage_cache() -> None:
    for days in (1, 7, 30, 90, 180, 360):
        try:
            agy_token_usage(days)
            agy_token_events(days, limit=120)
        except Exception:
            pass


def serve(port: int = 3799, open_browser: bool = False, host: str = "127.0.0.1") -> None:
    if not host_allowed(host):
        raise SystemExit(f"拒绝绑定非本机地址 {host}：这个工具管理本机 OAuth 凭据，不应暴露到局域网。")
    secure_paths()
    for candidate in range(port, port + 20):
        if open_browser and ui_alive(host, candidate):
            url = f"http://{host}:{candidate}/"
            print(bold("  agy-switch UI ") + cyan(url) + dim("  (已在运行，直接打开)"))
            threading.Timer(0.4, lambda: webbrowser.open(url)).start()
            return
        try:
            httpd = LocalHTTPServer((host, candidate), UIHandler)
            break
        except OSError:
            continue
    else:
        raise SystemExit(f"端口 {port}-{port + 19} 都被占用")
    httpd.agy_token = secrets.token_urlsafe(32)
    url = f"http://{host}:{candidate}/"
    print(bold("  agy-switch UI ") + cyan(url))
    print(dim("  Ctrl-C 退出。账号库: " + str(STORE_PATH)))
    _load_login_flows()
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    threading.Thread(target=_serve_watch_loop, name="agy-watch", daemon=True).start()
    # 预热常用日期范围，避免第一次切换时重复扫描会话库
    threading.Thread(target=_prewarm_usage_cache, name="agy-usage-warm", daemon=True).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n" + dim("bye"))
    finally:
        httpd.server_close()


# ---------------------------------------------------------------- 隔离运行与并行实例

def _profile_path(account_id: str) -> Path:
    aid = re.sub(r"[^A-Za-z0-9._-]", "_", str(account_id))[:64]
    return PROFILE_DIR / aid


def _read_profile_manifest(profile: Path) -> dict:
    try:
        data = json.loads((profile / "profile.json").read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_profile_manifest(profile: Path, data: dict) -> None:
    atomic_write(profile / "profile.json", json_dumps(data), 0o600)


def _prepare_profile(store: dict, target: dict) -> Path:
    profile = _profile_path(target["id"])
    cli_dir = profile / "antigravity-cli"
    profile.mkdir(parents=True, exist_ok=True)
    os.chmod(profile, 0o700)
    token_path = cli_dir / "antigravity-oauth-token"
    if token_path.exists():
        try:
            existing = json.loads(token_path.read_text("utf-8"))
        except (OSError, ValueError):
            existing = None
        if existing:
            aid, _ = find_account(store, existing)
            if aid is None:
                same_token = ((existing.get("token") or {}).get("refresh_token") ==
                              (target.get("credential") or {}).get("token", {}).get("refresh_token"))
                if not same_token:
                    raise ValueError("实例目录已被其他账号占用")
            elif aid != target["id"]:
                raise ValueError("实例目录已被其他账号占用")
    cli_dir.mkdir(parents=True, exist_ok=True)
    atomic_write(token_path, json_dumps(target["credential"]), 0o600)
    link = profile / "config"
    if SHARED_CONFIG.exists() and not link.exists():
        try:
            link.symlink_to(SHARED_CONFIG, target_is_directory=True)
        except OSError:
            pass
    live_settings = CLI_DIR / "settings.json"
    if live_settings.exists() and not (cli_dir / "settings.json").exists():
        try:
            shutil.copy2(live_settings, cli_dir / "settings.json")
        except OSError:
            pass
    manifest = _read_profile_manifest(profile)
    manifest.update({"version": 1, "account_id": target["id"],
                     "created_at": manifest.get("created_at") or int(now()),
                     "config_mode": manifest.get("config_mode") or "shared"})
    _write_profile_manifest(profile, manifest)
    return profile


def _sync_profile_token(profile: Path) -> None:
    try:
        cred = json.loads((profile / "antigravity-cli" / "antigravity-oauth-token").read_text("utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(cred, dict):
        return
    with store_txn() as store:
        upsert_live(store, cred, touch_active=False)


def _proc_start_time(pid: int) -> int:
    try:
        raw = Path(f"/proc/{pid}/stat").read_text("utf-8")
        return int(raw[raw.rfind(")") + 2:].split()[19])
    except (OSError, ValueError, IndexError):
        return 0


def _profile_processes(profile: Path) -> list[dict]:
    wanted = os.path.realpath(profile)
    out = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        try:
            argv = (entry / "cmdline").read_bytes().split(b"\0")
            args = [x.decode("utf-8", "replace") for x in argv if x]
        except OSError:
            continue
        if not args or os.path.basename(args[0]) not in ("agy", "antigravity"):
            continue
        if not any(arg.startswith("--gemini_dir=") and
                   os.path.realpath(arg.split("=", 1)[1]) == wanted for arg in args[1:]):
            continue
        try:
            pgid = os.getpgid(pid)
        except OSError:
            pgid = pid
        out.append({"pid": pid, "pgid": pgid, "start_time": _proc_start_time(pid)})
    return out


def profile_list() -> list[dict]:
    with file_lock():
        store = get_store()
    by_path = {_profile_path(aid): acct for aid, acct in store["accounts"].items()}
    rows = []
    try:
        entries = list(PROFILE_DIR.iterdir())
    except OSError:
        return rows
    for profile in entries:
        if not profile.is_dir() or profile.is_symlink():
            continue
        acct = by_path.get(profile)
        procs = _profile_processes(profile)
        manifest = _read_profile_manifest(profile)
        rows.append({
            "profile_id": profile.name,
            "account_id": acct["id"] if acct else manifest.get("account_id"),
            "email": account_email(acct) if acct else "",
            "label": account_label(acct) if acct else profile.name,
            "path": str(profile),
            "config_mode": manifest.get("config_mode") or "shared",
            "status": "running" if procs else "stopped",
            "pid": procs[0]["pid"] if procs else None,
            "processes": len(procs),
        })
    rows.sort(key=lambda x: (not bool(x["account_id"]), x["label"].lower()))
    return rows


def profile_start(needle: str, agy_args: list[str] | None = None) -> dict:
    with file_lock():
        store = get_store()
        target = resolve_account(store, needle)
    prewarm_credential(store, target["id"])
    with file_lock():
        store = get_store()
        target = store["accounts"][target["id"]]
    profile = _prepare_profile(store, target)
    running = _profile_processes(profile)
    if running:
        return {"ok": True, "status": "running", "pid": running[0]["pid"], "profile": str(profile)}
    log_path = profile / "run.log"
    fd = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    cmd = [agy_binary(), f"--gemini_dir={profile}"] + list(agy_args or [])
    try:
        proc = subprocess.Popen(cmd, stdout=fd, stderr=subprocess.STDOUT,
                                start_new_session=True, close_fds=True)
    except FileNotFoundError as exc:
        os.close(fd)
        raise SystemExit("找不到 agy 可执行文件") from exc
    finally:
        os.close(fd)
    return {"ok": True, "status": "running", "pid": proc.pid, "profile": str(profile)}


def profile_stop(needle: str) -> dict:
    with file_lock():
        store = get_store()
        target = resolve_account(store, needle)
    profile = _profile_path(target["id"])
    procs = _profile_processes(profile)
    for proc in procs:
        if _proc_start_time(proc["pid"]) != proc["start_time"]:
            continue
        try:
            if proc["pgid"] == proc["pid"]:
                os.killpg(proc["pgid"], 15)
            else:
                os.kill(proc["pid"], 15)
        except OSError:
            pass
    deadline = time.time() + 3
    while time.time() < deadline and _profile_processes(profile):
        time.sleep(0.1)
    for proc in _profile_processes(profile):
        if _proc_start_time(proc["pid"]) != proc["start_time"]:
            continue
        try:
            if proc["pgid"] == proc["pid"]:
                os.killpg(proc["pgid"], 9)
            else:
                os.kill(proc["pid"], 9)
        except OSError:
            pass
    _sync_profile_token(profile)
    return {"ok": True, "status": "stopped", "stopped": len(procs), "profile": str(profile)}


def profile_clone_config(needle: str, force: bool = False) -> dict:
    with file_lock():
        store = get_store()
        target = resolve_account(store, needle)
    profile = _profile_path(target["id"])
    if _profile_processes(profile):
        raise ValueError("实例运行中，不能克隆配置")
    if not SHARED_CONFIG.exists():
        raise ValueError("共享配置目录不存在")
    dest = profile / "config"
    if dest.is_dir() and not dest.is_symlink() and not force:
        raise ValueError("实例已有独立配置目录，需要 force 才能覆盖")
    profile.mkdir(parents=True, exist_ok=True)
    tmp = profile / (".config-clone-" + secrets.token_hex(4))
    try:
        shutil.copytree(SHARED_CONFIG, tmp, symlinks=True)
        os.chmod(tmp, 0o700)
        if dest.is_symlink() or dest.is_file():
            dest.unlink()
        elif dest.exists():
            shutil.rmtree(dest)
        os.replace(tmp, dest)
    finally:
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
    manifest = _read_profile_manifest(profile)
    manifest.update({"version": 1, "account_id": target["id"],
                     "created_at": manifest.get("created_at") or int(now()),
                     "config_mode": "cloned"})
    _write_profile_manifest(profile, manifest)
    return {"ok": True, "config_mode": "cloned", "profile": str(profile)}


def run_isolated(needle: str, agy_args: list[str]) -> int:
    with file_lock():
        store = get_store()
        target = resolve_account(store, needle)
        ensure_fresh(store, target)
        save_store(store)
    profile = _prepare_profile(get_store(), target)
    agy_bin = agy_binary()
    cmd = [agy_bin, f"--gemini_dir={profile}"] + agy_args
    print(dim("  隔离配置目录: " + str(profile)))
    print(dim("  账号: " + account_label(target)))
    try:
        return subprocess.call(cmd)
    except FileNotFoundError:
        raise SystemExit("找不到 agy 可执行文件")
    finally:
        _sync_profile_token(profile)


# ---------------------------------------------------------------- CLI

def _statusline_bucket_label(bucket: dict) -> str:
    label = str(bucket.get("label") or bucket.get("id") or "")
    if "5" in label and ("小时" in label or "5h" in label.lower()):
        return "5h"
    if "周" in label or "week" in label.lower():
        return "周"
    return (label.split(" ")[-1] or label)[:6]


def statusline_data() -> dict:
    """单行状态的数据源：当前号、最紧额度、今日用量、自动切号开关。"""
    store = get_store()
    acct = (store.get("accounts") or {}).get(store.get("active") or "") or {}
    quotas = cached_quotas(store) if acct else {}
    buckets = [b for b in _flat_buckets(quotas.get(acct.get("id")) or {})
               if isinstance(b.get("remaining"), (int, float))
               and not isinstance(b.get("remaining"), bool)]
    tight = min(buckets, key=lambda b: float(b["remaining"])) if buckets else None
    usage = agy_token_usage(1)
    day = (usage.get("days_data") or {}).get(datetime.now().strftime("%Y-%m-%d")) or {}
    tokens = sum(int(day.get(k) or 0) for k in ("in", "out", "thoughts"))
    with _METRICS_LOCK:
        watch = dict(_METRICS.get("watch") or {})
    try:
        auto_switch = bool(load_settings(store).get("auto_switch"))
    except Exception:
        auto_switch = False
    return {
        "active": bool(acct),
        "email": account_email(acct) if acct else "",
        "id": acct.get("id") or "",
        "bucket": ({"label": _statusline_bucket_label(tight),
                    "remaining": int(round(float(tight["remaining"]) * 100))} if tight else None),
        "today_tokens": tokens,
        "today_cost": round(float(day.get("cost") or 0), 2),
        "auto_switch": auto_switch,
        "watch": watch,
    }


def _fmt_tokens(n: int) -> str:
    if n >= 1_000_000:
        return "%.1fM" % (n / 1e6)
    if n >= 1_000:
        return "%.1fk" % (n / 1e3)
    return str(n)


def statusline_text(data: dict | None = None, color: bool = False) -> str:
    d = data or statusline_data()
    if not d.get("active"):
        return cli_tr("● 未选择账号")
    parts = [str(d.get("email") or "").split("@")[0] or "?"]
    bucket = d.get("bucket")
    if bucket:
        pct = int(bucket["remaining"])
        seg = "%s %d%%" % (bucket["label"], pct)
        if color:
            code = "31" if pct < 20 else ("33" if pct < 50 else "32")
            seg = "\033[%sm%s\033[0m" % (code, seg)
        parts.append(seg)
    parts.append(cli_tr("今日 %s tok" % _fmt_tokens(int(d.get("today_tokens") or 0))))
    if d.get("today_cost"):
        parts.append("$%.2f" % float(d["today_cost"]))
    parts.append(cli_tr("切号" + ("开" if d.get("auto_switch") else "关")))
    return cli_tr("● " + " · ".join(parts))


def cmd_statusline(args) -> int:
    data = statusline_data()
    if getattr(args, "json", False):
        print(json.dumps(data, ensure_ascii=False))
    else:
        print(statusline_text(data=data, color=bool(getattr(args, "color", False))))
    return 0


def cmd_status(args) -> int:
    with file_lock():
        store = get_store()
        capture_live(store, silent=True)
        save_store(store)
    if getattr(args, "json", False):
        if store["accounts"]:
            quota_all(store)          # CLI 要完整输出，先同步填缓存
        print(json.dumps(state_payload(store, allow_background=False),
                         ensure_ascii=False, indent=2))
        return 0
    quotas = quota_all(store) if store["accounts"] else {}
    render_state(store, quotas)
    return 0


def cmd_list(args) -> int:
    with file_lock():
        store = get_store()
        capture_live(store, silent=True)
        save_store(store)
    quotas = {} if args.no_quota else quota_all(store)
    if args.json:
        if store["accounts"] and not args.no_quota:
            quota_all(store)      # 同上：CLI 同步填缓存
        print(json.dumps(state_payload(store, allow_background=False),
                         ensure_ascii=False, indent=2))
        return 0
    render_state(store, quotas)
    return 0


def pick_account(store: dict) -> str:
    accounts = list(store["accounts"].values())
    if not accounts:
        raise SystemExit("账号库是空的：先 `agy-switch import` 或 `agy-switch add`")
    live = read_live_credential()
    live_email = (account_claims(live).get("email") if live else "") or ""
    print()
    for idx, acct in enumerate(accounts, 1):
        mark = green("●") if account_email(acct).lower() == live_email.lower() else " "
        print(f"  {mark} {idx}) {account_label(acct)}")
    print()
    while True:
        try:
            raw = input("  切换到哪个账号？[1-%d / q] " % len(accounts)).strip()
        except EOFError:
            raise SystemExit("已取消")
        if raw.lower() in ("q", "quit", "exit"):
            raise SystemExit("已取消")
        if raw.isdigit() and 1 <= int(raw) <= len(accounts):
            return accounts[int(raw) - 1]["id"]
        print(yellow("  输入无效"))


def switch_launch_plan(args, *, interactive: bool, restarted: bool) -> tuple:
    """决定切完号后要不要在当前终端把 agy 续起来，返回 (argv, reason)。

    agy 只在进程启动时绑定账号，所以「切号 + 续接」唯一诚实的形态是：
    凭据落地并核对后，把当前终端 exec 成 `agy -c`（或指定会话）——
    这不是重启 agy，而是这次切换的收尾动作。

    - 交互终端：默认收尾（--switch-only 可只切）。
    - 非交互/脚本：默认只切，不擅自拉起 TUI（显式 -c / --conversation 才续接）。
    - 已经用 --restart 在原窗口重启过会话：不再另开一个，避免同一账号两个会话。
    """
    if restarted:
        return None, "restarted"
    if getattr(args, "switch_only", False):
        return None, "switch-only"
    conversation = str(getattr(args, "conversation", None) or "").strip()
    if conversation:
        return ["--conversation", conversation], "conversation"
    if getattr(args, "continue_after", False):
        return ["--continue"], "flag"
    if interactive:
        return ["--continue"], "interactive"
    return None, "non-interactive"


def cmd_use(args) -> int:
    # 选号（--best 可能要拉额度）和续期都是网络操作，放在全局锁之外：
    # 锁内只做凭据写入与账号库事务，避免 Google 变慢时把所有 CLI/UI 一起卡住。
    store = get_store()
    account = args.account
    if getattr(args, "best", False):
        if account:
            raise SystemExit("--best 不能和账号参数一起用")
        quotas = cached_quotas(store)
        if quota_stale_ids(store):
            quotas = quota_all(store, force=True)
        rec = recommend_account(store, quotas).get("overall")
        if not rec:
            raise SystemExit("没有可用账号：要么都不可用，要么额度还没取到")
        account = rec["id"]
        print(dim("  智能选号：" + rec["email"] + "（综合余量 " + str(rec["score"]) + "%）"))
    if not account:
        if not sys.stdin.isatty():
            raise SystemExit("缺少账号参数（非交互环境请写序号/邮箱）")
        account = pick_account(store)
    if not args.no_refresh:
        prewarm_credential(store, account)
    with file_lock():
        store = get_store()
        try:
            target = switch_to(account, store, sync=not args.no_sync,
                               do_refresh=not args.no_refresh, force=args.force,
                               keyring=args.keyring, full_sync=args.full_sync,
                               restart=args.restart,
                               conversation=(getattr(args, "conversation", None) or ""))
            save_store(store)
        except SystemExit:
            raise
        except ReauthNeeded as exc:
            raise SystemExit(str(exc))
    if args.verify:
        print(dim("  验证登录…"))
        code = verify_login()
        if code != 0:
            print(red("  验证失败：agy models 没跑通，检查日志或重新登录"))
            return code
    rr = target.get("_switch_restarted") or {}
    restarted = (bool(rr.get("respawned")) or int(rr.get("killed") or 0) > 0
                 or bool((rr.get("terminal") or {}).get("ok")))
    interactive = sys.stdin.isatty() and sys.stdout.isatty()
    resume_args, reason = switch_launch_plan(args, interactive=interactive, restarted=restarted)
    if reason == "restarted":
        print(dim("  续接已在原地重启的会话里完成，不再另开一个"))
        return 0
    if not resume_args:
        return 0
    agy_bin = agy_binary()
    print(green("  切号完成，正在用新账号续接对话：") + " agy " + " ".join(resume_args))
    sys.stdout.flush()
    try:
        os.execv(agy_bin, [agy_bin] + resume_args)
    except OSError as exc:
        print(red(f"  无法启动 agy: {exc}"))
        print(dim("  手动续接: agy " + " ".join(resume_args)))
        return 1
    return 0


def cmd_conv(args) -> int:
    """阅读某个 agy 会话的内容。"""
    target = str(args.conversation or "").strip()
    if not target:
        rows = list_conversations(20)
        if not rows:
            raise SystemExit("没有找到本地对话历史")
        target = rows[0]["id"]
    if not CONV_ID_RE.fullmatch(target):
        rows = list_conversations(100)
        hit = [c for c in rows if c["id"].startswith(target) or c["short"] == target]
        if not hit:
            raise SystemExit("找不到会话: " + target)
        target = hit[0]["id"]
    limit = max(10, min(400, int(getattr(args, "limit", 120) or 120)))
    data = read_conversation(target, limit=limit)
    if not data.get("ok"):
        raise SystemExit(data.get("error") or "读取失败")
    if getattr(args, "json", False):
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    print()
    print(bold("  " + str(data.get("title") or "(无标题)")))
    print(dim("  %s · %s 步 · db %.1f MB · 最近 %s" % (
        target, data.get("steps_total"), (data.get("db_size") or 0) / 1048576.0,
        data.get("modified_text") or "-")))
    if data.get("workspace"):
        print(dim("  工作区: " + str(data["workspace"])))
    print()
    labels = {"user": "你", "assistant": "agy", "tool": "工具", "error": "错误"}
    for m in data.get("messages") or []:
        when = _fmt_dt(m.get("ts") or 0)
        head = labels.get(m.get("role"), m.get("role") or "?")
        tool = ("·" + m["tool"]) if m.get("tool") else ""
        print(dim("[%s] " % when) + bold(head + tool))
        body = (m.get("text") or "").strip() or (m.get("command") or "").strip()
        for line in body.splitlines()[:40]:
            print("  " + line[:200])
        if len(body.splitlines()) > 40:
            print(dim("  …（更多内容请用 --json 或 Web 阅读器）"))
        print()
    if data.get("has_more"):
        print(dim("  更早的消息: agy-switch conv %s --limit %d（当前显示最近 %d 条）" % (
            target[:8], min(400, limit * 2), len(data.get("messages") or []))))
    return 0


def _dur_text(seconds: float) -> str:
    sec = int(abs(seconds))
    if sec < 60:
        return "%d 秒" % sec
    minutes = sec // 60
    if minutes < 60:
        return "%d 分钟" % minutes
    hours, minutes = divmod(minutes, 60)
    if hours < 48:
        return "%d 小时 %d 分" % (hours, minutes)
    return "%d 天 %d 小时" % (hours // 24, hours % 24)


def cmd_verify(args) -> int:
    """自检：账号库 / 实时凭据 / 凭据可续期性 / 环境；--quota 顺带验额度接口。"""
    problems = 0
    warns = 0
    checks: list[dict] = []

    def add(name: str, ok: bool, detail: str = "", level: str = "error") -> None:
        nonlocal problems, warns
        if not ok:
            if level == "warn":
                warns += 1
            else:
                problems += 1
        checks.append({"name": name, "ok": bool(ok), "level": level, "detail": detail})

    store = get_store()
    accounts = list(store["accounts"].values())
    add("账号库", True, "%d 个账号 · %s" % (len(accounts), STORE_PATH))
    emails = [account_email(a).lower() for a in accounts]
    dup = sorted({e for e in emails if emails.count(e) > 1 and e})
    add("重复账号", not dup, ("重复: " + ", ".join(dup[:5])) if dup else "无重复邮箱")
    broken = []
    reauth = []
    for acct in accounts:
        tok = (acct.get("credential") or {}).get("token") or {}
        if not tok.get("access_token") and not tok.get("refresh_token"):
            broken.append(account_email(acct))
        if acct.get("requires_reauth"):
            reauth.append(account_email(acct))
    add("账号凭据完整", not broken, ("缺 token: " + ", ".join(broken[:5])) if broken else "全部有凭据",
        "error")
    add("需要重新登录的账号", not reauth, ("%d 个: " % len(reauth) + ", ".join(reauth[:5])) if reauth else "无",
        "warn")

    live = read_live_credential()
    claims = account_claims(live) if live else {}
    live_email = claims.get("email") or ""
    add("agy 实时凭据", bool(live), str(LIVE_TOKEN) if live else "读不到 " + str(LIVE_TOKEN))
    add("实时账号", bool(live_email), live_email or "凭据里没有邮箱")
    exp = parse_ts(((live or {}).get("token") or {}).get("expiry")) if live else None
    if exp:
        left = exp - now()
        add("实时期限", left > 0,
            ("已过期 " + _dur_text(-left) + "，agy 下次请求会自动续期") if left <= 0 else "剩 " + _dur_text(left),
            "warn" if left <= 0 else "error")
    rt = bool(((live or {}).get("token") or {}).get("refresh_token"))
    add("实时 refresh_token", rt, "可自动续期" if rt else "缺失，需要重新登录", "warn")
    blocked = [account_email(a) for a in accounts if a.get("agy_eligible") is False]
    if not getattr(args, "quota", False):
        add("agy 资格(缓存)", not blocked,
            ("%d 个 agy 不可用: %s（verify --quota 重新检测）" % (len(blocked), ", ".join(blocked[:5])))
            if blocked else "全部账号 agy 可调度（缓存，verify --quota 重新检测）", "warn")

    active = store.get("active") or ""
    active_acct = store["accounts"].get(active) or {}
    active_email = account_email(active_acct) if active_acct else ""
    mismatch = bool(live_email and active_email and live_email.lower() != active_email.lower())
    add("活跃账号与实时一致", not mismatch,
        ("活跃=%s 实时=%s（旧会话可能已写回）" % (active_email, live_email)) if mismatch else (live_email or "未登录"),
        "warn" if mismatch else "error")

    add("agy 可执行文件", bool(shutil.which("agy") or Path(agy_binary()).exists()), agy_binary())
    parent = LIVE_TOKEN.parent
    add("凭据目录可写", os.access(str(parent), os.W_OK), str(parent))
    add("工具版本", True, "agy-switch v%s · agy %s" % (VERSION, agy_version()))

    if getattr(args, "quota", False) and accounts:
        quotas = quota_all(store, force=True)
        failed = [account_email(a) for aid, a in store["accounts"].items()
                  if (quotas.get(aid) or {}).get("error")]
        add("额度接口", not failed, ("失败: " + ", ".join(failed[:5])) if failed else
            "%d 个账号全部返回正常" % len(quotas), "warn")
        blocked = [account_email(a) for a in store["accounts"].values() if a.get("agy_eligible") is False]
        add("agy 资格", not blocked,
            ("%d 个 agy 不可用: %s" % (len(blocked), ", ".join(blocked[:5])))
            if blocked else "全部账号 agy 可调度", "warn")

    if getattr(args, "json", False):
        print(json.dumps({"ok": problems == 0, "problems": problems, "warnings": warns,
                          "checks": checks}, ensure_ascii=False, indent=2))
    else:
        print()
        print(bold("  agy-switch 自检"))
        print(dim("  账号库 %s" % STORE_PATH))
        print()
        for c in checks:
            if c["ok"]:
                mark = green("✓")
            else:
                mark = yellow("!") if c["level"] == "warn" else red("✗")
            print("  %s %-18s %s" % (mark, c["name"], c["detail"]))
        print()
        if problems:
            print(red("  %d 项需要处理") % problems)
        elif warns:
            print(yellow("  通过，%d 项提醒（不影响切号）") % warns)
        else:
            print(green("  全部通过"))
        print()
    return 0 if problems == 0 else 1


def cmd_conversations(args) -> int:
    limit = getattr(args, "limit", 15) or 15
    rows = list_conversations(limit)
    if not rows:
        print(dim("  没有找到本地对话历史: " + str(CONVERSATION_DB)))
        return 0
    print()
    print(bold("  agy 本地对话（切号后用 --conversation / -c 续接）"))
    print(dim("  " + str(CONVERSATION_DB)))
    print()
    for i, c in enumerate(rows, 1):
        title = c["title"] or "(无标题)"
        print(f"  {i:>2}  {c['short']}  {c['modified_text']:<16} {c['steps']:>5} 步  {title}")
    print()
    print(dim("  续接最近一次: agy -c                # 等价 agy-switch use <账号> -c"))
    print(dim("  续接指定会话: agy --conversation <ID>  # 完整 ID 见上表 short 对应"))
    print(dim("  注意: 已在运行的 agy 进程仍缓存旧账号，先退出旧进程再续接。"))
    return 0


def verify_login() -> int:
    agy_bin = shutil.which("agy") or str(HOME / ".local" / "bin" / "agy")
    try:
        out = subprocess.run([agy_bin, "models"], capture_output=True, text=True, timeout=90)
    except Exception as exc:
        print(red(f"  无法执行 agy models: {exc}"))
        return 1
    text = (out.stdout or "") + (out.stderr or "")
    if out.returncode == 0 and "gemini" in text.lower():
        first = [ln for ln in text.splitlines() if "\t" in ln][:1]
        print(green("  ✓ 登录有效") + dim("  " + (first[0] if first else "")))
        return 0
    print(red("  agy models 输出:"))
    print(dim("  " + "\n  ".join(text.strip().splitlines()[-8:])))
    return out.returncode or 1


def _open_browser(url: str) -> None:
    try:
        webbrowser.open(url)
    except Exception:
        pass


def cmd_add(args) -> int:
    flow = LoginFlow().start()
    print()
    print(bold("  用 Google 登录要添加的 Antigravity 账号"))
    print("  1) 在浏览器打开: " + cyan(flow.auth_url))
    print(dim("     （没自动打开的话，手动复制上面的链接）"))
    print(dim("  2) 选择账号并同意授权；成功后浏览器会显示「登录成功」"))
    threading.Thread(target=_open_browser, args=(flow.auth_url,), daemon=True).start()
    print(dim("  等待授权… Ctrl-C 取消"), flush=True)
    try:
        while True:
            status, data = flow.poll()
            if status == "ok":
                break
            if status == "error":
                raise SystemExit("登录失败: " + (data or {}).get("error", ""))
            time.sleep(0.5)
    except KeyboardInterrupt:
        raise SystemExit("已取消")
    flow.forget()
    with file_lock():
        store = get_store()
        aid = upsert_live(store, data, touch_active=False)
        save_store(store)
        acct = dict(store["accounts"][aid])
    print()
    print(green("  ✓ 已添加 ") + bold(account_label(acct)))
    print(dim("  用 `agy-switch list` 查看，`agy-switch use <邮箱>` 切换。"))
    if args.use_after:
        with file_lock():
            store = get_store()
            switch_to(aid, store)
            save_store(store)
    return 0


def read_credential_file(path: Path) -> dict:
    try:
        data = json.loads(path.read_text("utf-8"))
    except Exception as exc:
        raise SystemExit(f"读不了凭据文件 {path}: {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("token"), dict):
        raise SystemExit(f"{path} 不是 agy 的登录凭据格式")
    return data


def cmd_import(args) -> int:
    source = LIVE_TOKEN
    if getattr(args, "ide", False):
        source = IDE_TOKEN
    elif getattr(args, "path", None):
        source = Path(args.path).expanduser()
    with file_lock():
        store = get_store()
        if source == LIVE_TOKEN:
            aid = capture_live(store, silent=False)
            if not aid:
                raise SystemExit("读不到 agy 当前登录凭据: " + str(LIVE_TOKEN))
        else:
            cred = read_credential_file(source)
            # 别的产品（IDE / 旧版）留下的凭据可能已过期，能续期就先续期
            if not cred.get("id_token_email"):
                claims = account_claims(cred)
                if claims.get("email"):
                    cred["id_token_email"] = claims["email"]
            try:
                exp = parse_ts((cred.get("token") or {}).get("expiry"))
                if exp and exp < now() + 60:
                    refresh_credential(cred)
            except ReauthNeeded:
                pass
            except Exception as exc:
                print(yellow(f"  续期失败（先照原样收录）: {exc}"))
            aid = upsert_live(store, cred, touch_active=False)
            enrich_identity(store["accounts"][aid])
        save_store(store)
        acct = store["accounts"][aid]
    print(green("✓ 已收录 ") + bold(account_label(acct)) + dim(f"  (共 {len(store['accounts'])} 个账号)"))
    print(dim(f"  来源: {source}"))
    return 0


def cmd_refresh(args) -> int:
    with file_lock():
        store = get_store()
        targets = [resolve_account(store, args.account)] if args.account else list(store["accounts"].values())
        if not targets:
            raise SystemExit("账号库是空的")
        failed = 0
        for acct in targets:
            label = account_label(acct)
            try:
                refresh_credential(acct["credential"])
                merge_credential(acct, acct["credential"])
                acct["requires_reauth"] = False
                acct.pop("reauth_reason", None)
                acct["last_refreshed_at"] = int(now())
                exp = account_expiry(acct)
                print(green("✓ ") + label + dim(f"  token 续期到 {datetime.fromtimestamp(exp):%m-%d %H:%M}" if exp else ""))
            except ReauthNeeded as exc:
                acct["requires_reauth"] = True
                acct["reauth_reason"] = str(exc)
                print(red("✗ ") + label + red(f"  {exc}"))
                failed += 1
            except Exception as exc:
                print(red("✗ ") + label + red(f"  {exc}"))
                failed += 1
        save_store(store)
    return 1 if failed else 0


def cmd_models(args) -> int:
    with file_lock():
        store = get_store()
        if not store["accounts"]:
            raise SystemExit("账号库是空的：先 `agy-switch import`")
        if getattr(args, "account", None):
            acct = resolve_account(store, args.account)
        else:
            # 缺省用当前 agy 凭据对应的账号，找不到再退回第一个
            live = read_live_credential()
            live_email = ((account_claims(live).get("email") if live else "") or "").lower()
            acct = next((a for a in store["accounts"].values()
                         if account_email(a).lower() == live_email), None) \
                or list(store["accounts"].values())[0]
    print(bold("模型级额度") + "  " + dim(account_email(acct)))
    data = agy_available_models(store, acct)
    if not data.get("ok"):
        print("  抓取失败:", data.get("error"))
        return 1
    rows = data["rows"]
    if not rows:
        print("  没有返回模型")
        return 0
    for r in rows:
        rem = r["remaining"]
        if rem is None:
            state = dim("无权限 / 无 quotaInfo")
        elif rem <= 0:
            state = red(f"已耗尽 {rem*100:.0f}%")
        elif rem < 0.1:
            state = red(f"剩余 {rem*100:.1f}%")
        else:
            state = green(f"剩余 {rem*100:.0f}%")
        reset = human_countdown(r["reset"]) if r.get("reset") else ""
        print(f"  {r['label']:<34} {state:<22} {dim(reset)}")
    print(dim(f"\n共 {len(rows)} 个模型；无 quotaInfo 表示该账号无该模型权限。"))
    return 0


def cmd_quota(args) -> int:
    with file_lock():
        store = get_store()
        if not store["accounts"]:
            raise SystemExit("账号库是空的：先 `agy-switch import`")
        if args.account:
            targets = [resolve_account(store, args.account)]
        else:
            targets = list(store["accounts"].values())
    failed = 0
    for acct in targets:
        data = quota_for(store, acct, force=not args.cached)
        print()
        print(bold("  " + account_label(acct)) + dim("   " + str(acct["id"])[:40]))
        if data.get("error"):
            print("  " + red(str(data["error"])[:200]))
            vurl = acct.get("ineligible_url") or data.get("ineligible_url")
            if vurl:
                print("  " + dim("需完成验证，链接: ") + vurl)
            failed += 1
            continue
        print("  套餐: " + (data.get("plan") or data.get("tier") or "-")
              + (dim("  [" + str(data.get("tier_kind") or "?") + "]")
                 if data.get("tier_kind") else ""))
        reason = acct.get("ineligible_reason") or data.get("ineligible_reason")
        if reason:
            print("  " + red("不可用于 Antigravity: " + str(reason)[:120]))
            vurl = acct.get("ineligible_url") or data.get("ineligible_url")
            if vurl:
                print("  " + dim("验证链接: ") + vurl)
        if getattr(args, "raw", False):
            print(json.dumps(data.get("raw") or data, ensure_ascii=False, indent=1))
            continue
        for group in data.get("groups") or []:
            fam = group.get("family") or group["name"] or ""
            models = group.get("models") or []
            head = "  " + fam
            if models:
                head += dim("  · " + ", ".join(models))
            elif group.get("description"):
                head += dim("  · " + _short_group_note(group["description"]))
            print(head)
            for b in group["buckets"]:
                name = b.get("label") or b.get("short") or ""
                if b.get("disabled"):
                    print(f"    {name:<18}" + yellow("已停用") + dim("  " +
                          _short_disabled_reason(b.get("disabled_reason") or "")))
                    continue
                remaining = b.get("remaining_pct")
                if remaining is None:
                    print(f"    {name:<18}" + dim("剩余 —"))
                    continue
                left = human_countdown(b.get("reset"))
                tail = dim(f"{left}后重置") if left else ""
                if getattr(args, "used", False):
                    shown = max(0.0, 100.0 - remaining)
                    fill = int(round(shown / 100 * 16))
                    color = green if shown <= 50 else (yellow if shown <= 80 else red)
                    bar = color("█" * fill + "░" * (16 - fill))
                    print(f"    {name:<18}已用 {shown:5.1f}%   {bar}{'  ' + tail if tail else ''}")
                else:
                    fill = int(round(max(0.0, min(100.0, remaining)) / 100 * 16))
                    color = green if remaining >= 50 else (yellow if remaining >= 20 else red)
                    bar = color("█" * fill + "░" * (16 - fill))
                    print(f"    {name:<18}剩余 {remaining:5.1f}%   {bar}{'  ' + tail if tail else ''}")
    print()
    return 1 if failed and len(targets) == 1 else 0


def _usage_markdown(data: dict) -> str:
    """把账本导出成可粘贴的 Markdown（总计 + 模型 + 项目 + 按天）。"""
    t = data.get("totals") or {}
    hit = data.get("cache_hit_rate")
    lines = ["# agy token 账本（近 %s 天）" % data.get("days"), "",
             "- 总 token：%s" % _fmt_tokens(data.get("total_tokens") or 0),
             "- 缓存命中率：%s" % ("—" if hit is None else "%.1f%%" % hit),
             "- 估算成本：$%.2f（缓存节省 $%.2f）" % (t.get("cost") or 0, t.get("saved") or 0),
             "- 生成次数：%s" % (t.get("runs") or 0),
             "", "## 模型", "", "| 模型 | 生成 | 输入 | 缓存读 | 输出 | 思考 | 估算 |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for m in (data.get("models") or [])[:15]:
        lines.append("| %s | %s | %s | %s | %s | %s | $%.2f |" % (
            m.get("model") or "unknown", m.get("runs") or 0, _fmt_tokens(m.get("in") or 0),
            _fmt_tokens(m.get("cached") or 0), _fmt_tokens(m.get("out") or 0),
            _fmt_tokens(m.get("thoughts") or 0), m.get("cost") or 0))
    projects = data.get("projects") or []
    if projects:
        total_tokens = sum(p.get("tokens") or 0 for p in projects) or 1
        lines += ["", "## 项目", "", "| 项目 | 生成 | Token | 占比 | 估算 |", "| --- | ---: | ---: | ---: | ---: |"]
        for p in projects[:15]:
            lines.append("| %s | %s | %s | %.1f%% | $%.2f |" % (
                p.get("name") or "—", p.get("runs") or 0, _fmt_tokens(p.get("tokens") or 0),
                (p.get("tokens") or 0) / total_tokens * 100, p.get("cost") or 0))
    days_data = data.get("days_data") or {}
    day_keys = (data.get("day_labels") or [])[-30:]
    if any((days_data.get(k) or {}).get("cost") for k in day_keys):
        lines += ["", "## 按天", "", "| 日期 | 输入 | 缓存读 | 输出 | 估算 |",
                  "| --- | ---: | ---: | ---: | ---: |"]
        for k in day_keys:
            d = days_data.get(k) or {}
            lines.append("| %s | %s | %s | %s | $%.2f |" % (
                k, _fmt_tokens(d.get("in") or 0), _fmt_tokens(d.get("cached") or 0),
                _fmt_tokens(d.get("out") or 0), d.get("cost") or 0))
    lines += ["", "> 成本按公开 API 单价估算，订阅账号实际不按 token 计费。", ""]
    return "\n".join(lines)


def cmd_usage(args) -> int:
    """agy 真实 token 账本（移植自 tokdash：解析会话库 gen_metadata）。"""
    days = max(1, min(90, getattr(args, "days", 7) or 7))
    data = agy_token_usage(days, force=getattr(args, "fresh", False))
    if getattr(args, "md", None) is not None:
        text = _usage_markdown(data)
        if args.md == "-":
            print(text)
        else:
            out = Path(args.md).expanduser()
            out.write_text(text, encoding="utf-8")
            print(green("  已导出 ") + str(out))
        return 0
    totals = data["totals"]
    if not totals["in"] and not totals["out"] and not totals["cached"]:
        print()
        print(dim("  没有解析到 token 记录（会话库里没有 gen_metadata 数据）"))
        print()
        return 0
    labels = data["day_labels"]
    today_key = labels[-1] if labels else ""
    today = data["days_data"].get(today_key) or {}
    print()
    print(bold("  agy token 账本") + dim(f"   近 {days} 天 · 会话库 {data['files_scanned']} 份"))
    print()
    row = lambda name, d: (f"  {name:<8}" + f"输入 {_fmt_tokens(d.get('in')):>9}"
                           + f"   缓存 {_fmt_tokens(d.get('cached')):>9}"
                           + f"   输出 {_fmt_tokens(d.get('out')):>9}"
                           + f"   思考 {_fmt_tokens(d.get('thoughts')):>8}"
                           + f"   ≈${d.get('cost') or 0:>8.2f}")
    print(row("今日", today))
    print(row(f"{days} 天", totals))
    hit = data.get("cache_hit_rate")
    print()
    print("  缓存命中 " + (green(f"{hit:.1f}%") if hit and hit >= 80 else
                          (yellow(f"{hit:.1f}%") if hit else dim("—")))
          + dim(f"   ·  生成 {totals['runs']:,} 次   ·   总 token {_fmt_tokens(data['total_tokens'])}"))
    models = data.get("models") or []
    if models:
        print()
        print(dim("  模型                                生成       输入       缓存       输出     命中   估算"))
        for m in models[:10]:
            total_in = (m["in"] or 0) + (m["cached"] or 0)
            mhit = f"{m['cached'] / total_in * 100:.0f}%" if total_in else "—"
            name = m["model"][:34]
            print(f"  {name:<34}{m['runs']:>7}{_fmt_tokens(m['in']):>11}{_fmt_tokens(m['cached']):>11}"
                  f"{_fmt_tokens(m['out']):>10}{mhit:>7}   ${m['cost']:>7.2f}")
    print()
    print(dim("  说明：" + data["note"]))
    print()
    return 0


def cmd_import_am(args) -> int:
    """从 Antigravity-Manager（agy manager）导入账号。"""
    source = Path(args.dir).expanduser() if args.dir else AM_STORE
    items = am_accounts(source)
    if not items:
        raise SystemExit("没在 %s 找到 Antigravity-Manager 账号（accounts/*.json）" % source)
    if not args.all and not args.email:
        print(bold("  Antigravity-Manager 账号") + dim("  " + str(source)))
        for it in items:
            state = "禁用" if it.get("disabled") else ("封禁" if it.get("banned") else "正常")
            print("  %-34s %-16s 模型 %2d 条  %s" % (it["email"], it.get("plan") or "—",
                                                    int(it.get("models") or 0), state))
        print(dim("\n  导入全部: agy-switch import-am --all   ·   指定账号: --email a@b.c"))
        return 0
    skipped: list[str] = []
    with file_lock():
        store = get_store()
        added = import_am_accounts(store, None if args.all else args.email, source,
                                   overwrite=bool(args.overwrite), skipped=skipped)
        if added:
            save_store(store)
    if not added:
        hint = ""
        if skipped:
            hint = "（已在账号库 %d 个，需要覆盖加 --overwrite）" % len(skipped)
        print(yellow("  没有新账号可导入" + hint))
        return 0
    print(green("✓ 已从 Antigravity-Manager 导入 %d 个账号" % len(added)))
    for email in added:
        print("  " + email)
    if skipped:
        print(dim("  跳过已存在账号 %d 个（覆盖用 --overwrite）" % len(skipped)))
    print(dim("  额度需刷新后显示：agy-switch quota"))
    return 0


def import_ccswitch_store(store: dict, source: Path) -> list[str]:
    """把 cc-switch 账号库里的 agy 凭据批量搬进当前账号库，返回导入的邮箱列表。"""
    data = json.loads(source.read_text("utf-8"))
    entries = data.get("accounts") or {}
    added: list[str] = []
    for _key, entry in entries.items():
        cred = entry.get("credential") if isinstance(entry, dict) else None
        if not isinstance(cred, dict) or not isinstance(cred.get("token"), dict):
            continue
        cred = json.loads(json.dumps(cred))
        claims = account_claims(cred)
        if not cred.get("id_token_email") and claims.get("email"):
            cred["id_token_email"] = claims["email"]
        exp = parse_ts((cred.get("token") or {}).get("expiry"))
        if exp and exp < now() + 60 and (cred.get("token") or {}).get("refresh_token"):
            try:
                cred = refresh_credential(cred)
            except Exception:
                pass
        try:
            aid = upsert_live(store, cred, touch_active=False)
        except Exception:
            continue
        added.append(account_email(store["accounts"][aid]))
    return added


def cmd_import_ccswitch(args) -> int:
    """把 cc-switch 里已经加好的 agy 账号整批导入（凭据原样搬，过期就先续期）。"""
    source = Path(args.path).expanduser() if args.path else CC_STORE
    if not source.exists():
        raise SystemExit(f"找不到 cc-switch 账号库: {source}")
    try:
        data = json.loads(source.read_text("utf-8"))
    except Exception as exc:
        raise SystemExit(f"读不了 {source}: {exc}")
    entries = data.get("accounts") or {}
    if not entries:
        raise SystemExit(f"{source} 里没有账号")
    added = updated = failed = 0
    print()
    print(bold("  从 cc-switch 导入 agy 账号") + dim(f"   {source}  ({len(entries)} 个)"))
    with file_lock():
        store = get_store()
        for _key, entry in entries.items():
            cred = entry.get("credential") if isinstance(entry, dict) else None
            if not isinstance(cred, dict) or not isinstance(cred.get("token"), dict):
                print("  " + red("✗") + f" 跳过一条无法识别的记录 ({_key[:12]})")
                failed += 1
                continue
            cred = json.loads(json.dumps(cred))  # deep copy
            claims = account_claims(cred)
            email = claims.get("email") or entry.get("email") or "?"
            if not cred.get("id_token_email") and claims.get("email"):
                cred["id_token_email"] = claims["email"]
            notes = []
            exp = parse_ts((cred.get("token") or {}).get("expiry"))
            if exp and exp < now() + 60:
                try:
                    refresh_credential(cred)
                    claims = account_claims(cred)
                    email = claims.get("email") or email
                    notes.append("已续期")
                except ReauthNeeded as exc:
                    notes.append(f"需重新登录（{exc}）")
                except Exception as exc:
                    notes.append(f"续期失败（{exc}）")
            existing_id, existing = find_account(store, cred)
            existing_exp = account_expiry(existing) if existing else None
            new_exp = parse_ts((cred.get("token") or {}).get("expiry"))
            if existing and existing_exp and (not new_exp or existing_exp > new_exp + 60):
                # 本地那份更新，保留；只补身份信息
                merge_identity_only(existing, cred)
                aid, is_new = existing_id, False
                notes.append("保留本地更新的令牌")
            else:
                aid = upsert_live(store, cred, touch_active=False)
                enrich_identity(store["accounts"][aid])
                is_new = existing is None
            acct = store["accounts"][aid]
            needs_reauth = any(n.startswith("需重新登录") for n in notes)
            if needs_reauth:
                acct["requires_reauth"] = True
                acct["reauth_reason"] = "refresh_token 失效"
            if is_new:
                added += 1
            else:
                updated += 1
            mark = green("+") if is_new else cyan("↻")
            print(f"  {mark} {account_label(acct):32} " + (dim("，".join(notes)) if notes else ""))
        merged = dedupe_store(store)
        save_store(store)
    print()
    if merged:
        print(dim(f"  合并了 {len(merged)} 条同一账号的重复记录"))
    print(green(f"完成：新增 {added}，更新 {updated}，跳过 {failed}") + dim(f"  账号库共 {len(store['accounts'])} 个"))
    print(dim("  用 `agy-switch list` 看全部账号和额度，`agy-switch serve --open` 打开界面。"))
    print()
    return 0 if failed == 0 else 1


def merge_identity_only(acct: dict, cred: dict) -> None:
    claims = account_claims(cred)
    if claims.get("email"):
        acct["email"] = claims["email"]
    if claims.get("sub"):
        acct.setdefault("sub", claims["sub"])
    if claims.get("name"):
        acct.setdefault("name", claims["name"])
    if claims.get("picture"):
        acct.setdefault("picture", claims["picture"])


def cmd_dedupe(_args) -> int:
    with file_lock():
        store = get_store()
        before = len(store["accounts"])
        merged = dedupe_store(store)
        save_store(store)
    print(green("✓ 完成") + f"：合并 {len(merged)} 条，账号 {before} → {len(store['accounts'])}")
    for keep_id, removed_id in merged:
        print(dim(f"  保留 {keep_id[:20]} ← 合并 {removed_id[:20]}"))
    return 0


def cmd_remove(args) -> int:
    with file_lock():
        store = get_store()
        target = resolve_account(store, args.account)
        label = account_label(target)
        if not args.yes:
            print(f"要删除 {label}？(y/N) ", end="", flush=True)
            answer = sys.stdin.readline().strip().lower()
            if answer not in ("y", "yes"):
                print("已取消")
                return 1
        store["accounts"].pop(target["id"], None)
        if store.get("active") == target["id"]:
            store["active"] = None
        save_store(store)
    print(green("✓ 已删除 ") + label + dim("  (不影响 agy 当前登录)"))
    return 0


def ui_alive(host: str, port: int) -> bool:
    """后端存活探测：只能走公开的 /healthz。

    /api/* 从 0.11.0 起要求会话令牌，用它探测会把「正在运行」误判成「没起来」，
    进而让 `agy-switch app` 重复起服务、失败后报「后端没起来」。
    """
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/healthz", timeout=1.5) as resp:
            if resp.status != 200:
                return False
            data = json.loads(resp.read() or b"{}")
            return bool(data.get("ok"))
    except Exception:
        return False


# ---------------------------------------------------------------- 桌面应用壳
# 竞品（cc-switch / Antigravity-Manager）是 Tauri 桌面应用，我们是本地 Web 服务。
# 这里用浏览器 --app 模式补上「应用感」：独立窗口、无地址栏、任务栏图标、Alt-Tab、
# 双击即开，后端一行不改。
APP_NAME = "Antigravity 账号切换"
APP_WIN_BROWSERS = [
    (r"C:\Program Files\Google\Chrome\Application\chrome.exe", "Chrome"),
    (r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe", "Chrome"),
    (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", "Edge"),
    (r"C:\Program Files\Microsoft\Edge\Application\msedge.exe", "Edge"),
]


def on_wsl() -> bool:
    try:
        return "microsoft" in platform.release().lower()
    except Exception:
        return False


def win_env(var: str) -> str:
    """取 Windows 环境变量。中文 Windows 的 cmd.exe 输出 GBK，不能按 UTF-8 解码。"""
    try:
        out = subprocess.run(["cmd.exe", "/c", "echo %" + var + "%"],
                             capture_output=True, timeout=10)
    except Exception:
        return ""
    raw = out.stdout or b""
    text = ""
    for enc in ("utf-8", "gbk", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except (UnicodeDecodeError, LookupError):
            continue
    for line in reversed(text.splitlines()):
        line = line.strip().replace("\r", "")
        # 只认形如 C:\Users\... 的绝对路径，避开警告/乱码行
        if len(line) > 3 and line[1] == ":" and line[2] in ("\\", "/"):
            return line.replace("/", "\\")
    return ""


def win_to_wsl_path(path: str) -> str:
    try:
        out = subprocess.run(["wslpath", "-u", path], capture_output=True,
                             text=True, timeout=10)
        return out.stdout.strip()
    except Exception:
        return ""


def ensure_ui(port: int = 3799, host: str = "127.0.0.1", wait: float = 15.0) -> bool:
    """确保 UI 后端在跑：先 systemd 用户服务，起不来再自己拉一个。"""
    if ui_alive(host, port):
        return True
    started = False
    if shutil.which("systemctl"):
        started = subprocess.call(
            ["systemctl", "--user", "start", "agy-switch-ui.service"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0
    deadline = time.time() + wait
    while time.time() < deadline:
        if ui_alive(host, port):
            return True
        time.sleep(0.25)
    if started:
        return False
    logf = open(os.path.join(tempfile.gettempdir(), "agy-switch-ui.log"), "ab")
    subprocess.Popen([sys.executable, os.path.abspath(__file__), "serve",
                      "--port", str(port), "--host", host],
                     stdout=logf, stderr=logf, start_new_session=True)
    deadline = time.time() + wait
    while time.time() < deadline:
        if ui_alive(host, port):
            return True
        time.sleep(0.25)
    return False


def app_profile_dir_win() -> str:
    base = (win_env("LOCALAPPDATA") or r"C:\Users\Public\AppData\Local").rstrip("\\")
    return base + "\\agy-switch\\app-profile"


def pick_win_browser(desired: str = "auto"):
    for win_path, name in APP_WIN_BROWSERS:
        if desired not in ("auto", name.lower()):
            continue
        linux_path = win_to_wsl_path(win_path)
        if linux_path and os.path.exists(linux_path):
            return name, linux_path
    return None, None


def pick_linux_browser(desired: str = "auto"):
    names = ("google-chrome", "chromium", "chromium-browser", "microsoft-edge")
    for name in names:
        if desired not in ("auto", name.split("-")[0], "chrome", "edge"):
            continue
        path = shutil.which(name)
        if path:
            return name, path
    cache = os.path.expanduser("~/.cache/ms-playwright")
    if os.path.isdir(cache):
        for entry in sorted(os.listdir(cache), reverse=True):
            if not entry.startswith("chromium-"):
                continue
            cand = os.path.join(cache, entry, "chrome-linux64", "chrome")
            if os.path.exists(cand):
                return "chromium", cand
    return None, None


def launch_app_window(url: str, browser: str = "auto", size: str = "1280,900") -> tuple:
    """以 --app 模式打开独立窗口，返回 (浏览器名, Popen 或 None)。"""
    common = ["--app=" + url, "--window-size=" + size, "--no-first-run",
              "--no-default-browser-check", "--disable-session-crashed-bubble"]
    if on_wsl() and browser in ("auto", "chrome", "edge"):
        name, exe = pick_win_browser(browser)
        if name and exe:
            args = [exe] + common + ["--user-data-dir=" + app_profile_dir_win()]
            try:
                proc = subprocess.Popen(args, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL, start_new_session=True)
                return name, proc
            except Exception:
                pass
    name, exe = pick_linux_browser(browser)
    if not exe:
        return None, None
    profile = str(CONFIG_DIR / "app-profile")
    os.makedirs(profile, exist_ok=True)
    args = [exe] + common + ["--user-data-dir=" + profile,
                             "--class=agy-switch", "--name=agy-switch"]
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True)
    return name, proc


def write_icon_assets(quiet: bool = False) -> dict:
    """生成 PNG / ICO 图标（有 PIL 时）。"""
    out = {}
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return out
    assets = os.path.join(
        os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"),
        "agy-switch", "assets")
    try:
        os.makedirs(assets, exist_ok=True)
        S = 1024
        img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        grad = Image.new("RGB", (S, S))
        gd = ImageDraw.Draw(grad)
        for y in range(S):
            t = y / (S - 1)
            gd.line([(0, y), (S, y)], fill=(int(0x25 + (0x4f - 0x25) * t),
                                           int(0x63 + (0x46 - 0x63) * t),
                                           int(0xeb + (0xe5 - 0xeb) * t)))
        mask = Image.new("L", (S, S), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, S - 1, S - 1],
                                               radius=int(S * 0.22), fill=255)
        img.paste(grad, (0, 0), mask)
        d = ImageDraw.Draw(img)
        w = S
        d.polygon([(w * 0.50, w * 0.20), (w * 0.735, w * 0.72), (w * 0.633, w * 0.72),
                   (w * 0.50, w * 0.415), (w * 0.367, w * 0.72), (w * 0.265, w * 0.72)],
                  fill=(255, 255, 255, 255))
        r2 = int(w * 0.078)
        cx, cy = int(w * 0.72), int(w * 0.31)
        d.ellipse([cx - r2, cy - r2, cx + r2, cy + r2], fill=(0x34, 0xd3, 0x99, 255))
        png = os.path.join(assets, "agy-switch.png")
        img.resize((512, 512), Image.LANCZOS).save(png)
        ico = os.path.join(assets, "agy-switch.ico")
        img.save(ico, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        out = {"png": png, "ico": ico}
        if not quiet:
            print(green("✓ 图标: ") + dim(assets))
    except Exception as exc:
        if not quiet:
            print(yellow("! 图标生成失败: " + str(exc)))
    return out


def _write_win_launcher(icons: dict) -> bool:
    """创建 Windows 侧隐藏控制台启动脚本 + 桌面/开始菜单快捷方式。"""
    local = win_env("LOCALAPPDATA")
    userprof = win_env("USERPROFILE")
    if not local or not userprof:
        print(yellow("! 取不到 Windows 路径，跳过快捷方式"))
        return False
    app_dir_win = local + "\\agy-switch"
    app_dir = win_to_wsl_path(app_dir_win)
    if not app_dir:
        return False
    os.makedirs(app_dir, exist_ok=True)
    ico_win = ""
    if icons.get("ico"):
        ico_win = app_dir_win + "\\agy-switch.ico"
        shutil.copy2(icons["ico"], os.path.join(app_dir, "agy-switch.ico"))
    # VBS：隐藏控制台调起 wsl 里的 agy-switch app
    distro = os.environ.get("WSL_DISTRO_NAME") or "Ubuntu"
    vbs_win = app_dir_win + "\\agy-switch-app.vbs"
    vbs = ('Set sh = CreateObject("WScript.Shell")\r\n'
           'sh.Run "wsl.exe -d ' + distro + ' -e bash -lc ""agy-switch app""", 0, False\r\n')
    with open(os.path.join(app_dir, "agy-switch-app.vbs"), "w", encoding="utf-8-sig") as fh:
        fh.write(vbs)
    # PowerShell 建快捷方式（桌面 + 开始菜单）
    ps_lines = [
        '$ErrorActionPreference = "SilentlyContinue"',
        '$sh = New-Object -ComObject WScript.Shell',
        '$targets = @(',
        '  (Join-Path "' + userprof + '" "Desktop\\' + APP_NAME + '.lnk"),',
        '  (Join-Path "' + userprof + '" "AppData\\Roaming\\Microsoft\\Windows\\Start Menu\\Programs\\'
        + APP_NAME + '.lnk")',
        ')',
        'foreach ($t in $targets) {',
        '  $dir = Split-Path $t -Parent',
        '  if (!(Test-Path $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }',
        '  $s = $sh.CreateShortcut($t)',
        '  $s.TargetPath = "C:\\Windows\\System32\\wscript.exe"',
        '  $s.Arguments = \'"' + vbs_win + '"\'',
        '  $s.WorkingDirectory = "C:\\Windows\\System32"',
    ]
    if ico_win:
        ps_lines.append('  $s.IconLocation = "' + ico_win + '"')
    ps_lines += [
        '  $s.Description = "' + APP_NAME + '"',
        '  $s.Save()',
        '  Write-Output ("created: " + $t)',
        '}',
    ]
    ps_win = app_dir_win + "\\install-shortcuts.ps1"
    with open(os.path.join(app_dir, "install-shortcuts.ps1"), "w",
              encoding="utf-8-sig") as fh:
        fh.write("\r\n".join(ps_lines) + "\r\n")
    rc = subprocess.call(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                          "-File", ps_win],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if rc == 0:
        print(green("✓ Windows 桌面 + 开始菜单快捷方式"))
        return True
    print(yellow("! 快捷方式创建失败 (exit " + str(rc) + ")"))
    return False


def install_launchers(port: int = 3799) -> int:
    """装 WSL .desktop 启动器 + Windows 快捷方式。"""
    cli = shutil.which("agy-switch") or os.path.abspath(__file__)
    icons = write_icon_assets()
    ok = 0
    apps_dir = os.path.expanduser("~/.local/share/applications")
    icon_dir = os.path.expanduser("~/.local/share/icons/hicolor/256x256/apps")
    os.makedirs(apps_dir, exist_ok=True)
    os.makedirs(icon_dir, exist_ok=True)
    icon_dst = os.path.join(icon_dir, "agy-switch.png")
    if icons.get("png"):
        shutil.copy2(icons["png"], icon_dst)
    desktop = os.path.join(apps_dir, "agy-switch.desktop")
    with open(desktop, "w", encoding="utf-8") as fh:
        fh.write("[Desktop Entry]\nType=Application\nName=" + APP_NAME + "\n"
                 "Comment=一键切换 Antigravity CLI 订阅账号\n"
                 "Exec=" + cli + " app\nIcon=" + icon_dst + "\n"
                 "Terminal=false\nCategories=Development;Utility;\nStartupNotify=false\n")
    os.chmod(desktop, 0o755)
    print(green("✓ WSL 应用菜单启动器: ") + dim(desktop))
    ok += 1
    if on_wsl():
        if _write_win_launcher(icons):
            ok += 1
    else:
        print(dim("  （非 WSL，跳过 Windows 快捷方式）"))
    return ok


def cmd_app(args) -> int:
    port = getattr(args, "port", 3799) or 3799
    host = "127.0.0.1"
    if getattr(args, "install", False):
        install_launchers(port)
        if not getattr(args, "run_after_install", False):
            print()
            print(dim("  以后双击桌面/开始菜单的「" + APP_NAME + "」即可打开，"
                      "或运行 agy-switch app"))
            return 0
    url = "http://" + host + ":" + str(port) + "/"
    if not ui_alive(host, port):
        print(dim("  正在启动后台服务…"))
        if not ensure_ui(port, host):
            print(yellow("! 后端没起来，试试: agy-switch serve"))
            return 1
    name, proc = launch_app_window(url, browser=getattr(args, "browser", "auto"),
                                   size=getattr(args, "size", "1280,900"))
    if not proc:
        print(yellow("! 没找到可用浏览器（Chrome / Edge / Chromium）"))
        print(dim("  改用默认浏览器打开: " + url))
        webbrowser.open(url)
        return 0
    print(green("✓ 已打开应用窗口 (" + str(name) + ")") + dim("  " + url))
    if getattr(args, "wait", False) and proc.poll() is None:
        try:
            proc.wait()
        except KeyboardInterrupt:
            pass
    return 0


def cmd_serve(args) -> int:
    serve(args.port, open_browser=args.open, host=args.host)
    return 0


def cmd_run(args) -> int:
    agy_args = args.agy_args
    if agy_args and agy_args[0] == "--":
        agy_args = agy_args[1:]
    return run_isolated(args.account, agy_args)


def cmd_profile(args) -> int:
    action = args.profile_action
    if action == "list":
        rows = profile_list()
        if args.json:
            print(json.dumps({"ok": True, "profiles": rows}, ensure_ascii=False, indent=2))
        else:
            if not rows:
                print(dim("  还没有并行实例"))
            for row in rows:
                print("%s  %-10s  %s" % (row["status"], row["label"], row["path"]))
        return 0
    if action == "start":
        agy_args = args.agy_args
        if agy_args and agy_args[0] == "--":
            agy_args = agy_args[1:]
        result = profile_start(args.account, agy_args)
    elif action == "stop":
        result = profile_stop(args.account)
    else:
        result = profile_clone_config(args.account, force=args.force)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


# ---------------------------------------------------------------- MCP 控制面
# 定位：让 Claude Code / Codex / DSH 这类编排器在启动 agy 之前「查号、挑号、切号」。
# 只做本地账号调度，绝不转发模型请求（见 README 红线：严禁反代）。
MCP_PROTOCOL_VERSION = "2024-11-05"


def _mcp_pct(v) -> str:
    return "—" if v is None else ("%.0f%%" % (v * 100))


def _mcp_account_id(acct: dict) -> str:
    return acct.get("id") or ""


def _mcp_quotas_by_id(store: dict, quotas: dict) -> dict:
    out = {}
    for aid, quota in (quotas or {}).items():
        out[aid] = quota
    return out


def _mcp_family(quota: dict, ids: tuple):
    bmap = {}
    for b in _flat_buckets(quota or {}):
        if b.get("remaining") is not None:
            bmap[b.get("id")] = float(b["remaining"])
    return _family_score(bmap, ids)


def _mcp_live_email(live_email=None) -> str:
    if live_email is not None:
        return live_email
    cred = read_live_credential() or {}
    return account_claims(cred).get("email") or ""


_MCP_SWITCH_LAST = {"key": None, "ts": 0.0, "text": ""}


def _mcp_tool_defs() -> list:
    return [
        {"name": "agy_status",
         "description": "agy 当前状态：实时登录账号、账号总数、是否有 agy 在跑、推荐账号。",
         "inputSchema": {"type": "object", "properties": {}}},
        {"name": "agy_accounts",
         "description": "列出账号库里的全部账号，以及 Gemini / Claude 两个族当前余量、优先级、是否当前登录。",
         "inputSchema": {"type": "object", "properties": {
             "limit": {"type": "integer", "description": "最多返回几条，默认 30"}}}},
        {"name": "agy_recommend",
         "description": "按「5H 与周额度取小 + 优先级」推荐账号，分 Gemini / Claude / 综合。",
         "inputSchema": {"type": "object", "properties": {
             "refresh": {"type": "boolean", "description": "先强制刷新额度（会联网，几秒）"}}}},
        {"name": "agy_quota",
         "description": "查单个账号的窗口额度与模型级额度。",
         "inputSchema": {"type": "object", "properties": {
             "account": {"type": "string", "description": "邮箱 / id 前缀 / 序号都可"},
             "models": {"type": "integer", "description": "最多列几个模型，默认 12"}},
             "required": ["account"]}},
        {"name": "agy_switch",
         "description": "切换 agy 当前登录账号。默认只返回预览；confirm=true 才真正写入。",
         "inputSchema": {"type": "object", "properties": {
             "account": {"type": "string", "description": "邮箱 / id 前缀 / 序号"},
             "confirm": {"type": "boolean", "description": "true 才执行切换"},
             "restart": {"type": "boolean", "description": "同时重启正在跑的 agy（会中断当前回合）"},
             "conversation": {"type": "string", "description": "要续接的会话 ID"}},
             "required": ["account"]}},
        {"name": "agy_usage",
         "description": "本机 agy 会话的 token / 成本统计（按 API 价估算）。",
         "inputSchema": {"type": "object", "properties": {
             "days": {"type": "integer", "description": "统计最近几天，0=全部，默认 7"}}}},
    ]


def _mcp_call(name: str, args: dict, *, store=None, quotas=None, live_email=None) -> tuple[str, bool]:
    """执行一个 MCP 工具调用。返回 (文本, 是否出错)。不往外发任何模型请求。"""
    args = args or {}
    store = store if store is not None else get_store()
    if quotas is None:
        quotas = cached_quotas(store)

    if name == "agy_status":
        accts = list(store.get("accounts", {}).values())
        live = _mcp_live_email(live_email)
        running = len(agy_running())
        rec = recommend_account(store, quotas).get("overall") or {}
        lines = [
            "实时登录：%s" % (live or "（未登录）"),
            "账号总数：%d（可用 %d）" % (len(accts), sum(
                1 for a in accts if not (a.get("disabled") or a.get("agy_eligible") is False
                                         or a.get("requires_reauth")))),
            "agy 进程：%s" % ("运行中 %d 个" % running if running else "没在跑"),
            "推荐账号：%s" % (rec.get("email") or "（暂无）"),
            "额度缓存：%s" % ("已就绪" if quotas else "还没拉取"),
        ]
        return "\n".join(lines), False

    if name == "agy_accounts":
        limit = max(1, min(200, int(args.get("limit") or 30)))
        live = _mcp_live_email(live_email)
        rows = []
        for a in store.get("accounts", {}).values():
            quota = quotas.get(a.get("id")) or {}
            g = _mcp_family(quota, SCORE_BUCKETS_GEMINI)
            c = _mcp_family(quota, SCORE_BUCKETS_CLAUDE)
            flags = []
            if a.get("disabled"):
                flags.append("停用")
            if a.get("agy_eligible") is False:
                flags.append("agy不可用")
            if a.get("requires_reauth"):
                flags.append("需重登")
            email = account_email(a)
            if live and email.lower() == live.lower():
                flags.append("当前")
            rows.append("%-34s Gemini %-5s Claude %-5s 优先级 %-3s %s" % (
                email, _mcp_pct(g), _mcp_pct(c), account_priority(a), " ".join(flags)))
        rows.sort(key=lambda r: ("当前" not in r, r))
        head = "共 %d 个账号" % len(store.get("accounts", {}))
        return head + "\n" + "\n".join(rows[:limit]), False

    if name == "agy_recommend":
        if args.get("refresh"):
            quotas = quota_all(store, force=True)
        rec = recommend_account(store, quotas)
        if not rec.get("overall"):
            return "没有可用账号（要么都不可用，要么额度还没拉取）", True
        def fmt(k, label):
            r = rec.get(k) or {}
            if not r:
                return "%s：无" % label
            return "%s：%s（%s，优先级 %s）" % (
                label, r.get("email"), _mcp_pct((r.get("score") or 0) / 100.0), r.get("priority"))
        return "\n".join([
            fmt("overall", "综合"),
            fmt("gemini", "Gemini"),
            fmt("claude", "Claude"),
            "候选 %d 个" % rec.get("candidates", 0),
        ]), False

    if name == "agy_quota":
        needle = str(args.get("account") or "").strip()
        if not needle:
            return "缺少 account 参数", True
        target = resolve_account(store, needle)
        quota = quotas.get(target.get("id")) or {}
        limit = max(0, min(200, int(args.get("models") or 12)))
        lines = ["%s（%s）" % (account_email(target), quota.get("plan") or target.get("plan") or "")]
        buckets = _flat_buckets(quota)
        if not buckets:
            lines.append("  还没有额度数据")
        for b in buckets:
            tail = ""
            if b.get("disabled"):
                tail = "（当前窗口停用）"
            elif b.get("reset_in"):
                tail = " · " + str(b["reset_in"]) + "后重置"
            lines.append("  - %s：%s%s" % (b.get("label") or b.get("id"), _mcp_pct(b.get("remaining")), tail))
        models = quota.get("models") or []
        if models and limit:
            lines.append("模型级（前 %d 个，共 %d）：" % (min(limit, len(models)), len(models)))
            for m in models[:limit]:
                lines.append("  - %s：%s" % (m.get("label") or m.get("id"), _mcp_pct(m.get("remaining"))))
        return "\n".join(lines), False

    if name == "agy_switch":
        needle = str(args.get("account") or "").strip()
        if not needle:
            return "缺少 account 参数", True
        target = resolve_account(store, needle)
        live = _mcp_live_email(live_email)
        email = account_email(target)
        restart = bool(args.get("restart"))
        conv = str(args.get("conversation") or "").strip()
        cmd = ("agy --conversation " + conv) if conv else "agy -c"
        if not args.get("confirm"):
            warn = []
            if target.get("agy_eligible") is False:
                warn.append("该账号被标记为 agy 不可用（" + str(
                    target.get("agy_ineligible_code") or target.get("agy_ineligible_reason") or "") + "）")
            if target.get("requires_reauth"):
                warn.append("该账号需要重新登录")
            if restart:
                warn.append("restart=true 会结束正在跑的 agy，当前回合会中断")
            return "\n".join(filter(None, [
                "预览：%s → %s" % (live or "（未登录）", email),
                "切换后启动：%s" % cmd,
                "运行中的 agy：%s" % ("不会被打断" if not restart else "会被重启"),
            ] + warn + ["传 confirm=true 才会真正执行。"])) , False
        key = (needle, email, restart, conv)
        if _MCP_SWITCH_LAST["key"] == key and now() - _MCP_SWITCH_LAST["ts"] < 5:
            return _MCP_SWITCH_LAST["text"] + "\n（5 秒内相同请求，复用上次结果）", False
        with file_lock():
            st2 = get_store() if store is None else store
            switch_to(needle, st2, sync=not args.get("no_sync"), do_refresh=False,
                      verbose=False, restart=restart, conversation=conv)
            save_store(st2)
        running = agy_running()
        tail = ("\n已有 %d 个 agy 在跑，它们要重启才会用上新账号。" % len(running)) if running else ""
        text = "已切换到 %s。%s\n启动命令：%s" % (email, tail, cmd)
        _MCP_SWITCH_LAST.update(key=key, ts=now(), text=text)
        audit_log("mcp_switch", email=email, restart=restart, conversation=conv)
        return text, False

    if name == "agy_usage":
        days = int(args.get("days") if args.get("days") is not None else 7)
        data = agy_token_usage(days)
        t = data.get("totals") or {}
        return "\n".join([
            "范围：%s" % ("全部" if data.get("all") else "近 %d 天" % data.get("days")),
            "Token：%s（输入 %s / 输出 %s / 缓存 %s / 思考 %s）" % (
                f"{data.get('total_tokens', 0):,}", f"{t.get('in', 0):,}", f"{t.get('out', 0):,}",
                f"{t.get('cached', 0):,}", f"{t.get('thoughts', 0):,}"),
            "估价：$%.2f（缓存省下 $%.2f）" % (t.get("cost", 0.0), t.get("saved", 0.0)),
        ]), False

    return "未知工具：%s" % name, True


def cmd_mcp(args) -> int:
    """MCP stdio 服务：只做账号调度，不转发任何模型请求。"""
    if args.print_config:
        cmd = shutil.which("agy-switch") or os.path.abspath(sys.argv[0])
        print(json.dumps({"mcpServers": {"agy-switch": {
            "command": cmd, "args": ["mcp"]}}}, ensure_ascii=False, indent=2))
        return 0
    if args.self_test:
        text, err = _mcp_call("agy_status", {})
        print(("❌ " if err else "") + text)
        return 1 if err else 0
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        mid = msg.get("id")
        method = msg.get("method") or ""
        params = msg.get("params") or {}
        if method == "initialize":
            out = {"protocolVersion": MCP_PROTOCOL_VERSION, "capabilities": {"tools": {}},
                   "serverInfo": {"name": "agy-switch", "version": VERSION}}
        elif method.startswith("notifications/"):
            continue
        elif method == "tools/list":
            out = {"tools": _mcp_tool_defs()}
        elif method == "tools/call":
            name = params.get("name") or ""
            try:
                with contextlib.redirect_stdout(sys.stderr):
                    text, is_err = _mcp_call(name, params.get("arguments") or {})
            except SystemExit as exc:
                text, is_err = str(exc), True
            except Exception as exc:                       # noqa: BLE001
                text, is_err = "执行失败：%s" % exc, True
            out = {"content": [{"type": "text", "text": text}], "isError": bool(is_err)}
        elif method == "ping":
            out = {}
        elif method in ("resources/list", "prompts/list"):
            out = {method.split("/")[0]: []}
        else:
            if mid is None:
                continue
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid,
                                         "error": {"code": -32601, "message": "未知方法 " + method}}) + "\n")
            sys.stdout.flush()
            continue
        if mid is None:
            continue
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": out},
                                    ensure_ascii=False) + "\n")
        sys.stdout.flush()
    return 0


# ---------------------------------------------------------------- 额度耗尽自动切号（watch）

AUTO_SWITCH_COOLDOWN = 600.0
AUTO_SWITCH_MAX_HOPS = 3
QUOTA_EXHAUSTED_RE = re.compile(r"RESOURCE_EXHAUSTED \(code 429\)|quota reached", re.I)


def watch_log_tail(paths, offsets: dict) -> list:
    """读日志新增内容，返回额度耗尽的命中行。offsets 由调用方维护（首次从末尾开始，不翻旧账）。"""
    hits: list = []
    for path in paths:
        key = str(path)
        try:
            with path.open("r", encoding="utf-8", errors="replace") as fh:
                fh.seek(0, os.SEEK_END)
                size = fh.tell()
                off = int(offsets.get(key, 0))
                if size < off:
                    off = 0
                fh.seek(off)
                chunk = fh.read()
                offsets[key] = fh.tell()
        except OSError:
            continue
        for line in chunk.splitlines():
            if QUOTA_EXHAUSTED_RE.search(line):
                hits.append(line.strip()[-300:])
    return hits


def _auto_candidates(store: dict, quotas: dict, reserve: float = 0.0) -> list[dict]:
    candidates = []
    for acct in (store.get("accounts") or {}).values():
        if acct.get("requires_reauth") or acct.get("ineligible_reason") or acct.get("disabled"):
            continue
        if acct.get("agy_eligible") is False:
            continue
        exp = account_expiry(acct)
        if exp and exp < now():
            continue
        quota = quotas.get(acct["id"]) or {}
        if not isinstance(quota, dict) or quota.get("error"):
            continue
        bmap = {b["id"]: float(b["remaining"]) for b in _flat_buckets(quota)
                if b.get("remaining") is not None}
        if not bmap:
            continue
        week = quota_week_value(quota) or {}
        if reserve > 0 and float(week.get("weekly_remaining") or 0) < reserve:
            continue
        gemini = _family_score(bmap, SCORE_BUCKETS_GEMINI)
        claude = _family_score(bmap, SCORE_BUCKETS_CLAUDE)
        scores = [v for v in (gemini, claude) if v is not None]
        if not scores:
            continue
        candidates.append({
            "id": acct["id"], "email": account_email(acct),
            "plan": quota.get("plan") or acct.get("plan") or "",
            "score": round(max(scores) * 100, 1),
            "priority": account_priority(acct),
            "gemini": gemini, "claude": claude,
        })
    return candidates


def pick_auto_target(store: dict, quotas: dict, *, strategy: str = "best",
                     reserve: float = 0.0, state: dict | None = None) -> dict | None:
    """按策略挑一个非当前、满足保留额度的账号。"""
    active = str(store.get("active") or "")
    ordered = _auto_candidates(store, quotas, reserve)
    if strategy == "round_robin":
        ordered.sort(key=lambda c: (c["priority"], -c["score"], c["email"]))
        last = str((state or {}).get("last_target") or "")
        if last:
            for i, cand in enumerate(ordered):
                if cand["id"] == last:
                    ordered = ordered[i + 1:] + ordered[:i + 1]
                    break
    candidates = [c for c in ordered if c["id"] != active]
    if not candidates:
        return None
    if strategy == "priority":
        candidates.sort(key=lambda c: (c["priority"], -c["score"], c["email"]))
    elif strategy != "round_robin":
        candidates.sort(key=lambda c: (-c["score"], c["priority"], c["email"]))
    return candidates[0] if candidates and candidates[0]["score"] > 0 else None


def agy_recent_activity(seconds: int = 120) -> bool | None:
    """True=近期有输出，False=确认空闲，None=日志缺失无法判断。"""
    cutoff = now() - max(10, int(seconds))
    files = _log_files()
    if not files:
        return None
    uncertain = False
    for path in files:
        try:
            if path.stat().st_mtime >= cutoff:
                return True
        except OSError:
            uncertain = True
            continue
    return None if uncertain else False


def auto_switch_react(store: dict, *, dry_run: bool = False, state: dict | None = None,
                      quotas: dict | None = None, cooldown: float | None = None,
                      max_hops: int | None = None, reason: str = "") -> dict:
    """收到额度耗尽信号：策略/空闲/冷却/连切上限 → 选号 → 切号 → 原窗口续接。"""
    settings = load_settings(store)
    cooldown = float(settings["auto_switch_cooldown"] if cooldown is None else cooldown)
    max_hops = int(settings["auto_switch_max_hops"] if max_hops is None else max_hops)
    st = state if state is not None else {}
    t = now()
    last = float(st.get("last_switch") or 0.0)
    hops = int(st.get("hops") or 0)
    if last and t - last < cooldown:
        return {"action": "cooldown", "wait": int(cooldown - (t - last))}
    if hops >= max_hops:
        return {"action": "stopped", "reason": "连续切换 %d 次仍没额度，先停下" % hops}
    if not dry_run and settings["auto_switch_idle_only"] and agy_running():
        activity = agy_recent_activity(settings["auto_switch_idle_seconds"])
        if activity is True:
            return {"action": "busy", "reason": "agy 近期仍在输出，等待空闲后再切"}
        if activity is None:
            return {"action": "busy", "reason": "无法确认 agy 空闲状态，已跳过自动切号"}
    q = quotas if quotas is not None else cached_quotas(store)
    target = pick_auto_target(store, q, strategy=settings["auto_switch_strategy"],
                              reserve=settings["auto_switch_reserve"], state=st)
    if not target:
        return {"action": "none", "reason": "没有满足策略和保留额度的账号"}
    if dry_run:
        return {"action": "would-switch", "id": target["id"],
                "email": target.get("email"), "score": target.get("score")}
    try:
        prewarm_credential(store, target["id"])
    except Exception as exc:
        _note_error("auto_switch_prewarm", exc)
    with file_lock():
        fresh = get_store()
        switch_to(target["id"], fresh, sync=True, do_refresh=True, verbose=False,
                  keyring=bool(settings.get("keyring", True)),
                  full_sync=bool(settings.get("full_sync")), restart=False)
        save_store(fresh)
    rr = restart_agy_sessions(conversation="", kill_bare=False, respawn_bare=False)
    st.update(last_switch=t, hops=hops + 1, last_target=target["id"])
    audit_log("auto_switch", email=target.get("email"), score=target.get("score"),
              respawned=",".join(rr.get("respawned") or []), reason=reason)
    try:
        notify_if_enabled(fresh, "额度耗尽，已自动切号",
                          (reason + "；" if reason else "") + "已切到 "
                          + str(target.get("email")) + "；新会话用 agy -c 续接",
                          tag="auto-switch:" + str(target["id"]))
    except Exception as exc:
        _note_error("notify", exc)
    return {"action": "switched", "id": target["id"], "email": target.get("email"),
            "respawned": rr.get("respawned") or []}


def _active_quota_exhausted(store: dict, quotas: dict, *, threshold: float = 0.0,
                           reserve: float = 0.0) -> tuple[bool, str]:
    """当前账号的 5H 额度见底、而周额度还有余量 → 值得自动切。

    日志 429 是主触发；这里是兜底：IDE 用量、日志轮转/改路径时日志里可能没有 429。
    """
    active = str(store.get("active") or "")
    buckets = [b for b in _flat_buckets((quotas or {}).get(active) or {})
               if isinstance(b.get("remaining"), (int, float))
               and not isinstance(b.get("remaining"), bool)
               and not b.get("disabled")]
    if not buckets:
        return False, ""

    def short(b: dict) -> bool:
        if b.get("cadence") == "5h":
            return True
        win = b.get("window_minutes")
        return isinstance(win, (int, float)) and 0 < win <= 360

    def weekly(b: dict) -> bool:
        if b.get("cadence") == "周":
            return True
        win = b.get("window_minutes")
        return isinstance(win, (int, float)) and win >= 1440

    shorts = [b for b in buckets if short(b)]
    weeks = [b for b in buckets if weekly(b)]
    if not shorts or any(float(b["remaining"]) > threshold for b in shorts):
        return False, ""
    if weeks and not any(float(b["remaining"]) > reserve for b in weeks):
        return False, ""
    return True, "5H 额度低于阈值（日志没有 429 行）"


def _serve_watch_tick(offsets: dict, state: dict) -> dict | None:
    """serve 内置守夜的一轮：日志 429 优先；开启额度触发时也看 5H 余额。"""
    store = get_store()
    hits = watch_log_tail(_log_files(), offsets)
    settings = load_settings(store)
    if not settings.get("auto_switch"):
        state.pop("pending_reason", None)
        return {"action": "disabled"} if hits else None
    quotas = cached_quotas(store)
    if hits:
        if quota_stale_ids(store):
            quotas = quota_all(store, force=True)
        result = auto_switch_react(store, state=state, quotas=quotas, reason="日志 429")
        if result.get("action") == "busy":
            state["pending_reason"] = "日志 429"
        else:
            state.pop("pending_reason", None)
        return result
    if state.get("pending_reason"):
        result = auto_switch_react(store, state=state, quotas=quotas,
                                   reason=state["pending_reason"])
        if result.get("action") != "busy":
            state.pop("pending_reason", None)
        return result
    if not settings.get("auto_switch_quota", True):
        return None
    if quota_stale_ids(store):
        refresh_quota_in_background()
        return {"action": "quota-stale"}
    exhausted, why = _active_quota_exhausted(
        store, quotas, threshold=settings["auto_switch_threshold"],
        reserve=settings["auto_switch_reserve"])
    if not exhausted:
        return None
    return auto_switch_react(store, state=state, quotas=quotas, reason=why)


def _serve_watch_loop(interval: float = 30.0) -> None:
    """后台线程：设置页打开「额度耗尽自动切号」后常驻；关掉立即停手。"""
    offsets: dict = {}
    for path in _log_files():
        try:
            offsets[str(path)] = path.stat().st_size
        except OSError:
            pass
    state: dict = {}
    while True:
        try:
            result = _serve_watch_tick(offsets, state)
            with _METRICS_LOCK:
                _METRICS["watch"] = {"last_tick": int(now()),
                                     "action": (result or {}).get("action") or ""}
            if result and result.get("action") not in ("disabled", "none", "cooldown",
                                                       "quota-stale"):
                audit_log("serve_watch", action=result.get("action"),
                          detail=result.get("reason") or result.get("email") or "")
        except Exception as exc:
            _note_error("serve_watch", exc)
        time.sleep(max(5.0, float(interval)))


def cmd_watch(args) -> int:
    """前台守夜：盯 agy 日志，额度耗尽时自动切号（默认只重启 tmux/herdr 会话）。"""
    state: dict = {}
    offsets: dict = {}
    for path in _log_files():
        try:
            offsets[str(path)] = path.stat().st_size
        except OSError:
            pass
    settings = load_settings(get_store())
    cooldown = settings["auto_switch_cooldown"] if args.cooldown is None else args.cooldown
    max_hops = settings["auto_switch_max_hops"] if args.max_hops is None else args.max_hops
    print(bold("  盯日志：额度耗尽自动切号") + dim("  (Ctrl-C 停止)"))
    print(dim("  日志目录: " + str(LOG_DIR)))
    print(dim("  间隔 %gs · 冷却 %gs · 最多连切 %d 次%s" % (
        args.interval, cooldown, max_hops, " · dry-run" if args.dry_run else "")))
    hits_total = 0
    while True:
        store = get_store()
        hits = watch_log_tail(_log_files(), offsets)
        reason = "日志 429" if hits else state.get("pending_reason")
        if hits:
            hits_total += len(hits)
            print(dim("  [%s] 额度耗尽 %d 条" % (time.strftime("%H:%M:%S"), len(hits))))
        if reason:
            quotas = quota_all(store, force=True) if args.refresh else cached_quotas(store)
            result = auto_switch_react(store, dry_run=args.dry_run, state=state,
                                       quotas=quotas, cooldown=cooldown,
                                       max_hops=max_hops, reason=reason)
            if result.get("action") == "busy":
                state["pending_reason"] = reason
            else:
                state.pop("pending_reason", None)
            print("  → " + json.dumps(result, ensure_ascii=False))
        if args.once:
            print(dim("  --once：本轮结束，累计命中 %d 条" % hits_total))
            return 0
        time.sleep(max(1.0, float(args.interval)))


def cmd_tmux(args) -> int:
    """在 tmux 里启动 agy —— 以后切号可以「原窗口一键重启续接」。"""
    if not shutil.which("tmux"):
        raise SystemExit("没装 tmux：sudo apt install tmux")
    resume = ["--conversation", args.conversation] if args.conversation else ["--continue"]
    session = args.session or "agy"
    cmd = "exec " + agy_binary() + " " + " ".join(resume)
    has = subprocess.call(["tmux", "has-session", "-t", session],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0
    if has:
        r = subprocess.call(["tmux", "new-window", "-t", session, cmd])
        print(green(f"✓ 已在 tmux 会话 {session} 里开新窗口跑 agy"))
        print(dim(f"  进入: tmux attach -t {session}"))
        return r
    attach = sys.stdout.isatty() and not args.detach
    r = subprocess.call(["tmux", "new-session"] + ([] if attach else ["-d"])
                        + ["-s", session, cmd])
    if attach:
        return r  # new-session 已直接接管当前终端
    print(green(f"✓ 已在 tmux 会话 {session} 里启动 agy"))
    print(dim(f"  进入: tmux attach -t {session}"))
    print()
    print(bold("  以后切换账号就是原窗口一键："))
    print("    " + cyan(f"agy-switch use <账号> --restart"))
    print(dim("    （tmux 里的 agy 会在同一窗口用新账号重启并续接当前对话）"))
    return r


def cmd_doctor(_args) -> int:
    print()
    print(bold("  agy-switch 自检"))
    print(f"  python            {sys.version.split()[0]}")
    print(f"  agy               {shutil.which('agy') or '找不到'}  ({agy_version()})")
    print(f"  live 凭据         {LIVE_TOKEN}")
    cred = read_live_credential()
    if cred:
        claims = account_claims(cred)
        exp = parse_ts((cred.get("token") or {}).get("expiry"))
        print(green("  live 状态         ") + f"已登录 {claims.get('email') or '?'}  token {human_left(exp)}后过期")
        print(f"  文件权限          {oct(LIVE_TOKEN.stat().st_mode & 0o777)}")
    else:
        print(red("  live 状态         读不到凭据文件"))
    with file_lock():
        store = get_store()
    try:
        smode = oct(STORE_PATH.stat().st_mode & 0o777)
    except OSError:
        smode = "缺失"
    print(f"  账号库            {STORE_PATH}  ({len(store['accounts'])} 个账号)  权限 {smode}")
    try:
        with file_lock():
            with file_lock():
                pass
        print(green("  锁自检            ") + "file_lock 可重入 OK")
    except Exception as exc:
        print(red(f"  锁自检            失败: {exc}"))
    files = _log_files()
    calls = _all_calls() if files else []
    if files:
        print(green("  日志解析          ") + f"{len(files)} 份 → {len(calls)} 条调用")
    else:
        print(red("  日志解析          ") + f"目录里没有日志: {LOG_DIR}")
    if store["accounts"]:
        quotas = quota_all(store)
        errlist = [account_email(a) for a in store["accounts"].values()
                   if (quotas.get(a["id"]) or {}).get("error")]
        if errlist:
            print(red("  额度拉取失败      ") + ", ".join(errlist) + dim("（状态会显示为「额度拉取失败」）"))
        else:
            print(green("  额度拉取失败      ") + "无")
    print(f"  额度接口          {API_BASE}:retrieveUserQuotaSummary")
    print(f"  UA                {user_agent()}")
    print(f"  agy 进程          {len(agy_running())} 个")
    keyring = shutil.which("secret-tool")
    print(f"  系统钥匙串        {keyring or '不可用（WSL/无 libsecret 时 agy 本就用文件凭据，不影响）'}")
    try:
        usage = agy_token_usage(7)
        stats = dict(_LAST_USAGE_STATS)
        print(f"  用量解析          {stats.get('files_parsed', 0)} 份解析成功 / "
              f"{stats.get('files_failed', 0)} 份失败 / "
              f"{stats.get('files_empty', 0)} 份空会话 / "
              f"{len(usage.get('projects') or [])} 个项目")
    except Exception as exc:
        print(red("  用量解析          失败: ") + str(exc)[:120])
    try:
        archives = len([p for p in BACKUP_DIR.glob("*.tar.gz") if p.is_file()])
        print(f"  数据备份          {archives} 个（保留最近 10 个）")
    except OSError:
        pass
    with _QUOTA_REFRESH_LOCK:
        streak = int(_QUOTA_REFRESH.get("fail_streak") or 0)
        last_error = str(_QUOTA_REFRESH.get("last_error") or "")
    if streak:
        print(red(f"  额度刷新          连续失败 {streak} 次: ") + last_error[:120])
    else:
        print(green("  额度刷新          ") + "正常")
    print()
    return 0


def cmd_version(_args) -> int:
    print(f"agy-switch {VERSION}")
    return 0


def cmd_backup(args) -> int:
    out = backup_config(args.out or "")
    print(green("✓ 已备份 ") + str(out))
    return 0


def cmd_restore(args) -> int:
    info = restore_config(args.archive, force=args.force)
    print(green("✓ 已恢复 ") + ", ".join(info["restored"]))
    print(dim("  恢复前数据已自动备份: " + info["safety_backup"]))
    return 0


def _subparser(subparsers, name, **kwargs):
    kwargs.setdefault("formatter_class", LocalizedHelpFormatter)
    return subparsers.add_parser(name, **kwargs)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="agy-switch",
        description="Antigravity CLI (agy) 订阅账号一键切换",
        formatter_class=LocalizedHelpFormatter,
        epilog="""示例:
  agy-switch import              # 收录 agy 当前登录的账号
  agy-switch add                 # 浏览器登录添加第二个账号
  agy-switch list                # 看账号 + 额度
  agy-switch use 2               # 一键切到第 2 个
  agy-switch serve --open        # 打开一键切换界面
""")
    p.add_argument("--version", action="version", version=f"agy-switch {VERSION}")
    p.add_argument("--lang", choices=("zh", "en"), default=None,
                   help="界面语言 / Interface language")
    sub = p.add_subparsers(dest="command", required=True)

    sp = _subparser(sub,"status", help="当前状态")
    sp.add_argument("--json", action="store_true", help="输出 JSON（同 ls --json）")
    sp.set_defaults(func=cmd_status)
    _subparser(sub,"current", help="`status` 的别名（AM CLI 风格）").set_defaults(func=cmd_status)

    sp = _subparser(sub,"statusline", help="单行状态（可接到 agy 的 statusLine）")
    sp.add_argument("--json", action="store_true", help="输出 JSON")
    sp.add_argument("--color", action="store_true", help="强制 ANSI 颜色")
    sp.set_defaults(func=cmd_statusline)

    def _list_parser(name: str, help_text: str):
        sp = _subparser(sub,name, help=help_text)
        sp.add_argument("--json", action="store_true", help="输出 JSON")
        sp.add_argument("--no-quota", action="store_true", help="不查额度（更快）")
        sp.set_defaults(func=cmd_list)

    _list_parser("list", "账号列表（含额度）")
    _list_parser("ls", "`list` 的别名（AM CLI 风格）")

    def _use_parser(name: str, help_text: str):
        sp = _subparser(sub,name, help=help_text)
        sp.add_argument("account", nargs="?", help="序号 / 邮箱 / id 前缀（不写则进入交互选择）")
        sp.add_argument("--best", action="store_true",
                        help="自动挑当前最优账号（按 5H + 周额度综合余量），与账号参数互斥")
        sp.add_argument("--no-sync", action="store_true", help="不先把当前登录收回账号库")
        sp.add_argument("--no-refresh", action="store_true", help="不检查 access token 是否快过期")
        sp.add_argument("--verify", action="store_true", help="切换后跑一次 agy models 验证")
        sp.add_argument("--force", action="store_true", help="即使账号被 Google 判定不可用也切")
        sp.add_argument("--restart", action="store_true",
                        help="抢占式：结束正在跑的 agy 会话并在原窗口重启续接（会中断当前回合）")
        sp.add_argument("--full-sync", action="store_true",
                        help="同时写 IDE/语言服务兼容凭据（jetski-standalone / oauth_creds / google_accounts）")
        sp.add_argument("--keyring", dest="keyring", action="store_true", default=True,
                        help="同步写入系统钥匙串（与 Antigravity-Manager 一致，默认开）")
        sp.add_argument("--no-keyring", dest="keyring", action="store_false", help="不写系统钥匙串")
        sp.add_argument("-c", "--continue", dest="continue_after", action="store_true",
                        help="切完在当前终端续接最近对话（交互终端已默认如此，非交互须显式）")
        sp.add_argument("--conversation", metavar="ID", default=None,
                        help="切完在当前终端续接指定对话（ID 见 conversations）")
        sp.add_argument("--switch-only", "--no-continue", dest="switch_only", action="store_true",
                        help="只切账号，不启动 agy（脚本/自动化用）")
        sp.set_defaults(func=cmd_use)

    _use_parser("use", "一键切换账号")
    _use_parser("switch", "`use` 的别名（AM CLI 风格）")
    _use_parser("s", "`switch` 的短别名")

    sp = _subparser(sub,"verify", help="自检：账号库 / 实时凭据 / 可续期性 / 环境")
    sp.add_argument("--json", action="store_true", help="输出 JSON")
    sp.add_argument("--quota", action="store_true", help="同时验证额度接口（需要网络）")
    sp.set_defaults(func=cmd_verify)

    sp = _subparser(sub,"backup", help="备份账号库/登录流程/额度历史（0600 tar.gz）")
    sp.add_argument("--out", help="输出文件（默认 ~/.config/agy-switch/backups/）")
    sp.set_defaults(func=cmd_backup)

    sp = _subparser(sub,"restore", help="从备份恢复数据（会覆盖，须 --force）")
    sp.add_argument("archive", help="backup 生成的 tar.gz")
    sp.add_argument("--force", action="store_true", help="确认覆盖当前账号库")
    sp.set_defaults(func=cmd_restore)

    sp = _subparser(sub,"conv", help="阅读某个 agy 会话的内容（默认最近一次）")
    sp.add_argument("conversation", nargs="?", help="完整 ID / 前缀（默认最近一次）")
    sp.add_argument("--limit", type=int, default=120, help="最多显示多少条消息（默认 120）")
    sp.add_argument("--json", action="store_true", help="输出 JSON")
    sp.set_defaults(func=cmd_conv)

    sp = _subparser(sub,"conversations", aliases=["convs", "sessions"],
                        help="列出 agy 本地对话（切号后续接用）")
    sp.add_argument("-n", "--limit", type=int, default=15, help="显示条数（默认 15）")
    sp.set_defaults(func=cmd_conversations)

    sp = _subparser(sub,"add", help="浏览器 OAuth 添加账号")
    sp.add_argument("--use-after", action="store_true", help="添加完立刻切换过去")
    sp.set_defaults(func=cmd_add)

    sp = _subparser(sub,"import", help="收录 agy 当前登录（或指定凭据文件 / --ide）")
    sp.add_argument("path", nargs="?", help="凭据 JSON 路径（默认收录 agy 当前登录）")
    sp.add_argument("--ide", action="store_true", help="收录 Antigravity IDE 的登录 (~/.gemini/jetski-standalone-oauth-token)")
    sp.set_defaults(func=cmd_import)

    sp = _subparser(sub,"refresh", help="离线续期 refresh_token")
    sp.add_argument("account", nargs="?", help="不写则全部续期")
    sp.set_defaults(func=cmd_refresh)

    sp = _subparser(sub,"usage", aliases=["tokens", "token-usage"],
                        help="真实 token 账本（解析 agy 会话库）")
    sp.add_argument("--days", type=int, default=7, help="统计天数（默认 7）")
    sp.add_argument("--fresh", action="store_true", help="跳过缓存重新扫描")
    sp.add_argument("--md", nargs="?", const="-", help="导出 Markdown（不写路径则输出到 stdout）")
    sp.set_defaults(func=cmd_usage)
    sp = _subparser(sub,"models", help="查模型级额度（fetchAvailableModels 的 quotaInfo）")
    sp.add_argument("account", nargs="?", help="账号邮箱（缺省用当前账号）")
    sp.set_defaults(func=cmd_models)

    sp = _subparser(sub,"quota", help="查额度 / 套餐")
    sp.add_argument("account", nargs="?")
    sp.add_argument("--cached", action="store_true", help="用 120 秒缓存")
    sp.add_argument("--used", action="store_true", help="显示已用占比（默认剩余）")
    sp.add_argument("--raw", action="store_true", help="输出服务端原始响应（排查新档位/字段变化）")
    sp.set_defaults(func=cmd_quota)

    sp = _subparser(sub,"import-am", help="从 Antigravity-Manager（agy manager）导入账号")
    sp.add_argument("--all", action="store_true", help="导入全部账号")
    sp.add_argument("--email", action="append", help="只导入指定邮箱，可重复")
    sp.add_argument("--dir", help="Antigravity-Manager 数据目录（默认 ~/.antigravity_tools）")
    sp.add_argument("--overwrite", action="store_true", help="用 AM 的凭据覆盖账号库里已有账号")
    sp.set_defaults(func=cmd_import_am)

    sp = _subparser(sub,"import-ccswitch", help="整批导入 cc-switch 里已有的 agy 账号")
    sp.add_argument("path", nargs="?", help="默认 ~/.cc-switch/agy_accounts.json")
    sp.set_defaults(func=cmd_import_ccswitch)

    _subparser(sub,"dedupe", help="合并账号库里重复的同一 Google 账号").set_defaults(func=cmd_dedupe)

    sp = _subparser(sub,"remove", help="删除账号（不动 agy 当前登录）")
    sp.add_argument("account")
    sp.add_argument("-y", "--yes", action="store_true")
    sp.set_defaults(func=cmd_remove)

    sp = _subparser(sub,"app", aliases=["ui"], help="以桌面应用窗口打开（--app 模式）")
    sp.add_argument("--install", action="store_true", help="安装桌面/开始菜单启动器与图标")
    sp.add_argument("--run", dest="run_after_install", action="store_true",
                    help="安装后立刻打开窗口")
    sp.add_argument("--browser", default="auto", choices=["auto", "chrome", "edge"],
                    help="用哪个浏览器开窗口（默认自动）")
    sp.add_argument("--size", default="1280,900", help="窗口尺寸，如 1280,900")
    sp.add_argument("--port", type=int, default=3799)
    sp.add_argument("--wait", action="store_true", help="等待窗口关闭（默认后台）")
    sp.set_defaults(func=cmd_app)
    sp = _subparser(sub,"serve", help="启动一键切换 Web UI")
    sp.add_argument("--port", type=int, default=3799)
    sp.add_argument("--host", default="127.0.0.1")
    sp.add_argument("--open", action="store_true", help="自动打开浏览器")
    sp.set_defaults(func=cmd_serve)

    sp = _subparser(sub,"tmux", help="在 tmux 里启动 agy（之后切号可原窗口一键重启续接）")
    sp.add_argument("conversation", nargs="?", help="要续接的对话 ID（默认 --continue 最近对话）")
    sp.add_argument("-s", "--session", default="agy", help="tmux 会话名（默认 agy）")
    sp.add_argument("-d", "--detach", action="store_true", help="不接管当前终端，后台启动")
    sp.set_defaults(func=cmd_tmux)

    sp = _subparser(sub,"run", help="用私有 --gemini_dir 并行运行另一个账号")
    sp.add_argument("account")
    sp.add_argument("agy_args", nargs=argparse.REMAINDER, help="-- 之后的参数原样传给 agy")
    sp.set_defaults(func=cmd_run)

    sp = _subparser(sub,"profile", aliases=["profiles"], help="管理并行 agy 实例")
    psp = sp.add_subparsers(dest="profile_action", required=True)
    profile_parser = _subparser(psp,"list", help="列出并行实例")
    profile_parser.add_argument("--json", action="store_true")
    profile_parser.set_defaults(func=cmd_profile)
    profile_parser = _subparser(psp,"start", help="后台启动并行实例")
    profile_parser.add_argument("account")
    profile_parser.add_argument("agy_args", nargs=argparse.REMAINDER)
    profile_parser.set_defaults(func=cmd_profile)
    profile_parser = _subparser(psp,"stop", help="停止并行实例")
    profile_parser.add_argument("account")
    profile_parser.set_defaults(func=cmd_profile)
    profile_parser = _subparser(psp,"clone-config", help="克隆共享配置到实例")
    profile_parser.add_argument("account")
    profile_parser.add_argument("--force", action="store_true")
    profile_parser.set_defaults(func=cmd_profile)
    sp = _subparser(sub,"mcp", help="MCP stdio 服务：给 Claude Code / Codex 之类编排器查号、挑号、切号")
    sp.add_argument("--print-config", action="store_true", help="打印 MCP 客户端配置片段")
    sp.add_argument("--self-test", action="store_true", help="跑一次 agy_status，检查账号库可读")
    sp.set_defaults(func=cmd_mcp)

    sp = _subparser(sub,"watch", help="盯 agy 日志：额度耗尽时自动切到余量最多的账号")
    sp.add_argument("--interval", type=float, default=30, help="扫描间隔秒（默认 30）")
    sp.add_argument("--cooldown", type=float, default=None,
                    help="两次自动切换的最小间隔秒（默认读取设置）")
    sp.add_argument("--max-hops", type=int, default=None,
                    help="连续自动切换上限（默认读取设置）")
    sp.add_argument("--refresh", action="store_true", help="命中时先强制刷新额度再选号")
    sp.add_argument("--dry-run", action="store_true", help="只打印打算切到谁，不动凭据")
    sp.add_argument("--once", action="store_true", help="只扫一轮就退出")
    sp.set_defaults(func=cmd_watch)

    _subparser(sub,"doctor", help="环境自检").set_defaults(func=cmd_doctor)
    _subparser(sub,"version", help="版本").set_defaults(func=cmd_version)
    return p


def main(argv: list[str]) -> int:
    try:
        sys.stdout.reconfigure(line_buffering=True)
        sys.stderr.reconfigure(line_buffering=True)
    except Exception:
        pass
    global CLI_LANG
    CLI_LANG = resolve_cli_language(argv)
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        secure_paths()
        return args.func(args) or 0
    except SystemExit as exc:
        if isinstance(exc.code, str):
            print(red(cli_tr("错误: ")) + exc.code, file=sys.stderr)
            return 2
        raise
    except ReauthNeeded as exc:
        print(red(cli_tr("需要重新登录: ")) + str(exc), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n" + cli_tr("已取消"), file=sys.stderr)
        return 130
    except Exception as exc:
        print(red(cli_tr("内部错误: ")) + f"{exc}", file=sys.stderr)
        if os.environ.get("AGY_SWITCH_DEBUG"):
            traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
