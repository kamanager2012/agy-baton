#!/usr/bin/env bash
# agykeep 安装/升级/回滚脚本（Linux systemd + macOS launchd 生产运维入口）
#
# 用法：
#   ./install.sh                     # 只装命令行工具
#   ./install.sh --service           # 额外安装并启动 Web UI 服务（Linux systemd / macOS launchd，127.0.0.1:3799）
#   ./install.sh --systemd           # 同 --service（兼容旧参数名）
#   ./install.sh --all               # 命令 + 服务 + 桌面启动器（.desktop / macOS .app / Windows 快捷方式）
#   ./install.sh --no-service        # 仅安装 CLI，跳过后台服务配置
#   ./install.sh --upgrade           # 升级：备份旧版本 → 原子替换应用目录 → 重启服务 → 健康检查；失败自动回滚
#   ./install.sh --rollback          # 回滚到上一个应用版本并重启服务
#   ./install.sh --uninstall         # 卸载（保留账号库 ~/.config/agykeep）
#   ./install.sh --uninstall --purge --yes   # 连数据一起删（不可恢复）
#
# 可选：
#   --sha256 <hex>    校验 agykeep/ 发行树摘要（python3 tools/release_digest.py）后再安装
#   --port <n>        服务端口（默认 3799）
#
# 环境变量：AGYKEEP_PORT / AGYKEEP_HOME / AGYKEEP_NO_SERVICE=1（兼容 AGY_BATON_* / AGY_SWITCH_*）
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OS_NAME="$(uname -s)"
PKG_SRC="$SRC_DIR/agykeep"
APP_ROOT="${XDG_DATA_HOME:-${HOME}/.local/share}/agykeep"
LEGACY_APP_ROOTS=("${XDG_DATA_HOME:-${HOME}/.local/share}/agy-baton" "${XDG_DATA_HOME:-${HOME}/.local/share}/agy-switch")
APP_DIR="$APP_ROOT/app"
APP_BAK="$APP_ROOT/app.bak"
APP_STAGE="$APP_ROOT/app.installing.$$"
BIN_DIR="${HOME}/.local/bin"
BIN="${BIN_DIR}/agykeep"
BIN_BAK="${BIN}.bak"
COMPAT_BINS=("${BIN_DIR}/agy-baton" "${BIN_DIR}/agy-switch")
UNIT_DIR="${XDG_CONFIG_HOME:-${HOME}/.config}/systemd/user"
UNIT="${UNIT_DIR}/agykeep-ui.service"
UNIT_BAK="${UNIT}.bak"
LEGACY_UNITS=("${UNIT_DIR}/agy-baton-ui.service" "${UNIT_DIR}/agy-switch-ui.service")
LEGACY_SERVICES=("agy-baton-ui.service" "agy-switch-ui.service")
PLIST_DIR="${HOME}/Library/LaunchAgents"
PLIST="${PLIST_DIR}/com.agykeep.ui.plist"
PLIST_BAK="${PLIST}.bak"
LEGACY_PLISTS=("${PLIST_DIR}/com.agy-baton.ui.plist" "${PLIST_DIR}/com.agy-switch.ui.plist")
SERVICE="agykeep-ui.service"
PORT="${AGYKEEP_PORT:-${AGY_BATON_PORT:-${AGY_SWITCH_PORT:-3799}}}"
EXPECT_SHA=""
DO_SERVICE=0
NO_SERVICE="${AGYKEEP_NO_SERVICE:-${AGY_BATON_NO_SERVICE:-${AGY_SWITCH_NO_SERVICE:-0}}}"
DO_DESKTOP=0
DO_UNINSTALL=0
DO_PURGE=0
DO_UPGRADE=0
DO_ROLLBACK=0
ASSUME_YES=0
LAUNCHER_MARKER="# generated-by: agykeep install.sh"

log()  { printf '%s\n' "$*"; }
warn() { printf '警告: %s\n' "$*" >&2; }
die()  { printf '错误: %s\n' "$*" >&2; exit 1; }

usage() { sed -n '2,19p' "$0" | sed 's/^# \{0,1\}//'; }

