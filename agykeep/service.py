"""跨平台后台 UI 服务管理：Linux/WSL systemd --user 与 macOS launchd。"""
from __future__ import annotations

import json
import os
import plistlib
import shlex
import shutil
import subprocess
import time
from pathlib import Path

from . import cli as mod_cli
from . import core as mod_core
from . import state as mod_state
from . import util as mod_util


SYSTEMD_UNIT_NAME = "agykeep-ui.service"
LEGACY_SYSTEMD_UNIT_NAMES = ("agy-baton-ui.service", "agy-switch-ui.service")
LEGACY_SYSTEMD_UNIT_NAME = LEGACY_SYSTEMD_UNIT_NAMES[-1]
LAUNCHD_LABEL = "com.agykeep.ui"
LEGACY_LAUNCHD_LABELS = ("com.agy-baton.ui", "com.agy-switch.ui")
LEGACY_LAUNCHD_LABEL = LEGACY_LAUNCHD_LABELS[-1]


def systemd_unit_path() -> Path:
    cfg = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return Path(cfg) / "systemd" / "user" / SYSTEMD_UNIT_NAME


def launchd_plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LAUNCHD_LABEL}.plist"


def _systemd_user_available() -> bool:
    if mod_util.is_macos() or not shutil.which("systemctl"):
        return False
    try:
        r = subprocess.run(
            ["systemctl", "--user", "show-environment"],
            capture_output=True, text=True, timeout=5)
        return r.returncode == 0
    except Exception:
        return False


def service_manager() -> str:
    if mod_util.is_macos():
        return "launchd" if shutil.which("launchctl") else "none"
    return "systemd" if _systemd_user_available() else "none"


def _resolve_exec_args() -> list[str]:
    which_cli = shutil.which("agykeep") or shutil.which("agy-baton") or shutil.which("agy-switch")
    if which_cli:
        return [which_cli]
    local_bin = Path.home() / ".local" / "bin" / "agykeep"
    if local_bin.is_file() and os.access(local_bin, os.X_OK):
        return [str(local_bin)]
    return mod_util.self_command()


def render_systemd_unit(exec_args: list[str] | None = None,
                        port: int = 3799, host: str = "127.0.0.1") -> str:
    """生成 systemd --user unit 文本（只绑定回环地址）。"""
    args = list(exec_args or _resolve_exec_args()) + ["serve", "--port", str(int(port)), "--host", str(host)]
    exec_start = shlex.join(args)
    return (
        "[Unit]\n"
        "Description=agykeep Web UI (Antigravity account keeper)\n"
        "After=network.target\n\n"
        "[Service]\n"
        "Type=simple\n"
        f"ExecStart={exec_start}\n"
        "Restart=on-failure\n"
        "RestartSec=2\n"
        "TimeoutStopSec=15\n"
        "KillMode=mixed\n"
        "Environment=PYTHONUNBUFFERED=1\n"
        'Environment="PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin"\n'
        "NoNewPrivileges=yes\n"
        "# 不能用 PrivateTmp：切号后的「重启会话」要读 /proc/<pid>/cwd 与 /tmp 里的 tmux/herdr socket。\n"
        "MemoryMax=2G\n"
        "OOMPolicy=stop\n\n"
        "[Install]\n"
        "WantedBy=default.target\n"
    )


def render_launchd_plist(exec_args: list[str] | None = None,
                         port: int = 3799, host: str = "127.0.0.1",
                         log_dir: str | Path | None = None) -> bytes:
    """生成 macOS LaunchAgent plist 字节流（只绑定回环地址）。"""
    args = list(exec_args or _resolve_exec_args()) + ["serve", "--port", str(int(port)), "--host", str(host)]
    logs = Path(log_dir) if log_dir else (mod_state.CONFIG_DIR / "logs")
    log_file = str(logs / "ui.log")
    path_env = f"{Path.home() / '.local' / 'bin'}:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
    payload = {
        "Label": LAUNCHD_LABEL,
        "ProgramArguments": args,
        "RunAtLoad": True,
        "KeepAlive": True,
        "EnvironmentVariables": {
            "PYTHONUNBUFFERED": "1",
            "PATH": path_env,
        },
        "StandardOutPath": log_file,
        "StandardErrorPath": log_file,
    }
    return plistlib.dumps(payload, fmt=plistlib.FMT_XML, sort_keys=True)


def _wait_ui_alive(host: str, port: int, wait: float = 8.0) -> bool:
    deadline = time.time() + max(0.5, float(wait))
    while time.time() < deadline:
        if mod_cli.ui_alive(host, port):
            return True
        time.sleep(0.25)
    return mod_cli.ui_alive(host, port)


