"""Wishlist tests: fake TVmaze + fake Sonarr + fake Plex. Run: python tests/test_wishlist.py"""
import datetime as dt
import os
import sys
import tempfile

os.environ["DATA_DIR"] = tempfile.mkdtemp()
os.environ["PLAYLISTARR_SYNC_INLINE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

import mockplex  # noqa: E402
from mockplex import EPS, OWNER, SECTIONS, Ep  # noqa: E402

from playlistarr import app as A, engine, sonarr, store, tvmaze, wishlist  # noqa: E402

engine._plex = OWNER
c = A.app.test_client()
fails = []


def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))
    if not cond:
        fails.append(name)


from fakes import FAKE, TVM, add_to_plex  # noqa: E402,F401


# ── Rule ──────────────────────────────────────────────────────────
r = c.post("/api/rules", json={"preset": "christmas"}).json
rid = r["id"]
c.put(f"/api/rules/{rid}", json={"wishlist_shows": [
    {"id": 107, "title": "Bob's Burgers", "year": 2011, "tvdb_id": 194031},
    {"id": 526, "title": "The Office", "year": 2005, "tvdb_id": 73244}], "wish_ask": True, "wish_packs": True,
    "include_movies": False})

res = c.post(f"/api/rules/{rid}/wishlist/scan").json
items = {i["title"]: i for i in res["items"]}
check("scan finds Christmas episodes only", "A River Runs Through Bob" not in items and len(items) == 6, list(items))
check("owned episode is 'available'", items["Christmas Party"]["state"] == "available")
check("missing episodes wait for approval", items["Christmas in the Car"]["state"] == "pending")
check("summary match recorded", items["God Rest Ye Merry Gentle-Mannequins"]["reason"] == "summary")
check("nothing sent to Sonarr while asking first", not FAKE.added)
check("wishlist refs feed the playlist", wishlist.available_refs(rid)[0]["show"] == "The Office")

key = lambda t: items[t]["key"]  # noqa: E731

# Approve one → series added unmonitored with tag, only that episode monitored and searched
c.post(f"/api/rules/{rid}/wishlist/act", json={"keys": [key("God Rest Ye Merry Gentle-Mannequins")], "action": "approve"})
e39 = FAKE.ep(3, 9)
check("series added to Sonarr with tag", FAKE.added == [194031] and FAKE.tags.get("playlistarr"))
check("only the approved episode is monitored", [e["id"] for e in FAKE.eps.values() if e["monitored"]] == [e39["id"]])
check("episode search started", FAKE.searches[-1] == ("episodes", [e39["id"]]))
it = {i["title"]: i for i in wishlist.items_for(rid)}
check("state searching", it["God Rest Ye Merry Gentle-Mannequins"]["state"] == "searching")

# Downloading → downloaded → available in Plex → playlist rebuilt
FAKE.queue_[e39["id"]] = {"progress": 42, "status": "downloading"}
wishlist.refresh(OWNER)
it = {i["title"]: i for i in wishlist.items_for(rid)}
check("downloading with progress", it["God Rest Ye Merry Gentle-Mannequins"]["state"] == "downloading"
      and it["God Rest Ye Merry Gentle-Mannequins"]["progress"] == 42)
FAKE.queue_.clear()
FAKE.give_file(e39["id"])
wishlist.refresh(OWNER)
check("downloaded, waiting for Plex", {i["title"]: i for i in wishlist.items_for(rid)}["God Rest Ye Merry Gentle-Mannequins"]["state"] == "downloaded")
add_to_plex("Bob's Burgers", 3, 9, "God Rest Ye Merry Gentle-Mannequins", dt.datetime(2012, 12, 16))
gained = A.refresh_job()
check("refresh notices Plex has it", rid in gained)
pl = engine.find_playlist(OWNER, r["playlist_title"])
titles = [i.title for i in pl.items()] if pl else []
check("playlist rebuilt with the wishlist episode", "God Rest Ye Merry Gentle-Mannequins" in titles, titles)
hist = c.get("/api/history").json
check("history shows a 'wishlist' run", hist and hist[0]["trigger"] == "wishlist")

# Season-pack fallback: not found alone → season search → keep target, delete the extras
c.post(f"/api/rules/{rid}/wishlist/act", json={"keys": [key("Christmas in the Car")], "action": "approve"})
e48, e41, e42 = FAKE.ep(4, 8), FAKE.ep(4, 1), FAKE.ep(4, 2)
for cid in FAKE.cmds:
    FAKE.cmds[cid] = "completed"
wishlist.refresh(OWNER)
check("season search started after single search fails", FAKE.searches[-1][0] == "season" and FAKE.searches[-1][2] == 4)
check("extras monitored for the pack", e41["id"] in [x["id"] for x in FAKE.eps.values() if x["monitored"]])
check("item shows pack state", {i["title"]: i for i in wishlist.items_for(rid)}["Christmas in the Car"]["state"] == "pack")
for x in (e48, e41, e42):
    FAKE.give_file(x["id"])
for cid in FAKE.cmds:
    FAKE.cmds[cid] = "completed"
wishlist.refresh(OWNER)
check("pack: wanted episode kept", FAKE.eps[e48["id"]]["hasFile"])
check("pack: extra episodes deleted", sorted(FAKE.deleted) == sorted([e41["id"], e42["id"]]), FAKE.deleted)
check("pack: extras unmonitored", not FAKE.eps[e41["id"]]["monitored"] and not FAKE.eps[e42["id"]]["monitored"])
check("pack record cleared", not store.load_wishlist()["packs"])