while [ $# -gt 0 ]; do
  case "$1" in
    --systemd|--service) DO_SERVICE=1 ;;
    --no-service) NO_SERVICE=1 ;;
    --desktop) DO_DESKTOP=1 ;;
    --all) DO_SERVICE=1; DO_DESKTOP=1 ;;
    --uninstall) DO_UNINSTALL=1 ;;
    --upgrade) DO_UPGRADE=1; DO_SERVICE=1 ;;
    --rollback) DO_ROLLBACK=1; DO_SERVICE=1 ;;
    --purge) DO_PURGE=1 ;;
    --yes) ASSUME_YES=1 ;;
    --sha256) shift; EXPECT_SHA="${1:-}"; [ -n "$EXPECT_SHA" ] || die "--sha256 需要一个哈希值" ;;
    --port) shift; PORT="${1:-}"; [ -n "$PORT" ] || die "--port 需要一个端口号" ;;
    -h|--help) usage; exit 0 ;;
    *) die "未知参数: ${1}（用 --help 查看）" ;;
  esac
  shift
done

have_systemd() {
  [ "$OS_NAME" != "Darwin" ] && command -v systemctl >/dev/null 2>&1 && systemctl --user show-environment >/dev/null 2>&1
}

have_service_mgr() {
  [ "$NO_SERVICE" != "1" ] || return 1
  if [ "$OS_NAME" = "Darwin" ]; then
    command -v launchctl >/dev/null 2>&1
  else
    have_systemd
  fi
}

service_active() {
  if [ "$OS_NAME" = "Darwin" ]; then
    command -v launchctl >/dev/null 2>&1 || return 1
    for label in com.agykeep.ui com.agy-baton.ui com.agy-switch.ui; do
      plist="$PLIST_DIR/${label}.plist"
      if [ -f "$plist" ] && launchctl print "gui/$(id -u)/${label}" >/dev/null 2>&1; then
        return 0
      fi
    done
    return 1
  fi
  have_systemd || return 1
  for unit in "$SERVICE" "${LEGACY_SERVICES[@]}"; do
    if systemctl --user is-active --quiet "$unit"; then
      return 0
    fi
  done
  return 1
}

restart_service() {
  have_service_mgr || return 0
  if [ -x "$BIN" ]; then
    "$BIN" service restart --port "$PORT" >/dev/null 2>&1 && return 0
  else
    for compat in "${COMPAT_BINS[@]}"; do
      if [ -x "$compat" ]; then
        "$compat" service restart --port "$PORT" >/dev/null 2>&1 && return 0
      fi
    done
  fi
  if [ "$OS_NAME" = "Darwin" ]; then
    for plist in "$PLIST" "${LEGACY_PLISTS[@]}"; do
      [ -f "$plist" ] || continue
      launchctl unload "$plist" 2>/dev/null || true
      launchctl load -w "$plist" 2>/dev/null || true
      return 0
    done
  elif have_systemd; then
    systemctl --user daemon-reload
    for unit in "$SERVICE" "${LEGACY_SERVICES[@]}"; do
      systemctl --user restart "$unit" >/dev/null 2>&1 && return 0
    done
  fi
}

stop_current_service() {
  if [ "$OS_NAME" = "Darwin" ]; then
    if command -v launchctl >/dev/null 2>&1; then
      launchctl bootout "gui/$(id -u)/com.agykeep.ui" 2>/dev/null || true
    fi
  elif have_systemd; then
    systemctl --user disable --now "$SERVICE" 2>/dev/null || true
    systemctl --user daemon-reload 2>/dev/null || true
  fi
}

port_alive() {
  python3 - "$PORT" <<'PY'
import socket
import sys
import time

port = int(sys.argv[1])
for _ in range(20):
    sock = socket.socket()
    sock.settimeout(1)
    try:
        sock.connect(("127.0.0.1", port))
        sock.close()
        raise SystemExit(0)
    except OSError:
        sock.close()
        time.sleep(0.5)
raise SystemExit(1)
PY
}

