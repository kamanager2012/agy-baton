"""设置读写。"""
from __future__ import annotations

from . import state as mod_state



def friendly_setting_error(key: str) -> str:
    """把设置校验的原始异常换成给用户看的消息（不暴露英文 Python 异常）。"""
    label = mod_state._SETTING_LABELS_ZH.get(key, key)
    rule = mod_state._SETTING_RULES_ZH.get(key)
    if rule:
        return f"「{label}」{rule}"
    return f"「{label}」需要布尔值" if key in mod_state.DEFAULT_SETTINGS and isinstance(
        mod_state.DEFAULT_SETTINGS.get(key), bool) else f"「{label}」的值无效"



def _coerce_setting(key: str, value):
    if key == "language":
        choice = str(value)
        if choice not in ("zh", "en"):
            raise ValueError("language 必须是 zh 或 en")
        return choice
    if isinstance(value, bool):
        return value
    raise ValueError(key + " 必须是布尔值")
