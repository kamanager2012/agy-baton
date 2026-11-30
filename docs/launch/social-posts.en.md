# Social posts — English

Release page: <https://github.com/kamanager2012/agy-switch/releases/latest> (currently **v1.3.9**)
Screenshots: use `docs/launch/social-preview.en.png` and `docs/screenshots/en/*.png` (all synthetic `@example.com` data).

**Messaging rules**

- One-liner: a safe, no-proxy account switcher for Antigravity CLI — it only swaps the local login state
  (equivalent to switching by hand), then switches + resumes the conversation, with quota and usage
  visible read-only.
- Do say: low risk, safe, no proxy, no sharing, no telemetry, read-only, open source and free, zero-dependency Python stdlib package.
- Don't say: official product, ban-proof, proxy, relay, real measured proxy data, affiliated with Google, single stdlib file.
- Always add the boundary: multi-account use is still subject to Google's terms and risk checks; the
  risk is at the same level as switching accounts manually.

---

## X / Twitter（English）

> Tip: X downranks initial posts with outbound links. Put images in the main post and drop the GitHub link + install snippet in the immediate self-reply (or at the end of a thread).

### Option A: Single Punchy Post + Link in Reply (Best for Discovery)

**Main post**:

```text
Antigravity CLI (`agy`) only holds one Google login at a time. Juggling multiple accounts means logging out, browser re-auth, and dropping your active session.

I built `agy-switch` — strictly NO reverse proxy, NO request interception.

It just automates the boring manual step:
• Atomically swaps the local credential file (~/.gemini/antigravity-cli/antigravity-oauth-token)
• Switches account + `exec`s `agy --continue` in one command
• Shows 5h/weekly quotas, per-request token ledger, and 24h usage charts read-only

Zero-dependency Python 3.9+ stdlib package, loopback-only UI, no telemetry, 355 tests passing (v1.3.9).

Repo + 4-line install in reply 👇
(Still subject to Google ToS — same risk level as switching by hand, just without proxy risk.)
```

**Immediate self-reply**:

```text
Source & install (CC BY-NC-SA 4.0, Linux / WSL):
https://github.com/kamanager2012/agy-switch

Release v1.3.9:
https://github.com/kamanager2012/agy-switch/releases/latest

git clone https://github.com/kamanager2012/agy-switch.git && cd agy-switch
./install.sh --all
agy-switch doctor && agy-switch import
agy-switch use 2
```

**Recommended images**: `docs/launch/social-preview.en.png` (or 4-image grid: `docs/screenshots/en/dashboard.png`, `accounts.png`, `requests.png`, `usage.png`).

---

### Option B: 4-Tweet Builder Thread

**Tweet 1**

```text
Antigravity CLI (`agy`) only stores one Google account at a time.

Juggling Pro/Ultra/work accounts meant logging out, re-authing, and losing my active session multiple times a day.

So I built `agy-switch` (v1.3.9): a local, no-proxy account switcher that resumes the exact conversation in 1 command 🧵👇
```
(Attach: `docs/launch/social-preview.en.png` or `docs/screenshots/en/dashboard.png`)

**Tweet 2**

```text
Why NO reverse proxy?

Proxying means intercepting model traffic, rewriting headers, or sharing tokens — extra ban signals you don't need.

`agy-switch` never touches model requests. It atomically swaps `~/.gemini/antigravity-cli/antigravity-oauth-token` (`flock` + `os.replace`) and reads it back to verify — literally "log out → log in" automated.
```

**Tweet 3**

```text
What daily workflow looks like:

• `agy-switch use 2` swaps creds & `exec`s `agy --continue`
• Model-family-aware (Gemini / Claude) auto-switch & balanced fallback
• In-place restart picker for `herdr` / `tmux` / bare terminals
• Read-only 5h + weekly pool bars, per-request ledger, 24h usage charts
```
(Attach: `docs/screenshots/en/accounts.png`, `docs/screenshots/en/requests.png`, `docs/screenshots/en/usage.png`)

**Tweet 4**

```text
Engineering constraints:
• Zero-dependency Python 3.9+ stdlib package
• Loopback-only (`127.0.0.1`) UI with per-process session token & `0600` creds
• Atomic upgrades + auto-rollback (`./install.sh --upgrade`)
• 355 tests green on CI

Open source (CC BY-NC-SA 4.0), not affiliated with Google.
Still subject to Google's ToS/risk checks — no ban-proof claim.

https://github.com/kamanager2012/agy-switch
```

---

### Quick Reply Templates (for X comments)

- **"Can this get my account banned?"**
  > Multi-account usage always carries Google ToS/risk rules — nothing can promise "ban-proof". What `agy-switch` removes is the *extra* fingerprint/sharing risk from proxies and relays by keeping traffic 100% direct between `agy` and Google, equivalent to switching accounts by hand.
- **"Why not just use a local OpenAI/Anthropic proxy?"**
  > Proxies sit in the hot path, break when upstream CLI endpoints shift, and risk flaggable header/traffic mutations. `agy-switch` stays completely out of the model path.

---

## Show HN

**Title**: Show HN: agy-switch – a no-proxy account switcher for Antigravity CLI

**Text**:

Antigravity CLI (`agy`) stores exactly one Google login at a time in
`~/.gemini/antigravity-cli/antigravity-oauth-token`. If you use multiple accounts (different quotas,
work/personal), switching means logging out, re-authenticating in a browser, and losing the running
session.

`agy-switch` automates exactly that step and nothing more: it atomically replaces the local credential
file so the next `agy` process reads the new account through its normal startup path. There is no
reverse proxy, no request interception, no protocol rewriting, and no account sharing/relay. In
effect you get the manual "log out → log in again" flow, scripted, with the switch and `agy
--continue` combined into one command.

Because it never touches model traffic, it also can't break when endpoints change, and it doesn't
introduce proxy fingerprints/shared-account risk. Multi-account usage is still subject to Google's
terms and risk checks — this keeps the risk at the same level as switching by hand, not zero.

Beyond switching, it reads (never writes) local `agy` data: 5-hour/weekly and per-model quotas,
per-request logs, token usage and cost estimates (marked `≈`), plus model-family-aware auto-switch on
429/quota exhaustion, `herdr`/`tmux` session restart handling, a `statusline`, MCP tools, and
isolated parallel profiles.

Zero-dependency Python 3.9+ stdlib package, Linux/WSL, no telemetry, loopback-only Web UI, 355
automated tests, atomic `--upgrade`/`--rollback`. License: CC BY-NC-SA 4.0 (non-commercial).

Repo: https://github.com/kamanager2012/agy-switch

Happy to answer questions about the credential-swap locking, `herdr`/`tmux` handoff, or local session-log parsing.

---

## Reddit（按 subreddit 调整标题）

**Title**: I built a no-proxy account switcher for Antigravity CLI (switch + resume conversation, read-only quota/usage)

**Body**: 同 Show HN 前两段 + 一段功能列表 + 一句安装命令 + 一句免责声明。发布时按板块规则删减
（很多板不允许纯自推；优先回帖时附带，而不是单独发帖）。
