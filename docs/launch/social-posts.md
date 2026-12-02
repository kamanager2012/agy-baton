# 社区与 X 发布文案（中文）

> **归档说明**：本文件是 `v1.5.1` 及更早的发布文案，其中「自动切号 / 账号轮换」能力已在 `v1.5.2` 合规改造中移除；
> 登录与额度改为委托官方 `agy acp --login` / `agy -p /usage`。当前产品边界以仓库根目录 README 与 CHANGELOG 为准。


配套发布页：<https://github.com/kamanager2012/agykeep/releases/latest>（当前 **v1.5.1**）
配图目录：`docs/launch/social-preview.png` 及 `docs/screenshots/zh/*.png`（均使用合成数据，发布前无需再脱敏）。

**统一口径**

- 定位一句话：`agykeep`（「账号管家」，原 `agy-baton` / `agy-switch`）是不反代的安全 agy 账号管家，只换本机登录态（与手动换号等价），切号顺便续接对话，额度和用量只读可见。
- 可以写：低风险、安全、不反代、不共享、无遥测、只读展示、开源免费、纯 Python 标准库多文件包（零第三方依赖）、兼容 `agy-baton` / `agy-switch` 命令与配置自动迁移。
- 不要写：官方产品 / 保证不封号 / 代理 / 中转 / 真实实测数据 / 与 Google 有关联 / 单个标准库文件。
- 边界必须带一句：多账号本身仍受 Google 条款与风控约束，风险与手动换号同一量级。

---

## X / Twitter（中文）

> 发帖技巧：X 会降低首条含外链推文的曝光。建议**主帖附 4 张截图**（不放链接），紧接着在**二楼自评回复**放 GitHub 仓库与安装命令。

### 版式一：单条精炼主帖 + 二楼放链接（推荐主力发帖）

**主帖正文**：

```text
Antigravity CLI（agy）一次只能登一个 Google 账号，几个号切换写代码每天要退出重登、对话还经常断掉。

做了个开源工具 agykeep（账号管家，原 agy-switch），坚持一个原则：绝对不碰反代和中转。

它只做一件事的自动化：
• 原子替换本机 agy 凭据文件（和手动退出重登完全等价）
• 切号 + exec agy --continue 合成一条命令，对话无缝续接
• Gemini / Claude 双池 5H+周额度、逐请求账本、24h 用量全在本地只读解析

纯 Python 标准库多文件包，零第三方依赖、无遥测、Web UI 仅监听 127.0.0.1。
已支持 macOS / Linux / WSL + `uv tool install` + `--mini` 速切小窗，372 项测试全绿，现已更名并发布 v1.5.1（旧配置自动无缝迁移）。

仓库地址和一键安装命令放二楼 👇
（多账号仍受 Google 条款约束，仅去除反代/共享引入的额外风险）
```

**二楼自评回复（放链接 + 快速安装）**：

```text
开源地址（CC BY-NC-SA 4.0，macOS / Linux / WSL）：
https://github.com/kamanager2012/agykeep

Release v1.5.1：
https://github.com/kamanager2012/agykeep/releases/latest

零依赖安装或源码跑起来：
uv tool install git+https://github.com/kamanager2012/agykeep && agykeep service install
# 或源码 ./install.sh --all
agykeep doctor && agykeep import
agykeep use 2
```

**配图选择**：
- 4 图完整展示：`docs/screenshots/zh/dashboard.png`、`docs/screenshots/zh/accounts.png`、`docs/screenshots/zh/mini.png`、`docs/screenshots/zh/requests.png`（或搭 `usage.png` / `settings.png`）
- 或者单卡海报：`docs/launch/social-preview.png`

---

### 版式二：4 条叙事 Thread（适合深度技术号召力）

**1/4（痛点 + 亮产品）**：

```text
在 macOS / Linux / WSL 上同时用多个 Antigravity CLI（agy）账号的人应该都烦透了：
一次只能登一个号，切换要退出浏览器重登，跑了一半的对话也跟着断。

我开源了一个纯本地工具 agykeep（原名 agy-baton / agy-switch，v1.5.1）：不反代、不中转，一条命令切号并原对话续接 👇
```
（配图：`docs/launch/social-preview.png` 或 `docs/screenshots/zh/dashboard.png`）

**2/4（第一性原理：为什么坚决不做反代）**：

```text
为什么坚持不写反代 / 中转？

反代要拦截请求、改协议甚至共享号池，指纹和风控风险直接拉满。
agy 每次启动只读本机 `~/.gemini/antigravity-cli/antigravity-oauth-token`。

agykeep 只用 flock + os.replace 原子替换这份文件并读回核对，等价于官方「退出→重登」，凭据只走 Google 官方 HTTPS。
```

**3/4（每天真正在用的体验细节）**：

```text
切完号还能怎么无缝接上？
• CLI：`agykeep use 2` 切号后直接 `exec agy --continue`
• 自动切号：按 Gemini / Claude 模型族感知 429 与 5H/周额度，双族通用时选均衡账号
• 会话重启：支持 herdr / tmux 原窗口无缝接续重启，macOS 原生支持 Terminal / iTerm2 与钥匙串
• 轻量小窗 + 账本：`--mini` 速切小窗 + >12 自动分页排序 + 只读 5H/周池进度、逐请求 tokens 与 ≈ 估算成本
```
（配图：`docs/screenshots/zh/accounts.png` + `docs/screenshots/zh/mini.png` + `docs/screenshots/zh/usage.png`）

