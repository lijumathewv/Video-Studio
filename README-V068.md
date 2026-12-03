# Video Studio v0.6.8 — acceptance candidate

No storage migration. Existing projects and v0.6.7 outputs remain in place.
Non-AI Commons entries support alternative queries, geographical context, ranked previews,
manual candidate IDs or automatic selection. Save production JSON before generating.
Approve a generated image to add its normalized original to the shared library.
Credits are exported as Attribution.txt and Attribution.json. Review credits and historical accuracy before publishing.
Only public domain, CC0 and supported CC BY images are accepted; no paid fallback.
Exact normalized hashes and Commons IDs are checked within each project, not perceptual similarity.
Cache lifetime is 24 hours; Refresh search bypasses it. Retry unfinished uses current saved entry settings.

## Local acceptance
1. Stop Windows worker and Docker; back up external database, provider key and projects.
2. Checkout feature/v0.6.8-non-ai-visuals and rebuild Docker; restart worker.
3. Verify existing channels, projects, provider settings, Kokoro and host status.
4. In a test project select Commons, enter subject and alternatives, search and preview candidates.
5. Select a candidate, generate, approve, and verify library metadata and credits.
6. Generate another entry automatically; verify duplicate avoidance and no cloud usage.
7. Search another project for the same subject and verify approved library reuse.
8. Try a failed search, change keywords, save and retry.
9. Generate a fact card, narration and sample render; verify v0.6.8 output naming for full renders.
10. Review Actions validation and report failures before merging.

Limitations: metadata relevance is heuristic; preview images use Wikimedia URLs; library search is integrated into candidate results rather than a separate browser. Live Wikimedia access and Windows QSV require local acceptance.
