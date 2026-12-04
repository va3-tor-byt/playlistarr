"""Movies: named films + franchise via TMDB, Radarr grabbing, story vs release order. Run: python tests/test_movies.py"""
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
from mockplex import MOVIES, OWNER, Mv  # noqa: E402
import fakes  # noqa: E402
from fakes import FAKE, TVM  # noqa: E402
from playlistarr import app as A, engine, movies, nlp, store, wishlist  # noqa: E402

engine._plex = OWNER
c = A.app.test_client()
fails = []


def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))
    if not cond:
        fails.append(name)


def add_movie_to_plex(title, year, tmdb):
    m = Mv(title, year, aired=dt.datetime(year, 12, 1))
    MOVIES.append(m)
    mockplex.ALL.append(m)
    mockplex.MOVIE_GUIDS[f"tmdb://{tmdb}"] = title
    return m


# ── Fake TMDB ─────────────────────────────────────────────────────
FILMS = [
    {"tmdb_id": 120, "title": "The Lord of the Rings: The Fellowship of the Ring", "year": 2001, "release_date": "2001-12-18", "poster": None},
    {"tmdb_id": 121, "title": "The Lord of the Rings: The Two Towers", "year": 2002, "release_date": "2002-12-18", "poster": None},
    {"tmdb_id": 122, "title": "The Lord of the Rings: The Return of the King", "year": 2003, "release_date": "2003-12-17", "poster": None},
    {"tmdb_id": 49051, "title": "The Hobbit: An Unexpected Journey", "year": 2012, "release_date": "2012-12-12", "poster": None},
]
movies.tmdb_key = lambda: "tmdb-test"
movies.tmdb_search = lambda title, year=None: [dict(f) for f in FILMS if movies._norm(title) in movies._norm(f["title"])
                                                 or movies._norm(f["title"]) in movies._norm(title)]
movies.tmdb_collection = lambda name: [dict(FILMS[3])] if "hobbit" in name.lower() else []
add_movie_to_plex("The Lord of the Rings: The Fellowship of the Ring", 2001, 120)

# Rings of Power on TVmaze (not in Plex)
TVM[999] = [{"tvmaze_id": 9001, "title": "A Shadow of the Past", "summary": "Galadriel hunts Sauron in Middle-earth.", "season": 1,
             "episode": 1, "airdate": "2022-09-01", "special": False, "image": None}]
fakes.SHOWS.append({"id": 999, "title": "The Lord of the Rings: The Rings of Power", "year": 2022, "network": "Prime Video",
                    "poster": None, "tvdb_id": 367506, "status": "Running", "summary": ""})


# ── Fake Radarr ───────────────────────────────────────────────────
class FakeRadarr:
    def __init__(self):
        self.movies, self.cmds, self.queue_, self.deleted, self.added, self.searches = {}, {}, {}, [], [], []
        self._id = 500

    def nid(self):
        self._id += 1
        return self._id

    def profiles(self): return [{"id": 7, "name": "HD-1080p"}]
    def root_folders(self): return [{"path": "/movies", "free": 1e12}]
    def ensure_tag(self, label): return 3
    def status(self): return {"version": "5.9"}
    def lookup(self, term): return [dict(f) for f in FILMS]

    def movie_by_tmdb(self, tmdb):
        return next((dict(m) for m in self.movies.values() if m["tmdbId"] == int(tmdb)), None)

    def add(self, tmdb, profile, root, tag):
        mid = self.nid()
        self.movies[mid] = {"id": mid, "tmdbId": int(tmdb), "monitored": True, "hasFile": False, "movieFile": None}
        self.added.append(int(tmdb))
        return dict(self.movies[mid])

    def set_monitored(self, m, on=True):
        self.movies[m["id"]]["monitored"] = on
        return dict(self.movies[m["id"]])

    def movie(self, mid): return dict(self.movies[mid])

    def search(self, ids):
        cid = self.nid()
        self.cmds[cid] = "started"
        self.searches.append(list(ids))
        return cid

    def command_status(self, cid): return self.cmds.get(cid, "completed")
    def queue(self): return dict(self.queue_)

    def delete_file(self, fid):
        for m in self.movies.values():
            if (m.get("movieFile") or {}).get("id") == fid:
                m.update(hasFile=False, movieFile=None)
                self.deleted.append(m["id"])

    def give_file(self, mid):
        self.movies[mid].update(hasFile=True, movieFile={"id": mid + 7000})


