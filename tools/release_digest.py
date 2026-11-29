#!/usr/bin/env python3
"""计算 agy_switch/ 发行树摘要（install.sh --sha256 使用）。

    python3 tools/release_digest.py

输出 ``<sha256>  files=<n>``；安装时可：
    ./install.sh --systemd --sha256 <sha256>
"""
from __future__ import annotations

import hashlib
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
ROOT = REPO / "agy_switch"


def tree_digest(root: pathlib.Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    files = 0
    for path in sorted(p for p in root.rglob("*") if p.is_file()
                       and "__pycache__" not in p.parts and not p.name.endswith(".pyc")):
        rel = path.relative_to(root).as_posix().encode()
        data = path.read_bytes()
        digest.update(len(rel).to_bytes(4, "big") + rel)
        digest.update(len(data).to_bytes(8, "big") + data)
        files += 1
    return digest.hexdigest(), files


def main() -> int:
    digest, files = tree_digest(ROOT)
    print(f"{digest}  files={files}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
