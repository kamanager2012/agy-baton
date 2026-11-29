# 社区发布文案 / Social posts (drafts)

配套发布页：<https://github.com/kamanager2012/agy-switch/releases/tag/v1.2.0>
截图直接用仓库里的 `docs/screenshots/{zh,en}/*.png`；发布前确认没有真实邮箱 / token。

**统一口径 / Messaging rules**

- 定位一句话：不反代的安全 agy 换号器，只换本机登录态（与手动换号等价），切号顺便续接对话，额度和用量只读可见。
- 可以写：低风险、安全、不反代、不共享、无遥测、只读展示、开源免费。
- 不要写：官方产品 / 保证不封号 / 代理 / 中转 / 真实实测数据 / 与 Google 有关联。
- 边界必须带一句：多账号本身仍受 Google 条款与风控约束，风险与手动换号同一量级。

---

## V2EX（中文）

**标题**：分享一个 agy 多账号换号工具：不反代、切号顺便续接对话（开源）

**正文**：

最近在同时用好几个 Antigravity 账号（一个 Pro、一个 Ultra、还有团队的），agy 一次只能登录一个，
换号要退出、浏览器重新登录、还丢掉当前会话，一天下来很烦。

写了个小工具 agy-switch：它不碰模型请求，只替换本机 agy 的凭据文件，相当于把「退出 → 重新登录」
这个动作自动化，然后把切号和续接对话合成一个命令：

```bash
agy-switch use 2      # 切到第 2 个号，并在当前终端 agy --continue
```

为什么说它风险低：不反代、不转发、不截获请求，没有账号共享和中转；凭据只在本机与 Google OAuth
之间流动，无遥测，本地 Web UI 只监听 127.0.0.1。当然多账号本身还是受 Google 条款和风控约束，
这点得说清楚，它只是把风险降到和手动换号同一量级。

除了切号，它还能只读地看：5 小时 / 周额度、模型级额度、逐请求日志、token 用量和成本估算
（成本是公开价目表估算，不是代理实测，界面里标 ≈）；另外有自动切号、单行状态、MCP、
并行实例（同时跑两个账号互不影响）和中英双语 Web UI。

Linux / WSL，Python 3.9+，单个标准库文件，没有任何第三方运行时依赖：

```bash
git clone https://github.com/kamanager2012/agy-switch.git && cd agy-switch
./install.sh --all
agy-switch doctor && agy-switch import
```

GitHub：https://github.com/kamanager2012/agy-switch
（CC BY-NC-SA 4.0，非商业项目，和 Google 无关）

用了一段时间，欢迎拍砖，尤其是 WSL 下多窗口和 systemd 服务的边角情况。

---

## 即刻 / 小红书（中文短帖）

**agy 多账号党的换号器：不反代，切号还能接着聊**

一个号额度用完就换另一个，但 agy 只能登录一个号，每次换号都要退出重登、对话还断了。

agy-switch 的做法很「保守」：不反代、不转发、不改请求，只替你把本机凭据换掉——等于官方的
「退出→重新登录」自动化，风险跟手动换号一个量级；然后把切号和续接对话合成一条命令。

还能只读看：5 小时 / 周额度、模型额度、逐请求日志、token 用量和成本估算（≈ 估算值）。
自动切号、状态栏、MCP、并行实例、本地 Web UI 和桌面窗口都有。

Linux / WSL，单文件 Python，无第三方依赖，开源免费：
github.com/kamanager2012/agy-switch

（多账号仍受 Google 条款与风控约束，本工具不承诺不被风控。）

配图建议：账号页 + 请求日志页两张截图。

---

## X / Twitter（English thread）

**Tweet 1**

agy only supports one Google account at a time. Switching means logging out, re-authing, losing the
running session — many times a day if you juggle quotas.

I built agy-switch: a no-proxy account switcher for Antigravity CLI.

github.com/kamanager2012/agy-switch

**Tweet 2**

How it works: agy reads `antigravity-oauth-token` on every start. agy-switch just atomically swaps
that file — no reverse proxy, no request interception, no account sharing.

Effectively: "log out → log in again", automated. Same risk profile as switching by hand.

**Tweet 3**

Then it makes switching + resuming one action:

`agy-switch use 2` → switches the account, `exec`s `agy --continue` in the same terminal.

Plus read-only quota (5h/weekly, per-model), per-request logs, token/cost ledger, auto-switch,
statusline, MCP, parallel profiles, desktop window.

**Tweet 4**

Linux/WSL, Python 3.9+, single stdlib file, no runtime deps, no telemetry, loopback-only UI.

Open source, non-commercial (CC BY-NC-SA 4.0), not affiliated with Google.

Release: github.com/kamanager2012/agy-switch/releases/tag/v1.2.0

Multi-account use is still subject to Google's terms/risk checks — no guarantee.

---

## Show HN

**Title**: Show HN: agy-switch – a no-proxy account switcher for Antigravity CLI

**Text**:

Antigravity CLI (`agy`) stores exactly one Google login at a time in
`~/.gemini/antigravity-cli/antigravity-oauth-token`. If you use multiple accounts (different quotas,
work/personal), switching means logging out, re-authenticating in a browser, and losing the running
session.

agy-switch automates exactly that step and nothing more: it atomically replaces the local credential
file so the next `agy` process reads the new account through its normal startup path. There is no
reverse proxy, no request interception, no protocol rewriting, and no account sharing/relay. In
effect you get the manual "log out → log in again" flow, scripted, with the switch and `agy
--continue` combined into one command.

Because it never touches model traffic, it also can't break when endpoints change, and it doesn't
introduce proxy fingerprints/shared-account risk. Multi-account usage is still subject to Google's
terms and risk checks — this keeps the risk at the same level as switching by hand, not zero.

Beyond switching, it reads (never writes) local agy data: 5-hour/weekly and per-model quota,
per-request logs, token usage and cost estimates (marked ≈), plus auto-switch on 429/quota
exhaustion, a statusline, MCP tools, and isolated parallel profiles.

Single Python stdlib file, Linux/WSL, no runtime dependencies, no telemetry, loopback-only Web UI.
License CC BY-NC-SA 4.0 (non-commercial).

Repo: https://github.com/kamanager2012/agy-switch

Happy to answer questions about the credential-swap/RBAC bits or the log/session parsing.

---

## Reddit（按 subreddit 调整标题）

**Title**: I built a no-proxy account switcher for Antigravity CLI (switch + resume conversation, read-only quota/usage)

**Body**: 同 Show HN 前两段 + 一段功能列表 + 一句安装命令 + 一句免责声明。发布时按板块规则删减
（很多板不允许纯自推；优先回帖时附带，而不是单独发帖）。
