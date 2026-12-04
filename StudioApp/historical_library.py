"""Content-addressed Commons library and project attribution helpers."""
import hashlib
import io
import json
import re
import sqlite3
import tempfile
import urllib.parse
from contextlib import closing
from pathlib import Path
from PIL import Image, ImageOps
from queue_store import DB
from commons_search import relevance
from visuals import request

def connect_library():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB, timeout=30)
    c.execute("CREATE TABLE IF NOT EXISTS historical_library (id TEXT PRIMARY KEY, digest TEXT NOT NULL, metadata TEXT NOT NULL)")
    return c

def library_path(digest):
    if not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise ValueError("Invalid image digest")
    return DB.parent / "ImageLibrary" / "Originals" / (digest + ".png")

def normalized(data):
    with Image.open(io.BytesIO(data)) as im:
        if im.width * im.height > 40000000:
            raise ValueError("Image exceeds pixel limit")
        im = ImageOps.exif_transpose(im).convert("RGB")
        out = io.BytesIO()
        im.save(out, format="PNG")
        return out.getvalue()

def digest_image(data):
    return hashlib.sha256(data).hexdigest()

def used_images(project, current_key):
    from imagegen import records
    ids, hashes = set(), set()
    for key, record in records(project).items():
        if key == current_key:
            continue
        if not any(f.is_file() and f.stem == key for f in (project/"Images").glob("*")):
            continue
        meta = record.get("provenance", {})
        for component in [meta,*meta.get("components",[])]:
            if component.get("id"):ids.add(str(component["id"]))
            if component.get("original_digest"):hashes.add(component["original_digest"])
    for f in (project/"OriginalImages").glob("*"):
        if f.is_file() and f.stem != current_key and f.suffix.lower() in (".png",".jpg",".jpeg",".webp"):
            try:
                hashes.add(digest_image(normalized(f.read_bytes())))
            except (OSError, ValueError):
                continue
    return ids, hashes

def validate_candidate(candidate):
    license = candidate.get("license", "")
    match = re.fullmatch(r"CC BY (2.0|2.5|3.0|4.0)", license)
    if license not in ("Public domain","CC0","CC0 1.0") and not (
        match and candidate.get("creator") and
        candidate.get("license_url","").rstrip("/") ==
        "https://creativecommons.org/licenses/by/"+match.group(1)):
        raise ValueError("Unsupported licence")
    provider = candidate.get("provider", "commons")
    if re.fullmatch(r"met:[0-9]+",str(candidate.get("id",""))):
        source = urllib.parse.urlsplit(candidate.get("source", ""))
        image = urllib.parse.urlsplit(candidate.get("url", ""))
        if license not in ("CC0", "CC0 1.0") or image.scheme != "https" or image.hostname != "images.metmuseum.org" or source.scheme != "https" or source.hostname not in ("www.metmuseum.org", "metmuseum.org"):
            raise ValueError("Invalid Met provenance")
        return
    if provider == "smithsonian" or str(candidate.get("id", "")).startswith("smithsonian:"):
        source = urllib.parse.urlsplit(candidate.get("source", ""))
        image = urllib.parse.urlsplit(candidate.get("url", ""))
        valid_source = source.scheme == "https" and bool(source.hostname) and (source.hostname == "si.edu" or source.hostname.endswith(".si.edu"))
        valid_image = image.scheme == "https" and bool(image.hostname) and (image.hostname == "si.edu" or image.hostname.endswith(".si.edu"))
        if license not in ("CC0", "CC0 1.0") or not valid_source or not valid_image or len(str(candidate.get("id", ""))) > 252:
            raise ValueError("Invalid Smithsonian CC0 provenance")
        return
    if not re.fullmatch(r"[0-9]+", str(candidate.get("id",""))):
        raise ValueError("Invalid Commons page ID")
    u = urllib.parse.urlsplit(candidate.get("url",""))
    if u.scheme != "https" or u.netloc != "upload.wikimedia.org":
        raise ValueError("Invalid Commons image URL")
    s = urllib.parse.urlsplit(candidate.get("source",""))
    if s.scheme != "https" or s.netloc != "commons.wikimedia.org":
        raise ValueError("Invalid Commons source URL")

