"""Provider-priority discovery for eligible historical image candidates."""
from __future__ import annotations

from commons_search import search as search_commons
from historical_library import search_library, used_images
from imagegen import key

DEFAULT_PRIORITIES = ["library", "commons", "met", "smithsonian"]


def _priorities(e):
    configured = list(getattr(e, "sourcePriorities", None) or DEFAULT_PRIORITIES)
    if getattr(e, "useMetMuseum", False) and "met" not in configured:
        configured.append("met")
    if getattr(e, "useSmithsonian", False) and "smithsonian" not in configured:
        configured.append("smithsonian")
    return list(dict.fromkeys(configured))


def discover(p, e, period="", refresh=False):
    ids, _ = used_images(p, key(p, e))
    subject = e.searchKeywords or e.heading
    priorities = _priorities(e)
    warnings = []
    queries = []
    candidates = []

    # Explicit museum IDs are stable direct references and do not depend on search ranking.
    if e.candidateId.startswith("met:"):
        from museum_search import get_met
        candidate = get_met(e.candidateId, subject, period, e.geography, e.heading, refresh)
        return {"candidates": [] if candidate["id"] in ids else [candidate], "queries": [subject], "warnings": [], "priorities": priorities}
    if e.candidateId.startswith("smithsonian:"):
        from smithsonian_search import get_smithsonian
        candidate = get_smithsonian(e.candidateId, subject, period, e.geography, e.heading, refresh)
        return {"candidates": [] if candidate["id"] in ids else [candidate], "queries": [subject], "warnings": [], "priorities": priorities}

    for provider in priorities:
        try:
            if provider == "library":
                found = search_library(subject, period, e.geography, e.heading, ids, 30)
            elif provider == "commons":
                alternatives = "\n".join([*getattr(e, "historicalSearchTerms", []), e.alternativeQueries]).strip()
                result = search_commons(subject, alternatives, e.heading, period, e.geography, ids, 30, refresh)
                found = result["candidates"]
                queries.extend(result.get("queries", []))
                warnings.extend("Wikimedia: " + item for item in result.get("warnings", []))
            elif provider == "met":
                from museum_search import search_met
                found = search_met(subject, period, e.geography, e.heading, ids, refresh, 20)
            elif provider == "smithsonian":
                from smithsonian_search import search_smithsonian
                found = search_smithsonian(subject, period, e.geography, e.heading, ids, refresh, 20)
            else:
                warnings.append("Unknown source priority: " + provider)
                continue
            for item in found:
                item = dict(item)
                item["source_priority"] = priorities.index(provider)
                candidates.append(item)
        except (RuntimeError, OSError, ValueError) as exc:
            warnings.append(provider + ": " + str(exc))

    merged = {}
    for candidate in candidates:
        prior = merged.get(candidate["id"])
        if not prior or (candidate.get("library", False), candidate["score"]) > (prior.get("library", False), prior["score"]):
            merged[candidate["id"]] = candidate
    ranked = sorted(merged.values(), key=lambda item: (item.get("source_priority", 999), -item["score"], not item.get("library", False), item["id"]))
    if e.candidateId:
        ranked = [item for item in ranked if item["id"] == e.candidateId]
    if not ranked and warnings and len(warnings) >= len(priorities):
        raise RuntimeError("All configured historical sources failed: " + "; ".join(warnings))
    return {"candidates": ranked, "queries": list(dict.fromkeys(queries or [subject])), "warnings": warnings, "priorities": priorities}
