# Historical source configuration

## Approved library

Approved originals are content-addressed under the external data directory and indexed in SQLite. The library is searched before network providers by default.

## Wikimedia Commons

Only public domain, CC0, and validated CC BY 2.0/2.5/3.0/4.0 candidates are accepted. Search responses are cached for 24 hours. Requests are globally spaced, Retry-After is honored, and a 429 activates a cooldown. Explicit search terms and alternatives are used; a heading is used only when no historical query exists.

## The Metropolitan Museum of Art

The official `/public/collection/v1.1/search` endpoint is used because `/v1/search` retired on October 1, 2026. Only `isPublicDomain=true` records with `images.metmuseum.org` images are accepted as CC0. Search and object responses are cached and failures are reported as provider warnings.

## Smithsonian Open Access

Register for a free api.data.gov key, enter it in Non-AI Visuals, and save. The key is encrypted with the external `provider.key`; never add either secret to source control or a ZIP. Only records whose media explicitly says CC0 and whose image/source hosts are Smithsonian domains are accepted. Without a key the provider is visibly unconfigured and fallback continues safely.

The default priority is `library, commons, met, smithsonian`. Change order at project or entry level. Availability checks never make an unavailable source appear successful.
