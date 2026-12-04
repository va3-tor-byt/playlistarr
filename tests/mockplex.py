"""In-memory fake Plex server used by the tests (and handy for UI work)."""
import datetime as dt

from plexapi.exceptions import NotFound


class Tag:
    def __init__(self, title): self.title = title; self.key = title


class Item:
    _n = 0

    def __init__(self, kind, title, **kw):
        Item._n += 1
        self.ratingKey = kw.pop("rk", Item._n)
        self.type = kind
        self.title = title
        self.summary = kw.pop("summary", "")
        self.originallyAvailableAt = kw.pop("aired", None)
        self.isWatched = kw.pop("watched", False)
        self.duration = kw.pop("duration", 22 * 60000)
        self.thumb = f"/library/metadata/{self.ratingKey}/thumb"
        self.grandparentThumb = None
        self.labels = []
        self.librarySectionID = kw.pop("section", 1)
        for k, v in kw.items():
            setattr(self, k, v)

    def addLabel(self, label, locked=True):
        if label not in self.labels:
            self.labels.append(label)

    def removeLabel(self, label, locked=True):
        if label in self.labels:
            self.labels.remove(label)


def Ep(show, s, e, title, **kw):
    return Item("episode", title, grandparentTitle=show, parentIndex=s, index=e, year=None, **kw)


def Mv(title, year, **kw):
    kw.setdefault("duration", 100 * 60000)
    return Item("movie", title, year=year, section=2, **kw)


EPS = [Ep("The Office", 2, 10, "Christmas Party", aired=dt.datetime(2005, 12, 6)),
       Ep("The Office", 2, 11, "Booze Cruise", aired=dt.datetime(2006, 1, 5)),
       Ep("Community", 2, 11, "Abed's Uncontrollable Merry Musical", summary="A stop-motion Christmas special",
          aired=dt.datetime(2010, 12, 9)),
       Ep("Community", 1, 1, "Pilot", aired=dt.datetime(2009, 9, 17)),
       Ep("Seinfeld", 9, 10, "The Strike", aired=dt.datetime(1997, 12, 18)),
       Ep("Doc Holiday Show", 1, 3, "Doc Holiday rides"),
       Ep("Holiday Specials", 1, 1, "Winter Wonderland", aired=dt.datetime(2001, 11, 30))]
MOVIES = [Mv("Elf", 2003, aired=dt.datetime(2003, 10, 10), genres=["Comedy", "Holiday"]),
          Mv("Die Hard", 1988, aired=dt.datetime(1988, 7, 15), collections=["Christmas"]),
          Mv("The Matrix", 1999, aired=dt.datetime(1999, 3, 31)),
          Mv("Home Alone", 1990, summary="A boy defends his home at Christmas.", aired=dt.datetime(1990, 11, 16))]
SHOW_GENRES = {"Holiday Specials": ["Holiday"]}
ALL = EPS + MOVIES


class Collection:
    TYPE = "collection"

    def __init__(self, section, title, items):
        self.section, self.title, self._i, self.summary = section, title, list(items), ""

    def items(self): return list(self._i)
    def addItems(self, its): self._i += list(its)
    def removeItems(self, its): self._i = [i for i in self._i if i not in its]
    def delete(self): self.section.cols.remove(self)
    def editSummary(self, s): self.summary = s
    def uploadPoster(self, filepath=None, url=None): self.poster = filepath


SHOW_YEARS = {"The Office": 2005, "Bob's Burgers": 2011}
GUIDS = {"tvdb://73244": "The Office"}
MOVIE_GUIDS = {}


class Show:
    def __init__(self, k, t): self.ratingKey, self.title, self.year, self.thumb = k, t, SHOW_YEARS.get(t, 2000), None
    def episodes(self): return [e for e in EPS if e.grandparentTitle == self.title]


