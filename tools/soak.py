#!/usr/bin/env python3
"""观察期采样器：定时读取 /api/health 落成 JSONL，供事后看 p95/errors/watch 是否稳定。

用法: python3 tools/soak.py --hours 24 --interval 60 --out /tmp/agy-soak.jsonl
不依赖仓库内模块，只用标准库；每行一个样本，追加写。
"""
import argparse
import json
import re
import sys
import time
import urllib.request

TOKEN_RE = re.compile(r'window\.__AGY_TOKEN__\s*=\s*"([^"]+)"')


def fetch(url: str, token: str = "", timeout: float = 10.0) -> str:
    req = urllib.request.Request(url)
    if token:
        req.add_header("X-Agy-Switch-Token", token)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "replace")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:3799")
    ap.add_argument("--hours", type=float, default=24.0)
    ap.add_argument("--interval", type=float, default=60.0)
    ap.add_argument("--out", default="/tmp/agy-soak.jsonl")
    args = ap.parse_args()

    deadline = time.time() + args.hours * 3600
    token, errors = "", 0
    with open(args.out, "a", encoding="utf-8") as fh:
        while time.time() < deadline:
            sample = {"ts": int(time.time())}
            try:
                if not token:
                    token = (TOKEN_RE.search(fetch(args.base + "/")) or [None, ""])[1]
                sample["health"] = json.loads(fetch(args.base + "/api/health", token))
                errors = 0
            except Exception as exc:
                errors += 1
                sample["error"] = "%s: %s" % (type(exc).__name__, exc)
                if errors >= 3:      # 服务重启后 token 失效，强制重取
                    token, errors = "", 0
            fh.write(json.dumps(sample, ensure_ascii=False) + "\n")
            fh.flush()
            time.sleep(args.interval)
    return 0


if __name__ == "__main__":
    sys.exit(main())
