# Video Studio v0.6.8

Version 0.6.8 completes the non-AI historical visual workflow while retaining schema 1.0 and existing storage layouts.

Fresh installations safely report an offline Windows host before the first heartbeat, allowing the Linux worker and empty project/channel APIs to start normally. QSV availability means a real test encode succeeded, not merely that FFmpeg listed `h264_qsv`; systems without Intel QSV continue with CPU fallback.

## Implemented

- Multiple explicit Wikimedia queries without deriving generic presentation headings when historical search terms exist.
- Relevance scoring with subject, geography, period, resolution, and the unchanged automatic threshold of 45.
- Provider caching, throttling, Retry-After/429 cooldown, licence filtering, stable metadata, manual candidates, automatic candidates, and exact duplicate checks.
- The Met migrated from retired `/v1/search` to supported `/v1.1/search`; object records remain on `/v1/objects/{id}`.
- Optional Smithsonian CC0 integration with an encrypted api.data.gov credential.
- Reusable approved library, text/JSON attribution, and per-component collage credits.
- `inherit`, `auto`, `commons`, `fact_card`, `historical_timeline`, `historical_map`, `historical_collage`, `comparison_graphic`, and optional `cloud` methods.
- Structured fallback sequences that skip methods missing required author data and never replace an explicit manual candidate.
- Channel templates and project overrides with cross-platform fonts and optional channel assets.
- Safe visual-only import, full import/export, bulk selection, regeneration, approval, and detailed transformation results.
- Two-layer Windows recovery with the `IndianHistoryStudioHost` supervisor and `IndianHistoryStudioHostWatchdog`, abandoned-mutex handling, orphan adoption, bounded restart/reconnect delays, intentional maintenance state, rotating external logs, PIDs/exit codes, heartbeat-age diagnostics, QSV reporting, and CPU fallback.

## Verified locally

- Python compilation and deterministic automated tests.
- TypeScript type checking and frontend production build.
- Credential-free live Met v1.1 and Wikimedia searches.
- Docker/Compose and clean-extraction validation are recorded in the final release report when executed.

The worker remains an interactive-logon task because idle detection uses the signed-in user's session. It does not run before logon, does not use `SYSTEM`, and does not store a Windows password. See `WINDOWS-WORKER-RECOVERY-V068.md` for deployment and measured recovery tests.

## Environment-dependent acceptance

- Smithsonian live search requires a free api.data.gov key.
- Intel QSV, Windows scheduled restart, Docker Desktop reboot recovery, Kokoro networking, and preservation of the user's existing database/media require the target Windows installation.
- Historical accuracy and suitability remain an editorial approval responsibility; retrieval success never authorizes invented dates, coordinates, boundaries, or descriptions.