health_check() {
  python3 - "$PORT" "${1:-}" <<'PY'
import json
import sys
import time
import urllib.request

port, expected = sys.argv[1], sys.argv[2]
url = f"http://127.0.0.1:{port}/healthz"
last = ""
for _ in range(20):
    try:
        with urllib.request.urlopen(url, timeout=2) as resp:
            data = json.loads(resp.read() or b"{}")
            got = str(data.get("version") or "")
            if resp.status == 200 and data.get("ok") and (not expected or got == expected):
                print("healthz ok: version=%s uptime=%ss" % (data.get("version"), data.get("uptime")))
                raise SystemExit(0)
            if resp.status == 200 and data.get("ok"):
                last = f"旧服务仍在响应: version={got or 'unknown'}，期望 {expected}"
    except SystemExit:
        raise
    except Exception as exc:
        last = str(exc)
    time.sleep(0.5)
print("healthz 失败: " + last, file=sys.stderr)
raise SystemExit(1)
PY
}

tree_digest() {
  python3 - "$PKG_SRC" <<'PY'
import hashlib
import pathlib
import sys

root = pathlib.Path(sys.argv[1])
digest = hashlib.sha256()
files = 0
for path in sorted(p for p in root.rglob("*") if p.is_file()
                   and "__pycache__" not in p.parts and not p.name.endswith(".pyc")):
    rel = path.relative_to(root).as_posix().encode()
    data = path.read_bytes()
    digest.update(len(rel).to_bytes(4, "big") + rel)
    digest.update(len(data).to_bytes(8, "big") + data)
    files += 1
print("%s  files=%d" % (digest.hexdigest(), files))
PY
}

verify_source() {
  [ -d "$PKG_SRC" ] || die "找不到包目录 ${PKG_SRC}（请在仓库根目录运行，或先 git pull）"
  [ -f "$PKG_SRC/__init__.py" ] || die "$PKG_SRC 不是 agykeep 包目录"
  [ -f "$PKG_SRC/web/index.html" ] || die "缺少 Web UI 资源: $PKG_SRC/web/index.html"
  [ -f "$SRC_DIR/bin/agykeep" ] || die "缺少启动器源码: bin/agykeep"
  command -v python3 >/dev/null || die "需要 python3（3.9+）"
  python3 -c 'import sys; assert sys.version_info >= (3, 9)' \
    || die "Python 版本过低，需要 3.9+"
  python3 -m compileall -q "$PKG_SRC" \
    || die "agykeep/ 包无法编译"
  if [ -n "$EXPECT_SHA" ]; then
    actual_line="$(tree_digest)"
    actual="${actual_line%% *}"
    [ "$actual" = "$EXPECT_SHA" ] || die "sha256 不匹配: 期望 ${EXPECT_SHA}，实际 ${actual_line}"
    log "✓ 发行树 sha256 校验通过: $actual_line"
  fi
}

is_legacy_install() {
  # 1.3.0 之前的安装是单个 Python 文件，没有 LAUNCHER_MARKER；agy-baton/agy-switch
  # 的启动器带旧 marker，也按旧版处理，升级时统一重写为 agykeep。
  for bin in "$BIN" "${COMPAT_BINS[@]}"; do
    [ -f "$bin" ] || continue
    if [ -L "$bin" ]; then
      continue
    fi
    if ! head -n 5 "$bin" 2>/dev/null | grep -qF "$LAUNCHER_MARKER"; then
      return 0
    fi
  done
  return 1
}

write_launcher() {
  mkdir -p "$BIN_DIR"
  if [ -L "$BIN" ]; then
    die "检测到 $BIN 是符号链接（可能由 uv tool / pipx 管理）；请先卸载对应工具，或改用其 upgrade 命令，避免覆盖上游安装"
  fi
  if [ -f "$BIN" ] && [ ! -L "$BIN" ]; then
    cp -p "$BIN" "$BIN_BAK"
    log "✓ 旧启动器已备份: $BIN_BAK"
  fi
  for compat in "${COMPAT_BINS[@]}"; do
    if [ -f "$compat" ] && [ ! -L "$compat" ]; then
      cp -p "$compat" "${compat}.bak"
      log "✓ 旧兼容启动器已备份: ${compat}.bak"
    fi
  done
  cat > "$BIN" <<EOF
#!/usr/bin/env python3
$LAUNCHER_MARKER
"""agykeep 启动器：把 $APP_DIR 加入 sys.path 后调用 CLI。"""
import sys

APP_DIR = r"$APP_DIR"
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from agykeep.cli_main import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
EOF
  chmod 0755 "$BIN"
  for compat in "${COMPAT_BINS[@]}"; do
    ln -sf "agykeep" "$compat"
  done
}

