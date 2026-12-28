# Vendored dsh-wiki-notes (internal to dsh-kb-viz)

This directory contains the host, tools and CLI code of **dsh-wiki-notes 1.16.0** (MIT, author xyzOvO, upstream https://github.com/xyzOvO/dsh-wiki-notes), vendored so that the knowledge-base gateway is part of the single **dsh-kb-viz** plugin.

- Host entry: `lib/index.js` (called from `src/kb_viz_host.js` / production `src/index.js`).
- Browser bundle: `lib/client.js` was not copied here; its code is embedded inside `src/kb_viz_client.js` as `__wikiNotesModule`, with these changes:
  - the standalone `sidebar.panellist` and `main` registrations were removed — the knowledge-base UI is mounted as a tab in the single `dsh-kb-viz` panel;
  - `openPanel` points at `dsh-kb-viz` and asks that panel to switch to the knowledge-base tab;
  - hardcoded CSS colors were replaced with DSH theme tokens (`--dsw-alias-*`);
  - the upstream documentation URL string was replaced by the local label `AGENTS.md`.
- Runtime data (wiki-notes.config.json, calls.jsonl, scan cache) is intentionally not committed to this public repository; it is migrated into `vendor/wiki-notes/` on the local production install.
- Python bridge tools (`wiki_context` / `wiki_verify` / `wiki_observe`) keep their upstream behavior: they require `wiki-notes.config.json` with `bridge.toolsRoot` (containing `wiki_bridge.py`) and will report the upstream configuration error when that pipeline is absent.

License: see `LICENSE` in this directory. This code is third-party code used under the MIT license; the rest of dsh-kb-viz remains under its own license.
