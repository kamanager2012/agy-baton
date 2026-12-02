# agy 竞品调研（2026-11-26）


> **合规说明（v1.5.2）**：本文档是历史设计/审计记录，可能描述已被移除的自建 OAuth、Google 内部额度接口或自动切号；当前产品只通过官方 `agy acp --login` / `agy -p /usage`，不反代、不自动化账号轮换。以根目录 README / CHANGELOG 为准。
> [!NOTE]
> 本文档为 **2026-11-26 架构调研快照**，保留用于追溯早期决策背景；其中提及的缺口已按当前版本的真实形态演进。
> 当前版本能力与使用方式请以 [README.md](../../README.md) 与 [CHANGELOG.md](../../CHANGELOG.md) 为准。本工具**永久禁止**反向代理、请求转发或账号共享。

范围：GitHub 上能搜到的、与 Antigravity 账号/额度/CLI 相关的仓库。
数据来自 GitHub Search API（`antigravity switch / account / quota / manager / oauth / cli` 五组查询，去重后按 star 排序）。

## 一、结论

1. 赛道很挤：47 个相关仓库里有 6 个 1000+ star、2 个 2 万+。
2. 格局分三层：
   - **AM 系**（`lbjlaq/Antigravity-Manager` 34k，及其衍生 `anglee0323/agy-switch`）——桌面端 + 反代 + 全客户端切换。
   - **通用管理器**（`jlcodes99/cockpit-tools` 20k，16 个平台）——把 Antigravity 当成众多客户端之一。
   - **agy 专用小工具**（几百到两千 star）——额度监控、并行实例、MCP 加速、资格补丁。
3. 没有一家做「切号 + 续接对话」。`anglee0323/agy-switch` 只说得出「切号会让客户端关闭重开，已初始化的 agy 会话要重新发起」。
   这是我们唯一的、也是真正没人抢的位置。
4. 对手普遍比我们多的能力：额度折价（金额）、自动切号策略、定时唤醒、价格表自动更新、多客户端同步、并行实例管理。

## 二、名单（按 star，仅列与账号/额度相关）

| 仓库 | star | 定位 | 值得注意的点 |
|---|---:|---|---|
| `lbjlaq/Antigravity-Manager` | 34,060 | 桌面端 AM，Tauri | 反代/路由、IDE 热切、设备指纹、调度器、多客户端 |
| `jlcodes99/cockpit-tools` | 20,481 | 通用 AI IDE 账号管理器 | 16 平台、并行项目、唤醒任务、实例参数隔离 |
| `NoeFabris/opencode-antigravity-auth` | 11,104 | opencode 插件 | 复用 Antigravity OAuth 的额度做后端（另一条赛道） |
| `nguyenphutrong/quotio` | 4,922 | macOS 菜单栏 | 只做多平台额度聚合，不做切换 |
| `jlcodes99/vscode-antigravity-cockpit` | 4,857 | VS Code 扩展 | Webview 额度看板 + QuickPick |
| `Draculabo/AntigravityManager` | 2,590 | 桌面管理器 | 多客户端、CLI、AUR 包 |
| `wusimpl/AntigravityQuotaWatcher` | 2,263 | IDE 插件 | 纯额度监控 |
| `INK-Q/agy-fast` | 1,531 | MCP 加速插件 | token 降 30%、转录分析、零落盘 |
| `elviscjn-cjn/antigravity-context-viewer` | 1,035 | 上下文看板 | 上下文窗口/生成统计 |
| `n2ns/antigravity-panel` | 905 | IDE 面板 | 额度 + **cache 管理** + 自动接受 + 提交信息生成 |
| `MonchiLin/antigravity-agent` | 678 | 小工具 | 快速切换 + 自动记录 + 备份 + VS Code 扩展 |
| `skainguyen1412/antigravity-usage` | 409 | CLI | **Auto Wakeup**：定时触发保号、重置检测 |
| `QNIX-Dev/eligibility-antigravity-patcher` | 403 | 补丁 | **资格补丁**（绕过地区限制），ToS 风险 |
| `edison-land/paragravity` | 328 | 并行实例 | 多 profile 隔离、同时跑多实例、健康自愈 |
| `anglee0323/agy-switch` | 242 | AM 衍生，同名 | 额度折价、延迟中位数、自动切号策略、CLI TUI |

