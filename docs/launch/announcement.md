[中文](https://github.com/kamanager2012/agy-switch/blob/master/docs/launch/announcement.md) | [English](https://github.com/kamanager2012/agy-switch/blob/master/docs/launch/announcement.en.md)

# agy-switch v1.2.0 — 不反代的安全 agy 换号器，公开正式发布

> **不反代、不改请求的安全 agy 换号器**：只换本机登录态（与手动换号等价），
> 切号 + 续接对话一个动作，套餐额度和 token 用量只读可见。

这是 v1.1.x 之后的**公开正式发布**。运行代码与 v1.1.3 一致，主要变化是把项目按
「低风险 / 安全 / 不反代」重新定位，并把 README 中英双语重排：新增「为什么风险低」、
能力概览表、界面预览、安装方式表和常见问题。

## 为什么值得用

- **风险低**：不反代、不转发、不截获 agy 的模型请求。唯一改变的是本机
  `~/.gemini/antigravity-cli/antigravity-oauth-token`，下一个 agy 进程按正常启动流程读取它 ——
  和你手动退出、在浏览器里重新登录**完全等价**。没有账号共享，也没有中转站。
- **安全**：凭据只在本机与 Google OAuth 端点之间流动；无遥测、无云端；本地 Web UI 仅监听回环地址 +
  每进程会话令牌；凭据文件 `0600`；升级失败自动回滚。
- **省事**：`agy-switch use 2` 切号后直接 `exec agy --continue`，续接同一段对话；
  已经开着的窗口不用杀，需要立即生效时用 `--restart` 抢占。
- **看得见**：5 小时 / 周额度、模型级额度、逐请求日志、token 用量与成本估算，
  全部在本机只读展示，不上传、不回写服务端。

## 功能一览

| 能力 | 说明 |
| --- | --- |
| 切号 + 续接 | `use` 切号后直接 `exec agy --continue`；`--conversation <ID>` 指定对话；`--restart` 抢占旧窗口 |
| 账号库 | 收录当前登录 / 浏览器 OAuth 添加 / 从 cc-switch、Antigravity-Manager 导入 / 分组标签 / 导出恢复 |
| 额度与资格 | 5 小时 + 周额度池、模型级额度、重置倒计时、账号资格预检 |
| 账本与监控 | 逐请求日志、token 用量、成本估算、用量统计、单行状态 `statusline` |
| 自动化 | 429 / 额度见底自动切号（冷却、连切上限、空闲保护、周额度保留）、MCP、并行实例 |
| 客户端 | 本地 Web UI、桌面客户端窗口（Windows 桌面 / 开始菜单快捷方式）、中英双语 |

## 界面预览

| 账号 | 请求日志 |
| --- | --- |
| ![账号页](https://raw.githubusercontent.com/kamanager2012/agy-switch/master/docs/screenshots/zh/accounts.png) | ![请求日志](https://raw.githubusercontent.com/kamanager2012/agy-switch/master/docs/screenshots/zh/requests.png) |

| 用量统计 | 设置 |
| --- | --- |
| ![用量统计](https://raw.githubusercontent.com/kamanager2012/agy-switch/master/docs/screenshots/zh/usage.png) | ![设置](https://raw.githubusercontent.com/kamanager2012/agy-switch/master/docs/screenshots/zh/settings.png) |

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
