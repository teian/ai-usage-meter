# KDE Store submission

store.kde.org has no supported publishing API; the product is created and
updated through the web form. The steps below are the whole flow.

## Existing product

The product already exists: <https://store.kde.org/p/2383311/> (created
2026-12-02). It currently has **Files (0)**; the 0.1.0 archive still needs to
be uploaded. The signed-in edit page is
<https://store.kde.org/p/2383311/edit/>; the files step is
`#add-product-form-t-2`.

The automation browser is not signed in, so the upload must be done from a
logged-in browser session. Everything else — product, title, category, source,
license, logo — is already in place.

## Product facts

| Field | Value |
| --- | --- |
| Edit URL | <https://store.kde.org/p/2383311/edit/> |
| Product ID | `2383311` |
| Title | `AI Usage Meter` |
| Category | **Plasma 6 Applets** (category id `706`) |
| Version | `0.1.0` (must match `KPlugin.Version` in `plasmoid/package/metadata.json`) |
| License | MIT |
| Original / modification | Original |
| Source code | `https://github.com/teian/ai-usage-meter` |
| Homepage | `https://github.com/teian/ai-usage-meter` |
| Logo | `assets/ai-usage-meter-512.png` |
| Upload file | `dist/ai-usage-meter-0.1.0.plasmoid` (built by `scripts/package-store.sh`) |

Build the upload archive first:

```sh
./scripts/package-store.sh
```

The archive root must be the contents of `plasmoid/package/` (`metadata.json`
at the root), not the directory itself. The script does this correctly.

## Listing description

Paste this into the store's description field:

```markdown
AI Usage Meter shows your AI coding subscription usage directly in the Plasma
panel: session and weekly limits, credits, balances, and reset times.

Providers: Claude, Codex, Gemini, Mistral, Ollama, OpenRouter, and z.AI. It
reuses the logins already stored by the Claude Code, Codex, Gemini, Mistral Vibe,
and Ollama CLIs; OpenRouter and z.AI take an API key. Secret material is never
written to the config file.

The 0.1.0 release includes the multi-provider panel widget, settings for
provider selection and refresh interval, KWallet key storage, and
rate-limit-aware refresh behavior.

* Independent project, not affiliated with the providers it reports on.
* Inspired by OpenUsage (MIT), rebuilt for Linux/KDE.
* Source: https://github.com/teian/ai-usage-meter
* Release: https://github.com/teian/ai-usage-meter/releases/tag/v0.1.0
```

## Changelog (store)

In the product's **Changelog** step use the title `Version 0.1.0` and paste
the text from
[kde-store-changelog-0.1.0.md](kde-store-changelog-0.1.0.md):

```markdown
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
```

## Steps

1. Sign in at <https://store.kde.org/> with a KDE Identity / OpenDesktop
   account (GitHub, Codeberg, or Google sign-in also works). Creating content
   requires one login; the browser may bounce through `opendesktop.org`, which
   is expected.
2. Open <https://store.kde.org/p/2383311/edit/> (the product already exists).
3. Step 1 — category: **Plasma 6 Applets** (`706`).
4. Step 2 — details: title, description above, version `0.1.0`, MIT license,
   source URL, original work, and the logo PNG.
5. Step 3 — files: upload `dist/ai-usage-meter-0.1.0.plasmoid`, version
   `0.1.0`. Give the file a short description such as
   `Plasma 6 applet, bundled Python backend`.
6. Save. Allow a few minutes; the product appears in Plasma's *Get New
   Widgets* after the store's cache refreshes.
7. Add the product URL (`https://store.kde.org/p/2383311/`) to `README.md`.

## Updating later

Open the product, upload the new `.plasmoid`, bump `KPlugin.Version` before
building, and add a short changelog entry. Existing installations discover the
update through *Get New Widgets*.

## Notes

- The product exists but has no downloadable file yet. Uploading the archive
  is the step that makes it usable from *Get New Widgets*.
- The name was checked against all 2,190 Plasma 6 products on 2026-12-02 and is
  free. "AI Usage", "AI Usage Monitor", and "AI Usage Widget" are taken.
