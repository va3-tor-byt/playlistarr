"""v3.4: library snapshot cache (speed). Run: python tests/test_speed.py"""
import os
import sys
import tempfile
import threading
import time

os.environ["DATA_DIR"] = tempfile.mkdtemp()
os.environ["PLAYLISTARR_SYNC_INLINE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

import mockplex  # noqa: E402
from mockplex import OWNER  # noqa: E402
from playlistarr import app as A, engine, libcache, store  # noqa: E402

engine._plex = OWNER
c = A.app.test_client()
fails = []


def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))
    if not cond:
        fails.append(name)


class Counted:
    """Wraps a mock section: adds Plex-style timestamps and counts full reads."""
    def __init__(self, inner, delay=0.0):
        self._inner, self.reads, self.delay = inner, 0, delay
        self.updatedAt, self.scannedAt, self.contentChangedAt = 1, 1, 1

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def search(self, libtype=None, **kw):
        if not kw:
            self.reads += 1
            time.sleep(self.delay)
        return self._inner.search(libtype=libtype, **kw)


srv = object()
sec = Counted(OWNER.library.sections()[0])
lt = "episode" if sec.type == "show" else "movie"

# ── snapshot basics ───────────────────────────────────────────────
a = libcache.items(srv, sec, lt)
b = libcache.items(srv, sec, lt)
check("second read comes from the snapshot", sec.reads == 1 and a is b, sec.reads)
sec.contentChangedAt = 2
libcache.items(srv, sec, lt)
check("library change in Plex triggers a re-read", sec.reads == 2, sec.reads)
libcache.items(srv, sec, lt, fresh=True)
check("fresh=True re-reads", sec.reads == 3, sec.reads)
libcache.invalidate()
libcache.items(srv, sec, lt)
check("invalidate() re-reads on next use", sec.reads == 4, sec.reads)
other = object()
libcache.items(other, sec, lt)
check("each Plex user gets its own snapshot (watched state)", sec.reads == 5, sec.reads)
old = libcache.TTL
libcache.TTL = 0
libcache.items(srv, sec, lt)
libcache.TTL = old
check("snapshot older than LIBRARY_CACHE_SECONDS is re-read", sec.reads == 6, sec.reads)

# ── concurrent requests share one read ────────────────────────────
slow = Counted(OWNER.library.sections()[0], delay=0.3)
srv2 = object()
ts = [threading.Thread(target=libcache.items, args=(srv2, slow, lt)) for _ in range(5)]
[t.start() for t in ts]
[t.join() for t in ts]
check("5 simultaneous views read Plex once", slow.reads == 1, slow.reads)

# ── sections without timestamps (old Plex / mocks) are never cached ─
plain = OWNER.library.sections()[0]
n0 = len(libcache.status() and libcache._snap)
libcache.items(object(), plain, lt)
check("no timestamps → no caching", len(libcache._snap) == n0)

# ── engine uses the snapshot ──────────────────────────────────────
wrapped = [Counted(s) for s in OWNER.library.sections()]
orig = engine.media_sections
engine.media_sections = lambda server: [w for w in wrapped if w.type in ("show", "movie")]
rule = store.load_rules()[0]
engine.compute_matches(rule, OWNER)
engine.compute_matches(rule, OWNER)
engine.compute_matches(rule, OWNER)
check("three playlist views read each library once", all(w.reads <= 1 for w in wrapped), [w.reads for w in wrapped])
before = sum(w.reads for w in wrapped)
engine.compute_matches(rule, OWNER, fresh=True)
check("a scheduled/manual check reads Plex fresh", sum(w.reads for w in wrapped) > before)

# ── API ───────────────────────────────────────────────────────────
r = c.get("/api/library").get_json()
check("GET /api/library reports the snapshot", r["enabled"] and r["libraries"] >= 1 and r["items"] > 0, r)
r = c.get(f"/api/rules/{rule['id']}/items").get_json()
check("items include library_at", "library_at" in r and r["library_at"])
r = c.get(f"/api/rules/{rule['id']}/sync").get_json()
check("sync status includes library_at", "library_at" in r)
before = sum(w.reads for w in wrapped)
r = c.post("/api/library/refresh").get_json()
for _ in range(50):
    if sum(w.reads for w in wrapped) > before and not A._warm_lock.locked():
        break
    time.sleep(0.05)
check("Refresh from Plex re-reads in the background", sum(w.reads for w in wrapped) > before)
engine.media_sections = orig

print()
if fails:
    print(f"{len(fails)} FAILED: {fails}")
    sys.exit(1)
print("All speed tests passed")