finalize_install() {
  local compat legacy_unit legacy_plist
  # 同品牌升级已有新版备份时，旧品牌的兼容启动器备份不再需要；
  # 保留下来会让之后的 --rollback 把别名误恢复成旧品牌，故清理。
  # 首次跨品牌升级没有新版备份，保留旧别名备份以支持回滚。
  if [ -f "$BIN_BAK" ] || [ -d "$APP_BAK" ]; then
    for compat in "${COMPAT_BINS[@]}"; do
      rm -f "${compat}.bak"
    done
    for legacy_unit in "${LEGACY_UNITS[@]}"; do
      rm -f "${legacy_unit}.bak"
    done
    for legacy_plist in "${LEGACY_PLISTS[@]}"; do
      rm -f "${legacy_plist}.bak"
    done
  fi
}

migrate_legacy_config() {
  local new_cfg="${HOME}/.config/agykeep"
  local legacy_cfg="" candidate best="" fallback="" stamp
  [ -f "$new_cfg/accounts.json" ] && return 0
  for candidate in "${HOME}/.config/agy-baton" "${HOME}/.config/agy-switch"; do
    if [ -f "$candidate/accounts.json" ]; then
      if [ -z "$best" ] || [ "$candidate/accounts.json" -nt "$best/accounts.json" ]; then
        best="$candidate"
      fi
    elif [ -d "$candidate" ] && [ -z "$fallback" ]; then
      fallback="$candidate"
    fi
  done
  legacy_cfg="${best:-$fallback}"
  [ -n "$legacy_cfg" ] || return 0
  mkdir -p "${HOME}/.config"
  if [ -e "$new_cfg" ]; then
    # 新目录存在但没有 accounts.json：视为上次中断/手工误建，先留档再原子替换。
    stamp="$(date +%Y%m%d-%H%M%S)"
    mv "$new_cfg" "${new_cfg}.pre-migrate-${stamp}" 2>/dev/null || return 0
    log "✓ 新目录不完整，已留档为 ${new_cfg}.pre-migrate-${stamp}"
  fi
  local tmp_cfg="${new_cfg}.migrating.$$"
  rm -rf "$tmp_cfg"
  if ! cp -pR "$legacy_cfg" "$tmp_cfg"; then
    rm -rf "$tmp_cfg"
    warn "旧账号库复制失败，保留原目录；请检查磁盘空间/权限后重试"
    return 0
  fi
  chmod 0700 "$tmp_cfg" 2>/dev/null || true
  if ! mv "$tmp_cfg" "$new_cfg"; then
    rm -rf "$tmp_cfg"
    warn "旧账号库原子落位失败，保留原目录；请检查权限后重试"
    return 0
  fi
  log "✓ 已迁移旧账号库 ${legacy_cfg} -> ${new_cfg}（原目录保留为备份）"
}

install_app() {
  mkdir -p "$APP_ROOT"
  rm -rf "$APP_STAGE"
  mkdir -p "$APP_STAGE"
  cp -pR "$PKG_SRC" "$APP_STAGE/agykeep"
  find "$APP_STAGE" -type d -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
  # 在隔离目录里做一次导入冒烟，避免把坏包换上线
  (cd "$APP_STAGE" && PYTHONDONTWRITEBYTECODE=1 python3 -c "import agykeep; assert agykeep.VERSION") \
    || { rm -rf "$APP_STAGE"; die "暂存目录导入失败，已取消安装"; }
  find "$APP_STAGE" -type d -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
  if [ -d "$APP_DIR" ]; then
    rm -rf "$APP_BAK"
    mv "$APP_DIR" "$APP_BAK"
    log "✓ 旧应用目录已备份: $APP_BAK"
  fi
  mv "$APP_STAGE" "$APP_DIR"
  log "✓ 已安装应用包: $APP_DIR"
  write_launcher
  version="$(PYTHONDONTWRITEBYTECODE=1 "$BIN" version 2>/dev/null || true)"
  log "✓ 已安装 ${BIN}（${version}）及兼容命令 ${COMPAT_BINS[*]}"
}

