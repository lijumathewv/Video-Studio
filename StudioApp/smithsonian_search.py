"""Optional Smithsonian Open Access provider (free api.data.gov key required)."""
from __future__ import annotations

import hashlib
import urllib.parse
from typing import Any

from commons_search import relevance
from providers import credential
from source_cache import availability, cached, remember, request_json

BASE = "https://api.si.edu/openaccess/api/v1.0/"
TTL = 86400


def configured() -> bool:
    return bool(credential("smithsonian"))


def _access_values(value: Any):
    if isinstance(value, dict):
        for key, child in value.items():
            if key.casefold() == "access" and isinstance(child, str):
                yield child
            yield from _access_values(child)
    elif isinstance(value, list):
        for child in value:
            yield from _access_values(child)


def _strings(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for child in value.values():
            yield from _strings(child)
    elif isinstance(value, list):
        for child in value:
            yield from _strings(child)


def _candidate(row, subject, period="", geography="", heading=""):
    content = row.get("content") or {}
    descriptive = content.get("descriptiveNonRepeating") or {}
    media = ((descriptive.get("online_media") or {}).get("media") or [])
    selected = None
    for item in media:
        # Smithsonian metadata may be CC0 even when media rights are restricted.
        # Require the selected media record itself to carry the CC0 designation.
        access = {str(x).strip().upper() for x in _access_values(item)}
        url = item.get("content") or item.get("thumbnail") or ""
        host = urllib.parse.urlsplit(url).hostname or ""
        if "CC0" in access and url.startswith("https://") and (host == "si.edu" or host.endswith(".si.edu")):
            selected = (item, url)
            break
    if not selected:
        return None
    stable = str(row.get("id") or "").strip()
    if not stable or len(stable) > 240:
        return None
    source = descriptive.get("record_link") or row.get("url") or ""
    source_host = urllib.parse.urlsplit(source).hostname or ""
    if not source.startswith("https://") or not (source_host == "si.edu" or source_host.endswith(".si.edu")):
        return None
    title = row.get("title") or descriptive.get("title", {}).get("content") or stable
    freetext = content.get("freetext") or {}
    description = " ".join(list(_strings({key: freetext.get(key) for key in ("date", "place", "notes", "culture", "physicalDescription")}))[:30])
    names = list(_strings(freetext.get("name") or []))
    candidate = {
        "id": "smithsonian:" + stable,
        "stable_object_id": stable,
        "title": str(title),
        "description": description,
        "creator": names[0] if names else (row.get("unitCode") or "Smithsonian Institution"),
        "license": "CC0 1.0",
        "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
        "source": source,
        "url": selected[1],
        "original_url": selected[0].get("content") or selected[1],
        "width": 0,
        "height": 0,
        "changes": "Cropped and text overlay added",
        "provider": "smithsonian",
        "matched_queries": [subject],
    }
    candidate["score"] = relevance(candidate, subject, period, geography, heading)
    return candidate


def _url(path: str, params: dict[str, Any]):
    key = credential("smithsonian")
    if not key:
        raise RuntimeError("Smithsonian API key is not configured")
    return BASE + path + "?" + urllib.parse.urlencode({**params, "api_key": key})


def get_smithsonian(item_id: str, subject="", period="", geography="", heading="", refresh=False):
    stable = str(item_id).removeprefix("smithsonian:")
    if not stable or len(stable) > 240 or any(ch in stable for ch in "?#"):
        raise ValueError("Invalid Smithsonian object ID")
    cache_key = "object:" + hashlib.sha256(stable.encode()).hexdigest()
    row = cached("smithsonian", cache_key, TTL, refresh)
    if row is None:
        response = request_json("smithsonian", _url("content/" + urllib.parse.quote(stable, safe=""), {}), 5_000_000)
        row = response.get("response") or response
        remember("smithsonian", cache_key, row, TTL)
    candidate = _candidate(row, subject, period, geography, heading)
    if not candidate:
        raise RuntimeError("Smithsonian object has no explicitly CC0 image")
    return candidate


def search_smithsonian(subject, period="", geography="", heading="", exclude=(), refresh=False, limit=12):
    subject = " ".join(str(subject).split())[:200]
    if not subject:
        raise ValueError("Enter historical search keywords")
    if not configured():
        raise RuntimeError("Smithsonian API key is not configured")
    signature = hashlib.sha256("|".join((subject, period, geography, heading)).casefold().encode()).hexdigest()
    result = cached("smithsonian", "search:" + signature, TTL, refresh)
    if result is None:
        response = request_json("smithsonian", _url("search", {"q": subject, "start": 0, "rows": min(40, max(12, limit*2)), "sort": "relevancy", "type": "edanmdm", "row_group": "objects"}), 8_000_000)
        rows = (response.get("response") or {}).get("rows") or []
        result = [candidate for row in rows if (candidate := _candidate(row, subject, period, geography, heading))]
        remember("smithsonian", "search:" + signature, result, TTL)
    excluded = set(exclude)
    return sorted((item for item in result if item["id"] not in excluded), key=lambda item: (-item["score"], item["id"]))[:limit]


def status():
    return {"id": "smithsonian", "name": "Smithsonian Open Access", **availability("smithsonian", configured())}
