# 旧版 README 归档 / Legacy README (2026-11)


> **合规说明（v1.5.2）**：本文档是历史设计/审计记录，可能描述已被移除的自建 OAuth、Google 内部额度接口或自动切号；当前产品只通过官方 `agy acp --login` / `agy -p /usage`，不反代、不自动化账号轮换。以根目录 README / CHANGELOG 为准。
> 这是 1.0 之前 README 的历史版本，保留逆向记录与早期 UI/版本叙事，仅供追溯。
> It is the pre-1.0 README kept for historical context: reverse-engineering notes and early UI work.

# agy-switch — Antigravity CLI 订阅账号一键切换

给 `agy`（Google Antigravity CLI）用的多账号切换器。**不是反代**，不改 agy，不碰模型请求：
只管理 `agy` 自己那份官方登录凭据，像 cc-switch 切 Claude / Codex 账号那样一键换号。

```bash
agy-switch import          # 1. 把 agy 当前登录收录进账号库
agy-switch add             # 2. 浏览器里登录第二个 Google 账号（不打断 agy 当前登录）
agy-switch list            # 3. 看所有账号 + 各自剩余额度
agy-switch use 2           # 4. 一键切换（或 agy-switch use 不带参数进入交互选择）
agy-switch serve --open    # 图形界面：http://127.0.0.1:3799
agy-switch mcp             # MCP 服务：让 Claude Code / Codex 这类编排器自己查号、挑号、切号
```

> 已在真机验证：切号后新开的 agy 进程日志为
> `server_oauth.go:226] OAuth: authenticated successfully as <目标邮箱>`。

---

## 一、逆向结论：agy 到底把登录放在哪

### 1. 凭据是本地明文文件（WSL / Linux）

```
~/.gemini/antigravity-cli/antigravity-oauth-token      # ← 切号就写这一个文件
~/.gemini/jetski-standalone-oauth-token                # IDE / 桌面端那一份（另一套身份）
```

`agy` 运行日志自己写得很清楚（`~/.gemini/antigravity-cli/log/cli-*.log`）：

```
composite_token_storage.go:176] Using file-based token storage because WSL environment detected
keyring.go:64] keyringAuth: loaded token, expiry=2026-11-22 13:33:19 +0800 CST expired=false
auth.go:157]   ChainedAuth: authenticated via keyring (effective: keyring)
server_oauth.go:221] applyAuthResult: email=<账号邮箱>, authMethod=consumer, quotaProject=
```

即：逻辑上有个 "keyring" 认证 provider，但**实际存储层在 WSL 下退化为文件**
（`composite_token_storage`），文件名就是 `antigravity-oauth-token`。
原生桌面 Linux 若 libsecret 可用，才会走系统钥匙串——本机 `secret-tool` 不存在，纯文件。

### 2. 凭据 JSON 结构

```json
{
  "token": {
    "access_token": "ya29.a…",
    "token_type": "Bearer",
    "refresh_token": "1//0e…",
    "expiry": "2026-11-23T17:02:43.346836805+08:00",
    "expires_in": 3599
  },
  "auth_method": "consumer",
  "id_token_email": "you@example.com"
}
```

* `expiry` 是 Go `time.RFC3339Nano` 本地时间；写错格式 agy 会当没登录。
* CLI 这份**没有** `id_token` 全串，只有 `id_token_email`（1.5.x 起），所以外部工具
  不能靠 `id_token` 拿 `sub`，只能按邮箱对齐，或另外调 userinfo。
* IDE 那份还多一个 `writer_id`，CLI 不需要。

### 3. OAuth 客户端（从 agy 二进制里提取，与 cc-switch 源码一致）

```
client_id     = 1071006060591-****.apps.googleusercontent.com
client_secret = GOCSPX-***（已脱敏；源码中为运行时解码）
scopes        = openid cloud-platform userinfo.email userinfo.profile cclog experimentsandconfigs aicode
token         = https://oauth2.googleapis.com/token
```