## 三、能力对照

| 能力 | 我们 | AM | anglee0323 | cockpit | paragravity | agy-fast |
|---|---|---|---|---|---|---|
| agy CLI 切号 | ✅ | ✅ | ✅ | ✅ | ❌（并行） | ❌ |
| 切号后**续接对话** | ✅ `-c/--conversation` | ❌ | ❌ | ❌ | ❌ | ❌ |
| 原窗口重启（tmux） | ✅ | IDE 子进程热切 | ❌ | ❌ | ❌ | ❌ |
| 四窗口额度矩阵 | ✅ | ✅ | ✅（分池） | ✅ | ❌ | ❌ |
| 额度折价（$） | ❌ | ❌ | ✅ | ❌ | ❌ | ❌ |
| token/成本账本 | ✅（读会话库） | 仅代理流量 | ✅ | 部分 | ❌ | ❌ |
| 首字延迟/速度中位数 | 逐条有，无中位数 | ❌ | ✅ | ❌ | ❌ | ✅（基准） |
| 耗尽预测（ETA） | ✅ 0.18 | ❌ | ❌ | ❌ | ❌ | ❌ |
| 自动切号策略 | 手动 `--best` | ✅ 调度器 | ✅ 阈值/轮询 | ✅ 唤醒 | ❌ | ❌ |
| 定时唤醒保号 | ❌ | ✅ | ❌ | ✅ | ❌ | ❌ |
| 价格表自动更新 | ❌（静态表） | 部分 | ✅（每日抓取） | ❌ | ❌ | ❌ |
| 并行实例 | ✅ 简化版 `run` | ❌ | ❌ | ✅ | ✅ | ❌ |
| 多客户端同步 | ❌（只 full_sync） | ✅ | ✅ 4 客户端 | ✅ 16 平台 | ❌ | ❌ |
| 设备指纹 | ❌ | ✅ | ✅（AM 衍生） | ✅ | ❌ | ❌ |
| 部署 | 单文件 Python + Web | Tauri | Tauri | Tauri | Rust CLI | 插件 |

## 四、值得抄的五个点（按性价比）

1. **额度折价**：把剩余额度换算成 "$X / ≈N tokens"，复用现有 `MODEL_PRICES` 即可，改动小、决策价值高。
2. **自动切号策略**：把已有的 `--best` + 耗尽预测串起来——「当活跃号 5H 低于阈值，下次启动自动切到最优号」。不需要常驻调度器，风险低。
3. **价格表自动更新**：每日抓 Gemini/Anthropic 定价页，失败回落到内置表并标注。让成本估算长期不漂。
4. **延迟中位数**：我们已经在逐条记录里存了速度/耗时，按模型算 p50 即可（成本几乎为零）。
5. **保号唤醒**：定时发一条极小请求触发窗口滚动。技术上简单，但会消耗额度、也可能被认为刷量，属于「可选、默认关闭」。

## 五、明确不抄

- **反代 / 中转站**（AM、Antigravity-Manager 系的核心卖点）：把账号变成给任意客户端调用的 API。
  封号风险最高，且与本项目「只切号」的定位直接冲突——永不实现。
- **多客户端/多平台**（cockpit 16 平台）：我们已经论证过会稀释护城河。
- **资格补丁**（QNIX）：绕过地区限制，ToS 风险，不碰。
- **设备指纹 / IDE 热切**：IDE 结构红利，CLI 用不上，且指纹有效性无证据。
- **云端同步**：OAuth refresh token 多设备共享会互相踢，收益低风险高。

## 六、护城河复述

1. 切号即续接（唯一）。
2. 账本读会话库、全量、不依赖代理（唯一做到「你怎么用都算得到」）。
3. 单文件部署 + CLI 自动化（对手全是桌面/插件）。
4. 逆向文档化（storage 位置、expiry 格式、id_token 缺失），升级时修得快。
