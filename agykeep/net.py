"""HTTP 层错误类型。

合规改造后 agykeep 不再直接请求 Google OAuth/内部额度接口；本模块只保留
服务端请求体校验所需的异常类型，避免误以为还有可用的外部 HTTP 通道。
"""
from __future__ import annotations


class BodyTooLarge(Exception):
    """请求体超过上限；由 HTTP 层转成 413，而不是静默丢掉。"""


class BadRequest(Exception):
    """请求体/参数不合法；由 HTTP 层转成 400，而不是静默吞成空对象。"""
