# Changelog

## 0.2.4 — 2026-12-20

- The reset label now shows the exact local time next to the countdown, with
  the date added for resets more than a day away.

## 0.2.3 — 2026-12-20

- Added Claude Code CLI usage lookup in addition to the OAuth API. When
  `claude` is installed, its `/usage` output is merged with the API limits and
  used as a fallback when the API is unavailable.

## 0.2.2 — 2026-12-20

- Fixed the reset countdown freezing on an old value until the provider data
  changed. The label now updates continuously and reappears correctly after a
  window resets.
- Ignored unparseable reset timestamps instead of showing an invalid duration.

## 0.2.1 — 2026-12-08

- Fixed Ollama's usage contrast in the panel and popup. The gauge, allowance
  percentage, and chart adapt to the Plasma theme.

## 0.2.0 — 2026-12-08

- Added the **Show one indicator per provider** panel setting. It shows a gauge
  for each enabled provider with usage limits. Clicking a gauge opens that
  provider in the popup. The single-gauge mode is the default.

## 0.1.0 — 2026-12-02

First public release.

### Added

- Plasma 6 applet with a compact panel gauge and a provider popup.
- Codex, Claude, Gemini, Mistral, Ollama, OpenRouter, and z.AI providers.
- CLI-first credential discovery; KWallet and `0600` file fallbacks.
- Allowance, reset-time, credit, local-activity, and account-activity views.
- Settings page for provider selection, default provider, refresh interval,
  and KWallet API-key setup.
- Five-minute provider polling floor, `Retry-After` handling, jittered
  backoff, and a descriptive HTTP User-Agent.
- Bundled Python backend inside the `.plasmoid` package.
