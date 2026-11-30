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