实测：**refresh_token 只认这一个 client**，换 client 一律 `invalid_client`。
所以「加账号」必须用 agy 自己的 client 走浏览器 PKCE 登录（本工具已内置）：
于是每个账号都能**离线续期**，不必为了续期切回 agy。

### 4. 额度接口（这是「智能选号」的基础）

```
POST https://daily-cloudcode-pa.googleapis.com/v1internal:retrieveUserQuotaSummary   {}
POST https://daily-cloudcode-pa.googleapis.com/v1internal:loadCodeAssist             {"metadata":{"ideType":"ANTIGRAVITY"}}
Authorization: Bearer <access_token>
User-Agent: <任意>/<版本> (antigravity/cli/<agy 版本>)      ← 关键坑
```

* **UA 必须带 `antigravity/cli/<ver>`**，否则服务端直接 403「You do not have a valid
  license of this product」。一开始用裸 `antigravity/1.5.14` 就是被这条挡住，误以为没订阅。
* 返回按组给桶：`gemini-5h`、`gemini-weekly`、`3p-5h`、`3p-weekly`（Claude/GPT）、
  `gemini-argon-wtu-weekly`，字段 `remainingFraction` / `resetTime`。
* `loadCodeAssist` 给套餐：`currentTier.id` + `paidTier.name`（例：`free-tier` +
  `Google AI Pro`）。**免费号也能查到额度**，付费号显示 Pro。
* `daily-cloudcode-pa` 才是 agy 真实在用的 host；`cloudcode-pa` 的 Gemini 桶数值对不上。

### 5. 切换何时生效

agy 启动时读一次凭据；**已经在跑的会话不会变**，新开会话/新 `-p` 进程即生效。
`agy remote-control` 守护进程若在跑，需要重启它才能换身份（本机当前 inactive）。

---

## 二、为什么现成方案在这台机器上不灵

| 方案 | 做法 | 问题 |
| --- | --- | --- |
| **cc-switch（本机 fork）** `services/agy_account/` | 浏览器 OAuth + 存 `agy_accounts.json`，切换时写**系统钥匙串**（service `gemini` / account `antigravity`） | `keychain::supported()` 只 `cfg!(target_os="macos")`，且只认钥匙串。本机 WSL 下 agy 用**文件凭据**，所以 Linux 上这个功能等于禁用 |
| **Antigravity-Manager** | 账号池 + 把某账号凭据同步写进 `~/.gemini/antigravity-cli/antigravity-oauth-token`（`src-tauri/src/modules/integration.rs`）+ 反代 | 它要跑一个反代/桌面端常驻；你只要「切 CLI 的登录」 |
| **agy 自己做** | 无多账号概念，只有一份全局登录 | 换号要退出重登，且 `/logout` 会丢 refresh_token |

本工具取的正是 Antigravity-Manager 里「同步文件凭据」那一段事实，但**不做代理、不常驻**：
切号 = 原子写一个 JSON 文件。

---

## 三、用法

### 安装

**前置条件**：Linux 或 WSL；Python 3.9+；已安装并登录过 Antigravity CLI（`agy`）。
本项目是单文件 Python，**无第三方依赖**。

```bash
git clone https://github.com/kamanager2012/agy-switch.git
cd agy-switch

./install.sh              # 只装命令行工具到 ~/.local/bin/agy-switch
./install.sh --systemd    # 额外装 Web UI 服务（127.0.0.1:3799，开机自启）
./install.sh --desktop    # 额外装桌面/开始菜单启动器（WSL 下装到 Windows 桌面）
./install.sh --all        # 全部安装
./install.sh --upgrade    # 升级：备份旧二进制 → 重启服务 → 健康检查；失败自动回滚
./install.sh --rollback   # 回滚到上一个二进制并重启
./install.sh --uninstall  # 卸载（保留账号库 ~/.config/agy-switch）
./install.sh --uninstall --purge --yes   # 连账号库/缓存一起删（不可恢复）
```

生产运维命令：

