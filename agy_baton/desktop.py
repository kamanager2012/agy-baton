"""桌面应用壳。"""
from __future__ import annotations

import json
import os
import plistlib
import shlex
import shutil
import subprocess
import tempfile
import time
import webbrowser

from . import cli as mod_cli
from . import core as mod_core
from . import profiles as mod_profiles
from . import serve as mod_serve
from . import state as mod_state
from . import util as mod_util



def on_wsl() -> bool:
    return mod_util.on_wsl()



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
    """确保 UI 后端在跑：先 systemd / launchd 用户服务，起不来再自己拉一个。"""
    if mod_cli.ui_alive(host, port):
        return True
    started = False
    if mod_util.is_macos() and shutil.which("launchctl"):
        plist = os.path.expanduser("~/Library/LaunchAgents/com.agy-baton.ui.plist")
        if os.path.isfile(plist):
            uid = os.getuid()
            started = subprocess.call(
                ["launchctl", "kickstart", "-k", f"gui/{uid}/com.agy-baton.ui"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0
            if not started:
                started = subprocess.call(
                    ["launchctl", "load", "-w", plist],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0
    elif shutil.which("systemctl"):
        started = subprocess.call(
            ["systemctl", "--user", "start", "agy-baton-ui.service"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0
    deadline = time.time() + wait
    while time.time() < deadline:
        if mod_cli.ui_alive(host, port):
            return True
        time.sleep(0.25)
    if started:
        return False
    logf = open(os.path.join(tempfile.gettempdir(), "agy-baton-ui.log"), "ab")
    subprocess.Popen(mod_util.self_command() + ["serve",
                      "--port", str(port), "--host", host],
                     stdout=logf, stderr=logf, start_new_session=True,
                     env=mod_util.self_env())
    deadline = time.time() + wait
    while time.time() < deadline:
        if mod_cli.ui_alive(host, port):
            return True
        time.sleep(0.25)
    return False



def app_profile_dir_win() -> str:
    base = (win_env("LOCALAPPDATA") or r"C:\Users\Public\AppData\Local").rstrip("\\")
    return base + "\\agy-baton\\app-profile"



def pick_win_browser(desired: str = "auto"):
    for win_path, name in mod_state.APP_WIN_BROWSERS:
        if desired not in ("auto", name.lower()):
            continue
        linux_path = win_to_wsl_path(win_path)
        if linux_path and os.path.exists(linux_path):
            return name, linux_path
    return None, None



def pick_macos_browser(desired: str = "auto"):
    """扫描 macOS Chromium 系浏览器可执行文件。"""
    desired = (desired or "auto").lower()
    candidates = (
        ("chrome", "Google Chrome.app/Contents/MacOS/Google Chrome"),
        ("edge", "Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
        ("chromium", "Chromium.app/Contents/MacOS/Chromium"),
        ("brave", "Brave Browser.app/Contents/MacOS/Brave Browser"),
    )
    roots = ("/Applications", os.path.expanduser("~/Applications"))
    for name, rel in candidates:
        if desired not in ("auto", name):
            continue
        for root in roots:
            exe = os.path.join(root, rel)
            if os.path.isfile(exe):
                return name, exe
    return None, None


def pick_linux_browser(desired: str = "auto"):
    names = ("google-chrome", "chromium", "chromium-browser", "microsoft-edge", "brave-browser")
    for name in names:
        short = name.split("-")[0]
        if desired not in ("auto", name, short):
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
    if mod_util.is_macos():
        name, exe = pick_macos_browser(browser)
        if exe:
            profile = str(mod_state.CONFIG_DIR / "app-profile")
            os.makedirs(profile, exist_ok=True)
            proc = subprocess.Popen(
                [exe] + common + ["--user-data-dir=" + profile],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return name, proc
        return None, None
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
    profile = str(mod_state.CONFIG_DIR / "app-profile")
    os.makedirs(profile, exist_ok=True)
    args = [exe] + common + ["--user-data-dir=" + profile,
                             "--class=agy-baton", "--name=agy-baton"]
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
        "agy-baton", "assets")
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
        png = os.path.join(assets, "agy-baton.png")
        img.resize((512, 512), Image.LANCZOS).save(png)
        ico = os.path.join(assets, "agy-baton.ico")
        img.save(ico, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        out = {"png": png, "ico": ico}
        if not quiet:
            print(mod_core.green("✓ 图标: ") + mod_core.dim(assets))
    except Exception as exc:
        if not quiet:
            print(mod_core.yellow("! 图标生成失败: " + str(exc)))
    return out



def _write_win_launcher(icons: dict) -> bool:
    """创建 Windows 侧隐藏控制台启动脚本 + 桌面/开始菜单快捷方式。"""
    local = win_env("LOCALAPPDATA")
    userprof = win_env("USERPROFILE")
    if not local or not userprof:
        print(mod_core.yellow("! 取不到 Windows 路径，跳过快捷方式"))
        return False
    app_dir_win = local + "\\agy-baton"
    app_dir = win_to_wsl_path(app_dir_win)
    if not app_dir:
        return False
    os.makedirs(app_dir, exist_ok=True)
    ico_win = ""
    if icons.get("ico"):
        ico_win = app_dir_win + "\\agy-baton.ico"
        shutil.copy2(icons["ico"], os.path.join(app_dir, "agy-baton.ico"))
    # VBS：隐藏控制台调起 wsl 里的 agy-baton app
    distro = os.environ.get("WSL_DISTRO_NAME") or "Ubuntu"
    vbs_win = app_dir_win + "\\agy-baton-app.vbs"
    vbs = ('Set sh = CreateObject("WScript.Shell")\r\n'
           'sh.Run "wsl.exe -d ' + distro + ' -e bash -lc ""agy-baton app""", 0, False\r\n')
    with open(os.path.join(app_dir, "agy-baton-app.vbs"), "w", encoding="utf-8-sig") as fh:
        fh.write(vbs)
    # PowerShell 建快捷方式（桌面 + 开始菜单）
    ps_lines = [
        '$ErrorActionPreference = "SilentlyContinue"',
        '$sh = New-Object -ComObject WScript.Shell',
        '$targets = @(',
        '  (Join-Path "' + userprof + '" "Desktop\\' + mod_state.APP_NAME + '.lnk"),',
        '  (Join-Path "' + userprof + '" "AppData\\Roaming\\Microsoft\\Windows\\Start Menu\\Programs\\'
        + mod_state.APP_NAME + '.lnk")',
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
        '  $s.Description = "' + mod_state.APP_NAME + '"',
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
        print(mod_core.green("✓ Windows 桌面 + 开始菜单快捷方式"))
        return True
    print(mod_core.yellow("! 快捷方式创建失败 (exit " + str(rc) + ")"))
    return False



def _install_macos_app_bundle(cli: str, icons: dict, port: int = 3799) -> str:
    """在 ~/Applications/ 生成 agy-baton.app（Spotlight / Dock / 启动台可直接启动）。"""
    app_dir = os.path.expanduser("~/Applications/agy-baton.app")
    contents = os.path.join(app_dir, "Contents")
    macos_dir = os.path.join(contents, "MacOS")
    res_dir = os.path.join(contents, "Resources")
    os.makedirs(macos_dir, exist_ok=True)
    os.makedirs(res_dir, exist_ok=True)
    plist = {
        "CFBundleDevelopmentRegion": "zh_CN",
        "CFBundleDisplayName": mod_state.APP_NAME,
        "CFBundleExecutable": "agy-baton-app",
        "CFBundleIdentifier": "com.agy-baton.app",
        "CFBundleInfoDictionaryVersion": "6.0",
        "CFBundleName": mod_state.APP_NAME,
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": mod_state.VERSION,
        "CFBundleVersion": mod_state.VERSION,
        "LSMinimumSystemVersion": "12.0",
    }
    if icons.get("png") and os.path.isfile(icons["png"]):
        shutil.copy2(icons["png"], os.path.join(res_dir, "agy-baton.png"))
        plist["CFBundleIconFile"] = "agy-baton.png"
    with open(os.path.join(contents, "Info.plist"), "wb") as fh:
        plistlib.dump(plist, fh)
    launcher = os.path.join(macos_dir, "agy-baton-app")
    with open(launcher, "w", encoding="utf-8") as fh:
        fh.write(
            "#!/bin/sh\n"
            'export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"\n'
            f"exec {cli} app --port {int(port)}\n"
        )
    os.chmod(launcher, 0o755)
    return app_dir


def install_launchers(port: int = 3799) -> int:
    """装平台应用启动器（macOS `.app` / Linux & WSL `.desktop` / Windows 快捷方式）。"""
    which_cli = shutil.which("agy-baton") or shutil.which("agy-switch")
    cli = shlex.quote(which_cli) if which_cli else shlex.join(mod_util.self_command())
    icons = write_icon_assets()
    ok = 0
    if mod_util.is_macos():
        app_dir = _install_macos_app_bundle(cli, icons, port)
        print(mod_core.green("✓ macOS 应用启动器: ") + mod_core.dim(app_dir))
        return 1
    apps_dir = os.path.expanduser("~/.local/share/applications")
    icon_dir = os.path.expanduser("~/.local/share/icons/hicolor/256x256/apps")
    os.makedirs(apps_dir, exist_ok=True)
    os.makedirs(icon_dir, exist_ok=True)
    icon_dst = os.path.join(icon_dir, "agy-baton.png")
    if icons.get("png"):
        shutil.copy2(icons["png"], icon_dst)
    desktop = os.path.join(apps_dir, "agy-baton.desktop")
    with open(desktop, "w", encoding="utf-8") as fh:
        fh.write("[Desktop Entry]\nType=Application\nName=" + mod_state.APP_NAME + "\n"
                 "Comment=Antigravity CLI 订阅账号零反代本地接力\n"
                 "Exec=" + cli + f" app --port {int(port)}\nIcon=" + icon_dst + "\n"
                 "Terminal=false\nCategories=Development;Utility;\nStartupNotify=false\n"
                 "Actions=Mini;\n\n"
                 "[Desktop Action Mini]\nName=速切小窗 (Mini)\n"
                 "Exec=" + cli + f" app --mini --port {int(port)}\n")
    os.chmod(desktop, 0o755)
    print(mod_core.green("✓ 应用菜单启动器: ") + mod_core.dim(desktop))
    ok += 1
    if on_wsl():
        if _write_win_launcher(icons):
            ok += 1
    else:
        print(mod_core.dim("  （非 WSL，跳过 Windows 快捷方式）"))
    return ok



def cmd_app(args) -> int:
    port = getattr(args, "port", 3799) or 3799
    mini = bool(getattr(args, "mini", False))
    size = getattr(args, "size", None) or ("380,540" if mini else "1280,900")
    host = "127.0.0.1"
    if getattr(args, "install", False):
        install_launchers(port)
        if not getattr(args, "run_after_install", False):
            print()
            print(mod_core.dim("  以后直接从桌面/应用启动器打开「" + mod_state.APP_NAME + "」，"
                      "或运行 agy-baton app" + (" --mini" if mini else "")))
            return 0
    url = "http://" + host + ":" + str(port) + ("/?mini=1#/mini" if mini else "/")
    if not mod_cli.ui_alive(host, port):
        print(mod_core.dim("  正在启动后台服务…"))
        if not ensure_ui(port, host):
            print(mod_core.yellow("! 后端没起来，试试: agy-baton serve"))
            return 1
    name, proc = launch_app_window(url, browser=getattr(args, "browser", "auto"),
                                   size=size)
    if not proc:
        print(mod_core.yellow("! 没找到可用浏览器（Chrome / Edge / Chromium / Brave）"))
        print(mod_core.dim("  改用默认浏览器打开: " + url))
        webbrowser.open(url)
        return 0
    print(mod_core.green("✓ 已打开应用窗口 (" + str(name) + ")") + mod_core.dim("  " + url))
    if getattr(args, "wait", False) and proc.poll() is None:
        try:
            proc.wait()
        except KeyboardInterrupt:
            pass
    return 0



def cmd_serve(args) -> int:
    mod_serve.serve(args.port, open_browser=args.open, host=args.host)
    return 0



def cmd_run(args) -> int:
    agy_args = args.agy_args
    if agy_args and agy_args[0] == "--":
        agy_args = agy_args[1:]
    return mod_cli.run_isolated(args.account, agy_args)



def cmd_profile(args) -> int:
    action = args.profile_action
    if action == "list":
        rows = mod_profiles.profile_list()
        if args.json:
            print(json.dumps({"ok": True, "profiles": rows}, ensure_ascii=False, indent=2))
        else:
            if not rows:
                print(mod_core.dim("  还没有并行实例"))
            for row in rows:
                print("%s  %-10s  %s" % (row["status"], row["label"], row["path"]))
        return 0
    if action == "start":
        agy_args = args.agy_args
        if agy_args and agy_args[0] == "--":
            agy_args = agy_args[1:]
        result = mod_profiles.profile_start(args.account, agy_args)
    elif action == "stop":
        result = mod_profiles.profile_stop(args.account)
    else:
        result = mod_cli.profile_clone_config(args.account, force=args.force)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0
