"""Matching, ordering and syncing playlists/collections to Plex."""
import logging
import os
import random
import re
import threading
from datetime import date, datetime, timezone

from plexapi.exceptions import NotFound

from . import libcache, notify, parts, store, wishlist

log = logging.getLogger("playlistarr.engine")

PLEX_URL = os.environ.get("PLEX_URL", "http://localhost:32400").rstrip("/")
PLEX_TOKEN = os.environ.get("PLEX_TOKEN", "")

_plex = None
_user_servers = {}
_conn_lock = threading.Lock()
run_lock = threading.Lock()
FAR = datetime.max
TAG_FIELDS = ("genre", "collection", "label")


# ── Connections ────────────────────────────────────────────────────
def plex():
    global _plex
    with _conn_lock:
        if _plex is None:
            from plexapi.server import PlexServer
            _plex = PlexServer(PLEX_URL, PLEX_TOKEN, timeout=30)
        return _plex


def reset_connection():
    global _plex
    with _conn_lock:
        _plex = None
        _user_servers.clear()
    libcache.clear()


def plex_users():
    """Plex Home members and friends who have access to this server."""
    p = plex()
    account = p.myPlexAccount()
    out = []
    for u in account.users():
        has_server = any(getattr(s, "machineIdentifier", None) == p.machineIdentifier
                         for s in (u.servers or []))
        if u.home or has_server:
            out.append({"id": str(u.id), "name": u.title or u.username,
                        "home": bool(u.home), "thumb": u.thumb})
    return out


def user_server(user_id):
    """PlexServer logged in as a Plex user (by id). None = server owner."""
    if not user_id:
        return plex()
    with _conn_lock:
        cached = _user_servers.get(user_id)
    if cached:
        return cached
    p = plex()
    account = p.myPlexAccount()
    user = next((u for u in account.users() if str(u.id) == str(user_id)), None)
    if user is None:
        raise NotFound(f"Plex user {user_id} not found")
    srv = p.switchUser(user)
    with _conn_lock:
        _user_servers[user_id] = srv
    return srv


def user_names():
    try:
        return {u["id"]: u["name"] for u in plex_users()}
    except Exception:  # noqa: BLE001
        return {}


def targets_for(rule):
    """[(user_id or None, display name)]"""
    names = user_names() if rule.get("users") else {}
    out = [(None, "You")] if rule.get("include_owner", True) else []
    out += [(uid, names.get(uid, f"user {uid}")) for uid in rule.get("users", [])]
    return out


def media_sections(server):
    return [s for s in server.library.sections() if s.type in ("show", "movie")]


# ── Item helpers ───────────────────────────────────────────────────
def is_movie(obj):
    return getattr(obj, "type", None) == "movie"


def item_key(obj):
    if is_movie(obj):
        return ("movie", (obj.title or "").lower(), int(obj.year or 0))
    return ("episode", (obj.grandparentTitle or "").lower(),
            int(obj.parentIndex or 0), int(obj.index or 0))


def item_ref(obj):
    if is_movie(obj):
        return {"type": "movie", "title": obj.title, "year": obj.year or 0}
    return {"type": "episode", "show": obj.grandparentTitle, "season": obj.parentIndex or 0,
            "episode": obj.index or 0, "title": obj.title}


def ref_key(ref):
    if ref.get("type") == "movie":
        return ("movie", str(ref["title"]).lower(), int(ref.get("year") or 0))
    return ("episode", str(ref["show"]).lower(), int(ref.get("season") or 0),
            int(ref.get("episode") or 0))


def ref_label(ref):
    if ref.get("type") == "movie":
        return f"{ref['title']} ({ref.get('year') or '?'})"
    return f"{ref['show']} S{int(ref['season']):02}E{int(ref['episode']):02}"


def display_title(obj):
    if is_movie(obj):
        return f"{obj.title} ({obj.year})" if obj.year else obj.title
    return f"{obj.grandparentTitle} S{int(obj.parentIndex or 0):02}E{int(obj.index or 0):02} – {obj.title}"


