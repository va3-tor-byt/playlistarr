"""Fake TVmaze + Sonarr shared by the tests (and handy for UI work)."""
import mockplex
from mockplex import EPS, Ep
from playlistarr import sonarr, tvmaze, wishlist


# ── Fake TVmaze ───────────────────────────────────────────────────
TVM = {
    107: [  # Bob's Burgers (not in Plex)
        {"tvmaze_id": 1, "title": "God Rest Ye Merry Gentle-Mannequins", "summary": "Bob's Christmas plans go wrong.",
         "season": 3, "episode": 9, "airdate": "2012-12-16", "special": False},
        {"tvmaze_id": 2, "title": "Christmas in the Car", "summary": "", "season": 4, "episode": 8,
         "airdate": "2013-12-15", "special": False},
        {"tvmaze_id": 3, "title": "A River Runs Through Bob", "summary": "Camping.", "season": 4, "episode": 1,
         "airdate": "2013-10-06", "special": False},
        {"tvmaze_id": 4, "title": "Father of the Christmas Bob", "summary": "", "season": 5, "episode": 10,
         "airdate": "2014-12-07", "special": False},
        {"tvmaze_id": 5, "title": "The Belchers' Christmas Special", "summary": "", "season": 0, "episode": 0,
         "airdate": "2015-12-20", "special": True},
        {"tvmaze_id": 6, "title": "Xmas Mystery", "summary": "", "season": 9, "episode": 9,
         "airdate": None, "special": False},
    ],
    526: [  # The Office (in Plex)
        {"tvmaze_id": 50, "title": "Christmas Party", "summary": "", "season": 2, "episode": 10,
         "airdate": "2005-12-06", "special": False},
    ],
}
for eps in TVM.values():
    for e in eps:
        e.setdefault("image", None)
tvmaze.episodes = lambda sid: [dict(e) for e in TVM[int(sid)]]
SHOWS = [{"id": 107, "title": "Bob's Burgers", "year": 2011, "network": "FOX", "poster": None, "tvdb_id": 194031,
          "status": "Running", "summary": ""},
         {"id": 526, "title": "The Office", "year": 2005, "network": "NBC", "poster": None, "tvdb_id": 73244,
          "status": "Ended", "summary": ""}]


def _search(q):
    import re
    n = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())  # noqa: E731
    hits = [s for s in SHOWS if n(q) in n(s["title"]) or n(s["title"]) in n(q)]
    return [dict(h) for h in hits] or [dict(SHOWS[0])] if n(q).startswith("bob") else [dict(h) for h in hits]


tvmaze.search = _search


# ── Fake Sonarr ───────────────────────────────────────────────────
class FakeSonarr:
    def __init__(self):
        self.series, self.eps, self.cmds, self.queue_ = {}, {}, {}, {}
        self.deleted, self.added, self.searches, self.tags = [], [], [], {}
        self._id = 100

    def nid(self):
        self._id += 1
        return self._id

    def status(self): return {"version": "4.0.10"}
    def is_v3(self): return False
    def profiles(self): return [{"id": 4, "name": "HD-1080p"}]
    def root_folders(self): return [{"path": "/tv", "free": 5e11}]

    def ensure_tag(self, label):
        return self.tags.setdefault(label, len(self.tags) + 1)

    def series_by_tvdb(self, tvdb):
        return next((s for s in self.series.values() if s["tvdbId"] == int(tvdb)), None)

    def add_series(self, tvdb, profile, root, tag):
        sid = self.nid()
        self.series[sid] = {"id": sid, "tvdbId": int(tvdb), "monitored": True, "tags": [tag], "profile": profile, "root": root}
        self.added.append(int(tvdb))
        # Sonarr (TVDB) numbering: special in season 0; S05E10 on TVmaze is S05E09 here
        layout = [(3, 9, "God Rest Ye Merry Gentle-Mannequins", "2012-12-16"), (4, 1, "A River Runs Through Bob", "2013-10-06"),
                  (4, 2, "Fort Night", "2013-10-13"), (4, 8, "Christmas in the Car", "2013-12-15"),
                  (5, 9, "Father of the Christmas Bob", "2014-12-07"), (0, 3, "The Belchers' Christmas Special", "2015-12-20"),
                  (9, 1, "Something else", "2018-09-30")]
        for s, e, t, ad in layout:
            eid = self.nid()
            self.eps[eid] = {"id": eid, "series": sid, "season": s, "episode": e, "title": t, "airdate": ad,
                             "hasFile": False, "fileId": 0, "monitored": False}
        return self.series[sid]

    def set_series_monitored(self, s):
        s["monitored"] = True
        return s

    def episodes(self, sid):
        return [dict(e) for e in self.eps.values() if e["series"] == sid]

    def monitor(self, ids, on=True):
        for i in ids:
            self.eps[i]["monitored"] = on

    def delete_file(self, fid):
        for e in self.eps.values():
            if e["fileId"] == fid:
                e.update(hasFile=False, fileId=0)
                self.deleted.append(e["id"])

    def episode_search(self, ids):
        cid = self.nid()
        self.cmds[cid] = "started"
        self.searches.append(("episodes", list(ids)))
        return cid

    def season_search(self, sid, season):
        cid = self.nid()
        self.cmds[cid] = "started"
        self.searches.append(("season", sid, season))
        return cid

    def command_status(self, cid): return self.cmds.get(cid, "completed")
    def queue(self): return {k: dict(v) for k, v in self.queue_.items()}

    def remove_queue(self, qid, blocklist=True):
        self.removed = getattr(self, "removed", [])
        for eid, info in list(self.queue_.items()):
            if info.get("queue_id") == qid:
                del self.queue_[eid]
                self.removed.append((eid, blocklist))

    # helpers for the test
    def ep(self, s, e): return next(x for x in self.eps.values() if x["season"] == s and x["episode"] == e)

    def give_file(self, eid):
        self.eps[eid].update(hasFile=True, fileId=eid + 9000)


FAKE = FakeSonarr()
wishlist._client = lambda: FAKE
sonarr.configured = lambda: True


def add_to_plex(show, s, e, title, aired):
    ep = Ep(show, s, e, title, aired=aired)
    EPS.append(ep)
    mockplex.ALL.append(ep)