def lookup(page_id):
    with closing(connect_library()) as c:
        row = c.execute("SELECT digest,metadata FROM historical_library WHERE id=?", (str(page_id),)).fetchone()
    if not row:
        return None
    path = library_path(row[0])
    if not path.is_file():
        return None
    data = path.read_bytes()
    if digest_image(data) != row[0]:
        return None
    meta = json.loads(row[1])
    validate_candidate(meta)
    return data, meta

def acquire(candidate, project, current_key, cancel=lambda:False):
    """Accept server-discovered candidates only; never trust client metadata."""
    validate_candidate(candidate)
    ids, hashes = used_images(project, current_key)
    if str(candidate["id"]) in ids:
        raise ValueError("Historical image already used in this project")
    cached = lookup(candidate["id"])
    data = cached[0] if cached else normalized(request(candidate["url"], 30000000))
    digest = digest_image(data)
    if digest in hashes:
        raise ValueError("Identical image already used in this project")
    if cancel():
        raise RuntimeError("Cancelled")
    return data, dict(candidate, original_digest=digest, method=candidate.get("provider","commons"))

def remember(data, metadata):
    """Call only after explicit approval of the saved project image."""
    validate_candidate(metadata)
    digest = digest_image(data)
    if digest != metadata.get("original_digest"):
        raise ValueError("Original image no longer matches provenance")
    path = library_path(digest)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(data)
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    with closing(connect_library()) as c, c:
        c.execute("INSERT OR REPLACE INTO historical_library VALUES (?,?,?)",
                  (str(metadata["id"]), digest, json.dumps(metadata, ensure_ascii=False)))

def search_library(subject, period="", geography="", heading="", exclude=(), limit=12):
    excluded = set(exclude)
    with closing(connect_library()) as c:
        rows = c.execute("SELECT id,digest,metadata FROM historical_library").fetchall()
    out = []
    for page_id,digest,raw in rows:
        if page_id in excluded or not library_path(digest).is_file():
            continue
        meta = json.loads(raw)
        try:
            validate_candidate(meta)
        except ValueError:
            continue
        score = relevance(meta, subject, period, geography, heading)
        if score > 10:
            out.append(dict(meta, score=score, library=True))
    return sorted(out,key=lambda x:(-x["score"],x["id"]))[:max(1,min(30,limit))]

def export_attribution(project):
    from imagegen import records, atomic_json
    rows = []
    for key, record in sorted(records(project).items()):
        meta = record.get("provenance", {})
        if not meta or not any(f.is_file() and f.stem == key for f in (project/"Images").glob("*")):
            continue
        matching=[f for f in (project/"Images").glob("*") if f.is_file() and f.stem==key]
        if len(matching)!=1 or record.get("sha")!=hashlib.sha256(matching[0].read_bytes()).hexdigest():
            continue
        for component in meta.get("components") or [meta]:
            rows.append(dict(image=key, approved=bool(record.get("approved")),
                         **{k:component.get(k,"") for k in ("title","creator","source","license","license_url","changes","method")}))
    atomic_json(project/"Attribution.json", rows)
    lines = ["Image credits: "+project.name, ""]
    for row in rows:
        lines.extend([row["image"]+" | "+("Approved" if row["approved"] else "Pending review"),
                      row["title"], "Creator: "+(row["creator"] or "Not recorded"),
                      "Source: "+row["source"], "Licence: "+row["license"]+" "+row["license_url"],
                      "Modifications: "+row["changes"], ""])
    with tempfile.NamedTemporaryFile(mode="w",encoding="utf8",dir=project,delete=False) as f:
        tmp = Path(f.name)
        f.write("\n".join(lines))
    try:
        tmp.replace(project/"Attribution.txt")
    finally:
        tmp.unlink(missing_ok=True)
    return rows