def item_json(obj, reason=None, detail=None):
    aired = getattr(obj, "originallyAvailableAt", None)
    movie = is_movie(obj)
    return {
        "type": "movie" if movie else getattr(obj, "type", "episode"),
        "ratingKey": str(obj.ratingKey),
        "title": obj.title,
        "show": None if movie else getattr(obj, "grandparentTitle", None),
        "season": None if movie else (getattr(obj, "parentIndex", None) or 0),
        "episode": None if movie else (getattr(obj, "index", None) or 0),
        "year": getattr(obj, "year", None),
        "aired": aired.strftime("%Y-%m-%d") if aired else None,
        "watched": bool(getattr(obj, "isWatched", False)),
        "duration": getattr(obj, "duration", None) or 0,
        "thumb": getattr(obj, "thumb", None) or getattr(obj, "grandparentThumb", None),
        "summary": (getattr(obj, "summary", "") or "")[:300],
        "reason": reason,
        "detail": detail,
    }


def word_pattern(words):
    words = [w.strip() for w in words if w and w.strip()]
    if not words:
        return None
    return re.compile(r"(?<!\w)(" + "|".join(map(re.escape, words)) + r")(?!\w)", re.I)


# ── Matching ───────────────────────────────────────────────────────
class Matches:
    def __init__(self):
        self.included, self.excluded, self.missing, self.warnings = [], [], [], []
        self.trimmed = 0


def _tag_hits(section, libtype, rule, kw, ex):
    """ratingKey -> (field, tag) for items whose genre/collection/label tag matches."""
    hits = {}
    own_label = (rule.get("write_label") or "").strip().lower()
    for field in rule.get("fields", []):
        if field not in TAG_FIELDS:
            continue
        # Episodes inherit the show's tags; movies use their own.
        filter_field = f"show.{field}" if libtype == "episode" else field
        choice_libtype = "show" if libtype == "episode" else "movie"
        try:
            choices = section.listFilterChoices(field, libtype=choice_libtype)
        except Exception as e:  # noqa: BLE001
            log.info("no %s choices in %s: %s", field, section.title, e)
            continue
        for c in choices:
            title = c.title or ""
            if field == "label" and own_label and title.lower() == own_label:
                continue
            if not kw.search(title) or (ex and ex.search(title)):
                continue
            try:
                for item in section.search(libtype=libtype, filters={filter_field: c}):
                    hits.setdefault(str(item.ratingKey), (field, title))
            except Exception as e:  # noqa: BLE001
                log.info("tag search %s=%s failed: %s", filter_field, title, e)
    return hits


