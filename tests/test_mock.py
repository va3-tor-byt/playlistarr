"""End-to-end API tests against an in-memory fake Plex server. Run: python tests/test_mock.py"""
import datetime as dt
import json
import os
import sys
import tempfile

DATA = tempfile.mkdtemp()
os.environ["DATA_DIR"] = DATA
os.environ["PLAYLISTARR_SYNC_INLINE"] = "1"
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

# A v1-format rule file, to check migration.
with open(os.path.join(DATA, "rules.json"), "w") as f:
    json.dump([{"id": "v1rule", "name": "Old Christmas", "playlist_title": "Christmas Episodes",
                "libraries": [], "keywords": ["christmas"], "match_summary": True, "only_shows": [],
                "unwatched_only": False, "sort": "show_airdate", "extra": [], "exclude": [],
                "schedule_enabled": False, "cron": "0 4 * 11,12 *", "last_run": None}], f)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mockplex import ALL, EPS, MOVIES, OWNER, SECTIONS, USERS  # noqa: E402

from playlistarr import app as A, engine, store  # noqa: E402

engine._plex = OWNER
c = A.app.test_client()
fails = []


def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))
    if not cond:
        fails.append(name)


def titles(res):
    return [i["title"] for i in res["included"]]


# Migration
rules = c.get("/api/rules").json
old = next(r for r in rules if r["id"] == "v1rule")
check("v1 rule migrated as TV-only", old["include_movies"] is False and old["fields"] == ["title", "summary"])
check("status lists TV + movie libs", len(c.get("/api/status").json["libraries"]) == 2)

# Preset rule with movies, tags, exclude words
r = c.post("/api/rules", json={"preset": "christmas"}).json
rid = r["id"]
check("christmas preset has season", r["season"]["enabled"] and r["include_movies"])
c.put(f"/api/rules/{rid}", json={"exclude_words": ["doc holiday"], "keywords": r["keywords"] + ["holiday"]})
pv = c.post(f"/api/rules/{rid}/preview").json
t = titles(pv)
check("matches episode title", "Christmas Party" in t)
check("matches episode summary", "Abed's Uncontrollable Merry Musical" in t)
check("matches movie genre tag", "Elf" in t, t)
check("matches movie collection tag", "Die Hard" in t, t)
check("matches movie summary", "Home Alone" in t)
check("matches show genre (episodes inherit)", "Winter Wonderland" in t, t)
check("exclude words veto", "Doc Holiday rides" not in t, t)
check("non-matching excluded", "The Matrix" not in t and "Pilot" not in t)
check("episodes_first ordering", [i["type"] for i in pv["included"]].index("movie") >
      max(i for i, x in enumerate(pv["included"]) if x["type"] == "episode"))
check("saving a rule syncs it to Plex automatically", pv["diff"]["exists"] and not pv["diff"]["added"], pv["diff"])

# Month OR mode picks up December airing without keywords
c.put(f"/api/rules/{rid}", json={"month_mode": "or", "months": [12]})
t = titles(c.post(f"/api/rules/{rid}/preview").json)
check("month OR adds The Strike (Dec)", "The Strike" in t)
c.put(f"/api/rules/{rid}", json={"month_mode": "and"})
t = titles(c.post(f"/api/rules/{rid}/preview").json)
check("month AND drops non-December matches", "Elf" not in t and "Christmas Party" in t, t)
c.put(f"/api/rules/{rid}", json={"month_mode": "off"})

# Toggle exclude / add movie
c.post(f"/api/rules/{rid}/toggle", json={"ratingKey": str(MOVIES[1].ratingKey), "action": "exclude"})
c.post(f"/api/rules/{rid}/toggle", json={"ratingKey": str(MOVIES[2].ratingKey), "action": "add"})
pv = c.post(f"/api/rules/{rid}/preview").json
check("excluded movie moved to excluded", "Die Hard" in [i["title"] for i in pv["excluded"]])
check("hand-picked movie added", "The Matrix" in titles(pv))

# Interleave + limits
c.put(f"/api/rules/{rid}", json={"sort": "interleave", "interleave_every": 2})
types = [i["type"] for i in c.post(f"/api/rules/{rid}/preview").json["included"]]
check("interleave pattern ep,ep,movie", types[:3] == ["episode", "episode", "movie"], types)
c.put(f"/api/rules/{rid}", json={"limit_mode": "count", "limit_value": 3})
pv = c.post(f"/api/rules/{rid}/preview").json
check("count limit", len(pv["included"]) == 3 and pv["trimmed"] > 0)
c.put(f"/api/rules/{rid}", json={"limit_mode": "minutes", "limit_value": 150})
pv = c.post(f"/api/rules/{rid}/preview").json
check("minutes limit", sum(i["duration"] for i in pv["included"]) <= 150 * 60000, pv["total_minutes"])
c.put(f"/api/rules/{rid}", json={"limit_mode": "none", "sort": "episodes_first"})

# Users
us = c.get("/api/users").json
check("users list: home users + server-shared only", [u["name"] for u in us["users"]] == ["Kids", "Mom"], us)
c.put(f"/api/rules/{rid}", json={"users": ["11"], "description": "Festive!", "write_label": "Xmas"})
ev = c.post(f"/api/rules/{rid}/apply").json
check("apply ok", ev["ok"], ev)
check("apply targets owner + Kids", [x["user"] for x in ev["targets"]] == ["You", "Kids"], ev["targets"])
check("owner playlist created", engine.find_playlist(OWNER, r["playlist_title"]) is not None)
check("kid playlist created", engine.find_playlist(USERS[11], r["playlist_title"]) is not None)
pl = engine.find_playlist(OWNER, r["playlist_title"])
check("summary written", pl.summary == "Festive!")
check("labels written", all("Xmas" in i.labels for i in pl.items()), [i.labels for i in pl.items()])
ev2 = c.post(f"/api/rules/{rid}/apply").json
check("second apply unchanged", all(x["action"] == "unchanged" for x in ev2["targets"]), ev2["targets"])
check("unchanged run not 'changed'", ev2["changed"] is False)