class Section:
    def __init__(self, key, kind, title, items):
        self.key, self.type, self.title, self._items, self.cols = key, kind, title, items, []

    def search(self, libtype=None, title=None, maxresults=None, filters=None):
        if libtype == "show":
            names = sorted({e.grandparentTitle for e in self._items})
            return [Show(1000 + i, n) for i, n in enumerate(names) if (title or "").lower() in n.lower()]
        out = [i for i in self._items if i.type == libtype]
        if title:
            out = [i for i in out if title.lower() in i.title.lower()]
        for f, choice in (filters or {}).items():
            tag = choice.title
            if f == "show.genre":
                out = [i for i in out if tag in SHOW_GENRES.get(i.grandparentTitle, [])]
            elif f in ("genre", "collection", "label"):
                attr = {"genre": "genres", "collection": "collections", "label": "labels"}[f]
                out = [i for i in out if tag in getattr(i, attr, [])]
            else:
                out = []
        return out

    def getGuid(self, guid):
        if self.type == "movie":
            t = MOVIE_GUIDS.get(guid)
            hit = next((m for m in self._items if m.title == t), None)
            if hit is None:
                raise NotFound(guid)
            return hit
        title = GUIDS.get(guid)
        if not title or self.type != "show":
            raise NotFound(guid)
        return Show(5000 + len(title), title)

    def listFilterChoices(self, field, libtype=None):
        if libtype == "show":
            vals = {g for gs in SHOW_GENRES.values() for g in gs} if field == "genre" else set()
        else:
            attr = {"genre": "genres", "collection": "collections", "label": "labels"}[field]
            vals = {v for i in self._items for v in getattr(i, attr, [])}
        return [Tag(v) for v in sorted(vals)]

    def collection(self, title):
        for c in self.cols:
            if c.title == title:
                return c
        raise NotFound(title)

    def createCollection(self, title, items):
        c = Collection(self, title, items)
        self.cols.append(c)
        return c


class Playlist:
    TYPE = "playlist"
    _n = 900

    def __init__(self, server, title, items, smart=False):
        Playlist._n += 1
        self.server, self.title, self._i, self.smart = server, title, list(items), smart
        self.ratingKey, self.summary, self.poster = Playlist._n, "", None
        self.leafCount = len(self._i)
        self.duration = 0

    def items(self): return list(self._i)
    def addItems(self, its): self._i += list(its)
    def removeItems(self, its): self._i = [i for i in self._i if i not in its]
    def editSummary(self, s): self.summary = s
    def uploadPoster(self, filepath=None, url=None): self.poster = filepath
    def editTitle(self, t): self.title = t
    def delete(self): self.server.pls.remove(self)

    def moveItem(self, item, after=None):
        self._i.remove(item)
        self._i.insert(0 if after is None else self._i.index(after) + 1, item)


class User:
    def __init__(self, uid, title, home=True):
        self.id, self.title, self.username, self.home, self.thumb = uid, title, title.lower(), home, None
        self.servers = []


class Account:
    def users(self): return [User(11, "Kids"), User(12, "Mom"), User(13, "Stranger", home=False)]


SECTIONS = [Section(1, "show", "TV Shows", EPS), Section(2, "movie", "Movies", MOVIES)]


class Plex:
    friendlyName, version, machineIdentifier = "MockPlex", "1", "abc"

    def __init__(self, name="owner"):
        self.name, self.pls = name, []
        self.library = type("L", (), {"sections": lambda _s: SECTIONS})()

    def playlists(self, playlistType=None): return list(self.pls)

    def createPlaylist(self, title, items):
        p = Playlist(self, title, items)
        self.pls.append(p)
        return p

    def fetchItem(self, k):
        for i in ALL:
            if i.ratingKey == k:
                return i
        for p in self.pls:
            if p.ratingKey == k:
                return p
        for s in SECTIONS[0].search(libtype="show", title=""):
            if s.ratingKey == k:
                return s
        raise NotFound(k)

    def myPlexAccount(self): return Account()
    def switchUser(self, user): return USERS.setdefault(user.id, Plex(user.title))
    def transcodeImage(self, *a, **k): return "http://x"


USERS = {}
OWNER = Plex()
