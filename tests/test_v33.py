"""v3.3: multi-part episodes, automatic sync, stalled downloads. Run: python tests/test_v33.py"""
import datetime as dt
import os
import sys
import tempfile
import time

os.environ["DATA_DIR"] = tempfile.mkdtemp()
os.environ["PLAYLISTARR_SYNC_INLINE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

import mockplex  # noqa: E402
from mockplex import EPS, OWNER, Ep  # noqa: E402
from fakes import FAKE, TVM  # noqa: E402
from playlistarr import app as A, engine, notify, parts, store, wishlist  # noqa: E402

engine._plex = OWNER
c = A.app.test_client()
fails = []


def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))
    if not cond:
        fails.append(name)


sent = []
notify.send = lambda settings, event, force=False: sent.append(event) or []

# ── Multi-part: TVmaze side ───────────────────────────────────────
TVM[107] += [
    {"tvmaze_id": 81, "title": "The Bleakening (1)", "summary": "A Christmas mystery begins.", "season": 8, "episode": 6,
     "airdate": "2017-12-10", "special": False, "image": None},
    {"tvmaze_id": 82, "title": "The Bleakening (2)", "summary": "The kids hunt the Bleaken.", "season": 8, "episode": 7,
     "airdate": "2017-12-17", "special": False, "image": None},
    {"tvmaze_id": 83, "title": "Fort Night (2)", "summary": "Unrelated.", "season": 4, "episode": 3,
     "airdate": "2013-10-20", "special": False, "image": None},
]
rule = {"id": None, "keywords": ["christmas"], "exclude_words": [], "fields": ["title", "summary"], "months": [],
        "month_mode": "off", "wishlist_shows": [{"id": 107, "title": "Bob's Burgers", "year": 2011, "tvdb_id": 194031}]}
found, _ = wishlist.collect(rule, OWNER)
byt = {f["title"]: f for f in found}
check("part 2 pulled in with its part 1", "The Bleakening (2)" in byt and byt["The Bleakening (2)"]["reason"] == "part")
check("part label", byt.get("The Bleakening (2)", {}).get("detail") == "Part 2 of The Bleakening")
check("unrelated '(2)' episode not pulled in", "Fort Night (2)" not in byt)
check("year in brackets isn't a part", parts.part_info("Movie Night (2019)") is None)

# ── Multi-part: library side ──────────────────────────────────────
EPS.append(Ep("Holiday Specials", 2, 1, "Snow Day, Part One", summary="A Christmas blizzard.", aired=dt.datetime(2002, 12, 1)))
EPS.append(Ep("Holiday Specials", 2, 2, "Snow Day, Part Two", summary="Digging out.", aired=dt.datetime(2002, 12, 8)))
mockplex.ALL.extend(EPS[-2:])
lr = c.post("/api/rules", json={"rule": {"name": "Lib", "playlist_title": "Lib Xmas", "keywords": ["christmas"],
                                          "scope": "library", "include_movies": False}}).json
pv = c.post(f"/api/rules/{lr['id']}/preview").json
reasons = {i["title"]: i["reason"] for i in pv["included"]}
check("library: part two added", reasons.get("Snow Day, Part Two") == "part", reasons)
check("library: parts kept together in order", [i["title"] for i in pv["included"] if i["show"] == "Holiday Specials"]
      == ["Snow Day, Part One", "Snow Day, Part Two"])

# ── Automatic sync ────────────────────────────────────────────────
c.post(f"/api/rules/{lr['id']}/apply")
st = c.get(f"/api/rules/{lr['id']}/sync").json
check("status: up to date after apply", st["state"] in ("idle", "ok") and st["pending"] == 0, st)
items = c.get(f"/api/rules/{lr['id']}/items").json["items"]
party = next(i for i in items if i["title"] == "Christmas Party")
c.post(f"/api/rules/{lr['id']}/items/toggle", json={"kind": party["kind"], "key": party["key"], "on": False})
pl = engine.find_playlist(OWNER, "Lib Xmas")
check("unticking syncs to Plex without a button", "Christmas Party" not in [i.title for i in pl.items()])
st = c.get(f"/api/rules/{lr['id']}/sync").json
check("status ok, nothing pending", st["state"] == "ok" and st["pending"] == 0, st)
c.put(f"/api/rules/{lr['id']}", json={"playlist_title": "Lib Xmas", "description": "Snowy", "keywords": ["christmas", "snow"]})
check("Customize save syncs too", engine.find_playlist(OWNER, "Lib Xmas").summary == "Snowy")
h = c.get("/api/history").json
check("edit syncs don't flood Activity", not any(e["trigger"] == "edit" for e in h))
st = c.post(f"/api/rules/{lr['id']}/sync").json
check("Sync now endpoint", st["state"] in ("ok", "syncing"))

# ── Stalled downloads ─────────────────────────────────────────────
r = c.post("/api/rules", json={"rule": {"name": "Bob", "playlist_title": "Bob Xmas", "keywords": ["christmas"], "scope": "shows",
            "wishlist_shows": [{"id": 107, "title": "Bob's Burgers", "year": 2011, "tvdb_id": 194031}],
            "wish_ask": False, "wish_auto": True, "include_movies": False}}).json
