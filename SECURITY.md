[中文](SECURITY.md) | [English](SECURITY.en.md)

# 安全策略

agykeep 是**本机工具**：不提供远程服务、不代理模型请求、不上传数据。下面的边界既是设计约束，
也是安全问题定级时的判断依据。

## 信任边界

| 资产 | 位置 | 保护 |
| --- | --- | --- |
| agy 登录凭据（access/refresh token、id_token） | `~/.gemini/antigravity-cli/antigravity-oauth-token`、账号库 | 文件 `0600`；写入走临时文件 + `os.replace`；备份 `0600` |
| 账号库（多账号凭据） | `~/.config/agykeep/accounts.json` | `0600`，目录 `0700`，跨进程 `flock` |
| 本地 Web UI / API | `127.0.0.1:3799`（仅回环） | 每进程会话令牌、`Host` 白名单、`Origin` / `Sec-Fetch-Site` 校验 |
| 备份 | `~/.config/agykeep/backups/` | `0700`，保留最近 10 份 |
| 日志/审计 | journald（Linux/WSL `systemd`）/ `~/.config/agykeep/logs/ui.log`（macOS `launchd`） | 动作写审计日志，不记录 token 明文 |

## 设计约束（不视为漏洞）

- 只监听回环地址；非回环绑定会被拒绝。
- 不转发、不截获、不重放 agy 的模型请求；没有代理端口。
- 不修改 agy 二进制、不注入进程、不读内存。
- 账号库与备份是本机明文凭据：能读这些文件的本机用户本来就能读 agy 自己的凭据。
- 本机同用户进程不在隔离边界内：页面会把会话令牌内嵌在 HTML 里，显式请求
  `/api/export?creds=1` 也能导出明文凭据（默认 `/api/export` 仅导出元数据）；
  但能调用本地 API 的同用户进程本来就能直接读 `accounts.json` / agy 凭据。因此本工具不承诺防住
  本机同用户进程，也不以进程隔离作为安全假设。
- 系统钥匙串写入统一走 stdin（macOS `security -i`、Linux `secret-tool`，绝不把凭据写入进程命令行参数 `argv`）；WSL 下不可用属已知限制（`AGYCRED=none` 可显式禁用）。

## 已做的纵深防御

- 登录只启动官方 `agy acp --login`：不在本机监听 OAuth 回调、不解析/兑换授权码；授权码原样转交官方 agy，临时 HOME 为 `0700`、凭据 `0600`，结束后清理。
- tmux pane / session 名称做格式校验，启动命令参数统一 `shlex.quote`。
- 不再直接发起任何 Google API 请求；额度由隔离 HOME 中的官方 `agy -p /usage` 子进程获取。仅版本检查访问 `api.github.com`，本机 `/api` 做会话令牌 / Host / Origin 校验并限制请求体；`/proc` 扫描只看当前 UID。
- 缓存、额度缓存、账号库 `.bak` 与 live 凭据备份统一收紧到 `0600`；`/api` 支持 HEAD 且拒绝非法 `Content-Length`。

## 报告漏洞

请**不要**公开提交包含利用细节的 issue。优先使用 GitHub 的私密漏洞报告
（Security → Advisories → "Report a vulnerability"）；若不可用，先开一个不含细节的 issue
说明「需要安全联系方式」。

报告请包含：影响版本、复现步骤、影响面（是否可被同机其他用户/本地网页利用）、修复建议。

## 支持范围

| 版本 | 支持 |
| --- | --- |
| 最新 release | ✅ |
| 更早版本 | 仅当问题也影响最新版时才处理 |

---
