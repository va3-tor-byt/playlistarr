"""Wishlist: find matching episodes you don't own (TVmaze), fetch only those through Sonarr."""
import logging
import re
import threading
import time
from datetime import datetime, timezone

from . import movies as movies_mod
from . import sonarr as sonarr_mod
from . import store, tvmaze

log = logging.getLogger("playlistarr.wishlist")
lock = threading.RLock()

ACTIVE = ("queued", "searching", "downloading", "downloaded", "pack")
LABELS = {
    "available": "In library", "pending": "Needs approval", "wanted": "Not requested",
    "queued": "Sending to Sonarr", "searching": "Searching", "downloading": "Downloading",
    "downloaded": "Waiting for Plex", "pack": "Trying season pack", "not_found": "Not found",
    "skipped": "Skipped", "unmatched": "Couldn't match in Sonarr", "removed": "Removed after season",
    "error": "Problem",
}


def now():
    return datetime.now(timezone.utc).isoformat()


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _days_apart(a, b):
    da, db = tvmaze.parse_date(a), tvmaze.parse_date(b)
    if not da or not db:
        return None
    return abs((da - db).days)


def _similar(a, b):
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return False
    return a == b or (min(len(a), len(b)) >= 5 and (a in b or b in a))


def find_episode(cands, item):
    """Match a TVmaze episode to a Sonarr/Plex episode. Returns the candidate or None (ambiguous)."""
    s, e, ad, title = item["season"], item["episode"], item.get("airdate"), item.get("title")
    exact = [c for c in cands if c["season"] == s and c["episode"] == e and e]
    for c in exact:
        d = _days_apart(c.get("airdate"), ad)
        if d is None or d <= 2 or _similar(c.get("title"), title):
            return c
    by_date_title = [c for c in cands if (_days_apart(c.get("airdate"), ad) or 99) <= 2 and _similar(c.get("title"), title)]
    if len(by_date_title) == 1:
        return by_date_title[0]
    by_title = [c for c in cands if _similar(c.get("title"), title)]
    if len(by_title) == 1:
        return by_title[0]
    by_date = [c for c in cands if _days_apart(c.get("airdate"), ad) == 0]
    if len(by_date) == 1 and not exact:
        return by_date[0]
    return None


# ── Matching TVmaze episodes against a rule ────────────────────────
def match(rule, ep, kw, ex):
    fields = set(rule.get("fields", []))
    months = {int(x) for x in rule.get("months", [])}
    mode = rule.get("month_mode", "off") if months else "off"
    hit = None
    if kw:
        if "title" in fields and (m := kw.search(ep["title"])):
            hit = ("title", m.group(0), ep["title"])
        elif "summary" in fields and (m := kw.search(ep["summary"])):
            hit = ("summary", m.group(0), ep["summary"])
        if hit and ex and (ex.search(ep["title"]) or ex.search(hit[2])):
            hit = None
    aired = tvmaze.parse_date(ep.get("airdate"))
    mhit = bool(aired and aired.month in months)
    if not kw and mode == "off":
        return ("all", "")  # no keywords: every episode of the named shows
    if not kw and mode != "off":
        ok = mhit
    else:
        ok = (bool(hit) and mhit) if mode == "and" else ((bool(hit) or mhit) if mode == "or" else bool(hit))
    if not ok:
        return None
    if hit:
        return hit[0], hit[1]
    return "month", aired.strftime("%b %Y")


# ── Plex lookups ───────────────────────────────────────────────────
def plex_episodes(server, show):
    """Episodes Plex has for a wishlist show, as candidate dicts."""
    from plexapi.exceptions import NotFound
    for section in server.library.sections():
        if section.type != "show":
            continue
        found = None
        if show.get("tvdb_id"):
            try:
                found = section.getGuid(f"tvdb://{show['tvdb_id']}")
            except (NotFound, Exception):  # noqa: BLE001
                found = None
        if found is None:
            for s in section.search(title=show["title"], libtype="show"):
                if _norm(s.title) == _norm(show["title"]) and (not show.get("year") or not s.year
                                                               or abs(int(s.year) - int(show["year"])) <= 1):
                    found = s
                    break
        if found is not None:
            out = []
            for e in found.episodes():
                aired = getattr(e, "originallyAvailableAt", None)
                out.append({"season": e.parentIndex or 0, "episode": e.index or 0, "title": e.title,
                            "airdate": aired.strftime("%Y-%m-%d") if aired else None,
                            "plex_show": found.title})
            return out
    return []


