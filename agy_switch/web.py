"""Web UI 页面装载。

静态资源在 ``agy_switch/web/`` 下：``index.html`` 保留 ``/*__STYLE__*/`` 与
``/*__JS__*/`` 占位符，加载时把 ``style.css`` 和 ``js/*.js``（按文件名排序）拼进去。
"""
from __future__ import annotations

from pathlib import Path

WEB_DIR = Path(__file__).resolve().parent / "web"


def _read_js() -> str:
    parts = []
    for path in sorted((WEB_DIR / "js").glob("*.js")):
        text = path.read_text("utf-8")
        parts.append(f"\n/* ---- {path.name} ---- */\n" + text)
    return "\n".join(parts)


def load_page() -> str:
    html = (WEB_DIR / "index.html").read_text("utf-8")
    css = (WEB_DIR / "style.css").read_text("utf-8")
    return html.replace("/*__STYLE__*/", css).replace("/*__JS__*/", _read_js())


STATE_HTML = load_page()
