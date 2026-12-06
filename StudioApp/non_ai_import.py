"""Validated, visual-only Production JSON patching for schema 1.0."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from imagegen import LOCAL_METHODS, SOURCE_PRIORITIES, Entry, Production


class NonAIEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scene: int = Field(ge=1, le=9999)
    image: int = Field(ge=1, le=3)
    visualMethod: Literal["inherit", "auto", "commons", "fact_card", "historical_timeline", "comparison_graphic", "historical_map", "historical_collage"] | None = None
    searchKeywords: str | None = Field(None, max_length=200)
    historicalSearchTerms: list[str] | None = None
    alternativeQueries: str | None = Field(None, max_length=2000)
    geography: str | None = Field(None, max_length=200)
    sourcePriorities: list[Literal["library", "commons", "met", "smithsonian"]] | None = None
    candidateId: str | None = Field(None, max_length=252)
    visualData: dict[str, Any] | None = None
    fallbackMethods: list[Literal["fact_card", "historical_timeline", "comparison_graphic", "historical_map", "historical_collage"]] | None = None
    factCardFallback: bool | None = None
    useMetMuseum: bool | None = None
    useSmithsonian: bool | None = None


class NonAIImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schemaVersion: Literal["1.0"]
    videoId: str
    visualMethod: Literal["auto", "commons", "fact_card", "historical_timeline", "comparison_graphic", "historical_map", "historical_collage"] | None = None
    sourcePriorities: list[Literal["library", "commons", "met", "smithsonian"]] | None = None
    fallbackMethods: list[Literal["fact_card", "historical_timeline", "comparison_graphic", "historical_map", "historical_collage"]] | None = None
    visualTemplate: dict[str, Any] | None = None
    entries: list[NonAIEntry] = Field(min_length=1, max_length=10000)


PROJECT_FIELDS = {"visualMethod", "sourcePriorities", "fallbackMethods", "visualTemplate"}
ENTRY_FIELDS = {
    "visualMethod", "searchKeywords", "historicalSearchTerms", "alternativeQueries", "geography",
    "sourcePriorities", "candidateId", "visualData", "fallbackMethods", "factCardFallback",
    "useMetMuseum", "useSmithsonian",
}


def merge_visuals(production: Production, patch: NonAIImport):
    if patch.videoId != production.videoId:
        raise ValueError("Video ID mismatch")
    current = {(entry.scene, entry.image): entry for entry in production.entries}
    seen = set()
    changes = []
    for item in patch.entries:
        target = (item.scene, item.image)
        if target in seen:
            raise ValueError(f"Duplicate entry {item.scene}.{item.image}")
        seen.add(target)
        if target not in current:
            raise ValueError(f"Unknown entry {item.scene}.{item.image}")
        updates = {field: getattr(item, field) for field in item.model_fields_set & ENTRY_FIELDS}
        current[target] = current[target].model_copy(update=updates)
        changes.append({"scene": item.scene, "image": item.image, "fields": sorted(updates)})
    project_updates = {field: getattr(patch, field) for field in patch.model_fields_set & PROJECT_FIELDS}
    merged = production.model_copy(update={
        **project_updates,
        "entries": [current[(entry.scene, entry.image)] for entry in production.entries],
    })
    # Re-validate model copies so candidate IDs and collection contents cannot bypass validators.
    merged = Production(**merged.model_dump())
    return merged, {"entries": changes, "projectFields": sorted(project_updates), "unchangedNarration": True}
