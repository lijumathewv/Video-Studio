"""The Met Open Access integration using the supported v1.1 search endpoint."""
from __future__ import annotations

import hashlib
import urllib.parse

from commons_search import relevance
from source_cache import availability, cached, remember, request_json

SEARCH = "https://collectionapi.metmuseum.org/public/collection/v1.1/search"
OBJECT = "https://collectionapi.metmuseum.org/public/collection/v1/objects/"
TTL = 86400


def _candidate(obj, subject, period="", geography="", heading=""):
    object_id = obj.get("objectID")
    image = obj.get("primaryImageSmall") or obj.get("primaryImage") or ""
    if not isinstance(object_id, int) or obj.get("isPublicDomain") is not True:
        return None
    parsed = urllib.parse.urlsplit(image)
    if parsed.scheme != "https" or parsed.hostname != "images.metmuseum.org":
        return None
    source = obj.get("objectURL") or ("https://www.metmuseum.org/art/collection/search/" + str(object_id))
    description = " ".join(str(obj.get(key) or "") for key in (
        "objectDate", "culture", "country", "region", "city", "period", "dynasty", "reign",
        "medium", "classification", "objectName", "excavation",
    ))
    candidate = {
        "id": "met:" + str(object_id),
        "title": obj.get("title") or obj.get("objectName") or ("Met object " + str(object_id)),
        "description": description,
        "creator": obj.get("artistDisplayName") or "The Metropolitan Museum of Art",
        "license": "CC0",
        "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
        "source": source,
        "url": image,
        "original_url": obj.get("primaryImage") or image,
        "width": 0,
        "height": 0,
        "changes": "Cropped and text overlay added",
        "provider": "met",
        "stable_object_id": str(object_id),
        "matched_queries": [subject],
    }
    candidate["score"] = relevance(candidate, subject, period, geography, heading)
    return candidate


def get_met(object_id: str | int, subject="", period="", geography="", heading="", refresh=False):
    oid = str(object_id).removeprefix("met:")
    if not oid.isdigit():
        raise ValueError("Invalid Met object ID")
    key = "object:" + oid
    obj = cached("met", key, TTL, refresh)
    if obj is None:
        obj = request_json("met", OBJECT + oid, 2_000_000)
        remember("met", key, obj, TTL)
    candidate = _candidate(obj, subject, period, geography, heading)
    if not candidate:
        raise RuntimeError("Met object is not an eligible public-domain image")
    return candidate


def search_met(subject, period="", geography="", heading="", exclude=(), refresh=False, limit=12):
    subject = " ".join(str(subject).split())[:200]
    if not subject:
        raise ValueError("Enter historical search keywords")
    signature = hashlib.sha256("|".join((subject, period, geography, heading)).casefold().encode()).hexdigest()
    result = cached("met", "search:" + signature, TTL, refresh)
    if result is None:
        params = {"q": subject, "hasImages": "true", "offset": 0, "limit": min(40, max(12, limit*2))}
        ids = request_json("met", SEARCH + "?" + urllib.parse.urlencode(params), 2_000_000).get("objectIDs") or []
        result = []
        for oid in ids[:min(24, max(12, limit*2))]:
            try:
                result.append(get_met(oid, subject, period, geography, heading, refresh))
            except (RuntimeError, ValueError):
                continue
        remember("met", "search:" + signature, result, TTL)
    excluded = set(exclude)
    return sorted((item for item in result if item["id"] not in excluded), key=lambda item: (-item["score"], item["id"]))[:limit]


def status():
    return {"id": "met", "name": "The Metropolitan Museum of Art", **availability("met")}