def compute_matches(rule, server, fresh=False):
    m = Matches()
    kw = word_pattern(rule.get("keywords", []))
    ex = word_pattern(rule.get("exclude_words", []))
    fields = set(rule.get("fields", []))
    months = {int(x) for x in rule.get("months", [])}
    month_mode = rule.get("month_mode", "off") if months else "off"
    extra = {ref_key(r) for r in rule.get("extra", [])}
    wish = {ref_key(r) for r in wishlist.available_refs(rule["id"])} if rule.get("id") else set()
    exclude = {ref_key(r) for r in rule.get("exclude", [])}
    only = {s.lower() for s in rule.get("only_shows", []) if s.strip()}
    libs = set(rule.get("libraries") or [])
    want = {"episode": rule.get("include_episodes", True), "movie": rule.get("include_movies", False)}

    found, excluded, seen_extra = {}, {}, set()
    all_eps = []
    for section in media_sections(server):
        if libs and section.title not in libs:
            continue
        libtype = "episode" if section.type == "show" else "movie"
        tag_hits = _tag_hits(section, libtype, rule, kw, ex) if (kw and fields & set(TAG_FIELDS)) else {}
        # Hand-picked items must be found even if their media type is switched off.
        if not want[libtype] and not any(k[0] == libtype for k in extra | wish):
            continue
        for obj in libcache.items(server, section, libtype, fresh=fresh):
            if libtype == "episode":
                all_eps.append(obj)
            k = item_key(obj)
            reason = detail = None
            if k in extra:
                reason = "added"
                seen_extra.add(k)
            elif k in wish:
                reason = "wishlist"
            elif want[libtype] and not (libtype == "episode" and rule.get("scope") == "shows"):
                if only and libtype == "episode" and k[1] not in only:
                    continue
                if rule.get("unwatched_only") and obj.isWatched:
                    continue
                kw_hit = None
                if kw:
                    if "title" in fields and (mt := kw.search(obj.title or "")):
                        kw_hit = ("title", mt.group(0), obj.title or "")
                    elif "summary" in fields and (mt := kw.search(obj.summary or "")):
                        kw_hit = ("summary", mt.group(0), obj.summary or "")
                    elif str(obj.ratingKey) in tag_hits:
                        f, tag = tag_hits[str(obj.ratingKey)]
                        kw_hit = (f, tag, tag)
                    if kw_hit and ex and (ex.search(obj.title or "") or ex.search(kw_hit[2])):
                        kw_hit = None
                aired = getattr(obj, "originallyAvailableAt", None)
                month_hit = bool(aired and aired.month in months)
                if month_mode == "and":
                    ok = bool(kw_hit) and month_hit
                elif month_mode == "or":
                    ok = bool(kw_hit) or (month_hit and not (ex and ex.search(obj.title or "")))
                else:
                    ok = bool(kw_hit)
                if ok:
                    if kw_hit:
                        reason, detail = kw_hit[0], kw_hit[1]
                    else:
                        reason, detail = "month", aired.strftime("%b %Y")
            if not reason:
                continue
            (excluded if k in exclude else found)[k] = (obj, reason, detail)

    # Other parts of matched multi-part episodes ("The Bleakening (1)" pulls in "(2)").
    matched_eps = [v[0] for v in found.values() if not is_movie(v[0])]
    for obj, base, n in parts.siblings(matched_eps, all_eps, key=lambda o: o.title,
                                       group=lambda o: (o.grandparentTitle or "").lower()):
        k = item_key(obj)
        if k in found or k in excluded:
            continue
        if rule.get("unwatched_only") and obj.isWatched:
            continue
        (excluded if k in exclude else found)[k] = (obj, "part", f"Part {n} of {base}")
    ordered = sort_items([v[0] for v in found.values()], rule)
    lookup = {id(v[0]): v for v in found.values()}
    included = [lookup[id(o)] for o in ordered]
    included, m.trimmed = apply_limit(included, rule)
    m.included = included
    m.excluded = list(excluded.values())
    m.missing = [r for r in rule.get("extra", []) if ref_key(r) not in seen_extra]
    if rule.get("output") == "collection":
        eps = [t for t in m.included if not is_movie(t[0])]
        if eps:
            m.warnings.append(f"{len(eps)} episodes skipped — Plex collections here only hold movies.")
            m.included = [t for t in m.included if is_movie(t[0])]
    return m


# ── Ordering & limits ──────────────────────────────────────────────
def _date(o):
    return getattr(o, "originallyAvailableAt", None) or FAR


def _group(o):
    return (o.title if is_movie(o) else o.grandparentTitle or "").lower()


def _ep_order(o):
    return (getattr(o, "parentIndex", 0) or 0, getattr(o, "index", 0) or 0)


def _snorm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def story_index(rule):
    """Map an item to its position in the rule's story order (unknown → after everything)."""
    entries = rule.get("story_order") or []

    def idx(o):
        if is_movie(o):
            t, y = _snorm(o.title), int(o.year or 0)
            for n, e in enumerate(entries):
                if e.get("type") == "movie" and _snorm(e.get("title")) == t and (not e.get("year") or not y or abs(int(e["year"]) - y) <= 1):
                    return n
        else:
            t = _snorm(o.grandparentTitle)
            for n, e in enumerate(entries):
                if e.get("type") == "show" and (_snorm(e.get("title")) == t or (len(t) > 5 and t in _snorm(e.get("title")))):
                    return n
        return len(entries)
    return idx


