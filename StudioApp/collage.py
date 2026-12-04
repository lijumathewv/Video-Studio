"""Compose distinct licensed historical images while retaining component provenance."""
from __future__ import annotations

import io
import os
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from historical_candidates import discover
from historical_library import acquire
from imagegen import key
from visual_templates import font, resolve


def _cache_component(project: Path, data: bytes, digest: str):
    folder = project / "Cache" / "CollageComponents"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / (digest + ".png")
    if target.exists():
        return
    fd, name = tempfile.mkstemp(dir=folder, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        os.replace(name, target)
    finally:
        Path(name).unlink(missing_ok=True)


def render(p, e, ratio, period, refresh, cancel, template_override=None):
    queries = e.visualData.get("queries", [])
    if not isinstance(queries, list) or not 2 <= len(queries) <= 4 or any(not isinstance(query, str) or not query.strip() or len(query) > 200 for query in queries):
        raise ValueError("Collage requires 2-4 explicit historical search queries")
    template = resolve(p, template_override, ratio)
    w, h = (1920, 1080) if ratio == "16:9" else (1080, 1920)
    image = Image.new("RGB", (w, h), template["backgroundColor"])
    draw = ImageDraw.Draw(image)
    components, ids, hashes = [], set(), set()
    cols = 2 if ratio == "16:9" or len(queries) == 2 else 1
    rows = (len(queries)+cols-1)//cols
    gap = max(10, int(w*.012))
    left, top = int(w*.06), int(h*.28)
    area_w, area_h = int(w*.88), int(h*.62)
    cell_w = (area_w-gap*(cols-1))//cols
    cell_h = (area_h-gap*(rows-1))//rows
    for index, query in enumerate(queries):
        entry = e.model_copy(update={"searchKeywords": query.strip(), "alternativeQueries": "", "candidateId": ""})
        result = discover(p, entry, period, refresh)
        for candidate in result["candidates"]:
            if candidate["score"] < 45 or candidate["id"] in ids:
                continue
            if cancel():
                raise RuntimeError("Cancelled")
            try:
                data, metadata = acquire(candidate, p, key(p, e), cancel)
            except (ValueError, OSError, RuntimeError):
                if cancel():
                    raise
                continue
            if metadata["original_digest"] in hashes:
                continue
            ids.add(candidate["id"])
            hashes.add(metadata["original_digest"])
            metadata["collage_query"] = query.strip()
            components.append(metadata)
            _cache_component(p, data, metadata["original_digest"])
            col, row = index%cols, index//cols
            x, y = left+col*(cell_w+gap), top+row*(cell_h+gap)
            with Image.open(io.BytesIO(data)) as source:
                fitted = ImageOps.fit(ImageOps.exif_transpose(source).convert("RGB"), (cell_w, cell_h))
                image.paste(fitted, (x, y))
            draw.rectangle((x, y, x+cell_w, y+cell_h), outline=template["accentColor"], width=max(2, int(w*.002)))
            break
        else:
            raise RuntimeError("No suitable distinct licensed image for collage query: " + query)
    draw.text((left, int(h*.92)), "Licensed component images - see exported component credits", font=font(template, w*.016), fill=template["accentColor"])
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue(), {
        "method": "historical_collage",
        "provider": "multiple",
        "title": e.heading,
        "license": "Multiple - see component credits",
        "source": "Licensed historical images",
        "components": components,
    }
