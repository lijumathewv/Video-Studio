"""Deterministic local educational graphics using only author-supplied facts."""
from __future__ import annotations

import io
import math
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from visual_templates import default_template, font, merge, resolve


def _template(project: Path | None, override: dict[str, Any] | None, ratio: str) -> dict[str, Any]:
    return resolve(project, override, ratio) if project else merge(default_template(), override)


def _wrap(draw: ImageDraw.ImageDraw, value: str, face, width: float, max_lines: int = 5) -> list[str]:
    words = value.split()
    lines: list[str] = []
    line = ""
    for word in words:
        if draw.textlength(word, font=face) > width:
            raise ValueError("Structured text contains a word too long for the safe area")
        trial = (line + " " + word).strip()
        if line and draw.textlength(trial, font=face) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    if len(lines) > max_lines:
        raise ValueError("Structured text exceeds the available layout")
    return lines


def _text_block(draw, xy, value, face, fill, width, line_height, max_lines=5):
    x, y = xy
    lines = _wrap(draw, value, face, width, max_lines)
    for line in lines:
        draw.text((x, y), line, font=face, fill=fill)
        y += line_height
    return y


def _canvas(ratio: str, template: dict[str, Any]):
    size = (1920, 1080) if ratio == "16:9" else (1080, 1920)
    image = Image.new("RGB", size, template["backgroundColor"])
    return image, ImageDraw.Draw(image), size


def _validate_items(data: dict[str, Any], minimum=2, maximum=6):
    items = data.get("items", [])
    if not isinstance(items, list) or not minimum <= len(items) <= maximum:
        raise ValueError(f"Supply {minimum} to {maximum} structured visualData.items")
    clean = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Each graphic item must be an object")
        label = item.get("label") or item.get("date") or ""
        detail = item.get("detail") or item.get("explanation") or ""
        if not isinstance(label, str) or not label.strip() or not isinstance(detail, str) or not detail.strip():
            raise ValueError("Each graphic item requires author-supplied label/date and detail")
        if len(label) > 120 or len(detail) > 360:
            raise ValueError("Structured graphic text is too long")
        clean.append((label.strip(), detail.strip()))
    return clean


def _fact_card(image, draw, size, e, template):
    w, h = size
    facts = e.visualData.get("facts", [])
    if not isinstance(facts, list) or len(facts) > 6 or any(not isinstance(x, str) or not x.strip() or len(x) > 320 for x in facts):
        raise ValueError("Supply up to six non-empty author-verified visualData.facts strings")
    margin = int(w * max(template["margin"], template["safeArea"]))
    draw.rounded_rectangle((margin, int(h * .25), w-margin, int(h * .9)), radius=max(12, int(w*.012)), outline=template["accentColor"], width=max(3, int(w*.0025)), fill=template["panelColor"])
    face = font(template, w*.025)
    y = int(h * .34)
    width = w - 2*margin - int(w*.12)
    if not facts:
        draw.line((margin+40, int(h*.52), w-margin-40, int(h*.52)), fill=template["accentColor"], width=4)
        draw.text((margin+40, int(h*.58)), "HISTORICAL CONTEXT", font=font(template, w*.032, True), fill=template["accentColor"])
    for fact in facts:
        lines = _wrap(draw, fact.strip(), face, width, 4)
        line_height = int(w*.034)
        required = len(lines)*line_height + int(h*.025)
        if y + required > h*.86:
            raise ValueError("Facts exceed the template safe area")
        draw.ellipse((margin+40, y+12, margin+56, y+28), fill=template["accentColor"])
        for line in lines:
            draw.text((margin+80, y), line, font=face, fill=template["textColor"])
            y += line_height
        y += int(h*.02)


def _timeline(image, draw, size, e, template):
    w, h = size
    items = _validate_items(e.visualData, 2, 8)
    top, bottom = int(h*.31), int(h*.9)
    step = (bottom-top)/len(items)
    left = int(w*.12)
    label_face = font(template, min(w*.027, step*.24), True)
    detail_face = font(template, min(w*.019, step*.18))
    for index, (label, detail) in enumerate(items):
        y = int(top + index*step)
        draw.ellipse((left-26, y+8, left-8, y+26), fill=template["accentColor"])
        if index < len(items)-1:
            draw.line((left-17, y+26, left-17, int(y+step)+8), fill=template["accentColor"], width=4)
        box = (left+10, y, int(w*.9), int(y+step-10))
        draw.rounded_rectangle(box, radius=12, fill=template["panelColor"])
        text_x = left+34
        next_y = _text_block(draw, (text_x, y+10), label, label_face, template["accentColor"], w*.68, int(label_face.size*1.18), 2)
        _text_block(draw, (text_x, next_y+4), detail, detail_face, template["textColor"], w*.68, int(detail_face.size*1.25), 3)