```bash
curl -fsS http://127.0.0.1:3799/healthz     # 健康检查（无鉴权，仅回环）
journalctl --user -u agy-switch-ui.service -f   # 服务日志（含审计日志）
agy-switch backup                            # 备份账号库/登录流程/额度历史（0600 tar.gz）
agy-switch restore ~/.config/agy-switch/backups/agy-switch-*.tar.gz --force
```

也可以手动安装（等价于 `install.sh` 的第一段）：

```bash
install -m 755 agy_switch.py ~/.local/bin/agy-switch
```

装完自检：

```bash
agy-switch doctor     # 检查 agy 版本、凭据路径、目录权限
agy-switch import     # 把 agy 当前登录收录进账号库
agy-switch list       # 查看账号与额度
```

> 账号库在 `~/.config/agy-switch/accounts.json`（0600），不在仓库里；
> 卸载不会删除它。

### 常用命令

| 命令 | 作用 |
| --- | --- |
| `agy-switch status` | 当前 agy 登录、账号数、有无 agy 在跑 |
| `agy-switch list [--json] [--no-quota]` | 账号表 + 每桶剩余额度 + 重置时间 |
| `agy-switch use [序号/邮箱/前缀]` | 一键切换；不写参数进交互菜单 |
| `agy-switch use 2 --verify` | 切换后跑 `agy models` 验证登录真的生效 |
| `agy-switch use x --force` | 强制切到被 Google 判定不可用的号（默认拒绝） |
| `agy-switch add [--use-after]` | 浏览器 PKCE 登录新账号（不打断当前 agy 登录） |
| `agy-switch import` | 收录 agy 当前登录 |
| `agy-switch import --ide` | 把 Antigravity IDE 那份登录也收进来（同一 OAuth client，可直接给 CLI 用） |
| `agy-switch import-ccswitch` | 把 `~/.cc-switch/agy_accounts.json` 里的账号整批导入（过期自动续期、同号自动合并） |
| `agy-switch dedupe` | 合并账号库里重复的同一 Google 账号 |
| `agy-switch refresh [账号]` | 离线续期（不写 live 文件，不影响正在用的号） |
| `agy-switch quota [账号]` | 单独查额度/套餐 |
| `agy-switch remove <账号> -y` | 从账号库删除（不动 agy 当前登录） |
| `agy-switch serve --open` | 一键切换 Web UI |
| `agy-switch run <账号> -- <agy 参数>` | 用私有 `--gemini_dir` 并行跑另一个账号（历史/配置隔离，MCP/Skills 共享） |
| `agy-switch doctor` | 环境自检 |

### 切换算法的安全保证

1. **先收后切**：读 live 文件 → 按 sub/邮箱并回账号库（agy 自己续期出的新 token 不会丢）。
2. 目标 token 快过期（<180s）先离线续期；`invalid_grant` 标记「需重新登录」而不是乱写。
3. 写之前自动备份到 `~/.config/agy-switch/backups/`（保留最近 20 份）。
4. 同目录临时文件 + `fsync` + `os.replace` 原子替换，权限固定 `0600`。
5. 文件锁（`flock`）串行化并发切换。
6. 校验后端到端：`--verify` 直接让 agy 自己认证一遍。

### Web UI（一键）

`agy-switch serve --open` → <http://127.0.0.1:3799>，仅监听回环地址：

* 顶部：agy 当前登录、token 剩余时间、是否有 agy 进程在跑；
* 卡片：邮箱、套餐（Google AI Pro / free-tier）、各额度桶进度条 + 重置时间；
* 点「切换」或直接点卡片 = 一键切换；「＋ 添加账号」= 浏览器 OAuth；
* 每 30s 自动刷新，额度缓存 120s。

![UI](../screenshots/zh/dashboard.png)

---

## 三·五、MCP：让编排器自己挑号（不做反代）

`agy-switch mcp` 起一个 **stdio JSON-RPC** 服务，把账号调度暴露成 MCP 工具。
Claude Code / Codex / DSH 这类编排器可以在跑 `agy` 之前先问一句「现在该用哪个号」。

