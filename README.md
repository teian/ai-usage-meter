# AI Usage Meter

A KDE Plasma 6 widget for tracking AI coding subscription usage: session and
weekly limits, credits, balances, and reset times in one panel. Inspired by
[robinebers/openusage](https://github.com/robinebers/openusage) (MIT), but built
for Linux/KDE — macOS pieces (AppKit status item, Keychain, Sparkle,
UserNotifications) are replaced with their KDE equivalents.

AI Usage Meter is an independent project, not affiliated with OpenUsage.
Source code: <https://github.com/teian/ai-usage-meter>.

## Releases

Download `ai-usage-meter-0.2.4.plasmoid` from the
[0.2.4 release](https://github.com/teian/ai-usage-meter/releases/tag/v0.2.4)
and install it with `kpackagetool6`. The release also includes a wheel and
source distribution for the Python package.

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
| Claude | `~/.claude/.credentials.json`; honors `CLAUDE_CONFIG_DIR` and `CLAUDE_SECURESTORAGE_CONFIG_DIR` |
| Codex | `codex app-server`, using the login in `~/.codex/auth.json`; honors `CODEX_HOME` |
| Gemini | `~/.gemini/oauth_creds.json` from the Gemini CLI Google login; honors `GEMINI_CLI_HOME` |
| Mistral | the Mistral Vibe CLI's OAuth sign-in through `vibe-app-server`; `MISTRAL_API_KEY`, `$VIBE_HOME/.env`, or a KWallet entry is only a fallback |
| Ollama | local Ollama server `/api/balance` and `/api/me` after `ollama signin`; a bearer key is only a fallback |
| OpenRouter | `OPENROUTER_API_KEY`, `OPENROUTER_API_KEY_FILE`, or a KWallet entry |
| z.AI | `ZAI_API_KEY` (also `Z_AI_API_KEY`, `ZHIPUAI_API_KEY`), a key file, or a KWallet entry |

Vibe keeps its OAuth tokens in the system keyring and renews them itself; the
widget only asks it for request headers and never stores a token. If Vibe is
installed but not signed in, click **Sign in to Mistral…** in the popup or run
`aum login mistral`. Both start Vibe's own browser sign-in, so the Vibe CLI is
signed in as well.

OpenRouter and z.AI have no login to reuse beyond an API key. Store
their keys, and a Mistral key if you do not use Vibe, in KWallet under the
`AI Usage Meter` folder as
`openrouter-api-key`, `zai-api-key`, and `mistral-api-key` (legacy folder
`ai-usage` is also read). Gemini API keys cannot read subscription quota, so
Gemini uses the CLI's Google login.

Where a CLI provides a safe non-interactive usage view, it is queried in
addition to the provider API and merged with the result. Claude Code is read
through the OAuth endpoint and, when `claude` is installed, also through
`claude -p /usage --output-format json --no-session-persistence`; the CLI
result is also used as a fallback if the endpoint is unavailable. Codex is
natively read through `codex app-server`, and Ollama prefers the local server
signed in by the Ollama CLI. The Gemini and Mistral Vibe CLIs have no
non-interactive usage command, and OpenRouter and z.AI have no CLI, so those
providers use their APIs.

Mistral's allowance is read from the same undocumented billing routes the Vibe
CLI uses (`/v1/billing/budget` and `/v1/billing/subscription`). The account or
key needs the `see_org_inference_usage` permission; a permission error is reported
without hiding the plan.

Where the Gemini CLI uses its encrypted file fallback
(`gemini-credentials.json`), install the optional `gemini` extra
(`pip install .[gemini]`) or the distro's `python3-cryptography`; otherwise the
plain legacy `oauth_creds.json` is used.

The Gemini CLI owns its OAuth client credentials. If its access token has
expired, run `gemini` once; the widget picks up the refreshed file. Advanced
setups can let the widget refresh it directly by setting
`GEMINI_OAUTH_CLIENT_ID` and `GEMINI_OAUTH_CLIENT_SECRET` (the values are
embedded in the Gemini CLI).

```sh
ai-usage-meter providers       # show logins already set up by the CLIs
ai-usage-meter doctor          # backend, wallet, and detected provider logins
aum providers                  # short alias
ai-usage-meter selftest        # round-trip a temporary secret
AUM_KWALLET_TEST=1 pytest tests/test_kwallet_integration.py
```

`providers` prints only where the login lives, never the token.

## Usage snapshot

The applet runs one command, which prints the snapshot and refreshes it when it
is older than the allowed age:

```sh
aum status --json --max-age 240   # what the applet runs every 5 minutes
aum refresh                       # fetch all providers and write the snapshot
aum refresh --provider claude     # fetch one provider
aum status --json --no-refresh    # read the last snapshot only
```

Snapshots are written atomically to `$XDG_STATE_HOME/ai-usage-meter/status.json`
(`0600`). A separate long-running daemon is optional.

## Rate limits

Provider clients are deliberately conservative:

- at most one provider lookup per **5 minutes**, shared across applet instances
  by a file lock;
- `Retry-After` and rate-limit reset headers are honored exactly; a `429` is
  never retried before the server's deadline;
- other failures use exponential backoff with jitter;
- requests carry a descriptive `User-Agent` and short timeouts.

The applet reads the local snapshot every 5 minutes and only asks a provider to
refresh when the snapshot is older than 4 minutes. A manual refresh still
respects the provider's 5-minute floor.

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

The installer bundles the Python backend into the applet, so no separate pip
install is needed for the widget. It requires `python3`.

The applet supports all seven providers end-to-end:

- **Claude** — subscription windows, scoped limits, usage credits, plan,
  reset times, and local seven-day token activity.
- **Codex** — subscription windows from `codex app-server`, plan, reset times,
  and local seven-day token activity.
- **Gemini** — Code Assist quota buckets per model, plan, and reset times.
- **Mistral** — Vibe & Studio and API monthly allowances, plan, reset time,
  and a pay-as-you-go marker.
- **Ollama** — included credits or legacy windows, plan, reset time, and
  account-wide seven-day cost, requests, tokens, and per-model usage.
- **OpenRouter** — credits, key limit, budget, free-request quota, and 30-day
  activity by day and model.
- **z.AI** — GLM Coding Plan session and weekly windows, web-search quota,
  plan, and reset times.

The panel shows a single compact gauge by default. Enable **Show one indicator
per provider** to see a gauge for each enabled provider with usage limits.
Click a gauge to open that provider in the popup. The popup also lists enabled
providers that still need setup.

Right-click the applet and choose **Configure AI Usage Meter** to:

- enable or disable each provider;
- show one panel indicator per provider;
- choose the provider shown in the compact panel gauge;
- set the refresh interval (5–60 minutes);
- store OpenRouter, z.AI, Mistral, or Ollama API keys in KWallet.

The same keys can be written from a terminal, reading the secret from stdin:

```sh
printf '%s\n' "$OPENROUTER_API_KEY" | aum key set openrouter
```

Build the KDE Store upload archive with:

```sh
./scripts/package-store.sh
```

Submission steps, listing copy, and the required store fields are in
[docs/kde-store.md](docs/kde-store.md).

## Status

Claude, Codex, Gemini, Mistral, Ollama, OpenRouter, and z.AI are
implemented end-to-end with CLI-first credentials, rate-limit-aware polling,
the JSON snapshot contract, and the multi-provider Plasma applet. Settings
(enable/disable providers, refresh interval) and packaging polish follow.
