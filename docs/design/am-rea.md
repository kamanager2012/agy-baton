# Antigravity Tools v5.0.4 逆向取证（REA）与「切号 + 用量」精简版实现


> **合规说明（v1.5.2）**：本文档是历史设计/审计记录，可能描述已被移除的自建 OAuth、Google 内部额度接口或自动切号；当前产品只通过官方 `agy acp --login` / `agy -p /usage`，不反代、不自动化账号轮换。以根目录 README / CHANGELOG 为准。
> 许可说明：Antigravity-Manager 以 **CC BY-NC-SA 4.0** 发布。本精简版为个人内部使用，
> 借鉴其界面设计模式（StatsCard / AccountDonutGauge / QuotaItem / GroupQuotaCard / BestAccounts）并注明出处；
> 若对外分发 agy-switch，需同样以 CC BY-NC-SA 4.0 并保留署名。
> 方法：REA（Reverse-Engineering Analysis）6.10.x 取证流程的裁剪版 —— 只对「我们要保留的页面/模块」做**文件与行号级**取证，
> 记录实现状态、数据模型、公式与数据源边界，不复制上游代码、不做主观评级。
> 基线：`lbjlaq/Antigravity-Manager` **v5.0.4**，commit `9b6dfc1`，本地克隆 `~/am-research/am`；
> 实装：本目录 `agy-switch` **0.2.0**（Python 标准库，无 Tauri/Rust 运行时依赖）。

## 1. 取证边界

| 项 | 值 |
| --- | --- |
| 上游版本 | `v5.0.4`（release 资产：`Antigravity.Tools_5.0.4_amd64.deb`，Ubuntu 本地解包运行验证过窗口） |
| 上游导航入口 | 9 个：`src/components/navbar/Navbar.tsx:25-40`（dashboard / accounts / api-proxy / apikey-fun / monitor / token-stats / user-token / security / settings） |
| 保留范围（用户决定） | 仪表盘、账号、调用记录（原 monitor 改造）、用量统计（原 token-stats 改造）、设置 |
| 明确不移植 | 反代 `src-tauri/src/proxy`（约 5.5 MB）、中转站 `apikey-fun`、User Tokens、Security、QoS/封禁、设备指纹、IDE 热切号、托盘、cloudflared、scheduler/auto_switch |
| 上游代码是否被复制 | 否。仅按行为/数据结构重写；Python 侧全部为本项目既有代码 + 新增实现 |

## 2. Surface Inventory（页面 → 上游实现 → 保留决策）

| # | 页面 | 上游证据 | 决策 | 精简版落点 |
| :-- | --- | --- | --- | --- |
| 1 | 仪表盘 | `src/pages/Dashboard.tsx:19-21`（`BestAccounts` `CurrentAccount`）；`components/dashboard/{StatsCard,AccountDonutGauge,MultiRingGauge,BestAccounts,CurrentAccount}.tsx` | **保留** | `agy-switch`「仪表盘」页（统计卡 / 健康环 / 当前账号 / 双模型池最佳账号 / 7 日调用） |
| 2 | 账号 | `src/pages/Accounts.tsx`；`components/accounts/AccountCard.tsx:90-120,245-331`；`AccountDetailsDialog.tsx`；`types/account.ts:1-120` | **保留** | 「账号」页（卡片/额度/状态/切换/详情/token 显示/删除/筛选） |
| 3 | 反代 | `src/pages/ApiProxy.tsx` + `src-tauri/src/proxy/**` | 砍 | — |
| 4 | 中转站 | `src/pages/ApiKeyFun.tsx`（`ApiKeyFun.tsx:501` "APIKEY.FUN 中转站"，导航 `Navbar.tsx:25` `nav.apikey_fun`） | 砍 | — |
| 5 | 调用记录（monitor） | `src/pages/Monitor.tsx` → `components/proxy/ProxyMonitor.tsx`（QPS/TTFT/状态/请求详情，`ProxyMonitor.tsx:112-152` 解析 `x-timing-ttft-*`） | **改造保留** | 「调用记录」页：用 agy 运行日志重建请求记录（时间/账号/类型/模型/会话/session），无延迟/TTFT（本地日志没有） |
| 6 | 用量统计（token-stats） | `src/pages/TokenStats.tsx`；`src-tauri/src/modules/token_stats.rs:9-58,109-191,530,577`；`components/token_stats/*` | **改造保留** | 「用量统计」页：调用次数/按日趋势/会话数/额度快照消耗趋势；**不含 token 计数**（本地无数据源，见 §6） |
| 7 | User Tokens | `src/pages/UserToken.tsx` | 砍 | — |
| 8 | 安全 | `src/pages/Security.tsx`、`components/settings/*`（QoS/熔断/代理池属于反代侧） | 砍 | — |
| 9 | 设置 | `src/pages/Settings.tsx`；`src/types/config.ts:1-40`（几乎全部是反代/IDE 配置） | **保留（裁剪）** | 「设置」页：keyring/全量同步/切后重启 3 个偏好 + 环境信息 + 数据操作 + 关于 |

