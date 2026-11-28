# 安全策略 / Security Policy

agy-switch 是**本机工具**：不提供远程服务、不代理模型请求、不上传数据。下面的边界既是设计约束，
也是安全问题定级时的判断依据。

agy-switch is a **local tool**: it exposes no remote service, proxies no model traffic, and uploads
nothing. The boundaries below are both design constraints and the basis for severity triage.

---

## 中文

### 信任边界

| 资产 | 位置 | 保护 |
| --- | --- | --- |
| agy 登录凭据（access/refresh token、id_token） | `~/.gemini/antigravity-cli/antigravity-oauth-token`、账号库 | 文件 `0600`；写入走临时文件 + `os.replace`；备份 `0600` |
| 账号库（多账号凭据） | `~/.config/agy-switch/accounts.json` | `0600`，目录 `0700`，跨进程 `flock` |
| 本地 Web UI / API | `127.0.0.1:3799`（仅回环） | 每进程会话令牌、`Host` 白名单、`Origin` / `Sec-Fetch-Site` 校验 |
| 备份 | `~/.config/agy-switch/backups/` | `0700`，保留最近 10 份 |
| 日志/审计 | journald（systemd 用户服务） | 动作写审计日志，不记录 token 明文 |

### 设计约束（不视为漏洞）

- 只监听回环地址；非回环绑定会被拒绝。
- 不转发、不截获、不重放 agy 的模型请求；没有代理端口。
- 不修改 agy 二进制、不注入进程、不读内存。
- 账号库与备份是本机明文凭据：能读这些文件的本机用户本来就能读 agy 自己的凭据。
- 系统钥匙串在 WSL 下不可用属已知限制。

### 报告漏洞

请**不要**公开提交包含利用细节的 issue。优先使用 GitHub 的私密漏洞报告
（Security → Advisories → "Report a vulnerability"）；若不可用，先开一个不含细节的 issue
说明「需要安全联系方式」。

报告请包含：影响版本、复现步骤、影响面（是否可被同机其他用户/本地网页利用）、修复建议。

### 支持范围

| 版本 | 支持 |
| --- | --- |
| 最新 release | ✅ |
| 更早版本 | 仅当问题也影响最新版时才处理 |

---

## English

### Trust boundaries

| Asset | Location | Protection |
| --- | --- | --- |
| agy credentials (access/refresh token, id_token) | `~/.gemini/antigravity-cli/antigravity-oauth-token`, account library | `0600` files; temp-file + `os.replace` writes; `0600` backups |
| Account library (multi-account credentials) | `~/.config/agy-switch/accounts.json` | `0600` file, `0700` dir, cross-process `flock` |
| Local Web UI / API | `127.0.0.1:3799` (loopback only) | Per-process session token, `Host` allowlist, `Origin` / `Sec-Fetch-Site` checks |
| Backups | `~/.config/agy-switch/backups/` | `0700`, newest 10 kept |
| Logs / audit | journald (systemd user service) | Actions are audited; no plaintext tokens |

### Design constraints (not vulnerabilities)

- Loopback only; non-loopback binds are rejected.
- No forwarding, interception, or replay of agy model requests; no proxy port.
- No binary patching, no process injection, no memory reads.
- The account library and backups are plaintext credentials on this machine: a local user who can
  read them could already read agy's own credential file.
- Missing system keyring under WSL is a known limitation.

### Reporting a vulnerability

Please do **not** open a public issue with exploit details. Prefer GitHub private vulnerability
reporting (Security → Advisories → "Report a vulnerability"); if unavailable, open a detail-free
issue requesting a security contact.

Include: affected version, reproduction steps, impact (can another local user or a local web page
exploit it?), and suggested fixes.

### Supported versions

| Version | Supported |
| --- | --- |
| Latest release | ✅ |
| Older versions | Only if the issue also affects the latest release |
