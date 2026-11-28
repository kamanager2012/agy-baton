#!/usr/bin/env bash
# 本地自检：与 .github/workflows/ci.yml 等价，CI 不可用时用这个。
set -euo pipefail
cd "$(dirname "$0")"

echo "== Python 语法"
python3 -m py_compile agy_switch.py

echo "== install.sh 语法"
bash -n install.sh

echo "== 内联 JS 语法"
python3 - <<'PY'
import pathlib, re
src = pathlib.Path("agy_switch.py").read_text(encoding="utf-8")
js = "\n".join(re.findall(r"<script[^>]*>(.*?)</script>", src, re.S))
pathlib.Path("/tmp/agy-switch-page.js").write_text(js, encoding="utf-8")
print("  提取 %d 行 JS" % (js.count("\n") + 1))
PY
if command -v node >/dev/null 2>&1; then
  node --check /tmp/agy-switch-page.js && echo "  OK"
else
  echo "  跳过：没装 node"
fi

echo "== ruff（高信号规则）"
if command -v ruff >/dev/null 2>&1; then
  ruff check --select F821,F811,F401,E9,F841 agy_switch.py tests/
else
  echo "  跳过：没装 ruff"
fi

echo "== 单元测试"
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests

echo "✓ 全部通过"