def sort_items(items, rule):
    mode = rule.get("sort", "show_airdate")
    if mode == "story":
        idx = story_index(rule)
        return sorted(items, key=lambda o: (idx(o), _date(o), _ep_order(o)))
    by_group = lambda o: (_group(o), _date(o), _ep_order(o))  # noqa: E731
    by_date = lambda o: (_date(o), _group(o), _ep_order(o))   # noqa: E731
    if mode == "random":
        items = list(items)
        random.shuffle(items)
        return items
    if mode == "airdate":
        return sorted(items, key=by_date)
    movies = sorted([o for o in items if is_movie(o)], key=by_date)
    eps = [o for o in items if not is_movie(o)]
    if mode == "movies_first":
        return movies + sorted(eps, key=by_group)
    if mode == "episodes_first":
        return sorted(eps, key=by_group) + movies
    if mode == "interleave":
        eps = sorted(eps, key=by_date)
        n = max(1, int(rule.get("interleave_every") or 3))
        out = []
        while eps or movies:
            out += eps[:n]
            eps = eps[n:]
            if movies:
                out.append(movies.pop(0))
        return out
    return sorted(items, key=by_group)


def apply_limit(included, rule):
    mode, value = rule.get("limit_mode", "none"), int(rule.get("limit_value") or 0)
    if mode == "none" or value <= 0 or not included:
        return included, 0
    pool = list(range(len(included)))
    if rule.get("limit_pick") == "random":
        random.shuffle(pool)
    chosen = []
    if mode == "count":
        chosen = pool[:value]
    else:  # minutes
        budget, total = value * 60_000, 0
        for i in pool:
            d = getattr(included[i][0], "duration", 0) or 0
            if chosen and total + d > budget:
                continue
            chosen.append(i)
            total += d
            if total >= budget:
                break
    keep = sorted(chosen) if rule.get("sort") != "random" else chosen
    return [included[i] for i in keep], len(included) - len(keep)


# ── Season ─────────────────────────────────────────────────────────
def _md(s):
    mo, d = (int(x) for x in str(s).split("-"))
    return mo, d


def in_season(rule, today=None):
    season = rule.get("season") or {}
    if not season.get("enabled"):
        return True
    today = today or date.today()
    t = (today.month, today.day)
    start, end = _md(season["start"]), _md(season["end"])
    if start <= end:
        return start <= t <= end
    return t >= start or t <= end  # wraps over New Year


# ── Plex containers (playlists / collections) ──────────────────────
def find_playlist(server, title):
    for p in server.playlists(playlistType="video"):
        if p.title == title:
            return p
    return None


def find_collections(server, title):
    out = []
    for s in media_sections(server):
        try:
            out.append(s.collection(title))
        except NotFound:
            pass
        except Exception:  # noqa: BLE001
            pass
    return out


def current_items(rule, server):
    if rule.get("output") == "collection":
        return [i for c in find_collections(server, rule["playlist_title"]) for i in c.items()]
    pl = find_playlist(server, rule["playlist_title"])
    return pl.items() if pl else None


def diff(rule, server, included):
    cur = current_items(rule, server)
    new_keys = [str(t[0].ratingKey) for t in included]
    if cur is None:
        return {"exists": False, "added": [display_title(t[0]) for t in included], "removed": [],
                "reordered": False}
    cur_keys = [str(i.ratingKey) for i in cur]
    cs, ns = set(cur_keys), set(new_keys)
    return {"exists": True,
            "added": [display_title(t[0]) for t in included if str(t[0].ratingKey) not in cs],
            "removed": [display_title(i) for i in cur if str(i.ratingKey) not in ns],
            "reordered": cs == ns and cur_keys != new_keys}


def _apply_meta(rule, obj):
    if rule.get("description") is not None:
        try:
            obj.editSummary(rule.get("description") or "")
        except Exception as e:  # noqa: BLE001
            log.warning("summary failed: %s", e)
    if rule.get("poster"):
        path = os.path.join(store.POSTER_DIR, rule["poster"])
        if os.path.exists(path):
            try:
                obj.uploadPoster(filepath=path)
            except Exception as e:  # noqa: BLE001
                log.warning("poster upload failed: %s", e)


