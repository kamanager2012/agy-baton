[中文](https://github.com/kamanager2012/agy-switch/blob/master/docs/launch/announcement.md) | [English](https://github.com/kamanager2012/agy-switch/blob/master/docs/launch/announcement.en.md)

# agy-switch v1.3.9 — a safe, no-proxy account switcher for Antigravity CLI

> **A no-proxy Antigravity CLI account switcher**: it only swaps the local login state (equivalent
> to switching accounts by hand), then switches and resumes the conversation in one action, with
> plan quota and token usage visible read-only.

Now at **v1.3.9** ([Release](https://github.com/kamanager2012/agy-switch/releases/tag/v1.3.9)): since the initial public positioning in v1.2.0, `agy-switch` has grown into a zero-dependency multi-file Python standard-library package with atomic `--upgrade` / `--rollback`, dual-family (Gemini / Claude) model-aware auto-switching & balanced fallback, in-place session restart support (`herdr` / `tmux` / bare terminals), unified 4-bar 5h + weekly quota cards, 24h bar and trend usage analytics, and 355 automated tests.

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
- **Convenient** — `agy-switch use 2` switches the account and `exec`s `agy --continue`, resuming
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
| Client & engineering | Local Web UI & desktop window (EN/ZH, light/dark), zero-dependency Python stdlib package, 355 tests |

## Screenshots

| Dashboard | Accounts (4-pool view) |
| --- | --- |
| ![Dashboard](https://raw.githubusercontent.com/kamanager2012/agy-switch/master/docs/screenshots/en/dashboard.png) | ![Accounts](https://raw.githubusercontent.com/kamanager2012/agy-switch/master/docs/screenshots/en/accounts.png) |

| Request logs | Usage analytics |
| --- | --- |
| ![Request logs](https://raw.githubusercontent.com/kamanager2012/agy-switch/master/docs/screenshots/en/requests.png) | ![Usage](https://raw.githubusercontent.com/kamanager2012/agy-switch/master/docs/screenshots/en/usage.png) |

## Install (Linux / WSL, Python 3.9+)

```bash
git clone https://github.com/kamanager2012/agy-switch.git && cd agy-switch
./install.sh --all        # CLI + local Web UI service + desktop launcher
agy-switch doctor         # environment self-check
agy-switch import         # adopt the current agy login
agy-switch use 2          # switch to account #2 and resume the latest conversation
```

CLI-only (`./install.sh`) and service-only (`./install.sh --systemd`) are available too. Upgrade
with `./install.sh --upgrade`, roll back with `./install.sh --rollback`. See the
[README](https://github.com/kamanager2012/agy-switch/blob/master/README.en.md) for details.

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

**Docs**: [Chinese README](https://github.com/kamanager2012/agy-switch/blob/master/README.md) ·
[English README](https://github.com/kamanager2012/agy-switch/blob/master/README.en.md) ·
[Changelog](https://github.com/kamanager2012/agy-switch/blob/master/CHANGELOG.md)