def _plex_ref(c):
    return {"type": "episode", "show": c["plex_show"], "season": c["season"], "episode": c["episode"],
            "title": c["title"]}


# ── Scanning ───────────────────────────────────────────────────────
def collect(rule, server):
    """Matching TVmaze episodes for the rule's shows, each with its Plex copy if there is one."""
    from .engine import word_pattern
    kw = word_pattern(rule.get("keywords", []))
    ex = word_pattern(rule.get("exclude_words", []))
    out, errors = [], []
    for show in rule.get("wishlist_shows", []):
        try:
            eps = tvmaze.episodes(show["id"])
        except Exception as e:  # noqa: BLE001
            errors.append(f"{show['title']}: TVmaze lookup failed ({e})")
            continue
        try:
            in_plex = plex_episodes(server, show)
        except Exception as e:  # noqa: BLE001
            log.warning("plex lookup for %s failed: %s", show["title"], e)
            in_plex = []
        for ep in eps:
            m = match(rule, ep, kw, ex)
            if not m:
                continue
            d = {"key": f"{show['id']}:{ep['tvmaze_id']}", "type": "episode", "show": show["title"], "show_id": show["id"],
                 "tvdb_id": show.get("tvdb_id"), "poster": show.get("poster"), "season": ep["season"],
                 "episode": ep["episode"], "title": ep["title"], "airdate": ep["airdate"],
                 "summary": ep["summary"][:300], "image": ep.get("image"), "reason": m[0], "detail": m[1],
                 "special": ep["special"]}
            pc = find_episode(in_plex, d) if in_plex else None
            d["plex"] = _plex_ref(pc) if pc else None
            out.append(d)
    for mv in rule.get("wish_movies", []):
        try:
            pm = movies_mod.plex_movie(server, mv)
        except Exception as e:  # noqa: BLE001
            log.warning("plex movie lookup failed for %s: %s", mv.get("title"), e)
            pm = None
        out.append({"key": f"m:{mv['tmdb_id']}", "type": "movie", "tmdb_id": mv["tmdb_id"], "title": mv["title"],
                    "year": mv.get("year"), "show": None, "show_id": None, "season": None, "episode": None,
                    "airdate": mv.get("release_date") or (f"{mv['year']}-01-01" if mv.get("year") else None),
                    "summary": "", "image": mv.get("poster"), "poster": mv.get("poster"), "reason": "named",
                    "detail": "", "special": False,
                    "plex": {"type": "movie", "title": pm.title, "year": pm.year or 0} if pm else None})
    return out, errors


def scan(rule, server, approve_new=False):
    """Update the rule's stored items from TVmaze + Plex, then send queued items to Sonarr."""
    summary = {"new": 0, "pending": 0, "available": 0, "requested": 0, "errors": []}
    found, summary["errors"] = collect(rule, server)
    with lock:
        w = store.load_wishlist()
        items = w["rules"].setdefault(rule["id"], {})
        seen = set()
        for d in found:
            key = d["key"]
            seen.add(key)
            it = items.get(key)
            if it is None:
                it = items[key] = {"key": key, "state": None, "fetched": False, "pack_tried": False, "added": now()}
            plex = d.pop("plex")
            it.update(d)
            if plex:
                if it["state"] != "available":
                    summary["available"] += 1
                it.update(state="available", plex=plex, updated=now())
                continue
            it.pop("plex", None)
            if it["state"] in (None, "removed", "available"):
                summary["new"] += 1 if it["state"] is None else 0
                it["state"] = "queued" if approve_new else new_state(rule)
                it["updated"] = now()
        # Forget matches that no longer apply, unless a download is in flight.
        for key in [k for k in items if k not in seen]:
            if items[key]["state"] not in ACTIVE:
                del items[key]
        summary["pending"] = sum(1 for i in items.values() if i["state"] == "pending")
        store.save_wishlist(w)
        if any(i["state"] == "queued" for i in items.values()):
            summary["requested"] = process_queue(rule["id"])
    return summary


