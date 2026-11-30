[中文](SECURITY.md) | [English](SECURITY.en.md)

# Security Policy

agy-switch is a **local tool**: it exposes no remote service, proxies no model traffic, and uploads
nothing. The boundaries below are both design constraints and the basis for severity triage.

## Trust boundaries

| Asset | Location | Protection |
| --- | --- | --- |
| agy credentials (access/refresh token, id_token) | `~/.gemini/antigravity-cli/antigravity-oauth-token`, account library | `0600` files; temp-file + `os.replace` writes; `0600` backups |
| Account library (multi-account credentials) | `~/.config/agy-switch/accounts.json` | `0600` file, `0700` dir, cross-process `flock` |
| Local Web UI / API | `127.0.0.1:3799` (loopback only) | Per-process session token, `Host` allowlist, `Origin` / `Sec-Fetch-Site` checks |
| Backups | `~/.config/agy-switch/backups/` | `0700`, newest 10 kept |
| Logs / audit | journald (Linux/WSL `systemd`) / `~/.config/agy-switch/logs/ui.log` (macOS `launchd`) | Actions are audited; no plaintext tokens |

## Design constraints (not vulnerabilities)

- Loopback only; non-loopback binds are rejected.
- No forwarding, interception, or replay of agy model requests; no proxy port.
- No binary patching, no process injection, no memory reads.
- The account library and backups are plaintext credentials on this machine: a local user who can
  read them could already read agy's own credential file.
- Same-user local processes are outside the isolation boundary: the page embeds the session token in
  its HTML and explicitly requesting `/api/export?creds=1` can export plaintext credentials (the
  default `/api/export` returns metadata only); but a same-user process able to call the local API
  could already read `accounts.json` / agy's credential file directly. The tool therefore does not
  promise protection against same-user local processes, and process isolation is not a security
  assumption.
- System keyring writes use stdin only (`security -i` on macOS and `secret-tool` on Linux, never passing tokens in process `argv`); missing system keyring under WSL is a known limitation (`AGYCRED=none` disables keyring calls).

## Defense in depth

- OAuth callback HTML is escaped and CSP-protected; manual callback paste requires a matching `state`.
- tmux pane/session names are validated and launch arguments are `shlex.quote`d.
- Token/quota Google API calls are restricted to Google HTTPS hosts with a response-size cap and 3xx redirects refused; the update check separately calls `api.github.com`. `/proc` scans are UID-scoped.
- Cache, quota cache, `accounts.json.bak`, and live-credential backups are tightened to `0600`; `/api` supports HEAD and rejects malformed `Content-Length`.

## Reporting a vulnerability

Please do **not** open a public issue with exploit details. Prefer GitHub private vulnerability
reporting (Security → Advisories → "Report a vulnerability"); if unavailable, open a detail-free
issue requesting a security contact.

Include: affected version, reproduction steps, impact (can another local user or a local web page
exploit it?), and suggested fixes.

## Supported versions

| Version | Supported |
| --- | --- |
| Latest release | ✅ |
| Older versions | Only if the issue also affects the latest release |
