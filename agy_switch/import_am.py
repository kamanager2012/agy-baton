"""Antigravity-Manager 导入。"""
from __future__ import annotations

import base64
import json
import shutil
import subprocess
from pathlib import Path

from . import accounts as mod_accounts
from . import conversations as mod_conversations
from . import notify as mod_notify
from . import state as mod_state
from . import util as mod_util



def _send_notification(title: str, body: str) -> None:
    """真正发通知（在后台线程跑，PowerShell 启动慢也不阻塞 UI 请求）。"""
    try:
        if mod_util.is_macos() and shutil.which("osascript"):
            subprocess.run(
                ["osascript", "-e",
                 'on run argv\ndisplay notification (item 2 of argv) with title (item 1 of argv)\nend run',
                 title, body],
                capture_output=True, timeout=10)
            return
        if mod_state.POWERSHELL_EXE.exists():
            xml = ('<toast><visual><binding template="ToastGeneric"><text>%s</text><text>%s</text>'
                   '</binding></visual></toast>' % (mod_notify._xml_escape(title), mod_notify._xml_escape(body)))
            ps = ('$ErrorActionPreference = "Stop";'
                  '[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;'
                  '[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null;'
                  '$xml = New-Object Windows.Data.Xml.Dom.XmlDocument;'
                  "$xml.LoadXml('%s');"
                  '$toast = [Windows.UI.Notifications.ToastNotification]::new($xml);'
                  '[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("Antigravity 账号切换").Show($toast)'
                  % xml.replace("'", "''"))
            enc = base64.b64encode(ps.encode("utf-16-le")).decode()
            subprocess.run([str(mod_state.POWERSHELL_EXE), "-NoProfile", "-NonInteractive",
                            "-EncodedCommand", enc], capture_output=True, timeout=25)
            return
        if shutil.which("notify-send"):
            subprocess.run(["notify-send", "-a", "agy-switch", title, body],
                           capture_output=True, timeout=10)
    except Exception as exc:
        mod_conversations._note_error("notify", exc)



def notify_if_enabled(store: dict, title: str, body: str, tag: str | None = None,
                      ttl: float = 6 * 3600) -> bool:
    try:
        if not mod_notify.load_settings(store).get("notify", True):
            return False
    except Exception:
        pass
    return mod_notify.notify(title, body, tag=tag, ttl=ttl)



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
    root = source or mod_state.AM_STORE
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
        expiry = (mod_util.rfc3339(float(tok["expiry_timestamp"])) if tok.get("expiry_timestamp")
                  else mod_util.rfc3339(mod_util.now() + int(tok.get("expires_in") or 3000)))
    except Exception:
        expiry = mod_util.rfc3339(mod_util.now() + 3000)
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
            _aid, existing = mod_accounts.find_account(store, cred)
            if existing is not None:
                if skipped is not None:
                    skipped.append(item["email"])
                continue
        try:
            aid = mod_accounts.upsert_live(store, cred, touch_active=False)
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
        added.append(mod_accounts.account_email(acct))
    return added