def seed(rule_id, found, unchecked):
    """Store reviewed items for a new rule: checked missing → queued, unchecked → skipped."""
    with lock:
        w = store.load_wishlist()
        items = w["rules"].setdefault(rule_id, {})
        for d in found:
            d = dict(d)
            plex = d.pop("plex", None)
            it = {"key": d["key"], "fetched": False, "pack_tried": False, "added": now(), "updated": now(), **d}
            if plex:
                it.update(state="available", plex=plex)
            else:
                it["state"] = "skipped" if d["key"] in unchecked else "queued"
            items[d["key"]] = it
        store.save_wishlist(w)


def new_state(rule):
    if rule.get("wish_ask", True):
        return "pending"
    return "queued" if rule.get("wish_auto") else "wanted"


# ── Sending to Sonarr ──────────────────────────────────────────────
def _client():
    return sonarr_mod.Sonarr()


def _ensure_series(son, tvdb_id, cache):
    if tvdb_id in cache:
        return cache[tvdb_id]
    s = store.load_settings()
    series = son.series_by_tvdb(tvdb_id)
    if series is None:
        profile = s.get("sonarr_profile_id") or (son.profiles() or [{"id": 1}])[0]["id"]
        root = s.get("sonarr_root") or (son.root_folders() or [{"path": ""}])[0]["path"]
        if not root:
            raise sonarr_mod.SonarrError("Sonarr has no root folder set up")
        tag = son.ensure_tag(s.get("sonarr_tag") or "playlistarr")
        series = son.add_series(tvdb_id, profile, root, tag)
    elif not series.get("monitored"):
        series = son.set_series_monitored(series)
    cache[tvdb_id] = series
    return series


def _series_episodes(son, series_id, wait=True):
    eps = son.episodes(series_id)
    tries = 0
    while not eps and wait and tries < 6:  # a newly added show takes a moment to load
        time.sleep(2.5)
        eps = son.episodes(series_id)
        tries += 1
    return eps


def _radarr():
    return movies_mod.client()


def _process_movies(queued):
    if not movies_mod.radarr_configured():
        for i in queued:
            i["note"] = "Radarr isn't set up yet. Add it in Settings to grab movies."
        return 0
    started = 0
    try:
        rad = _radarr()
        s = store.load_settings()
        ids = []
        for i in queued:
            m = rad.movie_by_tmdb(i["tmdb_id"])
            if m is None:
                profile = s.get("radarr_profile_id") or (rad.profiles() or [{"id": 1}])[0]["id"]
                root = s.get("radarr_root") or (rad.root_folders() or [{"path": ""}])[0]["path"]
                if not root:
                    raise movies_mod.RadarrError("Radarr has no root folder set up")
                m = rad.add(i["tmdb_id"], profile, root, rad.ensure_tag(s.get("sonarr_tag") or "playlistarr"))
            elif not m.get("monitored"):
                m = rad.set_monitored(m, True)
            i.update(radarr_movie_id=m["id"], note=None, updated=now())
            if m.get("hasFile"):
                i["state"] = "downloaded"
            else:
                ids.append(m["id"])
        if ids:
            cmd = rad.search(ids)
            for i in queued:
                if i.get("radarr_movie_id") in ids:
                    i.update(state="searching", cmd_id=cmd, searched_at=now(), fetched=True)
                    started += 1
    except movies_mod.RadarrError as e:
        for i in queued:
            i.update(note=str(e), updated=now())
    return started


def _refresh_movies(items, server, rules, gained):
    if not items or not movies_mod.radarr_configured():
        return
    rad = _radarr()
    queue = rad.queue()
    for rid, i in items:
        try:
            m = rad.movie(i["radarr_movie_id"])
        except movies_mod.RadarrError:
            i.update(state="error", note="Movie disappeared from Radarr")
            continue
        if m.get("hasFile"):
            i["state"] = "downloaded"
            i.pop("progress", None)
            pm = movies_mod.plex_movie(server, {"tmdb_id": i["tmdb_id"], "title": i["title"], "year": i.get("year")}) if server else None
            if pm is not None:
                i.update(state="available", plex={"type": "movie", "title": pm.title, "year": pm.year or 0}, updated=now())
                gained.add(rid)
        elif m["id"] in queue:
            i.update(state="downloading", progress=queue[m["id"]]["progress"])
        elif i["state"] == "searching" and rad.command_status(i.get("cmd_id")) in ("completed", "failed"):
            i.update(state="not_found", updated=now())
        elif i["state"] == "downloading":
            i.update(state="not_found", updated=now(), note="Download finished but Radarr didn't import it")