```bash
agy-switch mcp --print-config    # 打印客户端配置片段
```

```json
{
  "mcpServers": {
    "agy-switch": { "command": "/home/you/.local/bin/agy-switch", "args": ["mcp"] }
  }
}
```

| 工具 | 作用 |
|---|---|
| `agy_status` | 当前登录、账号数、agy 是否在跑、推荐账号 |
| `agy_accounts` | 全部账号 + Gemini/Claude 余量 + 优先级 + 标记 |
| `agy_recommend` | 按「5H 与周额度取小 + 优先级」推荐 |
| `agy_quota` | 单账号窗口额度 + 模型级额度 |
| `agy_switch` | 切号；**默认只返回预览，`confirm: true` 才执行**；`restart` 默认 false（不打断正在跑的 agy） |
| `agy_usage` | 本机 token / 成本统计 |

**它只调度，不转发。** 工具不接收 prompt、不返回模型输出、不代理任何请求——
红线见第六节。

额度缓存现在会落盘到 `~/.config/agy-switch/quota_cache.json`（0600），
所以 MCP 进程和 CLI 不用重新联网也能看到 Web UI 拉过的额度。

## 三·六、额度耗尽自动切号（watch）

```bash
agy-switch watch --refresh        # 前台常驻；建议放进 tmux 或 systemd --user
agy-switch watch --once --dry-run # 先看一轮：只打印打算切到谁，不动凭据
```

盯 `~/.gemini/antigravity-cli/log/cli-*.log` 的新增行，命中
`RESOURCE_EXHAUSTED (code 429)` 时：

1. 选一个**不是当前账号**、余量最高的号（`--refresh` 会先强制刷新额度再选）；
2. 切换凭据并核对；
3. 只重启 tmux / herdr 里的会话（原窗口 `agy -c` 续接），**不杀裸终端里正在跑的 agy**；
4. 写 `auto_switch` journal + 系统通知。

安全闸：默认冷却 600s、最多连续切 3 次（都可用参数改），`--dry-run` 可先验证策略。
日志只在**启动之后的新增行**里找信号，不会拿历史 429 立刻切号。

不想开终端也行：Web UI → 设置 → 账号设置 → **「额度耗尽自动切号」**，由 `serve` 的后台线程执行
（同一套安全闸；关掉立即停手，不会留残余动作）。

## 三·七、单行状态（statusLine）

一行看完：当前账号、最紧的那格额度、今日 token 与花费、自动切号开关。

```bash
$ agy-switch statusline
● acct-a · 5h 93% · 今日 11.5M tok · $31.40 · 切号关

$ agy-switch statusline --json
{"active": true, "email": "acct-a@example.com", "bucket": {"label": "5h", "remaining": 93}, ...}
```

接到 agy 的 `settings.json`（字段名以你用的 agy 版本为准）：

```json
{
  "statusLine": {
    "type": "command",
    "command": "agy-switch statusline",
    "padding": 0
  }
}
```

- 首次调用会解析会话库（约 0.6 秒），之后走 `~/.cache/agy-switch/usage-cache.json`，实测 **0.13 秒**
- `serve` 启动时会自动预热缓存
- 只读：不碰凭据、不发网络请求

## 四、文件布局

```
~/.config/agy-switch/
├── accounts.json            # 账号库（0600，含 refresh_token，不入 git、不上传）
├── lock
├── backups/                 # 每次切换前的 live 凭据备份
└── profiles/<账号>/         # agy-switch run 的隔离 --gemini_dir
~/.cache/agy-switch/agy-version
~/.gemini/antigravity-cli/antigravity-oauth-token   # agy 唯一的真实凭据（被本工具原子写）
```

`accounts.json` 结构：

```json
{ "version": 1, "active": "<id>",
  "accounts": { "<id>": { "id", "email", "name", "sub", "credential": {…原样…},
                          "authenticated_at", "last_switched_at", "requires_reauth" } } }
```

---

## 五、限制与排错

