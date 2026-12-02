# 从 Antigravity-Manager 里拆出「切号模块」 —— agy-switch 精简版说明


> **合规说明（v1.5.2）**：本文档是历史设计/审计记录，可能描述已被移除的自建 OAuth、Google 内部额度接口或自动切号；当前产品只通过官方 `agy acp --login` / `agy -p /usage`，不反代、不自动化账号轮换。以根目录 README / CHANGELOG 为准。
> 研究对象：`lbjlaq/Antigravity-Manager` v5.0.4（commit `9b6dfc1`），本地克隆在 `~/am-research/am`。
> 目标：只保留 **agy CLI 账号切换**，把反代（proxy）以及围绕反代长出来的东西全部拿掉，
> 落到本机已验证可用的 `~/agy-switch`（Python 标准库，无 Tauri/Rust 运行时依赖）。

## 一、AM 里真正的「切号模块」在哪

| 层 | 文件 | 作用 |
| --- | --- | --- |
| CLI 入口 | `src-tauri/src/modules/cli_handler.rs` | `switch/s`、`list/ls`、`current`、`import`；`--target` 默认 `"agy"`；`-c/--continue` 切完直接 `agy --continue`。先试本机 Manager HTTP API，失败才走离线直切 |
| 切号核心 | `src-tauri/src/modules/account.rs` → `switch_account()` | 校验账号 → `oauth::ensure_fresh_token()`（过期先续）→ 企业项目检查 → 设备指纹 → `integration.on_account_switch()` → 记录 current → 存盘 |
| 系统集成 | `src-tauri/src/modules/integration.rs` → `on_account_switch(target_ide = Some("agy"))` | 真正落盘的地方，见下 |
| OAuth | `src-tauri/src/modules/oauth.rs` | PKCE 授权、refresh、账号识别 |
| 额度 | `src-tauri/src/modules/quota.rs` | `retrieveUserQuotaSummary` + `loadCodeAssist`（我们已同样实现） |
| 反代（不要） | `src-tauri/src/proxy/` 约 **5.5 MB** | adapters / mappers / handlers / middleware / monitor / scheduler / cloudflared / proxy_db / payload_audit / token_stats… |

### AM 的 agy 切换到底写了什么

`on_account_switch(..., Some("agy"))`（`integration.rs:315` 附近）按顺序做四件事：

1. **系统钥匙串**（`write_to_system_keyring`，`integration.rs:557`）
   - Linux：`secret-tool store --collection=/org/freedesktop/secrets/collection/login`，
     再补一次默认集合；attributes 固定 `service=gemini username=antigravity`；
   - macOS：`security add-generic-password -s gemini -a antigravity -w go-keyring-base64:…`；
   - Windows：`CredWriteW`，target `gemini:antigravity`。
   - payload 结构：`{token:{access_token,token_type:"Bearer",refresh_token,expiry(RFC3339 微秒),expires_in:3599},auth_method:"consumer",id_token_email,id_token}`。
   - 失败**不阻断**，因为还有文件回退。
2. **文件凭据**（`write_to_file_credentials(account, sync_agy_cli = true)`，`integration.rs:846`）：
   - `~/.gemini/antigravity-cli/antigravity-oauth-token`（agy CLI 主凭据，0600）
   - `~/.gemini/jetski-standalone-oauth-token`（IDE/语言服务回退）
   - `~/.gemini/oauth_creds.json`（Gemini CLI 兼容格式，`expiry_date` 毫秒）
   - `~/.gemini/google_accounts.json`（`{active: 邮箱, old: []}`）
3. **读回核对**（`read_from_system_keyring_only()` + `verify_agy_credentials()`，`integration.rs:1149`）：
   只从钥匙串读（不允许文件回退），比较 refresh_token，不一致就报
   `"the switch was not confirmed"`。
4. **进程提示**：若 `agy` 在跑，通知里明确写
   `"Running agy sessions may still use and write back their previous credentials."`

另外 `switch_account` 还会处理 IDE 的 `device_profile`（storage.json 指纹）和「热切号」逻辑——
那是给 **Antigravity 桌面端 / IDE / ACP 插件** 的，agy CLI 用不到，精简版不移植。

