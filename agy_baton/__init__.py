"""agy-baton —— Antigravity CLI 订阅账号零反代本地接力与额度看板。

本包按职责拆分（``core``/``accounts``/``quota``/``server``/``cli`` …），
共享可变量集中在 :mod:`agy_baton.state`。

历史兼容层：老代码和测试通过 ``import agy_baton as agy`` 访问扁平命名空间，
因此这里安装一个转发 ``__getattr__/__setattr__`` 的模块对象，把属性读写路由到
真正拥有它的子模块（例如 ``agy.get_store`` -> ``agy_baton.accounts.get_store``）。
新代码请直接 ``from . import accounts`` 使用子模块，不要依赖兼容层。
"""
from __future__ import annotations

import sys as _sys
import types as _types

from . import state as _state
from . import core as _core
from . import util as _util
from . import accounts as _accounts
from . import credentials as _credentials
from . import net as _net
from . import oauth as _oauth
from . import quota as _quota
from . import switch as _switch
from . import render as _render
from . import web as _web
from . import settings as _settings
from . import notify as _notify
from . import import_am as _import_am
from . import update as _update
from . import calls as _calls
from . import quota_stats as _quota_stats
from . import usage_events as _usage_events
from . import request_log as _request_log
from . import usage_hours as _usage_hours
from . import conversations as _conversations
from . import server as _server
from . import serve as _serve
from . import profiles as _profiles
from . import cli as _cli
from . import desktop as _desktop
from . import service as _service
from . import mcp as _mcp
from . import watch as _watch
from . import cli_main as _cli_main

_MODULES = (
    _state, _core, _util, _accounts, _credentials, _net, _oauth, _quota,
    _switch, _render, _web, _settings, _notify, _import_am, _update, _calls,
    _quota_stats, _usage_events, _request_log, _usage_hours, _conversations,
    _server, _serve, _profiles, _cli, _desktop, _service, _mcp, _watch, _cli_main,
)
_OWNERS: dict[str, _types.ModuleType] = {}
for _mod in _MODULES:
    for _name, _value in vars(_mod).items():
        if _name.startswith("__"):
            continue
        _OWNERS[_name] = _mod
# 子模块名（core/store/serve…）由 import 自动挂到包上；兼容层要让同名函数
# （例如 serve）优先，所以查表时先 _OWNERS，再回退到子模块。
_SUBMODULES = {m.__name__.rsplit(".", 1)[-1]: m for m in _MODULES}


class _Facade(_types.ModuleType):
    def __getattr__(self, name):
        owner = _OWNERS.get(name)
        if owner is not None:
            return getattr(owner, name)
        sub = _SUBMODULES.get(name)
        if sub is not None:
            return sub
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

    def __setattr__(self, name, value):
        owner = _OWNERS.get(name)
        if owner is not None:
            setattr(owner, name, value)
        else:
            super().__setattr__(name, value)

    def __delattr__(self, name):
        owner = _OWNERS.get(name)
        if owner is not None:
            delattr(owner, name)
        else:
            super().__delattr__(name)


_facade = _Facade(__name__)
_facade.__path__ = __path__  # type: ignore[name-defined]
_facade.__package__ = __name__
_facade.__file__ = __file__  # type: ignore[name-defined]
_facade.__dict__.update(globals())
for _sub_name in _SUBMODULES:
    _facade.__dict__.pop(_sub_name, None)
_sys.modules[__name__] = _facade