RAD = FakeRadarr()
movies.radarr_configured = lambda: True
movies.client = lambda: RAD
wishlist._radarr = lambda: RAD


# ── Fake Claude: "all things lotr" ────────────────────────────────
def lotr(prompt, titles=None, base=None):
    return {"intent": "playlist", "title": "Middle-earth", "shows": ["The Lord of the Rings: The Rings of Power"],
            "scope": "shows", "keywords": [],
            "movies": [{"title": "The Lord of the Rings: The Fellowship of the Ring", "year": 2001},
                       {"title": "The Lord of the Rings: The Two Towers", "year": 2002},
                       {"title": "The Lord of the Rings: The Return of the King", "year": 2003},
                       {"title": "Gandalf Goes to Vegas", "year": 2031}],
            "franchise": "The Hobbit Collection", "include_movies": False, "order": "story",
            "story_order": [{"type": "show", "title": "The Lord of the Rings: The Rings of Power"},
                            {"type": "movie", "title": "The Hobbit: An Unexpected Journey", "year": 2012},
                            {"type": "movie", "title": "The Lord of the Rings: The Fellowship of the Ring", "year": 2001},
                            {"type": "movie", "title": "The Lord of the Rings: The Two Towers", "year": 2002},
                            {"type": "movie", "title": "The Lord of the Rings: The Return of the King", "year": 2003}],
            "answer": "The Rings of Power series plus the Lord of the Rings and Hobbit films, in story order."}


nlp.ask_claude = lotr
store.save_settings({"anthropic_api_key": "sk-test"})
r = c.post("/api/ask", json={"prompt": "all things lotr"}).json
d = r["draft"]
check("movies resolved (3 named + franchise)", sorted(m["tmdb_id"] for m in d["wish_movies"]) == [120, 121, 122, 49051], d["wish_movies"])
check("made-up movie dropped and reported", any(x.get("kind") == "movie" and "Gandalf" in x["query"] for x in r["resolved"]))
check("story order chosen", d["sort"] == "story" and len(d["story_order"]) == 5)
st = {i["title"]: i for i in r["items"]}
check("owned movie in library (TMDB guid)", st["The Lord of the Rings: The Fellowship of the Ring"]["status"] == "in_library")
check("missing movies to grab", st["The Lord of the Rings: The Two Towers"]["status"] == "missing"
      and st["The Lord of the Rings: The Two Towers"]["type"] == "movie")
check("episode in same list", st["A Shadow of the Past"]["status"] == "missing")
check("no internal fields leak to the client", all("_raw" not in i for i in r["items"]))

res = c.post("/api/drafts/create", json={"draft": d, "unchecked": []}).json
rid = res["rule"]["id"]
check("Radarr adds only missing movies", sorted(RAD.added) == [121, 122, 49051], RAD.added)
check("Radarr search started", RAD.searches and sorted(RAD.searches[0]) == sorted(m["id"] for m in RAD.movies.values()))
check("episode sent to Sonarr too", 367506 in FAKE.added or any(s["tvdbId"] == 367506 for s in FAKE.series.values()))

# Progress → downloaded → in Plex
tt = RAD.movie_by_tmdb(121)
RAD.queue_[tt["id"]] = {"progress": 30}
wishlist.refresh(OWNER)
w = {i["title"]: i for i in wishlist.items_for(rid)}
check("movie downloading with progress", w["The Lord of the Rings: The Two Towers"]["state"] == "downloading"
      and w["The Lord of the Rings: The Two Towers"]["progress"] == 30)
