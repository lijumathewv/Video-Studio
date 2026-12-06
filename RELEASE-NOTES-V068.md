# Video Studio v0.6.8 release notes

This package is an acceptance-test release. It must not be promoted to `main`, `develop`, or an official GitHub release until the Windows checklist passes.

## Fresh-install correction

An empty host table previously caused `/api/host` and `/api/worker/claim` to return HTTP 500 because a missing heartbeat age was compared with an integer after the response dictionary became truthy. Empty, missing, invalid, malformed, far-future, and expired heartbeat records now produce a stable offline response. Linux immediate jobs can claim work without a Windows heartbeat; Windows jobs remain queued until an eligible Windows heartbeat exists. Existing heartbeat records that predate the availability field remain compatible.

QSV capability reporting now requires a successful one-frame `h264_qsv` encode. FFmpeg listing the encoder is reported separately and is no longer sufficient to mark QSV usable. CPU fallback is unchanged. AMD AMF support and LAN exposure are intentionally outside this correction.

The release preserves schema 1.0, existing media naming (`VIDEO-ID.SCENE.IMAGE.png`), output naming (`VIDEO-ID-v0.6.8.mp4`), external storage, project resources, provider credentials, library data, and job policy. No destructive migration is included.

Met HTTP 410 is resolved by the official v1.1 search migration. Smithsonian is optional and unavailable until a free api.data.gov key is stored through the UI; the key is encrypted in the external data directory and never exported.

Non-AI jobs can use only eligible historical sources and original local graphics. They cannot invoke a paid AI provider. Schematic maps use author-provided coordinates and never claim historical boundaries. All retrieved media still requires editorial review for accuracy, context, and attribution before publication.

See `ACCEPTANCE-TEST-V068.md` for the environment-dependent gates and `UPGRADE-V068.md` for staged deployment and rollback.

## Windows worker reliability correction

The native worker now has an independent one-minute scheduled watchdog in addition to Task Scheduler restart settings and the supervisor loop. The supervisor records its PID, the worker PID, resolved Python executable, child exit code, control-event termination, restart delay, exceptions, and intentional shutdowns in rotating logs under the external data directory. It recovers abandoned mutexes and adopts a surviving child rather than starting a duplicate.

`Stop-WorkerForMaintenance.ps1` creates an external maintenance marker before stopping the task; the watchdog will not restart the worker until `Start-WorkerAfterMaintenance.ps1` removes that marker. Immediate jobs still bypass idle waiting, but Windows heavy jobs no longer start below the configurable RAM safety threshold. Heartbeats continue while the host is low on memory, and backend reconnect delays are capped at 60 seconds.

The correction does not change the database schema or application version. Windows runtime recovery timings remain acceptance tests and must not be inferred from automated tests.

Incident review confirmed exit `0xC000013A`, but Task Scheduler operational history was disabled and the retained Application/System events do not identify which process or Windows component sent the control event. Low available memory and an unrelated earlier graphics-driver event are not treated as the cause. The correction therefore addresses recovery and observability without asserting an unsupported root cause.
