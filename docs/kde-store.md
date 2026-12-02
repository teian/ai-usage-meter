# KDE Store submission

store.kde.org has no supported publishing API; the product is created and
updated through the web form. The steps below are the whole flow.

## Product facts

| Field | Value |
| --- | --- |
| Store URL to open | <https://store.kde.org/product/add> |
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

Providers: Claude Code, Codex, Gemini, Mistral, Ollama Cloud, OpenRouter, and
Z.ai. It reuses the logins already stored by the Claude Code, Codex, Gemini,
and Ollama CLIs; Mistral, OpenRouter, and Z.ai take an API key. Secret material
is never written to the config file.

**Status: 0.1.0 is an early preview.** Claude Code, Codex, Gemini, and Ollama
Cloud use the logins already stored by their CLIs; Mistral, OpenRouter, and
Z.ai use an API key. Settings are under active development. Watch the
repository for the first feature-complete release.

* Independent project, not affiliated with the providers it reports on.
* Inspired by OpenUsage (MIT), rebuilt for Linux/KDE.
* Source: https://github.com/teian/ai-usage-meter
```

## Steps

1. Sign in at <https://store.kde.org/> with a KDE Identity / OpenDesktop
   account (GitHub, Codeberg, or Google sign-in also works). Creating content
   requires one login; the browser may bounce through `opendesktop.org`, which
   is expected.
2. Open <https://store.kde.org/product/add>.
3. Step 1 — category: **Plasma 6 Applets** (`706`).
4. Step 2 — details: title, description above, version `0.1.0`, MIT license,
   source URL, original work, and the logo PNG.
5. Step 3 — files: optional for a name reservation. To publish the preview
   now, upload `dist/ai-usage-meter-0.1.0.plasmoid` and keep the same version
   string. If the wizard insists on a file, upload it; otherwise the listing
   can stay fileless until the first real release.
6. Submit. Allow a few minutes; the product appears in Plasma's *Get New
   Widgets* after the store's cache refreshes.
7. Copy the resulting `https://store.kde.org/p/<id>/` URL into `README.md`.

## Updating later

Open the product, upload the new `.plasmoid`, bump `KPlugin.Version` before
building, and add a short changelog entry. Existing installations discover the
update through *Get New Widgets*.

## Notes

- The wizard may require a downloadable file before it finishes. If it does,
  either upload the built preview package or stop and publish once the first
  working release exists. A fileless listing still reserves the name but gives
  visitors nothing to download.
- The name was checked against all 2,190 Plasma 6 products on 2026-12-02 and is
  free. "AI Usage", "AI Usage Monitor", and "AI Usage Widget" are taken.
