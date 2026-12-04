from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any, Literal

from PIL import Image, ImageDraw, ImageOps
from pydantic import BaseModel, Field, field_validator

LOCAL_METHODS = ["historical_collage", "historical_map", "historical_timeline", "comparison_graphic", "fact_card"]
SOURCE_PRIORITIES = ["library", "commons", "met", "smithsonian"]
VisualMethod = Literal["inherit", "auto", "cloud", "commons", "fact_card", "historical_timeline", "comparison_graphic", "historical_map", "historical_collage"]


class Entry(BaseModel):
    sceneTitle: str = ""
    visualMethod: VisualMethod = "inherit"
    visualData: dict[str, Any] = Field(default_factory=dict)
    searchKeywords: str = Field("", max_length=200)
    historicalSearchTerms: list[str] = Field(default_factory=list, max_length=8)
    alternativeQueries: str = Field("", max_length=2000)
    geography: str = Field("", max_length=200)
    sourcePriorities: list[Literal["library", "commons", "met", "smithsonian"]] = Field(default_factory=list, max_length=4)
    fallbackMethods: list[Literal["fact_card", "historical_timeline", "comparison_graphic", "historical_map", "historical_collage"]] = Field(default_factory=list, max_length=5)
    factCardFallback: bool = False
    useMetMuseum: bool = False
    useSmithsonian: bool = False
    candidateId: str = Field("", max_length=252)
    scene: int = Field(ge=1, le=9999)
    image: int = Field(ge=1, le=3)
    heading: str = Field("", max_length=120)
    subheading: str = Field("", max_length=240)
    imagePrompt: str = Field(min_length=1, max_length=4000)
    text: str = ""
    animation: str = "static"

    @field_validator("candidateId")
    @classmethod
    def candidate_id(cls, value: str):
        if value and not (
            value.isdigit()
            or (value.startswith("met:") and value[4:].isdigit())
            or (value.startswith("smithsonian:") and len(value) > 12 and not any(char in value for char in "?#\r\n"))
        ):
            raise ValueError("Invalid historical candidate ID")
        return value

    @field_validator("historicalSearchTerms")
    @classmethod
    def search_terms(cls, value):
        if any(not isinstance(item, str) or not item.strip() or len(item) > 200 for item in value):
            raise ValueError("Historical search terms must be non-empty strings up to 200 characters")
        return list(dict.fromkeys(item.strip() for item in value))

    @field_validator("sourcePriorities", "fallbackMethods")
    @classmethod
    def unique_sequences(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("Source priorities and fallback methods must be unique")
        return value


class Production(BaseModel):
    visualMethod: Literal["auto", "cloud", "commons", "fact_card", "historical_timeline", "comparison_graphic", "historical_map", "historical_collage"] = "commons"
    sourcePriorities: list[Literal["library", "commons", "met", "smithsonian"]] = Field(default_factory=lambda: list(SOURCE_PRIORITIES), min_length=1, max_length=4)
    fallbackMethods: list[Literal["fact_card", "historical_timeline", "comparison_graphic", "historical_map", "historical_collage"]] = Field(default_factory=list, max_length=5)
    visualTemplate: dict[str, Any] = Field(default_factory=dict)
    schemaVersion: str = "1.0"
    period: str = Field("", max_length=200)
    language: str = "English"
    videoId: str
    title: str = ""
    videoType: Literal["long", "short"] = "long"
    aspectRatio: Literal["16:9", "9:16"] = "16:9"
    voice: str = "bm_george"
    speed: float = Field(.95, ge=.75, le=1.25)
    entries: list[Entry] = Field(max_length=10000)

    @field_validator("schemaVersion")
    @classmethod
    def schema(cls, value):
        if value != "1.0":
            raise ValueError("Only Production JSON schema version 1.0 is supported")
        return value

    @field_validator("sourcePriorities", "fallbackMethods")
    @classmethod
    def unique_sequences(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("Source priorities and fallback methods must be unique")
        return value


class Generate(BaseModel):
    scope: Literal["missing", "selected", "all"] = "missing"
    selected: list[str] = Field(default_factory=list)
    visualTab: Literal["nonai", "ai"] | None = None
    confirmed: bool = False
    refreshSearch: bool = False
    mode: Literal["idle", "immediate"] = "immediate"


def key(project, entry):
    return f"{project.name}.{entry.scene:02}.{entry.image:02}"


def atomic_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf8", dir=path.parent, delete=False) as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        name = stream.name
    Path(name).replace(path)


def load(project: Path):
    path = project / "Production.json"
    return Production(**json.loads(path.read_text(encoding="utf-8-sig"))) if path.exists() else None


def existing(project: Path, entry):
    folder = project / "Images"
    return [item for item in folder.glob("*") if item.is_file() and item.stem.casefold() == key(project, entry).casefold() and item.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}] if folder.exists() else []


def fingerprint(entry, ratio, method="cloud", source_priorities=None, fallback_methods=None, template_override=None):
    value = [
        entry.imagePrompt, entry.heading, entry.subheading, ratio, entry.visualMethod, entry.searchKeywords,
        entry.historicalSearchTerms, entry.alternativeQueries, entry.geography, entry.candidateId,
        entry.factCardFallback, entry.useMetMuseum, entry.useSmithsonian, entry.visualData,
        entry.sourcePriorities or source_priorities or [], entry.fallbackMethods or fallback_methods or [],
        template_override or {}, method,
    ]
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def records(project: Path):
    path = project / "ImageGenerated.json"
    return json.loads(path.read_text(encoding="utf8")) if path.exists() else {}


def status(project, entry, ratio, method="cloud", source_priorities=None, fallback_methods=None, template_override=None):
    old = existing(project, entry)
    record = records(project).get(key(project, entry), {})
    expected = fingerprint(entry, ratio, method, source_priorities, fallback_methods, template_override)
    if not old:
        return "missing"
    return "approved" if record.get("approved") and record.get("key") == expected and len(old) == 1 and record.get("sha") == hashlib.sha256(old[0].read_bytes()).hexdigest() else "review"


def _wrap(draw, value, face, max_width):
    lines, line = [], ""
    for word in value.split():
        if draw.textlength(word, font=face) > max_width:
            raise ValueError("Overlay contains a word too long for the safe area")
        trial = (line + " " + word).strip()
        if line and draw.textlength(trial, font=face) > max_width:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    return lines


def overlay(image, entry, ratio, project=None, template_override=None):
    from visual_templates import apply_branding, font, resolve
    w, h = (1920, 1080) if ratio == "16:9" else (1080, 1920)
    output = ImageOps.fit(image.convert("RGB"), (w, h))
    template = resolve(project, template_override, ratio) if project else None
    if template:
        draw = ImageDraw.Draw(output, "RGBA")
        top = int(h * (.09 if template["textPosition"] == "top" else .64))
        left = int(w * max(template["margin"], template["safeArea"]))
        max_width = int(w * (1-2*max(template["margin"], template["safeArea"])))
        for value, style, bold in ((entry.heading, template["headingStyle"], True), (entry.subheading, template["subheadingStyle"], False)):
            if not value:
                continue
            face = font(template, w*float(style.get("size", .03)), bold)
            lines = _wrap(draw, value, face, max_width)
            if len(lines) > (3 if bold else 4):
                raise ValueError("Overlay text exceeds the template safe area")
            for line in lines:
                box = draw.textbbox((left, top), line, font=face)
                draw.rectangle((left-12, top-6, left+(box[2]-box[0])+12, top+(box[3]-box[1])+10), fill=(0, 0, 0, 178))
                draw.text((left, top), line, font=face, fill=template["textColor"])
                top += int(face.size*1.35)
            top += 10
        output = apply_branding(output, project, template)
    return output


def _has_data(entry, method):
    data = entry.visualData
    if method == "historical_collage":
        return isinstance(data.get("queries"), list) and 2 <= len(data["queries"]) <= 4
    if method == "historical_map":
        return isinstance(data.get("locations"), list) and 2 <= len(data["locations"]) <= 12
    if method in ("historical_timeline", "comparison_graphic"):
        return isinstance(data.get("items"), list) and 2 <= len(data["items"]) <= 8
    if method == "fact_card":
        return bool(data.get("facts") or entry.heading or entry.subheading)
    return True


def _commit_images(project: Path, original: Image.Image, final: Image.Image, name: str):
    original_folder, image_folder = project/"OriginalImages", project/"Images"
    original_folder.mkdir(exist_ok=True)
    image_folder.mkdir(exist_ok=True)
    targets = [original_folder/name, image_folder/name]
    with tempfile.TemporaryDirectory(dir=project) as folder:
        folder = Path(folder)
        staged = [folder/"original.png", folder/"final.png"]
        original.save(staged[0], format="PNG")
        final.save(staged[1], format="PNG")
        for item in staged:
            with Image.open(item) as check:
                check.verify()
        backups = []
        for index, target in enumerate(targets):
            backup = folder/("backup-"+str(index)+".png")
            if target.exists():
                shutil.copy2(target, backup)
                backups.append(backup)
            else:
                backups.append(None)
        replaced = []
        try:
            for staged_file, target in zip(staged, targets):
                os.replace(staged_file, target)
                replaced.append(target)
        except Exception:
            for target, backup in zip(targets, backups):
                if backup and backup.exists():
                    os.replace(backup, target)
                elif target in replaced:
                    target.unlink(missing_ok=True)
            raise
    return hashlib.sha256(targets[1].read_bytes()).hexdigest()


def generate(project, entry, ratio, cancel, method="cloud", period="", refresh=False, nonai=False, log=print, source_priorities=None, fallback_methods=None, template_override=None):
    old = existing(project, entry)
    name = key(project, entry) + ".png"
    target = project/"Images"/name
    if any(item != target for item in old):
        raise RuntimeError("Archive alternate-format image before regeneration")
    requested = entry.visualMethod if entry.visualMethod != "inherit" else method
    effective = "commons" if requested == "auto" else requested
    priorities = entry.sourcePriorities or source_priorities or SOURCE_PRIORITIES
    fallbacks = entry.fallbackMethods or fallback_methods or ([] if requested != "auto" else LOCAL_METHODS)
    entry = entry.model_copy(update={"sourcePriorities": priorities})
    fallback_reason = ""
    try:
        data, provenance = _visual(project, entry, ratio, cancel, effective, period, refresh, nonai, log, template_override)
    except (RuntimeError, ValueError, OSError) as first_error:
        if cancel() or entry.candidateId or effective == "cloud":
            raise
        last_error = first_error
        for fallback in dict.fromkeys(fallbacks):
            if fallback == effective or not _has_data(entry, fallback):
                if fallback != effective:
                    log("Skipped fallback without required structured data: " + fallback)
                continue
            log("Visual fallback: " + fallback + " after " + str(last_error))
            try:
                data, provenance = _visual(project, entry, ratio, cancel, fallback, period, refresh, True, log, template_override)
                fallback_reason = str(last_error)
                break
            except (RuntimeError, ValueError, OSError) as error:
                if cancel():
                    raise
                last_error = error
                log("Fallback failed: " + str(error))
        else:
            raise last_error
    provenance = dict(provenance)
    provenance.setdefault("provider", provenance.get("method", "local"))
    provenance["requested_method"] = requested
    provenance["actual_method"] = provenance.get("method", effective)
    source_success = requested in ("auto", "commons") and provenance["actual_method"] in ("commons", "met", "smithsonian")
    provenance["fallback"] = provenance["actual_method"] != requested and not source_success
    provenance["fallback_reason"] = fallback_reason if provenance["fallback"] else ""
    with Image.open(io.BytesIO(data)) as loaded:
        loaded.load()
        original = loaded.convert("RGB")
    final = overlay(original, entry, ratio, project, template_override)
    if cancel():
        raise RuntimeError("Cancelled")
    digest = _commit_images(project, original, final, name)
    current = records(project)
    current[key(project, entry)] = {
        "key": fingerprint(entry, ratio, method, source_priorities, fallback_methods, template_override),
        "sha": digest,
        "approved": False,
        "provenance": provenance,
    }
    atomic_json(project/"ImageGenerated.json", current)
    from historical_library import export_attribution
    export_attribution(project)
    return provenance


def _visual(project, entry, ratio, cancel, method, period, refresh, nonai, log, template_override):
    if nonai and method not in ("commons", *LOCAL_METHODS):
        raise RuntimeError("Non-AI job cannot use cloud providers")
    if method == "commons":
        from historical_candidates import discover
        from historical_library import acquire
        try:
            result = discover(project, entry, period, refresh)
        except (RuntimeError, OSError, ValueError) as error:
            if not entry.factCardFallback or entry.fallbackMethods or entry.candidateId or cancel():
                raise
            result = {"queries": [], "candidates": [], "warnings": [str(error)]}
        log("Queries: " + str(result.get("queries", [])) + "; eligible candidates: " + str(len(result.get("candidates", []))))
        for warning in result.get("warnings", []):
            log("Search warning: " + warning)
        candidates = result.get("candidates", [])
        if entry.candidateId:
            candidates = [candidate for candidate in candidates if candidate["id"] == entry.candidateId]
        if not entry.candidateId:
            for candidate in candidates:
                if candidate["score"] < 45:
                    log(f"Rejected {candidate['id']} ({candidate['title']}): relevance {candidate['score']} below 45")
            candidates = [candidate for candidate in candidates if candidate["score"] >= 45]
        for candidate in candidates:
            if cancel():
                raise RuntimeError("Cancelled")
            try:
                data, provenance = acquire(candidate, project, key(project, entry), cancel)
                break
            except (ValueError, OSError, RuntimeError) as error:
                if cancel():
                    raise
                log("Rejected " + candidate["id"] + ": " + str(error))
        else:
            if entry.factCardFallback and not entry.candidateId and not entry.fallbackMethods:
                log("No eligible candidate; legacy fact-card fallback enabled")
                from local_graphics import render
                return render(entry, ratio, "fact_card", project, template_override)
            raise RuntimeError("No usable historical candidate; revise keywords or select another image")
        provenance["method"] = provenance.get("provider", "commons")
        return data, provenance
    if method in ("historical_timeline", "comparison_graphic", "historical_map", "fact_card"):
        from local_graphics import render
        return render(entry, ratio, method, project, template_override)
    if method == "historical_collage":
        from collage import render
        return render(project, entry, ratio, period, refresh, cancel, template_override)
    if method == "cloud":
        from providers import fetch
        return fetch(project.name, entry, ratio), {"method": "cloud", "provider": "cloud", "source": "Configured AI provider", "license": "Provider terms"}
    raise RuntimeError("Unknown visual method")