def service_status(port: int = 3799, host: str = "127.0.0.1") -> dict:
    plat = mod_util.platform_tag()
    mgr = service_manager()
    unit_path = launchd_plist_path() if mod_util.is_macos() else systemd_unit_path()
    installed = unit_path.is_file()
    active = False
    if mgr == "launchd" and installed:
        uid = os.getuid()
        r = subprocess.run(["launchctl", "print", f"gui/{uid}/{LAUNCHD_LABEL}"],
                           capture_output=True, text=True, timeout=5)
        if r.returncode == 0:
            active = "state = running" in (r.stdout or "").lower()
        else:
            r2 = subprocess.run(["launchctl", "list", LAUNCHD_LABEL],
                                capture_output=True, text=True, timeout=5)
            active = r2.returncode == 0
    elif mgr == "systemd" and installed:
        r = subprocess.run(["systemctl", "--user", "is-active", SYSTEMD_UNIT_NAME],
                           capture_output=True, text=True, timeout=5)
        active = r.returncode == 0 and (r.stdout or "").strip() == "active"
    alive = mod_cli.ui_alive(host, port)
    return {
        "ok": True,
        "platform": plat,
        "manager": mgr,
        "unit_path": str(unit_path),
        "installed": installed,
        "service_active": active,
        "running": alive,
        "port": int(port),
        "url": f"http://{host}:{int(port)}/",
    }


def _backup_unit_if_exists(path: Path) -> None:
    if path.is_file():
        bak = path.with_name(path.name + ".bak")
        try:
            shutil.copy2(path, bak)
        except OSError:
            pass


def _cleanup_legacy_service(mgr: str) -> None:
    """升级迁移时停用并清理 agy-baton / agy-switch 旧后台服务，避免抢占同一端口。"""
    if mod_util.is_macos():
        for label in LEGACY_LAUNCHD_LABELS:
            legacy_plist = Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"
            if mgr == "launchd":
                uid = os.getuid()
                subprocess.run(["launchctl", "bootout", f"gui/{uid}/{label}"],
                               capture_output=True, timeout=8)
                if legacy_plist.is_file():
                    subprocess.run(["launchctl", "unload", "-w", str(legacy_plist)],
                                   capture_output=True, timeout=8)
            for p in (legacy_plist, legacy_plist.with_name(legacy_plist.name + ".bak")):
                try:
                    p.unlink()
                except FileNotFoundError:
                    pass
        return
    for name in LEGACY_SYSTEMD_UNIT_NAMES:
        legacy_unit = systemd_unit_path().with_name(name)
        if mgr == "systemd":
            r = subprocess.run(["systemctl", "--user", "is-active", "--quiet", name],
                               capture_output=True, timeout=5)
            if legacy_unit.is_file() or r.returncode == 0:
                subprocess.run(["systemctl", "--user", "disable", "--now", name],
                               capture_output=True, timeout=10)
        for p in (legacy_unit, legacy_unit.with_name(legacy_unit.name + ".bak")):
            try:
                p.unlink()
            except FileNotFoundError:
                pass


def service_install(port: int = 3799, host: str = "127.0.0.1", wait: float = 8.0) -> dict:
    mgr = service_manager()
    if mgr == "none":
        unit_path = launchd_plist_path() if mod_util.is_macos() else systemd_unit_path()
        return {
            "ok": False,
            "skipped": True,
            "platform": mod_util.platform_tag(),
            "manager": mgr,
            "unit_path": str(unit_path),
            "reason": "当前会话没有可用的 systemd --user 或 launchd",
        }
    _cleanup_legacy_service(mgr)
    if mgr == "launchd":
        plist = launchd_plist_path()
        plist.parent.mkdir(parents=True, exist_ok=True)
        logs = mod_state.CONFIG_DIR / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(logs, 0o700)
        except OSError:
            pass
        _backup_unit_if_exists(plist)
        plist.write_bytes(render_launchd_plist(port=port, host=host, log_dir=logs))
        os.chmod(plist, 0o644)
        uid = os.getuid()
        subprocess.run(["launchctl", "bootout", f"gui/{uid}/{LAUNCHD_LABEL}"],
                       capture_output=True, text=True, timeout=8)
        r = subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(plist)],
                           capture_output=True, text=True, timeout=10)
        if r.returncode != 0:
            subprocess.run(["launchctl", "unload", str(plist)],
                           capture_output=True, text=True, timeout=5)
            r = subprocess.run(["launchctl", "load", "-w", str(plist)],
                               capture_output=True, text=True, timeout=10)
        subprocess.run(["launchctl", "kickstart", "-k", f"gui/{uid}/{LAUNCHD_LABEL}"],
                       capture_output=True, text=True, timeout=8)
        alive = _wait_ui_alive(host, port, wait=wait)
        return {
            "ok": r.returncode == 0 and alive,
            "manager": "launchd",
            "unit_path": str(plist),
            "running": alive,
            "port": int(port),
            "url": f"http://{host}:{int(port)}/",
            "error": (r.stderr or r.stdout or "").strip()[:200] if not alive else "",
        }
    unit = systemd_unit_path()
    unit.parent.mkdir(parents=True, exist_ok=True)
    _backup_unit_if_exists(unit)
    unit.write_text(render_systemd_unit(port=port, host=host), "utf-8")
    os.chmod(unit, 0o644)
    subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True, text=True, timeout=10)
    was_active = subprocess.run(
        ["systemctl", "--user", "is-active", "--quiet", SYSTEMD_UNIT_NAME],
        capture_output=True, timeout=5).returncode == 0
    if was_active:
        r = subprocess.run(["systemctl", "--user", "restart", SYSTEMD_UNIT_NAME],
                           capture_output=True, text=True, timeout=15)
    else:
        r = subprocess.run(["systemctl", "--user", "enable", "--now", SYSTEMD_UNIT_NAME],
                           capture_output=True, text=True, timeout=15)
    alive = _wait_ui_alive(host, port, wait=wait)
    return {
        "ok": r.returncode == 0 and alive,
        "manager": "systemd",
        "unit_path": str(unit),
        "running": alive,
        "port": int(port),
        "url": f"http://{host}:{int(port)}/",
        "error": (r.stderr or r.stdout or "").strip()[:200] if not alive else "",
    }


