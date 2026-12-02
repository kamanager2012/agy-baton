# tokdash → agy-switch 移植报告（0.4.0）


> **合规说明（v1.5.2）**：本文档是历史设计/审计记录，可能描述已被移除的自建 OAuth、Google 内部额度接口或自动切号；当前产品只通过官方 `agy acp --login` / `agy -p /usage`，不反代、不自动化账号轮换。以根目录 README / CHANGELOG 为准。
来源：`kamanager2012/tokdash-releases` v0.1.2（Cognitally / TokDash，`cognitally.pyz` 内 `core/`）。
目标：把 tokdash 的 **agy 额度显示** 完整移植进 agy-switch，并借用其 token 账本能力。

## 1. 移植了什么

### 1.1 额度窗口数据模型（完整对齐）

`core/collectors/quotas.py::_provider_window` + `antigravity.py::_normalize_antigravity_quota_summary`
的规范化模型，落成 `agy_switch.py::_quota_window()`：

| 字段 | 含义 | agy-switch 现状 |
|---|---|---|
| `family` | Gemini / Claude/GPT / 其它（按 group displayName 判定） | ✅ |
| `family_order` | 家族排序 0/1/2+ | ✅ |
| `cadence` | `5h` / `周` / 其它（按 bucketId+displayName 关键字判定） | ✅ |
| `window_minutes` | 5h=300，周=10080 | ✅ |
| `used_pct` | `(1 - remainingFraction) * 100` | ✅ |
| `remaining_pct` / `remaining` | 剩余占比 | ✅ |
| `usage_known` | 未知时不显示 0%，显示 — | ✅ |
| `reset` / `description` | 重置时间、官方描述文案 | ✅ |

排序也与上游一致：`(family_order, cadence_order, bucket_index)`。

### 1.2 额度呈现

- **CLI**：`agy-switch quota` 改为 tokdash 摘要风格
  `[█████░░░░░░░░░░░]  34.0%  剩余 66.0%  reset 11-24 03:50`
  —— 16 格进度条按**已用占比**填充，≥80% 红、≥50% 黄、其余绿。
- **Web**：用量统计页「订阅额度」卡片，每账号按 Gemini / Claude·GPT 家族分组，
  逐窗口显示 已用% · 剩余% · 重置时间 + 进度条；默认只显示有消耗的账号（可展开全部）。

### 1.3 token 账本（借用的核心能力）

`core/collectors/gemini.py::_load_antigravity_db` 的 protobuf 逆向解析，落成
`agy_switch.py::_load_agy_conv_usage()`：

- 来源：`~/.gemini/antigravity-cli/conversations/<uuid>.db` 的 `gen_metadata` 表和 `steps` 表
- 字段号（无官方 schema，逆向所得）：`1`=单次生成记录内部：`19`=模型名，
  `4`={`2` 输入(不含缓存), `3` 输出, `5` 缓存读, `9` 思考}，`9→4→1`=生成开始时间(Unix 秒)
- 安全校验（照搬上游思路）：单次 token > 1e8 判为解析错位丢弃；时间戳必须落在 2020-01-01 之后，
  否则用 `steps.metadata` 兜底，仍不可信则丢弃整条
- 缓存：按 `(mtime, size)` 增量缓存已解析的库，二次查询 0 开销
- 输出：按日 / 按模型 / 按小时的 input、cached、output、thoughts，与估价

成本口径与上游一致：
`cost = 未缓存输入×in价 + 缓存读×cache_read价 + (输出+思考)×out价`，
单价取公开 API 报价（Gemini 兜底 $1.5/$9/$0.15，Claude Sonnet $3/$15/$0.3 等），
**订阅账号实际不按 token 计费**，页面已标注「按 API 价估算」。

### 1.4 新增命令

```
agy-switch usage [--days N] [--fresh]     # 真实 token 账本
```

## 2. 没能移植的部分（附证据）

### 2.1 回环 language server 直连（`core/collectors/antigravity.py`）

上游通过 `ps` 找 `language_server`/`agy` 进程 → 取 `--csrf_token` → 探测 127.0.0.1 端口上的
`RetrieveUserQuotaSummary` / `GetUserStatus`（可拿到**每模型** quotaInfo 与 email）。

实测结论：**对 Antigravity CLI 不可用**。

```
$ lsof -nP -iTCP -sTCP:LISTEN -a -p <agy pid>
agy  ... TCP 127.0.0.1:43317 (LISTEN)     # HTTPS (gRPC)
agy  ... TCP 127.0.0.1:41953 (LISTEN)     # HTTP
$ curl -sSk -X POST https://127.0.0.1:43317/exa.language_server_pb.LanguageServerService/RetrieveUserQuotaSummary \
       -H 'Connect-Protocol-Version: 1' -d '{"forceRefresh":true}'
{"code":"unauthenticated","message":"unauthenticated: missing CSRF token"}
```

- CLI 进程命令行只有 `agy --dangerously-skip-permissions`，**没有** `--csrf_token`
  （IDE 才由外壳传 `--csrf_token` 给 language_server 子进程）
- 日志里只有 `Language server listening on random port at 43317 for HTTPS (gRPC)`，
  不含 token；`/proc/<pid>/environ`、settings、pbtxt 均无
- `agy --help` 也没有可指定 csrf 的 flag

所以上游 collector 实际只对 **Antigravity IDE** 生效；CLI 场景我们继续走
`daily-cloudcode-pa.googleapis.com` 的 `retrieveUserQuotaSummary` + `loadCodeAssist`，
并按 1.1 的模型规范化成同样的窗口结构。副作用：拿不到「每模型额度」
（`clientModelConfigs[].quotaInfo`），只有家族×窗口级额度。

## 3. 许可与出处

- tokdash / Cognitally 的 `LICENSE` 是 **EULA（All Rights Reserved，个人非商用）**，
  并非开源的 OSI 许可。
- 本项目 `agy-switch` 以 **CC BY-NC-SA 4.0** 发布；移植代码来自版权人**本人**的
  tokdash 项目（同一作者 kamanager2012），属作者自有代码复用。
  → **对外发布前需作者本人明确同意**将这部分以 CC BY-NC-SA 4.0 再许可（见 NOTICE.md）。
- 上游 `antigravity.py::_normalize_antigravity_quota_summary` 的家族/周期判定规则、
  `gemini.py::_antigravity_gen_step` 的字段号与上界校验思路，均为逐条对照后重写为
  stdlib 单文件实现（上游为多模块包），未整文件复制。
