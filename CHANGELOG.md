# Changelog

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