def process_queue(rule_id):
    """Send every 'queued' item of a rule to Sonarr. Returns how many searches were started."""
    started = 0
    with lock:
        w = store.load_wishlist()
        items = w["rules"].get(rule_id, {})
        queued = [i for i in items.values() if i["state"] == "queued" and i.get("type") != "movie"]
        qmovies = [i for i in items.values() if i["state"] == "queued" and i.get("type") == "movie"]
        if qmovies:
            started += _process_movies(qmovies)
        if not queued:
            store.save_wishlist(w)
            return started
        if not sonarr_mod.configured():
            store.save_wishlist(w)
            return started
        try:
            son = _client()
        except sonarr_mod.SonarrError as e:
            for i in queued:
                i.update(note=str(e))
            store.save_wishlist(w)
            return 0
        series_cache, by_show = {}, {}
        for i in queued:
            by_show.setdefault(i.get("tvdb_id"), []).append(i)
        for tvdb_id, group in by_show.items():
            if not tvdb_id:
                for i in group:
                    i.update(state="error", note="TVmaze has no TVDB id for this show, so Sonarr can't add it")
                continue
            try:
                series = _ensure_series(son, tvdb_id, series_cache)
                eps = _series_episodes(son, series["id"])
                if not eps:
                    for i in group:
                        i.update(note="Waiting for Sonarr to load the show's episodes", sonarr_series_id=series["id"])
                    continue
                ids = []
                for i in group:
                    c = find_episode(eps, i)
                    if c is None:
                        i.update(state="unmatched", sonarr_series_id=series["id"], updated=now(),
                                 note="Episode numbers differ between TVmaze and Sonarr; pick it by hand in Sonarr")
                        continue
                    i.update(sonarr_series_id=series["id"], sonarr_ep_id=c["id"], note=None, updated=now())
                    if c["hasFile"]:
                        i["state"] = "downloaded"
                    else:
                        ids.append(c["id"])
                if ids:
                    son.monitor(ids, True)
                    cmd = son.episode_search(ids)
                    for i in group:
                        if i.get("sonarr_ep_id") in ids:
                            i.update(state="searching", cmd_id=cmd, searched_at=now(), fetched=True)
                            started += 1
            except sonarr_mod.SonarrError as e:
                for i in group:
                    i.update(note=str(e), updated=now())
        store.save_wishlist(w)
    return started


# ── Status refresh (runs every few minutes) ────────────────────────
def _wanted_episode_ids(w):
    return {i.get("sonarr_ep_id") for r in w["rules"].values() for i in r.values()
            if i.get("sonarr_ep_id") and i["state"] not in ("skipped", "removed", "not_found")}


def refresh(server=None):
    """Update download states from Sonarr/Radarr; returns rule ids that gained items in Plex."""
    if not sonarr_mod.configured() and not movies_mod.radarr_configured():
        return set()
    gained = _refresh(server)
    w = store.load_wishlist()
    for rid, items in w["rules"].items():  # retry anything still waiting to be sent
        if any(i["state"] == "queued" for i in items.values()):
            process_queue(rid)
    return gained


