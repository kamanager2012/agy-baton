# NOTICE — 致谢与许可边界

## 本项目 (agykeep，原 agy-baton / agy-switch)

多账号一键切换 Antigravity CLI（agy）的本地工具：账号库、凭据写入（对齐 Antigravity-Manager 的
keyring + 文件凭据四步链）、额度监控、请求日志（解析 agy 本地会话库）、原窗口 tmux 重启切换。

请求日志的 agy 会话解析口径（transcript 里的 token / 时间 + `steps`/`gen_metadata` 里的模型与
毫秒级首字 / 流式耗时，以及速度 / 首字的展示与估算规则）参考了 **cc-switch**
（上游 https://github.com/farion1231/cc-switch ，**MIT 许可**，作者 Jason Young；本机核对的是
https://github.com/kamanager2012/cc-switch 这个 fork 的 v4.0.29）的 `session_usage_agy`
实现，按本项目的零依赖约束用 Python 重写；只读本地会话文件，不做任何反代。
Python 标准库实现（现为多文件包，无第三方运行时依赖），无 Rust/Tauri/反代。

## 借鉴来源：Antigravity-Manager

- 项目：<https://github.com/lbjlaq/Antigravity-Manager>（v5.0.4，commit 9b6dfc1）
- 许可：**CC BY-NC-SA 4.0**（本项目同样以 CC BY-NC-SA 4.0 发布以满足 ShareAlike）
- 借鉴内容（设计模式与行为参照，非源码直接复制——上游为 React+antd+daisyUI，本项目为 vanilla JS（多文件按功能拆分））：
  - 界面组件模式：StatsCard、AccountDonutGauge（SVG 分段环）、QuotaItem（配额胶囊，阈值 ≥50/≥20/<20 三色
    与 `utils/format.ts` 一致）、GroupQuotaCard（Gemini / G4 Neon / Claude·GPT 家族分组）、
    BestAccounts（双模型池头带卡）、AccountCard 头像、Accounts 页搜索 + 带计数筛选 + 卡片/列表视图切换；
  - 切号行为：`integration.rs` 的 keyring + 文件凭据 + refresh_token 读回核对链、
    `cli_handler.rs` 的 `-c/--continue`（exec agy 续接对话）；
  - OAuth 客户端参数与额度接口的早期行为研究（retrieveUserQuotaSummary / loadCodeAssist 的调用方式）。
    注：这些直连实现已在 v1.5.2 合规改造中全部移除，当前代码不包含该等调用。
- 明确未借鉴/未移植：反代（proxy ~5.5MB）、中转站（apikey.fun）、User Tokens、安全风控、IDE 热切换、ACP。
- 图标：lucide 图标路径（MIT 许可）。

## 借鉴来源：Antigravity-Manager（沉浸式复用与再核对）

本项目已按其 CC BY-NC-SA 4.0 许可借鉴 Antigravity-Manager v5.0.4（commit 9b6dfc1）。
0.4.7 追加借鉴的两处（均从源码核对后重写为 stdlib 实现）：

- `src-tauri/src/models/quota.rs::normalize_subscription_tier` 的档位归一表
  （含 Ultra 内部代号 `helium`、`free/starter`、`pro/premium/advanced`、`enterprise/standard/gcp_/vertex`）；
  以及 `paidTier.id → name → currentTier.id → name → allowedTiers 默认档` 的提取优先级链。
- `src/config/modelConfig.ts` 的模型 id → 友好名映射（46 条，含 `-xhigh/-high/-medium/-low` 变体）。

同时吸收了其文档中记录的踩坑结论：**不能用 `fetchAvailableModels` 的模型列表推断订阅档位**，
该接口对免费号与 Pro 号返回相同全量目录（当前代码已不调用该接口）。

## 借鉴来源：Cognitally / TokDash（作者自有项目）

- 项目：<https://github.com/kamanager2012/tokdash-releases>（v0.1.2，`cognitally.pyz` 内 `core/`）
- 许可：**EULA，All Rights Reserved，个人非商用**（不是 OSI 开源许可）
- 移植内容（0.4.0）：
  - 额度窗口规范化模型（family / cadence / window_minutes / used_pct / usage_known）与呈现方式，
    来自 `core/collectors/quotas.py`、`core/collectors/antigravity.py`；
  - agy 会话库 `gen_metadata` 的 protobuf 字段号解析与上界校验思路，
    来自 `core/collectors/gemini.py`。
- 详细对照见 `docs/design/tokdash-port.md`。
- **授权状态（已解决）**：上述代码出自本仓库作者本人（kamanager2012）的 TokDash 项目，
  属自有代码复用。TokDash 原采用 All Rights Reserved 的 EULA；作者本人已于
  2026-11-24 明确同意将上述移植部分**以 CC BY-NC-SA 4.0 再许可**，随本仓库一同发布。
  该再许可仅覆盖本仓库中由 TokDash 移植的代码片段，不改变 TokDash 项目本身的许可。

## 图标与桌面启动器

- 桌面应用图标与 `.ico`/`.png` 为本项目自制（PIL 生成），无第三方素材。
- 快捷方式与 `.desktop` 为通用桌面规范文件，无版权问题。

## Google / Antigravity 商标

Antigravity、Google 及相关标识归 Google 所有；本项目与 Google 无关，仅为本机凭据管理工具。

## English summary / 英文摘要

This project (`agykeep`, formerly `agy-baton` / `agy-switch`) is a local, non-commercial tool under **CC BY-NC-SA 4.0**. It keeps a
local account library for Antigravity CLI, swaps the credential file atomically, and resumes the same
conversation under the new account.

Attribution and license boundaries:

- **Antigravity-Manager** (<https://github.com/lbjlaq/Antigravity-Manager>, CC BY-NC-SA 4.0): UI
  component patterns, switching behaviour, and keyring/file credential chain are referenced at the
  design level; no source code is copied (upstream is React + Rust, this project is a Python
  package with vanilla JS frontend assets).
- **cc-switch** (upstream <https://github.com/farion1231/cc-switch>, **MIT License**, by Jason Young; the local
  reference was the v4.0.29 fork at <https://github.com/kamanager2012/cc-switch>): the agy
  session-log parsing approach for the request log (tokens/timestamps from `transcript_full.jsonl`
  plus models and millisecond first-token/streaming durations from `steps`/`gen_metadata`, and the
  speed / TTFT display and estimation rules) is referenced and rewritten in Python for this
  zero-dependency package. Read-only local session files; no reverse proxy.
- **TokDash** (author's own project, previously All Rights Reserved): the quota normalization model
  and conversation-store protobuf parsing were ported and relicensed by the author under
  CC BY-NC-SA 4.0 on 2026-11-24.
- **lucide** (MIT): icon paths.
- Not affiliated with Google; "Antigravity" is a trademark of Google LLC.

See the sections above for the detailed, file-level attribution.
