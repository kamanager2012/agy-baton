"""系统通知。"""
from __future__ import annotations

import threading

from . import import_am as mod_import_am
from . import settings as mod_settings
from . import state as mod_state
from . import util as mod_util



def load_settings(store: dict) -> dict:
    out = dict(mod_state.DEFAULT_SETTINGS)
    saved = store.get("settings") if isinstance(store.get("settings"), dict) else {}
    for key in mod_state.DEFAULT_SETTINGS:
        if key not in saved:
            continue
        try:
            out[key] = mod_settings._coerce_setting(key, saved[key])
        except (TypeError, ValueError):
            pass
    return out



def _xml_escape(text: str) -> str:
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&apos;"))



def notify(title: str, body: str, tag: str | None = None, ttl: float = 6 * 3600) -> bool:
    """发一条系统通知。WSL 下走 Windows Toast，其他 Linux 用 notify-send。
    同一 tag 在 ttl 内只提醒一次，避免 30 秒轮询刷屏。返回是否真的发出。"""
    key = tag or (str(title) + "|" + str(body))
    with mod_state._NOTIFY_LOCK:
        last = mod_state._NOTIFY_SEEN.get(key)
        if last is not None and mod_util.now() - last < ttl:
            return False
        mod_state._NOTIFY_SEEN[key] = mod_util.now()
    title, body = str(title)[:120], str(body)[:400]
    threading.Thread(target=mod_import_am._send_notification, args=(title, body), daemon=True).start()
    return True
