# Obsidian Vault Indexing — Implementation Plan

## 1. Current State

- `config.VAULT_PATH` = `C:\Users\user\local_indexer\vault\KnowledgeVault` (config.py:97)
- `vault/vault_builder.py` already implements `VaultBuilder`:
  - `build_vault(roots)` wipes + recreates the vault, creates `.obsidian/` config, then hardlinks eligible files from each root (zero disk overhead; falls back to copy). Eligibility uses `should_link` (DOCUMENT_EXTS, not SKIP_EXTS, <= MAX_FILE_SIZE_MB).
  - `generate_mocs()` writes `MOCs/By Extension.md` (links by extension) and `MOCs/Projects.md` (links by top-level folder).
- `main.py` integrates VaultBuilder at lines 17, 34, 116-119 (build_vault then generate_mocs).
- Vault directory exists and contains `.obsidian/`, `Desktop`, `Documents`, `Downloads`, `Projects`, `workspace` (hardlinked from C: tree).

## 2. Double-crawl risk

`C:\` is an INDEX_ROOT (config.py:10), and the vault lives under `C:\Users\user\local_indexer\vault\KnowledgeVault`, so the FTS crawler already walks the vault's hardlinked files. Since hardlinks share inodes with source files, the FTS index contains duplicate content (once under source path, once under vault path). Mitigation: add `local_indexer\vault` to `SKIP_DIRS`-equivalent exclusion, or filter vault paths in `FileCrawler.walk` before enqueuing. Recommended: add `"vault"` to a path-based skip list in `FileCrawler.walk` (check `Path(dirpath).parts` for `"vault"` under the indexer root), OR exclude the vault root from crawl roots. Simplest: in `main.py`, drop any root that is inside `config.VAULT_PATH`, and add vault path exclusion in `FileCrawler.walk`.

## 3. How Obsidian vaults are indexed (concepts)

- Obsidian notes are plain `.md` files; wikilinks `[[Note]]` create graph edges; folders are implicit.
- MOCs (Maps of Content) are hub notes that aggregate links to related notes, enabling navigation and graph clustering.
- Hardlinks keep vault size ~0 (already done) — critical given ~3 GB free disk.
- `.obsidian/` holds config; must be excluded from FTS (already in SKIP_DIRS).
- Markdown files inside vault are the canonical indexable units; wikilinks are graph edges, not separate content.

## 4. MOC generation (concrete)

Current `generate_mocs` is minimal (extension + project MOCs). Improve:

- `MOCs/Index.md` — master index linking all other MOCs.
- `MOCs/By Extension.md` — keep, but make links point to actual per-extension hub notes.
- `MOCs/By Folder.md` — recursively list each top-level folder's `.md` notes ( Obsidian wikilinks `[[folder/note]]`).
- `MOCs/Recent.md` — optional, files modified in last N days (requires mtime scan).
- Per-folder index note named same as folder (Obsidian convention) — generate `{folder}/{folder}.md` linking children.

Implementation: walk `vault_path` (skip `.obsidian`, `MOCs`), group `.md` files by parent folder, write hub notes with wikilinks. Keep output size small; hardlinks mean no extra disk.

## 5. Integration with existing pipeline

Order in `pipeline.run`:
1. Crawl roots → FTS + (vector disabled) — already.
2. Build vault (hardlinks) — already.
3. Generate MOCs — already (move after build_vault).
4. Re-run vault scan for FTS? Skip (see double-crawl mitigation).
5. Optional: trigger Obsidian graph rebuild via `obsidian_graph.py` if present.

Config changes:
- Add `VAULT_SKIP_FROM_CRAWL = True` (or remove vault subtree from INDEX_ROOTS traversal).
- Add `MOC_RECENT_DAYS = 7` if implementing Recent MOC.
- Keep `MAX_FILE_SIZE_MB` and `DOCUMENT_EXTS` as-is; vault MOCs are `.md` and small.

## 6. Disk-space safeguards

- Hardlinks only (already); never copy into vault unless cross-device.
- Skip `.obsidian/` from indexing (SKIP_DIRS already).
- Disable vector indexing for full pass (already commented out in main.py).
- Avoid generating duplicate full-text copies; MOCs contain only links.

## 7. Acceptance criteria

- Vault exists at configured path with `.obsidian/` config.
- MOCs directory contains Index.md, By Extension.md, By Folder.md, Projects.md.
- FTS index has no duplicate vault-path entries (after crawl exclusion).
- `python main.py` completes without errors; `vault_stats["linked"]` > 0.
- Disk usage of vault ≈ 0 (hardlinks).

## 8. Concrete edits (minimal)

1. `crawler/file_crawler.py`: in `walk`, skip any path whose relative parts contain the indexer's `vault` segment.
2. `vault/vault_builder.py`: extend `generate_mocs` with Index.md + By Folder.md + per-folder index notes; fix missing `import json` (currently imported at bottom — move to top).
3. `config.py`: add `VAULT_SKIP_FROM_CRAWL: bool = True` and `MOC_RECENT_DAYS: int = 7`.
4. `main.py`: guard roots to exclude vault subtree; call generate_mocs after build_vault (already).
5. Add unit smoke test: `python -c "from vault.vault_builder import VaultBuilder; from config import config; v=VaultBuilder(config); print(v.generate_mocs())"`.

Note: `vault_builder.py` references `json` only at the very bottom (line 127) but uses it at line 45 — this is a latent bug; move `import json` to top.