backup_legacy_service() {
  local unit plist
  for unit in "${LEGACY_UNITS[@]}"; do
    if [ -f "$unit" ]; then
      cp -p "$unit" "${unit}.bak" 2>/dev/null || true
    fi
  done
  for plist in "${LEGACY_PLISTS[@]}"; do
    if [ -f "$plist" ]; then
      cp -p "$plist" "${plist}.bak" 2>/dev/null || true
    fi
  done
}

data_backup() {
  local runner="" compat
  if [ -x "$BIN" ]; then
    runner="$BIN"
  else
    for compat in "${COMPAT_BINS[@]}"; do
      if [ -x "$compat" ]; then
        runner="$compat"
        break
      fi
    done
  fi
  if [ -n "$runner" ] && { [ -d "${HOME}/.config/agykeep" ] || [ -d "${HOME}/.config/agy-baton" ] || [ -d "${HOME}/.config/agy-switch" ]; }; then
    if "$runner" backup >/dev/null 2>&1; then
      log "✓ 升级前数据已自动备份到 backups/"
    else
      warn "旧版本不支持自动数据备份（或账号库为空），继续升级；本次已保留旧版本以便回滚"
    fi
  fi
}

restore_app_backup() {
  local cross_brand=0 compat legacy_unit legacy_plist
  if [ ! -d "$APP_BAK" ] && [ ! -f "$BIN_BAK" ]; then
    for compat in "${COMPAT_BINS[@]}"; do
      [ -f "${compat}.bak" ] && cross_brand=1
    done
    for legacy_unit in "${LEGACY_UNITS[@]}"; do
      [ -f "${legacy_unit}.bak" ] && cross_brand=1
    done
    for legacy_plist in "${LEGACY_PLISTS[@]}"; do
      [ -f "${legacy_plist}.bak" ] && cross_brand=1
    done
  fi
  if [ -d "$APP_BAK" ]; then
    rm -rf "$APP_DIR"
    mv "$APP_BAK" "$APP_DIR"
    log "✓ 已恢复上一个应用目录"
  elif [ "$cross_brand" = 1 ]; then
    # 跨品牌升级：旧应用目录仍在原位置，先停掉新服务再删除新应用/单元。
    stop_current_service
    rm -rf "$APP_ROOT"
    rm -f "$UNIT" "$UNIT_BAK" "$PLIST" "$PLIST_BAK"
    log "✓ 已移除 agykeep 新应用目录与服务（旧 agy-baton / agy-switch 安装仍在原位置）"
  elif [ -f "$BIN_BAK" ] && ! head -n 5 "$BIN_BAK" 2>/dev/null | grep -qF "$LAUNCHER_MARKER"; then
    # 从 1.2.x 单文件迁移回滚：旧单文件不需要应用目录，清掉避免留下孤儿
    rm -rf "$APP_DIR"
  fi
  if [ -f "$BIN_BAK" ]; then
    cp -p "$BIN_BAK" "$BIN"
    chmod 0755 "$BIN"
    log "✓ 已恢复上一个启动器"
  elif [ "$cross_brand" = 1 ]; then
    rm -f "$BIN"
    log "✓ 已移除 agykeep 启动器"
  fi
  for compat in "${COMPAT_BINS[@]}"; do
    rm -f "$compat"
  done
  if [ "$cross_brand" = 1 ]; then
    for compat in "${COMPAT_BINS[@]}"; do
      if [ -f "${compat}.bak" ]; then
        cp -p "${compat}.bak" "$compat"
        chmod 0755 "$compat"
        log "✓ 已恢复上一个兼容启动器: $compat"
      fi
    done
  else
    # 同品牌回滚只回退到上一版 agykeep；旧品牌别名备份不再适用，删掉并重建软链。
    for compat in "${COMPAT_BINS[@]}"; do
      rm -f "${compat}.bak"
    done
  fi
  if [ "$cross_brand" = 1 ]; then
    if [ -x "${COMPAT_BINS[0]}" ] && [ ! -e "${COMPAT_BINS[1]}" ]; then
      ln -sf "$(basename "${COMPAT_BINS[0]}")" "${COMPAT_BINS[1]}"
    elif [ -x "${COMPAT_BINS[1]}" ] && [ ! -e "${COMPAT_BINS[0]}" ]; then
      ln -sf "$(basename "${COMPAT_BINS[1]}")" "${COMPAT_BINS[0]}"
    fi
  elif [ -x "$BIN" ]; then
    for compat in "${COMPAT_BINS[@]}"; do
      [ -e "$compat" ] || ln -sf "$(basename "$BIN")" "$compat"
    done
  fi
  if [ "$cross_brand" = 1 ]; then
    for legacy_unit in "${LEGACY_UNITS[@]}"; do
      if [ -f "${legacy_unit}.bak" ]; then
        cp -p "${legacy_unit}.bak" "$legacy_unit"
        log "✓ 已恢复旧 systemd 配置: $legacy_unit"
      fi
    done
    for legacy_plist in "${LEGACY_PLISTS[@]}"; do
      if [ -f "${legacy_plist}.bak" ]; then
        cp -p "${legacy_plist}.bak" "$legacy_plist"
        log "✓ 已恢复旧 launchd 配置: $legacy_plist"
      fi
    done
    # 旧版本 service 可能只重启不 enable；跨品牌回滚后恢复开机自启。
    if have_systemd; then
      for legacy_service in "${LEGACY_SERVICES[@]}"; do
        if [ -f "${UNIT_DIR}/${legacy_service}" ]; then
          systemctl --user enable "$legacy_service" >/dev/null 2>&1 || true
        fi
      done
      systemctl --user daemon-reload >/dev/null 2>&1 || true
    fi
  fi
  if [ -f "$UNIT_BAK" ]; then
    cp -p "$UNIT_BAK" "$UNIT"
    log "✓ 已恢复上一个 systemd 配置"
  fi
  if [ -f "$PLIST_BAK" ]; then
    cp -p "$PLIST_BAK" "$PLIST"
    log "✓ 已恢复上一个 launchd 配置"
  fi
}

