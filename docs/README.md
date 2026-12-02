# 文档索引 / Documentation Index

agykeep（原 agy-baton / agy-switch）的文档分为「使用」「设计」「审计」三层。面向使用者的主文档是仓库根目录的
[README.md](../README.md)（中文）与 [README.en.md](../README.en.md)（English）。

The documentation is split into usage, design, and audit layers. The main user-facing documents are
[README.md](../README.md) (Chinese) and [README.en.md](../README.en.md) (English).

> **合规说明 / Compliance note（v1.5.2）**：设计、审计与归档文档是历史记录，可能描述已被移除的自建 OAuth、
> Google 内部额度接口、自动切号等实现；当前产品只通过官方 `agy acp --login` 登录、官方 `agy -p /usage` 查额度，
> 不反代、不自动化账号轮换。以根目录 README / CHANGELOG 为准。
>
> Design, audit, and archive documents are historical records and may describe capabilities that have been
> removed (self-built OAuth, Google-internal quota endpoints, automated rotation). The current product delegates
> login and quota to the official `agy acp --login` / `agy -p /usage`, with no proxy and no automated account rotation.
> The root README / CHANGELOG are authoritative.

## 使用 / Usage

| 文档 | 内容 |
| --- | --- |
| [README.md](../README.md) / [README.en.md](../README.en.md) | 安装、CLI、Web UI、官方 agy 登录/额度、手动切号、安全模型、排错 |
| [CHANGELOG.md](../CHANGELOG.md) | 版本历史 |
| [CONTRIBUTING.md](../CONTRIBUTING.md) · [CONTRIBUTING.en.md](../CONTRIBUTING.en.md) | 开发、测试、发布流程（中文 / English） |
| [SECURITY.md](../SECURITY.md) · [SECURITY.en.md](../SECURITY.en.md) | 信任边界、漏洞报告（中文 / English） |
| [NOTICE.md](../NOTICE.md) | 第三方来源与许可边界 |

## 发布 / Launch

| 文档 | 内容 |
| --- | --- |
| [docs/launch/](launch/README.md) | 历史发布物料（`v1.5.1` 及更早）：自动切号相关文案已在 `v1.5.2` 合规改造中失效，仅作存档；[中文公告](launch/announcement.md) · [English announcement](launch/announcement.en.md) · [中文社媒文案](launch/social-posts.md) · [English social posts](launch/social-posts.en.md) |

## 截图 / Screenshots

`docs/screenshots/{zh,en}/` 下的仪表盘、账号、请求日志、用量、设置与速切小窗（`380×540`）六页截图均由
[`tools/screenshots.py`](../tools/screenshots.py) + 合成假数据生成，不含真实账号。

| 中文 | English |
| --- | --- |
| [仪表盘](screenshots/zh/dashboard.png) · [账号](screenshots/zh/accounts.png) · [速切小窗](screenshots/zh/mini.png) · [请求日志](screenshots/zh/requests.png) · [用量](screenshots/zh/usage.png) · [设置](screenshots/zh/settings.png) | [Dashboard](screenshots/en/dashboard.png) · [Accounts](screenshots/en/accounts.png) · [Mini](screenshots/en/mini.png) · [Request Logs](screenshots/en/requests.png) · [Usage](screenshots/en/usage.png) · [Settings](screenshots/en/settings.png) |

## 设计 / Design

| 文档 | 内容 |
| --- | --- |
| [reverse-engineering](archive/readme-legacy-2026-11.md) | 早期逆向记录：凭据文件、OAuth 客户端、额度接口、切换生效时机（历史归档） |
| [am-rea.md](design/am-rea.md) | Antigravity-Manager 源码 REA 与精简版取舍 |
| [am-port.md](design/am-port.md) | AM 切号模块移植说明 |
| [am-binary-rea.md](design/am-binary-rea.md) | agy 二进制取证（OAuth 客户端、接口形状） |
| [compare-am.md](design/compare-am.md) | 与 AM 的逐项对比 |
| [competitors.md](design/competitors.md) | 竞品与反代方案分析（明确不采用） |
| [tokdash-port.md](design/tokdash-port.md) | TokDash 额度/用量模型移植说明 |
| [archive/](archive/) | 旧版 README 等历史材料 |

## 审计 / Audit

| 文档 | 内容 |
| --- | --- |
| [audit-plan-2026-11-23](audit/audit-plan-2026-11-23.md) | 第一性原理审计计划 |
| [audit-2026-11-26](audit/audit-2026-11-26.md) | 0.20.0 基线审计 |
| [audit-2026-11-27](audit/audit-2026-11-27.md) | 生产级审计（A2 结论、P1/P2/P3 清单） |
