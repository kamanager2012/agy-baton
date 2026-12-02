# 更新日志 / Changelog

agykeep（原 agy-baton / agy-switch）自 0.24.x 起的版本记录（新版本在上）。完整历史见 [`docs/archive/readme-legacy-2026-11.md`](docs/archive/readme-legacy-2026-11.md)。

Version history of agykeep (formerly agy-baton / agy-switch). Newest first. Historical narrative (reverse-engineering notes and
early UI work) is preserved in [`docs/archive/readme-legacy-2026-11.md`](docs/archive/readme-legacy-2026-11.md).

### 1.5.2（合规改造：登录/额度委托官方 agy，移除自动切号）

> **版本说明**：这是合规与安全边界修复版本，按 patch 发布。账号库、手动切号、备份/导入和既有 CLI 用法保持兼容；
> 自动切号、浏览器自建 OAuth、直接调用 Google 内部额度/资格接口等能力被移除。升级不需要迁移账号库。

- **背景**：官方 [Antigravity Terms](https://antigravity.google/terms) 禁止把 Antigravity OAuth 令牌用于第三方软件、
  把服务改造成原始模型代理、或共享/池化账号；官方 FAQ 允许 `agy -p` headless 用法；Antigravity CLI 维护者在
  [antigravity-cli#1493](https://github.com/google/antigravity-cli/issues/1493) 明确禁止自动账号轮换和后台编排器。
  因此这一版把「登录」「续期」「额度」全部交回官方 agy。
- **登录改为官方流程**：`agykeep add` / Web UI「登录新账号」改为启动 `agy acp --login`，把官方打印的授权链接交给用户，
  用户粘贴授权码或落地页完整 URL 后由官方 agy 完成兑换；删除自建 OAuth client、PKCE、本机回调服务和浏览器自动登录。
- **额度/续期改为官方流程**：`agykeep quota`、`agykeep refresh`、`agykeep doctor --quota` 在隔离 HOME 中运行
  `agy -p /usage`，解析官方 TSV 输出并把 agy 自己续期后的 token 合并回账号库；删除 `daily-cloudcode-pa` /
  `v1internal:*` / userinfo / 伪造 `antigravity/cli/<ver>` User-Agent 等直连 Google 内部接口的代码。
- **移除自动切号/账号轮换**：删除 `auto_switch_react`、日志 429 自动切换、额度阈值后台切换、watch 守夜线程、
  `profiles` 预热刷新以及 Web UI 的自动切号设置项；`agykeep watch` 只读日志并提示，`agykeep doctor` 明确显示
  「自动切号 已移除」；CLI 移除 `watch --cooldown/--max-hops/--refresh/--dry-run` 等自动切换参数。
- **MCP 不再提供切号工具**：保留查号 / 推荐 / 额度 / 用量查询，删除 `agy_switch`，切号只能由人工在 CLI/Web UI 执行。
- **旧资格预检移除**：去掉 Web UI「检测资格」入口与基于内部接口的资格标记；旧账号库 / 额度缓存里的 `agy_eligible*` 字段在加载时丢弃，是否可用以官方 agy 实际运行结果为准。
- **保留**：多账号库、手动一键 `use`、`--best` 人工触发挑选、每账号官方额度、切号续接、备份/恢复、导入、
  并行实例、MCP 查询、Web UI 与桌面窗口；不改变「只换本机登录态、不反代、不共享」的产品边界。
- **兼容性**：旧账号库里的 `auto_switch*` 设置会被忽略，不再产生任何切换行为；旧版 `login_flows.json` 会被清理；
  已保存的额度缓存/用量数据可继续读取。**升级后不会自动切换账号，也不会在后台请求 Google。**
- **验证范围**：`./check.sh` 全量门禁（327 项测试，含官方 `/usage` 解析、登录流程、合规静态边界、切号/状态/备份回归）；
  隔离 HOME 下真实 `agy acp --login` 与 `agy -p /usage` 冒烟；本机升级与服务健康检查见发布记录。

### 1.5.1（品牌定名 `agykeep`、双旧名无感迁移）

> **版本说明**：这是兼容性修复/品牌迁移版本，按 patch 发布，功能没有变化。
> 旧命令、旧配置、旧服务、旧导出格式均兼容；唯一破坏性是 Python 模块路径（`agy_baton` → `agykeep`）变化。

- **正式定名 `agykeep`（账号管家）**：
  - 包名 `agykeep`、主命令 `agykeep`、`pyproject` 项目名与入口同步更新；`systemd` 单元 `agykeep-ui.service`、`launchd` 标签 `com.agykeep.ui`、桌面应用 `~/Applications/agykeep.app` / `agykeep.desktop`。
  - 品牌文案从「账号接力」收敛为「账号管家」：不改变「只换本机登录态、不反代、不中转、不共享账号」的产品边界。
- **同时兼容两代旧名**：
  - 命令兼容：`agy-baton` 与 `agy-switch` 均保留为 `agykeep` 启动器软链；`pyproject` 同时提供三个 console script。
  - 配置迁移：首次运行/升级优先使用 `~/.config/agykeep`，否则回退读取 `~/.config/agy-baton` 或 `~/.config/agy-switch`；`install.sh --upgrade` 会自动复制旧账号库到新目录并保留原目录。
  - 服务与桌面迁移：安装/升级时自动停用并清理 `agy-baton-ui` / `agy-switch-ui`、`com.agy-baton.ui` / `com.agy-switch.ui` 旧服务，统一接管为 `agykeep-ui` / `com.agykeep.ui`。
  - 环境变量与会话头：`AGYKEEP_*` 优先，回退 `AGY_BATON_*` / `AGY_SWITCH_*`；`X-Agykeep-Token` 优先，兼容 `X-Agy-Baton-Token` / `X-Agy-Switch-Token`。
  - 导出/恢复格式：新导出写 `"format": "agykeep"`，继续接受 `"agy-baton"` 与 `"agy-switch"` 旧包。
- **迁移与回滚加固**：
  - 账号库迁移改为选择较新的旧库、先写临时目录再原子落位；新目录存在但没有 `accounts.json` 时自动留档并重试，运行时空新目录不再遮住旧账号库。
  - 跨品牌首次升级保留旧启动器/旧服务备份，`--rollback` 可恢复旧品牌启动器与服务并移除 agykeep 新应用；同品牌升级则清理旧别名备份，避免回滚后别名错指旧品牌。
  - 服务健康检查增加版本校验，避免旧服务仍占用端口时被误判为升级成功；符号链接启动器（uv tool / pipx）会被拒绝覆盖并提示正确升级方式。
- **验证范围**：本地 `./check.sh` 全量门禁（372 项测试）与隔离安装/升级/回滚、真实本机 `./install.sh --upgrade` 冒烟；已推送 `master` 并发布 `v1.5.1` GitHub Release。

### 1.5.0（品牌升级 `agy-baton`、无感迁移与六图首页展示）

- **独立品牌升级 `agy-baton`（「接力棒」）**：
  - GitHub 仓库与包名从 `agy-switch` 正式更名为 `agy-baton`（`https://github.com/kamanager2012/agy-baton`、包名 `agy_baton`、主命令 `agy-baton`、`systemd` 单元 `agy-baton-ui.service`、`launchd` 标签 `com.agy-baton.ui`、桌面应用 `~/Applications/agy-baton.app` / `agy-baton.desktop`），彻底避开社区反向代理项目同名混淆，进一步凸显**「纯本机凭据接力、绝对零反代、零拦截、零共享」**产品边界。
- **零门槛无感兼容与自动迁移**：
  - 保留 `agy-switch` 命令兼容别名（CLI 脚本入口及 `~/.local/bin/agy-switch -> agy-baton` 软链）；环境变量支持 `AGY_BATON_*`（并回退读取 `AGY_SWITCH_*`）；HTTP 会话头支持 `X-Agy-Baton-Token`（并兼容 `X-Agy-Switch-Token`）；全状态导出/恢复格式升级为 `"format": "agy-baton"` 且继续兼容导入 `"agy-switch"` 导出包。
  - 若尚未初始化 `~/.config/agy-baton`，运行时 `_resolve_config_dir()` 与 `install.sh`（`migrate_legacy_config()`）自动将 `~/.config/agy-switch` 的账号库、备份与缓存稳妥迁移到 `~/.config/agy-baton`（保持 `0600` 权限）；`./install.sh --upgrade` 与 `agy-baton service install` 会自动停用并清理旧的 `agy-switch-ui.service` / `com.agy-switch.ui` 服务单元后无缝接管端口。
- **文档与演示物料升级（6 页双语截图 + 首页首屏展示）**：
  - `tools/screenshots.py` 新增第 6 张 `380×540` 速切小窗截图 `docs/screenshots/{zh,en}/mini.png`；`tools/social_preview.py` 同步升级为 `v1.5.0` 的 `agy-baton` 中英双语社交预览卡。
  - `README.md` / `README.en.md` 将多图 `## 界面预览` / `## Screenshots` 网格移至首页首屏 `dashboard.png` 正下方，完整展示仪表盘、账号、请求日志、用量统计、设置与速切小窗全部 6 张截图。

### 1.4.0（macOS 原生支持、跨平台服务管理、速切小窗与大号池体验）

- **纯本地 macOS 与原生 Linux 桌面完整支持**：
  - 钥匙串同步与读取支持 macOS `security -i`（通过 stdin 写入 `go-keyring-base64:` 编码凭据，绝不将秘密暴露到命令行参数 `argv`）、非 WSL Linux `secret-tool`（基于 D-Bus Secret Service 与 stdin 传入），以及测试隔离门禁 `AGYCRED=none`。
  - `/proc` 缺失环境（macOS 等）下全链路退避：运行进程探测（`_ps_agy_processes`）、tmux pane 归属（`tmux list-panes` + `ps` 进程树）、工作目录探测（`lsof -a -p <pid> -d cwd -Fn`）、argv 读取（`ps -p <pid> -o command=`）、并行实例启动时间（`ps -o lstart=`）与进程枚举；工作区匹配统一经 `os.path.realpath()` 规范化（兼容 `/tmp` -> `/private/tmp` 软链）。
  - 桌面体验对齐：macOS 原生支持 Terminal.app / iTerm2（经 `osascript` `on run argv` 传参防注入）、Notification Center 通知（`osascript`）、Chrome / Edge / Chromium / Brave `--app` 独立窗口，以及 `~/Applications/agy-switch.app` 捆绑包（Spotlight / Dock 可直接启动）；Linux `.desktop` 启动器新增 `[Desktop Action Mini]` 右键菜单；`agy remote-control` 状态探测在无 `systemctl` 环境下自动跳过 systemd 查询。
- **零门槛安装与跨平台服务 CLI**：
  - 新增 `agy-switch service <status|install|restart|uninstall>`（支持 `--port` / `--json`），自动识别并使用 Linux/WSL `systemd --user`（`~/.config/systemd/user/agy-switch-ui.service`）或 macOS `launchd`（`~/Library/LaunchAgents/com.agy-switch.ui.plist`，日志落盘至 `~/.config/agy-switch/logs/ui.log`）。
  - 重写 `install.sh` 兼容 macOS / Bash 3.2 与 BSD 工具链（`cp -pR`），新增 `--service`（保留 `--systemd` 兼容别名）、`--no-service` 与 `AGY_SWITCH_NO_SERVICE=1`；服务安装/升级/卸载统一委托 `agy-switch service`。支持通过 `uv tool install git+https://github.com/kamanager2012/agy-switch` 或 `pipx install` 零依赖安装，`detect_upgrade_hint()` 按安装来源自动提示 `uv tool upgrade` / `pipx upgrade` / `git pull && ./install.sh --upgrade`。
- **轻量速切小窗与大号池账号排序/分页**：
  - 新增 `agy-switch app --mini`（默认尺寸 `380,540`）与 `#/mini` / `?mini=1` 紧凑视图，顶栏新增「速切小窗 / Mini」入口；精简展示当前账号 Gemini/Claude 5H 额度条、「切到最优」、会话重开与候选账号一键切换。
  - 账号页工具栏 `⋯` 菜单新增排序预设（默认顺序 / 综合余量 / Gemini 5H / Claude 5H / 最近使用 / 邮箱 A–Z，持久化至 `localStorage.agy_accounts_sort`），列表模式支持点击表头升/降序切换，开启排序时自动禁用手工 `↑`/`↓` 调整按钮；筛选后账号超过 12 个自动启用分页（每页 12 条，可一键切换「全部显示 / 分页显示」）。
- **测试、CI 与文档收敛**：
  - GitHub Actions 矩阵扩展至 `ubuntu-22.04`（Python 3.9 / 3.12）与 `macos-latest`（Python 3.12），每路均跑 `ruff`、全量单元测试及隔离 `HOME` 下的 `install.sh --no-service` / `service status --json` / `app --install` / `--uninstall` 冒烟；重申**绝对不做反代/拦截/共享账号**红线，测试扩充至 371 项。

### 1.3.9（开源发布梳理与用量页布局微调）

- 用量统计布局与可读性：收紧「分模型 Token 吞吐」与柱状图间距（`clamp(2px,.35vw,5px)`）、补齐左右 `8px` 安全内边距、统一横轴刻度为 `10px` 常规字重，并为 `.legend-row` 补充自动换行与省略截断，消除 24 小时 / 近 30 天视图下的横向滚动条（Playwright 95 个卡片视图实测横向溢出为 0）。
- 英文界面细节补齐：补齐顶栏 `Antigravity Account Switcher` 标题、账号页 `Current` / `agy unavailable` 徽章、用量页时间区间按钮（`7d`～`360d`）与统计副标题、设置页会话/日志计数的英文本地化，并新增英文关键文案与防滚动条回归用例。
- 开源发布与社区治理：新增 `.github/ISSUE_TEMPLATE/`（防用户误贴 OAuth 凭据/真实邮箱，引导安全漏洞走私密报告），升级 `tools/social_preview.py` 同时生成中英双版 `1280×640` 社交预览卡，全面同步 `docs/launch/*`、`README*.md` CI 徽章与 `cc-switch` 致谢，并修复历史归档文档断链；测试增至 355 个。

### 1.3.8（二审收敛与细节优化）

- 状态事务与并发快照隔离：`store_txn()` 改为在文件锁内加载独立副本，仅在提交时通过 `save_store()` 落盘并发布进程内缓存，防止并发读线程看到未提交修改；`/api/state`、`/api/usage`、`/api/requests`、`/api/settings`、`/api/account/token`、`/api/export` 统一在锁内深拷贝快照后再处理。
- 前台 `watch` 与自动选号补齐：`agy-switch watch` 补齐 `auto_switch_quota` 新鲜缓存 5H 额度阈值兜底（与 `serve` 内置守夜对齐）；无明确模型族（双族均低或通用 429）时优先挑选双族均衡账号而非偏科账号，并透传 `family` 使族级优先级（`priority_gemini` / `priority_claude`）生效。
- Web UI 可读性、多语言保护与弹窗无障碍：当前账号已是综合最佳时仪表盘主推荐按钮禁用并显示「当前已是综合最佳 / Current is best overall」，移除按钮内低对比度的 `.muted` 样式；修正英文模式会话行 `steps · session` 本地化；为问候语姓名、会话标题、工作区路径、分组/标签及对话正文（`.mt`/`.mc`）补齐翻译豁免；所有弹窗补齐 `role="dialog" aria-modal="true"` 与 `Escape` 键关闭。
- 进程卫生、打包标准与 CI 供应链加固：`open_terminal()` 显式解析 `agy` 路径并用守护线程回收终端子进程退出码，避免长驻 `serve` 产生僵尸进程；`http_json()` 在 `HTTPError` 分支显式 `close()` 消除 `ResourceWarning`；新增零依赖标准 `pyproject.toml` 并在 `NOTICE.md` 补注 `cc-switch` 的 MIT 许可；清理 6 处重复字典键（`F601`），将 `check.sh` 与 CI 的 `ruff` 规则扩展至 `--select F,E9`（固定 `ruff==0.16.3`、锁定 GitHub Actions 完整 commit SHA、临时目录全部改用 `mktemp` 自动清理）。
- 测试增至 353 个：新增事务未提交隔离、均衡选号、族级优先级、`watch --once` 新鲜额度触发、无真实 `HOME` 沙盒终端启动与子进程回收、`HTTPError` 关闭及前端无障碍契约等 8 个回归用例。

### 1.3.7（稳定性优化）

- 修复 `agy_version()` 缓存失效只检查 `~/.local/bin/agy` 启动器 mtime 的问题：现在会解析启动器的 `exec` 实体（如 `~/.local/libexec/agy/agy`）并纳入 mtime 检查；只更新实体二进制时也会立即刷新版本缓存，不再等 6 小时 TTL。
- 安全默认：`/api/export` 默认只导出元数据（`creds=0`），显式 `creds=1` 才导出登录凭据；Web UI 的“导出账号库 / 导出所选”仍按确认框显式请求凭据，避免分享排障文件时误泄露。
- 账号 ID 校验下沉到统一写入边界：`upsert_live`、旧版导入、备份恢复和 `save_store` 都做校验；历史库中的不安全 ID 自动迁移为稳定安全 ID，并同步 `active`、`switch_log`、`last_switch`，迁移不会覆盖合法键或清空合法账号。
- 修复状态事务 `store_txn()` 异常时未回滚进程内缓存的问题：中途失败不再把未落盘的脏账号库留在缓存里；`/api/state` 改为锁内快照后渲染，避免并发写事务与读接口交错。
- 自动切号改为模型族感知：429 日志里的 `Individual` / `Third-party` 分别映射 Gemini / Claude，目标账号按对应族余量评分；双族额度兜底改为「任一模型族 5H 见底」触发，`overall` 推荐改为双族最短板排序，不再让单族 100%、另一族 0% 的偏科账号胜出。
- P1 安全/一致性：OAuth 回调页 HTML 转义并加 CSP；手动回调强制校验 `state`；tmux 的 pane / session 做格式校验、命令参数用 `shlex.quote`；修复仪表盘健康环把不可用账号算成正常、空模型明细显示 0%、导出取消仍下载等问题；i18n 不再用单字键替换用户正文，Antigravity-Manager 许可文案改为 CC BY-NC-SA 4.0。
- 终端打开增加 Linux 桌面回退（x-terminal-emulator / gnome-terminal / konsole / xfce4-terminal / xterm / alacritty / kitty / wezterm）；`file://` workspace URI 补 `unquote`。
- 测试：新增事务异常、模型族触发、OAuth 转义/state、tmux 引用、仪表盘/导出/i18n 契约、Linux 终端回退等回归，共 345 个。
- 安全纵深：HTTP 客户端只允许 Google 官方 HTTPS 域名并限制响应体大小；`/proc` 扫描只看当前 UID；`/api` 支持 HEAD 且拒绝非法 Content-Length；缓存/额度缓存/`.bak`/live 凭据备份统一收紧到 0600；外链只允许 HTTPS 并带 `noopener`。
- 推荐/选号稳健性：无法映射到已知模型族的 Ultra/新档位 bucketId 不再让 `--best`、MCP 或 `/api/state` 报 500；family 感知切换的周额度保留只检查目标族；429 族解析只认 `Individual quota` / `Third-party quota` 结构化短语；Google API 调用拒绝 3xx 重定向，userinfo 也走统一白名单与响应上限。

### 1.3.6（安全审计跟进）

- 修复导入账号 id / 会话 id 进入内联事件造成的 DOM XSS：导入时拒绝引号、反斜杠、尖括号和控制字符；前端新增 `jsArg` 做 JS 字面量 + HTML 属性双重编码；复制命令用 `shQuote` 做 POSIX shell 引用。
- 用量与请求日志缓存加上界：最多 600 个会话文件、每文件 2000 条事件；请求日志文件缓存 600；启动预热从 6 个窗口收敛为 1/7/30 天；请求日志解析前按 transcript mtime 跳过窗口外文件，避免会话多时每页重复解析旧文件。
- `agy` 版本探测缓存加 6 小时 TTL 与二进制 mtime 失效；损坏缓存、候选路径失败或写盘失败不再影响版本显示。
- 审计日志对 `token`/`authorization` 等秘密字段脱敏；账号复选框补 `aria-label`。
- 测试：用量测试改用临时缓存路径，不再污染真实 `~/.cache/agy-switch`；请求日志测试固定到当日中午，消除午夜边界偶发失败；新增 8 个审计跟进回归测试，共 317 个。

### 1.3.5（用量统计可读性优化）

- 「24 小时分布」从颜色热力块改为 24 根柱状图：柱高直接表示 token 用量，保留 0/6/12/18/23 时横向刻度，并显示峰值与合计。
- token / 成本趋势图加入极简 Y 轴和背景网格；30 天等长区间的横轴刻度自动抽稀，窄窗口下不再挤在一起或被裁切；图表宽度随容器自适应。
- 指标卡按 cc-switch 的信息层级重排为「估算成本（含缓存节省）、生成次数、Token 总量、缓存命中率」，去掉装饰性图标，突出数值和上下文。
- 13 周活跃点阵限制宽度，长区间不再出现超大色块；移动端范围选择器与刷新按钮不再被压扁。
- 测试增至 309；新增用量图表契约测试。

### 1.3.4（账号页统一完整的池视图）

- 移除账号页「模型 / 池」切换：模型模式只显示每个账号 2 条代表模型，信息不如池视图完整；账号少时切换没有实际决策价值。
- 卡片和列表现在统一显示每账号 2 族 × 2 窗口（5H + 周）共 4 条池额度条；不可用账号也按同一套池数据展示。
- 模型级额度明细仍保留在账号详情里，需要时再点开查看。
- 移除 `#/accounts?mode=model` / `?mode=pool` 深链切换支持。
- 测试保持 308；更新前端契约测试，确保账号卡片只使用完整池条。

### 1.3.3（账号页两种额度模式分离 + herdr 重启竞态修复）

- 账号页：
  - 「模型」模式只显示 2 条模型额度条，「池」模式只显示 4 条 5H/周池条，不再互相混入；不可用账号同样处理；模型数据暂未取到时显示「模型额度刷新中…」占位，不再拿池子数据冒充模型条。
  - 工具栏精简为一行：移除搜索框、分组/标签筛选和常驻档位 chip；「导出」「检测资格」收进右侧「⋯」；档位筛选只在非零档位超过 1 个时出现，零值状态 chip 自动隐藏。
  - 卡片和列表的最近使用时间改为单行显示。
- 重启 agy 会话：
  - 修复 herdr 原地重启竞态：等待 pane 回到 shell 且 herdr 释放旧 agent 状态后再调用 `agent start`，失败自动重试 3 次。
  - 「全部重启」不再把 herdr/tmux 中重启失败的 PID 当裸终端另开新窗口；失败会通过 API 和 UI 明确提示，裸终端仍按原逻辑新开窗口续接。
- 测试增至 308；新增 herdr 重启竞态/失败回退、模型/池模式隔离和工具栏契约用例。

### 1.3.2（生产失败链加固 + 账号页 5H/周进度条）

- 生产失败链加固（审计 S1–S8）：
  - 资格检测/额度刷新不再在全局账号库锁内做网络请求，资格标记回写到最新账号库。
  - 刷新凭据时按账号单飞，并识别其他进程已刷新/轮换的凭据，避免覆盖新 token、误判需重新登录或写入旧快照。
  - 额度缓存改为临时文件 + fsync + 原子替换，并发保存不会写坏 `quota_cache.json`。
  - 额度整体失败的退避计数恢复可达；403 与缓存命中不再误触发退避。
  - `/api/state`、`/api/usage` 仅在 live 凭据变化时落盘，4 秒轮询不再反复重写账号库。
  - 切号入口的网络预热移到锁外；agy 进程识别改为 basename/exe 精确匹配，避免误杀 `vim agy` 等进程。
  - 畸形 JSON 请求体返回 400，不再当作 `{}` 静默成功。
- 账号页：卡片和列表都显示 Gemini/Claude 的 5H + 周额度进度条；模型视图在模型条下保留这 4 条；不可用账号只要有额度数据也显示。英文界面同步。
- 测试增至 303；新增失败链、原子缓存、资格锁、状态轮询、畸形 JSON 等回归用例。

### 1.3.1（安装脚本与文档小修）

- `install.sh --help` 不再把脚本头部的 shell 代码行一起打印出来。
- 全新安装后的版本探测设置 `PYTHONDONTWRITEBYTECODE=1`，安装目录不再多出 `__pycache__`。
- 从 1.2.x 单文件安装迁移后执行 `--rollback` 时清理不再使用的应用目录，避免留下孤儿文件。
- `--sha256` 不再要求系统有 `sha256sum`（摘要由 Python 计算）。
- NOTICE 的英文摘要同步多文件包描述。

### 1.3.0（多文件包结构：`agy_switch/` + 启动器）

- 从单文件 `agy_switch.py` 重构为真正的多文件包：`agy_switch/`（`core` / `util` / `state` /
  `accounts` / `credentials` / `quota` / `switch` / `server` / `cli` / `watch` 等 29 个模块），
  Web UI 拆到 `agy_switch/web/`（`index.html` + `style.css` + 按功能拆分的 `js/*.js`，加载时按文件名拼接）。
- 安装布局升级：应用包装在 `~/.local/share/agy-switch/app`，`~/.local/bin/agy-switch` 变成轻量启动器；
  `install.sh` 支持应用目录原子替换、`app.bak` / 启动器备份、`--upgrade` 失败自动回滚、`--rollback`，
  并能从 1.2.x 的单文件安装平滑迁移（保留账户数据与可回滚的旧版本）。
- `--sha256` 改为校验 `agy_switch/` 发行树摘要：`python3 tools/release_digest.py` 得出摘要后传入。
- 兼容层：`import agy_switch as agy` 仍可按扁平命名空间读写属性，并转发到拥有该属性的子模块；
  现有测试与调用方无需改写。新代码请直接使用子模块。
- 前端拆分为 10 个 JS 文件；`./check.sh` 与 CI 改为逐文件 `node --check` + 拼接后整体检查，
  并检查包导入冒烟；测试仍为 286 个。
- 文档与发布物料同步：README / CONTRIBUTING / AGENTS 更新包结构与安装布局，截图与社交预览图重新生成。
- 运行行为、账号库格式、CLI 参数、Web UI 功能与 1.2.1 一致；不引入任何第三方运行时依赖。

### 1.2.1（指标口径与设置页依赖修正）

- 设置页：`额度阈值触发` 标明依赖——总开关「额度耗尽自动切号」关闭时显示「未生效」提示，
  开启总开关后提示自动消失；开关自身保存的值不会被重置。
- 请求日志成功率：会话日志只记录 `status=DONE` 的请求，失败请求不在样本里，成功率不可计算；
  原来写死的 `100%` 改为 `—`（含 tooltip 说明），不再把“没有失败样本”误读成“全部成功”。
- 调用统计成功率：明确为「生成成功率 = 生成调用 / (生成调用 + 生成失败)」，API 增加
  `gen_failed`、`success_rate_scope`、`success_rate_note`，不再让“失败 N 次”与“成功率 100%”无口径并排。
- 用量统计近 24 小时视图的 `files_parsed` 不再固定为 0，改为真实解析份数，并给出 `files_failed`。
- `/api/conversation?id=不存在` 返回 404（与其他资源错误一致）；设置坏值返回中文友好提示，
  不再透出 `could not convert string to float` 等原始异常。
- SECURITY：把“本机同用户进程不在隔离边界内（页面内嵌会话令牌、export 可导出明文凭据）”
  写入信任边界，明确不以防本机同用户进程为安全承诺。

### 1.2.0（公开正式发布：「不反代的安全 agy 换号器」）

- 公开正式发布：运行代码与 1.1.3 一致，变化集中在定位与文档。
- README 中英双语重写并重排：新增「为什么风险低」（官方换号器式做法、与反代 / 中转方案的对比、
  边界说明）、能力概览表、界面预览、最短安装路径与安装方式表、8 条常见问题；顶部改为居中
  Hero（release 徽章 + 锚点导航），GitHub 仓库简介同步更新。
- 新增 `docs/launch/` 发布物料：GitHub Release 公告（中英）、V2EX / 即刻 / X / Show HN 社区帖草稿、
  发布清单与统一宣传口径。
- 切号续接、额度、请求日志、自动切号等运行行为不变。

### 1.1.3（删除确认改成贴着按钮的弹层）

- 删除账号原来用浏览器原生 `confirm()`：弹窗位置由浏览器决定，跟被点的卡片/按钮完全脱节。
  现在改为应用内确认弹层，**贴着触发按钮弹出**（右上角垃圾桶 / 列表行 / 「删除所选」按钮），
  带指向按钮的小箭头；空间不够时自动翻到按钮上方，并始终夹在视口内。
- 默认焦点在「取消」，Esc、点空白区域都可取消；确认按钮红色强调；中英文、深浅色、
  卡片/列表/批量删除、430–1500px 宽度均验证。
- 列表模式、批量删除同样走新弹层；账号删除接口和二次确认语义不变。

### 1.1.2（账号卡片：删除按钮移到右上角）

- 卡片模式每张卡底部原来塞了 8 个图标按钮（详情/刷新/停用/切换/复制/上移/下移/删除），
  288px 宽的卡片放不下，图标行溢出到卡片外，「删除」还紧贴「下移」，容易误点。
- 现在「删除」独立到卡片右上角：默认低透明度，鼠标悬停/键盘聚焦时变红高亮，点击仍需二次确认；
  底部只留常用操作，并允许自动换行（窄卡片时图标行落到第二行，不再溢出）。
- 列表模式的删除按钮保持原位；中英文、深浅色、430–1500px 宽度均验证无溢出。

### 1.1.1（修复系统服务下「重启会话」看不到目录/对话）

- 1.1.0 的会话选择器在 systemd 用户服务里运行时，运行中的会话显示「未知目录」，也推断不出对话：
  服务单元带了 `PrivateTmp=yes`，私有 /tmp 挂载命名空间会让 `readlink /proc/<别的进程>/cwd`
  返回 EACCES（普通 shell 不受影响），tmux 在 /tmp 的 socket 同样不可见。现在从服务单元移除
  `PrivateTmp`（保留 `NoNewPrivileges` / `MemoryMax`），升级后自动重写单元并重启。
- 同时补了不依赖 /proc 的兜底：herdr 会话的工作目录直接取 `herdr agent list` 的 `cwd`，
  tmux 会话用 `tmux display-message '#{pane_current_path}'`，裸终端才回落到 /proc；
  重启时的「按目录找对话」也走同样的兜底，避免服务模式下退化成全局 `--continue`。
- 新增 `/api/agy/sessions` 的 cwd 兜底与 restart 目标选择单测；测试 274 → 280。

### 1.1.0（会话选择器 / 请求归属 / 兼容降级 / 更新检查）

- **重启会话选择器**：点「重启 agy 会话」不再直接确认，而是先列出正在运行的会话（herdr pane /
  tmux pane / 裸终端，带工作目录、推断的对话、pid），可以只重启勾选的窗口（后端 `/api/agy/restart`
  支持 `targets`）；下方可搜索历史会话并「新窗口续接」——按 `agy --conversation <ID>` 打开，
  自动 cd 回该会话记录的工作区，使用切换后的新账号。
- **请求日志「账号」列（估算）**：切号时追加 `switch_log` 时间线（`{ts,id,email}`，最多 5000 条），
  请求行按「时间戳之前最近一次切号」归属账号；新增账号筛选、列开关（默认关闭）、详情抽屉里的
  「账号（估算）」。会话日志本身没有账号字段，在别处重新登录 agy 的切换无法归属，界面和说明都标了估算。
- **兼容性降级**：单份会话文件/数据库格式变化或损坏时跳过并计数，不再可能让整个请求日志或用量页失败
  （请求日志顶部提示有多少文件被跳过）；补了坏 sqlite、坏 transcript、schema 漂移、8 元组事件等回归测试。
- **更新检查与断连提示**：`/api/update/check` 改走 GitHub Releases API（6 小时缓存，失败回退
  `git ls-remote`），设置→关于里显示最新版本和 Release 链接；Web UI 启动后每天自动检查一次并给
  设置页签加小圆点（只提示，不自动升级）。本地服务断开时出现「正在重试」浮动条，5 秒自动重连；
  页面脚本/未处理 Promise 异常会 toast 提示而不是静默。
- **测试**：248 → 274，新增账号归属、兼容性降级、更新检查三组用例；全部通过（`./check.sh`）。

### 1.0.6（账号卡「本周剩余额度」改用深色字）

- 账号卡片里的 `≈ $x · ¥y · ≈n tok` 原来在浅色主题是亮青色字（#67e8f9）压淡青底，对比度不够；
  现在浅色主题用深青色（#0e7490），深色主题改用更亮的 #a5f3fc，两套都按可读性取色。

### 1.0.5（修复用量页 24 小时视图 500）

- 修 `/api/usage?hours=24` 一直 500 的 bug：会话用量事件元组在解析器里是「6 个统计字段 +
  总耗时 + 首字」8 项，逐小时聚合那里还按 7 项解包，抛出
  `ValueError: too many values to unpack (expected 7, got 8)`，页面显示「加载失败：内部错误」。
  两处消费事件的地方都改成按长度取前 6 项，以后再追加字段不会再炸。
- 单测的事件夹具改成和真实解析器一致的 8 元组（原夹具用 7 元组，把这个 bug 盖住了）；
  真机数据验证：24 小时 554 次、7 天 4,396 次，聚合正常。

### 1.0.4（请求日志补齐详情与状态码，前端整体视觉整理）

- 请求日志补上 cc-switch 有的最后几样：点一行弹出「请求详情」（基本信息 / Tokens / 成本拆分 /
  性能，含请求 ID `agy:<会话>:<步>` 和「打开会话」按钮）、状态码列（会话日志行按 200 记录，
  默认隐藏）、状态码筛选、以及「显示的列」开关（勾选结果记在本地，时间列锁死）。
- 性能那一块直接用原生库的毫秒首字 / 流式耗时，不再只是表格里一个数。
- 前端整体过了一轮视觉：重做主题变量（修掉深浅两套里失效的语义色自引用、提高暗色对比度）、
  卡片 / 按钮 / 表格悬停与焦点态统一，请求日志页换成页签 + 工具栏 + 分组列分隔 + 骨架屏 +
  抽屉式详情；中英双语截图同步更新（总计 257 个测试）。

### 1.0.3（请求日志：按 cc-switch 用量页重做逐请求账本）

- 「请求日志」页按 cc-switch 用量页的形态重做：顶部「请求日志 / 供应商 / 模型」三个页签（带计数），
  请求日志页签是逐请求表，列：时间 / 应用 / 供应商 / 模型 / 成本 / 新增输入 / 输出 / 缓存命中 /
  缓存写入 / 命中率 / 速度 / 首字 / 总耗时；点一行回到该会话。供应商 / 模型页签是各自汇总。
- 数据源换成和 cc-switch 的 agy 导入同源的两处本地记录：
  - `brain/<会话>/.system_generated/logs/transcript_full.jsonl`：`input_tokens`（新增输入，不含缓存）、
    `cache_read_tokens`（缓存命中）、`output_tokens`、`created_at`；
  - `conversations/<会话>.db`：`steps.metadata` 字段 20 引用 `gen_metadata`，字段 11 / 12 是
    `google.protobuf.Duration` 的毫秒级首字 / 流式耗时，字段 19 / 21 是模型 id / 显示名。
  首字和总耗时不再用「上一条日志落盘」的时间戳差值猜，而是原生记录里的精确毫秒（展示仍按
  cc-switch 的会话日志口径标 ≈：不是代理实测）。
- 展示口径对齐 cc-switch：今天只显示时刻、跨天显示 `MM-DD HH:MM`；token 上万压成 K/M
  （不足 1 万带千分位）；命中率向下取一位小数（只有真 100% 才写 100%）；缓存写入 agy 不记录显示 —；
  速度只估输出 ≥ 200 token 且耗时 ≥ 1 秒的请求；成本按公开价目表折算，不是官方账单。
- 撤掉 1.0.2 里放进用量页「明细」的逐请求表——同一份数据不做两个完整组件，用量页恢复原样。
- 文档、NOTICE（注明参考 cc-switch 的 `session_usage_agy`）、中英文案与截图同步；
  请求日志单测按新数据源重写（总计 256）。

### 1.0.2（修正 1.0.1：请求日志恢复逐条调用，指标移入用量页）

- 修正 1.0.1 的误改：**请求日志页恢复为逐条调用审计**——数据源仍是 agy 运行日志，
  列：时间 / 账号 / 类型 / 模型 / 状态 / 会话 / session，保留账号、类型（仅看失败）、天数筛选与分页；
  本次只把原「调用记录」改名「请求日志 / Request Logs」，旧 `#/calls` 自动跳到 `#/requests`。
- 1.0.1 里新增的逐请求 token / 成本 / 缓存 / 首字 / 耗时指标改为放进
  **用量统计 → 明细 → 逐请求明细**：时间 / 模型 / 成本 / 新增输入 / 输出 / 缓存命中 / 缓存写入 /
  命中率 / 速度 / 首字 / 总耗时；默认最近 30 条、可展开到窗口内 600 条，随用量窗口联动。
- 时间口径来自会话库 `steps`：首字 ≈ 上一条落盘到本条创建的间隔（含客户端组装，偏高，上界），
  总耗时 ≈ 创建到落盘，速度 ≈ 输出 ÷ 总耗时（含首字等待，偏低）；页内标注 ≈ 与口径，
  缓存写入 agy 不记录显示 —，成本按公开价目表折算。
- 文档与截图同步：请求日志页仍是调用列表，用量页明细多一张逐请求表。
- 测试改为覆盖会话库步骤时间戳解析（总计 251）。

### 1.0.1（调用记录重做为请求日志）

> 注：此版本误将请求日志页改成会话库逐请求账本，已被 1.0.2 修正（页面恢复逐条调用，指标移入用量页）。


- Web UI 导航与页面里的「调用记录」全部改为「请求日志 / Request Logs」；旧 `#/calls` 链接自动
  跳到 `#/requests`，仪表盘与用量页入口同步更新。
- 请求日志改为真正的逐请求账本：数据来自 agy 会话库（`gen_metadata` + `steps`），每个模型请求一行，
  列为 时间 / 应用 / 供应商 / 模型 / 成本 / 新增输入 / 输出 / 缓存命中 / 缓存写入 / 命中率 /
  速度 / 首字 / 总耗时；支持模型与时间范围筛选、分页，点任意行打开会话阅读器。
- 时间来自 `steps` 元数据（字段 1 = 创建、6 = 流结束、7/8/32 = 落盘）：首字 ≈ 上一条落盘到本条创建的
  间隔（含客户端组装，偏高），总耗时 ≈ 创建到落盘，速度 ≈ 输出 ÷ 总耗时（含首字等待，偏低）；
  页面与文档均标注 ≈ 和口径。缓存写入 agy 不记录，显示 —；成本按公开价目表折算，非官方账单。
- 旧的 cli 日志解析调用记录不再作为页面数据源，继续用于账号归属 / 失败诊断与仪表盘统计。
- `tools/demo_env.py` 的合成会话库补充步骤时间戳与 `last_step_index`，文档截图仍全部使用假数据。
- 新增 4 个请求日志单元测试（总计 252）。

### 1.0.0（首个公开发布：文档与仓库整理）

- 文档重写为双语：`README.md`（中文）/ `README.en.md`（English），覆盖安装、CLI 参考、Web UI、
  切号与续接原理、自动切号、数据布局、安全模型、限制与排错、开发测试。
- 新增 `CONTRIBUTING.md`、`SECURITY.md`（中英双语）与 `docs/README.md` 文档索引。
- 版本历史从 README 拆到 `CHANGELOG.md`；早期逆向记录移入 `docs/archive/`。
- 仓库结构整理：设计文档 → `docs/design/`，审计 → `docs/audit/`，截图 → `docs/screenshots/{zh,en}/`。
- 文档截图全部改用合成假数据重新生成（`tools/demo_env.py` + `tools/screenshots.py`），不再包含真实账号。
- 文档补充**桌面客户端**用法：`agy-switch app`（独立应用窗口）、`app --install`
  （Windows 桌面 / 开始菜单快捷方式 + WSL 应用菜单启动器）、`--browser/--size/--port` 参数。
- 修复英文界面残留中文的几处动态文案（额度徽标、模型清单、跳过账号提示、续接提示）。
- 本地门禁继续为 `./check.sh`（语法 / lint / 248 个测试）。

### 0.24.15（合流 + same-site 修复）

- 以 0.24.4–0.24.14 那条线（英文国际化、账号组织、并行实例、自动切号策略、用量图表、导入安全、状态迁移、可访问性）为基础合流。
- 补回 0.24.3 的 same-site 修复：从 DSH 面板等其它本地页面点链接进 UI 时，页面导航放行 `Sec-Fetch-Site: same-site`；API 仍只允许 `same-origin/none`。
- 版本号超过 0.24.14，避免与旧 0.24.3 撞号；新增 3 条 same-site 断言（总计 248 个测试，全部通过）。

### 0.24.14（英文国际化）

- Web UI 支持中文/英文即时切换，覆盖导航、账号、用量、调用记录、设置、弹窗、提示与空状态。
- 语言偏好持久化到设置；CLI 支持 `--lang zh|en`，优先级为命令行参数 → 保存设置 → 中文。
- 常用 CLI 帮助、状态行、切换结果、额度与时间表达补充英文。
- 新增 6 个国际化回归测试（总计 248）。

### 0.24.13（账号组织、并行实例与生产加固）

- 账号新增分组、标签、手动排序与分组/标签筛选；支持批量刷新所选账号，全状态迁移保留组织元数据。
- 新增并行实例管理：列表、状态、后台启动、精确停止、共享配置克隆；CLI 与本地 API/UI 同步提供。
- 移除远程绑定开关，服务只允许回环地址；HTTP 增加连接超时与并发队列，健康检查暴露实例状态。
- 新增 18 个回归测试（总计 242）。

### 0.24.12（自动切号与性能统计边界修复）

- 忙碌期间的日志 429 触发会保留到空闲后重试，不再因日志偏移推进而丢失。
- 轮换策略覆盖全部候选账号；日志缺失或无法确认空闲时拒绝自动切号。
- 小时性能分位只统计所选时间窗口；修正耗时为上限、TPS 为下限的说明。
- 新增 3 个回归测试（总计 227）。

### 0.24.11（策略、额度价值与性能分位）

- 自动切号新增阈值、冷却、连切上限、周额度保留、空闲保护、最佳余量/优先级/轮换策略，设置页可直接调整。
- 账号卡与详情展示周额度估值（USD/CNY/token 等值），价格表带版本与估算时间，不联网抓价。
- 用量明细新增模型级 p50/p95 TPS 与估算耗时，基于现有本地生成事件聚合。
- 新增 9 个回归测试（总计 224）。

### 0.24.10（长周期图表压缩展示）

- 12 个月等按月趋势不再横向滚动，月份柱在卡片内自动均分。
- 活跃点阵单元格按周数自适应缩放，保留全部日期数据且不撑宽页面。
- 更新 1 个响应式图表契约测试（总计 215）。

### 0.24.9（用量日期切换提速）

- 修复事件明细从磁盘缓存恢复后不写回内存缓存的问题，避免每次切换日期都重复解析全部会话库。
- 明细按文件更新时间从新到旧处理，凑够所需事件即停止；总数仍使用聚合结果。
- 服务启动后后台预热 1/7/30/90/180/360 天常用范围，首次切换也直接命中缓存。
- 新增 2 个缓存回归测试（总计 215）。

### 0.24.8（用量统计范围语义）

- 只有“今日”范围显示“今日 Token”和“今日成本”；其他范围只展示区间指标，不再混入今日数据。
- 新增 1 个回归测试（总计 213）。

### 0.24.7（长周期用量按月汇总）

- 超过 30 天后 token、成本和分模型趋势改为按月聚合，避免按天铺开撑宽页面。
- 每日明细收缩为活跃点阵，近 90 天显示 13 周视图，更长周期保留完整点阵并可在容器内滚动。
- 新增 1 个回归测试（总计 212）。

### 0.24.6（导入安全加固）

- 加固完整覆盖：拒绝身份冲突、重复账号、无法识别的部分覆盖和非布尔 overwrite，并恢复 last_switch 状态。
- 新增 4 个回归测试（总计 211）。

### 0.24.5（全状态账号库迁移）

- 导出改为版本化全状态格式，保留备注、优先级、停用状态、账号顺序、设置和当前活跃账号；不含凭据模式不泄露 token。
- 新增「完整恢复」入口，支持合并/完整覆盖、同号更新选项和导入前检查；完整覆盖必须含凭据，避免误删本地账号。
- 修复导出读取 `label` 但实际存储 `custom_label` 导致备注丢失的问题。
- 新增 10 个迁移与前端契约测试（总计 207）。

### 0.24.4（前端交互与可访问性优化）

- 账号列表「全选」只作用于当前筛选结果，并在筛选变化时清理不可见选择，避免误删隐藏账号。
- 账号搜索保留焦点与光标位置；卡片/列表主操作改为可见的「切换」按钮，移除无效的整卡点击逻辑。
- 宽表格改为容器内横向滚动，用量统计卡片在窄屏自动两列；调用记录和用量页补充加载与重试反馈。
- 设置开关改为原生按钮，支持键盘操作、`role="switch"` 和 `aria-checked`；空账号库与无匹配结果分开提示。
- 新增 5 个前端契约测试（总计 197）。

### 0.24.3（全部历史缓存修复）

- 修复「全部历史」用量查询把聚合结果写进日期跨度键的问题：现在独立使用 `0` 缓存键，
  120 秒内重复打开全部历史不再重复扫描会话库，也不会污染同天数的普通查询。
- 新增 2 个缓存回归测试（总计 192）。

### 0.24.2（解析信号区分空会话）

- 用量解析统计区分「空会话」（合法但没有生成记录）与真正的「解析失败」：281 个会话库里
  50 个空会话不再被误报为失败，`/api/health` 与 `doctor` 增加 `files_empty` 字段。
- 新增 1 个回归测试（总计 190）。

### 0.24.1（续接匹配优先级）

- 项目匹配改为「精确工作区 > 更具体的上级目录 > 更新时间」：HOME/根目录这类宽泛工作区不再兜底，
  没有匹配就让 agy 走 `--continue`，避免按项目选对话时张冠李戴。
- 实测：同一台机器上 `deepseek-project` / `agy-switch` / `agy-project` 分别命中各自的最近会话。
- 新增 2 个匹配优先级测试（总计 189）。

### 0.24.0（生产级审计后的加固）

- **多窗口续接不再靠猜**：切号/重启会话时按 pane 的 cwd 匹配会话库里的项目路径，取该项目最近一次会话，
  重启时传 `--conversation <ID>`；匹配不到才回退 `--continue`。多项目多窗口不会续错对话；裸终端新窗口也带上原 cwd。
- **自动切号新增「额度阈值触发」**：不再只依赖日志里的 429——5H 额度见底而周额度还有余量时也自动切，
  与日志触发共用冷却/连切上限；设置页可单独关闭。
- **额度刷新失败退避**：连续失败按 30s→5min 指数退避，`/api/health` 暴露失败次数/下次重试/最近错误，不再随 UI 轮询反复打接口。
- **切换后异步自检**：切号完成即用新凭据跑一次 `agy models`，失败才弹提示（不阻塞切换响应）。
- **解析漂移可观测**：用量解析的「成功/失败份数」进 `/api/health` 与 `agy-switch doctor`，agy 升级改 schema 时能立刻发现。
- **备份保留策略**：数据备份只留最近 10 个 tar.gz（token 备份仍留 20 个），`backups/` 不再无限增长。
- **导出可选脱敏**：导出时可选「不含凭据」，便于分享排障。
- **安全响应头**：补 `Content-Security-Policy`、`Permissions-Policy`（页面内联脚本需保留 `'unsafe-inline'`）。
- `doctor` 增加用量解析、数据备份、额度刷新三项自检；新增 18 个回归测试（总计 187）。

### 0.23.7（修复仪表盘「对话续接」区块）

- 0.23.6 删除重复区块时误删了 `dashConvSection()`，仪表盘报 `dashConvSection is not defined`。
  已恢复该函数；仪表盘保留「对话续接」（切号不丢历史）这一本工具独有区块。

### 0.23.6（按竞品 IA 去重）

- 对照 Antigravity-Manager / Antigravity Manager 的页面分工：仪表盘只做决策（当前号 + 推荐 + 概览链接），
  账号页只做资产（全量账号 + 额度 + 操作），用量页只做账本，调用记录只做审计。
- 仪表盘移除「近 7 天调用」图与「用量与成本」卡（与调用记录/用量页重复），改为四个入口链接。
- 用量页移除「订阅额度」「请求日志」「账号调用」三块（分别归账号页与调用记录），明细页只留模型与项目。
- 账号详情移除「今日 / 7 天调用」「7 天失败」，只保留「最近调用」；次数统一去调用记录筛选。

### 0.23.5（请求日志默认收 30 条）

- 明细页的请求日志默认只展示最近 30 条，底部「显示全部 N 条」可展开；明细页高度从 ~6900px 降到 ~2500px。
- 0.23.3 的页签本身不变，只是让「明细」也保持在两三屏内。

### 0.23.4（修复页签版本语法错误 + 检查脚本漏检）

- 修复 0.23.3 中明细分组少一个右括号导致整页 JS 不执行的问题。
- `check.sh` 的 JS 语法检查原来只匹配 `<script>`，漏掉了带属性的主脚本块；改为 `<script[^>]*>`，
  这类错误以后会在本地就被拦下。

### 0.23.3（用量统计拆成「概览 / 明细」两页）

- 用量统计页顶部加页签：**概览**（指标卡、按日/成本柱状、24h 热力、13 周点阵）与
  **明细**（模型明细、项目排行、请求日志、订阅额度、账号调用）。
- 整页高度从 ~7500px 降到 概览 ~2600px / 明细 ~2200px，首屏只留每天要看的东西。
- 纯前端改动，切换页签不重新请求（复用已加载数据）。

### 0.23.2（活跃点阵说明更新）

- 点阵卡片底部提示从「首次约 7 秒」更新为「首次约 1 秒，之后走磁盘缓存」，
  与 0.23.0 的缓存行为一致。

### 0.23.1（项目归因 + Markdown 导出）

- token 账本新增**项目排行**：从 `trajectory_metadata_blob` 解析工作区路径（279/281 个会话有值），
  按项目聚合 token、生成次数与估算成本；Web UI 与 CLI 都可见。
- `agy-switch usage --md [文件]` 导出 Markdown 账本（总计、模型、项目、按天），不写路径则输出到 stdout。
- 新增 `tests/test_usage_projects.py`（5 例：路径提取、多轨迹取众数、百分号解码、项目聚合、Markdown 结构）。

### 0.23.0（statusLine + 用量磁盘缓存）

- 新增 `agy-switch statusline [--json] [--color]`：单行输出当前号 / 最紧额度 / 今日 token 与花费 /
  自动切号开关，可直接接 agy 的 `statusLine`。
- 新增 token 用量磁盘缓存：按天聚合落到 `~/.cache/agy-switch/usage-cache.json`，未变化的会话库
  不再重复解析；`statusline` 冷启动 0.62s → 热调用 0.13s。
- 缓存不含逐请求明细（控制体积），明细页按需重解析；`serve` 启动时后台预热。
- 新增 `tests/test_statusline.py`（5 例：单行格式、无账号、JSON、缓存写回/读回/清理、最紧额度选择）。

### 0.22.5（自动切号不再弹新终端 + 真切换端到端 + 观察期采样器）

- **修复**：`auto_switch_react` 重启会话时曾用默认 `respawn_bare=True`，在没有 tmux/herdr 会话的机器上
  会替用户弹出新的终端窗口。现在只重启已存在的 pane，绝不新开。
- 新增 `tests/test_watch_switch_e2e.py`：在 rootless PID 命名空间里跑真实 `watch` 子进程，
  真实完成「日志 429 → 切号 → 写 live 凭据」，断言 `active`/`last_switch`/`_switch_verified`；
  宿主进程与真实凭据完全隔离。新增 1 个断言测试覆盖 `respawn_bare=False`。
- 新增 `tools/soak.py`：每 60s 采样 `/api/health` 到 JSONL，用于观察期长跑（不依赖仓库模块）。

### 0.22.4（watch 端到端：真实子进程 + 真实日志）

- 新增 `tests/test_watch_e2e.py`：起一个真实的 `agy-switch watch` 子进程（沙盒账号库/日志/凭据），
  往日志里追加 429，断言它真的检测到并给出 `would-switch` 到备用账号。
- 用 `--dry-run` 跑，断言账号库 `active` 未被改动——既验证链路，又不碰真实凭据与进程。

### 0.22.3（畸形输入加固：手改坏账号库不再崩）

- `load_store` 收敛脏数据：非 dict 的账号条目丢弃、`id` 缺失补键名、坏 `credential`/`token` 中和、
  `active`/`settings`/`last_switch` 形状校验；丢弃时计数进 `/api/health` 的 `errors`。
- `_flat_buckets` / `quota_week_value` / `credential_refresh_token` 对畸形额度与凭据不抛异常。
- 新增 `tests/test_malformed_inputs.py`（8 例：坏账号条目、坏 token、坏额度结构、None 凭据）。

### 0.22.2（钥匙串核对：写进去的凭据要读回来验一遍）

- 切换时除了核对 live 文件，还会读回系统钥匙串比对 refresh_token：
  - 一致 → 明细里显示「钥匙串 核对 ✓」；
  - 不一致 → 记一条警告（`_switch_warning`），提示文件已核对通过、agy 读文件不受影响；
  - 没装 `agycred` 或读不到 → 显示「跳过」，不误报。
- 新增 2 个测试（无工具时跳过、不一致时告警），且测试不会碰真实钥匙串。

### 0.22.1（可观测性：请求延迟分位进 health）

- `/api/health` 增加 `http`：请求总数、按状态码分布、延迟 p50/p95/max（最近 500 个样本）。
- 守夜线程的状态（`last_tick` / `action`）也进 `http.watch`，能看出它活着、有没有动手。
- 新增 `tests/test_metrics.py`（3 例：计数与延迟、分位、health 字段）。

### 0.22.0（周额度折价：本周剩余 ≈ $X）

- 账号详情新增「本周剩余额度 ≈ $X」：按订阅月费折算（Pro $20 / Ultra $250），取 Gemini 与 Claude
  两个周额度里**更紧的那个**——真正限制你的是它。
- 明确标注「按订阅价折算，非官方计价」，不认识的套餐不做折算（避免拍脑袋数字）。
- 新增 `tests/test_quota_value.py`（4 例：取更紧的周额度、Ultra 价格、未知套餐、无周额度）。

### 0.21.2（对账兜底：凭据没身份时用 userinfo 认一次）

- live 凭据缺 `id_token`、`refresh_token` 又被轮换过时，`reconcile_live` 用 userinfo 探一次邮箱/sub，
  仍能判断「是不是被旧会话写回」并自动纠正。
- 每个切换周期最多探一次（6s 超时），失败只计数、不影响状态渲染。
- 新增 2 个测试：轮换场景识别成功、同一周期不重复联网探测。

### 0.21.1（守夜内置进服务，设置页可开关）

- `serve` 增加后台守夜线程：设置页打开「额度耗尽自动切号」后常驻，关掉立即停手。
- 守夜始终推进日志偏移（关闭期间的历史 429 不会在开启瞬间触发切号）。
- 设置页「账号设置」新增开关 `auto_switch`（默认关）。
- 自动切换前把续期放到全局锁外，避免又出现「锁内等网络」。
- 新增 2 个测试（关闭时只推进偏移、开启时才反应）。

### 0.21.0（额度守夜：`watch` 自动切号）

- 新增 `agy-switch watch`：盯 agy 日志新增行，`RESOURCE_EXHAUSTED (code 429)` 时自动切到余量最多的号。
- 只重启 tmux / herdr 会话（原窗口 `agy -c` 续接）；裸终端里正在跑的 agy 不替用户杀。
- 安全闸：默认冷却 600s、最多连切 3 次，支持 `--dry-run` 预览与 `--once` 单轮调试。
- 新增 7 个测试（日志只读新行、跳过当前号、冷却、连切上限、dry-run 不动凭据）。

### 0.20.5（本地自检脚本：CI 不可用时的等价检查）

- 新增 `./check.sh`：Python/install.sh/内联 JS 语法 + ruff 高信号规则 + 全部单元测试，一条命令等价 CI。
- GitHub Actions 目前因账号计费问题**无法启动**（job 未开始，非代码问题）；脚本是本地兜底，CI 正常后仍会跑同一套检查。
- 仓库内附 `.githooks/pre-push`：启用一次 `git config core.hooksPath .githooks`，之后每次 push 前自动跑 `check.sh`
  （紧急可 `git push --no-verify`）。

### 0.20.4（主链路 e2e：用假 agy 验证「切号 → 续接」）

- 新增 `tests/test_e2e_switch.py`（4 例，不联网、不需要真 agy）：
  - 切号后下一个 agy 进程读到的是新账号，`-c` 续接参数原样传递；
  - `run` 隔离运行使用目标账号的 profile，且不碰 live 凭据；
  - 切换后的启动计划（交互默认 `--continue`、`--switch-only` 不拉起、`--restart` 不重复开）；
  - `_resume_args` 保留 `--dangerously-skip-permissions` 等原参数，替换旧续接参数。
- 主链路从「单元桩」升级到「真实子进程读凭据文件」，覆盖切号这个核心动作的最终效果。

### 0.20.3（可观测性与边界：不再静默失败）

- 请求体超过 1MB 返回 **413**（原来静默截断成 `{}`，客户端误以为成功）。
- HTTP 500/异常写入 journal（`http_error`，含 method/path/异常摘要），并计数进 `/api/health` 的 `errors`。
- 额度刷新、通知、对账、账号库读取的异常不再 `except: pass`，统一 `_note_error`：stderr 一行 + 计数可见。
- MCP `agy_switch` 增加 5 秒幂等窗：同一目标重复 confirm 复用上次结果，并写 `mcp_switch` 审计。
- 新增 `tests/test_http_limits.py`（4 例：413、正常体解析、health 错误计数、MCP 幂等）。

### 0.20.2（切号自愈：旧会话写回时自动纠正）

- 每次切换记录「切换前账号」（`last_switch.prev_id`）。
- 服务端在渲染状态时做轻量对账（20s 节流）：若 live 凭据又变回**切换前那个账号**、且距切换不足 15 分钟，
  自动把凭据改回当前账号，记 journal 并通知一次。
- 只在「被旧 agy 会话撤销」这一种情况下动手；用户手动登录第三个账号不会被干预。
- 新增 `tests/test_reconcile.py`（4 例：正常纠正、第三方账号不动、过期不纠、prev_id 落盘）。

### 0.20.1（审计修复：不再丢账号、不再锁着等网络）

- 额度刷新不再整份写回账号库：只通过事务合并 `agy_eligible` 等字段，避免覆盖另一个进程刚新增/修改的账号。
  修复前隔离复现过「并发新增账号被静默覆盖」。
- `use` / 智能选号 / `/api/switch` 把「续期」和「拉额度」移到全局文件锁之外，续期单独 12s 超时；
  Google 变慢时不再把所有 CLI/UI 写操作一起卡住（修复前锁内网络最长 25s）。
- CI 增加内联 JS 语法检查与 ruff 高信号规则；顺手清掉 5 处未使用导入/变量。
- 新增 `tests/test_consistency.py`（4 例：事务合并不丢号、persist=False 不落盘、预热只对将过期 token 联网）。

### 0.20.0（MCP 控制面）

- 新增 `agy-switch mcp`：stdio JSON-RPC，6 个工具（status/accounts/recommend/quota/switch/usage），
  给 Claude Code / Codex / DSH 这类编排器在启动 agy 前查号、挑号、切号。
- `agy_switch` 默认只返回预览，`confirm: true` 才落盘；`restart` 默认 false，不打断正在跑的 agy。
- 只做账号调度，不接收 prompt、不返回模型输出、不代理任何请求（红线不变）。
- 额度缓存落盘 `~/.config/agy-switch/quota_cache.json`（0600），MCP/CLI 进程可直接复用。
- 新增 `tests/test_mcp.py`（5 例）。

### 0.19.1（仪表盘推荐改用后端口径）

- 「最佳账号推荐 / 一键切换最佳」原来在前端只比 5H 余量，和后端 `recommend_account`（5H+周额度取小、带优先级）口径不一致；
  现在优先用后端推荐结果，拿不到再退回前端粗排。三处入口（CLI `--best`、账号页「智能选号」、仪表盘按钮）统一。

### 0.19.0（配额详情：优先级 + 完整模型额度）

- 账号详情新增「配额详情」区：GCP Project ID、默认 / Gemini / Claude 三级优先级（1–100，数字越小越优先，族级留空跟随默认）。
- 优先级参与「最佳账号推荐」：余量按 10 个百分点分档，同档内优先级小的胜出，最后才比精确余量。
- 模型级额度从「只显示前 8 个」改成完整列表（可滚动），每条带重置倒计时，绝对值放 tooltip。
- 保存走 `/api/account/update`，越界值直接拒绝；新增 `tests/test_priority.py`（5 例）。

### 0.18.2（紧凑显示耗尽时间）

- 卡片上的 badge 改成 `≈2h12m`，避免「后耗尽」折行把邮箱挤掉；完整说明放在 tooltip。

### 0.18.1（把耗尽提示挂到账号卡上）

- 原来只写进 tooltip，看不到；现在账号卡标题行直接显示琥珀色 `≈2h20m后耗尽`（取最紧急的那个窗口）。

### 0.18.0（额度耗尽预测 + 智能选号）

- 账号卡片的额度条会按最近 6 小时的消耗速度估算：只在「重置之前真的会耗尽」时提示 `≈2 小时 6 分后耗尽`。
  额度回升视为重置，只取回升之后的样本；少于 3 个点或跨度不足 15 分钟不估算。
- CLI 新增 `agy-switch use --best`：按 5H + 周额度综合余量自动挑最优账号再切换。
- 账号页工具栏新增「智能选号」按钮：跳到推荐账号并切换。
- 数据来自 `quota_history.jsonl`，60 秒缓存；新增 `tests/test_quota_burn.py`（4 例）。

### 0.17.2（24 小时视图第一张卡改名）

- 24 小时视图第一张卡实际是「今日」口径，标签改回「今日 Token」，避免和右侧「近 24 小时 Token」同名不同数。

### 0.17.1（修 24 小时视图的坐标与成本）

- 小时视图的横轴原来显示成 `00 00 00…`（截的是分钟位），改成显示小时。
- 「成本 · 按小时」原来取不到数据画成空图，改为直接按小时桶取成本。
- 24 小时视图第一张卡改成真正的「今日」口径，跟「近 24 小时」区分开。
- 「今日」视图去掉重复的区间卡和单日吞吐柱（单日只有一根柱，没有意义）。

### 0.17.0（用量区间扩成 8 档：今日 / 24 小时 / 7 / 14 / 30 / 90 / 180 / 360 天）

- 区间按钮：今日、24 小时、近 7 天、近 14 天、近 30 天、近 90 天、近 180 天、近 360 天。
- 「24 小时」是真正的滚动窗口：按 gen_metadata 的逐次生成时间戳聚合，每小时一个桶，token/成本/模型占比/分模型吞吐都按小时展示。
- 「今日」只显示当天汇总 + 24 小时分布（不再画单根按日柱）。
- 90 天以上显示活跃点阵；成本卡尾注、请求日志文案跟着所选区间走。
- 后端新增 `agy_token_usage_hours()`；`/api/usage?hours=24` 走滚动窗口。
- 新增 `tests/test_usage_hours.py`（1 例）和 `?hours=24` 接口用例（1 例）。

### 0.16.3（档位标签改成首字母大写）

- 档位徽标与筛选 chips 由全大写 `PRO/ULTRA/ENT/FREE` 改成 `Pro/Ultra/Enterprise/Free`（`ENT` 也还原成全称）。

### 0.16.2（成本卡尾注跟随所选区间）

- 「成本 · 按天」右下角原来硬编码「7 天合计」，现在跟着区间显示（14 天/30 天/全部）。

### 0.16.1（「全部」模式下去掉「13 周」字样）

- 点阵标题按模式显示：91 天视图叫「13 周活跃点阵」，全部历史叫「活跃点阵」。

### 0.16.0（用量区间改为 7 / 14 / 30 天 / 全部）

- 区间按钮改成「近 7 天 / 近 14 天 / 近 30 天 / 全部」，去掉「今日」和「近 13 周」。
- 「全部」= 从最早一条 token 记录算到今天（当前 104 天），第一次统计约 8 秒，之后 2 分钟走缓存。
- `/api/usage?days=all`（或 `days=0`）表示全部历史；深链 `#/usage?days=all` 也可用。
- 请求日志、调用统计、额度走势在「全部」模式下同样按全历史统计，不再只看今天。
- 新增 `tests/test_usage_api_days.py`（2 例）和「全部」跨度用例（1 例）。

### 0.15.6（修掉「5 小时 5H」重复）

- 胶囊标签只剩窗口词时不再回落成原始标签，避免「5 小时 5H」并排；现在只显示 `5H` / `周配额` 徽标。

### 0.15.5（额度未就绪时的空窗兜底）

- 服务刚启动、额度还没拉回来时，账号卡显示「额度刷新中…」，不再是一张空白卡。
- 档位徽标 / 档位筛选先按套餐名兜底（`Google AI Pro` → PRO），额度回来后自动改用真实 tier。

### 0.15.4（账号卡窗口只显示 5H / 周配额）

- 族标题已有「Gemini 4 / 3.8」，胶囊里不再重复族名（原来显示「Gemini 5H」）。

### 0.15.3（13 周点阵改成紧凑方格）

- 点阵列宽改成固定 20px 并居中，不再按 1fr 撑满导致「每周一列、列间大空档」。

### 0.15.2（用量页排版与点阵色阶）

- 用量页 5 张统计卡改成 5 列，不再折成 4+1。
- 13 周点阵改用对数色阶，低量天也能看出差异。
- 无重置时间的额度窗口，倒计时占位由 `N/A` 改为 `—`（仍是中文界面）。

### 0.15.1（用量接口上限放宽到 365 天）

- `/api/usage?days=` 原来钳在 90 天，导致「近 13 周」实际只统计 90 天；改为上限 365 天（`/api/calls` 仍保持 90 天）。

### 0.15.0（用量页补上 13 周点阵、模型占比、缓存节省）

- 区间新增「近 13 周（91 天）」，可用 `#/usage?days=91` 直接深链；首次统计约 5–7 秒，随后 2 分钟走缓存。
- 新增 13 周活跃点阵：每格一天，5 档绿度，标注活跃天数。
- 新增「模型生态占比」Top 5（token 占比条 + 成本）与「分模型 Token 吞吐」Top 3 按日堆叠。
- 新增「缓存节省」统计卡（缓存读按更低价计），Token 卡补 `$/1M token` 单位成本。
- 后端：`agy_token_usage` 汇总增加 `saved`（缓存价差），聚合缓存从单键改为多键（7/30/91 天互不挤占）。
- 新增 `tests/test_usage_cache.py`（2 例）。

### 0.14.2（账号卡不再重复模型清单）

- 池视图的账号卡已有模型芯片，卡内 `.fmodels` 全量模型清单去掉，避免同一信息出现两次。

### 0.14.1（族标题带版本号，当前账号改成 5H/周配额行）

- 族标题从模型列表推导版本：`Gemini 4 / 3.8`、`Claude 5.5 / GPT`（当前账号与族卡都用）。
- 当前账号的窗口行改为「5H / 周配额 + 进度条 + 百分比 + R: 倒计时」，去掉重复的族名前缀；停用窗口显示原因。

### 0.14.0（账号面板对齐 Antigravity-Manager：生态健康 / 族卡 / 4 窗口矩阵）

- 仪表盘新增「账号生态健康」：可用 x/y、健康可用率、资产率（可用账号综合加权均值）、风控异常数、冷却与熔断数。
- 新增 Gemini / Claude&GPT 两张族卡：综合加权（min(5H, 周)，周额度熔断判 0）、5H 滚动、7 天周配额、充足/偏紧/紧张/熔断徽标、冷却与熔断账号数、模型构成。
- 当前账号卡改为 2 族 × 2 窗口（5H + 周）四行带倒计时，显示订阅徽标（PRO/ULTRA/ENTERPRISE/FREE）与 agy CLI 标签。
- 账号页默认池视图，卡片与列表行都显示 4 个窗口；新增模型芯片与订阅徽标。
- 行内新增「刷新此账号额度」「停用/启用」；`POST /api/quota/refresh?id=` 支持单账号刷新。
- 筛选条新增档位 chips（PRO/ULTRA/ENT/FREE），「无权限」扩为「异常」（含需重登 / 过期 / agy 不可用）。
- 新增 `tests/test_quota_refresh_single.py`（3 例）。

### 0.13.4（可临时打开全量请求日志）

- `AGY_SWITCH_HTTP_LOG=all` 时记录每个请求的耗时，用于量「双击到页面出现」到底慢在哪一段。

### 0.13.3（请求耗时写进日志，慢在哪一眼能看出来）

- `/api/*` 之外，任何耗时 ≥ 800ms 的请求也会记一行 `agy-switch http GET / 200 1234ms`。
- 用于排查「新打开要等很久」这类只在浏览器里出现的慢，日志能区分是请求没到、还是服务端算得慢。

### 0.13.2（守护进程状态改后台刷新，首屏不再等 agy 子进程）

- `agy remote-control status` 在守护进程/DBus 不可用时要 ~6 秒，而 `/api/state` 每 15 秒会同步调一次。
- Web 路径改用 `agy_daemon_status_cached()`：有缓存先返回，过期后台刷新（120 秒 TTL），首屏从 ~6 秒降到几十毫秒。
- `agy-switch status` 等 CLI 路径仍取实时状态。
- 新增 `tests/test_daemon_view.py`（3 例）。

### 0.13.1（额度改后台刷新，界面不再卡十几秒）

- `/api/state` 不再同步拉所有账号额度：先返回缓存（可能过期），过期时起后台线程刷新，前端 4 秒后自动再取一次。
  冷启动/重启后首屏从 10~20 秒降到几十毫秒；「刷新额度」按钮仍是同步强制刷新。
- 调用记录 / 用量统计不再跟随 30 秒心跳重绘，翻页和滚动位置不会被打断。
- CLI 的 `status --json` / `list --json` 仍同步填缓存，输出保持完整。

### 0.13.0（调用记录支持翻页）

- 「调用记录」从「加载更多」改成真分页：每页 50/100/200 可选，首页 / 上一页 / 页码 / 下一页 / 末页，
  显示「第 x / y 页 · 共 N 条」。
- `/api/calls` 新增 `offset` 参数并回传 `offset`；顶部统计仍基于全量过滤结果，不受分页影响。
- 改筛选条件自动回到第 1 页；页码越界会自动收敛到末页。

### 0.12.4（服务重启后旧页面自动换令牌，不再卡在「未授权」）

- 401 现在区分两种情况：真没带令牌（「缺少访问令牌」）与令牌过期（服务重启换了令牌，提示「刷新页面即可」）。
- 前端收到 401 自动 `location.reload()` 一次（15 秒内不重复），升级/重启后开着的窗口不用手动刷新。

### 0.12.3（授权链接改成只读输入框，避免复制时把换行带走）

- 「登录新账号」里的授权链接从可换行的 `div` 换成只读 `input`：点一下全选，「复制链接」拿到的就是原始字符串。
  之前拖选长链接可能连换行一起复制，Google 会回 `400 ... malformed`（URL 本身是好的）。
- 新增「重新生成链接」：flow 10 分钟过期或粘贴出错时，不用关弹窗重来。

### 0.12.2（修复 `agy-switch app` 误判后端未启动）

- `ui_alive()` 改探公开的 `/healthz`：0.11.0 引入本地 API 会话令牌后，原来探的 `/api/state` 固定返回 401，
  导致服务明明在跑，`agy-switch app` 仍报「后端没起来」并重复拉起服务。
- 新增回归用例（真 HTTP 服务 + 不带令牌探测）。

### 0.12.1（Web 端补上「切换并原地续接」）

- 账号详情在检测到正在跑的 agy 会话时，多一个「切换并原地续接」：切号 + 在 herdr/tmux 原 pane 重启并续接
  （会中断当前回合，需二次确认）；`--conversation` 会透传给被重启的会话。
- `/api/switch` 的 `restart` 现在接受 `conversation` 提示并做 UUID 校验。
- 新增 `tests/test_switch_resume_api.py`（8 个用例，真 HTTP、假 switch/open）。

### 0.12.0（切号即续接：一条命令完成，换号不再需要人工重启）

- `agy-switch use|switch <账号>` 在交互终端里默认收尾为 `exec agy --continue`：凭据写入并读回核对后，
  **当前终端直接变成新账号下的同一段对话**，不再需要「切完再手动敲 agy -c」两步（对齐 AM 的 `execute_agy_continue`）。
- 新增 `--switch-only`（别名 `--no-continue`）：只切号、不启动 agy；非交互环境默认就是只切，不会拉起 TUI。
- `--restart` 改为明确的抢占语义（会中断当前回合）；重启成功后不再在调用方另开一个会话，修掉 `--restart -c` 双开。
- `--restart` 现在会把 `--conversation <ID>` 透传给被原地重启的会话。
- Web UI：账号详情新增「切换并续接」——切号后自动在新终端以同一段对话启动 agy，失败回退到可复制的命令；
  检测到正在跑的会话时另给「切换并原地续接」（会中断当前回合，`--conversation` 会透传给原地重启的会话）。
- 新增 `tests/test_switch_continue.py`（12 个用例）。

### 0.11.0（生产级加固：本地 API 鉴权、损坏恢复、升级回滚、备份恢复）

- **安全 blocker**：本地 API 加会话令牌 + Host 白名单 + Origin/Sec-Fetch-Site 校验，
  阻断 DNS rebinding 与跨站 CSRF。审计实测旧版 `GET /api/export` 无需认证即可导出全部
  refresh_token。
- **安全 high**：POST 强制 `application/json`；HTTP 导入不再接受请求指定路径（只读固定
  cc-switch 源）；错误响应不再回显 traceback/内部路径；加 X-Frame-Options/nosniff/CORP；
  拒绝绑定非回环地址，不提供远程访问开关。
- **安全 medium/low**：`quota_history.jsonl` 0600、配置/备份/profile 目录 0700；
  `app-profile` 跟随 `AGY_SWITCH_HOME`；`Server` 头不再暴露 Python 版本。
- **修复 high**：`agy-switch use --restart` NameError 崩溃（`killed` 未定义）；
  `last_switch` 现在一定落盘。
- **修复 high**：跨进程读-改-写丢更新——新增 `store_txn()` 文件锁内重读事务，
  HTTP 写操作全部走事务。
- **恢复**：账号库损坏自动从 `accounts.json.bak` 恢复并留档损坏文件；每次保存保留上一版。
- **运维**：`agy-switch backup`/`restore`；`/healthz`（无鉴权、仅回环）与 `/api/health`；
  审计日志写 journal；`install.sh --upgrade/--rollback/--sha256`；unit 加固；
  GitHub Actions（Python 3.9/3.12）。
- **测试**：新增 14 例，全套 **50 例通过**。

### 0.10.4（资格检测按钮 + 筛选归位）

- 账号页筛选修正：「agy 不可用」账号不再计入「可用」，归入「无权限」（全部 6 / 可用 5 / 无权限 1）
- 工具栏新增「检测资格」：只调 `loadCodeAssist` 逐个判定 agy 资格并持久化，
  不刷额度、不做任何推理请求（`POST /api/eligibility/check`）
- 账号卡片徽章不换行；详情里原因用短说明 + title 展示完整 reason
- 列表/卡片排序：agy 不可用账号排到后面
- 新增 2 个测试（`check_agy_eligibility` 正常/HTTP 失败），全套 36 例通过

### 0.10.3（agy 资格：地区不支持的账号一眼可见）

- 新增「agy 资格」判定：读 `loadCodeAssist.ineligibleTiers`，非空即代表 agy 客户端会弹
  `This account is not eligible for Antigravity.` 并拒绝使用（acct-e 实测如此，
  与额度接口是否 200 无关）
- 账号卡片/列表加红色「agy 不可用」徽章；账号详情加「agy 资格」一行（不可用原因/可调度/未检测）
- 「最佳账号推荐」自动跳过 agy 不可用账号，并在面板里列出被跳过的账号
- 「一键切换最佳」/手动切换时会提示该账号在 agy 里不可用
- `agy-switch ls` 显示 `agy不可用` 状态；`verify` 增加 agy 资格检查（默认读缓存，`--quota` 实时刷新）
- 额度刷新时自动持久化 `agy_eligible` / `agy_ineligible_code` / `agy_ineligible_reason`
- 新增 `tests/test_agy_eligibility.py`（4 例），全套 34 例通过

### 0.10.2（herdr 里原地重启）

- 「重启 agy 会话」优先**原地重启**：检测 herdr（`herdr agent list` + pane 进程信息），
  结束旧 agy 后在同一 pane 里 `herdr agent start agy --kind agy -- --continue` 续接，
  保留原启动参数（如 `--dangerously-skip-permissions`），**不新开窗口**
- tmux 会话保持原窗口 respawn；只有裸终端（无可控 pane）才回退到新 Windows Terminal 窗口
- herdr 不可用/重启失败时自动回退到 tmux/新窗口路径，不会"点了没反应"
- 兼容 systemd 服务环境（PATH 没有 `~/.local/bin` 时也能找到 herdr）
- 新增 3 个测试（herdr 原地重启、herdr 失败回退、续接参数保留），全套 30 例通过

### 0.10.1（重启按钮真的会重启了）

- 修复「重启 agy 会话」：裸终端里的 agy 原先只被结束、不会重开，看起来像"点了就关"。
  现在结束后会自动在新 Windows Terminal 标签里跑 `agy --continue`（或指定 `--conversation <ID>`）续接，
  tmux 会话仍是原窗口 respawn；没有运行中的会话时也会直接开一个新窗口
- 切换账号后如果还有旧会话在跑，切换成功的提示会明确写出「点右上重启后才生效」，不再静默
- 新增测试 `tests/test_restart_sessions.py`（5 例：裸终端重开 / tmux 原窗口 / 无会话 / 指定对话 / 只杀不重开），全套 27 例通过
- 关于 acct-e 的「地区问题」：Google 的 loadCodeAssist 只把 **free-tier** 标为 UNSUPPORTED_LOCATION，
  该账号 paidTier 是 Google AI Pro，额度与推理实测均正常；agy 启动日志里那条 `Account ineligible:`
  是该标记的 warning，不影响使用

### 0.10.0（会话阅读器 + 自检/JSON）

- **会话阅读器**：账号无关的 agy 本地会话库（`conversations/<ID>.db`，protobuf 步骤）可在 Web 里直接阅读：
  用户输入 / agy 输出 / 工具调用与结果 / API 错误，按时间正序、支持关键词过滤和「加载更早」，
  一键复制 `agy --conversation <ID>` 续接命令。入口：仪表盘「对话续接」→ 阅读、设置→高级→查看对话、
  或深链接 `#/dashboard?conv=<ID>`
- **CLI 阅读**：`agy-switch conv [ID|前缀] [--limit N] [--json]`
- **自检**：`agy-switch verify [--json] [--quota]` —— 账号库/重复账号/凭据完整/实时凭据期限/refresh_token/
  活跃与实时一致性/凭据目录可写，脚本可用退出码判断（0 通过、1 有需要处理项）
- `agy-switch status --json` 补上（与 `ls --json` 同结构）
- 新增测试 `tests/test_conversation_reader.py`（6 例：protobuf 步骤解码、角色/工具字段、分页、非法 ID 拒绝、时长格式），全套 22 例通过
- 新增 API `GET /api/conversation?id=<ID>&before=<idx>&limit=120`

### 0.9.0（从 AM 一键导入 · 系统通知 · 检查更新）

定位不变：只做 **agy 账号管理器（切号）**，不做反代/网关。

- **从 Antigravity-Manager 导入**：添加账号弹窗新增「从 AM 导入」，只读 `~/.antigravity_tools/accounts/*.json`，
  搬账号凭据 + 套餐标签（不搬它的反代配置）；**默认跳过本机已有账号**，避免用 AM 的旧 token 覆盖本工具刚刷新的凭据，`--overwrite` 可强制覆盖；CLI: `agy-switch import-am [--all|--email] [--dir] [--overwrite]`
- **系统通知**：切号完成 / 配额低于 20% / 切换被旧会话撤销时弹 Windows Toast（WSL 走 PowerShell，异步不阻塞）；
  设置→通用可开关（`notify`）
- **检查更新**：设置→关于新增按钮，用 `git ls-remote` 对比远端 tag（私有仓库也能用），只提示不自动升级
- 新增 API：`GET /api/update/check`；`/api/import/sources` 增加 `am`；`/api/import/apply` 支持 `kind=am`
- 新增测试 `tests/test_am_import.py`（6 个用例：AM 凭据转换、去重跳过/强制覆盖、封禁跳过、版本号比较、git 远端 tag 解析）

### 0.8.6（切换不再被「不可用」标记硬拦）

- 「不可用」标记只是上一次配额快照的结论，可能是过期或误判；旧版 `switch_to`
  在这里直接 `SystemExit`（用户看到「切换会被拒绝」）。现在改为**警告后照常切换**，
  真正不可用会由 agy 自己报错，用户可随时切回 —— 与竞品 AM 的行为对齐
- `/api/switch` 把 warning 带回前端并 toast 提示
- 新增 `tests/test_switch_guard.py`（2 个用例：带标记仍可切、干净账号无警告）

### 0.8.5（修复「地区不支持」误判：acct-e 被错杀）

真实 bug：`loadCodeAssist` 的 `ineligibleTiers` 描述的是**某个 tier** 的不适用，
常见是「free-tier 在你所在地区不可用」；但付费账号仍有 `paidTier`（如 g1-pro-tier），
配额接口返回 200、模型接口 38 个。旧逻辑把任意 `ineligibleTiers` 当成账号级封禁，
于是把 acct-e 误判成「地区不支持」并隐藏全部额度 —— 而竞品 AM 直接忽略该字段，所以显示正常。

修复：
- 可用性以 `retrieveUserQuotaSummary` 为准：200 即视为可用，清掉历史无权限标记
- `ineligibleTiers` 降级为排查用 advisory（不再参与 UI 判定）
- 403 时只有 `VALIDATION_REQUIRED`（人机验证）才给出验证链接；
  其余以配额接口报错为准，并补 `SUBSCRIPTION_REQUIRED` 的中文说明
- 实测 acct-e：Google AI Pro、2 组额度、38 个模型，正常展示

### 0.8.4（设置页按 AM 分页重排 + 登录流程回归测试）

- 设置页改成 AM 的「通用 / 账号 / 高级 / 关于」分页 + 分组行样式（标题 + 说明 + 右侧开关/按钮）
- 保留全部本地能力：环境信息、维护操作、切换偏好、账号库、守护进程、对话、常用命令
- 支持 `?settab=account|advanced|about` 深链接，便于截图与定位
- 新增 `tests/test_login_flow.py`：4 个不访问 Google 的回归用例（持久化、重启恢复并重绑端口、粘贴回调手动完成、过期流程不恢复）
- 运行测试：`./check.sh`（语法 + JS + ruff + 全部测试），或 `python3 -m unittest discover -s tests -v`

### 0.8.3（浏览器登录抗重启 + 粘贴回调兜底）

修一个真实事故：网页端「登录新账号」的浏览器流程只在内存里保存 PKCE verifier，
服务一重启，正在等待的回调就再也换不了 token（表现为浏览器停在
`127.0.0.1:端口/oauth-callback?...`，把地址粘回来也没用）。

- 登录流程持久化到 `login_flows.json`：服务重启后**重新监听原端口**，浏览器回调仍能自动完成
- 端口无法恢复时保留 verifier，登录弹窗新增「粘贴回调地址完成登录」兜底
- 回调地址的 state 会校验，属于别的流程或已过期会明确报错
- 登录等待提示从「5 分钟」改成实际的 10 分钟；失败不再直接关弹窗，而是保留粘贴入口
- CLI `agy-switch add` 结束后清理持久化流程

### 0.8.2（调用记录 / 用量统计按同原则重排）

同一原则落到另外两页：**AM 的页头与信息层级 + 我们基于 agy 本地数据的统计深度**。

调用记录：
- AM 式页头（标题 + 说明 + 刷新）+ 4 张大数字卡：今日调用 / 近 N 天调用 / 失败 / 成功率
- 表格新增「状态」列（成功/失败，失败行淡红底 + 错误信息可悬停查看）

用量统计：
- AM 式页头 + 时间范围分段控件（今日 / 近 7 天 / 近 30 天），切换即时重算全部卡片与图表
- 4 张大数字卡改为 AM 样式：今日 Token / 范围内 Token / 缓存命中率 / 估算成本
- 保留本地独有图表与明细：按日堆叠 token、按天成本、24 小时分布、模型明细、逐请求日志、订阅额度
- 支持深链接 `?days=30` 直达指定范围

### 0.8.1（保留本地独有能力：仪表盘吸收 AM 结构但不丢自己的价值）

0.8.0 为对齐 AM 把仪表盘的本地数据卡全删了，属于矫枉过正。0.8.1 在 AM 结构骨架上补回本工具独有能力：

- 保留 AM 结构：问候语、4 个大数字统计卡、当前账号 / 最佳账号推荐双栏、两个彩色入口条
- 补回**近 7 天调用**柱状图（来自 agy 运行日志，AM 没有）
- 补回**用量与成本**卡：7 天 tokens / 估算成本 / 缓存命中 / 生成次数（来自 agy 会话库 gen_metadata）
- 补回**账号生态健康**环形图 + 图例（正常 / 额度紧张 / 停用 / 无权限）
- 补回**对话续接**卡片（最近 3 个本地会话 + 开新会话 / 复制命令）
- 原则：借竞品的**信息架构与视觉语言**，保留自己的**数据深度**

### 0.8.0（仪表盘按 AM 结构重做）

之前的「像 AM」只做了账号页；真正的差距在**仪表盘的信息结构**，两者完全不是一套：

- 改为 AM 的仪表盘结构：`你好，<账号名>` 问候 + 右侧「添加账号 / 刷新配额」
- 4 个大数字统计卡：总账号数 / Gemini 平均配额 / Claude 平均配额 / 低配额账号（带 ✓ 状态副标）
- 双栏：**当前账号**（邮箱条 + Gemini/Claude 两条额度条 + 切换账号按钮）｜
  **最佳账号推荐**（用于 Gemini / 用于 Claude 两行 + 一键切换最佳）
- 底部两个彩色入口条：查看所有账号（靛蓝）、导出账号数据（紫）
- 移除旧的环形健康度图/近 7 天柱状图（AM 仪表盘没有），对话续接入口保留在设置页

### 0.7.0（浅色主题 + 明暗切换，视觉上追平竞品最大差距）

竞品 AM 支持明暗双主题，我们之前只有深色 —— 这是「一眼不像」的最大原因。本轮补上：

- **全站浅色主题**：抽出一层语义颜色变量（surface/text/track/border/shadow），
  深色为默认，浅色只覆盖变量层 + 少量组件修正
- 顶栏新增**明暗切换**按钮，选择记在 `localStorage`，默认跟随系统 `prefers-color-scheme`
- 支持 `?theme=light|dark` 深链切换（方便截图与演示）
- 浅色下逐页校正：账号卡片/列表、仪表盘、调用记录、用量统计、设置、详情弹窗、添加账号弹窗
- 卡片去掉绿/红描边（AM 只靠「当前」标区分），改用 AM 式极淡阴影
- 修卡片降级 bug：模型额度未取到时不再退回池视图（同屏两种卡片风格），
  改为用池额度画 2 条同构条

### 0.6.2（账号恢复可用后清理无权限残留字段）

- 账号完成 Google 验证后，`ineligible_reason` 已清空但 `ineligible_code`/`ineligible_url` 残留，
  导致详情里仍显示「去验证」→ 三者一起清理
- 实测：`acct-f@example.com` 完成验证后恢复正常（Google AI Pro，38 个模型额度 100%）

### 0.6.1（无权限原因结构化：区分「地区不支持」与「需账号验证」）

- 403 时补查 `loadCodeAssist.ineligibleTiers`，落库 `reasonCode` 与 `validationUrl`
- 界面卡片/列表/详情显示准确原因，并提供「去验证 ↗」按钮直接打开 Google 验证页
- `agy-switch quota` 打印 `VALIDATION_REQUIRED` 等结构化原因与验证链接
- 已知两类无权限：`UNSUPPORTED_LOCATION`（地区不支持）、`VALIDATION_REQUIRED`（账号需身份验证）

### 0.6.0（第二轮视觉对齐：去噪、压扁、单行排布、批量选择）

0.5.9 结构对上后观感仍不像，继续按 AM 截图逐项修：

- 卡片去掉套餐行、状态标、token 行；头部只留「邮箱 + 当前」细描边标，单行不换行
- 卡片高度收到 **172px**（原 230-290px），模型条间距/字号/条厚按 AM 比例
- 列表行改为 AM 的**单行模型排布**（名称+进度条+百分比+R 倒计时同一行），行高从 90px 降到约 70px
- 列表新增**复选框**与批量操作（导出所选 / 删除所选 / 取消）
- 顶栏橙色「重启会话」改为 ghost 样式，版本徽章弱化
- 重新生成 `docs/lite/compare-am.png` 对比证据

### 0.5.9（真正做同屏对比后，重做账号页视觉）

前几轮只读 AM 源码做"结构移植"，没有把截图并排看，实际差异很大。本轮按
`docs/compare-am.md` 的方法做同尺寸对比并逐项修正：

- 卡片主体改为 AM 的**两条模型额度条**（名称/百分比/横条/R 倒计时），池视图降为「池」开关
- 卡片底部改为**最后使用时间 + 4 个图标按钮**（详情/切换/复制命令/删除），去掉 2×2 文字按钮
- 1024 宽由 2 列改为 **3 列**卡片（min 288px），间距收紧到 AM 密度
- 列表视图改为 AM 的 4 列：**邮箱 / 模型配额 / 最后使用 / 操作**，403 账号显示行内红条
- 顶栏改**单行**，添加账号/刷新所有/导出下放到页面工具栏（与 AM 一致）
- 筛选器精简为 全部/可用/低配额/无权限；新增排序（当前→无权限后置→最近调用）
- 新增底部计数条「显示第 1 到 N 条，共 N 条」
- 新增**导出**功能（`/api/export`，导出含凭据 JSON，带二次确认）
- 修 3 个真实缺陷：凭据瞬时读失败、额度缓存旧 schema、版本不可见

### 0.5.7（添加账号：四入口弹窗，对照 AM AddAccountDialog）

此前 Web 只有 OAuth 一条路，CLI 才有的 import / cc-switch 导入搬进了界面：

- **登录新账号**：Google OAuth，授权完自动导入（原逻辑）
- **从 agy 导入**：自动探测 `~/.gemini/antigravity-cli/antigravity-oauth-token` 当前登录账号，一键收录
- **从 cc-switch 导入**：探测 `~/.cc-switch/agy_accounts.json`，整批搬入（过期凭据先续期）
- **批量粘贴**：贴 JSON（单个/数组/带 credential 包装均识别），逐条 upsert，已存在则更新不重复
- 新增 `GET /api/import/sources` 探测入口、`POST /api/import/apply` 执行导入
- 抽公共函数 `import_ccswitch_store()`，CLI 与 Web 共用同一套导入逻辑

### 0.5.6（账号详情弹窗补全，对照 AM AccountDetailsDialog）

AM 的详情弹窗有配额详情 / 装置指纹 / QoS / 模型优先级 / Project ID；我们没有 QoS 与指纹体系，
因此补齐可得的等价信息：

- **时间线**：创建时间、授权时间、上次切换、上次刷新额度、Project ID
  （Project ID 取自 `loadCodeAssist.cloudaicompanionProject`，实测 `aicode-consumers`）
- **上次切换记录**：同步文件数、是否结束旧进程、是否重启会话（pane 数）、凭据核对结果
- **额度明细**：池额度四条，去掉重复的组名前缀
- **模型级额度**：逐模型名称 + 剩余百分比 + 重置时间，前 8 个 + 剩余数量提示
- 深链 `#/accounts?detail=<邮箱或ID>` 可直接打开详情弹窗

### 0.5.5（列表视图对齐 AM AccountRow）

- 列表行从「4 个百分比列」重写为 AM 风格的行内额度胶囊：G5H / G周 / C5H / C周 / A周 短码，
  悬停显示完整池名，胶囊底部带健康度色条
- 合并「今日 / 失败」为「调用」列（`678 · 失败 5`），把宽度让给额度列，保证一行不换行
- 新增「最近调用」列（时间），操作列保留 切换 / 详情 / 删除，当前账号为禁用态
- 不可用账号在邮箱后直接显示「不可用」红标

### 0.5.4（模型级额度接入界面：池 / 模型 双视图）

- `quota_for` 在原有 `retrieveUserQuotaSummary` + `loadCodeAssist` 之外，追加
  `fetchAvailableModels`，把有 `quotaInfo` 的模型（无权限的模型该字段为空）汇总为 `models_flat`
- 账号页工具栏新增「池 | 模型」切换：池视图看 5H/周额度池，模型视图逐模型看剩余额度
  （每个账号实测 38 个有权限模型，卡片显示前 8 个 + 「还有 N 个模型」提示）
- 支持深链 `#/accounts?mode=model` / `?mode=pool`
- 模型视图下百分比同样按健康度着色，重置倒计时与池视图一致

### 0.5.3（检修：一处显示缺口 + 环境核查）

- `agy-switch quota` 现在会打印账号级不可用原因（`ineligibleTiers`），此前只有 `use` 会拦
- 环境核查结论：服务 systemd enabled、0 次重启、实际 RSS 68MB（systemd 的 628MB 含页缓存）、
  API 响应 2–517ms、`quota_history.jsonl` 已有 2MB 上限轮转（保留 3000 行）、
  Windows 桌面与开始菜单启动器都在、凭据文件与活跃账号一致
- 账号库现有 5 个账号（kamanager2012 已不在库中）

### 0.5.2（复刻 AM 账号卡片：胶囊配额条 + 2×2 操作网格）

这轮不是"照着截图猜"，而是直接读 AM 源码实现对位移植：

- **配额胶囊**对齐 `components/accounts/GroupQuotaCard.tsx`：22px 高、底部 2.5px 强调进度线、
  一行三栏（圆点+分组名+窗口标签 / 时钟+R 倒计时 / 百分比），
  取代此前"标签行 + 进度条 + 重置行"的三层堆叠
- 标签去重：`Gemini 5 小时` → `Gemini` + `5H` 标签，`Gemini 每周` → `Gemini` + `周配额`，
  与 AM 的 `Gemini 5H` / `Gemini 周配额` 一致
- **卡片操作区**对齐 `AccountCard.tsx` 的 2×2 网格：切换 / 详情 / 切号命令 / 删除，
  当前账号显示「当前使用中」禁用态
- 新增「切号命令」一键复制 `agy-switch use <邮箱> --restart -c`
- 不可用账号保留红色错误态面板

### 0.5.1（资格预检：切号前就拦住不支持地区的账号）

acct-e 的真实事故驱动：切过去后 agy 才报 `not eligible for Antigravity ... location`。

- 根因从 `loadCodeAssist` 响应里定位：该账号返回 `ineligibleTiers:[{reasonCode:"UNSUPPORTED_LOCATION"}]`，
  其余账号为空——这是账号级标记，不是网络问题
- 额度拉取时解析 `ineligibleTiers`，写入账号的 `ineligible_reason` 并持久化
- `agy-switch use` 命中不可用账号时直接拒绝并打印原因（`--force` 可强制）
- 账号卡片改为 AM 的错误态样式：红色描边 + 红色提示块「不可用于 Antigravity」+ 原因说明

### 0.5.0（界面向 AM 对齐：配额条 + 藏青配色）

对照 AM 的 `accounts-dark.png` 逐项改（不是凭印象重画）：

- **配额行改成 AM 的 QuotaItem 结构**：名称在左、百分比在右（只显示数字，剩余/已用由上方开关决定）、
  下方 3px 细进度条、进度条下右对齐重置倒计时；已停用项单独走黄色禁用样式
- **配色换成 AM 的藏青系**：`--bg #0a0d14`、`--panel #151d2e`、`--panel2 #1c2740`，
  边框改为半透明石板色，取代原来的 GitHub 灰
- **卡片密度收紧**：圆角 16→13px、内边距 18→15px、家族分组间距 9→6px、配额行间距 7→4px
- **导航居中**：顶部 tabs 由左对齐改为 `margin:0 auto` 居中，与 AM 一致
- 仪表盘「当前 agy 登录」卡片邮箱改为小字号换行，不再挤成两行

### 0.4.9（模型级额度：`agy-switch models`）

从 AM 二进制的 `fetchAvailableModels` 请求路径逆向出第二个额度数据源，并落地为命令：

- `agy-switch models [账号]`：逐模型显示 `quotaInfo.remainingFraction` + 重置倒计时
- 无 `quotaInfo` 的模型 = 该账号没有这个模型的权限（Pro 号上的 claude 系列就是这种）
- 实测 acct-a 账号：Argon 三档仅剩 0.1%、Gemini 系 0.5%、Claude 系列无权限
- 与分组额度（`quota`）互补：分组看池，`models` 看池里每个模型
- 注意：AM 的 `demote_model_scoped_quota` 会主动降权/隐藏这层数据，所以它只作补充细节，
  不作为主视图——本项目沿用同样的取舍

### 0.4.8（从 AM 二进制逆向出档位优先级）

用 REA 6.10.1 + Ghidra 12.2 对 AM 桌面包内置 ELF（not stripped）做逆向，
再用 objdump 按符号地址直接反汇编其 `models::quota::tier_priority`（189 字节）：

- `ULTRA` → 0，`PRO` → 1，`ENTERPRISE` → 1，其余（free/未知）→ 2（数值越小档位越高）
- 输入先转大写，按长度 3/5/10 分流逐字节比较
- 落到本项目：新增 `tier_priority()`；`parse_quota` 的档位候选链由「取第一个非空」
  改为**按优先级择优**（多个 tier 来源冲突时选档位最高者），并在结果里暴露
  `tier_priority` 字段
- 取证过程见 `docs/am-binary-rea.md`

### 0.4.7（档位判定与模型命名对齐 Antigravity-Manager）

从 AM 源码核对后移植两处权威逻辑，替换掉此前的字符串猜测：

- **档位判定**：`normalize_subscription_tier()` 采用 AM 的关键词表——Ultra（含内部代号 `helium`）、
  free/starter、pro/premium/advanced、enterprise/standard/gcp_*/vertex；提取优先级链也与 AM 一致
  （`paidTier.id → paidTier.name → currentTier.id → currentTier.name → allowedTiers 默认档`）。
- **模型友好名**：46 条 id→名称映射（`gemini-4-carbon` → `Gemini 4 Carbon`，
  `claude-opus-5-5-high` → `Claude Opus 5.5 (High)`），未知模型自动按 effort 后缀美化。
  模型明细表与请求日志都显示友好名，悬停仍可看到原始 id。
- 吸收 AM 记录的坑：**不要用 `fetchAvailableModels` 推断档位**（免费号与 Pro 号返回同一份全量目录）。

### 0.4.6（Ultra 档位适配：多模型 / 只有周额度）

Ultra 与 Pro 的额度结构不同：模型更多（含 Carbon 系列），且**没有 5 小时窗口，只有周额度**。
之前的实现有两处会出问题，已修：

- `_quota_cadence()` 原来只靠 bucketId 关键字猜周期，Ultra 的 id 一变就归成「其他」；
  现在**优先用 API 的 `window` 字段**（`5h` / `weekly`），id 猜测只作兜底。
- 未知 bucketId 原来直接显示英文 `Weekly Limit Remaining`；现在按「分组名前缀 + 周期」
  推导中文名（`Carbon 每周` / `Argon 每周` / `Gemini 每周`）。
- 账号卡在「有周额度但没有 5h 窗口」时显示一行提示：该档位按周额度计算，没有 5 小时窗口（Ultra）。
- 新增 `tier_kind`（ultra / pro / free）与 `has_5h` 字段；`quota <账号> --raw` 可导出发送端
  原始响应，方便核对新档位字段。

> 说明：当前 6 个账号全是 Pro，Ultra 分支是按响应结构 + 合成样本验证的（见测试输出），
> 拿到真实 Ultra 账号后用 `--raw` 一比对即可确认。

### 0.4.5（已用 / 剩余 口径可切换）

额度显示不再二选一，改成用户可切换的口径，选择记在 `localStorage`：

- 网页：账号页工具栏与「订阅额度」卡右上角有 `剩余 | 已用` 切换；胶囊、额度条、`已用%` 与进度条填充同步变化
- 颜色始终表达「健康度」：剩余口径 ≥50% 绿、≥20% 黄、其余红；已用口径 ≤50% 绿、≤80% 黄、其余红
- 提示气泡同时给出两个数（剩余 + 已用）和绝对重置时间，不需要切换也能看到另一口径
- 深链接：`#/usage?qmode=used` / `#/accounts?qmode=remaining`
- CLI：`agy-switch quota --used`（默认剩余）

### 0.4.4（逐请求明细 + 成本按天）

用量统计页补齐到「请求级」：

- **成本 · 按天**柱状图（与 token 按天分开：token 看体量，成本看花钱）
- **请求日志**表：时间 / 模型 / 成本 / 新增输入 / 输出 / 缓存命中 / 命中率 / 速度≈ / 耗时≈，
  默认最近 120 条（7 天共 5.3k 条）
- 速度与耗时是**下限估计**：用同一会话内相邻生成记录的时间差推算，
  含排队、首字等待和工具执行时间，所以比真实出字速度低；agy 原始记录没有精确 TTFT
- 后端 `agy_token_events(days, limit)` 复用文件级解析缓存，不重复解码 protobuf

实测 7 天：5.3k 次生成、$487 成本、93% 命中率，单条请求约 $0.05–0.15。

### 0.4.3（额度视图补全：模型清单 / 停用状态 / Argon 说明）

之前只取了 `remainingFraction`，把响应里另外三类信息丢了，这版全部用上：

| 字段 | 位置 | 现在显示 |
|---|---|---|
| 分组模型清单 | `groups[].description` 里的 `Models within this group: …` | 家族标题后灰字列出（例：Gemini 4 Neon, Gemini 4 Hydrogen, Gemini 3.8 Flash） |
| `buckets[].disabled` | 例：周额度用尽时 Claude/GPT 的 5 小时额度停用 | 琥珀色「已停用 · 周额度用尽」，不再误显示为 0%/100% |
| 分组说明 | Argon 组的 `description` | 压成一句中文：「Argon 额度独立：Pro 单独计算，Ultra 并入 Gemini 大桶」 |
| 顶层说明 | `description` | 用量页额度卡底部注明额度共享与按成本消耗的机制 |

- 语义修正：`disabled` 的桶其 `remainingFraction` 常为 1（**不代表还剩 100%**），
  现在一律置为未知并显示停用原因。
- 各账号的模型清单来自服务端，确实不同（有的只有 Gemini 3.8 Flash，有的是 Claude Sonnet 4.6/Opus 4.6）。

### 0.4.2（额度呈现改为「剩余% + 紧凑倒计时」）

- 额度显示统一成：`Gemini 5 小时   剩余 21.6%   29m后重置`（网页胶囊、账号卡、用量页额度条、CLI 一致）
- 倒计时格式对齐 AM 的 `formatTimeRemaining`：`29m` / `4h33m` / `6d13h` / `即将重置`，
  鼠标悬停仍可看到绝对重置时间、已用占比、窗口长度（5 小时 / 每周）
- 进度条填充改为「剩余」语义（绿≥50% 黄≥20% 红<20%），与剩余百分比读数方向一致
- 修账号卡邮箱被状态标签挤压换行

### 0.4.1（桌面应用外壳）

竞品是 Tauri 桌面应用、我们是网页 —— 用浏览器 `--app` 模式补上这个差距，后端零改动：

```bash
agy-switch app              # 打开独立应用窗口（无地址栏、有任务栏图标）
agy-switch app --install    # 装启动器：WSL 应用菜单 + Windows 桌面/开始菜单快捷方式
agy-switch app --browser=chrome --size=1440,960
```

实测环境：Windows Chrome（`--app` 模式，独立窗口与任务栏图标）+ 隐藏控制台经由
`wscript.exe` 调起 wsl，所以双击桌面图标不会闪黑框；图标由 PIL 生成 PNG/ICO（512px 与 6 种尺寸 ICO）。
WSL 内也有 `.desktop` 启动器与 hicolor 图标。局限（明确不做的）：没有托盘/通知/全局快捷键，
这些要真 Tauri 壳才能给。

### 0.4.0（移植 tokdash 的额度显示 + 真实 token 账本）

- **额度显示**按 tokdash 数据模型重建：family(Gemini / Claude·GPT) × cadence(5h / 周) ×
  `used_pct`(已用) × `remaining_pct` × `window_minutes` × `usage_known` × reset。
  CLI `agy-switch quota` 输出 tokdash 摘要风格进度条；网页「订阅额度」卡片按家族分组显示
  已用/剩余/重置时间。
- **真实 token 账本**（此前认为 agy 不记录用量，这是错的）：解析
  `~/.gemini/antigravity-cli/conversations/*.db` 的 `gen_metadata`（protobuf，无官方 schema）
  得到每次生成的 input / cache-read / output / thoughts / 模型 / 时间。
  实测近 7 天：13.9 亿 token、缓存命中率 93%、5.2k 次生成。
- 新命令 `agy-switch usage [--days N] [--fresh]`；网页「用量统计」页重建为
  今日/7天 token 卡 + 按日堆叠柱 + 24 小时分布 + 模型明细表 + 订阅额度 + 账号调用。
- 成本按公开 API 价估算（订阅账号不按 token 计费），页面与命令均标注。
- 未移植：tokdash 的回环 language server 直连（CLI 无 `--csrf_token`，实测
  `unauthenticated: missing CSRF token`，仅 IDE 可用），证据见 `docs/tokdash-port.md`。
- 出处与授权：移植代码出自作者本人的 TokDash（All Rights Reserved），
  对外发布前需作者同意再许可，见 `NOTICE.md`。

### 0.3.0（界面移植 Antigravity-Manager）

- 整套设计语言直接借鉴 AM v5.0.4（StatsCard / AccountDonutGauge / QuotaItem / GroupQuotaCard / BestAccounts / AccountCard avatar）：
  统计卡带图标、SVG 分段健康环、**配额胶囊条**（背景余量填充 + 百分比徽章 + 重置倒计时，≥50% 绿 / ≥20% 黄 / <20% 红）、
  额度按家族分组（Gemini / G4 Neon / Claude·GPT）、最佳账号推荐头带卡、账号卡带首字母头像。
- 账号页补齐 AM 的交互：搜索框（邮箱/备注/套餐）、带计数的筛选 chips、**卡片/列表双视图**（`#/accounts?view=list` 深链，localStorage 记忆）、添加账号弹窗改为 URL 框 + 打开/复制按钮。
- 数据源与功能不变：仍是日志统计 + 额度快照 + tmux 原窗口切换。

- 致谢与许可：Antigravity-Manager 为 **CC BY-NC-SA 4.0**；本项目同为 CC BY-NC-SA 4.0（ShareAlike 合规），出处见 `NOTICE.md`。
- 截图：`docs/lite/*.png`（含 `accounts-list.png` 列表视图）。

### 0.2.1（第一性原理审计后）

- **额度拉取失败不再显示为「正常」**：状态单列「额度拉取失败/额度未知」，健康环 4 段，详情显示错误原文。
- **修复存储竞态**：`file_lock` 可重入 + `save_store` 统一进锁 + 进程内规范缓存（`get_store`），并发压测通过。
- **调用失败显形**：解析 agy 日志的失败行（403/超时等），调用记录标红、可筛「仅看失败」，仪表盘显示成功率。
- **真·一键开新会话**：`POST /api/terminal/open` 直接弹 Windows Terminal 跑 `agy -c / --conversation <ID>`。
- **账号停用与备注**：详情里可停用（退出推荐池）/加备注。
- `GET /api/settings` 补齐；`doctor` 增加锁自检/权限/日志解析/额度错误清单。

## 许可与发布状态

- 本仓库为**私有仓库**（github.com/kamanager2012/agy-switch），未对外公开发布。
- 许可：CC BY-NC-SA 4.0（为兼容 Antigravity-Manager 的 ShareAlike 要求），仅限个人非商业使用。
- 第三方来源与再许可说明见 [NOTICE.md](NOTICE.md)。
- 注意：仓库内 `docs/lite/` 截图与部分文档包含真实账号邮箱（私有仓库可接受）；
  若将来转为公开仓库，需先脱敏（邮箱替换为示例、截图用假数据重绘）。