def _comparison(image, draw, size, e, template, ratio):
    w, h = size
    items = _validate_items(e.visualData, 2, 6)
    cols = 2 if ratio == "16:9" else 1
    rows = math.ceil(len(items)/cols)
    gap = int(w*.025)
    left, top = int(w*.07), int(h*.31)
    area_w, area_h = int(w*.86), int(h*.58)
    cell_w = (area_w-gap*(cols-1))//cols
    cell_h = (area_h-gap*(rows-1))//rows
    for index, (label, detail) in enumerate(items):
        col, row = index%cols, index//cols
        x, y = left+col*(cell_w+gap), top+row*(cell_h+gap)
        draw.rounded_rectangle((x, y, x+cell_w, y+cell_h), radius=16, fill=template["panelColor"], outline=template["accentColor"], width=3)
        label_face = font(template, min(w*.028, cell_h*.15), True)
        detail_face = font(template, min(w*.019, cell_h*.10))
        next_y = _text_block(draw, (x+24, y+20), label, label_face, template["accentColor"], cell_w-48, int(label_face.size*1.18), 3)
        _text_block(draw, (x+24, next_y+12), detail, detail_face, template["textColor"], cell_w-48, int(detail_face.size*1.3), 6)


def _map(image, draw, size, e, template):
    w, h = size
    locations = e.visualData.get("locations", [])
    if not isinstance(locations, list) or not 2 <= len(locations) <= 12:
        raise ValueError("Supply 2-12 locations with author-verified name, lat and lon")
    points = []
    for location in locations:
        if not isinstance(location, dict) or not str(location.get("name", "")).strip():
            raise ValueError("Each map location requires a name")
        try:
            lat, lon = float(location["lat"]), float(location["lon"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("Each map location requires numeric lat and lon") from None
        if not math.isfinite(lat) or not math.isfinite(lon) or not -90 <= lat <= 90 or not -180 <= lon <= 180:
            raise ValueError("Invalid map coordinates")
        points.append((str(location["name"]).strip()[:80], lat, lon))
    min_lon, max_lon = min(x[2] for x in points), max(x[2] for x in points)
    min_lat, max_lat = min(x[1] for x in points), max(x[1] for x in points)
    box = (int(w*.07), int(h*.31), int(w*.93), int(h*.86))
    draw.rounded_rectangle(box, radius=16, outline=template["accentColor"], width=3, fill=template["panelColor"])
    xspan, yspan = max(max_lon-min_lon, 1), max(max_lat-min_lat, 1)
    face = font(template, w*.018)
    occupied = []
    for index, (name, lat, lon) in enumerate(points):
        x = box[0] + int((lon-min_lon)/xspan*(box[2]-box[0]-w*.12)+w*.06)
        y = box[3] - int((lat-min_lat)/yspan*(box[3]-box[1]-h*.1)+h*.05)
        draw.ellipse((x-8, y-8, x+8, y+8), fill=template["accentColor"])
        label_y = y-14 + (index%3-1)*face.size
        label_box = (x+12, label_y, x+12+draw.textlength(name, font=face), label_y+face.size*1.3)
        if any(not (label_box[2] < old[0] or label_box[0] > old[2] or label_box[3] < old[1] or label_box[1] > old[3]) for old in occupied):
            label_y += face.size*1.4
            label_box = (label_box[0], label_y, label_box[2], label_y+face.size*1.3)
        occupied.append(label_box)
        draw.text((x+12, label_y), name, font=face, fill=template["textColor"])
    draw.text((box[0], int(h*.9)), "Schematic location diagram - no historical political boundaries", font=font(template, w*.017), fill=template["accentColor"])


def render(e, ratio: str, method: str, project: Path | None = None, template_override: dict[str, Any] | None = None):
    template = _template(project, template_override, ratio)
    image, draw, size = _canvas(ratio, template)
    if method == "fact_card":
        _fact_card(image, draw, size, e, template)
    elif method == "historical_timeline":
        _timeline(image, draw, size, e, template)
    elif method == "comparison_graphic":
        _comparison(image, draw, size, e, template, ratio)
    elif method == "historical_map":
        _map(image, draw, size, e, template)
    else:
        raise ValueError("Unsupported local visual method")
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue(), {
        "method": method,
        "provider": "local",
        "source": "Author-supplied structured data / original graphic",
        "license": "Original",
        "title": e.heading,
        "schematic": method == "historical_map",
    }