rid = r["id"]
c.post(f"/api/rules/{rid}/wishlist/scan")
e48 = FAKE.ep(4, 8)
key48 = next(i["key"] for i in wishlist.items_for(rid) if i["title"] == "Christmas in the Car")


def item(k=key48):
    return next(i for i in wishlist.items_for(rid) if i["key"] == k)


def age(hours, k=key48):
    w = store.load_wishlist()
    w["rules"][rid][k]["progress_at"] = time.time() - hours * 3600
    store.save_wishlist(w)


def stall(qid):
    FAKE.queue_[e48["id"]] = {"progress": 0, "queue_id": qid, "status": "warning", "state": "downloading",
                               "messages": ["The download is stalled with no connections"], "release": f"Bobs.Burgers.S04E08.rel{qid}"}


stall(901)
wishlist.refresh(OWNER)
check("reason shown instead of bare 0%", item()["queue_text"] == "Stalled, no seeders" and item()["state"] == "downloading")
age(3)
wishlist.refresh(OWNER)
check("not retried before 4 h", item()["state"] == "downloading" and not item().get("retries"))
age(4.2)
n = len(FAKE.searches)
wishlist.refresh(OWNER)
check("retried after 4 h: removed + blocklisted", (e48["id"], True) in getattr(FAKE, "removed", []))
check("new search started", len(FAKE.searches) > n and item()["state"] == "searching" and item()["retries"] == 1)
h = c.get("/api/history").json
check("retry logged in Activity", h[0]["trigger"] == "retry" and h[0]["retry"]["attempt"] == 1
      and h[0]["retry"]["release"] == "Bobs.Burgers.S04E08.rel901", h[0].get("retry"))
items = c.get(f"/api/rules/{rid}/items").json["items"]
check("item shows retry count", next(i for i in items if i["key"] == key48)["retries"] == 1)

# Queued in the client doesn't count
FAKE.queue_[e48["id"]] = {"progress": 0, "queue_id": 902, "status": "queued", "state": "downloading", "messages": []}
wishlist.refresh(OWNER)
age(10)
wishlist.refresh(OWNER)
check("queued downloads never count as stalled", item()["state"] == "downloading" and item()["retries"] == 1
      and item()["queue_text"] == "Queued in download client")

# Two more stalls → retries 2 and 3; the next one gives up (no packs)
for qid in (903, 904):
    stall(qid)
    wishlist.refresh(OWNER)
    age(5)
    wishlist.refresh(OWNER)
check("three automatic tries", item()["retries"] == 3, item().get("retries"))
stall(905)
wishlist.refresh(OWNER)
age(5)
sent.clear()
wishlist.refresh(OWNER)
check("gives up after 3 tries → Not found", item()["state"] == "not_found" and "gave up" in (item().get("note") or ""))
check("alert sent when giving up", sent and sent[-1]["retry"]["result"] == "gave_up")
check("Activity shows the give-up", c.get("/api/history").json[0]["retry"]["result"] == "gave_up")

# Failed downloads retry right away
c.post(f"/api/rules/{rid}/wishlist/act", json={"keys": [key48], "action": "retry"})
FAKE.queue_[e48["id"]] = {"progress": 40, "queue_id": 906, "status": "failed", "state": "failedPending", "messages": ["Corrupt"]}
wishlist.refresh(OWNER)
check("failed download retried immediately", item()["state"] == "searching")

# Manual: try another release, then cancel
FAKE.queue_[e48["id"]] = {"progress": 12, "queue_id": 907, "status": "downloading", "state": "downloading", "messages": []}
wishlist.refresh(OWNER)
c.post(f"/api/rules/{rid}/wishlist/act", json={"keys": [key48], "action": "another"})
check("manual 'try another release'", (e48["id"], True) in FAKE.removed and item()["state"] == "searching"
      and c.get("/api/history").json[0]["retry"]["manual"])
FAKE.queue_[e48["id"]] = {"progress": 12, "queue_id": 908, "status": "downloading", "state": "downloading", "messages": []}
wishlist.refresh(OWNER)
c.post(f"/api/rules/{rid}/wishlist/act", json={"keys": [key48], "action": "cancel"})
check("cancel: removed without blocklist, skipped, unmonitored", (e48["id"], False) in FAKE.removed
      and item()["state"] == "skipped" and not FAKE.eps[e48["id"]]["monitored"])

# Season-pack fallback after giving up
c.put(f"/api/rules/{rid}", json={"wish_packs": True})
c.post(f"/api/rules/{rid}/wishlist/act", json={"keys": [key48], "action": "retry"})
w = store.load_wishlist()
w["rules"][rid][key48]["retries"] = 3
store.save_wishlist(w)
stall(909)
wishlist.refresh(OWNER)
age(5)
wishlist.refresh(OWNER)
check("after 3 tries, season pack is tried before giving up", item()["state"] == "pack" and FAKE.searches[-1][0] == "season")

A.scheduler.shutdown(wait=False)
print(f"\n{len(fails)} failed" if fails else "\nAll v3.3 tests passed")
sys.exit(1 if fails else 0)