## 3. 五个保留页面的上游数据模型（取证摘录）

### 3.1 账号模型（`src/types/account.ts`）

```text
Account{ id, email, name?, priority?, model_priorities?{gemini,claude}, token:TokenData,
         device_profile?, device_history?, quota?:QuotaData, disabled?, disabled_reason?,
         manual_proxy_disabled?, proxy_disabled?, protected_models?, forbidden_models?,
         live_limited_models?, custom_label?, qos_status?, banned?, created_at, last_used }
TokenData{ access_token, refresh_token, expires_in, expiry_timestamp, token_type, email?, project_id? }
QuotaData{ models:ModelQuota[], last_updated, is_forbidden?, forbidden_reason?, subscription_tier?,
           model_forwarding_rules?, quota_groups?:QuotaGroup[] }
QuotaBucket{ bucket_id, window:"weekly"|"5h", remaining_fraction, reset_time, cycle_tokens? }
QuotaGroup{ display_name, description?, buckets?:QuotaBucket[] }
```

精简版对应（`agy_switch.py` 账号存储 + `state_payload`）：`id/email/plan/credential{token,id_token_email}/ineligible_reason/
requires_reauth/quota{groups[buckets[id,label,remaining,reset,window]]}`；额度的 `remainingFraction` 语义与上游一致。

### 3.2 仪表盘指标与「最佳账号」公式

- 上游：`components/dashboard/BestAccounts.tsx:125-175` —— 对每个账号分别算 Gemini 池/Claude 池的排名分（`rankScore`），
  排序后取 Gemini 最佳与 Claude 最佳；若两者同一账号，则用「次佳+最佳」两种组合比较，避免同一账号重复占两个推荐位。
- 精简版（`recommend_account()`，`agy_switch.py:2317`）：
  - Gemini 分 = `min(rem(gemini-5h), rem(gemini-weekly))`；Claude 分 = `min(rem(3p-5h), rem(3p-weekly))`；
  - 跳过 `requires_reauth / ineligible_reason / disabled / 凭据过期 / 额度拉取失败` 的账号；
  - 输出 `gemini/claude/overall` 三个推荐对象，前端各给一个「切换到该账号」按钮。
- 上游另有 `AccountDonutGauge/MultiRingGauge` 显示账号健康分布与多环额度；精简版用同语义的「健康环 + 图例」与桶条形图实现（纯 CSS，无图表依赖）。

### 3.3 调用记录（原 Monitor）字段

- 上游 `ProxyMonitor.tsx` 的请求记录包含：时间、账号、模型、endpoint、状态码、TTFT（从响应头 `x-timing-ttft-ms` 等解析）、
  payload 详情（`RequestDetailModal.tsx`）。这些字段全部由**反代**生成，去掉反代后不存在。