def sync_playlist(rule, server, items):
    title = rule["playlist_title"]
    pl = find_playlist(server, title)
    if pl is not None and pl.smart:
        raise ValueError(f"'{title}' is a smart playlist in Plex — pick another playlist title.")
    if pl is None:
        if not items:
            return "nothing to create", None
        pl = server.createPlaylist(title, items=items)
        _apply_meta(rule, pl)
        return "created", pl
    cur = [str(i.ratingKey) for i in pl.items()]
    if cur == [str(i.ratingKey) for i in items]:
        if rule.get("meta_dirty"):
            _apply_meta(rule, pl)
        return "unchanged", pl
    if cur:
        pl.removeItems(pl.items())
    if items:
        pl.addItems(items)
    if rule.get("meta_dirty"):
        _apply_meta(rule, pl)
    return "updated" if items else "emptied", pl


def sync_collection(rule, server, items):
    title = rule["playlist_title"]
    by_section = {}
    for i in items:
        by_section.setdefault(i.librarySectionID, []).append(i)
    actions = []
    for section in media_sections(server):
        if section.type != "movie":
            continue
        want = by_section.get(section.key, [])
        try:
            col = section.collection(title)
        except NotFound:
            col = None
        if col is None:
            if want:
                col = section.createCollection(title, items=want)
                _apply_meta(rule, col)
                actions.append("created")
            continue
        cur = {str(i.ratingKey) for i in col.items()}
        new = {str(i.ratingKey) for i in want}
        if cur == new:
            if rule.get("meta_dirty"):
                _apply_meta(rule, col)
            actions.append("unchanged")
            continue
        drop = [i for i in col.items() if str(i.ratingKey) not in new]
        add = [i for i in want if str(i.ratingKey) not in cur]
        if drop:
            col.removeItems(drop)
        if add:
            col.addItems(add)
        if rule.get("meta_dirty"):
            _apply_meta(rule, col)
        actions.append("updated")
    if "created" in actions:
        return "created"
    if "updated" in actions:
        return "updated"
    return "unchanged" if actions else "nothing to create"


def teardown(rule, server):
    """Season is over: delete or empty the playlist/collection."""
    action = (rule.get("season") or {}).get("off_action", "delete")
    title = rule["playlist_title"]
    containers = (find_collections(server, title) if rule.get("output") == "collection"
                  else [p for p in [find_playlist(server, title)] if p and not p.smart])
    if not containers:
        return "off-season"
    for c in containers:
        if action == "delete":
            c.delete()
        elif c.items():
            c.removeItems(c.items())
    return "off-season: deleted" if action == "delete" else "off-season: emptied"


def write_labels(rule, server, included):
    """Keep a Plex label on exactly the matched items. Returns (keys, label)."""
    label = (rule.get("write_label") or "").strip()
    old = (rule.get("labelled_label") or "").strip()
    prev = set(rule.get("labelled_keys") or [])
    now = {str(t[0].ratingKey): t[0] for t in included} if label else {}
    for k in prev:
        if old and (k not in now or old != label):
            try:
                server.fetchItem(int(k)).removeLabel(old, locked=False)
            except Exception:  # noqa: BLE001
                pass
    for k, obj in now.items():
        if k not in prev or old != label:
            try:
                obj.addLabel(label, locked=False)
            except Exception as e:  # noqa: BLE001
                log.warning("addLabel failed for %s: %s", k, e)
    return sorted(now), label


