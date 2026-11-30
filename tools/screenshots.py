#!/usr/bin/env python3
"""重新生成文档截图 / Regenerate README screenshots.

流程：用 tools/demo_env.py 造一套假数据 -> 起隔离服务 -> Playwright 截 6 个页面（含 380×540 速切小窗 mini.png，中英各一套）。
需要 playwright 与 chromium：``python3 -m pip install playwright && playwright install chromium``。

    python3 tools/screenshots.py            # 输出到 docs/screenshots/{zh,en}/
    python3 tools/screenshots.py --port 3920 --root /tmp/agy-demo
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

PAGES = ["dashboard", "accounts", "requests", "usage", "settings"]


def port_free(port: int) -> bool:
    import socket
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def wait_health(port: int, timeout: float = 20.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=1) as r:
                if json.loads(r.read() or b"{}").get("ok"):
                    return True
        except Exception:
            time.sleep(0.25)
    return False


def set_language(store: Path, lang: str) -> None:
    data = json.loads(store.read_text("utf-8"))
    data.setdefault("settings", {})["language"] = lang
    store.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")


def shoot(lang: str, port: int, root: Path, out: Path) -> list:
    env = dict(os.environ)
    gemini = root / "gemini" / "antigravity-cli"
    env.update({
        "HOME": str(root / "home"),
        "AGYCRED": "none",
        "AGY_BATON_HOME": str(root / "config"),
        "AGY_GEMINI_DIR": str(root / "gemini"),
        "AGY_BATON_LIVE": str(gemini / "antigravity-oauth-token"),
        "AGY_LOG_DIR": str(gemini / "log"),
        "AGY_CONVERSATIONS_DIR": str(gemini / "conversations"),
        "AGY_CONVERSATION_DB": str(gemini / "conversation_summaries.db"),
    })
    if not port_free(port):
        raise RuntimeError(f"端口 {port} 已被占用，先停掉旧服务或用 --port 换一个")
    set_language(root / "config" / "accounts.json", lang)
    proc = subprocess.Popen([sys.executable, "-m", "agy_baton", "serve", "--port", str(port)],
                            cwd=str(REPO), env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    errors: list = []
    try:
        if not wait_health(port):
            raise RuntimeError("隔离服务启动失败")
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1500, "height": 1000}, device_scale_factor=1)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append("console:" + m.text) if m.type == "error" else None)
            for route in PAGES:
                url = f"http://127.0.0.1:{port}/?theme=light#/{route}"
                page.goto(url, wait_until="networkidle")
                time.sleep(2.0)
                # 整页截图时 Chromium 会把 sticky/backdrop-filter 的页头重复画到中间，
                # 截图前把页头改成静态定位，视觉上等价、避免拼接伪影。
                page.add_style_tag(content="header{position:static !important}")
                target = out / lang / f"{route}.png"
                page.screenshot(path=str(target), full_page=True)
                print(f"  {lang}/{route}.png -> {target}")
            page_mini = browser.new_page(viewport={"width": 380, "height": 540}, device_scale_factor=1)
            page_mini.on("pageerror", lambda e: errors.append(str(e)))
            page_mini.on("console", lambda m: errors.append("console:" + m.text) if m.type == "error" else None)
            page_mini.goto(f"http://127.0.0.1:{port}/?theme=light&mini=1#/mini", wait_until="networkidle")
            time.sleep(1.5)
            mini_target = out / lang / "mini.png"
            page_mini.screenshot(path=str(mini_target), full_page=False)
            print(f"  {lang}/mini.png -> {mini_target}")
            page_mini.close()
            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
    return errors


def main() -> int:
    ap = argparse.ArgumentParser(description="重新生成 README 截图（假数据，中英双语）")
    ap.add_argument("--root", default=None, help="演示数据目录（默认使用临时目录并自动清理）")
    ap.add_argument("--port", type=int, default=3912)
    ap.add_argument("--out", default=str(REPO / "docs" / "screenshots"))
    args = ap.parse_args()
    out = Path(args.out)
    tmp_ctx = tempfile.TemporaryDirectory(prefix="agy-baton-demo-") if not args.root else None
    try:
        if tmp_ctx is not None:
            root = Path(tmp_ctx.name)
        else:
            root = Path(args.root)
            if root.exists():
                shutil.rmtree(root)
            root.mkdir(parents=True)
        subprocess.run([sys.executable, str(REPO / "tools" / "demo_env.py"), str(root)],
                       check=True, stdout=subprocess.DEVNULL)
        all_errors = []
        for lang in ("zh", "en"):
            print(f"[{lang}]")
            all_errors += shoot(lang, args.port, root, out)
        if all_errors:
            print("页面错误 / page errors:", json.dumps(all_errors, ensure_ascii=False)[:800])
            return 1
        print("完成 / done:", out)
        return 0
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
