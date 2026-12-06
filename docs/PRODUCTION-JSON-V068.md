# Production JSON schema 1.0

`Production.json` remains schema version `1.0`. Unknown future schema versions are rejected.

Required project fields are `videoId` and `entries`. Defaults are English, `bm_george`, speed `0.95`, long/16:9, and Commons. Long productions require three images for every scene; Shorts require one image per scene and 9:16. Entries use scene/image integers and produce `VIDEO-ID.SCENE.IMAGE.png` with two-digit scene/image components.

Project visual fields:

- `visualMethod`: `auto`, `commons`, a structured local method, or optional `cloud`.
- `sourcePriorities`: ordered subset of `library`, `commons`, `met`, `smithsonian`.
- `fallbackMethods`: ordered local methods only; cloud is invalid.
- `visualTemplate`: project overrides for the channel template.
- `period`: author-supplied chronological context.

Entry visual fields include `visualMethod`, `searchKeywords`, `historicalSearchTerms`, newline-separated `alternativeQueries`, `geography`, `sourcePriorities`, `candidateId`, `visualData`, and `fallbackMethods`. Legacy `factCardFallback` and `useMetMuseum` remain accepted.

Structured data:

- Timeline/comparison: `{"items":[{"date|label":"...","detail":"..."}, ...]}`.
- Map: `{"locations":[{"name":"...","lat":0,"lon":0}, ...]}`. Coordinates must be verified by the author.
- Collage: `{"queries":["explicit historical query", ...]}` with 2-4 queries.
- Fact card: `{"facts":["verified fact", ...]}`.

See `examples/production-v068-all-methods-long.json`, `examples/production-v068-short.json`, and `examples/non-ai-visuals-v068.json`. Example historical statements and coordinates are layout demonstrations, not claims for publication.