def _refresh(server):
    gained = set()
    with lock:
        w = store.load_wishlist()
        allactive = [(rid, i) for rid, items in w["rules"].items() for i in items.values()
                     if i["state"] in ("searching", "downloading", "downloaded", "pack")]
        rules = {r["id"]: r for r in store.load_rules()}
        mactive = [(rid, i) for rid, i in allactive if i.get("type") == "movie" and i.get("radarr_movie_id")]
        try:
            _refresh_movies(mactive, server, rules, gained)
        except movies_mod.RadarrError as e:
            log.warning("radarr refresh failed: %s", e)
        active = [(rid, i) for rid, i in allactive if i.get("type") != "movie"]
        if not sonarr_mod.configured():
            store.save_wishlist(w)
            active = []
        if not active and not w["packs"]:
            store.save_wishlist(w)
            return gained
        if not sonarr_mod.configured():
            store.save_wishlist(w)
            return gained
        son = _client()
        queue = son.queue()
        eps_cache = {}

        def eps_for(series_id):
            if series_id not in eps_cache:
                eps_cache[series_id] = {e["id"]: e for e in son.episodes(series_id)}
            return eps_cache[series_id]

        plex_cache = {}
        for rid, i in active:
            ep = eps_for(i["sonarr_series_id"]).get(i.get("sonarr_ep_id"))
            if ep is None:
                i.update(state="error", note="Episode disappeared from Sonarr")
                continue
            if ep["hasFile"]:
                i["state"] = "downloaded"
                i.pop("progress", None)
                if server is not None:
                    key = i["show_id"]
                    if key not in plex_cache:
                        try:
                            plex_cache[key] = plex_episodes(server, {"title": i["show"], "tvdb_id": i.get("tvdb_id")})
                        except Exception:  # noqa: BLE001
                            plex_cache[key] = []
                    pc = find_episode(plex_cache[key], i)
                    if pc:
                        i.update(state="available", plex=_plex_ref(pc), updated=now())
                        gained.add(rid)
            elif ep["id"] in queue:
                i.update(state="downloading", progress=queue[ep["id"]]["progress"])
            elif i["state"] == "searching" and son.command_status(i.get("cmd_id")) in ("completed", "failed"):
                rule = rules.get(rid, {})
                if rule.get("wish_packs") and not i.get("pack_tried"):
                    _start_pack(son, w, rid, i, eps_for(i["sonarr_series_id"]))
                else:
                    i.update(state="not_found", updated=now())
            elif i["state"] == "downloading":  # left the queue without a file: failed import
                i.update(state="not_found", updated=now(), note="Download finished but Sonarr didn't import it")
        _process_packs(son, w, queue)
        store.save_wishlist(w)
    return gained


def _start_pack(son, w, rid, item, eps):
    season = next((e["season"] for e in eps.values() if e["id"] == item["sonarr_ep_id"]), item["season"])
    pk = f"{item['sonarr_series_id']}:{season}"
    item.update(state="pack", pack_tried=True, updated=now())
    pack = w["packs"].get(pk)
    if pack:
        pack["targets"].append([rid, item["key"]])
        return
    wanted = _wanted_episode_ids(w)
    extras = [e["id"] for e in eps.values() if e["season"] == season and not e["monitored"]
              and not e["hasFile"] and e["id"] != item["sonarr_ep_id"] and e["id"] not in wanted]
    son.monitor(extras, True)
    cmd = son.season_search(item["sonarr_series_id"], season)
    w["packs"][pk] = {"series": item["sonarr_series_id"], "season": season, "extras": extras, "cmd_id": cmd,
                      "targets": [[rid, item["key"]]], "started": now()}


def _process_packs(son, w, queue):
    for pk, pack in list(w["packs"].items()):
        if son.command_status(pack["cmd_id"]) not in ("completed", "failed"):
            continue
        eps = {e["id"]: e for e in son.episodes(pack["series"])}
        season_ids = [e["id"] for e in eps.values() if e["season"] == pack["season"]]
        if any(eid in queue for eid in season_ids):
            for rid, key in pack["targets"]:  # still downloading the pack
                it = w["rules"].get(rid, {}).get(key)
                if it and it.get("sonarr_ep_id") in queue:
                    it.update(state="downloading", progress=queue[it["sonarr_ep_id"]]["progress"])
            continue
        # Pack finished (or nothing was found): tidy up the extra episodes.
        wanted = _wanted_episode_ids(w)
        for eid in pack["extras"]:
            e = eps.get(eid)
            if e and e["hasFile"] and eid not in wanted:
                try:
                    son.delete_file(e["fileId"])
                except sonarr_mod.SonarrError as ex:
                    log.warning("could not delete extra episode %s: %s", eid, ex)
        son.monitor([eid for eid in pack["extras"] if eid not in wanted], False)
        for rid, key in pack["targets"]:
            it = w["rules"].get(rid, {}).get(key)
            if not it:
                continue
            e = eps.get(it.get("sonarr_ep_id"))
            if e and e["hasFile"]:
                it.update(state="downloaded", updated=now())
            else:
                it.update(state="not_found", updated=now(), note="Not found alone or in a season pack")
        del w["packs"][pk]