auto_rollback() {
  warn "新版本启动/健康检查失败，自动回滚到上一个版本"
  restore_app_backup || true
  restart_service || true
  sleep 1
  if [ -x "$BIN" ]; then
    "$BIN" version || true
  else
    for compat in "${COMPAT_BINS[@]}"; do
      [ -x "$compat" ] && "$compat" version || true
    done
  fi
  port_alive || warn "回滚后的旧版本端口未就绪，请人工检查"
  die "已回滚；请检查服务日志后重试"
}

# ---------------------------------------------------------------- 卸载
if [ "$DO_UNINSTALL" = 1 ]; then
  if [ "$NO_SERVICE" != "1" ]; then
    if [ -x "$BIN" ]; then
      "$BIN" service uninstall >/dev/null 2>&1 || true
    fi
    if have_systemd; then
      systemctl --user disable --now "$SERVICE" 2>/dev/null || true
      for legacy_service in "${LEGACY_SERVICES[@]}"; do
        systemctl --user disable --now "$legacy_service" 2>/dev/null || true
      done
      systemctl --user daemon-reload 2>/dev/null || true
    fi
    if [ "$OS_NAME" = "Darwin" ] && command -v launchctl >/dev/null 2>&1; then
      launchctl bootout "gui/$(id -u)/com.agykeep.ui" 2>/dev/null || true
      launchctl bootout "gui/$(id -u)/com.agy-baton.ui" 2>/dev/null || true
      launchctl bootout "gui/$(id -u)/com.agy-switch.ui" 2>/dev/null || true
      [ -f "$PLIST" ] && launchctl unload -w "$PLIST" 2>/dev/null || true
      for legacy_plist in "${LEGACY_PLISTS[@]}"; do
        [ -f "$legacy_plist" ] && launchctl unload -w "$legacy_plist" 2>/dev/null || true
      done
    fi
  fi
  rm -f "$UNIT" "$UNIT_BAK" "$PLIST" "$PLIST_BAK" \
        "$BIN" "$BIN_BAK"
  for legacy_unit in "${LEGACY_UNITS[@]}"; do
    rm -f "$legacy_unit" "${legacy_unit}.bak"
  done
  for legacy_plist in "${LEGACY_PLISTS[@]}"; do
    rm -f "$legacy_plist" "${legacy_plist}.bak"
  done
  for compat in "${COMPAT_BINS[@]}"; do
    rm -f "$compat" "${compat}.bak"
  done
  rm -f "${HOME}/.local/share/applications/agykeep.desktop" \
        "${HOME}/.local/share/applications/agy-baton.desktop" \
        "${HOME}/.local/share/applications/agy-switch.desktop"
  rm -rf "$APP_ROOT" "${LEGACY_APP_ROOTS[@]}" \
         "${HOME}/Applications/agykeep.app" "${HOME}/Applications/agy-baton.app" \
         "${HOME}/Applications/agy-switch.app"
  if [ "$DO_PURGE" = 1 ]; then
    [ "$ASSUME_YES" = 1 ] || die "删除账号库不可恢复；确认请加 --yes"
    rm -rf "${HOME}/.config/agykeep" "${HOME}/.cache/agykeep" \
           "${HOME}/.config/agy-baton" "${HOME}/.cache/agy-baton" \
           "${HOME}/.config/agy-switch" "${HOME}/.cache/agy-switch"
    log "✓ 已卸载并删除账号库/缓存"
  else
    log "✓ 已卸载（账号库 ~/.config/agykeep 保留；彻底删除用 --purge --yes）"
  fi
  exit 0