- 精简版数据源：`~/.gemini/antigravity-cli/log/cli-*.log`，解析规则（`_parse_log_file()`，`agy_switch.py:2057`）：
  - 登录身份：`I* server_oauth.go:226] OAuth: authenticated successfully as <email>`
  - 请求：`http_helpers.go:748] URL: https://daily-cloudcode-pa.googleapis.com/v1internal:<endpoint>`
    （`streamGenerateContent`/`loadCodeAssist`/`fetchAvailableModels` …）
  - 模型：`model_config_manager.go:375] Propagating selected model override to backend: label="…"`
  - 会话：`conversation_manager.go:1269] Streaming conversation <uuid>` 与 `:1067] Forwarding user message to conversation <uuid>`
  - print 模式：`printmode.go:209] Print mode: starting (promptLength=…, model="…", conversationID="…")`
- 账号归属 = 该日志文件里最后一次出现的登录身份；每份日志是一个 agy 进程（session）。

### 3.4 用量统计（原 TokenStats）

- 上游后端表：`token_stats.rs:109` `token_usage(... input_tokens, output_tokens, cached_tokens, model,
  requested_model, ttft_ms ...)`；`token_stats.rs:148` `token_stats_hourly(... total_input_tokens, total_output_tokens,
  total_cached_tokens, total_reasoning_tokens, request_count ...)`；聚合 API `get_account_stats`/`get_summary_stats`
  （`token_stats.rs:530/577`）+ 前端 `get_token_stats_minute/hourly/daily/weekly`（`TokenStats.tsx:438-456`）。
- 前端指标：输入/输出/缓存/推理 token、请求数、平均 TTFT、按账号/按模型家族/按小时/按日趋势、热力图、Top 模型占比、
  按价格规则算成本（`TokenStats.tsx:347`）。
- **数据源边界（关键）**：这些计数全部产生于 AM 自己的反代流量。agy CLI 本地不落 token 计数，实测：
  - `brain/**/transcript.jsonl` 只有 `USER_INPUT/PLANNER_RESPONSE/GENERIC/SYSTEM_MESSAGE/CHECKPOINT`，无 usage 字段；
  - `conversations/<id>.db` 只有 `steps(metadata/render_info/step_payload blob)` 等，无 token 列；
  - `log/*.log` 无 tokenCount/usage 行；`history.jsonl` 只有 `display/timestamp/workspace/conversationId`。
- 精简版因此把「用量统计」定义为 **调用次数 + 额度消耗趋势**：
  - 调用次数：同 §3.3 的日志解析，按账号/按日/按会话聚合（`_calls_stats()` + `usage_payload()`，`agy_switch.py:2362`）；
  - 额度消耗：每次刷新额度时把 `bucket.remainingFraction` 快照写入 `~/.config/agy-switch/quota_history.jsonl`
    （`record_quota_history()`，`agy_switch.py:2226`），页面画每分钟级 sparkline（`quota_history_trend()`，`:2264`）。

### 3.5 设置

- 上游 `src/types/config.ts` 的配置项绝大多数服务于反代/IDE（`proxy.*`、`upstream_proxy`、`scheduling`、
  `thinking_budget`、`global_system_prompt`、`prompt_rewrite`、`multimodal`、`stream_timeouts` …），去掉反代后不适用。
- 精简版只保留有实际意义的 3 个偏好（存 `accounts.json["settings"]`）：
  `keyring`（写系统钥匙串）、`full_sync`（写 IDE/语言服务兼容文件）、`restart_after_switch`（切完结束旧 agy 会话）。

## 4. 对照存储的切号行为（v5.0.4 `integration.rs`）

`on_account_switch(..., Some("agy"))`：

```text
integration.rs:325  if target_ide == Some("agy") {
integration.rs:326      write_to_system_keyring(account)?;                    // service=gemini username=antigravity
integration.rs:327      write_to_file_credentials(account, true);             // 4 个文件（CLI 主凭据 + jetski + oauth_creds + google_accounts）
integration.rs:331      verify_agy_credentials(refresh_token, stored.refresh_token)?;
integration.rs:339      let is_running = process::is_process_running_by_name("agy");
integration.rs:342      "Running agy sessions may still use and write back their previous credentials."
```

精简版 `switch_to()`（`agy_switch.py:1078`）逐条对齐：`keyring_write()`（`:510`）、原子写主凭据、
`--full-sync` 时 `write_full_sync_files()`（`:540`）、refresh_token 读回核对、运行中会话提示 + `--restart`；
CLI 别名对齐上游 `switch|s` / `list|ls|accounts` / `current|whoami` / `-c|--continue`（`cli_handler.rs:26-42,74-98`）。

