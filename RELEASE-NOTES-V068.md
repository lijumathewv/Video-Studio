# Video Studio v0.6.8 release notes

This package is an acceptance-test release. It must not be promoted to `main`, `develop`, or an official GitHub release until the Windows checklist passes.

The release preserves schema 1.0, existing media naming (`VIDEO-ID.SCENE.IMAGE.png`), output naming (`VIDEO-ID-v0.6.8.mp4`), external storage, project resources, provider credentials, library data, and job policy. No destructive migration is included.

Met HTTP 410 is resolved by the official v1.1 search migration. Smithsonian is optional and unavailable until a free api.data.gov key is stored through the UI; the key is encrypted in the external data directory and never exported.

Non-AI jobs can use only eligible historical sources and original local graphics. They cannot invoke a paid AI provider. Schematic maps use author-provided coordinates and never claim historical boundaries. All retrieved media still requires editorial review for accuracy, context, and attribution before publication.

See `ACCEPTANCE-TEST-V068.md` for the environment-dependent gates and `UPGRADE-V068.md` for staged deployment and rollback.
