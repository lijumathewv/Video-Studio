"""Shared cache, throttling and availability state for free historical sources."""
from __future__ import annotations

import json
import sqlite3
import time
import urllib.error
import urllib.request
from contextlib import closing
from email.utils import parsedate_to_datetime

from queue_store import DB

UA = "VideoStudio/0.6.8 (local historical video production)"


def _tables(c):
    c.execute("CREATE TABLE IF NOT EXISTS source_cache (provider TEXT,key TEXT,created REAL,data TEXT,PRIMARY KEY(provider,key))")
    c.execute("CREATE TABLE IF NOT EXISTS source_throttle (provider TEXT PRIMARY KEY,next_at REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS source_availability (provider TEXT PRIMARY KEY,checked REAL,available INTEGER,message TEXT)")


def cached(provider: str, key: str, ttl: int, refresh: bool = False):
    DB.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DB, timeout=30)) as c:
        _tables(c)
        row = c.execute("SELECT created,data FROM source_cache WHERE provider=? AND key=?", (provider, key)).fetchone()
    if row and not refresh and time.time()-row[0] < ttl:
        return json.loads(row[1])
    return None


def remember(provider: str, key: str, value, ttl: int):
    with closing(sqlite3.connect(DB, timeout=30)) as c, c:
        _tables(c)
        c.execute("INSERT OR REPLACE INTO source_cache VALUES (?,?,?,?)", (provider, key, time.time(), json.dumps(value)))
        c.execute("DELETE FROM source_cache WHERE provider=? AND created<?", (provider, time.time()-max(ttl*7, 86400)))


def availability(provider: str, configured: bool = True):
    with closing(sqlite3.connect(DB, timeout=30)) as c:
        _tables(c)
        row = c.execute("SELECT checked,available,message FROM source_availability WHERE provider=?", (provider,)).fetchone()
    if not configured:
        return {"available": False, "configured": False, "message": "API key not configured"}
    if not row:
        return {"available": True, "configured": True, "message": "Not checked in this environment"}
    return {"available": bool(row[1]), "configured": True, "message": row[2], "checked": row[0]}


def set_availability(provider: str, available: bool, message: str):
    with closing(sqlite3.connect(DB, timeout=30)) as c, c:
        _tables(c)
        c.execute("INSERT OR REPLACE INTO source_availability VALUES (?,?,?,?)", (provider, time.time(), int(available), message[:500]))


def _retry_delay(exc):
    raw = exc.headers.get("Retry-After", "") if exc.headers else ""
    try:
        return max(1.0, float(raw))
    except (TypeError, ValueError):
        try:
            return max(1.0, parsedate_to_datetime(raw).timestamp()-time.time())
        except (TypeError, ValueError, OverflowError):
            return 120.0


def reserve(provider: str, interval: float):
    with closing(sqlite3.connect(DB, timeout=30)) as c, c:
        _tables(c)
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT next_at FROM source_throttle WHERE provider=?", (provider,)).fetchone()
        now = time.time()
        next_at = row[0] if row else now
        if next_at-now > 10:
            raise RuntimeError(provider + " cooldown active; retry later")
        slot = max(now, next_at)
        c.execute("INSERT OR REPLACE INTO source_throttle VALUES (?,?)", (provider, slot+interval))
    time.sleep(max(0, slot-time.time()))


def cooldown(provider: str, delay: float):
    with closing(sqlite3.connect(DB, timeout=30)) as c, c:
        _tables(c)
        c.execute("INSERT OR REPLACE INTO source_throttle VALUES (?,?)", (provider, time.time()+max(60, delay)))


def request_json(provider: str, url: str, limit: int = 8_000_000, interval: float = .25):
    reserve(provider, interval)
    try:
        request = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=45) as response:
            raw = response.read(limit+1)
            if len(raw) > limit:
                raise RuntimeError(provider + " response too large")
        value = json.loads(raw)
        set_availability(provider, True, "Available")
        return value
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            cooldown(provider, _retry_delay(exc))
        set_availability(provider, False, f"HTTP {exc.code}")
        raise RuntimeError(f"{provider} HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        set_availability(provider, False, type(exc).__name__)
        raise RuntimeError(provider + " unavailable") from None
