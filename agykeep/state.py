"""进程内可变状态：路径、缓存、锁与默认配置。

所有跨模块共享的可变量集中在这里，模块通过 ``mod_state.<name>`` 读写。
"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # 仅为类型注解，运行时避免与会 oauth 循环导入
    from .oauth import LoginFlow

import base64
import os
import re
import sys
import threading
import time

from pathlib import Path

VERSION = "1.5.1"

STARTED_AT = time.time()

TOKEN_HEADER = "X-Agykeep-Token"

# 兼容 agy-baton / agy-switch 旧页面和旧脚本发来的会话头。
LEGACY_TOKEN_HEADERS = ("X-Agy-Baton-Token", "X-Agy-Switch-Token")

# 旧单值常量保留，避免第三方脚本/测试直接读取时断掉。
LEGACY_TOKEN_HEADER = LEGACY_TOKEN_HEADERS[-1]

CLI_LANG = "zh"

CLI_EN = {
    "当前状态": "Current status", "账号": "Accounts", "套餐": "Plan", "凭据": "Credential",
    "额度": "Quota", "存储: 文件凭据": "Storage: file credentials",
    "当前 agy 登录:": "Current agy login:", "未登录 / 读不到凭据": "Not logged in / credentials unreadable",
    "注意:": "Warning:", "个 agy 进程在跑，切号只影响之后新开的会话": "agy processes are running; switching affects only new sessions",
    "账号库是空的。运行 `agykeep import` 收录当前登录，或 `agykeep add` 添加新账号。":
        "The account library is empty. Run `agykeep import` to capture the current login or `agykeep add` to add an account.",
    "不可用": "Unavailable", "agy不可用": "agy unavailable", "需重新登录": "Re-login required",
    "使用中": "In use", "已过期": "Expired", "缓存": "Cached", "不可用:": "Unavailable:",
    "agy 资格:": "agy eligibility:", "切换: agykeep use <序号|邮箱>      界面: agykeep serve --open":
        "Switch: agykeep use <index|email>      UI: agykeep serve --open",
    "写入:": "Written to:", "核对:": "Verification:", "凭据一致": "Credentials match",
    "凭据不一致，请重试或重新授权": "Credentials mismatch; retry or re-authorize",
    "钥匙串核对:": "Keyring verification:", "不一致": "Mismatch",
    "跳过（没装 agycred 或读不到）": "Skipped (agycred missing or unreadable)",
    "跳过（未找到可用钥匙串工具或读不到）": "Skipped (no keyring tool available or unreadable)",
    "已结束": "Stopped", "个正在跑的 agy 会话": " running agy sessions",
    "新开的会话会用新账号": "New sessions will use the new account",
    "想立即换号：": "To switch immediately: ",
    "tmux 会话原窗口续接重启；裸终端在原窗口退出后跑 `agy -c`，同窗口同对话":
        "tmux sessions restart and resume in place; for bare terminals, exit and run `agy -c` in the same window",
    "agy 新开一个会话即生效。": "The new account takes effect in a new agy session.",
    "未选择账号": "No account selected", "今日": "Today", "切号开": "Auto-switch on",
    "切号关": "Auto-switch off", "刚刚": "Just now",
    "分钟": "m", "小时": "h", "分": "m", "天": "d", "分钟前": "m ago",
    "小时前": "h ago", "天前": "d ago", "已刷新": "Refreshed",
    "分钟后刷新": "m until refresh", "小时后刷新": "h until refresh", "天后刷新": "d until refresh",
    "错误:": "Error:", "需要重新登录": "Re-authentication required", "已取消": "Cancelled",
    "内部错误:": "Internal error:", "找不到": "Not found", "没有": "No",
    "一键切到第": "Switch directly to #", "看账号 + 额度": "Show accounts + quotas",
    "打开一键切换界面": "Open the switcher UI", "启动一键切换 Web UI": "Start the switcher Web UI",
    "一键切号": "Switch account", "一键切换账号": "Switch account", "切换账号": "Switch account", "个": "",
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
    "切换完成": "Switch complete", "核对": "Verified",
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
    "输出文件（默认 ~/.config/agykeep/backups/）": "Output file (default ~/.config/agykeep/backups/)",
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
    "打开紧凑速切小窗（类托盘极简视图）": "Open compact quick-switcher popup window",
    "用哪个浏览器开窗口（默认自动）": "Browser used for the app window (auto by default)",
    "窗口尺寸，如 1280,900（--mini 默认 380,540）": "Window size, e.g. 1280,900 (default 380,540 with --mini)",
    "管理开机自启后台 UI 服务（Linux systemd / macOS launchd）": "Manage background UI auto-start service (Linux systemd / macOS launchd)",
    "service 操作：status / install / restart / uninstall": "Service action: status / install / restart / uninstall",
    "窗口尺寸，如 1280,900": "Window size, e.g. 1280,900", "等待窗口关闭（默认后台）": "Wait for the window to close (background by default)",
    "自动打开浏览器": "Open the browser automatically",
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

def env_first(*names: str) -> str:
    """按优先级读取第一个非空环境变量（用于 agykeep → agy-baton → agy-switch 兼容）。"""
    for name in names:
        value = os.environ.get(name)
        if value:
            return value
    return ""


def _resolve_config_dir(home: Path) -> Path:
    env = env_first("AGYKEEP_HOME", "AGY_BATON_HOME", "AGY_SWITCH_HOME")
    if env:
        return Path(env)
    keep = home / ".config" / "agykeep"
    legacy = [home / ".config" / name for name in ("agy-baton", "agy-switch")]
    # 有账号库才算完整配置；空的新目录不能把旧账号库“遮住”。
    if (keep / "accounts.json").is_file():
        return keep
    with_store = [p for p in legacy if (p / "accounts.json").is_file()]
    if with_store:
        return max(with_store, key=lambda p: (p / "accounts.json").stat().st_mtime)
    if keep.exists():
        return keep
    for path in legacy:
        if path.exists():
            return path
    return keep


HOME = Path.home()

CONFIG_DIR = _resolve_config_dir(HOME)

CACHE_DIR = Path(
    env_first("AGYKEEP_CACHE", "AGY_BATON_CACHE", "AGY_SWITCH_CACHE")
    or (HOME / ".cache" / "agykeep")
)

STORE_PATH = CONFIG_DIR / "accounts.json"

LOCK_PATH = CONFIG_DIR / "lock"

BACKUP_DIR = CONFIG_DIR / "backups"

CC_STORE = Path(os.environ.get("CC_SWITCH_STORE", HOME / ".cc-switch" / "agy_accounts.json"))

AM_STORE = Path(os.environ.get("AGY_AM_DIR", HOME / ".antigravity_tools"))

_SRC_CANDIDATES = (HOME / "agykeep", HOME / "agy-baton", HOME / "agy-switch")
SRC_DIR = Path(
    env_first("AGY_SRC_DIR")
    or next((str(p) for p in _SRC_CANDIDATES if p.exists()), str(_SRC_CANDIDATES[0]))
)

POWERSHELL_EXE = Path("/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe")

PROFILE_DIR = CONFIG_DIR / "profiles"

GEMINI_DIR = Path(os.environ.get("AGY_GEMINI_DIR", HOME / ".gemini"))

CLI_DIR = GEMINI_DIR / "antigravity-cli"

LIVE_TOKEN = Path(
    env_first("AGYKEEP_LIVE", "AGY_BATON_LIVE", "AGY_SWITCH_LIVE")
    or (CLI_DIR / "antigravity-oauth-token")
)

IDE_TOKEN = GEMINI_DIR / "jetski-standalone-oauth-token"

SHARED_CONFIG = GEMINI_DIR / "config"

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

_LOCK_GUARD = threading.RLock()

_LOCK_STATE = threading.local()

_STORE_CACHE: dict | None = None

_STORE_MTIME_NS = -1

ACCOUNT_EXPORT_FIELDS = (
    "email", "name", "picture", "sub", "custom_label", "tags", "group", "sort_order",
    "priority", "priority_gemini", "priority_claude", "disabled", "disabled_reason",
    "created_at", "authenticated_at", "last_switched_at", "last_refreshed_at",
    "last_quota_at", "last_synced_at", "plan", "project_id", "imported_from",
    "switch_meta", "requires_reauth", "reauth_reason",
)

GEMINI_DIR = LIVE_TOKEN.parent.parent

JETSKI_TOKEN_PATH = GEMINI_DIR / "jetski-standalone-oauth-token"

OAUTH_CREDS_PATH = GEMINI_DIR / "oauth_creds.json"

GOOGLE_ACCOUNTS_PATH = GEMINI_DIR / "google_accounts.json"

OAUTH_SCOPE = ("https://www.googleapis.com/auth/userinfo.email openid "
               "https://www.googleapis.com/auth/cloud-platform "
               "https://www.googleapis.com/auth/userinfo.profile")

HERDR_SOCK = HOME / ".config/herdr/herdr.sock"

_CONV_PROJECT_CACHE: dict[str, tuple[float, float, str]] = {}

_CONV_PROJECT_LOCK = threading.Lock()

_AGY_SESSIONS_CACHE: dict = {"ts": 0.0, "data": None}

_AGY_SESSIONS_LOCK = threading.Lock()

LOGIN_FLOWS_PATH = CONFIG_DIR / "login_flows.json"

LOGIN_FLOWS: dict[str, "LoginFlow"] = {}

LOGIN_LOCK = threading.Lock()

_BUCKET_LABELS = {
    "gemini-5h": ("Gemini 5 小时", 1),
    "gemini-weekly": ("Gemini 每周", 2),
    "gemini-argon-wtu-weekly": ("Argon 每周", 3),
    "3p-5h": ("Claude/GPT 5 小时", 4),
    "3p-weekly": ("Claude/GPT 每周", 5),
}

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

_quota_cache: dict[str, dict] = {}

_quota_lock = threading.Lock()

_QUOTA_CACHE_FILE = CONFIG_DIR / "quota_cache.json"

_QUOTA_CACHE_LOADED = False

_QUOTA_SAVE_TS = 0.0

_QUOTA_REFRESH_LOCK = threading.Lock()

_QUOTA_REFRESH = {"running": False, "started_at": 0.0, "fail_streak": 0,
                  "retry_not_before": 0.0, "last_error": ""}

_SWITCH_CHECK: dict = {"ts": 0, "email": "", "ok": None, "detail": ""}

_SWITCH_CHECK_LOCK = threading.Lock()

_RECONCILE_STATE = {"checked_at": 0.0}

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

_NOTIFY_LOCK = threading.Lock()

_NOTIFY_SEEN: dict[str, float] = {}

UPDATE_REPO_SLUG = "kamanager2012/agykeep"

UPDATE_TTL = 6 * 3600

UPDATE_CACHE_PATH = CACHE_DIR / "update-check.json"

_UPDATE_LOCK = threading.Lock()

_UPDATE_CACHE: dict = {"ts": 0.0, "data": None}

_BURN_CACHE: dict = {"key": None, "ts": 0.0, "data": {}}

DEFAULT_PRIORITY = 50

PLAN_PRICES = {"ultra": 250.0, "pro": 20.0}

WEEKS_PER_MONTH = 4.345

USD_CNY_RATE = 7.2

MODEL_PRICE_VERSION = "2026-11-27"

TOKEN_REFERENCE_USD_PER_M = 1.5

_PROTO_VARINT_MAX_BYTES = 10

_AGY_MAX_TOKENS = 100_000_000       # 单次生成 token 上界，超了就是解析错位

_AGY_MIN_TS = 1_577_836_800         # 2020-01-01

MODEL_PRICES = [
    ("claude-opus", 15.0, 75.0, 1.50),
    ("claude-sonnet", 3.0, 15.0, 0.30),
    ("claude-haiku", 0.8, 4.0, 0.08),
    ("gpt", 2.5, 10.0, 1.25),
    ("pro", 2.0, 12.0, 0.20),
    ("gemini", 1.5, 9.0, 0.15),
]

_PROJECT_RE = re.compile(rb'file://([^\x00-\x1f"\\]{1,300})')

_REQ_LOCK = threading.Lock()

_REQ_FILE_CACHE: dict[str, tuple] = {}   # 会话库路径 -> ((transcript/DB 签名), rows)

_REQ_PROVIDER_LABEL = "Antigravity · 会话日志"

_REQ_PROVIDER_SHORT = "会话日志"

_REQ_PROVIDER_HINT = "没开路由时从客户端的会话日志读取，分不出具体是哪家供应商"

_AGY_USAGE_LOCK = threading.Lock()

_LAST_USAGE_STATS: dict = {}

_AGY_USAGE_FILE_CACHE: dict[str, tuple] = {}   # path -> (mtime, size, days)

# 会话库会随使用持续增长，缓存必须有界：只保留最近解析的会话文件与每文件最近事件。
_AGY_USAGE_CACHE_MAX_FILES = 600
_AGY_USAGE_CACHE_MAX_EVENTS = 2000

_REQ_CACHE_MAX_FILES = 600

_AGY_USAGE_AGG: dict[int, dict] = {}   # days -> {"ts": float, "data": dict}（多键，避免 7/91 天来回切换反复重算）

USAGE_CACHE_FILE = CACHE_DIR / "usage-cache.json"

_USAGE_DISK = {"loaded": False, "dirty": False}

_CONV_LOCK = threading.Lock()

_CONV_CACHE: dict = {"ts": 0.0, "rows": []}

_DAEMON_LOCK = threading.Lock()

_DAEMON_CACHE: dict = {"ts": 0.0, "data": None}

CONV_ID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

_DAEMON_REFRESH_LOCK = threading.Lock()

_DAEMON_REFRESHING = {"on": False}

LOCAL_HOSTNAMES = {"127.0.0.1", "localhost", "[::1]", "::1"}

_ERROR_COUNTS: dict[str, int] = {}

_METRICS_LOCK = threading.Lock()

_METRICS = {"requests": {}, "latency": [], "watch": {}}

APP_NAME = "agykeep · 账号管家"

APP_WIN_BROWSERS = [
    (r"C:\Program Files\Google\Chrome\Application\chrome.exe", "Chrome"),
    (r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe", "Chrome"),
    (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", "Edge"),
    (r"C:\Program Files\Microsoft\Edge\Application\msedge.exe", "Edge"),
]

MCP_PROTOCOL_VERSION = "2024-11-05"

_MCP_SWITCH_LAST = {"key": None, "ts": 0.0, "text": ""}

AUTO_SWITCH_COOLDOWN = 600.0

AUTO_SWITCH_MAX_HOPS = 3

QUOTA_EXHAUSTED_RE = re.compile(r"RESOURCE_EXHAUSTED \(code 429\)|quota reached", re.I)

