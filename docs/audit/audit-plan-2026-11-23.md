# agy-switch 第一性原理审计与优化方案（2026-11-23）

> 审计模式：只读取证 + 方案输出，不改代码。方法：回到本质目标逐层对照，只列**有证据的**发现。
> 本质目标（第一性）：**多账号下，一键把 agy 用上「当前最该用的那个账号」，并且随时知道每个账号还能用多少**。
> UI、日志解析、quota 拉取都只是手段；任何不服务这个目标的复杂度都是负资产。

## 0. 审计基线（已验证的事实）

| 项 | 状态 |
| --- | --- |
| 单文件 stdlib 实现，无 Tauri/Rust/反代 | ✓ 刻意取舍，部署成本 0 |
| 凭据原子写（fsync+chmod 0600+rename）、flock、备份 20 份 | ✓ `agy_switch.py:218-276` |
| 日志调用归属是**行级**（随 auth 行更新 email） | ✓ `:2180`，实测同文件跨账号无错归属 |
| 推荐算法排除 quota error/空额度/停用 | ✓ `recommend_account()` 逐项 continue |
| 用量页诚实标注「无 token 计数，统计调用+额度」 | ✓ 符合数据源现实 |
| AM 行为移植（keyring/full-sync/核对/-c 续接） | ✓ 已对齐并实测（am-rea.md §4/§7） |

## 1. 发现的问题（按严重度）

### P0-1 quota 拉取失败被显示为「正常」★当前线上实例
```text
实测：GET /api/state →
  acct-a@example.com   buckets=0  error=<urlopen error timed out>
  → statusOf(): quota_flat 为空 → vals=[] → min=null → 落到 return '正常'
```
- 根因 1（后端，审计时误判、执行时修正）：`fetch_quota()` 其实检查了 summary 的非 200
  （`if status != 200` 用的是 summary 状态，403 也会写 `ineligible_reason`），但该检查排在
  `loadCodeAssist` 之后——失败时白打一次后端请求；且网络层错误（status=0）返回的 error 只进了
  quota dict。**真正让用户看到「正常」的是前端**：
- 根因 2（前端）：`statusOf()` 把空额度当正常（`:statusOf` 尾部 fallthrough）。
- 影响：仪表盘健康环把「额度未知」算进 4/6 正常；acct-e 此前「时好时坏」（日志里 19:09 有 403
  `PERMISSION_DENIED "Verify your account to continue."`，稍后又能拉到 5 个桶）正是同一类误判。
- 注意：**推荐算法没这个问题**（已排除 error），只有状态/健康环显示层失真。

### P0-2 save_store 锁外写入竞态
- `save_store()` 自身不加锁（`:269`），靠调用方 `file_lock()`。
- 但 `ensure_fresh()`→`save_store()`、`fetch_quota()`→`save_store()` 发生在 **file_lock 之外**
  （`/api/state` 在 `with file_lock()` 块结束后才调 `state_payload`→`quota_all`，4 个工作线程并发）。
- ThreadingHTTPServer（`:2922`）下两个请求各自 `load_store()` 得到**不同快照**，交错 `atomic_write` → 后写覆盖前写（丢更新）。
- 概率低（30s 自动刷新 + 手动操作撞车）但真实存在；且 CLI 与 serve 跨进程 flock 只保护了「持锁内」的调用。

### P0-3 杂项（小）
- `GET /api/settings` 404（只有 POST；读靠 /api/state）。
- 错误响应也进 `_quota_cache`（TTL 120s）→ 状态卡错误显示最长滞后 2 分钟（可接受，但值得在 UI 标「上次失败」）。

### P1 价值缺口（不是缺陷，是离本质目标还差的一步）

**P1-1 调用失败在 UI 里不可见（数据其实就在日志里）**
```text
实测日志行：http_helpers.go:987] Failed to make code assist backend request
           (https://…v1internal:retrieveUserQuotaSummary): { "error": {"code":403, …} }
```
- `_parse_log_file` 目前只解析成功请求的 `URL:` 行；**失败行带 endpoint + 错误码/文案**，
  解析后即可得到「调用成功率、每账号错误数、错误原因」，acct-e 的 403 会直接显形。
