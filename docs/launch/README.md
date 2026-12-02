# 发布物料 / Launch kit

> **归档说明**：本文件是 `v1.5.1` 及更早的发布文案，其中「自动切号 / 账号轮换」能力已在 `v1.5.2` 合规改造中移除；
> 登录与额度改为委托官方 `agy acp --login` / `agy -p /usage`。当前产品边界以仓库根目录 README 与 CHANGELOG 为准。


当前公开正式版：**v1.5.1**（[Latest Release](https://github.com/kamanager2012/agykeep/releases/latest) · [v1.5.1](https://github.com/kamanager2012/agykeep/releases/tag/v1.5.1)）。

- 公告（按语言分文档）：[announcement.md](announcement.md) · [announcement.en.md](announcement.en.md)
- 社区与 X / Twitter 文案（按语言分文档）：[social-posts.md](social-posts.md) · [social-posts.en.md](social-posts.en.md)
- 语言约定：中文文档是主文档（[README.md](../../README.md) / [announcement.md](announcement.md)），英文是独立文档（[README.en.md](../../README.en.md) / [announcement.en.md](announcement.en.md)）；GitHub Release 正文用中文，开头放「中文 | English」链接指向独立英文公告，不把两种语言塞进同一篇文档。

## 发布清单位置

| 项目 | 状态 |
| --- | --- |
| README 定位与文档架构（中英双语 + 首屏 6 图展示） | ✅ 完成（`v1.5.1`） |
| GitHub 仓库简介（About）与 Topics | ✅ 已配置（`agykeep`, `antigravity`, `agy`, `account-keeper`, `cli`, `python`, `quota`, `wsl`） |
| 文档截图（`v1.5.1` 中英双套 × 6 图） | ✅ 由 [`tools/screenshots.py`](../../tools/screenshots.py) 用合成数据重生成（含 `380×540` `mini.png`） |
| 本地门禁 `./check.sh` | ✅ 372 tests + py_compile / bash -n / node --check / ruff（`F,E9`） |
| GitHub Actions CI（`ubuntu-22.04` 3.9/3.12 + `macos-latest` 3.12） | ✅ 全绿（[CI workflow](https://github.com/kamanager2012/agykeep/actions/workflows/ci.yml)） |
| GitHub Release `v1.5.1`（Latest） | ✅ 已发布 |
| 本机服务升级到 `v1.5.1`（`./install.sh --upgrade` + `/healthz`） | ✅ 已验证 |
| 安全隐私体检（Git 全历史 + 当前工作树 + Issue 模板防护） | ✅ 0 泄露 + 已加凭据脱敏 Issue 模板 |
| 社交预览图（中英两张 `1280×640`） | ✅ 已更新 `social-preview.png` 与 `social-preview.en.png`（`python3 tools/social_preview.py`） |
| 仓库社交预览上传（更新为 v1.5.1 卡） | ⏳ 人工在 GitHub `Settings → General → Social preview` 上传 `docs/launch/social-preview.png`（GitHub API 不支持设置） |
| X / Twitter / V2EX / 即刻 / Show HN 发布 | ⏳ 文案与配图已备好，可按需发布 |

## 发布口径

**一句话定位**

> `agykeep`（「账号管家」）：不反代的安全 agy 账号管家，只换本机登录态（与手动换号等价），切号 + 续接对话一个动作，套餐额度和用量只读可见。

**可以强调**：风险低、安全、不反代、不共享、无遥测、只读展示、开源免费、纯 Python 标准库多文件包（零第三方运行时依赖）、原子升级/失败自动回滚、从 `agy-baton` / `agy-switch` 无感自动迁移。

**不要写**：官方产品、保证不封号、代理 / 中转、真实实测、与 Google 有关联、单个标准库文件（v1.3.0 起已拆分为多文件包）。

**必须带的边界**：多账号本身仍受 Google 服务条款与账号风控约束，本工具只消除「代理 / 拦截 / 共享」的额外风险，把风险降到和手动换号同一量级，不承诺一定不被风控。

## X (Twitter) 发布与防降权实操建议

1. **主帖不直接塞外链**：X 算法会降低首条含外链推文的自然分发；把 GitHub 链接和 `git clone` 安装命令放到**二楼自评回复（Self-Reply）**或 Thread 末条。
2. **原生配图优先**：
   - 中文单帖 4 图网格：`docs/screenshots/zh/dashboard.png`、`docs/screenshots/zh/accounts.png`、`docs/screenshots/zh/mini.png`、`docs/screenshots/zh/requests.png`（或首图放 `docs/launch/social-preview.png`，配合 `usage.png` / `settings.png`）；
   - 英文单帖 / Thread 首图：`docs/launch/social-preview.en.png` + `docs/screenshots/en/dashboard.png` / `mini.png` 等。
3. **短录制视频 / GIF（加分项）**：20 秒以内终端执行 `agykeep use 2` 自动切号接续对话 + 切回 Web UI 的录屏，完播率通常高于静态图。
4. **发布节奏建议**：X 主推上线后，可在同一天或次日同步 V2EX（技术细节向）与 Show HN（英文讨论向），评论区统一按 `social-posts.md` / `social-posts.en.md` 口径回应风控与架构问题。
