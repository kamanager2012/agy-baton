<div align="center">

# agykeep

**A no-proxy Antigravity CLI account keeper (formerly `agy-baton` / `agy-switch`): it only swaps the local login state (≈ how you would switch accounts yourself), then switches and resumes the conversation in one action, with quota and usage visible read-only.**

[![GitHub release](https://img.shields.io/github/v/release/kamanager2012/agykeep?color=blue&label=release)](https://github.com/kamanager2012/agykeep/releases)
[![CI](https://github.com/kamanager2012/agykeep/actions/workflows/ci.yml/badge.svg)](https://github.com/kamanager2012/agykeep/actions/workflows/ci.yml)
[![License: CC BY-NC-SA 4.0](https://img.shields.io/badge/license-CC%20BY--NC--SA%204.0-lightgrey.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](https://www.python.org/)
[![Tests: 327](https://img.shields.io/badge/tests-327%20passing-brightgreen.svg)](#development--tests)
[![Platform: Linux | macOS | WSL](https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20WSL-informational.svg)](#compatibility--limits)

[Why it is safe](#why-risk-is-low) · [Screenshots](#screenshots) · [Quick start](#quick-start) · [Features](#features) · [FAQ](#faq) · [Common commands](#common-commands) · [中文](README.md) · [Changelog](CHANGELOG.md)

</div>

A local manager for multiple [Antigravity CLI](https://antigravity.google) (`agy`) accounts. Unlike
proxy / relay setups, it **never touches model requests** — it only replaces this machine's agy login
credential, automating the same "log out → log in again" step you would do by hand, then combining
account switching with conversation resume in one action, with plan quota and token usage shown
read-only.

- **Low risk** — no reverse proxy, no forwarding or intercepting of agy requests; it atomically
  replaces the local credential file (equivalent to switching accounts manually). No account
  sharing, no relay.
- **Compliant by design** — login and quota are delegated to the official `agy` (`agy acp --login` /
  `agy -p /usage`); no Google-internal endpoints, no self-built OAuth, no automated account rotation;
  no telemetry, no cloud; the Web UI is loopback-only with a per-process session token; files are `0600`.
- **Convenient** — switching resumes the conversation; quota, per-request logs and token usage are
  shown read-only; MCP, parallel profiles, desktop window, and `380×540` mini switcher.
- **Lightweight** — a multi-file Python package (standard library only, no third-party runtime deps);
  after install it is one launcher plus one app directory.
- Non-commercial project, CC BY-NC-SA 4.0. Not affiliated with Google.

![Dashboard](docs/screenshots/en/dashboard.png)

## Screenshots

All 6 screenshots below (hero dashboard above + Accounts, Request Logs, Usage, Settings, and Mini Quick-Switcher) are generated from synthetic data by `python3 tools/screenshots.py` without real accounts; Chinese UI is under [docs/screenshots/zh](docs/screenshots/zh).

<table>
<tr>
<td align="center" width="50%"><img src="docs/screenshots/en/accounts.png" alt="Accounts: card / list views, groups and tags, sorting and pagination, switching and details" width="430"><br>Accounts: card / list views, sort &amp; pagination</td>
<td align="center" width="50%"><img src="docs/screenshots/en/requests.png" alt="Request log: per-request ledger with filters and estimated account attribution" width="430"><br>Request logs: per-request ledger</td>
</tr>
<tr>
<td align="center"><img src="docs/screenshots/en/usage.png" alt="Usage: trends, model share, project ranking" width="430"><br>Usage analytics</td>
<td align="center"><img src="docs/screenshots/en/settings.png" alt="Settings: language, official agy login and quota, parallel profiles, backup and self-check" width="430"><br>Settings &amp; ops</td>
</tr>
<tr>
<td colspan="2" align="center"><img src="docs/screenshots/en/mini.png" alt="Quick-switcher mini window: compact 380×540 popup showing Gemini/Claude 5h bars, best-switch and session restart" width="300"><br>Quick-switcher mini window (<code>agykeep app --mini</code> / <code>380×540</code>)</td>
</tr>
</table>

## The problem

Antigravity CLI stores exactly one Google login at a time, in a plain local file:
`~/.gemini/antigravity-cli/antigravity-oauth-token`. Switching accounts usually means logging out,
going through the browser again, and losing the running session — which happens many times a day
when you juggle accounts or run out of quota.

`agykeep` makes these trade-offs:

1. Keep a local account library; replace the credential file atomically
   (`os.replace` + `flock` + backup) and read it back to verify.
2. A running `agy` process caches its credentials in memory and is **not** hot-swapped. So switching
   means starting the *next* process with the new account in the *same* conversation: after a
   verified switch, the current terminal is `exec`'d into `agy --continue`
   (or `agy --conversation <ID>`).
3. Already-running windows keep the old account — that is expected. Use `--restart` for an explicit
   take-over (it interrupts the current turn).
4. Writes touch only credential files and the account library: no process injection, no proxying.

## Why risk is low

Think of it as a **manual account switcher, automated**: every time `agy` starts it reads the local
`~/.gemini/antigravity-cli/antigravity-oauth-token`; this tool only atomically replaces that
credential with another logged-in account, and the next `agy` process reads it through its normal
startup path — **exactly equivalent** to logging out and logging in again by hand.

What it explicitly does not do: forward or intercept model requests, modify request headers or the
protocol, share or relay accounts, or upload data.

| Dimension | agykeep | Proxy / relay setups |
| --- | --- | --- |
| Model request path | Does not pass through this tool; agy talks to Google directly | Forwarded through a local proxy, protocol / requests may be rewritten |
| Credentials & accounts | Swaps the local login state only, no sharing | Often shared accounts, account pools, relay services |
| Data | No telemetry, no cloud; logs parsed locally, read-only | May depend on proxy logs or cloud services |
| Extra risk | Only the terms / risk checks that apply to multi-account use | Proxy fingerprints, shared-account risk, etc. |

**Boundary, stated plainly:** multiple accounts are still subject to Google's terms of service and
account risk checks. This tool removes the extra risk introduced by proxying / interception /
sharing and brings the risk down to the same level as switching accounts manually — it cannot
promise an account will never be flagged.

Quota and usage are **read-only**: quota runs the official `agy -p /usage` in an isolated HOME,
usage is parsed from agy's local conversation logs and store on this machine; nothing is uploaded or
written back to the service.

## Features

| Capability | What you get |
| --- | --- |
| **Switch + resume** | `use` swaps the credential and then `exec`s `agy --continue` — one action; `--restart` takes over old windows |
| **Account library** | Adopt / add via official `agy acp --login` / import from cc-switch and Antigravity-Manager / groups & tags / export & restore |
| **Quota & usage** | Official `agy -p /usage` 5-hour + weekly pools, reset countdowns, per-request ledger and token usage |
| **Ledger & monitoring** | Per-request log, token usage, cost estimates, usage analytics, single-line status |
| **Integrations** | MCP tools, parallel instances, desktop client window (no auto-switching) |
| **Risk & security** | No proxy / no sharing / no telemetry, loopback-only listener + session token, backup / rollback, CN/EN UI |

- **One-command switching** — CLI (`agykeep use`), local Web UI, and desktop client window
  (card / list views).
- **Desktop client** — `agykeep app` opens a standalone window via browser `--app` mode
  (no address bar, taskbar icon, Alt-Tab); `agykeep app --mini` (or the header "Mini" button)
  opens a compact `380×540` quick-switcher. `agykeep app --install` installs `~/Applications/agykeep.app`
  on macOS, a `.desktop` launcher (with Mini action) on Linux, and Windows desktop / Start-Menu shortcuts on WSL.
- **Account library** — import the current `agy` login, add accounts via the official
  `agy acp --login`, batch-import from [cc-switch] / Antigravity-Manager, paste credential JSON,
  full export/restore; groups, tags, manual ordering, filters, preset / clickable-header sorting,
  and auto-pagination (`> 12`).
- **Quota monitoring** — runs the official `agy -p /usage` and displays 5-hour / weekly pools
  (Gemini and Claude/GPT) plus reset countdowns, read-only.
- **Refresh / re-login** — the official agy refreshes its own token; when login is required the UI
  tells you to run official `agy acp --login` instead of refreshing on your behalf.
- **Usage ledger** — real token usage (input / output / cached / thoughts) parsed from the agy
  conversation store (`gen_metadata`), costs estimated at public API prices.
- **Request log** — a per-request ledger shaped like cc-switch's usage page: tabs for
  Request Logs / Providers / Models, columns for time / app / provider / model / cost / new input /
  output / cache hit / cache write / hit rate / speed / TTFT / duration / status code / account,
  filterable by model, window, status and account, paginated; click a row for request details (with a
  link back to the conversation), and pick visible columns from the Columns menu (status and account
  are hidden by default). The account column is an **estimate** derived from this tool's switch
  history by time window (the session log has no account field, so switches made elsewhere cannot be
  attributed).
  Tokens and timestamps come from the agy session log `transcript_full.jsonl`; models and
  millisecond first-token / streaming durations come from the conversation store (`steps` +
  `gen_metadata`) — the same source cc-switch uses for agy (see NOTICE). agy does not record cache
  writes (—), costs come from a public price table, and speed / TTFT / duration are session-log
  data rather than proxy measurements, so they carry ≈.
- **Restart session picker** — "Restart agy sessions" first lists the running herdr / tmux / bare-terminal
  sessions (working directory, inferred conversation, pid) and lets you restart only the checked ones;
  it also searches saved conversations and resumes one with `agy --conversation <ID>` in a new window
  under the current account, instead of gambling on which conversation `agy -c` picks.
- **Manual switching** — switch to any account and resume the conversation in one action; no
  automated rotation or background quota-based switching (the official terms and CLI maintainer
  forbid automated account rotation).
- **Status line** — `agykeep statusline` can feed agy's statusLine.
- **MCP** — expose account lookup, recommendation and quota queries to orchestrators such as
  Claude Code or Codex; no switching tool (switching is manual only). Not a proxy.
- **Parallel instances** — `agykeep run <account>` + `agykeep profile` run another account in
  an isolated `--gemini_dir`.
- **Operations** — `doctor`, `backup` / `restore` (0600 tar.gz), `/healthz`, audit log, upgrade with
  automatic rollback; the Web UI auto-checks GitHub Releases (notice only, no self-update) and surfaces
  connection loss / page script errors.
- **Security** — loopback only, per-process session token, Host / Origin / Sec-Fetch-Site checks,
  `0600` files and `0700` directories.
- **Bilingual** — Web UI and CLI help in Chinese and English (`--lang en`).

### What it does not do

- **No reverse proxy** (no forwarding or intercepting of `agy` model requests) — avoids abuse
  detection and account bans.
- **No automated account rotation / background switching**; switching is manual only.
- No Google-internal quota/eligibility endpoints, no forged User-Agent, no self-built OAuth.
- No binary patching, no request-path hooks, no TTFT / payload capture.
- No data upload; no account sharing, no relay service.

## Quick start

> **Seamless upgrade from `agy-baton` / `agy-switch`**: `v1.5.1` settles on the **`agykeep`** name. Running `./install.sh --upgrade` (or re-running `./install.sh`) atomically migrates `~/.config/agy-baton/` or `~/.config/agy-switch/` stores to `~/.config/agykeep/`, replaces legacy `agy-baton-ui` / `agy-switch-ui` and `com.agy-baton.ui` / `com.agy-switch.ui` services with `agykeep-ui`, and keeps `agy-baton` / `agy-switch` as compatible CLI aliases. A plain `uv tool` / `pipx` reinstall keeps reading the legacy directory but does not copy it; run `./install.sh --upgrade` first if you want the migration.

**Requirements:** Linux, macOS, or WSL, Python 3.9+, `agy` installed and logged in at least once.

Option 1 (`uv` / `pipx`, zero third-party dependencies):

```bash
uv tool install git+https://github.com/kamanager2012/agykeep
# or: pipx install git+https://github.com/kamanager2012/agykeep
agykeep doctor && agykeep import
agykeep service install    # configures systemd --user (Linux/WSL) or launchd (macOS)
```

Option 2 (git clone + installer, shortest path):

```bash
git clone https://github.com/kamanager2012/agykeep.git && cd agykeep
./install.sh --all
agykeep doctor && agykeep import
```

| Install option | Command | What you get |
| --- | --- | --- |
| CLI only | `./install.sh` or `./install.sh --no-service` | `~/.local/bin/agykeep` (`AGYKEEP_NO_SERVICE=1` skips service setup) |
| CLI + Web UI service | `./install.sh --service` (`--systemd` alias) | `127.0.0.1:3799`, auto-start (`systemd --user` or macOS `launchd`) |
| CLI + service + launcher | `./install.sh --desktop` / `--all` | Desktop / `.app` / Start-Menu icons |
| Upgrade | `./install.sh --upgrade` | Backup old app dir/launcher → atomic swap → restart → version-checked health check; auto-rollback on failure (`uv tool install agykeep` / `pipx install agykeep` when installed that way) |
| Rollback | `./install.sh --rollback` | Restore the previous app dir and launcher (also supports rolling back a migrated 1.2.x single-file install) |
| Uninstall | `./install.sh --uninstall` | Remove CLI, service, launchers and app dir, keep data (`--purge --yes` deletes data) |

The installer supports `--sha256 <digest>`: get the release tree digest from `python3 tools/release_digest.py`, then verify on install.

First run:

```bash
agykeep doctor            # environment check (agy, credentials, logs, permissions, lock)
agykeep import            # adopt the current agy login
agykeep add               # add a second account via official `agy acp --login`
agykeep list              # accounts + quota
agykeep use 2             # switch to account #2 and resume the latest conversation
```

## Common commands

| Command | Description |
| --- | --- |
| `agykeep status` | Current account, quota, running agy sessions |
| `agykeep list` / `ls` | Accounts (quota, credential expiry, re-login flags) |
| `agykeep use <index\|email\|id>` | Switch + resume the latest conversation (interactive default) |
| `agykeep use --best` | Pick the best account by combined remaining quota |
| `agykeep use 2 --conversation <ID>` | Switch and resume a specific conversation |
| `agykeep use 2 --switch-only` | Switch only, do not launch agy (scripts) |
| `agykeep use 2 --restart` | Take over: stop old sessions, restart and resume in place |
| `agykeep use 2 --verify` | Run `agy models` after switching |
| `agykeep conversations` | List local conversations (`conversation_summaries.db`) |
| `agykeep conv [ID]` | Read a conversation |
| `agykeep refresh [account]` | Run the official agy `/usage` once so it refreshes the token |
| `agykeep quota` | Official `agy -p /usage` pools (`models` is retired) |
| `agykeep usage --days 7` | Token ledger (`--md` exports Markdown) |
| `agykeep watch` | Read-only log watch with notices; never switches |
| `agykeep statusline` | Single-line status (for agy statusLine) |
| `agykeep app` / `app --mini` / `app --install` | Desktop window / `380×540` mini switcher / install OS launcher (`.app` / `.desktop` / Win shortcuts) |
| `agykeep service status\|install\|restart\|uninstall` | Cross-platform background UI service (`systemd --user` or macOS `launchd`) |
| `agykeep serve --open` | Open the local Web UI (browser tab) |
| `agykeep mcp` | MCP stdio server (`--print-config` prints client config) |
| `agykeep run <account> -- <agy args>` | Run another account in an isolated config dir |
| `agykeep profile list\|start\|stop\|clone-config` | Manage parallel instances |
| `agykeep backup` / `restore <tar.gz> --force` | Back up / restore the library and quota history |
| `agykeep import-am` / `import-ccswitch` | Import accounts from AM / cc-switch |
| `agykeep dedupe` / `remove` | Merge duplicates / remove an account |
| `agykeep doctor` | Full self-check |

See `agykeep <command> --help` for every flag.

## How switching and resuming work

| Fact | Consequence |
| --- | --- |
| agy reads `antigravity-oauth-token` on every start | After the swap, **new** processes use the new account |
| A running agy caches its refresh token in memory | Open windows do not hot-swap, and may write stale credentials back |
| Conversation history is account-independent (`conversations/<ID>.db`) | Switching does not lose history; `agy --continue` resumes it |
| `use` execs into `agy -c` in an interactive terminal | Switching + resuming become one command, one action |

Three common situations:

| Symptom | Cause | Handling |
| --- | --- | --- |
| A new agy uses the new account | Normal | File written and verified |
| An open window still uses the old account | In-memory credentials are not hot-swapped | Run `agykeep use <account>` in a new terminal; exiting the old window is enough |
| It reverts to the old account later | The old session wrote its credentials back | The UI flags "switch reverted"; use `--restart` for an immediate take-over |

## Desktop client & Web UI

The Web UI is a local service (`agykeep serve`, loopback only). The desktop client wraps the same
interface in a standalone application window:

```bash
agykeep app                 # start the service and open the app window (browser --app mode)
agykeep app --mini          # open a compact 380×540 quick-switcher (/#/mini)
agykeep app --install       # install OS launchers (macOS .app / Linux .desktop / WSL Win shortcuts)
agykeep app --install --run # install, then open immediately
agykeep app --browser edge --size 1360,940   # pick browser / window size
agykeep serve --open        # or just open a browser tab
```

- **macOS**: `app --install` builds `~/Applications/agykeep.app` for Spotlight / Dock; natively supports Terminal.app / iTerm2, `security -i` Keychain, and Notification Center.
- **Windows (WSL)**: `app --install` creates desktop and Start-Menu shortcuts; double-click to open, with no console window, starting the WSL service on demand.
- **Linux desktops**: installs a `.desktop` launcher into the application menu (including a Mini quick-switcher action).
- The window is only a shell around the Web UI: the backend is still the `127.0.0.1:3799` local service, and the security model is unchanged. Use the header "Mini" button anytime to open `#/mini`.

| Page | Contents |
| --- | --- |
| Dashboard | Account health ring, quota family cards, best-account picks (Gemini / Claude / balanced), current-account quota, conversation resume |
| Accounts | Groups / tags / filters, card or list view, `⋯` & clickable-header sorting, >12 auto-pagination, switching, details (masked token, reveal/copy) |
| Request Logs | Per-request ledger (Request Logs / Providers / Models tabs): time / app / provider / model / cost / new input / output / cache hit / cache write / hit rate / speed / TTFT / duration / status code; filter by model, window and status, paginated, click a row for request details and a link back to the conversation, toggle columns |
| Usage | Trends, 24-hour distribution, model share, per-model throughput, cost, project ranking, quota snapshots |
| Settings | General / Account / Advanced / About: language, official agy login & quota notes, parallel instances, backup and self-check |

The header toggles light/dark theme, Chinese/English, and the Mini quick-switcher; when agy is running you can restart its sessions from the header.

Service operations (cross-platform `agykeep service`):

```bash
curl -fsS http://127.0.0.1:3799/healthz                 # health (loopback, no auth)
agykeep service status                               # inspect platform service (systemd / launchd)
agykeep service restart                              # restart service (or install / uninstall)
# Linux/WSL logs: journalctl --user -u agykeep-ui.service -f
# macOS LaunchAgent logs: ~/.config/agykeep/logs/ui.log
```

## Why there is no auto-switch

`agykeep` deliberately does **not** offer automated account rotation or background quota switching:

- Google's [Antigravity Terms](https://antigravity.google/terms) prohibit using Antigravity OAuth
  tokens in third-party software, repurposing the service as a raw model proxy, or sharing/pooling accounts;
- the Antigravity CLI maintainers explicitly forbid automated account rotation and background
  orchestrators in [antigravity-cli#1493](https://github.com/google/antigravity-cli/issues/1493);
- automated rotation upgrades the risk of manual switching into account-risk territory, which
  conflicts with this project's boundary of "no proxy, no sharing, no extra risk".

So `agykeep watch` only reads the agy log and prints a notice that an account may be low on quota;
it never changes credentials. You switch manually through the CLI / Web UI (`agykeep use`). This is a
product boundary, not an omission.

## Data and file layout

| Path | Contents |
| --- | --- |
| `~/.config/agykeep/accounts.json` | Account library (credentials, groups/tags, settings, active account; `0600`) |
| `~/.config/agykeep/quota_cache.json` | Quota cache |
| `~/.config/agykeep/quota_history.jsonl` | Quota snapshots (usage trend) |
| `~/.config/agykeep/usage-cache.json` | Token-ledger disk cache |
| `~/.config/agykeep/backups/` | Manual / upgrade backups (newest 10 kept) |
| `~/.config/agykeep/profiles/` | Parallel-instance config directories |
| `~/.gemini/antigravity-cli/antigravity-oauth-token` | Current agy credential (atomically replaced) |
| `~/.gemini/antigravity-cli/log/cli-*.log` | Call counts, account attribution and failure diagnostics for dashboard/settings |
| `~/.gemini/antigravity-cli/conversations/*.db` | Conversations and token usage (read-only) |
| `~/.gemini/antigravity-cli/conversation_summaries.db` | Conversation list (read-only) |

Isolation overrides: `AGYKEEP_HOME`, `AGY_GEMINI_DIR`, `AGYKEEP_LIVE`, `AGY_LOG_DIR`,
`AGY_CONVERSATIONS_DIR`, `AGY_CONVERSATION_DB`, `AGYKEEP_CACHE`.

## Security model

- **Loopback only**: non-loopback binds are rejected; the systemd user service is optional.
- A random per-process session token is embedded in the page; unauthorized requests get 401/403.
- `Host` allowlist (anti-DNS-rebinding), `Origin` check, and `Sec-Fetch-Site` check (page navigation
  allows `same-site`; APIs allow only `same-origin/none`).
- Credential files are `0600`, config/backup directories `0700`; writes go through temp files +
  `os.replace`; cross-process `flock`.
- Backups before writes, read-back verification after switches, automatic rollback on failed
  upgrades, restorable backups.
- No telemetry, no proxy port, no binary patching; `--lang` / settings stay local.

See [SECURITY.en.md](SECURITY.en.md) for the threat model and vulnerability reporting.

## Compatibility & limits

- Linux, macOS, and WSL; Python 3.9+ (standard library only; optional Pillow for icon export; macOS is verified on `macos-latest` CI and mocked unit tests rather than physical Mac GUI hardware).
- agy changes over time: the `agy -p /usage` output, log format, and credential structure may change.
  Run `agykeep doctor` after upgrading agy. A conversation file that fails to parse is skipped and
  counted (shown at the top of the request log and in `doctor`), so one bad file cannot break a page.
- System keyring writes use stdin on macOS (`security -i`) and Linux (`secret-tool`) — never via `argv`, and `AGYCRED=none` disables them; keyring is unavailable under WSL, where agy itself falls back to file credentials so switching still works.
- Already-running agy processes are never hot-swapped; use `--restart` when you need it immediately.
- Windows must be used through WSL (the desktop launcher depends on the WSL environment).

## Troubleshooting

| Symptom | Check |
| --- | --- |
| `agykeep: command not found` | Is `~/.local/bin` on `PATH`? Re-run `./install.sh` |
| New sessions still use the old account | `agykeep list` shows "file changed by X"; use `--restart` |
| Quota stuck at "unknown" | Trigger a refresh in the UI or run `agykeep quota` (official `agy -p /usage`); if it still fails, `agykeep refresh` lets the official agy renew the token |
| Web UI unreachable / 401 | Is the service running on port 3799? A restart invalidates the token — reload the page |
| Empty request log | Correct `AGY_CONVERSATIONS_DIR`? Does the conversation store contain `gen_metadata` rows? |
| Empty usage stats | Correct conversation-store path, or no generation records yet |
| Upgrade failed | `./install.sh --rollback`; check `/healthz` and the journal |

More investigation notes: [docs/audit](docs/audit).

## FAQ

**How risky is it? Why "low risk"?**

Because it works like a manual account switcher: no reverse proxy, no forwarding, no request
interception. The only thing it changes is the local agy credential file, and the next process reads
it through the normal startup path — identical to logging out and logging in again by hand. Login and
quota are performed by the official agy itself; there is no account sharing and no relay service, so
it does not introduce proxy fingerprints or request rewriting. Boundary: multiple accounts are still
subject to Google's terms and account risk checks; automated rotation is especially risky, which is
why this tool is manual-only and cannot promise an account will never be flagged. See
[Why risk is low](#why-risk-is-low) and [Why there is no auto-switch](#why-there-is-no-auto-switch).

**How does this relate to cc-switch / Antigravity-Manager?**

It is an independent project with no code dependency. You can adopt their account libraries via
`import-ccswitch` / `import-am`. They focus on multi-tool configuration switching or protocol
proxying; this tool only does agy account switching + conversation resume, and explicitly avoids
reverse proxying (third-party attribution in [NOTICE.md](NOTICE.md)).

**Does switching lose the current conversation?**

No. Conversation history is not bound to an account; in an interactive terminal `agykeep use`
directly `exec`s `agy --continue`, resuming the most recent conversation by default, and
`--conversation <ID>` picks a specific one. Already-running windows keep their old account until restarted.

**Windows / macOS?**

Linux, macOS, and Windows (via WSL) are supported: macOS integrates natively with `security -i` Keychain, Notification Center, Terminal.app / iTerm2, `launchd`, and `~/Applications/agykeep.app` (verified on GitHub Actions `macos-latest` CI); Windows runs through WSL with desktop and Start-Menu shortcuts.

**Any data collection or upload?**

None. No telemetry, no cloud; credentials are used only on this machine by the official `agy`;
the Web UI listens on loopback only.

**Are the cost and account columns in the request log accurate?**

Tokens and latency come from agy's local conversation logs; costs are estimated at public API
prices; the account column is estimated from this tool's switch history (session logs do not record
accounts, and external switches cannot be attributed). These are observations, not proxy
measurements — marked with ≈ in the UI.

**Can I run several accounts at the same time?**

Yes. `agykeep run <account> -- <agy args>` together with `agykeep profile` runs parallel
instances in isolated `--gemini_dir`s; switching the default account does not affect them.

**What if quota / logs stop working after an agy upgrade?**

Quota APIs, log formats and the credential shape are reverse-engineered. Run `agykeep doctor`
after upgrading agy; unparseable conversation files are skipped and counted instead of breaking the
page, and updates may be needed.

## Development & tests

```bash
./check.sh        # local gate: compileall + bash -n + web JS node --check + ruff + unittest
AGYCRED=none python3 -m unittest discover -s tests -v    # 327 tests
```

- Package layout: `agykeep/` (modules split by responsibility + `web/` assets), launcher `bin/agykeep`, tests in `tests/`.
- Install layout: app package in `~/.local/share/agykeep/app`, launcher in `~/.local/bin/agykeep`; upgrades swap the app
  directory atomically and keep `app.bak` for `--rollback`.
- CI: GitHub Actions (`ubuntu-22.04` Python 3.9/3.12 + `macos-latest` Python 3.12, syntax checks, ruff, full test suite, and isolated install/service/app/uninstall smoke checks).
- Documentation screenshots are reproducible: `python3 tools/screenshots.py` generates Chinese and
  English sets from synthetic data (see [tools/demo_env.py](tools/demo_env.py)).
- Contribution workflow: [CONTRIBUTING.en.md](CONTRIBUTING.en.md).

## Documentation

| Document | Contents |
| --- | --- |
| [README.md](README.md) | 中文 README |
| [CONTRIBUTING.en.md](CONTRIBUTING.en.md) · [CONTRIBUTING.md](CONTRIBUTING.md) | Contribution and release workflow (English / 中文) |
| [SECURITY.en.md](SECURITY.en.md) · [SECURITY.md](SECURITY.md) | Security model and reporting (English / 中文) |
| [CHANGELOG.md](CHANGELOG.md) | Version history |
| [docs/](docs/README.md) | Design, audit, and screenshot index |
| [docs/design/](docs/design/) | Historical design notes: credentials, early endpoint research, competitors (incl. removed capabilities) |
| [tools/](tools/) | Synthetic demo data and screenshot generators |
| [docs/audit/](docs/audit/) | Production-readiness audits |
| [NOTICE.md](NOTICE.md) | Third-party attribution and license boundaries |

## License & credits

- Released under **CC BY-NC-SA 4.0** — non-commercial use only, attribution required, share-alike.
- UI patterns and switching behaviour reference
  [Antigravity-Manager](https://github.com/lbjlaq/Antigravity-Manager) (CC BY-NC-SA 4.0);
  session-log parsing for the request log references [cc-switch] (MIT); the
  token-ledger approach comes from the author's own TokDash project (relicensed with consent).
- Icons: lucide (MIT).
- Not affiliated with Google. "Antigravity" is a trademark of Google LLC.

See [NOTICE.md](NOTICE.md) for the full attribution list.

[cc-switch]: https://github.com/farion1231/cc-switch