- 这是零成本增量：同一个文件、同一遍扫描。

**P1-2 「一键切换」还差最后一米（UI → 新 agy 会话）**
- 现状：Web UI 切完号只能「复制命令」去终端跑 `agy -c`。
- 实测：`wt.exe` 存在于 `/mnt/c/Users/<WindowsUser>/AppData/Local/Microsoft/WindowsApps/wt.exe`
  → server 端可直接 spawn Windows Terminal 窗口跑 `agy --continue`，做到**真正一键**：
  点「切换并开新会话」→ 切号 → 弹出新终端 → 已续接最近对话。无需浏览器内嵌 TUI（那个偏航）。

**P1-3 账号管理缺两个轻功能**
- `disabled`（停用）后端字段与推荐排除已有，但**没有 UI 开关**；无自定义备注（custom label）。
- 多账号场景下「这个号是干嘛的」需要人记，违背多账号管理器的本意。

### P2 观测增强（可选，不阻塞）
- 用量页错误率趋势 / 按模型分布（model label 已在解析里）/ 小时×日热力图。
- 设置页加 quota TTL 调节；账号库脱敏导出。
- `doctor` 增强：把 P0 类问题变自检项（store 可写、锁、日志解析 smoke、quota error 透出）。

### P2 执行补记（0.3.0，用户指示"能借鉴的尽量直接借鉴 AM"）

- 界面语言整体移植 AM v5.0.4（React+antd+daisyUI 不可直接复用，提取设计模式重写）：StatsCard（图标+大数字）、
  AccountDonutGauge（SVG 分段环，138px/stroke10）、QuotaItem（22px 配额胶囊：15-20% 透明度余量填充、
  阈值色 emerald≥50/amber≥20/rose<20、重置倒计时 <1h 绿否则蓝）、GroupQuotaCard（Gemini/G4 Neon/Claude·GPT 家族分组）、
  BestAccounts（emerald/cyan 头带 + 百分比徽章 + 全宽切换按钮）、AccountCard 首字母渐变头像。
- 许可合规：AM 为 CC BY-NC-SA 4.0 → 个人内部使用 OK；README 与 am-rea.md 已注明出处与边界。
- 验收：五页 0 console error；DOM 实测 dashboard 4 statc/2 famhead/13 qpill，accounts 6 avatar/29 qpill/17 fam。

- 0.3.1 追加（开源化指示）：账号页 AM 交互补齐——搜索框、带计数筛选 chips、卡片/列表双视图（localStorage 记忆 + `?view=list` 深链）、
  添加账号弹窗（URL 框 + 打开/复制）。开源打包：LICENSE（CC BY-NC-SA 4.0 全文）、NOTICE.md（出处与借鉴边界）、
  .gitignore、git 仓库初始化（commit 752e755）。

## 2. 明确不做（第一性裁定）
- ❌ 反代 / token 计数：本地无数据源，恢复它=重新引入被裁掉的反代。
- ❌ 浏览器内嵌 TUI（xterm+pty）：重、偏离单文件本质，wt.exe 方案已够。
- ❌ 多文件重构：单文件是部署优势（`cp` 到 `~/.local/bin` 即用）。
- ❌ AM 的 IDE 热切换 / ACP / 中转站 / 安全风控：目标外。

## 3. 执行方案（建议顺序与验收）

