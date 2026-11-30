[中文](https://github.com/kamanager2012/agy-switch/blob/master/docs/launch/announcement.md) | [English](https://github.com/kamanager2012/agy-switch/blob/master/docs/launch/announcement.en.md)

# agy-switch v1.3.9 — 不反代的安全 agy 换号器

> **不反代、不改请求的安全 agy 换号器**：只换本机登录态（与手动换号等价），
> 切号 + 续接对话一个动作，套餐额度和 token 用量只读可见。

基于 **v1.3.9**（[Release](https://github.com/kamanager2012/agy-switch/releases/tag/v1.3.9)）：自 v1.2.0 公开定位重构以来，项目已完成多文件标准库包架构拆解（`agy_switch/` + 零第三方运行时依赖）、原子升级/回滚、模型族感知的 Gemini/Claude 双池自动切号与均衡兜底、`herdr`/`tmux`/裸终端会话接续重启、24 小时柱状与趋势用量分析，以及 355 个全量回归测试。

## 为什么值得用

- **风险低**：不反代、不转发、不截获 agy 的模型请求。唯一改变的是本机
  `~/.gemini/antigravity-cli/antigravity-oauth-token`，下一个 agy 进程按正常启动流程读取它 ——
  和你手动退出、在浏览器里重新登录**完全等价**。没有账号共享，也没有中转站。
- **安全**：凭据只在本机与 Google OAuth 端点之间流动（域名白名单 + 拒绝 3xx 重定向）；无遥测、无云端；
  本地 Web UI 仅监听 `127.0.0.1` + 每进程会话令牌 + `Host` / `Origin` 校验；凭据与缓存文件 `0600`；
  默认导出仅含元数据（需显式请求才导出凭据）；`install.sh --upgrade` 失败自动回滚。
- **省事**：`agy-switch use 2` 切号后直接 `exec agy --continue`，续接同一段对话；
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
| 客户端与工程 | 本地 Web UI / 桌面窗口（中英双语 + 深浅色），纯 Python 标准库多文件包、零第三方依赖、355 项测试 |

## 界面预览

| 仪表盘 | 账号（4 池视图） |
| --- | --- |
| ![仪表盘](https://raw.githubusercontent.com/kamanager2012/agy-switch/master/docs/screenshots/zh/dashboard.png) | ![账号页](https://raw.githubusercontent.com/kamanager2012/agy-switch/master/docs/screenshots/zh/accounts.png) |

| 请求日志 | 用量统计 |
| --- | --- |
| ![请求日志](https://raw.githubusercontent.com/kamanager2012/agy-switch/master/docs/screenshots/zh/requests.png) | ![用量统计](https://raw.githubusercontent.com/kamanager2012/agy-switch/master/docs/screenshots/zh/usage.png) |

## 安装（Linux / WSL，Python 3.9+）

```bash
git clone https://github.com/kamanager2012/agy-switch.git && cd agy-switch
./install.sh --all        # 命令行 + 本地 Web UI 服务 + 桌面启动器
agy-switch doctor         # 环境自检
agy-switch import         # 收录 agy 当前登录的账号
agy-switch use 2          # 切到第 2 个号，并续接最近的对话
```

也支持只装命令行（`./install.sh`）、只装服务（`./install.sh --systemd`）；
升级 `./install.sh --upgrade`、回滚 `./install.sh --rollback`。完整说明见
[README](https://github.com/kamanager2012/agy-switch/blob/master/README.md)。

## 边界与诚实说明

- 多账号本身仍受 Google 服务条款与账号风控约束。本工具消除的是「代理 / 拦截 / 共享」引入的
  **额外风险**，把风险降到和手动换号同一量级，但不承诺账号一定不被风控。
- 请求日志里的 token / 时间来自 agy 本地会话日志，成本按公开 API 单价估算；账号列按本工具的
  切号历史估算（会话日志不记录账号，外部切换无法归属）。它们是观察值，不是代理实测，UI 里带 ≈ 标记。
- 与 Google 无关联；非商业项目，CC BY-NC-SA 4.0；不做账号共享 / 中转站。

**文档**：[中文 README](https://github.com/kamanager2012/agy-switch/blob/master/README.md) ·
[English README](https://github.com/kamanager2012/agy-switch/blob/master/README.en.md) ·
[更新日志](https://github.com/kamanager2012/agy-switch/blob/master/CHANGELOG.md)