**4/4（工程质量 + 边界 + 地址）**：

```text
工程洁癖向设计：
• 纯 Python 3.9+ 标准库多文件包，0 第三方运行时依赖
• 本地 Web UI 只绑 127.0.0.1 + 每进程令牌 + 0600 凭据保护
• 升级支持原子备份与失败自动回滚（~/.config/agy-switch 自动迁移并保留 agy-switch 别名），支持 agykeep service 管理 systemd / launchd
• 372 项测试 + ruff 通过，GitHub Actions Ubuntu & macOS CI 全绿

CC BY-NC-SA 4.0（与 Google 无关，多账号风险与手动换号同级）
GitHub：https://github.com/kamanager2012/agykeep
```

---

### 评论区高频问题统一回复（备用）

- **Q：会封号吗？**
  > 本工具不做代理、不截获请求、不改 agy 二进制、不共享账号，只是自动化本机「退出→重新登录」，消除了反代/中转带来的额外风险；但多账号本身仍受 Google 服务条款与风控约束，不承诺绝对不封号。
- **Q：和反代/多合一聚合工具比优势在哪？**
  > 模型请求全程直连 Google，不会因为服务端改接口挂掉，也不用把 OAuth token 交给中转脚本或第三方。代价是只负责「选号 + 切号 + 只读观测」，不做 API 转发。
- **Q：支持 macOS / 原生 Windows 吗？**
  > 已支持 macOS（钥匙串 `security -i`、Notification Center、Terminal/iTerm2、`launchd`、`~/Applications/agykeep.app` 及 CI 实测）、Linux（`secret-tool` / `systemd` / `.desktop`）与 Windows（通过 WSL 与桌面快捷方式）。

---

## V2EX（中文）

**标题**：分享一个 agy 多账号接力工具 agykeep：不反代、切号顺便续接对话（开源 v1.5.1，支持 macOS / Linux / WSL）

**正文**：

最近在同时用好几个 Antigravity 账号（Pro、Ultra 混着用），agy 一次只能登录一个，
换号要退出、浏览器重新登录、还丢掉当前会话，一天下来很烦。

写了个开源工具 agykeep（原名 agy-baton / agy-switch，v1.5.1 为避免与反代项目撞名正式更名）：它不碰模型请求，只替换本机 agy 的凭据文件，相当于把「退出 → 重新登录」
这个动作自动化，然后把切号和续接对话合成一个命令：

```bash
agykeep use 2      # 切到第 2 个号，并在当前终端 exec agy --continue
```

为什么说它风险低：不反代、不转发、不截获请求，没有账号共享和中转；凭据只在本机与 Google OAuth
官方域名之间流动，无遥测，本地 Web UI 只监听 127.0.0.1 并带每进程会话令牌。当然多账号本身还是受
Google 条款和风控约束，这点得说清楚，它只是把风险降到和手动换号同一量级。

除了切号，它还能只读地看：Gemini / Claude 双池 5 小时与周额度、模型级额度、逐请求日志、
24 小时 token 分布与趋势、公开单价成本估算（界面带 ≈ 标记）；另外支持模型族感知自动切号、
`herdr`/`tmux` 原窗口重启、单行状态 `statusline`、MCP、并行实例、独立桌面窗口与 `--mini` 速切小窗，以及大号池排序/自动分页。

macOS / Linux / WSL，Python 3.9+，纯标准库多文件包，没有任何第三方运行时依赖（372 项测试 + GitHub Actions Ubuntu & macOS CI 全绿，支持 `--upgrade` 自动回滚与旧版 `agy-switch` 无感迁移）：

```bash
uv tool install git+https://github.com/kamanager2012/agykeep
# 或源码 git clone && ./install.sh --all
agykeep doctor && agykeep import
```

GitHub：https://github.com/kamanager2012/agykeep
（CC BY-NC-SA 4.0，非商业项目，与 Google 无关）

用了一段时间，目前 v1.5.1，欢迎拍砖，尤其是 macOS / Linux / WSL 多窗口、`herdr` 与后台服务的边角情况。

---

## 即刻 / 小红书（中文短帖）

**agy 多账号党的安全账号管家：不反代，切号还能接着聊**

一个号额度用完就换另一个，但 agy 只能登录一个号，每次换号都要退出重登、对话还断了。

agykeep（原名 agy-baton / agy-switch）的做法很「保守」：不反代、不转发、不改请求，只替你把本机凭据换掉——等于官方的
「退出→重新登录」自动化，风险跟手动换号一个量级；然后把切号和续接对话合成一条命令。

还能只读看：Gemini / Claude 双池 5 小时与周额度、逐请求账本、24h 用量分布和成本估算（≈ 估算值）。
自动切号、状态栏、MCP、并行实例、`--mini` 速切小窗、本地 Web UI 和桌面窗口都有。

macOS / Linux / WSL，纯标准库 Python 包（零第三方依赖），开源免费（v1.5.1）：
github.com/kamanager2012/agykeep

（多账号仍受 Google 条款与风控约束，本工具不承诺不被风控。）

配图建议：`docs/screenshots/zh/dashboard.png`、`docs/screenshots/zh/accounts.png`、`docs/screenshots/zh/mini.png`、`docs/screenshots/zh/requests.png`（另有 `usage.png`、`settings.png`）。
