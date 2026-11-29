# agy-switch — one-command account switching for Antigravity CLI

[![License: CC BY-NC-SA 4.0](https://img.shields.io/badge/license-CC%20BY--NC--SA%204.0-lightgrey.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](https://www.python.org/)
[![Tests: 248](https://img.shields.io/badge/tests-274%20passing-brightgreen.svg)](#development--tests)
[![Platform: Linux / WSL](https://img.shields.io/badge/platform-Linux%20%7C%20WSL-informational.svg)](#compatibility--limits)

> 中文文档：[README.md](README.md)

A local manager for multiple [Antigravity CLI](https://antigravity.google) (`agy`) accounts:
**switching accounts and resuming the previous conversation is one continuous action**, plus quota
monitoring, a real token-usage ledger, auto-switch, a single-line status, MCP, and an optional local
Web UI.

- One Python standard-library file (`agy_switch.py`) — no third-party runtime dependencies, no
  reverse proxy, no request-path interception.
- Three ways to use it: the CLI, the local Web UI in a browser, or the **desktop client window**
  (`agy-switch app` with a standalone window and desktop / Start-Menu shortcuts).
- Credentials only move between this machine and Google's OAuth endpoints. No telemetry, no cloud.
- Non-commercial project, CC BY-NC-SA 4.0. Not affiliated with Google.

![Dashboard](docs/screenshots/en/dashboard.png)

## The problem

Antigravity CLI stores exactly one Google login at a time, in a plain local file:
`~/.gemini/antigravity-cli/antigravity-oauth-token`. Switching accounts usually means logging out,
going through the browser again, and losing the running session — which happens many times a day
when you juggle accounts or run out of quota.

`agy-switch` makes these trade-offs:

1. Keep a local account library; replace the credential file atomically
   (`os.replace` + `flock` + backup) and read it back to verify.
2. A running `agy` process caches its credentials in memory and is **not** hot-swapped. So switching
   means starting the *next* process with the new account in the *same* conversation: after a
   verified switch, the current terminal is `exec`'d into `agy --continue`
   (or `agy --conversation <ID>`).
3. Already-running windows keep the old account — that is expected. Use `--restart` for an explicit
   take-over (it interrupts the current turn).
4. Writes touch only credential files and the account library: no process injection, no proxying.

## Features

- **One-command switching** — CLI (`agy-switch use`), local Web UI, and desktop client window
  (card / list views).
- **Desktop client** — `agy-switch app` opens a standalone window via the browser's `--app` mode
  (no address bar, taskbar icon, Alt-Tab); `agy-switch app --install` installs Windows desktop /
  Start-Menu shortcuts and a WSL application-menu launcher.
- **Account library** — import the current `agy` login, add accounts via browser OAuth,
  batch-import from [cc-switch] / Antigravity-Manager, paste credential JSON, full export/restore;
  groups, tags, manual ordering, and filters.
- **Quota monitoring** — 5-hour / weekly pools (Gemini and Claude/GPT), per-model quotas
  (`fetchAvailableModels`), reset countdowns.
- **Eligibility pre-check** — accounts rejected by Google (e.g. region restrictions) are flagged;
  switching is still possible with `--force`.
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
- **Auto-switch** — on 429s in the log or exhausted 5-hour quota, switch to a better account with
  cooldown, hop limits, idle guard, weekly-quota reserve, and multiple selection strategies.
- **Status line** — `agy-switch statusline` can feed agy's statusLine.
- **MCP** — expose account lookup / picking / switching to orchestrators such as Claude Code or
  Codex (not a proxy).
- **Parallel instances** — `agy-switch run <account>` + `agy-switch profile` run another account in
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
- No binary patching, no request-path hooks, no TTFT / payload capture.
- No data upload; no account sharing, no relay service.

## Quick start

**Requirements:** Linux or WSL, Python 3.9+, `agy` installed and logged in at least once.

```bash
git clone https://github.com/kamanager2012/agy-switch.git
cd agy-switch

./install.sh                 # CLI only  → ~/.local/bin/agy-switch
./install.sh --systemd       # + Web UI service on 127.0.0.1:3799 (starts on boot)
./install.sh --desktop       # CLI + service + desktop / Start-Menu launcher
./install.sh --all           # CLI + service + desktop launcher
./install.sh --upgrade       # backup old binary → restart → health check; auto-rollback on failure
./install.sh --rollback      # restore the previous binary
./install.sh --uninstall     # remove the tool (keeps data); add --purge --yes to delete data
```

First run:

```bash
agy-switch doctor            # environment check (agy, credentials, logs, permissions, lock)
agy-switch import            # adopt the current agy login
agy-switch add               # add a second account via browser OAuth
agy-switch list              # accounts + quota
agy-switch use 2             # switch to account #2 and resume the latest conversation
```

## Common commands

| Command | Description |
| --- | --- |
| `agy-switch status` | Current account, quota, running agy sessions |
| `agy-switch list` / `ls` | Accounts (quota, credential expiry, eligibility) |
| `agy-switch use <index\|email\|id>` | Switch + resume the latest conversation (interactive default) |
| `agy-switch use --best` | Pick the best account by combined remaining quota |
| `agy-switch use 2 --conversation <ID>` | Switch and resume a specific conversation |
| `agy-switch use 2 --switch-only` | Switch only, do not launch agy (scripts) |
| `agy-switch use 2 --restart` | Take over: stop old sessions, restart and resume in place |
| `agy-switch use 2 --verify` | Run `agy models` after switching |
| `agy-switch conversations` | List local conversations (`conversation_summaries.db`) |
| `agy-switch conv [ID]` | Read a conversation |
| `agy-switch refresh [account]` | Refresh access tokens offline |
| `agy-switch quota` / `models` | Quota pools / per-model quota |
| `agy-switch usage --days 7` | Token ledger (`--md` exports Markdown) |
| `agy-switch watch` | Watch logs and auto-switch (`--dry-run` to rehearse) |
| `agy-switch statusline` | Single-line status (for agy statusLine) |
| `agy-switch app` / `app --install` | Desktop client window / install desktop & Start-Menu launchers |
| `agy-switch serve --open` | Open the local Web UI (browser tab) |
| `agy-switch mcp` | MCP stdio server (`--print-config` prints client config) |
| `agy-switch run <account> -- <agy args>` | Run another account in an isolated config dir |
| `agy-switch profile list\|start\|stop\|clone-config` | Manage parallel instances |
| `agy-switch backup` / `restore <tar.gz> --force` | Back up / restore library, login flow, quota history |
| `agy-switch import-am` / `import-ccswitch` | Import accounts from AM / cc-switch |
| `agy-switch dedupe` / `remove` | Merge duplicates / remove an account |
| `agy-switch doctor` | Full self-check |

See `agy-switch <command> --help` for every flag.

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
| An open window still uses the old account | In-memory credentials are not hot-swapped | Run `agy-switch use <account>` in a new terminal; exiting the old window is enough |
| It reverts to the old account later | The old session wrote its credentials back | The UI flags "switch reverted"; use `--restart` for an immediate take-over |

## Desktop client & Web UI

The Web UI is a local service (`agy-switch serve`, loopback only). The desktop client wraps the same
interface in a standalone application window:

```bash
agy-switch app                 # start the service and open the app window (browser --app mode)
agy-switch app --install       # install desktop / Start-Menu shortcuts and icons
agy-switch app --install --run # install, then open immediately
agy-switch app --browser edge --size 1360,940   # pick browser / window size
agy-switch serve --open        # or just open a browser tab
```

- **Windows (WSL)**: `app --install` creates desktop and Start-Menu shortcuts; double-click to open,
  with no console window, starting the WSL service on demand.
- **Linux / WSL desktops**: installs a `.desktop` launcher into the application menu.
- The window is only a shell around the Web UI: the backend is still the `127.0.0.1:3799` local
  service, and the security model is unchanged.

| Page | Contents |
| --- | --- |
| Dashboard | Account health ring, quota family cards, best-account picks, 7-day calls, token ledger summary, conversation resume |
| Accounts | Groups / tags / filters, card or list view, switching, details (masked token, reveal/copy) |
| Request Logs | Per-request ledger (Request Logs / Providers / Models tabs): time / app / provider / model / cost / new input / output / cache hit / cache write / hit rate / speed / TTFT / duration / status code; filter by model, window and status, paginated, click a row for request details and a link back to the conversation, toggle columns |
| Usage | Trends, 24-hour distribution, model share, per-model throughput, cost, project ranking, quota snapshots |
| Settings | General / Account / Advanced / About: language, auto-switch strategy, parallel instances, backup and self-check |

The header toggles light/dark theme and Chinese/English; when agy is running you can restart its
sessions from the header.

Service operations:

```bash
curl -fsS http://127.0.0.1:3799/healthz                 # health (loopback, no auth)
journalctl --user -u agy-switch-ui.service -f           # service + audit log
systemctl --user restart agy-switch-ui.service
```

## Auto-switch

`agy-switch watch` (or the Web UI settings) triggers on two signals:

- 429s / quota-exhausted errors in the agy log;
- 5-hour quota exhausted while weekly quota remains (`auto_switch_quota`).

It then picks a candidate by strategy (`best` / `priority` / `round_robin`), constrained by cooldown,
hop limit, idle guard, and weekly-quota reserve. Every action is written to the audit log;
`--dry-run` rehearses without touching credentials.

## Data and file layout

| Path | Contents |
| --- | --- |
| `~/.config/agy-switch/accounts.json` | Account library (credentials, groups/tags, settings, active account; `0600`) |
| `~/.config/agy-switch/quota_cache.json` | Quota cache |
| `~/.config/agy-switch/quota_history.jsonl` | Quota snapshots (usage trend) |
| `~/.config/agy-switch/usage-cache.json` | Token-ledger disk cache |
| `~/.config/agy-switch/backups/` | Manual / upgrade backups (newest 10 kept) |
| `~/.config/agy-switch/profiles/` | Parallel-instance config directories |
| `~/.gemini/antigravity-cli/antigravity-oauth-token` | Current agy credential (atomically replaced) |
| `~/.gemini/antigravity-cli/log/cli-*.log` | Call counts, account attribution and failure diagnostics for dashboard/settings |
| `~/.gemini/antigravity-cli/conversations/*.db` | Conversations and token usage (read-only) |
| `~/.gemini/antigravity-cli/conversation_summaries.db` | Conversation list (read-only) |

Isolation overrides: `AGY_SWITCH_HOME`, `AGY_GEMINI_DIR`, `AGY_SWITCH_LIVE`, `AGY_LOG_DIR`,
`AGY_CONVERSATIONS_DIR`, `AGY_CONVERSATION_DB`, `AGY_SWITCH_CACHE`.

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

See [SECURITY.md](SECURITY.md) for the threat model and vulnerability reporting.

## Compatibility & limits

- Linux / WSL; Python 3.9+ (standard library only; optional Pillow for icon export).
- agy changes over time: quota endpoints, log format, and credential structure are reverse-engineered.
  Run `agy-switch doctor` after upgrading agy. A conversation file that fails to parse is skipped and
  counted (shown at the top of the request log and in `doctor`), so one bad file cannot break a page.
- System keyring may be unavailable under WSL; agy itself falls back to file credentials, so switching
  still works.
- Already-running agy processes are never hot-swapped; use `--restart` when you need it immediately.
- Windows must be used through WSL (the desktop launcher depends on the WSL environment).

## Troubleshooting

| Symptom | Check |
| --- | --- |
| `agy-switch: command not found` | Is `~/.local/bin` on `PATH`? Re-run `./install.sh` |
| New sessions still use the old account | `agy-switch list` shows "file changed by X"; use `--restart` |
| Quota stuck at "unknown / refreshing" | `agy-switch doctor` for endpoint/network; `agy-switch refresh` |
| Web UI unreachable / 401 | Is the service running on port 3799? A restart invalidates the token — reload the page |
| Empty request log | Correct `AGY_CONVERSATIONS_DIR`? Does the conversation store contain `gen_metadata` rows? |
| Empty usage stats | Correct conversation-store path, or no generation records yet |
| Upgrade failed | `./install.sh --rollback`; check `/healthz` and the journal |

More investigation notes: [docs/audit](docs/audit).

## Development & tests

```bash
./check.sh        # local gate: py_compile + bash -n + inline JS node --check + ruff + unittest
python3 -m unittest discover -s tests -v    # 248 tests
```

- Single-file app: `agy_switch.py` (backend + inline frontend); tests in `tests/`.
- CI: GitHub Actions (Python 3.9 / 3.12, syntax checks, ruff, full test suite).
- Documentation screenshots are reproducible: `python3 tools/screenshots.py` generates Chinese and
  English sets from synthetic data (see [tools/demo_env.py](tools/demo_env.py)).
- Contribution workflow: [CONTRIBUTING.md](CONTRIBUTING.md).

## Documentation

| Document | Contents |
| --- | --- |
| [README.md](README.md) | 中文 README |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Contribution and release workflow (CN/EN) |
| [SECURITY.md](SECURITY.md) | Security model and reporting (CN/EN) |
| [CHANGELOG.md](CHANGELOG.md) | Version history |
| [docs/](docs/README.md) | Design, audit, and screenshot index |
| [docs/design/](docs/design/) | Reverse-engineering notes: credentials, quota API, competitor comparison |
| [docs/audit/](docs/audit/) | Production-readiness audits |
| [NOTICE.md](NOTICE.md) | Third-party attribution and license boundaries |

## License & credits

- Released under **CC BY-NC-SA 4.0** — non-commercial use only, attribution required, share-alike.
- UI patterns and switching behaviour reference
  [Antigravity-Manager](https://github.com/lbjlaq/Antigravity-Manager) (CC BY-NC-SA 4.0); the
  token-ledger approach comes from the author's own TokDash project (relicensed with consent).
- Icons: lucide (MIT).
- Not affiliated with Google. "Antigravity" is a trademark of Google LLC.

See [NOTICE.md](NOTICE.md) for the full attribution list.

[cc-switch]: https://github.com/farion1231/cc-switch
