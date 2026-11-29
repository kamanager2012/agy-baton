#!/usr/bin/env bash
# agy-switch 安装/升级/回滚脚本（生产运维入口）
#
# 用法：
#   ./install.sh                     # 只装命令行工具
#   ./install.sh --systemd           # 额外安装并启动 Web UI 服务（127.0.0.1:3799，开机自启）
#   ./install.sh --all               # 命令 + 服务 + 桌面启动器
#   ./install.sh --upgrade           # 升级：备份旧二进制 → 装新二进制 → 重启服务 → 健康检查；失败自动回滚
#   ./install.sh --rollback          # 回滚到上一个二进制并重启服务
#   ./install.sh --uninstall         # 卸载（保留账号库 ~/.config/agy-switch）
#   ./install.sh --uninstall --purge --yes   # 连数据一起删（不可恢复）
#
# 可选：
#   --sha256 <hex>    校验 agy_switch.py 的 sha256 后再安装
#   --port <n>        服务端口（默认 3799）
#
# 环境变量：AGY_SWITCH_PORT / AGY_SWITCH_HOME
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC="$SRC_DIR/agy_switch.py"
BIN_DIR="${HOME}/.local/bin"
BIN="${BIN_DIR}/agy-switch"
BIN_BAK="${BIN}.bak"
UNIT_DIR="${HOME}/.config/systemd/user"
UNIT="${UNIT_DIR}/agy-switch-ui.service"
UNIT_BAK="${UNIT}.bak"
SERVICE="agy-switch-ui.service"
PORT="${AGY_SWITCH_PORT:-3799}"
EXPECT_SHA=""
DO_SYSTEMD=0
DO_DESKTOP=0
DO_UNINSTALL=0
DO_PURGE=0
DO_UPGRADE=0
DO_ROLLBACK=0
ASSUME_YES=0

log()  { printf '%s\n' "$*"; }
warn() { printf '警告: %s\n' "$*" >&2; }
die()  { printf '错误: %s\n' "$*" >&2; exit 1; }

usage() { sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; }

while [ $# -gt 0 ]; do
  case "$1" in
    --systemd) DO_SYSTEMD=1 ;;
    --desktop) DO_DESKTOP=1 ;;
    --all) DO_SYSTEMD=1; DO_DESKTOP=1 ;;
    --uninstall) DO_UNINSTALL=1 ;;
    --upgrade) DO_UPGRADE=1; DO_SYSTEMD=1 ;;
    --rollback) DO_ROLLBACK=1; DO_SYSTEMD=1 ;;
    --purge) DO_PURGE=1 ;;
    --yes) ASSUME_YES=1 ;;
    --sha256) shift; EXPECT_SHA="${1:-}"; [ -n "$EXPECT_SHA" ] || die "--sha256 需要一个哈希值" ;;
    --port) shift; PORT="${1:-}"; [ -n "$PORT" ] || die "--port 需要一个端口号" ;;
    -h|--help) usage; exit 0 ;;
    *) die "未知参数: $1（用 --help 查看）" ;;
  esac
  shift
done

have_systemd() {
  command -v systemctl >/dev/null 2>&1 && systemctl --user show-environment >/dev/null 2>&1
}

service_active() {
  have_systemd && systemctl --user is-active --quiet "$SERVICE"
}

restart_service() {
  have_systemd || return 0
  systemctl --user daemon-reload
  systemctl --user restart "$SERVICE"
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
  python3 - "$PORT" <<'PY'
import json
import sys
import time
import urllib.request

port = sys.argv[1]
url = f"http://127.0.0.1:{port}/healthz"
last = ""
for _ in range(20):
    try:
        with urllib.request.urlopen(url, timeout=2) as resp:
            data = json.loads(resp.read() or b"{}")
            if resp.status == 200 and data.get("ok"):
                print("healthz ok: version=%s uptime=%ss" % (data.get("version"), data.get("uptime")))
                raise SystemExit(0)
    except SystemExit:
        raise
    except Exception as exc:
        last = str(exc)
    time.sleep(0.5)
print("healthz 失败: " + last, file=sys.stderr)
raise SystemExit(1)
PY
}

verify_source() {
  [ -f "$SRC" ] || die "找不到 $SRC"
  command -v python3 >/dev/null || die "需要 python3（3.9+）"
  python3 -c 'import sys; assert sys.version_info >= (3, 9)' \
    || die "Python 版本过低，需要 3.9+"
  python3 -c 'import sys; compile(open(sys.argv[1], encoding="utf-8").read(), sys.argv[1], "exec")' "$SRC" \
    || die "agy_switch.py 无法编译"
  if [ -n "$EXPECT_SHA" ]; then
    command -v sha256sum >/dev/null || die "环境里没有 sha256sum，无法校验 --sha256"
    actual="$(sha256sum "$SRC" | awk '{print $1}')"
    [ "$actual" = "$EXPECT_SHA" ] || die "sha256 不匹配: 期望 $EXPECT_SHA，实际 $actual"
    log "✓ sha256 校验通过: $actual"
  fi
}

install_binary() {
  mkdir -p "$BIN_DIR"
  if [ -f "$BIN" ]; then
    cp -p "$BIN" "$BIN_BAK"
    log "✓ 旧二进制已备份: $BIN_BAK"
  fi
  install -m 0755 "$SRC" "$BIN"
  log "✓ 已安装 $BIN（$("$BIN" version)）"
}

