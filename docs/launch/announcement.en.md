[中文](https://github.com/kamanager2012/agy-switch/blob/master/docs/launch/announcement.md) | [English](https://github.com/kamanager2012/agy-switch/blob/master/docs/launch/announcement.en.md)

# agy-switch v1.2.0 — a safe, no-proxy account switcher for Antigravity CLI

> **A no-proxy Antigravity CLI account switcher**: it only swaps the local login state (equivalent
> to switching accounts by hand), then switches and resumes the conversation in one action, with
> plan quota and token usage visible read-only.

This is the public launch release after v1.1.x. The runtime code is identical to v1.1.3; the main
change is that the project is now positioned and documented around **low risk / safety / no proxy**,
with the README rewritten in both Chinese and English (why the risk is low, capability overview,
screenshot gallery, install matrix, FAQ).

## Why it is worth using

- **Low risk** — no reverse proxy, no forwarding, no interception of agy model requests. The only
  thing it changes is this machine's
  `~/.gemini/antigravity-cli/antigravity-oauth-token`; the next `agy` process reads it through its
  normal startup path — **exactly equivalent** to logging out and logging in again by hand. No
  account sharing, no relay service.
- **Safe** — credentials only move between this machine and Google's OAuth endpoints; no telemetry,
  no cloud; the local Web UI binds to loopback only and requires a per-process session token;
  credential files are `0600`; upgrades roll back automatically on failure.
- **Convenient** — `agy-switch use 2` switches the account and then `exec`s `agy --continue`,
  resuming the same conversation. Already-running windows are left alone; use `--restart` when you
  need the switch to take over immediately.
- **Visible** — 5-hour / weekly quota, per-model quota, per-request logs, token usage and cost
  estimates, all rendered locally read-only. Nothing is uploaded or written back to the service.

## Features

| Capability | What you get |
| --- | --- |
| Switch + resume | `use` swaps the credential and `exec`s `agy --continue`; `--conversation <ID>` picks a conversation; `--restart` takes over existing windows |
| Account library | Adopt the current login / add via browser OAuth / import from cc-switch and Antigravity-Manager / groups & tags / export & restore |
| Quota & eligibility | 5-hour + weekly pools, per-model quota, reset countdowns, eligibility pre-check |
| Ledger & monitoring | Per-request log, token usage, cost estimates, usage analytics, `statusline` |
| Automation | Auto-switch on 429 / quota exhaustion (cooldown, max consecutive switches, idle guard, weekly-quota reserve), MCP, parallel profiles |
| Client | Local Web UI, desktop client window (Windows desktop / Start-Menu shortcuts), Chinese / English UI |

## Screenshots

| Accounts | Request logs |
| --- | --- |
| ![Accounts](https://raw.githubusercontent.com/kamanager2012/agy-switch/master/docs/screenshots/en/accounts.png) | ![Request logs](https://raw.githubusercontent.com/kamanager2012/agy-switch/master/docs/screenshots/en/requests.png) |

| Usage analytics | Settings |
| --- | --- |
| ![Usage](https://raw.githubusercontent.com/kamanager2012/agy-switch/master/docs/screenshots/en/usage.png) | ![Settings](https://raw.githubusercontent.com/kamanager2012/agy-switch/master/docs/screenshots/en/settings.png) |

## Install (Linux / WSL, Python 3.9+)

```bash
git clone https://github.com/kamanager2012/agy-switch.git && cd agy-switch
./install.sh --all        # CLI + local Web UI service + desktop launcher
agy-switch doctor         # environment self-check
agy-switch import         # adopt the current agy login
agy-switch use 2          # switch to account #2 and resume the latest conversation
```

CLI only (`./install.sh`) and service only (`./install.sh --systemd`) are available too. Upgrade with
`./install.sh --upgrade`, roll back with `./install.sh --rollback`. See the
[README](https://github.com/kamanager2012/agy-switch/blob/master/README.en.md) for details.

## Boundaries, stated plainly

- Multiple accounts are still subject to Google's terms of service and account risk checks. This
  tool removes the **extra** risk introduced by proxying / interception / sharing and brings the
  risk down to the same level as switching accounts manually. It cannot promise an account will never
  be flagged.
- Tokens and latency in the request log come from agy's local conversation logs; costs are estimated
  at public API prices; the account column is estimated from this tool's switch history (session logs
  do not record accounts, and external switches cannot be attributed). These are observations, not
  proxy measurements — marked with ≈ in the UI.
- Not affiliated with Google; non-commercial, CC BY-NC-SA 4.0; no account sharing or relay services.

**Docs**: [Chinese README](https://github.com/kamanager2012/agy-switch/blob/master/README.md) ·
[English README](https://github.com/kamanager2012/agy-switch/blob/master/README.en.md) ·
[Changelog](https://github.com/kamanager2012/agy-switch/blob/master/CHANGELOG.md)
