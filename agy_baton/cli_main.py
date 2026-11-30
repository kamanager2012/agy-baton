"""参数解析与进程入口。"""
from __future__ import annotations

import argparse
import os
import sys
import traceback

from . import accounts as mod_accounts
from . import cli as mod_cli
from . import core as mod_core
from . import desktop as mod_desktop
from . import mcp as mod_mcp
from . import oauth as mod_oauth
from . import service as mod_service
from . import state as mod_state
from . import watch as mod_watch



def _subparser(subparsers, name, **kwargs):
    kwargs.setdefault("formatter_class", mod_core.LocalizedHelpFormatter)
    return subparsers.add_parser(name, **kwargs)



def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="agy-baton",
        description="Antigravity CLI (agy) 订阅账号一键切换",
        formatter_class=mod_core.LocalizedHelpFormatter,
        epilog="""示例:
  agy-baton import              # 收录 agy 当前登录的账号
  agy-baton add                 # 浏览器登录添加第二个账号
  agy-baton list                # 看账号 + 额度
  agy-baton use 2               # 一键切到第 2 个
  agy-baton serve --open        # 打开一键切换界面
""")
    p.add_argument("--version", action="version", version=f"agy-baton {mod_state.VERSION}")
    p.add_argument("--lang", choices=("zh", "en"), default=None,
                   help="界面语言 / Interface language")
    sub = p.add_subparsers(dest="command", required=True)

    sp = _subparser(sub,"status", help="当前状态")
    sp.add_argument("--json", action="store_true", help="输出 JSON（同 ls --json）")
    sp.set_defaults(func=mod_cli.cmd_status)
    _subparser(sub,"current", help="`status` 的别名（AM CLI 风格）").set_defaults(func=mod_cli.cmd_status)

    sp = _subparser(sub,"statusline", help="单行状态（可接到 agy 的 statusLine）")
    sp.add_argument("--json", action="store_true", help="输出 JSON")
    sp.add_argument("--color", action="store_true", help="强制 ANSI 颜色")
    sp.set_defaults(func=mod_cli.cmd_statusline)

    def _list_parser(name: str, help_text: str):
        sp = _subparser(sub,name, help=help_text)
        sp.add_argument("--json", action="store_true", help="输出 JSON")
        sp.add_argument("--no-quota", action="store_true", help="不查额度（更快）")
        sp.set_defaults(func=mod_cli.cmd_list)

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
        sp.set_defaults(func=mod_cli.cmd_use)

    _use_parser("use", "一键切换账号")
    _use_parser("switch", "`use` 的别名（AM CLI 风格）")
    _use_parser("s", "`switch` 的短别名")

    sp = _subparser(sub,"verify", help="自检：账号库 / 实时凭据 / 可续期性 / 环境")
    sp.add_argument("--json", action="store_true", help="输出 JSON")
    sp.add_argument("--quota", action="store_true", help="同时验证额度接口（需要网络）")
    sp.set_defaults(func=mod_cli.cmd_verify)

    sp = _subparser(sub,"backup", help="备份账号库/登录流程/额度历史（0600 tar.gz）")
    sp.add_argument("--out", help="输出文件（默认 ~/.config/agy-baton/backups/）")
    sp.set_defaults(func=mod_watch.cmd_backup)

    sp = _subparser(sub,"restore", help="从备份恢复数据（会覆盖，须 --force）")
    sp.add_argument("archive", help="backup 生成的 tar.gz")
    sp.add_argument("--force", action="store_true", help="确认覆盖当前账号库")
    sp.set_defaults(func=mod_watch.cmd_restore)

    sp = _subparser(sub,"conv", help="阅读某个 agy 会话的内容（默认最近一次）")
    sp.add_argument("conversation", nargs="?", help="完整 ID / 前缀（默认最近一次）")
    sp.add_argument("--limit", type=int, default=120, help="最多显示多少条消息（默认 120）")
    sp.add_argument("--json", action="store_true", help="输出 JSON")
    sp.set_defaults(func=mod_cli.cmd_conv)

    sp = _subparser(sub,"conversations", aliases=["convs", "sessions"],
                        help="列出 agy 本地对话（切号后续接用）")
    sp.add_argument("-n", "--limit", type=int, default=15, help="显示条数（默认 15）")
    sp.set_defaults(func=mod_cli.cmd_conversations)

    sp = _subparser(sub,"add", help="浏览器 OAuth 添加账号")
    sp.add_argument("--use-after", action="store_true", help="添加完立刻切换过去")
    sp.set_defaults(func=mod_cli.cmd_add)

    sp = _subparser(sub,"import", help="收录 agy 当前登录（或指定凭据文件 / --ide）")
    sp.add_argument("path", nargs="?", help="凭据 JSON 路径（默认收录 agy 当前登录）")
    sp.add_argument("--ide", action="store_true", help="收录 Antigravity IDE 的登录 (~/.gemini/jetski-standalone-oauth-token)")
    sp.set_defaults(func=mod_cli.cmd_import)

    sp = _subparser(sub,"refresh", help="离线续期 refresh_token")
    sp.add_argument("account", nargs="?", help="不写则全部续期")
    sp.set_defaults(func=mod_cli.cmd_refresh)

    sp = _subparser(sub,"usage", aliases=["tokens", "token-usage"],
                        help="真实 token 账本（解析 agy 会话库）")
    sp.add_argument("--days", type=int, default=7, help="统计天数（默认 7）")
    sp.add_argument("--fresh", action="store_true", help="跳过缓存重新扫描")
    sp.add_argument("--md", nargs="?", const="-", help="导出 Markdown（不写路径则输出到 stdout）")
    sp.set_defaults(func=mod_cli.cmd_usage)
    sp = _subparser(sub,"models", help="查模型级额度（fetchAvailableModels 的 quotaInfo）")
    sp.add_argument("account", nargs="?", help="账号邮箱（缺省用当前账号）")
    sp.set_defaults(func=mod_cli.cmd_models)

    sp = _subparser(sub,"quota", help="查额度 / 套餐")
    sp.add_argument("account", nargs="?")
    sp.add_argument("--cached", action="store_true", help="用 120 秒缓存")
    sp.add_argument("--used", action="store_true", help="显示已用占比（默认剩余）")
    sp.add_argument("--raw", action="store_true", help="输出服务端原始响应（排查新档位/字段变化）")
    sp.set_defaults(func=mod_cli.cmd_quota)

    sp = _subparser(sub,"import-am", help="从 Antigravity-Manager（agy manager）导入账号")
    sp.add_argument("--all", action="store_true", help="导入全部账号")
    sp.add_argument("--email", action="append", help="只导入指定邮箱，可重复")
    sp.add_argument("--dir", help="Antigravity-Manager 数据目录（默认 ~/.antigravity_tools）")
    sp.add_argument("--overwrite", action="store_true", help="用 AM 的凭据覆盖账号库里已有账号")
    sp.set_defaults(func=mod_cli.cmd_import_am)

    sp = _subparser(sub,"import-ccswitch", help="整批导入 cc-switch 里已有的 agy 账号")
    sp.add_argument("path", nargs="?", help="默认 ~/.cc-switch/agy_accounts.json")
    sp.set_defaults(func=mod_cli.cmd_import_ccswitch)

    _subparser(sub,"dedupe", help="合并账号库里重复的同一 Google 账号").set_defaults(func=mod_cli.cmd_dedupe)

    sp = _subparser(sub,"remove", help="删除账号（不动 agy 当前登录）")
    sp.add_argument("account")
    sp.add_argument("-y", "--yes", action="store_true")
    sp.set_defaults(func=mod_cli.cmd_remove)

    sp = _subparser(sub,"app", aliases=["ui"], help="以桌面应用窗口打开（--app 模式）")
    sp.add_argument("--install", action="store_true", help="安装桌面/开始菜单启动器与图标")
    sp.add_argument("--run", dest="run_after_install", action="store_true",
                    help="安装后立刻打开窗口")
    sp.add_argument("--mini", action="store_true", help="打开紧凑速切小窗（类托盘极简视图）")
    sp.add_argument("--browser", default="auto", choices=["auto", "chrome", "edge", "chromium", "brave"],
                    help="用哪个浏览器开窗口（默认自动）")
    sp.add_argument("--size", default=None, help="窗口尺寸，如 1280,900（--mini 默认 380,540）")
    sp.add_argument("--port", type=int, default=3799)
    sp.add_argument("--wait", action="store_true", help="等待窗口关闭（默认后台）")
    sp.set_defaults(func=mod_desktop.cmd_app)

    sp = _subparser(sub,"service", help="管理开机自启后台 UI 服务（Linux systemd / macOS launchd）")
    sp.add_argument("service_action", nargs="?", default="status",
                    choices=["status", "install", "restart", "uninstall"],
                    help="service 操作：status / install / restart / uninstall")
    sp.add_argument("--port", type=int, default=3799)
    sp.add_argument("--json", action="store_true", help="输出 JSON")
    sp.set_defaults(func=mod_service.cmd_service)

    sp = _subparser(sub,"serve", help="启动一键切换 Web UI")
    sp.add_argument("--port", type=int, default=3799)
    sp.add_argument("--host", default="127.0.0.1")
    sp.add_argument("--open", action="store_true", help="自动打开浏览器")
    sp.set_defaults(func=mod_desktop.cmd_serve)

    sp = _subparser(sub,"tmux", help="在 tmux 里启动 agy（之后切号可原窗口一键重启续接）")
    sp.add_argument("conversation", nargs="?", help="要续接的对话 ID（默认 --continue 最近对话）")
    sp.add_argument("-s", "--session", default="agy", help="tmux 会话名（默认 agy）")
    sp.add_argument("-d", "--detach", action="store_true", help="不接管当前终端，后台启动")
    sp.set_defaults(func=mod_watch.cmd_tmux)

    sp = _subparser(sub,"run", help="用私有 --gemini_dir 并行运行另一个账号")
    sp.add_argument("account")
    sp.add_argument("agy_args", nargs=argparse.REMAINDER, help="-- 之后的参数原样传给 agy")
    sp.set_defaults(func=mod_desktop.cmd_run)

    sp = _subparser(sub,"profile", aliases=["profiles"], help="管理并行 agy 实例")
    psp = sp.add_subparsers(dest="profile_action", required=True)
    profile_parser = _subparser(psp,"list", help="列出并行实例")
    profile_parser.add_argument("--json", action="store_true")
    profile_parser.set_defaults(func=mod_desktop.cmd_profile)
    profile_parser = _subparser(psp,"start", help="后台启动并行实例")
    profile_parser.add_argument("account")
    profile_parser.add_argument("agy_args", nargs=argparse.REMAINDER)
    profile_parser.set_defaults(func=mod_desktop.cmd_profile)
    profile_parser = _subparser(psp,"stop", help="停止并行实例")
    profile_parser.add_argument("account")
    profile_parser.set_defaults(func=mod_desktop.cmd_profile)
    profile_parser = _subparser(psp,"clone-config", help="克隆共享配置到实例")
    profile_parser.add_argument("account")
    profile_parser.add_argument("--force", action="store_true")
    profile_parser.set_defaults(func=mod_desktop.cmd_profile)
    sp = _subparser(sub,"mcp", help="MCP stdio 服务：给 Claude Code / Codex 之类编排器查号、挑号、切号")
    sp.add_argument("--print-config", action="store_true", help="打印 MCP 客户端配置片段")
    sp.add_argument("--self-test", action="store_true", help="跑一次 agy_status，检查账号库可读")
    sp.set_defaults(func=mod_mcp.cmd_mcp)

    sp = _subparser(sub,"watch", help="盯 agy 日志：额度耗尽时自动切到余量最多的账号")
    sp.add_argument("--interval", type=float, default=30, help="扫描间隔秒（默认 30）")
    sp.add_argument("--cooldown", type=float, default=None,
                    help="两次自动切换的最小间隔秒（默认读取设置）")
    sp.add_argument("--max-hops", type=int, default=None,
                    help="连续自动切换上限（默认读取设置）")
    sp.add_argument("--refresh", action="store_true", help="命中时先强制刷新额度再选号")
    sp.add_argument("--dry-run", action="store_true", help="只打印打算切到谁，不动凭据")
    sp.add_argument("--once", action="store_true", help="只扫一轮就退出")
    sp.set_defaults(func=mod_watch.cmd_watch)

    _subparser(sub,"doctor", help="环境自检").set_defaults(func=mod_watch.cmd_doctor)
    _subparser(sub,"version", help="版本").set_defaults(func=mod_watch.cmd_version)
    return p



def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    try:
        sys.stdout.reconfigure(line_buffering=True)
        sys.stderr.reconfigure(line_buffering=True)
    except Exception:
        pass
    global CLI_LANG
    mod_state.CLI_LANG = mod_core.resolve_cli_language(argv)
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        mod_accounts.secure_paths()
        return args.func(args) or 0
    except SystemExit as exc:
        if isinstance(exc.code, str):
            print(mod_core.red(mod_core.cli_tr("错误: ")) + exc.code, file=sys.stderr)
            return 2
        raise
    except mod_oauth.ReauthNeeded as exc:
        print(mod_core.red(mod_core.cli_tr("需要重新登录: ")) + str(exc), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n" + mod_core.cli_tr("已取消"), file=sys.stderr)
        return 130
    except Exception as exc:
        print(mod_core.red(mod_core.cli_tr("内部错误: ")) + f"{exc}", file=sys.stderr)
        if os.environ.get("AGY_BATON_DEBUG") or os.environ.get("AGY_SWITCH_DEBUG"):
            traceback.print_exc()
        return 1