# Removing an item removes its label
c.post(f"/api/rules/{rid}/toggle", json={"ratingKey": str(MOVIES[2].ratingKey), "action": "remove_extra"})
c.post(f"/api/rules/{rid}/apply")
check("label removed when item drops out", "Xmas" not in MOVIES[2].labels)
c.put(f"/api/rules/{rid}", json={"write_label": ""})
c.post(f"/api/rules/{rid}/apply")
check("label cleanup when turned off", not any("Xmas" in i.labels for i in ALL))

# Diff on existing
EPS[1].title = "Christmas Booze Cruise"
pv = c.post(f"/api/rules/{rid}/preview").json
check("diff shows added", pv["diff"]["exists"] and any("Booze" in a for a in pv["diff"]["added"]), pv["diff"])
EPS[1].title = "Booze Cruise"

# Season teardown (scheduled trigger off-season)
c.put(f"/api/rules/{rid}", json={"season": {"enabled": True, "start": "01-01", "end": "01-02", "off_action": "delete"}})
rule = store.get_rule(rid)
check("in_season false", engine.in_season(rule, dt.date(2026, 11, 16)) is False)
check("wraparound season", engine.in_season({"season": {"enabled": True, "start": "11-15", "end": "01-07"}}, dt.date(2027, 1, 3)))
if not engine.in_season(rule):
    ev = engine.run_rule(rid, trigger="schedule")
    check("off-season scheduled run deletes", engine.find_playlist(OWNER, r["playlist_title"]) is None, ev["targets"])
c.put(f"/api/rules/{rid}", json={"season": {"enabled": False, "start": "11-15", "end": "01-07", "off_action": "delete"}})
check("re-apply after season", c.post(f"/api/rules/{rid}/apply").json["ok"])

# Collection output
cr = c.post("/api/rules", json={"preset": "christmas", "rule": {"output": "collection", "playlist_title": "Xmas Movies"}}).json
pv = c.post(f"/api/rules/{cr['id']}/preview").json
check("collection preview warns about episodes", pv["warnings"] and all(i["type"] == "movie" for i in pv["included"]))
ev = c.post(f"/api/rules/{cr['id']}/apply").json
check("collection created in movie section", ev["ok"] and SECTIONS[1].collection("Xmas Movies"), ev)

# Poster upload
import io  # noqa: E402
res = c.post(f"/api/rules/{rid}/poster", data={"file": (io.BytesIO(b"\x89PNG fake"), "p.png")},
             content_type="multipart/form-data")
check("poster upload", res.status_code == 200 and res.json["poster"] == f"{rid}.png")
check("poster served", c.get(f"/api/rules/{rid}/poster").status_code == 200)

# Playlists API per user
pls = c.get("/api/playlists?user=11").json
check("kid playlists listed", len(pls) == 1, pls)
key = pls[0]["ratingKey"]
items = c.get(f"/api/playlists/{key}?user=11").json["items"]
moved = c.post(f"/api/playlists/{key}/move?user=11", json={"ratingKey": items[-1]["ratingKey"], "afterRatingKey": None}).json
check("move in user playlist", moved["items"][0]["ratingKey"] == items[-1]["ratingKey"])

# History, settings, export/import
h = c.get("/api/history").json
check("history recorded", len(h) >= 5 and h[0]["rule"])
c.put("/api/settings", json={"notify_on": "always", "discord_url": "", "bogus": 1})
s = c.get("/api/settings").json["settings"]
check("settings saved, unknown keys ignored", s["notify_on"] == "always" and "bogus" not in s)
check("test alert without urls -> 400", c.post("/api/settings/test", json={}).status_code == 400)
exp = json.loads(c.get("/api/rules/export").data)
n = len(c.get("/api/rules").json)
c.post("/api/rules/import", json=exp)
check("import adds rules", len(c.get("/api/rules").json) == n * 2)
check("bad cron rejected", c.put(f"/api/rules/{rid}", json={"schedule_enabled": True, "cron": "nope"}).status_code == 400)
check("bad season date rejected", c.put(f"/api/rules/{rid}", json={"season": {"enabled": True, "start": "13-40", "end": "01-01"}}).status_code == 400)
check("index + icons served", c.get("/").status_code == 200 and c.get("/favicon.ico").status_code == 200
      and c.get("/site.webmanifest").status_code == 200 and c.get("/icons/icon-192.png").status_code == 200)

# Notify formatting
from playlistarr import notify  # noqa: E402
ev = {"ok": True, "changed": False, "trigger": "schedule"}
check("notify: no alert when unchanged", notify.should_notify({"notify_on": "changes"}, ev) is False)
check("notify: error always alerts", notify.should_notify({"notify_on": "changes"}, {**ev, "ok": False}) is True)
check("notify: manual off by default", notify.should_notify({"notify_on": "always"}, {**ev, "trigger": "manual"}) is False)

A.scheduler.shutdown(wait=False)
print(f"\n{len(fails)} failed" if fails else "\nAll tests passed")
sys.exit(1 if fails else 0)