* **切号只影响新会话**；正在跑的 agy 不会热更新（这是 agy 自身设计）。
* 目前只切 CLI 那一份；IDE 那一份（`jetski-standalone-oauth-token`）留给 IDE 自己。
* 若平台用系统钥匙串（真桌面 Linux + libsecret），本工具仍是文件模式；此时需要额外
  写一条 libsecret 记录，尚未实现（本机 WSL 不涉及）。
* `agy` 升级后请跑 `agy-switch doctor` 与 `agy-switch list` 复核：
  client / 凭据格式 / 额度接口都可能变（1.5.14→1.5.15 已验证兼容）。
* 账号「需重新登录」：`agy-switch add` 用**同一个 Google 账号**重新授权即可覆盖。
* 调试：`AGY_SWITCH_DEBUG=1 agy-switch ...`；自检 `agy-switch doctor`。
* 环境变量覆盖（测试用）：`AGY_SWITCH_HOME`、`AGY_SWITCH_LIVE`、`AGY_GEMINI_DIR`。

## 六、安全

**红线：永不反代任何账号。** 不中转、不代发模型请求、不对外提供任何"用我的号跑模型"的接口。
本项目只做两件事：读写本机那份官方登录凭据，以及启动 `agy` 本身。反代会同时带来封号与
凭据外泄风险，任何功能请求只要涉及反代，一律拒绝，不议价。

* access/refresh token 只在**本机**与 `oauth2.googleapis.com` / `cloudcode-pa.googleapis.com`
  之间流动，不经过任何第三方；没有遥测、没有代理端口、不改 agy 二进制。
* 账号库与 live 文件权限 `0600`，配置/备份/profile 目录 `0700`；Web UI 是**可选的**
  本地常驻服务，只监听 `127.0.0.1`，拒绝非回环地址。
* 本地 API 防护（0.11.0 起）：每个进程随机生成会话令牌（页面内自动携带）+ `Host`
  白名单（只接受 `127.0.0.1/localhost/[::1]`，防 DNS rebinding）+ `Origin`/`Sec-Fetch-Site`
  校验 + POST 强制 `application/json`。未授权请求返回 401/403，浏览器恶意网页无法
  借你的本机服务切号或读取 token。
* 敏感操作（切换/删除/导入/重启/改设置/查看完整 token）写入结构化审计日志（journal），
  不记录 token 本身；错误响应不再回显堆栈。

## 七、生产运行（0.11.0 起）

| 场景 | 操作 | 说明 |
| --- | --- | --- |
| 健康检查 | `curl -fsS http://127.0.0.1:3799/healthz` | 200 + `{ok,version,uptime}`；`/api/health` 需页面令牌，含账号数/agy 进程/磁盘 |
| 看日志 | `journalctl --user -u agy-switch-ui.service -f` | 服务日志 + `agy-switch audit {...}` 审计行 + 失败/写请求行 |
| 备份 | `agy-switch backup` | 输出 `~/.config/agy-switch/backups/agy-switch-<时间>.tar.gz`（0600） |
| 恢复 | `agy-switch restore <tar.gz> --force` | 白名单校验；覆盖前自动再备份一份当前数据 |
| 升级 | `./install.sh --upgrade` | 先备份旧二进制和数据 → 重启 → 健康检查；失败自动回滚 |
| 回滚 | `./install.sh --rollback` | 恢复 `~/.local/bin/agy-switch.bak` 并重启 |
| 账号库损坏 | 自动 | 启动时用 `accounts.json.bak` 自动恢复，损坏文件留档 `accounts.json.corrupt-*` |
| 卸载 | `./install.sh --uninstall` | 保留数据；`--purge --yes` 连数据删除 |

systemd 用户服务已加固：`TimeoutStopSec=15`、`KillMode=mixed`、`NoNewPrivileges=yes`、
`PrivateTmp=yes`、`MemoryMax=2G`、显式 `PATH`（保证服务内能找到 `~/.local/bin` 的 agy/herdr）。

