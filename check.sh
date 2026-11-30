#!/usr/bin/env bash
# 本地自检：与 .github/workflows/ci.yml 等价，CI 不可用时用这个。
set -euo pipefail
cd "$(dirname "$0")"

echo "== Python 语法"
python3 -m compileall -q agy_switch tests
python3 - <<'PY'
import pathlib
src = pathlib.Path("bin/agy-switch").read_text(encoding="utf-8")
compile(src, "bin/agy-switch", "exec")
print("  bin/agy-switch 语法 OK")
PY

echo "== install.sh 语法"
bash -n install.sh

echo "== Web UI JS 语法"
python3 - <<'PY'
import pathlib, re
web = pathlib.Path("agy_switch/web")
parts = []
for path in sorted((web / "js").glob("*.js")):
    parts.append(path.read_text(encoding="utf-8"))
    print("  %s (%d 行)" % (path.name, path.read_text(encoding="utf-8").count("\n") + 1))
html = (web / "index.html").read_text(encoding="utf-8")
inline = "\n".join(re.findall(r"<script[^>]*>(.*?)</script>", html, re.S))
pathlib.Path("/tmp/agy-switch-inline.js").write_text(inline, encoding="utf-8")
pathlib.Path("/tmp/agy-switch-page.js").write_text("\n".join(parts), encoding="utf-8")
PY
if command -v node >/dev/null 2>&1; then
  node --check /tmp/agy-switch-inline.js
  node --check /tmp/agy-switch-page.js && echo "  OK"
else
  echo "  跳过：没装 node"
fi

echo "== ruff（高信号规则）"
if command -v ruff >/dev/null 2>&1; then
  ruff check --select F821,F811,F401,E9,F841 agy_switch tests tools bin/agy-switch
else
  echo "  跳过：没装 ruff"
fi

echo "== 包导入冒烟"
python3 -c "import agy_switch; print('  version', agy_switch.VERSION)"

echo "== 单元测试"
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests

echo "✓ 全部通过"
