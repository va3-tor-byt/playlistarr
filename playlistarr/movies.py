"""Movies: TMDB lookups (optional key), Radarr grabbing, Plex matching."""
import logging
import os
import re
import threading
import time

import requests

from . import store

log = logging.getLogger("playlistarr.movies")
_cache, _lock = {}, threading.Lock()
TTL = 6 * 3600


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


# ── TMDB (optional) ────────────────────────────────────────────────
def tmdb_key():
    return os.environ.get("TMDB_API_KEY") or store.load_settings().get("tmdb_api_key") or ""


def _tmdb(path, **params):
    key = tmdb_key()
    if not key:
        raise RuntimeError("No TMDB key")
    ck = (path, tuple(sorted(params.items())))
    with _lock:
        hit = _cache.get(ck)
        if hit and time.time() - hit[0] < TTL:
            return hit[1]
    headers = {}
    if key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {key}"
    else:
        params["api_key"] = key
    r = requests.get(f"https://api.themoviedb.org/3/{path}", params=params, headers=headers, timeout=15)
    r.raise_for_status()
    data = r.json()
    with _lock:
        _cache[ck] = (time.time(), data)
    return data


def _from_tmdb(m):
    rd = m.get("release_date") or ""
    return {"tmdb_id": m["id"], "title": m.get("title") or m.get("name"), "year": int(rd[:4]) if rd[:4].isdigit() else None,
            "release_date": rd or None,
            "poster": f"https://image.tmdb.org/t/p/w342{m['poster_path']}" if m.get("poster_path") else None}


def tmdb_search(title, year=None):
    params = {"query": title}
    if year:
        params["year"] = year
    res = _tmdb("search/movie", **params).get("results", [])
    if not res and year:
        res = _tmdb("search/movie", query=title).get("results", [])
    return [_from_tmdb(m) for m in res[:8]]


def tmdb_collection(name):
    """Released films in a TMDB collection (e.g. 'The Lord of the Rings Collection'), oldest first."""
    hits = _tmdb("search/collection", query=name).get("results", [])
    if not hits:
        return []
    parts = _tmdb(f"collection/{hits[0]['id']}").get("parts", [])
    films = [_from_tmdb(p) for p in parts if p.get("release_date")]
    films = [f for f in films if f["release_date"] <= time.strftime("%Y-%m-%d")]
    return sorted(films, key=lambda f: f["release_date"])


# ── Radarr ─────────────────────────────────────────────────────────
class RadarrError(Exception):
    pass


def radarr_config():
    s = store.load_settings()
    return ((os.environ.get("RADARR_URL") or s.get("radarr_url") or "").rstrip("/"),
            os.environ.get("RADARR_API_KEY") or s.get("radarr_api_key") or "")


def radarr_configured():
    u, k = radarr_config()
    return bool(u and k)


