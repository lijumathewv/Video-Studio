# Changelog

## 0.6.8

- Fixed fresh-install `/api/host` and `/api/worker/claim` failures when no Windows heartbeat exists; invalid, missing, malformed, expired, maintenance, low-memory, and recovered states now return stable diagnostics.
- Changed QSV readiness from encoder-list inspection to an actual one-frame `h264_qsv` execution probe while preserving CPU fallback.
- Completed the historical Non-AI Visuals workflow and retained a separate optional AI tab.
- Added official Met v1.1 and optional Smithsonian Open Access providers.
- Added cached priority-based discovery, candidate previews, stable manual IDs, exact duplicate prevention, and complete attribution.
- Added automatic non-AI selection, timelines, schematic maps, component-attributed collages, comparisons, advanced fact cards, and structured fallback chains.
- Added persistent channel visual templates with project overrides and cross-platform font resolution.
- Added server-validated visual-only JSON preview/apply and complete schema 1.0 examples.
- Added detailed transformation metrics and distinct completed-with-fallbacks and partial-failure states.
- Hardened atomic image replacement and approved collage component reuse.
- Hardened Windows worker importability, QSV reporting, supervisor/child duplicate prevention, abandoned-mutex recovery, independent scheduled watchdog recovery, maintenance state, low-memory claim safety, heartbeat-age/PID diagnostics, and rotating external logging.
- Expanded validation, documentation, CI, deployment, acceptance, and rollback material.

## 0.6.7

- Separated visual production tabs and enforced method-specific batches.
- Broadened Commons search and eligible attribution licences.

## 0.6.6

- Added channel project folders, configurable external storage, copy-only migration, and global video-ID uniqueness.