## 二、精简版做了什么（`~/agy-switch`）

保留（与 AM 的 agy 切号语义对齐）：

| AM | 精简版实现 |
| --- | --- |
| 账号库 + current | `~/.config/agy-switch/accounts.json`（0600，active 字段） |
| OAuth PKCE / refresh | `LoginFlow` + `refresh_credential()`（agy 自带 client_id/secret） |
| 额度查询 | `fetch_quota()/parse_quota()`（同两个接口、同 UA 要求） |
| 写钥匙串 | `keyring_write()`：调 `agycred`（Rust/secret-service，5 MB 单文件），失败只提示不阻断 |
| 写 CLI 主凭据 | `write_live_credential()`：原子写 + fsync + `os.replace` + 0600 |
| `--full-sync` 兼容文件 | `write_full_sync_files()`：jetski-standalone / oauth_creds / google_accounts |
| 切完核对 | `switch_to()` 末尾比对 refresh_token，输出 `核对: ✓ 凭据一致` |
| 运行中会话提示 | 切换时统计 agy 进程数并警告；`--restart` 可结束这些会话 |
| CLI 习惯 | `switch/s`（=`use`）、`ls`（=`list`）、`current`（=`status`）、`-c/--continue` |

砍掉：

- `src-tauri/src/proxy/` 整个反代（5.5 MB，含 adapters/mappers/handlers/middleware/monitor）；
- 反代衍生模块：`cloudflared.rs`、`scheduler.rs`、`auto_switch.rs`、`proxy_db.rs`、
  `token_stats.rs`、`traffic` 监控、`tray.rs`、`lightweight.rs`；
- Antigravity IDE / 经典版的热切号、SQLite `state.vscdb` 注入、设备指纹写入；
- Tauri 壳：改用 systemd --user + 浏览器 WebUI（`agy-switch-ui.service`），无需
  webkit2gtk/Rust 编译链。

## 三、切号后「agy 没变」的三种情况（都已覆盖）

| 现象 | 原因 | 精简版的处理 |
| --- | --- | --- |
| 新开的 agy 显示新账号 | 正常 | 文件写入 + 读回核对 |
| 已经开着的 agy 会话/窗口还是旧账号 | 进程内存里的凭据不会热更新（AM 同样如此） | UI 顶部出现「重启 agy 会话」按钮；CLI `agy-switch use <账号> --restart` |
| 切完过一会儿又变回旧账号 | 旧会话刷新 token 时把旧凭据写回文件（AM 的注释明确警告） | `agy-switch list/status` 检测「文件里的账号 ≠ 上次切换的账号」并提示；`--restart` 根治 |

## 四、验证记录（2026-11-23，agy 1.5.15 / WSL）

```text
$ agy-switch switch acct-a --full-sync
✓ 已切换 → acct-a@example.com
  写入: ~/.gemini/antigravity-cli/antigravity-oauth-token
        ~/.gemini/jetski-standalone-oauth-token
        ~/.gemini/oauth_creds.json
        ~/.gemini/google_accounts.json
        钥匙串 ok · 兼容文件 3 个
  核对: ✓ 凭据一致

$ stat -c '%a %s' ~/.gemini/antigravity-cli/antigravity-oauth-token
600 587

$ agy -p "..."            # 新进程
log: OAuth: authenticated successfully as acct-a@example.com
```

- 钥匙串：`agycred status` → `service=gemini username=antigravity`，值 586 字节，邮箱正确；
- 新起 TUI 首屏直接显示 `acct-b@example.com`（切换后），说明新会话读的是文件凭据；
- 反证：正在跑的旧会话（18:38 启动）不会改标题栏账号，需要重启才刷新。

## 五、后续可选

- 钥匙串落到 `login` 集合（本机 gnome-keyring 只有 `Default_Keyring`，AM 注释提到 agy 在原生
  Linux 上只读 `login` 集合；WSL 下 agy 走文件，不影响本机）；
- 自动换号（`auto_switch.rs` 的思路）：按 5h/周剩余额度选最优账号，需要常驻小服务；
- 把 `agycred` 编译进安装脚本，换机时可一键重建。