# ── Running a rule ─────────────────────────────────────────────────
def run_rule(rule_id, trigger="manual", scan=True, record=True):
    with run_lock:
        rule = store.get_rule(rule_id)
        if rule is None:
            raise NotFound("Rule not found")
        started = datetime.now(timezone.utc).isoformat()
        seasonal_off = not in_season(rule)
        targets = targets_for(rule)
        if rule.get("output") == "collection":
            targets = [(None, "Library")]  # collections are shared, not per user
        results, added_titles, removed_titles = [], [], []
        owner_included = None
        wish_summary = None
        if scan and (rule.get("wishlist_shows") or rule.get("wish_movies")):
            try:
                if seasonal_off and trigger != "manual":
                    others = [r for r in store.load_rules() if r["id"] != rule_id and in_season(r)]
                    n = wishlist.after_season(rule, others)
                    wish_summary = {"removed_files": n}
                else:
                    wish_summary = wishlist.scan(rule, plex())
            except Exception as e:  # noqa: BLE001
                log.exception("wishlist scan failed")
                wish_summary = {"errors": [str(e)]}

        for uid, name in targets:
            res = {"user": name, "user_id": uid, "action": None, "count": 0,
                   "added": 0, "removed": 0, "error": None}
            try:
                server = user_server(uid)
                if seasonal_off and trigger != "manual":
                    res["action"] = teardown(rule, server)
                else:
                    # scheduled runs and "check now" read Plex fresh; edit syncs reuse the snapshot
                    m = compute_matches(rule, server, fresh=trigger in ("schedule", "manual", "wishlist"))
                    d = diff(rule, server, m.included)
                    items = [t[0] for t in m.included]
                    if rule.get("output") == "collection":
                        res["action"] = sync_collection(rule, server, items)
                    else:
                        res["action"] = sync_playlist(rule, server, items)[0]
                    res.update(count=len(items), added=len(d["added"]), removed=len(d["removed"]))
                    if uid is None:
                        owner_included = m.included
                        added_titles, removed_titles = d["added"], d["removed"]
            except Exception as e:  # noqa: BLE001
                log.exception("rule %s target %s failed", rule_id, name)
                res["error"] = str(e)
            results.append(res)

        changes = {"meta_dirty": False} if all(not r["error"] for r in results) else {}
        if owner_included is not None and (rule.get("write_label") or rule.get("labelled_keys")):
            try:
                changes["labelled_keys"], changes["labelled_label"] = write_labels(
                    rule, plex(), owner_included)
            except Exception as e:  # noqa: BLE001
                results.append({"user": "Labels", "error": str(e), "action": None,
                                "count": 0, "added": 0, "removed": 0})

        ok = all(not r["error"] for r in results)
        changed = any(r["action"] in ("created", "updated", "emptied", "off-season: deleted",
                                      "off-season: emptied") for r in results)
        event = {"rule": rule["name"], "rule_id": rule_id, "playlist": rule["playlist_title"],
                 "trigger": trigger, "at": started, "ok": ok, "changed": changed,
                 "targets": results, "added_titles": added_titles[:50],
                 "removed_titles": removed_titles[:50], "wishlist": wish_summary}
        if wish_summary and (wish_summary.get("requested") or wish_summary.get("removed_files")
                             or wish_summary.get("new")):
            event["changed"] = True
        if not targets:
            event.update(ok=False, targets=[{"user": "-", "error": "No users selected",
                                             "action": None, "count": 0, "added": 0, "removed": 0}])
        if record or not ok:
            store.add_history(event)
            alerts = notify.send(store.load_settings(), event)
            event["alerts"] = [{"channel": c, "ok": o, "error": e} for c, o, e in alerts]
        summary = {"ok": event["ok"], "at": started, "trigger": trigger, "changed": event["changed"],
                   "wishlist": wish_summary,
                   "targets": event["targets"],
                   "count": next((r["count"] for r in results if r.get("user_id") is None), 0)}
        store.update_rule(rule_id, {**changes, "last_run": summary})
        return event


def housekeeping():
    """Daily: tear down out-of-season playlists; build in-season ones that are missing."""
    for rule in store.load_rules():
        if not (rule.get("season") or {}).get("enabled"):
            continue
        try:
            if not in_season(rule):
                exists = (find_collections(plex(), rule["playlist_title"]) if rule.get("output") == "collection"
                          else find_playlist(plex(), rule["playlist_title"]))
                if exists:
                    run_rule(rule["id"], trigger="season")
            elif rule.get("output") != "collection" and not find_playlist(plex(), rule["playlist_title"]):
                last = (rule.get("last_run") or {}).get("at", "")
                if not last.startswith(date.today().isoformat()):
                    run_rule(rule["id"], trigger="season")
        except Exception:  # noqa: BLE001
            log.exception("housekeeping failed for %s", rule.get("name"))
