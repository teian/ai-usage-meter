# AI Usage Meter

A KDE Plasma 6 widget for tracking AI coding subscription usage: session and
weekly limits, credits, balances, and reset times in one panel. Inspired by
[robinebers/openusage](https://github.com/robinebers/openusage) (MIT), but built
for Linux/KDE — macOS pieces (AppKit status item, Keychain, Sparkle,
UserNotifications) are replaced with their KDE equivalents.

AI Usage Meter is an independent project, not affiliated with OpenUsage.
Source code: <https://github.com/teian/ai-usage-meter>.

**Name availability (checked 2026-12-02):**

- KDE Store: exact name free. I scanned all 2,190 product names in the Plasma 6
  categories; "AI Usage", "AI Usage Monitor", and "AI Usage Widget" are taken,
  "AI Usage Meter" is not.
- GitHub: `ai-usage-meter` (org) and `aiusagemeter` are free.
- PyPI: `ai-usage-meter` and `aiusagemeter` are free.

## Stack

- **Backend/daemon:** Python 3.11+ (provider clients, OAuth, refresh loop, CLI).
- **UI:** pure QML Plasma 6 applet. No PySide QML plugin — Plasma loads applets
  as QML, and the daemon supplies data over a local JSON contract.
- **Credentials:** taken from an installed, already-authenticated CLI first.
  KWallet (via the `org.kde.KWallet` D-Bus interface, `org.kde.kwalletd6` then
  `kwalletd5`) holds only secrets that cannot be derived from a CLI. A `0600`
  file backend is available only when KWallet is absent.

## Credentials

Setup should not require logging in twice. For each provider, in order:

1. **The installed CLI's own login.** If the CLI is already authenticated, its
   credential store or local server is used directly. This is the normal path.
2. **Environment or provider config** (for example `OLLAMA_API_KEY`).
3. **KWallet**, for manual API keys and tokens the daemon has to own.
4. The `0600` file store, only when KWallet is unavailable.

| Provider | Primary source |
| --- | --- |
| Claude Code | `~/.claude/.credentials.json`; honors `CLAUDE_CONFIG_DIR` and `CLAUDE_SECURESTORAGE_CONFIG_DIR` |
| Codex | `codex app-server`, using the login in `~/.codex/auth.json`; honors `CODEX_HOME` |
| Ollama Cloud | local Ollama server `/api/balance` and `/api/me` after `ollama signin`; a bearer key is only a fallback |

```sh
ai-usage-meter providers       # show logins already set up by the CLIs
ai-usage-meter doctor          # backend, wallet, and detected provider logins
aum providers                  # short alias
ai-usage-meter selftest        # round-trip a temporary secret
AUM_KWALLET_TEST=1 pytest tests/test_kwallet_integration.py
```

`providers` prints only where the login lives, never the token.

## KWallet layout

Secrets that the daemon must own are stored as one UTF-8 JSON blob per account
(OAuth access/refresh tokens, expiry, provider extras):

- wallet: `kdewallet` (KWallet's default local wallet)
- folder: `AI Usage Meter`
- key: `account:<account_id>`
- entry type: `Stream` (raw bytes, visible in KWallet Manager)

No other application's entries are read. The wallet is opened lazily; if it is
locked, KWallet prompts and the call waits. Account names and layout live in
config; only secret material goes to the wallet.

## Plasma applet

The Plasma 6 applet package lives in `plasmoid/package`. Install or upgrade it
for the current user with:

```sh
./scripts/install.sh
```

The current package is a 0.1.0 preview: it installs and appears in the widget
picker, but the backend connection and provider views are still to come.

Build the KDE Store upload archive with:

```sh
./scripts/package-store.sh
```

Submission steps, listing copy, and the required store fields are in
[docs/kde-store.md](docs/kde-store.md).

## Status

Phase 0: secret storage, credential records, CLI diagnostics, and a valid
Plasma applet/package skeleton. Provider clients, the refresh daemon, and the
live applet views follow.
