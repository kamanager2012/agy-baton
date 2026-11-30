[中文](CONTRIBUTING.md) | [English](CONTRIBUTING.en.md)

# 贡献指南

感谢你愿意改进 agy-baton（原名 agy-switch）。项目是**多文件 Python 包 + Web UI 静态资源**，所有改动都要能通过本地门禁
`./check.sh`。

## 开发环境

- Linux、macOS 或 WSL，Python 3.9+（CI 矩阵覆盖 `ubuntu-22.04` 3.9/3.12 与 `macos-latest` 3.12）。
- 可选：Node.js（校验 Web JS）、`ruff`（`pip install ruff`）、Playwright + Chromium（生成文档截图）。
- 不依赖 GitHub 也能开发：本地 `./check.sh` 是唯一硬门禁。

## 代码边界

- 后端在 `agy_baton/*.py`（共享状态 `state.py`，HTTP 层 `server.py`，CLI `cli*.py`）；
  前端在 `agy_baton/web/`（`index.html` + `style.css` + `js/*.js`，按文件名顺序拼接）；测试在 `tests/`；文档在 `docs/`。
  兼容层：`import agy_baton as agy` 仍可按扁平命名空间读写属性（会转发到子模块），新代码优先用子模块。
- 只用 Python 标准库，非必要不新增运行时依赖；不要引入需要编译的组件。
- **不做反向代理、不接管/转发 agy 的请求路径、不改 agy 二进制**——这是项目的安全红线。
- 第三方代码只能借鉴思路：Antigravity-Manager 等为 CC BY-NC-SA / GPL，不得直接复制源码，
  出处写在 `NOTICE.md`。

## 测试与门禁

```bash
./check.sh          # compileall + bash -n install.sh + Web JS node --check + ruff + unittest
```

- 新行为要带回归测试（`tests/test_*.py`，标准库 `unittest`）。
- 修 bug 先写能复现的断言，再修。
- 修改文档 / 截图后重新生成：`python3 tools/screenshots.py`（内置假数据，不含真实账号）。
- 新模块请保持 `from . import state as mod_state` / `from . import accounts as mod_accounts` 的
  模块级引用写法；不要在函数里做 import，否则测试 monkeypatch 会失效。
- 提交前不要留调试输出、临时文件、真实邮箱或 token。

## 提交与发布流程

1. 在分支上开发，提交信息用一句话说明「改了什么 + 为什么」。
2. 更新 `VERSION`（`agy_baton/state.py`）与 `README.md` / `README.en.md` 的版本说明，补 `CHANGELOG.md`。
3. `./check.sh` 全绿。
4. 提交并推送；`git push` 的 pre-push hook 会再跑一次 `check.sh`。
5. 发布：`./install.sh --upgrade`（自动备份旧应用目录/启动器、原子替换、重启服务、健康检查，失败回滚），
   然后确认 `/healthz` 与页面正常。
6. 打 tag：`git tag -a vX.Y.Z -m "agy-baton X.Y.Z" && git push --tags`。

## 文档截图

截图必须用合成数据，避免泄露真实账号：

```bash
python3 tools/screenshots.py        # 写入 docs/screenshots/{zh,en}/
```

`tools/demo_env.py` 会生成一个隔离的假账号库、假额度、假日志与假会话库。

## 许可

提交即表示同意以 [CC BY-NC-SA 4.0](LICENSE) 授权你的贡献；涉及第三方素材时请在 PR 里写明来源与许可。

---
