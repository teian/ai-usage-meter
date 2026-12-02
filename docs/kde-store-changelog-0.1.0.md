Initial release.

- Plasma 6 panel applet with a compact usage gauge and provider popup.
- Supports Codex, Claude, Gemini, Mistral, Ollama Cloud, OpenRouter, and z.AI.
- Reuses existing CLI logins first; API keys can be stored in KWallet.
- Shows allowances, reset times, credits, balances, and local/account activity.
- Settings for provider selection, default provider, refresh interval, and
  KWallet keys.
- Conservative refresh behavior: five-minute minimum per provider,
  Retry-After handling, and backoff.
- Requires Plasma 6 and python3. The Python backend is bundled in the .plasmoid.
