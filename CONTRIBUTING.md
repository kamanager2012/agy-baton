# 贡献指南 / Contributing

感谢你愿意改进 agy-switch。项目是**单文件 Python + 内联前端**，所有改动都要能通过本地门禁
`./check.sh`。

Thanks for improving agy-switch. The project is a **single Python file with an inline frontend**;
every change must pass the local gate `./check.sh`.

---

## 中文

### 开发环境

- Linux 或 WSL，Python 3.9+（CI 同时跑 3.9 / 3.12）。
- 可选：Node.js（校验内联 JS）、`ruff`（`pip install ruff`）、Playwright + Chromium（生成文档截图）。
- 不依赖 GitHub 也能开发：本地 `./check.sh` 是唯一硬门禁。

### 代码边界

- 后端、前端（HTML/CSS/JS）都在 `agy_switch.py`；测试在 `tests/`；文档在 `docs/`。
- 只用 Python 标准库，非必要不新增运行时依赖；不要引入需要编译的组件。
- **不做反向代理、不接管/转发 agy 的请求路径、不改 agy 二进制**——这是项目的安全红线。
- 第三方代码只能借鉴思路：Antigravity-Manager 等为 CC BY-NC-SA / GPL，不得直接复制源码，
  出处写在 `NOTICE.md`。

### 测试与门禁

```bash
./check.sh          # py_compile + bash -n install.sh + 内联 JS node --check + ruff + unittest
```

- 新行为要带回归测试（`tests/test_*.py`，标准库 `unittest`）。
- 修 bug 先写能复现的断言，再修。
- 修改文档 / 截图后重新生成：`python3 tools/screenshots.py`（内置假数据，不含真实账号）。
- 提交前不要留调试输出、临时文件、真实邮箱或 token。

### 提交与发布流程

1. 在分支上开发，提交信息用一句话说明「改了什么 + 为什么」。
2. 更新 `VERSION`（`agy_switch.py`）与 `README.md` / `README.en.md` 的版本说明，补 `CHANGELOG.md`。
3. `./check.sh` 全绿。
4. 提交并推送；`git push` 的 pre-push hook 会再跑一次 `check.sh`。
5. 发布：`./install.sh --upgrade`（自动备份旧二进制、重启服务、健康检查，失败回滚），
   然后确认 `/healthz` 与页面正常。
6. 打 tag：`git tag -a vX.Y.Z -m "agy-switch X.Y.Z" && git push --tags`。

### 文档截图

截图必须用合成数据，避免泄露真实账号：

```bash
python3 tools/screenshots.py        # 写入 docs/screenshots/{zh,en}/
```

`tools/demo_env.py` 会生成一个隔离的假账号库、假额度、假日志与假会话库。

### 许可

提交即表示同意以 [CC BY-NC-SA 4.0](LICENSE) 授权你的贡献；涉及第三方素材时请在 PR 里写明来源与许可。

---

## English

### Development environment

- Linux or WSL, Python 3.9+ (CI runs 3.9 and 3.12).
- Optional: Node.js (inline-JS syntax check), `ruff` (`pip install ruff`), Playwright + Chromium
  (documentation screenshots).
- Development does not require GitHub: `./check.sh` is the only hard gate.

### Code boundaries

- Backend and frontend (HTML/CSS/JS) live in `agy_switch.py`; tests in `tests/`; docs in `docs/`.
- Standard library only; avoid new runtime dependencies and anything that needs compilation.
- **No reverse proxy, no interception/forwarding of agy request paths, no binary patching** — this is
  the project's safety red line.
- Third-party code is for ideas only: Antigravity-Manager et al. are CC BY-NC-SA / GPL; never copy
  their source. Record attribution in `NOTICE.md`.

### Tests and gate

```bash
./check.sh          # py_compile + bash -n install.sh + inline JS node --check + ruff + unittest
```

- New behaviour needs regression tests (`tests/test_*.py`, stdlib `unittest`).
- For bug fixes, write the reproducing assertion first.
- After changing docs or screenshots, regenerate: `python3 tools/screenshots.py` (synthetic data,
  no real accounts).
- Do not commit debug output, temporary files, real email addresses, or tokens.

### Commit and release workflow

1. Develop on a branch; commit messages state what changed and why.
2. Bump `VERSION` (in `agy_switch.py`) and the version notes in `README.md` / `README.en.md`; add a
   `CHANGELOG.md` entry.
3. `./check.sh` is green.
4. Commit and push; the pre-push hook runs `check.sh` again.
5. Release: `./install.sh --upgrade` (backs up the old binary, restarts the service, health-checks,
   rolls back on failure), then verify `/healthz` and the UI.
6. Tag: `git tag -a vX.Y.Z -m "agy-switch X.Y.Z" && git push --tags`.

### Documentation screenshots

Screenshots must use synthetic data to avoid leaking real accounts:

```bash
python3 tools/screenshots.py        # writes docs/screenshots/{zh,en}/
```

`tools/demo_env.py` builds an isolated fake account library, quotas, logs, and conversation store.

### License

By submitting you agree to license your contribution under
[CC BY-NC-SA 4.0](LICENSE). If your change includes third-party assets, state their origin and
license in the PR.
