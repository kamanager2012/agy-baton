
> **Archive note**: this document is release copy from `v1.5.1` and earlier. Automated account rotation / auto-switch was removed in the `v1.5.2` compliance change; login and quota are now delegated to the official `agy acp --login` / `agy -p /usage`. The README and CHANGELOG at the repository root are authoritative.

[中文](https://github.com/kamanager2012/agykeep/blob/master/docs/launch/announcement.md) | [English](https://github.com/kamanager2012/agykeep/blob/master/docs/launch/announcement.en.md)

# agykeep v1.5.1 — a safe, no-proxy account keeper for Antigravity CLI

> **A no-proxy Antigravity CLI account keeper** (formerly `agy-baton` / `agy-switch`): it only swaps the local login state
> (equivalent to switching accounts by hand), then switches and resumes the conversation in one action, with
> plan quota and token usage visible read-only.

Now at **v1.5.1** ([Release](https://github.com/kamanager2012/agykeep/releases/tag/v1.5.1)): renamed to **`agykeep`** (`kamanager2012/agykeep`) to distinguish our strictly local tool from unrelated reverse-proxy projects, while providing seamless migration from `~/.config/agy-baton` or `~/.config/agy-switch`, keeping the `agy-baton` / `agy-switch` CLI aliases and `X-Agy-Baton-Token` / `X-Agy-Switch-Token` header compat, and automatically replacing legacy `agy-baton-ui` / `agy-switch-ui` and `com.agy-baton.ui` / `com.agy-switch.ui` services on upgrade. Building on v1.4.0's **native macOS & Linux desktop support** (`security -i` / `secret-tool`, `/proc`-less `ps`/`lsof`/`tmux`, Terminal.app / iTerm2 & Notification Center, `~/Applications/agykeep.app`), **cross-platform service CLI** (`uv tool` / `pipx` + `agykeep service`), **`--mini` quick-switcher (`380×540`)**, and **account sorting + pagination (`> 12`)** — backed by 372 automated tests; GitHub Actions CI is green across `ubuntu-22.04` (3.9 / 3.12) and `macos-latest` (3.12).

## Why it is worth using

- **Low risk** — no reverse proxy, no forwarding, no interception of agy model requests. The only
  thing it changes is this machine's
  `~/.gemini/antigravity-cli/antigravity-oauth-token`; the next `agy` process reads it through its
  normal startup path — **exactly equivalent** to logging out and logging in again by hand. No
  account sharing, no relay service.
- **Safe** — credentials only move between this machine and Google's HTTPS OAuth/quota endpoints
  (host-allowlisted with 3xx redirects refused); no telemetry, no cloud; the local Web UI binds to
  `127.0.0.1` only with a per-process session token and `Host` / `Origin` checks; credential & cache
  files are `0600`; `/api/export` excludes credentials by default; `./install.sh --upgrade` rolls
  back automatically on failure.
- **Convenient** — `agykeep use 2` switches the account and `exec`s `agy --continue`, resuming
  the same conversation. Already-running windows are left alone; use `--restart` or the Web UI
  session restart picker (`herdr` / `tmux` / bare terminals) when you want an immediate takeover.
- **Visible** — 5-hour + weekly dual-pool quotas, per-model breakdown, per-request ledger, token
  usage & 24h distribution/trend charts, and API-equivalent cost estimates — all rendered locally
  read-only.

## Features

| Capability | What you get |
| --- | --- |
| Switch + resume | `use` swaps the credential and `exec`s `agy --continue`; `--conversation <ID>` targets a conversation; `--restart` takes over & resumes |
| Account library | Adopt the current login / add via browser OAuth / import backups / groups & tags / metadata or credential export & restore |
| Quota & eligibility | Gemini / Claude 5h + weekly 4-bar pool views, reset countdowns, eligibility pre-check |
| Ledger & monitoring | Per-request log, token usage (24h bars, trend charts, cache hit rate), cost estimates (`≈`), `statusline` |
| Automation | Model-family-aware auto-switch on 429 / quota exhaustion (balanced fallback, per-family priority, cooldown, switch limit, weekly reserve), MCP, parallel profiles |
| Client & engineering | Local Web UI, standalone & `--mini` quick-switcher windows (EN/ZH, light/dark), account sorting & >12 pagination, zero-dep stdlib package, 372 tests |

## Screenshots

| Dashboard | Accounts (4-pool view) |
| --- | --- |
| ![Dashboard](https://raw.githubusercontent.com/kamanager2012/agykeep/master/docs/screenshots/en/dashboard.png) | ![Accounts](https://raw.githubusercontent.com/kamanager2012/agykeep/master/docs/screenshots/en/accounts.png) |

| Request logs | Usage analytics |
| --- | --- |
| ![Request logs](https://raw.githubusercontent.com/kamanager2012/agykeep/master/docs/screenshots/en/requests.png) | ![Usage](https://raw.githubusercontent.com/kamanager2012/agykeep/master/docs/screenshots/en/usage.png) |

| Settings & ops | Quick-switcher (`380×540`) |
| --- | --- |
| ![Settings](https://raw.githubusercontent.com/kamanager2012/agykeep/master/docs/screenshots/en/settings.png) | <img src="https://raw.githubusercontent.com/kamanager2012/agykeep/master/docs/screenshots/en/mini.png" alt="Quick-switcher mini window" width="260"> |

## Install (Linux / macOS / WSL, Python 3.9+)

```bash
# Option 1: uv / pipx (zero third-party dependencies)
uv tool install git+https://github.com/kamanager2012/agykeep
agykeep service install   # configures systemd --user or macOS launchd

# Option 2: git clone + installer
git clone https://github.com/kamanager2012/agykeep.git && cd agykeep
./install.sh --all        # CLI + background Web UI service + desktop launcher
agykeep doctor          # environment self-check
agykeep import          # adopt the current agy login
agykeep use 2           # switch to account #2 and resume the latest conversation
```

CLI-only (`./install.sh` / `./install.sh --no-service`) and service-only (`./install.sh --service`, `--systemd` alias) are available too. Upgrade
with `./install.sh --upgrade` (for legacy uv/pipx installs, run `uv tool install agykeep` or `pipx install agykeep`; legacy `~/.config/agy-baton` or `~/.config/agy-switch` stores migrate automatically and the `agy-baton` / `agy-switch` CLI aliases remain intact), roll back with `./install.sh --rollback`. See the
[README](https://github.com/kamanager2012/agykeep/blob/master/README.en.md) for details.

## Boundaries, stated plainly

- Multiple accounts are still subject to Google's terms of service and account risk checks. This
  tool removes the **extra** risk introduced by proxying / interception / sharing and brings the
  risk down to the same level as switching accounts manually. It cannot promise an account will never
  be flagged.
- Tokens and latency in the request log come from agy's local conversation logs; costs are estimated
  at public API prices; the account column is estimated from this tool's switch history (session logs
  do not record accounts, and external switches cannot be attributed). These are observations, not
  proxy measurements — marked with `≈` in the UI.
- Not affiliated with Google; non-commercial, CC BY-NC-SA 4.0; no account sharing or relay services.

**Docs**: [Chinese README](https://github.com/kamanager2012/agykeep/blob/master/README.md) ·
[English README](https://github.com/kamanager2012/agykeep/blob/master/README.en.md) ·
[Changelog](https://github.com/kamanager2012/agykeep/blob/master/CHANGELOG.md)