> **执行状态（2026-11-23 21:40，agy-switch 0.2.1）：全部完成。**
> - P0-1 ✓ `statusOf` 对 quota.error/空额度 → 「额度拉取失败 / 额度未知」；健康环改 4 段
>   （正常/紧张/失败·停用·未知/异常）；筛选新增「拉取失败/停用」；fetch_quota 的 summary 检查提前
>   （失败时省一次 loadCodeAssist）；详情弹窗显示错误原文。回归：并发压测后 store 完整、6 账号凭据无损。
> - P0-2 ✓ `file_lock` 可重入（RLock+线程深度+flock 最外层）；`save_store` 统一进锁；
>   新增 `get_store()` 进程内规范缓存 + mtime 失效重载（CLI 写入可被 serve 感知）。
> - P0-3 ✓ `GET /api/settings`；doctor 新增锁自检/账号库权限/日志解析 smoke/额度拉取失败清单。
> - P1-1 ✓ 解析 `http_helpers.go:987] Failed to make code assist backend request` 失败行
>   （实测 15 条，全是 acct-e 的 403 PERMISSION_DENIED "Verify your account to continue."）：
>   调用记录标红+错误详情、筛选「仅看失败」、仪表盘成功/失败/成功率、账号卡失败数、详情 7 天失败。
> - P1-2 ✓ `POST /api/terminal/open`：服务端 spawn Windows Terminal 新标签跑 `agy -c/--conversation <ID>`
>   （wt.exe 端到端探针通过；live 实测弹出真实窗口并启动 `agy --continue`，PID 803015）。
>   仪表盘对话行「开新会话」、详情弹窗「开新会话(本账号)」；失败自动回退为复制命令。
> - P1-3 ✓ `POST /api/account/update`（停用/备注，30+ 字截断）；账号卡显示备注 tag、停用置灰；
>   详情弹窗保存备注/停用切换；实测停用后 acct-e 退出「最佳账号推荐」。
> - **P1-4 ✓（追加）原窗口切换（用户提出的 cc-switch 语义）**：先做对照实验证明被动换号不可行且会被写回撤销
>   （21:33 外部切 acct-b → 21:46:01 TUI `browser.go:265 token refreshed` 把 acct-a 写回覆盖；
>   A/B 实验 48s 无反应；19:46:06 的进程内换号实为 acct-e 403 后的**认证失败恢复重读**，不可按需触发）。
>   据此实现 tmux 原窗口重启：`agy_tmux_panes()` 探测 + `respawn_tmux_pane()` 同 pane 用新凭据跑 `agy -c`；
>   `--restart`/`/api/agy/restart`/`/api/switch` 全部 tmux-aware；`agy-switch tmux` 一键进入 tmux 模式；
>   state 新增 `switch_reverted`（写回覆盖检测）+ 仪表盘红色横幅；沙盒全链路实测（同 pane 换号+续接对话成功）。
> - 过程中发现并修复一个自引入回归：仪表盘 stat 卡引用了已更名的 `warn` 变量
>   （`ReferenceError`，页面空渲染），已改为 `warnLow/warnFail` 并加 headless console 检查进回归流程。

| 序 | 内容 | 验收 |
| --- | --- | --- |
| 1 | P0-1：`fetch_quota` 检查 summary 非 200 → 返回 error；`statusOf` 空 quota/error → 「额度拉取失败」(warn) 单列；健康环同口径 | 人为断网/超时账号显示「额度拉取失败」，不再算正常 |
| 2 | P0-2：`save_store` 进程内 RLock + 常驻 flock fd（可重入），消除锁外写 | 并发 10×`GET /api/state` + `POST /api/switch` 后 store 完整无损 |
| 3 | P0-3 + doctor：补 `GET /api/settings`；doctor 加自检项 | `doctor` 全绿 |
| 4 | P1-1：解析失败行 → 调用记录标红 + 账号/仪表盘成功率 | acct-e 历史 403 在表格可见并计数 |
| 5 | P1-2：`POST /api/terminal/open`（spawn wt.exe 跑 `agy -c`，转义校验 + fallback 复制） | 点按钮弹出新终端且登录为新账号 |
| 6 | P1-3：停用开关 + 备注（持久化，推荐已排除） | UI 可停用/恢复/备注 |

预计 1+2+3 ≈ 1 小时（正确性），4+5+6 ≈ 1.5 小时（价值）。全部可回滚（单文件 + git 未动的备份目录）。
