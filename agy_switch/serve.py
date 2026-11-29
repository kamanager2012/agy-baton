"""serve 启动与预热。"""
from __future__ import annotations

import secrets
import threading
import webbrowser

from . import accounts as mod_accounts
from . import cli as mod_cli
from . import conversations as mod_conversations
from . import core as mod_core
from . import oauth as mod_oauth
from . import server as mod_server
from . import state as mod_state
from . import usage_events as mod_usage_events
from . import usage_hours as mod_usage_hours
from . import watch as mod_watch



def _prewarm_usage_cache() -> None:
    for days in (1, 7, 30, 90, 180, 360):
        try:
            mod_usage_hours.agy_token_usage(days)
            mod_usage_events.agy_token_events(days, limit=120)
        except Exception:
            pass



def serve(port: int = 3799, open_browser: bool = False, host: str = "127.0.0.1") -> None:
    if not mod_conversations.host_allowed(host):
        raise SystemExit(f"拒绝绑定非本机地址 {host}：这个工具管理本机 OAuth 凭据，不应暴露到局域网。")
    mod_accounts.secure_paths()
    for candidate in range(port, port + 20):
        if open_browser and mod_cli.ui_alive(host, candidate):
            url = f"http://{host}:{candidate}/"
            print(mod_core.bold("  agy-switch UI ") + mod_core.cyan(url) + mod_core.dim("  (已在运行，直接打开)"))
            threading.Timer(0.4, lambda: webbrowser.open(url)).start()
            return
        try:
            httpd = mod_server.LocalHTTPServer((host, candidate), mod_server.UIHandler)
            break
        except OSError:
            continue
    else:
        raise SystemExit(f"端口 {port}-{port + 19} 都被占用")
    httpd.agy_token = secrets.token_urlsafe(32)
    url = f"http://{host}:{candidate}/"
    print(mod_core.bold("  agy-switch UI ") + mod_core.cyan(url))
    print(mod_core.dim("  Ctrl-C 退出。账号库: " + str(mod_state.STORE_PATH)))
    mod_oauth._load_login_flows()
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    threading.Thread(target=mod_watch._serve_watch_loop, name="agy-watch", daemon=True).start()
    # 预热常用日期范围，避免第一次切换时重复扫描会话库
    threading.Thread(target=_prewarm_usage_cache, name="agy-usage-warm", daemon=True).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n" + mod_core.dim("bye"))
    finally:
        httpd.server_close()