fi

# ---------------------------------------------------------------- 回滚
if [ "$DO_ROLLBACK" = 1 ]; then
  if [ -d "$APP_BAK" ] || [ -f "$BIN_BAK" ] || [ -f "${COMPAT_BINS[0]}.bak" ] || [ -f "${COMPAT_BINS[1]}.bak" ] \
      || [ -f "${LEGACY_UNITS[0]}.bak" ] || [ -f "${LEGACY_UNITS[1]}.bak" ] \
      || [ -f "${LEGACY_PLISTS[0]}.bak" ] || [ -f "${LEGACY_PLISTS[1]}.bak" ]; then
    # 先确认至少有一个可恢复的旧启动器，避免删掉新安装后才发现回不去。
    if [ ! -d "$APP_BAK" ] && [ ! -f "$BIN_BAK" ] && [ ! -x "${COMPAT_BINS[0]}.bak" ] && [ ! -x "${COMPAT_BINS[1]}.bak" ]; then
      die "回滚备份不含可执行的旧启动器（常见于 uv/pipx 软链安装）；请先备份/卸载新安装，再手动恢复旧版本"
    fi
    restore_app_backup
    if [ -x "$BIN" ]; then
      "$BIN" version || die "回滚后的启动器不可用，请人工检查"
    else
      recovered=""
      for compat in "${COMPAT_BINS[@]}"; do
        if [ -x "$compat" ]; then recovered="$compat"; break; fi
      done
      [ -n "$recovered" ] || die "回滚后的启动器不可用，请人工检查"
      "$recovered" version || die "回滚后的启动器不可用，请人工检查"
    fi
    if have_service_mgr; then
      restart_service
      sleep 1
      expected="$(PYTHONDONTWRITEBYTECODE=1 "$BIN" version 2>/dev/null | awk '{print $NF}' || true)"
      if [ -z "$expected" ]; then
        for compat in "${COMPAT_BINS[@]}"; do
          [ -x "$compat" ] || continue
          expected="$(PYTHONDONTWRITEBYTECODE=1 "$compat" version 2>/dev/null | awk '{print $NF}' || true)"
          [ -n "$expected" ] && break
        done
      fi
      if [ -n "$expected" ] && health_check "$expected"; then
        log "✓ 回滚完成并通过旧版本健康检查: version=$expected"
      else
        port_alive || die "回滚后端口无响应，请人工检查"
        warn "回滚后端口存活，但旧版本 /healthz 未返回预期版本（旧版可能没有 /healthz）；请人工确认正在运行的是旧版本"
        log "✓ 回滚完成（已用端口存活确认）"
      fi
    fi
    exit 0
  fi
  die "没有可回滚的备份（${APP_BAK} / ${BIN_BAK} 不存在）"