# Different numbering: TVmaze S05E10 maps to Sonarr S05E09 by title + air date
c.post(f"/api/rules/{rid}/wishlist/act", json={"keys": [key("Father of the Christmas Bob")], "action": "approve"})
it = {i["title"]: i for i in wishlist.items_for(rid)}
check("numbering mismatch resolved by title/date", it["Father of the Christmas Bob"]["sonarr_ep_id"] == FAKE.ep(5, 9)["id"])

# Special (TVmaze season 0, no number) maps to Sonarr S00E03
c.post(f"/api/rules/{rid}/wishlist/act", json={"keys": [key("The Belchers' Christmas Special")], "action": "approve"})
it = {i["title"]: i for i in wishlist.items_for(rid)}
check("special matched in Sonarr season 0", it["The Belchers' Christmas Special"]["sonarr_ep_id"] == FAKE.ep(0, 3)["id"])

# Ambiguous → unmatched (no date, no title match)
c.post(f"/api/rules/{rid}/wishlist/act", json={"keys": [key("Xmas Mystery")], "action": "approve"})
it = {i["title"]: i for i in wishlist.items_for(rid)}
check("ambiguous episode flagged, not guessed", it["Xmas Mystery"]["state"] == "unmatched")

# Not found without packs
c.put(f"/api/rules/{rid}", json={"wish_packs": False})
for cid in FAKE.cmds:
    FAKE.cmds[cid] = "completed"
wishlist.refresh(OWNER)
it = {i["title"]: i for i in wishlist.items_for(rid)}
check("not found when search returns nothing", it["The Belchers' Christmas Special"]["state"] == "not_found")
check("skip works", c.post(f"/api/rules/{rid}/wishlist/act", json={"keys": [key("Xmas Mystery")], "action": "skip"}).json["counts"].get("skipped") == 1)
check("bad action rejected", c.post(f"/api/rules/{rid}/wishlist/act", json={"keys": [], "action": "nuke"}).status_code == 400)

# After the season: delete files we fetched
c.put(f"/api/rules/{rid}", json={"wish_after": "delete",
                                 "season": {"enabled": True, "start": "01-01", "end": "01-02", "off_action": "delete"}})
rule = store.get_rule(rid)
if not engine.in_season(rule):
    before = len(FAKE.deleted)
    ev = engine.run_rule(rid, trigger="schedule")
    it = {i["title"]: i for i in wishlist.items_for(rid)}
    check("after-season deletes downloaded files", len(FAKE.deleted) > before and it["Christmas in the Car"]["state"] == "removed",
          ev.get("wishlist"))
    check("owned-before episodes untouched", it["Christmas Party"]["state"] == "available")

# Auto mode (ask off): goes straight to Sonarr on scan
r2 = c.post("/api/rules", json={"preset": "christmas", "rule": {"name": "Auto", "playlist_title": "Auto",
        "wishlist_shows": [{"id": 107, "title": "Bob's Burgers", "year": 2011, "tvdb_id": 194031}],
        "wish_ask": False, "wish_auto": True}}).json
n = len(FAKE.searches)
res = c.post(f"/api/rules/{r2['id']}/wishlist/scan").json
check("auto mode sends to Sonarr on scan", res["summary"]["requested"] >= 1 and len(FAKE.searches) > n, res["summary"])
r3 = c.post("/api/rules", json={"preset": "christmas", "rule": {"name": "Manual", "playlist_title": "Manual",
        "wishlist_shows": [{"id": 107, "title": "Bob's Burgers", "year": 2011, "tvdb_id": 194031}],
        "wish_ask": False, "wish_auto": False}}).json
res = c.post(f"/api/rules/{r3['id']}/wishlist/scan").json
check("manual mode only lists episodes", res["counts"].get("wanted", 0) >= 1 and not res["summary"]["requested"])

# Aggregate + settings + misc API
agg = c.get("/api/wishlist").json
check("wishlist overview lists all rules", len(agg["rules"]) == 3)
c.put("/api/settings", json={"sonarr_url": "http://sonarr:8989", "sonarr_api_key": "secret123"})
s = c.get("/api/settings").json["settings"]
check("API key never sent back", s["sonarr_api_key"] == "" and s["sonarr_has_key"])
c.put("/api/settings", json={"sonarr_url": "http://sonarr:8989", "sonarr_api_key": ""})
check("blank key keeps saved key", store.load_settings()["sonarr_api_key"] == "secret123")
check("tvmaze search route", c.get("/api/tvmaze/search?q=bob").json[0]["tvdb_id"] == 194031)
idx = c.get("/").data.decode()
check("assets are version-stamped", "/static/js/core.js?v=" in idx and "__V__" not in idx)
check("service worker served", c.get("/sw.js").status_code == 200)
check("deleting a rule clears its wishlist", c.delete(f"/api/rules/{r3['id']}").status_code == 200
      and r3["id"] not in store.load_wishlist()["rules"])

A.scheduler.shutdown(wait=False)
print(f"\n{len(fails)} failed" if fails else "\nAll wishlist tests passed")
sys.exit(1 if fails else 0)