### 4.1 AM 如何做到「切号 + 保留对话」

上游 CLI 的 `switch` 解析 `-c/--continue` 后，切完凭据直接 `exec` 一个新进程：

```rust
// cli_handler.rs:98-104   解析 -c/--continue → auto_continue
// cli_handler.rs:130-136  切完账号后打印「正在无缝接续会话 (`agy --continue`)」
// cli_handler.rs:405-424  execute_agy_continue(): Command::new(agy_bin).arg("--continue").exec()
// cli_handler.rs:425+     find_agy_executable(): 优先 ~/.local/bin/agy
```

要点：
- **不重启任何后台服务**，而是**用新进程替换当前 shell 进程**（`exec`）——新进程启动时重新读凭据文件/钥匙串，
  因此拿到新账号；同时 agy 按会话库续接同一段对话（`--continue` = 最近一次，`agy --conversation <ID>` = 指定会话）。
- 对话不在凭据里，而在线程本地的会话库：`~/.gemini/antigravity-cli/conversations/<id>.db` + `brain/<id>/` +
  `conversation_summaries.db`（标题/步数/最后活跃时间，供 `--continue` 挑「最近」）。
- 对 IDE 目标，AM 才需要「重启后台」：`integration.rs:458-511` 先尝试热切换 `language_server`，
  失败则整窗重启；对 ACP 插件目标则重启 `agy_acp_server` 进程（`integration.rs:1612`）。

### 4.2 agy 后台架构取证（为什么命令行重开不够 / 够了）

| 观察 | 证据 |
| --- | --- |
| agy CLI 是**单进程**：TUI + 内嵌语言服务 + 额度管理都在同一进程 | `ps` 只有 `38232 agy --dangerously-skip-permissions`（pts/4，无子进程）；其日志 `server.go:2656] Starting language server process with pid 38232`、`server.go:1290/1305/1313` 显示语言服务在进程内监听 localhost 随机端口 |
| 启动后凭据缓存在进程内；**常规刷新用内存里的 refresh_token，并把旧账号写回文件（撤销外部切换）** | 实测：21:33 外部把文件切到 acct-b → 21:46:01 运行中 TUI 日志 `browser.go:265] token refreshed, new expiry=22:46` 并把 acct-a 凭据写回文件，acct-b 切换被撤销；对照实验 A（只写主文件）/B（写全部 4 文件）各观察 48s，运行中 TUI 均无任何反应 |
| **认证失败恢复会重读文件并采纳文件里的账号** | 19:46:06 运行中 TUI 进程内出现 `consumerOAuth: token acquired` + `authenticated successfully as acct-a`（monotonic m=+7683 证明是本进程）：彼时内存里是 acct-e 且正被 403 拒绝，文件刚被外部切回 acct-a → 采纳了文件账号。这是唯一能让老窗口"自己"换号的路径，但触发条件是当前账号出错，不能按需触发 |
| 所以"原窗口切换"的正确实现 = tmux respawn 或同窗口退出后 `agy -c` | agy 无子进程可热重启（AM 的 IDE 热切只对 IDE 的 language_server 子进程成立）；精简版已实现 `tmux respawn-pane -k` 原窗口重启，沙盒实测：同一 pane 内旧 agy 被替换、新 agy 以新账号认证并 `Streaming conversation` 续接同一对话 |
| 没有独立的 CLI 账号守护进程 | `agy remote-control status` → `Daemon status: inactive`；对应 systemd 单元 `antigravity-cli-daemon.service`（remote-control 专用，默认不启用）。`~/.gemini/antigravity/daemon` 属于 IDE 侧，与 CLI 切号无关 |
| 会话与账号解耦，可跨账号续接 | `agy --help`：`--continue`（最近会话）、`--conversation`（按 ID）；实测见 §7 |

