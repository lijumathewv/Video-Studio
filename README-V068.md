# Video Studio v0.6.8

Version 0.6.8 completes the non-AI historical visual workflow while retaining schema 1.0 and existing storage layouts.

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
- Worker recovery with the `IndianHistoryStudioHost` task, a named single-instance mutex, bounded restart delay, heartbeat, external logs, QSV reporting, and CPU fallback.

## Verified locally

- Python compilation and deterministic automated tests.
- TypeScript type checking and frontend production build.
- Credential-free live Met v1.1 and Wikimedia searches.
- Docker/Compose and clean-extraction validation are recorded in the final release report when executed.

## Environment-dependent acceptance

- Smithsonian live search requires a free api.data.gov key.
- Intel QSV, Windows scheduled restart, Docker Desktop reboot recovery, Kokoro networking, and preservation of the user's existing database/media require the target Windows installation.
- Historical accuracy and suitability remain an editorial approval responsibility; retrieval success never authorizes invented dates, coordinates, boundaries, or descriptions.