**已知限制（下一阶段处理）**：长网络调用期间持有全局锁、`/api/state` 轮询会触发写盘、
删除 agy 当前登录账号后可能被轮询重新收录、重启部分失败时的逐会话聚合。这些不影响
单用户日常使用，但属于还没闭环的生产项。

## 八、验证记录（2026-11-23，本机 agy 1.5.15）

| 项 | 证据 |
| --- | --- |
| 收录 live 账号 | `agy-switch import` → `acct-a@example.com` |
| 收录 IDE 账号 | `agy-switch import --ide` → `acct-b@example.com`（refresh 成功，额度 100%） |
| 切到账号 2 | `agy-switch use 2 --verify` → 日志 `authenticated successfully as acct-b@example.com`；`agy models` 通过 |
| 切回账号 1 | 日志 `authenticated successfully as acct-a@example.com`；`agy models` 通过 |
| 额度 | `gemini-5h` / `gemini-weekly` / `3p-5h` / `3p-weekly` / `argon` 均返回 |
| 隔离并行 | `agy-switch run acct-b -- models` → profile 日志认证为 acct-b，live 文件未变 |

---

## 九、和 cc-switch 的关系（已修好）

cc-switch 4.0.38 的 Linux 版能添加多个 agy 账号，但「切换」只写 **Secret Service 钥匙串**
（`service=gemini, username=antigravity`），而 WSL 里的 agy 只读文件 → 切换不生效。

配套工具 **agy-bridge**（`~/agy-bridge`）可以把两边接起来，但**当前已停用**（cc-switch 的切换本身
在这台机器上不工作，日常直接用 agy-switch 即可；需要时 `agy-bridge install` 一条命令重新启用）：

```
cc-switch「切换」 → 钥匙串 → agy-bridge (≤1.5s) → agy 文件 → 新 agy 会话生效
agy 里重新登录   → agy 文件 → agy-bridge        → 钥匙串   → cc-switch 界面同步
```

```bash
agy-bridge status     # 两边各是谁、是否一致、服务状态
agy-bridge sync       # 手动同步一次
agy-bridge install    # 重装/修复 systemd 服务
agy-bridge uninstall  # 不用时停掉
```

它只在本机搬同一份登录凭据，不联网。详见 `~/agy-bridge/README.md`。

## 十、日常使用（不依赖 cc-switch）

常驻 WebUI（systemd 用户服务，开机自启，端口 3799）：

```bash
systemctl --user status agy-switch-ui     # 看状态
agy-switch serve --open                   # 已有实例会直接打开浏览器，不会起第二个
```

* 浏览器打开 `http://127.0.0.1:3799/`，点卡片上的「切换」即可；
* 终端：`agy-switch use <序号|邮箱|账号 id>`，例如 `agy-switch use 2`、`agy-switch use acct-b@example.com`；
* 切换后**新开**的 agy 会话生效，已在跑的会话不变（脚本会提示进程数）。

> 2026-11-23 修复：账号 id 是纯数字（Google sub，如 `113180457511238444264`）时，WebUI 点「切换」
> 会被误判成序号并报 `序号超出范围（1-6）`。现在解析顺序改为 **精确 id → 短数字序号 → 邮箱/名字**。

## 十一、号池现状（2026-11-23 导入）

`agy-switch import-ccswitch` 已把 cc-switch 里 6 个 agy 账号全部导入，一个界面看额度：

| 账号 | 套餐 | 5h | 每周 | 备注 |
| --- | --- | --- | --- | --- |
| acct-a | Google AI Pro | 93% | 35% | 当前主号；Argon 0.1%、Claude/GPT 周 0% |
| acct-b | Google AI Pro | 100% | 100% | 满额度 |
| acct-c | Google AI Pro | 100% | 100% | 满额度 |
| acct-d | Google AI Pro | 100% | 1% | Gemini 周额度快用完 |
| kamanager2012 | Google AI Pro | 100% | 100% | 无 Argon 桶 |
| acct-e | — | — | — | **不可用**：`Verify your account to continue.`，agy 实测 `Eligibility check failed ... not currently available in your location` |

