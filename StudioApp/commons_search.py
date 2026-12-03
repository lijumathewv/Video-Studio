"""Free Wikimedia candidate discovery; no AI provider dependencies."""
import hashlib
import html
import json
import re
import sqlite3
import time
import urllib.parse
import urllib.error
from email.utils import parsedate_to_datetime
from contextlib import closing
from queue_store import DB
from visuals import request

API = "https://commons.wikimedia.org/w/api.php"
TTL = 86400

def reserve_request():
    with closing(sqlite3.connect(DB,timeout=30)) as c, c:
        c.execute('CREATE TABLE IF NOT EXISTS commons_throttle (id INTEGER PRIMARY KEY, next_at REAL)')
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT next_at FROM commons_throttle WHERE id=1').fetchone()
        now=time.time(); next_at=row[0] if row else now
        if next_at-now>10:raise RuntimeError('Wikimedia cooldown active; retry later')
        slot=max(now,next_at)
        c.execute('INSERT OR REPLACE INTO commons_throttle VALUES (1,?)',(slot+3,))
    time.sleep(max(0,slot-time.time()))

def cooldown(exc):
    raw=exc.headers.get('Retry-After','') if exc.headers else ''
    try:delay=float(raw)
    except ValueError:
        try:delay=parsedate_to_datetime(raw).timestamp()-time.time()
        except (ValueError,TypeError,OverflowError):delay=120
    with closing(sqlite3.connect(DB,timeout=30)) as c,c:
        c.execute('INSERT OR REPLACE INTO commons_throttle VALUES (1,?)',(time.time()+max(60,delay),))
STOP = set("the a an of in on and or for to with from by is are image photo".split())

def tokens(value):
    return set(re.findall(r"[^\W_]+", value.casefold())) - STOP

def plain(value):
    return html.unescape(re.sub(r"<[^>]+>", " ", str(value or ""))).strip()

def queries(primary, alternatives="", heading=""):
    raw = [primary, *alternatives.splitlines()]
    if not any(q.strip() for q in raw):
        raw = [heading]
    out = []
    for q in raw:
        q = " ".join(q.split())[:200]
        if q and q.casefold() not in {x.casefold() for x in out}:
            out.append(q)
    return out[:8]

def eligible(page):
    infos = page.get("imageinfo") or []
    if not infos:
        return None
    i = infos[0]
    m = i.get("extmetadata", {})
    def get(k):
        return plain(m.get(k, {}).get("value", ""))
    license = get("LicenseShortName")
    creator = get("Artist")
    license_url = get("LicenseUrl")
    public = license in ("Public domain", "CC0", "CC0 1.0")
    match = re.fullmatch(r"CC BY (2.0|2.5|3.0|4.0)", license)
    attribution = bool(match and creator and
        license_url.rstrip("/") == "https://creativecommons.org/licenses/by/" + match.group(1))
    if not (public or attribution):
        return None
    if get("Restrictions") or i.get("mime") not in ("image/jpeg", "image/png"):
        return None
    url = i.get("thumburl") or i.get("url", "")
    original = i.get("url", "")
    source = i.get("descriptionurl", "")
    if not all(urllib.parse.urlsplit(u).scheme == "https" and
               urllib.parse.urlsplit(u).hostname == "upload.wikimedia.org"
               for u in (url, original)):
        return None
    if urllib.parse.urlsplit(source).hostname != "commons.wikimedia.org" or not source.startswith("https://"):
        return None
    if not page.get("pageid"):
        return None
    return dict(id=str(page["pageid"]), title=page.get("title", ""),
                description=get("ImageDescription")[:4000], creator=creator,
                license=license, license_url=license_url, source=source,
                url=url, original_url=original, width=i.get("width", 0),
                height=i.get("height", 0), attribution_required=attribution,
                changes="Cropped and text overlay added")

def fetch_query(q, refresh=False):
    cache_key = hashlib.sha256(("commons-v1:" + q).encode()).hexdigest()
    DB.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DB, timeout=30)) as c:
        c.execute("CREATE TABLE IF NOT EXISTS commons_search_cache (key TEXT PRIMARY KEY, created REAL, data TEXT)")
        row = c.execute("SELECT created,data FROM commons_search_cache WHERE key=?", (cache_key,)).fetchone()
        if row and not refresh and time.time()-row[0] < TTL:
            return json.loads(row[1])
        params = dict(action="query", generator="search", gsrsearch=q,
                      gsrnamespace=6, gsrlimit=30, prop="imageinfo",
                      iiprop="url|extmetadata|mime|size", iiurlwidth=1920, format="json")
        reserve_request()
        try:
            result = json.loads(request(API+"?"+urllib.parse.urlencode(params), 8000000))
        except urllib.error.HTTPError as exc:
            if exc.code==429:cooldown(exc)
            raise
        if "error" in result:
            raise RuntimeError("Wikimedia search failed: "+str(result["error"].get("code", "")))
        candidates = [x for p in result.get("query", {}).get("pages", {}).values() if (x:=eligible(p))]
        with c:
            c.execute("INSERT OR REPLACE INTO commons_search_cache VALUES (?,?,?)",
                      (cache_key, time.time(), json.dumps(candidates)))
            c.execute("DELETE FROM commons_search_cache WHERE created < ?", (time.time()-7*TTL,))
        return candidates

def relevance(candidate, subject, period="", geography="", heading=""):
    title = tokens(candidate["title"])
    description = tokens(candidate["description"])
    combined = title | description
    def overlap(value, corpus):
        words = tokens(value)
        return len(words & corpus)/len(words) if words else 0
    # Missing context is omitted, not treated as evidence of a match.
    parts = [(45, subject, combined), (15, period, combined),
             (25, geography, combined), (5, subject, title)]
    total = sum(w for w,v,_ in parts if tokens(v)) + 10
    points = sum(w*overlap(v,c) for w,v,c in parts)
    points += 10*min(1, min(candidate["width"],candidate["height"])/1080)
    return round(100*points/total, 1)

def search(primary, alternatives="", heading="", period="", geography="",
           exclude=(), limit=12, refresh=False):
    qs = queries(primary, alternatives, heading)
    if not qs:
        raise ValueError("Enter historical search keywords")
    excluded = set(exclude)
    found = {}
    errors = []
    successful = 0
    for q in qs:
        try:
            candidates = fetch_query(q, refresh)
            successful += 1
        except (OSError, ValueError, RuntimeError) as exc:
            errors.append(str(exc))
            if getattr(exc,"code",None)==429 or "cooldown active" in str(exc):break
            continue
        for candidate in candidates:
            if candidate["id"] in excluded:
                continue
            if candidate["id"] not in found:
                found[candidate["id"]] = dict(candidate, query=q, matched_queries=[q])
            else:
                found[candidate["id"]]["matched_queries"].append(q)
    if not successful:
        raise RuntimeError("All Wikimedia searches failed: "+ "; ".join(errors))
    for candidate in found.values():
        candidate["score"] = max(relevance(candidate, q, period, geography, "") for q in [primary or heading, *candidate["matched_queries"]])
    ranked = sorted(found.values(), key=lambda x: (-x["score"], x["id"]))
    return {"candidates": ranked[:max(1,min(30,limit))], "queries": qs, "warnings": errors}