fi

# ---------------------------------------------------------------- 升级 / 安装
verify_source

preflight_launchers() {
  local bin target
  for bin in "$BIN" "${COMPAT_BINS[@]}"; do
    [ -L "$bin" ] || continue
    target="$(readlink -f "$bin" 2>/dev/null || python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "$bin" 2>/dev/null || true)"
    case "$target" in
      */.local/share/uv/tools/*|*/.local/share/pipx/venvs/*|*/pipx/venvs/*|"${UV_TOOL_DIR:-/nonexistent}"/*|"${PIPX_HOME:-/nonexistent}"/*)
        die "检测到 $bin 指向 uv tool / pipx 安装（${target}）；请先卸载对应工具或使用其 upgrade，避免覆盖上游安装"
        ;;
    esac
  done
}

preflight_launchers

LEGACY=0
if [ "$DO_UPGRADE" = 1 ]; then
  [ -f "$BIN" ] || [ -e "${COMPAT_BINS[0]}" ] || [ -e "${COMPAT_BINS[1]}" ] || die "尚未安装过，--upgrade 不适用；直接 ./install.sh --service 安装"
  is_legacy_install && LEGACY=1
  [ "$LEGACY" = 1 ] && log "检测到旧版安装，将迁移到多文件包结构（保留账户数据与回滚备份）"
  data_backup
fi

migrate_legacy_config
install_app

if [ "$DO_SERVICE" = 1 ]; then
  backup_legacy_service
  if [ "$NO_SERVICE" = "1" ]; then
    log "  （已跳过后台服务安装）"
  elif ! have_service_mgr; then
    warn "当前环境没有可用的 systemd --user 或 launchd 会话，跳过服务安装（可手动运行 agykeep serve）"
  else
    if [ "$DO_UPGRADE" = 1 ] || service_active; then
      "$BIN" service install --port "$PORT" || true
      health_check "$(PYTHONDONTWRITEBYTECODE=1 "$BIN" version 2>/dev/null | awk '{print $NF}')" || auto_rollback
      log "✓ 服务已重启并通过健康检查: http://127.0.0.1:$PORT/"
    else
      "$BIN" service install --port "$PORT" || true
      health_check "$(PYTHONDONTWRITEBYTECODE=1 "$BIN" version 2>/dev/null | awk '{print $NF}')" || die "服务已启动但健康检查失败，请检查日志或运行 agykeep service status"
      log "✓ UI 服务已启动: http://127.0.0.1:$PORT/（开机自启）"
    fi
  fi
fi

if [ "$DO_SERVICE" != 1 ] && service_active; then
  warn "检测到后台服务仍在运行；本次是 CLI-only 安装，不会切换它。要完成服务切换请运行 ./install.sh --service"
fi

if [ "$DO_DESKTOP" = 1 ]; then
  "$BIN" app --install --port "$PORT" && log "✓ 桌面/应用启动器已安装"
fi

finalize_install

LOG_HINT="journalctl --user -u $SERVICE -f"
if [ "$OS_NAME" = "Darwin" ]; then
  LOG_HINT="tail -f ~/.config/agykeep/logs/ui.log"
fi

cat <<EOF

下一步：
  agykeep doctor     # 环境自检（保留兼容别名 agy-baton / agy-switch）
  agykeep import     # 收录 agy 当前登录的账号
  agykeep list       # 查看账号与额度
  agykeep use <账号> # 一键切换
  agykeep backup     # 备份账号库（生产运维建议定期执行）
  agykeep restore <备份.tar.gz> --force  # 恢复

生产运维：
  安装位置  $APP_DIR
  健康检查  curl -fsS http://127.0.0.1:$PORT/healthz
  服务状态  agykeep service status
  服务日志  $LOG_HINT
  升级      ./install.sh --upgrade
  回滚      ./install.sh --rollback
EOF