不可用的号会被标红、默认拒绝切换；真实拉起模型前建议先 `agy -p "..."` 试一句。

## 十二、精简版：只保留 Antigravity-Manager 的切号模块

对照 `lbjlaq/Antigravity-Manager` v5.0.4 的源码（本地克隆 `~/am-research/am`）拆出切号逻辑，
反代模块整体去掉。详细源码对照见 [docs/design/am-port.md](../design/am-port.md)。

AM 的 agy 切号实际做四件事，精简版全部对齐：

1. 写系统钥匙串 `service=gemini, username=antigravity`（Linux 用 Secret Service；失败不阻断）；
2. 写 CLI 主凭据 `~/.gemini/antigravity-cli/antigravity-oauth-token`（0600）；
3. `--full-sync` 时再写 IDE/语言服务兼容文件：`jetski-standalone-oauth-token`、
   `oauth_creds.json`、`google_accounts.json`；
4. 读回核对 refresh_token；若 `agy` 在跑，明确提示旧会话可能写回旧凭据。

**砍掉的**：`src-tauri/src/proxy`（约 5.5MB 反代：adapters/mappers/handlers/middleware/monitor）、
cloudflared、scheduler、auto_switch、proxy_db、token_stats、托盘、IDE 热切号/SQLite 注入、Tauri 壳。

```bash
agy-switch switch <账号>              # 切号 + 当前终端续接最近对话（一条命令，默认）
agy-switch ls                         # = list
agy-switch current                    # = status
agy-switch switch <账号> --conversation <ID>  # 切号 + 续接指定对话
agy-switch switch <账号> --switch-only       # 只切号，不启动 agy（脚本用）
agy-switch switch <账号> --restart    # 抢占：结束正在跑的 agy 会话并在原窗口续接
agy-switch switch <账号> --full-sync  # 同时写 IDE/语言服务兼容凭据
agy-switch switch <账号> --no-keyring # 不写系统钥匙串
```

界面右上角在检测到 `agy` 在跑时会出现「重启 agy 会话」按钮，一键结束旧会话。

### 切完 agy 显示没变的三种情况

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 新开的 agy 是新账号 | 正常 | 文件已写 + 读回核对 |
| 已经开着的 agy 窗口还是旧账号 | 进程内存凭据不热更新（AM 对 CLI 也一样） | 在新终端跑 `agy-switch use <账号>`（默认已续接）；旧窗口退出即可，不必杀 |
| 过一会儿又变回旧账号 | 旧会话刷新时写回了自己的凭据 | `agy-switch list` 会提示「文件被改成 X」；要立刻生效用 `--restart`（会中断当前回合） |

验证记录（2026-11-23）：切到 acct-a `--full-sync` 后，4 个文件均为 0600、钥匙串 `ok`、
`核对: ✓ 凭据一致`；新起 agy 进程日志 `authenticated successfully as acct-a@example.com`，
新开 TUI 首屏显示新邮箱。

## 开源许可