RAD.queue_.clear()
RAD.give_file(tt["id"])
hob = RAD.movie_by_tmdb(49051)
RAD.give_file(hob["id"])
add_movie_to_plex("The Lord of the Rings: The Two Towers", 2002, 121)
add_movie_to_plex("The Hobbit: An Unexpected Journey", 2012, 49051)
gained = A.refresh_job()
check("refresh picks up arrived movies", rid in gained)
pl = engine.find_playlist(OWNER, d["playlist_title"])
order = [i.title for i in pl.items()] if pl else []
check("story order: Hobbit before Fellowship before Two Towers",
      order.index("The Hobbit: An Unexpected Journey") < order.index("The Lord of the Rings: The Fellowship of the Ring")
      < order.index("The Lord of the Rings: The Two Towers"), order)

# Release order
c.put(f"/api/rules/{rid}", json={"sort": "airdate"})
c.post(f"/api/rules/{rid}/apply")
order = [i.title for i in engine.find_playlist(OWNER, d["playlist_title"]).items()]
check("release order: Fellowship first", order[0] == "The Lord of the Rings: The Fellowship of the Ring", order)

# Not found
rk = RAD.movie_by_tmdb(122)
for cid in RAD.cmds:
    RAD.cmds[cid] = "completed"
wishlist.refresh(OWNER)
w = {i["title"]: i for i in wishlist.items_for(rid)}
check("movie not found after search", w["The Lord of the Rings: The Return of the King"]["state"] == "not_found")
items = c.get(f"/api/rules/{rid}/items").json["items"]
check("rule items include movie statuses", {i["title"]: i["status"] for i in items}["The Lord of the Rings: The Return of the King"] == "not_found")

# After the season: delete grabbed movies, keep owned ones
c.put(f"/api/rules/{rid}", json={"wish_after": "delete", "season": {"enabled": True, "start": "01-01", "end": "01-02", "off_action": "delete"}})
if not engine.in_season(store.get_rule(rid)):
    engine.run_rule(rid, trigger="schedule")
    check("grabbed movies deleted after season", tt["id"] in RAD.deleted and hob["id"] in RAD.deleted, RAD.deleted)
    w = {i["title"]: i for i in wishlist.items_for(rid)}
    check("owned movie untouched", w["The Lord of the Rings: The Fellowship of the Ring"]["state"] == "available")

# Without TMDB/Radarr: names kept only if they're in Plex
movies.tmdb_key = lambda: ""
movies.radarr_configured = lambda: False
r2 = c.post("/api/ask", json={"prompt": "all things lotr"}).json
t2 = {i["title"]: i["status"] for i in r2["items"] if i["type"] == "movie"}
check("unverified owned movie still matched by title", t2.get("The Lord of the Rings: The Fellowship of the Ring") == "in_library", t2)
check("unverified missing movies left out", "Gandalf Goes to Vegas" not in t2)
movies.tmdb_key = lambda: "tmdb-test"
movies.radarr_configured = lambda: True

# Settings + search route
c.put("/api/settings", json={"radarr_url": "http://radarr:7878", "radarr_api_key": "rk", "tmdb_api_key": "tk"})
s = c.get("/api/settings").json["settings"]
check("Radarr/TMDB keys masked", s["radarr_api_key"] == "" and s["radarr_has_key"] and s["tmdb_api_key"] == "" and s["tmdb_has_key"])
check("movie search route", c.get("/api/movies/search?q=two towers").json[0]["tmdb_id"] == 121)
check("status reports radarr + tmdb", c.get("/api/status").json["radarr"] and c.get("/api/status").json["tmdb"])

A.scheduler.shutdown(wait=False)
print(f"\n{len(fails)} failed" if fails else "\nAll movie tests passed")
sys.exit(1 if fails else 0)