write_unit() {
  mkdir -p "$UNIT_DIR"
  if [ -f "$UNIT" ] && ! cmp -s "$UNIT" "$UNIT_BAK" 2>/dev/null; then
    cp -p "$UNIT" "$UNIT_BAK"
  fi
  cat > "$UNIT" <<EOF
[Unit]
Description=agy-switch Web UI (Antigravity account switcher)
After=network.target

[Service]
Type=simple
ExecStart=$BIN serve --port $PORT --host 127.0.0.1
Restart=always
RestartSec=3
TimeoutStopSec=15
KillMode=mixed
Environment=PYTHONUNBUFFERED=1
Environment=PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin
NoNewPrivileges=yes
# 不能用 PrivateTmp：切号后的「重启会话」要读 /proc/<pid>/cwd、连 tmux/herdr 在 /tmp 的 socket，
# 私有 /tmp 会让这些在服务进程里全部不可见（v1.1.1 起移除）。
MemoryMax=2G
OOMPolicy=stop

[Install]
WantedBy=default.target
EOF
  log "✓ 已写入 systemd 用户服务: $UNIT"
}

data_backup() {
  if [ -f "$BIN" ] && [ -d "${HOME}/.config/agy-switch" ]; then
    if "$BIN" backup >/dev/null 2>&1; then
      log "✓ 升级前数据已自动备份到 ~/.config/agy-switch/backups/"
    else
      warn "旧版本不支持自动数据备份（或账号库为空），继续升级；本次已保留旧二进制以便回滚"
    fi
  fi
}

auto_rollback() {
  warn "新版本启动/健康检查失败，自动回滚到上一个二进制"
  if [ -f "$BIN_BAK" ]; then
    install -m 0755 "$BIN_BAK" "$BIN"
    restart_service || true
    sleep 1
    "$BIN" version || true
    port_alive || warn "回滚后的旧版本端口未就绪，请人工检查"
  fi
  if [ -f "$UNIT_BAK" ]; then
    cp -p "$UNIT_BAK" "$UNIT"
    restart_service || true
  fi
  die "已回滚；请检查 journalctl --user -u $SERVICE 后重试"
}

# ---------------------------------------------------------------- 卸载
if [ "$DO_UNINSTALL" = 1 ]; then
  if have_systemd; then
    systemctl --user disable --now "$SERVICE" 2>/dev/null || true
  fi
  rm -f "$UNIT" "$BIN" "$BIN_BAK"
  have_systemd && systemctl --user daemon-reload 2>/dev/null || true
  if [ "$DO_PURGE" = 1 ]; then
    [ "$ASSUME_YES" = 1 ] || die "删除账号库不可恢复；确认请加 --yes"
    rm -rf "${HOME}/.config/agy-switch" "${HOME}/.cache/agy-switch"
    log "✓ 已卸载并删除账号库/缓存"
  else
    log "✓ 已卸载（账号库 ~/.config/agy-switch 保留；彻底删除用 --purge --yes）"
  fi
  exit 0
fi

# ---------------------------------------------------------------- 回滚
if [ "$DO_ROLLBACK" = 1 ]; then
  [ -f "$BIN_BAK" ] || die "没有可回滚的备份: $BIN_BAK"
  install -m 0755 "$BIN_BAK" "$BIN"
  log "✓ 已恢复上一个二进制: $("$BIN" version)"
  if [ -f "$UNIT_BAK" ]; then
    cp -p "$UNIT_BAK" "$UNIT"
    log "✓ 已恢复上一个 systemd 配置"
  fi
  if have_systemd; then
    restart_service
    sleep 1
    port_alive || die "回滚后端口无响应，请人工检查"
    log "✓ 回滚完成（旧版本不一定有 /healthz，已用端口存活确认）"
  fi
  exit 0
fi

# ---------------------------------------------------------------- 升级 / 安装
verify_source

if [ "$DO_UPGRADE" = 1 ]; then
  [ -f "$BIN" ] || die "尚未安装过，--upgrade 不适用；直接 ./install.sh --systemd 安装"
  data_backup
fi

install_binary

if [ "$DO_SYSTEMD" = 1 ]; then
  if ! have_systemd; then
    warn "当前环境没有可用的 systemd 用户会话，跳过服务安装（WSL 可参考 README 手动启动 serve）"
  else
    if [ "$DO_UPGRADE" = 1 ]; then
      # 升级：写新 unit，重启进程，确保运行的是新代码
      write_unit
      restart_service
      health_check || auto_rollback
      log "✓ 服务已重启并通过健康检查: http://127.0.0.1:$PORT/"
    else
      write_unit
      systemctl --user daemon-reload
      systemctl --user enable --now "$SERVICE"
      health_check || die "服务已启动但健康检查失败，请查看 journalctl --user -u $SERVICE"
      log "✓ UI 服务已启动: http://127.0.0.1:$PORT/（systemd 用户服务，开机自启）"
    fi
  fi
fi

if [ "$DO_DESKTOP" = 1 ]; then
  "$BIN" app --install && log "✓ 桌面/开始菜单启动器已安装"
fi

cat <<EOF

下一步：
  agy-switch doctor     # 环境自检
  agy-switch import     # 收录 agy 当前登录的账号
  agy-switch list       # 查看账号与额度
  agy-switch use <账号> # 一键切换
  agy-switch backup     # 备份账号库（生产运维建议定期执行）
  agy-switch restore <备份.tar.gz> --force  # 恢复

生产运维：
  健康检查  curl -fsS http://127.0.0.1:$PORT/healthz
  服务日志  journalctl --user -u $SERVICE -f
  升级      ./install.sh --upgrade
  回滚      ./install.sh --rollback
EOF
