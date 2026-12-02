# AM 二进制逆向记录（REA 6.10.1 + Ghidra 12.2）


> **合规说明（v1.5.2）**：本文档是历史设计/审计记录，可能描述已被移除的自建 OAuth、Google 内部额度接口或自动切号；当前产品只通过官方 `agy acp --login` / `agy -p /usage`，不反代、不自动化账号轮换。以根目录 README / CHANGELOG 为准。
目标：`~/.local/opt/antigravity-tools/usr/bin/antigravity-tools`
（Antigravity Tools 桌面包内置 ELF，Tauri 2.10.2 构建，**not stripped**）

- sha256: `130b30d97e486cc0f1be65da52239ad4fabae741d4bf223d486dd52acac4fb05`
- REA evidence_id: `ev_adcfe5495006ab8caf269286380522e9d8f6d3f472f3a5f2857bb89b55148879`
- Ghidra 12.2 / JDK 25 / REA 6.10.1；66,791 procedures、153,520 strings
- 环境变量：`GHIDRA_INSTALL_DIR`、`JAVA_HOME=<JDK25>`、`REA_GHIDRA_STARTUP_TIMEOUT_MS=3600000`、`REA_GHIDRA_CHECKPOINT_DIR=/tmp/rea-ckpt`

## 方法与局限

Ghidra 自动分析只覆盖 66,791/136,179 个符号，且未把 `models::quota::tier_priority`
识别成函数（`rea decompile --procedure` 报 Unknown procedure）。因此函数级证据改用
`readelf -sW` 取符号值+大小，再由 `objdump -d` 按 vaddr 直接反汇编（该 ELF
`.text` 的 `vaddr = file_off + 0x1000`，Ghidra 地址空间 = ELF vaddr + 0x100000）。

## 已确认：tier_priority（@0x1bf7540，189 字节）

输入先转大写，按长度 3 / 5 / 10 分流逐字节比较：

| 字面量 | 返回 |
|---|---|
| `ULTRA`（`0x52544c55` + `'A'`） | 0 |
| `PRO`（`0x5250` + `'O'`） | 1 |
| `ENTERPRISE`（`0x4952505245544e45` + `0x4553`） | 1 |
| 其余（free / 未知） | 2 |

数值越小档位越高。注意这作用于**归一后的档位字符串**，不是原始 tier id；
`helium` 需先经 `normalize_subscription_tier` 映射为 ultra。

## 尚未完成

- `demote_model_scoped_quota`（@0x1c19870，367 字节）：模型级额度（Carbon /
  Orchestrator 独立池）如何降权，尚未反汇编。
- `recover_cached_quota_on_rate_limit`（@0x1c25a10）：429 时用缓存额度恢复的策略。
- `commands::switch_account`：切号流程与 tmux respawn 方案的差异。

## demote_model_scoped_quota（@0x1c19870，367 字节）—— 部分结论

已确认的内存操作（objdump）：幂等标志检查 `[rsi+0x484]`；读取并**清空**
`Option<Vec<ModelQuota>>`（`-1` 哨兵）；把 `[rbx+0xb0]` 置 0；`memcpy` 184 字节
固定结构；克隆 `Option<Vec<QuotaGroup>>`；向 HashMap（账户缓存）插入。

语义边界：可以确定它「把模型级额度从额度对象中剥离」，但 `[rbx+0xb0]` 的业务含义
需要追调用方才能定论，本文件不对未验证部分下结论。

## 第二个额度数据源：fetchAvailableModels

`POST {API_BASE}:fetchAvailableModels`（空 body）返回每个模型的 `quotaInfo{remainingFraction,resetTime}`。
按 remainingFraction 聚合同值模型即可还原「模型池」。实测 Pro 账号：
Argon 三档 ≈0.1%、Gemini 系 ≈0.5%、Claude 系无 quotaInfo（无权限）。
已落地为 `agy-switch models [账号]`（0.4.9）。
