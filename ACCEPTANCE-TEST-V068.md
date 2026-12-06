# Video Studio v0.6.8 acceptance test

Record tester, date, commit, ZIP SHA-256, Docker versions, Windows version, and results. Do not approve an official release while any mandatory item fails.

## Fresh installation and empty database

- [ ] With a new empty runtime directory, `GET /api/host` returns HTTP 200 with `online=false`, `ready=false`, `worker_available=false`, and `heartbeat_age_seconds=null`.
- [ ] Before the Windows worker starts, Linux immediate jobs can claim work and a Windows job remains queued.
- [ ] The first Windows heartbeat changes the host to online; expiry changes it to offline; a later heartbeat restores it.
- [ ] Missing, invalid, malformed, and far-future heartbeat timestamps do not return HTTP 500.
- [ ] Empty `/api/projects` and `/api/channels` requests succeed without imported projects.
- [ ] An upgraded host record without the newer availability fields remains readable.
- [ ] On Intel hardware, `qsv=true` only after the executable probe succeeds. On AMD/non-QSV hardware, `qsv=false` with `cpu_fallback=true` is expected.
- [ ] Follow `FRESH-INSTALL-CORRECTION-V068.md` on the AMD acceptance laptop and record the endpoint responses.

## Storage and upgrade

- [ ] Pre-upgrade `.git`, `.env`, external SQLite/key, historical library, project directories, and representative media were backed up.
- [ ] Existing channels/projects/settings/provider profiles open without manual reconfiguration.
- [ ] Existing OriginalVoiceovers, Voiceovers, OriginalImages, Images, BGM, JSON files, attributions, and outputs are unchanged.
- [ ] No credential, database, media, log, `node_modules`, cache, or previous ZIP exists inside the release package.

## Services and recovery

- [ ] Compose project `indian-history-studio` is healthy at `http://localhost:8766`.
- [ ] `indian-history-tts` is reachable through `indian-history-tts-net` and narration preview/generation works.
- [ ] Scheduled task name is exactly `IndianHistoryStudioHost`; duplicate starts are prevented.
- [ ] Companion task `IndianHistoryStudioHostWatchdog` runs every minute under the same interactive user.
- [ ] Heartbeat remains continuously online for at least 15 minutes; record minimum/maximum heartbeat age.
- [ ] Killing the worker child causes a bounded automatic restart and records old/new PIDs, exit code, and measured recovery time.
- [ ] Killing the PowerShell supervisor causes watchdog recovery without starting a duplicate worker; record measured recovery time.
- [ ] Docker shutdown leaves the native worker retrying; Docker restart restores heartbeat without manual worker startup.
- [ ] `Stop-WorkerForMaintenance.ps1` prevents watchdog restart for at least two watchdog intervals; `Start-WorkerAfterMaintenance.ps1` restores it.
- [ ] Below the RAM safety threshold, heartbeat remains current and immediate/idle Windows render jobs remain queued.
- [ ] Docker restart and Windows restart plus user logon restore web, Linux worker, Windows heartbeat, and queue processing.
- [ ] Host reports Intel `h264_qsv`; a sample render uses QSV. CPU-only selection and automatic CPU fallback also work.
- [ ] Immediate and idle policies work; only one global heavy job runs at a time.

Record commands, timestamps, old/new process IDs, recovery duration, logs, and result for every recovery test. Use `WINDOWS-WORKER-RECOVERY-V068.md`; do not mark an item passed from static inspection alone.

## Historical retrieval

- [ ] Wikimedia explicit and alternative queries return ranked previews; generic headings are not issued when explicit terms exist.
- [ ] Relevance below 45 is rejected automatically; manual candidate selection remains stable.
- [ ] Public-domain/CC0/valid CC BY succeeds; NC/ND/SA or invalid provenance is rejected.
- [ ] Refresh bypasses cache, normal search uses cache, and a simulated/observed 429 reports cooldown.
- [ ] Met v1.1 search returns eligible candidates without HTTP 410.
- [ ] With a free api.data.gov key, Smithsonian status becomes available and an explicitly CC0 image can be previewed, selected, generated, approved, and credited.
- [ ] Without the key, Smithsonian is visibly unavailable and other configured methods continue.
- [ ] Approved library reuse works across projects; duplicate ID/hash reuse is prevented within one project.
- [ ] Text and JSON attribution include title, creator, source, licence, modifications, approval state, and every collage component.

## Structured local visuals

- [ ] Fact card, timeline, schematic map, collage, and comparison each render in 16:9 and 9:16 with readable wrapping and safe areas.
- [ ] Maps accept only supplied valid coordinates and visibly state that no historical boundaries are shown.
- [ ] A collage uses 2-4 distinct eligible images and approval adds every component to the library.
- [ ] Channel colour/font/logo/watermark settings persist; project override affects only that production.
- [ ] Existing channels use defaults without manual configuration.

## JSON and UI

- [ ] Long schema 1.0 enforces 16:9 and three images per scene; Shorts enforce 9:16 and one image per scene.
- [ ] Default narration is English, `bm_george`, `0.95`; existing narration fields remain intact.
- [ ] Import preview rejects video mismatch, invalid scene/image, duplicates, unknown entries/methods, unsafe candidates, and schema mismatch.
- [ ] Applying standalone Non-AI JSON changes only visual fields and preserves narration/unrelated production fields.
- [ ] Export downloads complete visual settings and structured data.
- [ ] Bulk selection, individual regeneration, approval, source/fallback reporting, and separate AI/Non-AI tabs work.
- [ ] Non-AI generation performs no AI request; AI remains optional and explicitly authorized.

## Status, retry, cancel, and output

- [ ] Queued, Running, Completed, Completed with fallbacks, Partial failure, Failed, and Cancelled display consistently.
- [ ] Counts, actual method/provider, failure reason, logs, and retry unsuccessful entries are accurate.
- [ ] A successful fallback is not reported failed; a mixed batch is partial failure.
- [ ] Cancellation stops work safely and retry processes only unfinished/failed entries.
- [ ] Replacement failure preserves the prior image; approval digest changes force review.
- [ ] Full render produces exactly `VIDEO-ID-v0.6.8.mp4`; repeated full render safely replaces that version only.

## Sign-off

- [ ] Rollback was rehearsed or backup restoration was independently verified.
- [ ] Historical/editorial review passed for the acceptance project.
- [ ] Feature branch and draft PR match the tested commit and checksum.
- [ ] Approval to merge/publish has been explicitly recorded.
