
> **归档说明**：本文件是 `v1.5.1` 及更早的发布文案，其中「自动切号 / 账号轮换」能力已在 `v1.5.2` 合规改造中移除；
> 登录与额度改为委托官方 `agy acp --login` / `agy -p /usage`。当前产品边界以仓库根目录 README 与 CHANGELOG 为准。

[中文](https://github.com/kamanager2012/agykeep/blob/master/docs/launch/announcement.md) | [English](https://github.com/kamanager2012/agykeep/blob/master/docs/launch/announcement.en.md)

# agykeep v1.5.1 — 不反代的安全 agy 账号管家

> **不反代、不改请求的安全 agy 账号管家**（原 `agy-baton` / `agy-switch`）：只换本机登录态（与手动换号等价），
> 切号 + 续接对话一个动作，套餐额度和 token 用量只读可见。

基于 **v1.5.1**（[Release](https://github.com/kamanager2012/agykeep/releases/tag/v1.5.1)）：为避免与社区反向代理项目同名混淆，项目正式更名为 **`agykeep`（「账号管家」）** 并迁至 `kamanager2012/agykeep`，重申**绝对零反代、零拦截、零账号共享**底线；同时保留 `agy-baton` / `agy-switch` 命令兼容别名、`X-Agy-Baton-Token` / `X-Agy-Switch-Token` 请求头兼容、旧 `~/.config/agy-baton` / `~/.config/agy-switch` 无感自动迁移与旧 `agy-baton-ui` / `agy-switch-ui` 与 `com.agy-baton.ui` / `com.agy-switch.ui` 后台服务自动替换。承接 v1.4.0 的 **macOS + 原生 Linux 桌面支持**（钥匙串 stdin 同步、`/proc` 缺失全链路退避、Terminal / iTerm2 与 Notification Center、`~/Applications/agykeep.app`）、**零门槛安装与跨平台服务 CLI**（`uv tool` / `pipx` + `agykeep service`）、**`--mini` 速切小窗**（`380×540`）与**超过 12 个自动分页排序**，通过 372 项回归测试；GitHub Actions CI 全绿（`ubuntu-22.04` 3.9 / 3.12 与 `macos-latest` 3.12）。

## 为什么值得用

- **风险低**：不反代、不转发、不截获 agy 的模型请求。唯一改变的是本机
  `~/.gemini/antigravity-cli/antigravity-oauth-token`，下一个 agy 进程按正常启动流程读取它 ——
  和你手动退出、在浏览器里重新登录**完全等价**。没有账号共享，也没有中转站。
- **安全**：凭据只在本机与 Google OAuth 端点之间流动（域名白名单 + 拒绝 3xx 重定向）；无遥测、无云端；
  本地 Web UI 仅监听 `127.0.0.1` + 每进程会话令牌 + `Host` / `Origin` 校验；凭据与缓存文件 `0600`；
  默认导出仅含元数据（需显式请求才导出凭据）；`install.sh --upgrade` 失败自动回滚。
- **省事**：`agykeep use 2` 切号后直接 `exec agy --continue`，续接同一段对话；
  已经开着的窗口不用杀，需要立即生效时支持 `--restart` 抢占，也支持 Web UI 里针对 `herdr` / `tmux` / 裸终端一键重启。
- **看得见**：5 小时 + 周双池配额、模型族加权与明细、逐请求账本、token 与 24 小时分布/趋势图表、
  公开 API 单价成本估算，全部在本机只读展示，不上传、不回写服务端。

## 功能一览

| 能力 | 说明 |
| --- | --- |
| 切号 + 续接 | `use` 切号后直接 `exec agy --continue`；`--conversation <ID>` 指定对话；`--restart` 抢占旧窗口并续接 |
| 账号库 | 收录当前登录 / 浏览器 OAuth 添加 / 导入旧账号 / 分组标签 / 元数据与凭据导出恢复 |
| 额度与资格 | Gemini / Claude 双模型族 5H + 周额度 4 进度条、重置倒计时、账号资格预检 |
| 账本与监控 | 逐请求日志、token 用量（24 小时柱状图 + 趋势图 + 缓存命中率）、成本估算（≈）、`statusline` |
| 自动化 | 429 / 额度见底模型族感知自动切号（双族均衡兜底 + 族级优先级、冷却、连切上限、周额度保留）、MCP、并行实例 |
| 客户端与工程 | 本地 Web UI / 桌面独立窗口与 `--mini` 速切小窗（中英双语 + 深浅色）、账号排序与 >12 自动分页，纯标准库零依赖、372 项测试 |

## 界面预览

| 仪表盘 | 账号（4 池视图） |
| --- | --- |
| ![仪表盘](https://raw.githubusercontent.com/kamanager2012/agykeep/master/docs/screenshots/zh/dashboard.png) | ![账号页](https://raw.githubusercontent.com/kamanager2012/agykeep/master/docs/screenshots/zh/accounts.png) |

| 请求日志 | 用量统计 |
| --- | --- |
| ![请求日志](https://raw.githubusercontent.com/kamanager2012/agykeep/master/docs/screenshots/zh/requests.png) | ![用量统计](https://raw.githubusercontent.com/kamanager2012/agykeep/master/docs/screenshots/zh/usage.png) |

| 设置与运维 | 速切小窗（`380×540`） |
| --- | --- |
| ![设置页](https://raw.githubusercontent.com/kamanager2012/agykeep/master/docs/screenshots/zh/settings.png) | <img src="https://raw.githubusercontent.com/kamanager2012/agykeep/master/docs/screenshots/zh/mini.png" alt="速切小窗" width="260"> |

## 安装（Linux / macOS / WSL，Python 3.9+）

```bash
# 方式一：uv / pipx（零第三方依赖）
uv tool install git+https://github.com/kamanager2012/agykeep
agykeep service install   # 自动按平台配 systemd --user 或 launchd

# 方式二：源码克隆 + 一键安装
git clone https://github.com/kamanager2012/agykeep.git && cd agykeep
./install.sh --all        # 命令行 + 后台 Web UI 服务 + 桌面启动器
agykeep doctor          # 环境自检
agykeep import          # 收录 agy 当前登录的账号
agykeep use 2           # 切到第 2 个号，并续接最近的对话
```

也支持只装命令行（`./install.sh` / `./install.sh --no-service`）、只配服务（`./install.sh --service`，兼容 `--systemd`）；
升级用 `agykeep service restart` 或 `./install.sh --upgrade`（旧版 `agy-baton` / `agy-switch` 的 uv/pipx 工具需先 `uv tool install agykeep` 或 `pipx install agykeep`；升级时会自动迁移 `~/.config/agy-baton` 或 `~/.config/agy-switch`，并保留 `agy-baton` / `agy-switch` 兼容命令）、回滚 `./install.sh --rollback`。完整说明见
[README](https://github.com/kamanager2012/agykeep/blob/master/README.md)。

## 边界与诚实说明

- 多账号本身仍受 Google 服务条款与账号风控约束。本工具消除的是「代理 / 拦截 / 共享」引入的
  **额外风险**，把风险降到和手动换号同一量级，但不承诺账号一定不被风控。
- 请求日志里的 token / 时间来自 agy 本地会话日志，成本按公开 API 单价估算；账号列按本工具的
  切号历史估算（会话日志不记录账号，外部切换无法归属）。它们是观察值，不是代理实测，UI 里带 ≈ 标记。
- 与 Google 无关联；非商业项目，CC BY-NC-SA 4.0；不做账号共享 / 中转站。

**文档**：[中文 README](https://github.com/kamanager2012/agykeep/blob/master/README.md) ·
[English README](https://github.com/kamanager2012/agykeep/blob/master/README.en.md) ·
[更新日志](https://github.com/kamanager2012/agykeep/blob/master/CHANGELOG.md)