def service_restart(port: int = 3799, host: str = "127.0.0.1", wait: float = 8.0) -> dict:
    mgr = service_manager()
    if mgr == "none":
        return {"ok": False, "skipped": True, "manager": mgr,
                "reason": "当前会话没有可用的 systemd --user 或 launchd"}
    if mgr == "launchd":
        plist = launchd_plist_path()
        if not plist.is_file():
            return service_install(port=port, host=host, wait=wait)
        uid = os.getuid()
        r = subprocess.run(["launchctl", "kickstart", "-k", f"gui/{uid}/{LAUNCHD_LABEL}"],
                           capture_output=True, text=True, timeout=10)
        if r.returncode != 0:
            subprocess.run(["launchctl", "unload", str(plist)], capture_output=True, timeout=5)
            r = subprocess.run(["launchctl", "load", "-w", str(plist)],
                               capture_output=True, text=True, timeout=10)
        alive = _wait_ui_alive(host, port, wait=wait)
        return {"ok": r.returncode == 0 and alive, "manager": "launchd",
                "unit_path": str(plist), "running": alive, "port": int(port),
                "url": f"http://{host}:{int(port)}/"}
    unit = systemd_unit_path()
    if not unit.is_file():
        return service_install(port=port, host=host, wait=wait)
    subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True, timeout=10)
    r = subprocess.run(["systemctl", "--user", "restart", SYSTEMD_UNIT_NAME],
                       capture_output=True, text=True, timeout=15)
    alive = _wait_ui_alive(host, port, wait=wait)
    return {"ok": r.returncode == 0 and alive, "manager": "systemd",
            "unit_path": str(unit), "running": alive, "port": int(port),
            "url": f"http://{host}:{int(port)}/"}


def service_uninstall() -> dict:
    mgr = service_manager()
    _cleanup_legacy_service(mgr)
    if mod_util.is_macos():
        plist = launchd_plist_path()
        if mgr == "launchd":
            uid = os.getuid()
            subprocess.run(["launchctl", "bootout", f"gui/{uid}/{LAUNCHD_LABEL}"],
                           capture_output=True, timeout=8)
            subprocess.run(["launchctl", "unload", "-w", str(plist)],
                           capture_output=True, timeout=8)
        for p in (plist, plist.with_name(plist.name + ".bak")):
            try:
                p.unlink()
            except FileNotFoundError:
                pass
        return {"ok": True, "manager": mgr, "removed": str(plist)}
    unit = systemd_unit_path()
    if mgr == "systemd":
        subprocess.run(["systemctl", "--user", "disable", "--now", SYSTEMD_UNIT_NAME],
                       capture_output=True, timeout=10)
        subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True, timeout=10)
    for p in (unit, unit.with_name(unit.name + ".bak")):
        try:
            p.unlink()
        except FileNotFoundError:
            pass
    return {"ok": True, "manager": mgr, "removed": str(unit)}


def cmd_service(args) -> int:
    action = getattr(args, "service_action", None) or "status"
    port = int(getattr(args, "port", 3799) or 3799)
    host = "127.0.0.1"
    if action == "install":
        res = service_install(port=port, host=host)
    elif action == "restart":
        res = service_restart(port=port, host=host)
    elif action == "uninstall":
        res = service_uninstall()
    else:
        res = service_status(port=port, host=host)
    if getattr(args, "json", False):
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if (res.get("ok") or res.get("skipped")) else 1
    if action == "status":
        print(mod_core.bold("  agykeep 后台服务"))
        print(f"  平台        {res['platform']} ({res['manager']})")
        print(f"  配置路径    {res['unit_path']} ({'已安装' if res['installed'] else '未安装'})")
        print(f"  运行状态    {mod_core.green('运行中') if res['running'] else mod_core.dim('未运行')}  {res['url']}")
        return 0
    if res.get("skipped"):
        print(mod_core.yellow("! " + (res.get("reason") or "跳过后台服务配置")))
        return 0
    if res.get("ok"):
        print(mod_core.green(f"✓ service {action} 完成") + (f"  {res.get('url') or res.get('removed') or ''}"))
        return 0
    print(mod_core.red(f"✗ service {action} 失败: ") + (res.get("error") or ""))
    return 1