结论：
1. **「重启后台守护进程」这一步对 agy CLI 不存在**（单进程，无独立账号 daemon）；需要重启的是 agy 进程本身。
2. 老窗口**不会**因文件被替换而被动换号，反而会在刷新时**把切换写回覆盖**（21:46:01 实测）。
   唯一的被动换号路径是当前账号认证出错后的恢复重读（19:46:06 实测），不可按需触发。
3. 原窗口切换的两条正路（精简版均已实现/支持）：
   - `agy-switch tmux` 进入 tmux 模式 → 之后 `use <账号> --restart` 在**同一 pane** 用新账号重启并续接对话（沙盒全链路实测）；
   - 裸终端：原窗口退出后 `agy -c`（同窗口同对话，2 步）。
对话历史在会话库里，不会随进程退出或账号切换丢失。remote-control 守护进程若启用才需额外重启（已提供检测与一键重启）。

## 5. 功能对照矩阵

| 能力 | 上游状态（证据） | 精简版状态 | 差异说明 |
| --- | --- | --- | --- |
| 账号库 + 当前账号 | Implemented（`account.rs`） | Implemented | 文件凭据为唯一真源（WSL） |
| 一键切号（文件+钥匙串+核对） | Implemented（`integration.rs:325-342`） | Implemented | 精简版对钥匙串失败不阻断 |
| 运行中会话处理 | 仅警告（`integration.rs:339-342`） | Implemented + 可执行 | 额外提供「重启 agy 会话」/`--restart` |
| 额度（5h/周/Argon/Claude 分桶） | Implemented（`quota.rs`） | Implemented | 同两个 Google 接口 |
| 仪表盘（健康/当前/最佳/统计） | Implemented | Partial | 无 QoS/封禁/正常率/反代在线等指标（反代侧） |
| 账号卡（额度/状态/切换/详情） | Implemented | Implemented | 少 tags/优先级/分组/批量操作 |
| 切号保留对话（`-c/--continue`） | Implemented（`cli_handler.rs:135,415`，exec agy） | Implemented | CLI `--conversation <ID>` 更精确；UI 给出可复制命令与对话列表 |
| 后台守护进程处理 | 未处理（只对 IDE/ACP 重启语言服务） | Implemented（检测 + 重启） | remote-control daemon 若在跑会缓存旧账号 |
| Token 显示（access/refresh） | Implemented（账号详情） | Implemented | 默认掩码，点「显示完整/复制」取 access_token |
| 调用记录 | Implemented（反代请求日志，含延迟/payload） | Partial（改造） | 字段换成 agy 日志可得维度；无 TTFT/状态码/payload |
| Token 统计（in/out/cached/reasoning、TTFT、成本） | Implemented（反代 DB） | Absent（数据源缺失） | 本地 agy 不落 token 计数；改为调用次数+额度消耗 |
| 设置 | 大量反代/IDE 配置 | Partial | 仅 3 个切号偏好 + 环境 |
| 反代 proxy | Implemented（`src-tauri/src/proxy` ~5.5MB） | Absent | 明确不移植 |
| 中转站 / User Tokens / 安全 | Implemented | Absent | 反代家族，不移植 |

## 6. 数据源限制与已知误差

1. **无 token 计数**：agy 本地无 usage 落盘（§3.4 证据），离线无法还原输入/输出/缓存/推理 token 数与成本。
2. **账号归属**：按日志文件内最新 `authenticated successfully as` 归属；同一时刻多进程不同账号时各自正确，但历史日志缺失登录行的极早期记录会落到「未知」。
3. **时间**：日志行只带 `MMDD HH:MM:SS.ffffff`，年份取文件名 `cli-YYYYMMDD_HHMMSS`；跨午夜记录使用行内 MMDD，已覆盖。
4. **调用次数**：只统计 `streamGenerateContent` / `generateContent`；`loadCodeAssist`/`fetchAvailableModels` 等计入「全部调用」但不计入用量。
5. **额度趋势**：快照起于首次刷新（默认 2 分钟节流），精度受刷新频率限制；跨额度重置窗口的曲线会出现跳变（预期行为）。
6. **可用性判定**：精简版按「额度 + 凭据状态」判健康，不做上游的 QoS/封禁探测（需要反代真实流量）。

