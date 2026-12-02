# AI Usage Meter 0.1.0

First public release of the Plasma 6 applet and its Python backend.

## Highlights

- **Seven providers:** Codex, Claude, Gemini, Mistral, Ollama, OpenRouter, and z.AI.
- **CLI-first credentials:** Claude, Codex, Gemini, and Ollama use the logins
  already stored by their CLIs. KWallet holds only secrets that cannot be
  derived from a CLI.
- **Panel and popup:** a compact percentage gauge plus a provider popup with
  allowances, reset times, credits, and local/account activity where available.
- **Settings:** enable or disable providers, choose the default compact
  provider, set the refresh interval (5–60 minutes), and store API keys in
  KWallet.
- **Conservative API client:** five-minute floor per provider, exact
  `Retry-After` handling, jittered backoff, and a descriptive User-Agent.
- **Self-contained applet:** the Python backend is bundled into the plasmoid;
  no separate pip install is needed to run the widget.

## Install

1. Download `ai-usage-meter-0.1.0.plasmoid` from the release assets.
2. Install it for the current user:

   ```sh
   kpackagetool6 --type Plasma/Applet --install ai-usage-meter-0.1.0.plasmoid
   ```

   Or use Plasma's widget picker / **Install from File…**.
3. Add **AI Usage Meter** to a panel, then right-click →
   **Configure AI Usage Meter**.
4. Requirements: Plasma 6 and `python3`.

Claude, Codex, Gemini, and Ollama read the logins already set up by their
CLIs. OpenRouter, z.AI, and Mistral need an API key; save it from the settings
dialog or in KWallet.

## Known limitations

- The KDE Store product [2383311](https://store.kde.org/p/2383311/) is
  created, but the 0.1.0 archive still needs to be uploaded from a signed-in
  store session.
- Claude's usage endpoint can return HTTP 429; the client respects the cooldown
  and keeps the last successful data.
- Mistral reads the Vibe CLI's undocumented billing routes; those may change.
- Gemini keeps its OAuth client credentials in the CLI. If the access token
  expires, run `gemini` once; advanced setups can set
  `GEMINI_OAUTH_CLIENT_ID` and `GEMINI_OAUTH_CLIENT_SECRET`.
- The Python backend is attached as a wheel and sdist but is not published on
  PyPI yet.

## Checksums

See `SHA256SUMS` among the release assets.
