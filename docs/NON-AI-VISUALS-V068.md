# Non-AI visual generation

The Non-AI tab is isolated from AI Generation. A Non-AI job rejects `cloud` before provider code is called.

`auto` first evaluates eligible historical sources in configured priority order, keeping the relevance threshold at 45. If retrieval fails, it evaluates the configured local sequence. A method is skipped when its required author data is absent. An explicit `candidateId` disables unrelated automatic fallback.

Generated images are staged, decoded, and only then atomically installed. If either original/final replacement fails, prior files are restored. Alternate file formats with the same stem must be archived manually to avoid ambiguous replacement.

Approval records the final digest, exports attribution, and adds eligible source originals to the shared library. Collage approval adds each cached component separately. Exact IDs and normalized hashes prevent reuse within a project; this is not a perceptual-similarity detector.

Job results include requested/successful/failed counts, historical/local/fallback counts, requested and actual method, provider, source, failure reason, and logs. Completed fallback work is `completed_with_fallbacks`; mixed outcomes are `partial_failure` and can retry only failed entries.
