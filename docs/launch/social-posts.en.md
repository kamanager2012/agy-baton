# Social posts — English

Release page: <https://github.com/kamanager2012/agy-switch/releases/tag/v1.2.0>
Screenshots: use `docs/screenshots/en/*.png`; confirm no real emails / tokens before posting.

**Messaging rules**

- One-liner: a safe, no-proxy account switcher for Antigravity CLI — it only swaps the local login state
  (equivalent to switching by hand), then switches + resumes the conversation, with quota and usage
  visible read-only.
- Do say: low risk, safe, no proxy, no sharing, no telemetry, read-only, open source and free.
- Don't say: official product, ban-proof, proxy, relay, real measured proxy data, affiliated with Google.
- Always add the boundary: multi-account use is still subject to Google's terms and risk checks; the
  risk is at the same level as switching accounts manually.

---

## X / Twitter（English thread）

**Tweet 1**

agy only supports one Google account at a time. Switching means logging out, re-authing, losing the
running session — many times a day if you juggle quotas.

I built agy-switch: a no-proxy account switcher for Antigravity CLI.

github.com/kamanager2012/agy-switch

**Tweet 2**

How it works: agy reads `antigravity-oauth-token` on every start. agy-switch just atomically swaps
that file — no reverse proxy, no request interception, no account sharing.

Effectively: "log out → log in again", automated. Same risk profile as switching by hand.

**Tweet 3**

Then it makes switching + resuming one action:

`agy-switch use 2` → switches the account, `exec`s `agy --continue` in the same terminal.

Plus read-only quota (5h/weekly, per-model), per-request logs, token/cost ledger, auto-switch,
statusline, MCP, parallel profiles, desktop window.

**Tweet 4**

Linux/WSL, Python 3.9+, single stdlib file, no runtime deps, no telemetry, loopback-only UI.

Open source, non-commercial (CC BY-NC-SA 4.0), not affiliated with Google.

Release: github.com/kamanager2012/agy-switch/releases/tag/v1.2.0

Multi-account use is still subject to Google's terms/risk checks — no guarantee.

---

## Show HN

**Title**: Show HN: agy-switch – a no-proxy account switcher for Antigravity CLI

**Text**:

Antigravity CLI (`agy`) stores exactly one Google login at a time in
`~/.gemini/antigravity-cli/antigravity-oauth-token`. If you use multiple accounts (different quotas,
work/personal), switching means logging out, re-authenticating in a browser, and losing the running
session.

agy-switch automates exactly that step and nothing more: it atomically replaces the local credential
file so the next `agy` process reads the new account through its normal startup path. There is no
reverse proxy, no request interception, no protocol rewriting, and no account sharing/relay. In
effect you get the manual "log out → log in again" flow, scripted, with the switch and `agy
--continue` combined into one command.

Because it never touches model traffic, it also can't break when endpoints change, and it doesn't
introduce proxy fingerprints/shared-account risk. Multi-account usage is still subject to Google's
terms and risk checks — this keeps the risk at the same level as switching by hand, not zero.

Beyond switching, it reads (never writes) local agy data: 5-hour/weekly and per-model quota,
per-request logs, token usage and cost estimates (marked ≈), plus auto-switch on 429/quota
exhaustion, a statusline, MCP tools, and isolated parallel profiles.

Single Python stdlib file, Linux/WSL, no runtime dependencies, no telemetry, loopback-only Web UI.
License CC BY-NC-SA 4.0 (non-commercial).

Repo: https://github.com/kamanager2012/agy-switch

Happy to answer questions about the credential-swap/RBAC bits or the log/session parsing.

---

## Reddit（按 subreddit 调整标题）

**Title**: I built a no-proxy account switcher for Antigravity CLI (switch + resume conversation, read-only quota/usage)

**Body**: 同 Show HN 前两段 + 一段功能列表 + 一句安装命令 + 一句免责声明。发布时按板块规则删减
（很多板不允许纯自推；优先回帖时附带，而不是单独发帖）。
