# agy-switch 项目约束

给在这个仓库里工作的 agent（包括未来的我）看的硬约束。用户已在 2026-11-26 明确：
**严禁反代任何账号，避免封号风险。**

## 红线

1. **永不反代、不中转、不代发模型请求。** 不实现"把账号变成 OpenAI/Anthropic 兼容 API"、
   不实现路由/负载均衡/请求改写、不提供任何让外部客户端借本机账号发请求的入口。
   本项目的对外网络行为只有一种：本机为拉取额度而直接调用 Google 官方接口。
2. **凭据不出本机。** access/refresh token 只允许发往 `oauth2.googleapis.com` 与
   `cloudcode-pa.googleapis.com`；不写日志、不做遥测、不上传。
3. **不改 agy。** 不修改/替换 `agy` 可执行文件，不注入进程，不伪造设备指纹。
4. **不做云端同步。** refresh token 多设备共享会互相踢，收益低风险高。
5. **只监听 127.0.0.1。** Web UI / 本地 API 不加任何远程访问特性。

遇到与上述冲突的需求：停下来说明冲突，不要"先做了再说"。

## 工程约定

- 包结构 `agy_switch/`（按职责拆分模块，共享状态在 `state.py`，前端静态资源在 `web/`）；
  兼容层 `__init__.py` 把扁平属性转发到子模块，新代码请直接 `from . import accounts` 用子模块。
  功能改动必须带 `tests/` 用例。
- 改版本号（`agy_switch/state.py` 的 `VERSION`）+ `CHANGELOG.md` + README 版本；提交后 `./install.sh --upgrade`，浏览器刷新一次。
- 文档结构：README.md / README.en.md（双语主文档）、CONTRIBUTING.md / CONTRIBUTING.en.md、
SECURITY.md / SECURITY.en.md（按语言分文档，`.en.md` 为英文版）、CHANGELOG.md；
  设计记录放 `docs/design/`，审计放 `docs/audit/`，截图放 `docs/screenshots/{zh,en}/`。
- 截图必须用合成数据：`python3 tools/screenshots.py`（`tools/demo_env.py` 生成假账号库/额度/日志/会话）。
- UI 文案新增中文时要同步 `EN_TEXT`（`agy_switch/web/js/`）；动态拼接的句子用 `UI_LANG === 'en' ? ... : ...`，不要靠逐字替换。
- 前端改动后跑 `./check.sh` 里的 `node --check`（分别检查内联 boot 脚本与 `web/js/*.js` 拼接结果）。
- 不引入新依赖：Python 标准库 + 机器上已有的外部命令。
- 一次只让一个 writer 改同一批包文件；跨模块改动先对齐写范围，避免并发覆盖。
- 提交前跑 `./check.sh`；pre-push hook 会再跑一次。
