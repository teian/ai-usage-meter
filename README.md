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
- **Secrets:** KWallet via the `org.kde.KWallet` D-Bus interface
  (`org.kde.kwalletd6`, falling back to `kwalletd5`). A `0600` file backend is
  available only when KWallet is absent.

## Secrets in KWallet

Credentials are stored as one UTF-8 JSON blob per account (OAuth access/refresh
tokens, expiry, provider extras):

- wallet: `kdewallet` (KWallet's default local wallet)
- folder: `AI Usage Meter`
- key: `account:<account_id>`
- entry type: `Stream` (raw bytes, visible in KWallet Manager)

No other application's entries are read. The wallet is opened lazily; if it is
locked, KWallet prompts and the call waits. Account names and layout live in
config; only secret material goes to the wallet.

```sh
ai-usage-meter doctor          # backend, service, wallet, folder
aum doctor                     # same, short alias
ai-usage-meter selftest        # round-trip a temporary secret
AUM_KWALLET_TEST=1 pytest tests/test_kwallet_integration.py
```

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