class Radarr:
    def __init__(self, url=None, key=None):
        if url is None:
            url, key = radarr_config()
        if not url or not key:
            raise RadarrError("Radarr isn't set up yet. Add its address and API key in Settings.")
        self.url, self.key = url.rstrip("/"), key

    def _req(self, method, path, **kw):
        try:
            r = requests.request(method, f"{self.url}/api/v3{path}", headers={"X-Api-Key": self.key},
                                 timeout=kw.pop("timeout", 30), **kw)
        except requests.RequestException as e:
            raise RadarrError(f"Can't reach Radarr: {e}") from e
        if r.status_code == 401:
            raise RadarrError("Radarr rejected the API key")
        if r.status_code >= 400:
            try:
                msg = r.json()
                msg = msg[0].get("errorMessage") if isinstance(msg, list) and msg else msg.get("message", r.text)
            except Exception:  # noqa: BLE001
                msg = r.text
            raise RadarrError(f"Radarr {r.status_code}: {str(msg)[:200]}")
        return r.json() if r.content else None

    def status(self): return self._req("GET", "/system/status")
    def profiles(self): return [{"id": p["id"], "name": p["name"]} for p in self._req("GET", "/qualityprofile")]
    def root_folders(self): return [{"path": f["path"], "free": f.get("freeSpace")} for f in self._req("GET", "/rootfolder")]

    def ensure_tag(self, label):
        for t in self._req("GET", "/tag"):
            if t["label"].lower() == label.lower():
                return t["id"]
        return self._req("POST", "/tag", json={"label": label})["id"]

    def lookup(self, term):
        res = self._req("GET", "/movie/lookup", params={"term": term}) or []
        return [{"tmdb_id": m["tmdbId"], "title": m["title"], "year": m.get("year"),
                 "poster": next((i.get("remoteUrl") for i in m.get("images", []) if i.get("coverType") == "poster"), None)}
                for m in res if m.get("tmdbId")][:8]

    def movie_by_tmdb(self, tmdb_id):
        res = self._req("GET", "/movie", params={"tmdbId": int(tmdb_id)}) or []
        res = [m for m in res if int(m.get("tmdbId") or 0) == int(tmdb_id)]
        return res[0] if res else None

    def add(self, tmdb_id, profile_id, root, tag_id):
        found = self._req("GET", "/movie/lookup/tmdb", params={"tmdbId": int(tmdb_id)})
        if isinstance(found, list):
            found = found[0] if found else None
        if not found:
            raise RadarrError(f"Radarr can't find TMDB movie {tmdb_id}")
        body = {**found, "qualityProfileId": int(profile_id), "rootFolderPath": root, "monitored": True,
                "minimumAvailability": "released", "tags": [tag_id],
                "addOptions": {"searchForMovie": False, "monitor": "movieOnly"}}
        return self._req("POST", "/movie", json=body)

    def set_monitored(self, movie, on=True):
        return self._req("PUT", f"/movie/{movie['id']}", json={**movie, "monitored": on})

    def movie(self, movie_id): return self._req("GET", f"/movie/{int(movie_id)}")

    def search(self, movie_ids):
        return self._req("POST", "/command", json={"name": "MoviesSearch", "movieIds": list(movie_ids)})["id"]

    def command_status(self, cmd_id):
        try:
            return self._req("GET", f"/command/{int(cmd_id)}").get("status", "completed")
        except RadarrError:
            return "completed"

    def queue(self):
        from .sonarr import queue_info
        data = self._req("GET", "/queue", params={"pageSize": 2000}) or {}
        return {r["movieId"]: queue_info(r) for r in data.get("records", []) if r.get("movieId")}

    def remove_queue(self, queue_id, blocklist=True):
        self._req("DELETE", f"/queue/{int(queue_id)}", params={
            "removeFromClient": "true", "blocklist": "true" if blocklist else "false", "skipRedownload": "true"})

    def delete_file(self, file_id):
        if file_id:
            self._req("DELETE", f"/moviefile/{int(file_id)}")


def client():
    return Radarr()


# ── Resolving movie names ──────────────────────────────────────────
def _best(cands, title, year):
    if not cands:
        return None
    nt = _norm(title)
    def score(c):
        s = 0
        if _norm(c["title"]) == nt:
            s += 10
        elif nt and (nt in _norm(c["title"]) or _norm(c["title"]) in nt):
            s += 4
        if year and c.get("year") and abs(int(c["year"]) - int(year)) <= 1:
            s += 6
        return s
    best = max(cands, key=score)
    return best if score(best) >= 4 or not year else None


def resolve(title, year=None):
    """Find one real movie for a title (+year). TMDB first, then Radarr lookup. None if nothing fits."""
    try:
        if tmdb_key():
            return _best(tmdb_search(title, year), title, year)
        if radarr_configured():
            return _best(client().lookup(f"{title} {year}" if year else title), title, year)
    except Exception as e:  # noqa: BLE001
        log.warning("movie lookup failed for %s: %s", title, e)
    return None


def search(q):
    if tmdb_key():
        return tmdb_search(q)
    if radarr_configured():
        return client().lookup(q)
    return []


def can_lookup():
    return bool(tmdb_key() or radarr_configured())


# ── Plex ───────────────────────────────────────────────────────────
def plex_movie(server, movie):
    from plexapi.exceptions import NotFound
    for section in server.library.sections():
        if section.type != "movie":
            continue
        try:
            found = section.getGuid(f"tmdb://{movie['tmdb_id']}")
            if found is not None:
                return found
        except (NotFound, Exception):  # noqa: BLE001
            pass
        try:
            for m in section.search(title=movie["title"], libtype="movie"):
                if _norm(m.title) == _norm(movie["title"]) and (not movie.get("year") or not m.year
                                                                or abs(int(m.year) - int(movie["year"])) <= 1):
                    return m
        except Exception:  # noqa: BLE001
            pass
    return None
