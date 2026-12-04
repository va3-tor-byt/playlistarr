"""TVmaze lookups (free, no key). Cached in memory."""
import re
import threading
import time
from datetime import datetime

import requests

BASE = "https://api.tvmaze.com"
TTL = 6 * 3600
_cache = {}
_lock = threading.Lock()
_TAGS = re.compile(r"<[^>]+>")


def _get(path, params=None):
    key = (path, tuple(sorted((params or {}).items())))
    with _lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < TTL:
            return hit[1]
    for attempt in range(3):
        r = requests.get(BASE + path, params=params, timeout=15)
        if r.status_code == 429:  # TVmaze rate limit: back off briefly
            time.sleep(2 + attempt * 2)
            continue
        r.raise_for_status()
        data = r.json()
        with _lock:
            _cache[key] = (time.time(), data)
        return data
    r.raise_for_status()


def _clean(text):
    return _TAGS.sub("", text or "").strip()


def _show(s):
    img = (s.get("image") or {})
    ext = (s.get("externals") or {})
    premiered = s.get("premiered") or ""
    return {"id": s["id"], "title": s.get("name"), "year": int(premiered[:4]) if premiered[:4].isdigit() else None,
            "network": ((s.get("network") or s.get("webChannel") or {}) or {}).get("name"),
            "poster": img.get("medium"), "tvdb_id": ext.get("thetvdb"), "status": s.get("status"),
            "summary": _clean(s.get("summary"))[:300]}


def search(q):
    return [_show(x["show"]) for x in _get("/search/shows", {"q": q})][:15]


def show(show_id):
    return _show(_get(f"/shows/{int(show_id)}"))


def episodes(show_id):
    out = []
    for e in _get(f"/shows/{int(show_id)}/episodes", {"specials": 1}):
        airdate = e.get("airdate") or None
        special = e.get("type") == "significant_special" or e.get("number") is None
        out.append({"tvmaze_id": e["id"], "title": e.get("name") or "", "summary": _clean(e.get("summary")),
                    "season": 0 if special else e.get("season"), "episode": e.get("number") or 0,
                    "airdate": airdate, "special": special,
                    "runtime": e.get("runtime"), "image": (e.get("image") or {}).get("medium")})
    return out


def parse_date(s):
    try:
        return datetime.strptime(s[:10], "%Y-%m-%d") if s else None
    except ValueError:
        return None
