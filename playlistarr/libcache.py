"""In-memory snapshot of each Plex library, so playlists don't re-read all of Plex on every view.

Matching a playlist used to call `section.search(libtype=...)` for every library on every request,
which reads every episode in Plex (10-30+ s on a big library). The snapshot is reused until:
  * Plex reports the library changed (its updatedAt / scannedAt / contentChangedAt moved),
  * it is older than LIBRARY_CACHE_SECONDS (default 600; watched state doesn't move those stamps),
  * someone asks for a fresh read (scheduled checks, "Refresh from Plex").
A background job keeps it warm, so requests from the app almost never wait for Plex.
"""
import logging
import os
import threading
import time

log = logging.getLogger("playlistarr.libcache")

TTL = int(os.environ.get("LIBRARY_CACHE_SECONDS", "600") or 600)
ENABLED = os.environ.get("LIBRARY_CACHE", "1") != "0"

_lock = threading.Lock()
_key_locks = {}
_snap = {}      # (server id, section key, libtype) -> {"items", "at", "stamp", "gen"}
_gen = 0        # bumped by invalidate(): every snapshot is re-read on next use
_stats = {"hits": 0, "reads": 0, "last_read_s": None}


def _stamp(section):
    return tuple(str(getattr(section, a, None)) for a in ("updatedAt", "scannedAt", "contentChangedAt"))


def _usable(section):
    # Real Plex sections carry timestamps; without them we can't tell when content changes.
    return ENABLED and any(s != "None" for s in _stamp(section))


def items(server, section, libtype, fresh=False):
    """All items of `libtype` in `section`, from the snapshot when it's still good."""
    if not _usable(section):
        return section.search(libtype=libtype)
    key = (id(server), str(section.key), libtype)
    stamp = _stamp(section)

    def good(e):
        return e and not fresh and e["stamp"] == stamp and e["gen"] == _gen and time.time() - e["at"] < TTL

    asked = time.time()
    with _lock:
        e = _snap.get(key)
        if good(e):
            _stats["hits"] += 1
            return e["items"]
        klock = _key_locks.setdefault(key, threading.Lock())
    with klock:  # one read per library at a time; others wait and reuse it
        with _lock:
            e = _snap.get(key)
            # someone else finished a read while we waited: use it
            if e and e["stamp"] == stamp and e["gen"] == _gen and e["at"] >= asked:
                _stats["hits"] += 1
                return e["items"]
            if good(e):
                _stats["hits"] += 1
                return e["items"]
            gen = _gen
        t0 = time.time()
        got = list(section.search(libtype=libtype))
        took = time.time() - t0
        with _lock:
            _snap[key] = {"items": got, "at": time.time(), "stamp": stamp, "gen": gen}
            _stats["reads"] += 1
            _stats["last_read_s"] = round(took, 2)
        log.info("read %s %ss from %s in %.1fs", len(got), libtype, getattr(section, "title", "?"), took)
        return got


def invalidate():
    """Re-read every library on next use (keeps serving nothing stale)."""
    global _gen
    with _lock:
        _gen += 1


def clear():
    with _lock:
        _snap.clear()
        _key_locks.clear()


def status():
    with _lock:
        ats = [e["at"] for e in _snap.values() if e["gen"] == _gen]
        n = sum(len(e["items"]) for e in _snap.values() if e["gen"] == _gen)
        return {"enabled": ENABLED, "items": n, "libraries": len(ats),
                "oldest_at": min(ats) if ats else None, "newest_at": max(ats) if ats else None,
                "ttl_seconds": TTL, **_stats}


def warm(server, sections, fresh=True):
    """Read every library into the snapshot (used by the background job)."""
    for s in sections:
        libtype = "episode" if s.type == "show" else "movie"
        try:
            items(server, s, libtype, fresh=fresh)
        except Exception as e:  # noqa: BLE001
            log.warning("warming %s failed: %s", getattr(s, "title", "?"), e)
