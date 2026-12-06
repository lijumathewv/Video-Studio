# Video Studio

Video Studio is a local, channel-independent production system for educational and historical videos. Version 0.6.8 combines a React/TypeScript interface, FastAPI, SQLite, Docker services, a native Windows rendering worker, FFmpeg/FFprobe, Kokoro narration, licensed historical image retrieval, and deterministic Pillow graphics.

## v0.6.8 highlights

- Separate Non-AI Visuals and optional AI Generation workflows.
- Approved local image library, Wikimedia Commons, The Met Open Access, and optional Smithsonian Open Access sources.
- Manual candidate selection, automatic selection, relevance threshold 45, exact duplicate prevention, cache/cooldown handling, stable provenance, and component-level collage attribution.
- Fact cards, timelines, schematic coordinate maps, collages, comparisons, and automatic structured fallback sequences in 16:9 and 9:16.
- Persistent channel templates with project overrides, safe areas, colours, fonts, logos, and watermarks.
- Schema 1.0 Production JSON plus visual-only import preview/apply that cannot overwrite narration.
- Detailed queued/running/completed/fallback/partial/failed/cancelled reporting.
- Native worker heartbeat, supervisor plus independent scheduled watchdog, maintenance-aware recovery, low-memory safety, QSV detection, and CPU fallback.

No paid AI request is made by a Non-AI job. AI providers require separate configuration, budget settings, and explicit authorization.

## Quick start

1. Copy `.env.example` to `.env` and keep the three external storage paths unchanged for an upgrade.
2. Ensure the external Docker network `indian-history-tts-net` and Kokoro container are available.
3. Run `docker compose config`, then `docker compose up -d --build`.
4. Run `Install-Worker.ps1` from an elevated PowerShell session when installing the native Windows worker.
5. Open `http://localhost:8766`.

Runtime databases, provider keys, media, projects, logs, and generated videos belong in the external data/project directories and are excluded from source packages.

## Documentation

- [v0.6.8 overview](README-V068.md)
- [release notes](RELEASE-NOTES-V068.md)
- [upgrade and rollback](UPGRADE-V068.md)
- [acceptance test](ACCEPTANCE-TEST-V068.md)
- [Windows worker recovery and measured tests](WINDOWS-WORKER-RECOVERY-V068.md)
- [fresh-install correction and AMD laptop upgrade](FRESH-INSTALL-CORRECTION-V068.md)
- [Production JSON](docs/PRODUCTION-JSON-V068.md)
- [Non-AI visuals](docs/NON-AI-VISUALS-V068.md)
- [historical sources](docs/HISTORICAL-SOURCES-V068.md)
- [channel templates](docs/CHANNEL-VISUAL-TEMPLATES-V068.md)

## Validation

The release checklist runs Python compilation and unit tests, TypeScript type checking, the Vite production build, Docker build, Compose configuration validation, API import smoke checks, live credential-free Met/Wikimedia smoke tests, and ZIP extraction/build verification. Environment-dependent Windows/QSV, Docker Desktop restart, Kokoro, existing-data, and Smithsonian-key checks are listed separately in the acceptance document.
