[中文](CONTRIBUTING.md) | [English](CONTRIBUTING.en.md)

# Contributing

Thanks for improving agy-baton (formerly agy-switch). The project is a **multi-file Python package with static Web UI assets**;
every change must pass the local gate `./check.sh`.

## Development environment

- Linux, macOS, or WSL, Python 3.9+ (CI matrix covers `ubuntu-22.04` 3.9/3.12 and `macos-latest` 3.12).
- Optional: Node.js (web-JS syntax check), `ruff` (`pip install ruff`), Playwright + Chromium
  (documentation screenshots).
- Development does not require GitHub: `./check.sh` is the only hard gate.

## Code boundaries

- Backend lives in `agy_baton/*.py` (shared state in `state.py`, HTTP layer in `server.py`, CLI in
  `cli*.py`); frontend in `agy_baton/web/` (`index.html` + `style.css` + `js/*.js`, concatenated in
  filename order); tests in `tests/`; docs in `docs/`.
  Compatibility: `import agy_baton as agy` still reads/writes flat attributes (forwarded to the owning
  submodule); new code should use submodules directly.
- Standard library only; avoid new runtime dependencies and anything that needs compilation.
- **No reverse proxy, no interception/forwarding of agy request paths, no binary patching** — this is
  the project's safety red line.
- Third-party code is for ideas only: Antigravity-Manager et al. are CC BY-NC-SA / GPL; never copy
  their source. Record attribution in `NOTICE.md`.

## Tests and gate

```bash
./check.sh          # compileall + bash -n install.sh + web JS node --check + ruff + unittest
```

- New behaviour needs regression tests (`tests/test_*.py`, stdlib `unittest`).
- For bug fixes, write the reproducing assertion first.
- After changing docs or screenshots, regenerate: `python3 tools/screenshots.py` (synthetic data,
  no real accounts).
- Do not commit debug output, temporary files, real email addresses, or tokens.

## Commit and release workflow

1. Develop on a branch; commit messages state what changed and why.
2. Bump `VERSION` (in `agy_baton/state.py`) and the version notes in `README.md` / `README.en.md`; add a
   `CHANGELOG.md` entry.
3. `./check.sh` is green.
4. Commit and push; the pre-push hook runs `check.sh` again.
5. Release: `./install.sh --upgrade` (backs up the old app dir/launcher, swaps atomically, restarts the service, health-checks,
   rolls back on failure), then verify `/healthz` and the UI.
6. Tag: `git tag -a vX.Y.Z -m "agy-baton X.Y.Z" && git push --tags`.

## Documentation screenshots

Screenshots must use synthetic data to avoid leaking real accounts:

```bash
python3 tools/screenshots.py        # writes docs/screenshots/{zh,en}/
```

`tools/demo_env.py` builds an isolated fake account library, quotas, logs, and conversation store.

## License

By submitting you agree to license your contribution under
[CC BY-NC-SA 4.0](LICENSE). If your change includes third-party assets, state their origin and
license in the PR.
