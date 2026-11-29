# 发布物料 / Launch kit

公开正式版：**v1.2.0**（GitHub Release 即公告页）。

- 公告（按语言分文档）：[announcement.md](announcement.md) · [announcement.en.md](announcement.en.md)
- 社区帖草稿（按语言分文档）：[social-posts.md](social-posts.md) · [social-posts.en.md](social-posts.en.md)
- 语言约定：中文文档是主文档（README.md / announcement.md），英文是独立文档（README.en.md /
  announcement.en.md）；GitHub Release 只有一条正文，所以 Release 正文用中文，开头放
  「中文 | English」链接指向独立的英文公告，不把两种语言塞进同一篇文档。

## 发布清单位置

| 项目 | 状态 |
| --- | --- |
| README 定位重构（中英双语） | ✅ 完成（commit `d133e1c`） |
| GitHub 仓库简介（About） | ✅ 已改为「不反代的安全 agy 换号器…」 |
| 文档截图（v1.2.0 版本号） | ✅ 由 `tools/screenshots.py` 用合成数据重生成 |
| 本地门禁 `./check.sh` | ✅ 280 tests + py_compile / bash -n / node --check / ruff |
| GitHub Release v1.2.0（正文用中文 announcement.md，顶部链接到独立的英文文档） | ✅ 已发布 |
| 安装升级到 v1.2.0（`./install.sh --upgrade` + `/healthz`） | ✅ 已验证 |
| V2EX / 即刻 / 小红书 / X / Show HN 发布 | ⏳ 需要人工在各平台发布（文案已备好） |
| GitHub social preview 图 | ✅ 已生成 `social-preview.png`（`python3 tools/social_preview.py`）；上传需在 GitHub 仓库 Settings → General → Social preview 手动完成 |
| 演示 GIF（README 顶部） | ⏳ 未制作（可选，需要录屏） |
| 仓库社交预览上传 | ⏳ 人工上传 `docs/launch/social-preview.png`（GitHub API 不支持设置） |

## 发布口径

**一句话定位**

> 不反代的安全 agy 换号器：只换本机登录态（与手动换号等价），切号 + 续接对话一个动作，
> 套餐额度和用量只读可见。

**可以强调**：风险低、安全、不反代、不共享、无遥测、只读展示、开源免费、多文件包但无第三方依赖。

**不要写**：官方产品、保证不封号、代理 / 中转、真实实测、与 Google 有关联。

**必须带的边界**：多账号本身仍受 Google 服务条款与账号风控约束，本工具只消除「代理 / 拦截 /
共享」的额外风险，把风险降到和手动换号同一量级。

## 发布顺序建议

1. GitHub Release v1.2.0 先发（链接作为所有渠道唯一落地页）。
2. 再发 V2EX（中文技术社区，最容易收到真实反馈）；标题避免营销感，正文按 `social-posts.md` 的「分享」口径。
3. 同步即刻 / 小红书（短帖 + 两张截图）。
4. 最后发 X / Show HN（英文，Show HN 按提问式、第一人称写）。
5. 所有渠道都回链 Release / README，评论区统一口径回应「会不会封号」「和反代工具的区别」。
6. 收集反馈后开 issue，按问题优先级进入下一轮迭代，不在发布当天改代码。