# ── User actions ───────────────────────────────────────────────────
def act(rule, keys, action):
    with lock:
        w = store.load_wishlist()
        items = w["rules"].get(rule["id"], {})
        targets = [items[k] for k in keys if k in items]
        for i in targets:
            if action in ("approve", "get", "retry"):
                if i["state"] in ("pending", "wanted", "not_found", "skipped", "unmatched", "error", "removed"):
                    i.update(state="queued", note=None, updated=now())
                    if action == "retry":
                        i["pack_tried"] = False
            elif action == "skip":
                if i["state"] not in ACTIVE and i["state"] != "available":
                    i.update(state="skipped", updated=now())
            elif action == "unskip":
                if i["state"] == "skipped":
                    i.update(state=new_state(rule) if new_state(rule) != "queued" else "wanted", updated=now())
            elif action == "delete_file":
                _remove_file(w, i)
        store.save_wishlist(w)
    if action in ("approve", "get", "retry"):
        return process_queue(rule["id"])
    return 0


def _remove_file(w, i, son=None):
    if i.get("type") == "movie":
        if not (i.get("fetched") and i.get("radarr_movie_id")):
            return False
        rad = _radarr()
        m = rad.movie(i["radarr_movie_id"])
        if m.get("hasFile") and (m.get("movieFile") or {}).get("id"):
            rad.delete_file(m["movieFile"]["id"])
        rad.set_monitored(m, False)
        i.update(state="removed", fetched=False, updated=now())
        i.pop("plex", None)
        return True
    if not (i.get("fetched") and i.get("sonarr_ep_id")):
        return False
    son = son or _client()
    eps = {e["id"]: e for e in son.episodes(i["sonarr_series_id"])}
    e = eps.get(i["sonarr_ep_id"])
    if e and e["hasFile"]:
        son.delete_file(e["fileId"])
    son.monitor([i["sonarr_ep_id"]], False)
    i.update(state="removed", fetched=False, updated=now())
    i.pop("plex", None)
    return True


def after_season(rule, other_rules_in_season):
    """Off-season: delete files Playlistarr fetched, unless another in-season rule still wants them."""
    if rule.get("wish_after") != "delete" or not (sonarr_mod.configured() or movies_mod.radarr_configured()):
        return 0
    removed = 0
    with lock:
        w = store.load_wishlist()
        others = [i for r in other_rules_in_season for i in w["rules"].get(r["id"], {}).values()]
        keep = {("e", i.get("sonarr_ep_id")) for i in others if i.get("sonarr_ep_id")} | \
               {("m", i.get("radarr_movie_id")) for i in others if i.get("radarr_movie_id")}
        son = _client() if sonarr_mod.configured() else None
        for i in w["rules"].get(rule["id"], {}).values():
            ident = ("m", i.get("radarr_movie_id")) if i.get("type") == "movie" else ("e", i.get("sonarr_ep_id"))
            if i["state"] in ("available", "downloaded") and i.get("fetched") and ident not in keep:
                if i.get("type") != "movie" and son is None:
                    continue
                try:
                    if _remove_file(w, i, son):
                        removed += 1
                except (sonarr_mod.SonarrError, movies_mod.RadarrError) as e:
                    i["note"] = str(e)
        store.save_wishlist(w)
    return removed


# ── Read helpers ───────────────────────────────────────────────────
def items_for(rule_id):
    w = store.load_wishlist()
    out = list(w["rules"].get(rule_id, {}).values())
    order = {"pending": 0, "not_found": 1, "unmatched": 1, "error": 1, "downloading": 2, "searching": 2, "pack": 2,
             "queued": 2, "downloaded": 3, "wanted": 4, "available": 5, "skipped": 6, "removed": 7}
    out.sort(key=lambda i: (order.get(i["state"], 9), (i.get("show") or i.get("title") or "").lower(), i.get("airdate") or ""))
    for i in out:
        i["label"] = LABELS.get(i["state"], i["state"])
    return out


def available_refs(rule_id):
    w = store.load_wishlist()
    return [i["plex"] for i in w["rules"].get(rule_id, {}).values() if i["state"] == "available" and i.get("plex")]


def counts(rule_id=None):
    w = store.load_wishlist()
    c = {}
    for rid, items in w["rules"].items():
        if rule_id and rid != rule_id:
            continue
        for i in items.values():
            c[i["state"]] = c.get(i["state"], 0) + 1
    return c


def forget_rule(rule_id):
    with lock:
        w = store.load_wishlist()
        w["rules"].pop(rule_id, None)
        store.save_wishlist(w)