## 7. 验证记录（2026-11-23，agy 1.5.15 / WSL）

```text
# 日志解析（73 份日志 / 14 MB）
calls=14581  generate=11037  with_conversation=11037  parse≈92 ms（按文件 mtime 增量缓存）

# API 延迟（0.2.0）
/api/state 33ms · /api/calls 21ms · /api/usage 36ms

# 切号（同账号回归）
POST /api/switch {"id":"113180457511238444264"}
→ {"ok":true,"email":"acct-a@example.com","verified":true,"running":1}

# token 显示
GET /api/account/token?id=… → access_token 前缀 ya29.a0AehfTOk…，Bearer，refresh=True

# 设置
POST /api/settings {"keyring":true,"full_sync":false,"restart_after_switch":false} → ok

# 额度快照
~/.config/agy-switch/quota_history.jsonl 由 /api/state 与 /api/quota/refresh 自动写入（0600 目录内）

# 切号 + 保留对话（端到端实测）
acct-a: agy -p "reply with exactly: RESUME-A"  → 新对话 547ade62-b846-40b5-9136-e1cd9002b2a2（2 步）
agy-switch s acct-b --no-refresh                → live=acct-b@example.com
acct-b: agy --conversation 547ade62… -p='reply with exactly: RESUME-B'
  → 输出 RESUME-B；日志 cli-20261123_203758.log：
      server_oauth.go:226  authenticated successfully as acct-b@example.com
      session.go:163       Print mode: resuming conversation 547ade62-…
      conversation_manager.go:1269  Streaming conversation 547ade62-…
  → conversation_summaries 步数 2 → 5，last_modified 更新（同一会话，跨账号续接成功）
agy-switch s acct-a --no-refresh                → live 恢复 acct-a@example.com

# CLI 续接参数（用 stub agy 验证 exec 参数）
agy-switch use acct-a --conversation <ID>  → exec: agy --conversation <ID>
agy-switch use acct-a -c                   → exec: agy --continue
```

页面截图：见 [`docs/screenshots/zh/`](../screenshots/zh/)（旧版截图已随 1.0 整理删除，历史版本见 git 记录）。

## 8. 复现分析

```bash
cd ~/am-research/am            # v5.0.4 / 9b6dfc1
sed -n '25,40p'   src/components/navbar/Navbar.tsx            # 9 个入口
sed -n '1,120p'   src/types/account.ts                        # 账号/额度模型
sed -n '90,120p'  src/components/accounts/AccountCard.tsx     # 卡片字段
sed -n '125,175p' src/components/dashboard/BestAccounts.tsx   # 双池推荐算法
sed -n '109,200p' src-tauri/src/modules/token_stats.rs        # token_usage / hourly 表
sed -n '320,345p' src-tauri/src/modules/integration.rs        # agy 切号四步
sed -n '20,140p'  src-tauri/src/modules/cli_handler.rs        # CLI 别名 / --continue 开关
sed -n '400,440p' src-tauri/src/modules/cli_handler.rs        # execute_agy_continue(): exec agy --continue
sed -n '450,520p' src-tauri/src/modules/integration.rs        # IDE 语言服务热切/整窗重启
```

精简版实现对应：`agy_switch.py:1245`（五页 UI）、`:2007-2400`（日志解析/调用记录/额度快照/推荐/用量 payload）、
`:2475`（路由）、`:2520-2650`（新 API）。

## 9. 结论

- 上游「账号切换」真正需要的只有 `integration.rs:325-342` 那四步 + CLI 别名；其余 8 个页面中，
  反代/中转站/User Tokens/安全全部可删，仪表盘/账号可原样保留语义，**调用记录与 Token 统计必须换数据源**才能在没有反代时成立。
- 精简版（agy-switch 0.2.0）已按上述结论落地，单文件 Python 服务 + systemd，无 Tauri、无 Rust、无反代监听。
- 剩余的「token 计数」若要恢复，只能重新引入一条记录 usage 的透传/代理路径（即反代），与本次「去掉反代」目标冲突，故不做。
