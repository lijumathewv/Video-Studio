"""Persistent, validated channel visual templates and portable font helpers."""
from __future__ import annotations

import json
import re
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from typing import Any

from PIL import Image, ImageEnhance, ImageFont
from pydantic import BaseModel, Field, field_validator

from queue_store import connect


COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


class VisualTemplate(BaseModel):
    backgroundColor: str = "#18232b"
    textColor: str = "#ffffff"
    accentColor: str = "#d6b77e"
    panelColor: str = "#293b46"
    fontRegular: str = "DejaVu Sans"
    fontBold: str = "DejaVu Sans Bold"
    headingStyle: dict[str, Any] = Field(default_factory=lambda: {"size": 0.043, "align": "left"})
    subheadingStyle: dict[str, Any] = Field(default_factory=lambda: {"size": 0.025, "align": "left"})
    textPosition: str = "top"
    margin: float = Field(0.06, ge=0.02, le=0.2)
    safeArea: float = Field(0.04, ge=0.0, le=0.15)
    logo: str = ""
    watermark: str = ""
    watermarkOpacity: float = Field(0.25, ge=0.0, le=1.0)
    landscape: dict[str, Any] = Field(default_factory=dict)
    portrait: dict[str, Any] = Field(default_factory=dict)
    timelineStyle: dict[str, Any] = Field(default_factory=dict)
    mapStyle: dict[str, Any] = Field(default_factory=dict)
    collageStyle: dict[str, Any] = Field(default_factory=dict)
    comparisonStyle: dict[str, Any] = Field(default_factory=dict)
    factCardStyle: dict[str, Any] = Field(default_factory=dict)

    @field_validator("backgroundColor", "textColor", "accentColor", "panelColor")
    @classmethod
    def valid_color(cls, value: str) -> str:
        if not COLOR.fullmatch(value):
            raise ValueError("Colours must use #RRGGBB")
        return value.lower()

    @field_validator("logo", "watermark")
    @classmethod
    def safe_asset(cls, value: str) -> str:
        if value and (Path(value).name != value or Path(value).suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}):
            raise ValueError("Template assets must be image filenames in the channel Assets folder")
        return value


def _table(c) -> None:
    c.execute("CREATE TABLE IF NOT EXISTS visual_templates (scope TEXT PRIMARY KEY, data TEXT NOT NULL)")


def default_template() -> dict[str, Any]:
    return VisualTemplate().model_dump()


def get_channel(channel_id: str) -> dict[str, Any]:
    with closing(connect()) as c:
        _table(c)
        row = c.execute("SELECT data FROM visual_templates WHERE scope=?", ("channel:" + channel_id,)).fetchone()
    return VisualTemplate(**json.loads(row[0])).model_dump() if row else default_template()


def save_channel(channel_id: str, data: dict[str, Any]) -> dict[str, Any]:
    template = VisualTemplate(**data).model_dump()
    with closing(connect()) as c, c:
        _table(c)
        c.execute("INSERT OR REPLACE INTO visual_templates VALUES (?,?)", ("channel:" + channel_id, json.dumps(template)))
    return template


def merge(base: dict[str, Any], override: dict[str, Any] | None) -> dict[str, Any]:
    result = deepcopy(base)
    for key, value in (override or {}).items():
        if key not in result:
            raise ValueError("Unknown visual template field: " + key)
        if isinstance(result[key], dict) and isinstance(value, dict):
            result[key].update(value)
        else:
            result[key] = value
    return VisualTemplate(**result).model_dump()


def resolve(project: Path, override: dict[str, Any] | None = None, ratio: str = "16:9") -> dict[str, Any]:
    channel_id = project.parent.parent.name if project.parent.name == "Projects" else "indian-history"
    template = merge(get_channel(channel_id), override)
    return merge(template, template["landscape" if ratio == "16:9" else "portrait"])


def font_path(name: str, bold: bool = False) -> str | None:
    requested = (name or "").casefold()
    candidates = [
        Path("C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/calibrib.ttf" if bold else "C:/Windows/Fonts/calibri.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    if "dejavu" in requested:
        candidates = candidates[2:] + candidates[:2]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def font(template: dict[str, Any], size: int, bold: bool = False):
    path = font_path(template["fontBold" if bold else "fontRegular"], bold)
    return ImageFont.truetype(path, max(8, int(size))) if path else ImageFont.load_default(size=max(8, int(size)))


def asset(project: Path, name: str) -> Path | None:
    if not name:
        return None
    root = (project.parent.parent / "Assets").resolve()
    candidate = (root / name).resolve()
    return candidate if candidate.parent == root and candidate.is_file() else None


def apply_branding(image: Image.Image, project: Path, template: dict[str, Any]) -> Image.Image:
    out = image.convert("RGBA")
    for field, corner in (("logo", "top"), ("watermark", "bottom")):
        path = asset(project, template.get(field, ""))
        if not path:
            continue
        with Image.open(path) as source:
            mark = source.convert("RGBA")
            max_width = int(out.width * (0.16 if field == "logo" else 0.2))
            mark.thumbnail((max_width, int(out.height * 0.14)))
            if field == "watermark":
                alpha = mark.getchannel("A")
                mark.putalpha(ImageEnhance.Brightness(alpha).enhance(template["watermarkOpacity"]))
            x = out.width - mark.width - int(out.width * template["margin"])
            y = int(out.height * template["margin"]) if corner == "top" else out.height - mark.height - int(out.height * template["margin"])
            out.alpha_composite(mark, (x, y))
    return out.convert("RGB")