本项目以 **CC BY-NC-SA 4.0** 发布（`LICENSE`），非商用。界面设计借鉴了
[Antigravity-Manager](https://github.com/lbjlaq/Antigravity-Manager)（同为 CC BY-NC-SA 4.0，
满足其 ShareAlike 要求），借鉴范围与出处详见 `NOTICE.md`。图标路径来自 lucide（MIT）。

## 十三、0.2.0：按 REA 逆向结果重做的五页 UI（精简版 AM）

对照 `Antigravity-Manager v5.0.4` 的源码做了 REA 取证（报告：[docs/design/am-rea.md](../design/am-rea.md)），
按「保留 仪表盘 / 账号 / 调用记录 / 用量统计 / 设置，砍掉反代家族」重建了 WebUI：`http://127.0.0.1:3799/`。

| 页面 | 内容 | 数据源 |
| --- | --- | --- |
| 仪表盘 | 账号健康环、当前登录与 token 前缀、今日/7 天调用、双模型池「最佳账号推荐」、7 日调用柱状图 | 账号库 + 额度接口 + agy 日志 |
| 账号 | 卡片（套餐/额度桶/凭据倒计时/状态标签）、切换、详情（**token 掩码显示，可展开/复制 access token**）、删除、筛选 | 账号库 + 额度接口 |
| 调用记录 | 时间/账号/类型/模型/会话/session 表格，可按账号、类型、天数筛选，加载更多 | `~/.gemini/antigravity-cli/log/cli-*.log` |
| 用量统计 | 今日/7 天调用、活跃会话、按日调用柱状图、每账号调用数与额度消耗 sparkline | 日志解析 + 额度快照 `quota_history.jsonl` |
| 设置 | keyring / 全量同步 / 切后重启 三个偏好（持久化到账号库）、后台守护进程状态与重启、环境信息、数据操作、关于 | 本地配置 |

原窗口切换（cc-switch 语义，不弹新窗口）：

```bash
agy-switch tmux              # 以后把 agy 跑在 tmux 里（一次性的使用习惯）
agy-switch use 2 --restart   # 切号 + 同一 tmux 窗口用新账号重启并续接对话（实测支持）
```

- 裸终端的老会话**不会**被动换号：它常规刷新用内存里的 refresh_token，还会把旧凭据**写回文件、撤销你的切换**（实测）。
  所以对裸终端会话：原窗口退出后跑 `agy -c`（同窗口同对话）即可。
- 工具会检测写回覆盖：仪表盘出现红色「切换已被旧会话撤销」横幅，并给出对策。

切号与保留对话（对齐 AM 的 `exec agy --continue` 行为）：

```bash
agy-switch conversations            # 列出本机 agy 对话（conversation_summaries.db）
agy-switch use 2                    # 切到 2 号并续接最近对话（交互终端默认收尾）
agy-switch use 2 --conversation <ID>  # 切到 2 号并续接指定对话
agy-switch use 2 --switch-only      # 只切号，不启动 agy（脚本/非交互默认）
agy-switch use 2 --restart          # 抢占：结束旧会话并原地续接（会中断当前回合）
```

说明：agy 是单进程（内嵌语言服务），运行中的进程会在内存里缓存 refresh token，切文件不会热更新。所以「切号」的
收尾不是去改那个进程，而是让**下一个进程**以新账号启动并落到同一段对话里：`use` 成功后直接把当前终端
`exec` 成 `agy --continue`（等价于 AM 的 `execute_agy_continue`；AM 只在 IDE 目标上才做 language_server 热切）。
对话历史在 `conversations/<ID>.db`，与账号无关，因此换账号不丢对话。非交互环境默认只切、不拉起 TUI；
`--restart` 是显式抢占，会中断正在跑的那一回合。仪表盘「对话续接」卡片可直接复制续接命令；若启用了
`agy remote-control` 守护进程，设置页会显示状态并可一键重启（它会缓存启动时账号）。

说明：
- **token 显示**保留：账号详情里默认只显示 `ya29.…` 前缀，点「显示完整」或「复制」才取完整 access token（仅本机）。
- **调用记录**替代原来的「监控」页：AM 的监控数据来自反代，去掉反代后改由 agy 日志重建（无延迟/TTFT/payload）。
- **用量统计**替代「Token 统计」：agy 本地不落 token 计数，所以统计「调用次数 + 额度消耗趋势」；要 token 计数只能重新引入反代。
- 新增 API：`GET /api/calls`、`GET /api/usage`、`GET /api/account/token`、`POST /api/settings`、`POST /api/quota/history/clear`。

截图：`docs/lite/dashboard.png`、`accounts.png`、`calls.png`、`usage.png`、`settings.png`；0.9.0 新增 `accounts-am-import.png`（从 AM 导入）、`settings-general.png`（系统通知开关）、`settings-about.png`（检查更新）；0.10.0 新增 `conversation-reader.png`（会话阅读器）；0.10.3 新增 `accounts-agy-eligibility.png`（agy 资格徽章）、`account-agy-eligibility-detail.png`（详情里显示不可用原因）。

