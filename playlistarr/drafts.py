"""One list for a playlist: what you already have and what can be grabbed, for drafts and saved rules."""
import json

from . import engine, libcache, movies, nlp, sonarr, store, wishlist
from .presets import PRESETS

WISH_STATUS = {
    "available": "in_library", "pending": "new", "wanted": "new", "queued": "grabbing", "searching": "grabbing",
    "downloading": "downloading", "downloaded": "arriving", "pack": "grabbing", "not_found": "not_found",
    "unmatched": "not_found", "error": "not_found", "skipped": "skipped", "removed": "skipped",
}


def library_titles(server):
    titles = []
    for s in server.library.sections():
        if s.type == "show":
            try:
                titles += [x.title for x in libcache.items(server, s, "show")]
            except Exception:  # noqa: BLE001
                pass
    return titles


# ── Plan → draft ───────────────────────────────────────────────────
def build_draft(plan, base=None):
    """Turn an interpreted plan into a rule draft. With `base`, merge into an existing rule."""
    resolved = [nlp.resolve_show(name) for name in plan.get("shows", [])]
    shows = []
    for r in resolved:
        m = r["match"]
        if m:
            shows.append({"id": m["id"], "title": m["title"], "year": m.get("year"), "tvdb_id": m.get("tvdb_id"),
                          "poster": m.get("poster"), "network": m.get("network")})
    found_movies, missing_movies = resolve_movies(plan)
    title = plan.get("title") or "New playlist"
    if plan.get("_basic") and len(resolved) == 1 and resolved[0]["match"]:
        title = title.replace(resolved[0]["query"], resolved[0]["match"]["title"], 1)
        title = title[0].upper() + title[1:]
    season = plan.get("season") or {}
    if base:
        d = json.loads(json.dumps(base))
        have = {s["id"] for s in d.get("wishlist_shows", [])}
        d["wishlist_shows"] += [s for s in shows if s["id"] not in have]
        have_m = {m["tmdb_id"] for m in d.get("wish_movies", [])}
        d["wish_movies"] = d.get("wish_movies", []) + [m for m in found_movies if m["tmdb_id"] not in have_m]
        d["keywords"] = sorted(set(d.get("keywords", [])) | set(plan.get("keywords", [])))
        d["exclude_words"] = sorted(set(d.get("exclude_words", [])) | set(plan.get("exclude_words", [])))
        if d["wishlist_shows"]:
            d["scope"] = d.get("scope") if d.get("scope") == "shows" else d.get("scope", "shows")
        if plan.get("include_movies"):
            d["include_movies"] = True
        resolved += [{"query": q, "match": None, "alternatives": [], "kind": "movie"} for q in missing_movies]
        return d, resolved
    resolved += [{"query": q, "match": None, "alternatives": [], "kind": "movie"} for q in missing_movies]
    d = json.loads(json.dumps(store.RULE_DEFAULTS))
    d.update({
        "name": title, "playlist_title": title,
        "scope": "shows" if (shows or found_movies) and plan.get("scope") != "library" else "library",
        "wishlist_shows": shows,
        "wish_movies": found_movies,
        "story_order": plan.get("story_order") or [],
        "keywords": [k.lower() for k in plan.get("keywords", []) if k.strip()],
        "exclude_words": [k.lower() for k in plan.get("exclude_words", []) if k.strip()],
        "months": [int(m) for m in plan.get("months", []) if 1 <= int(m) <= 12],
        "month_mode": "off",
        "fields": ["title", "summary"] + (["genre", "collection", "label"] if plan.get("scope") == "library" else []),
        "include_episodes": True,
        "include_movies": bool(plan.get("include_movies", True)),
        "sort": "story" if plan.get("order") == "story" and plan.get("story_order") else
                ("airdate" if found_movies else "show_airdate"),
        "wish_ask": True, "wish_auto": False,
    })
    if season.get("start") and season.get("end"):
        d["season"] = {"enabled": True, "start": season["start"], "end": season["end"], "off_action": "delete"}
        d["schedule_enabled"] = True
        d["cron"] = "0 4 * * *"
    return d, resolved


def resolve_movies(plan):
    """Named movies + franchise films, each verified on TMDB/Radarr. Returns (found, names not found)."""
    found, missing, seen = [], [], set()
    if movies.tmdb_key() and plan.get("franchise"):
        try:
            for m in movies.tmdb_collection(plan["franchise"]):
                if m["tmdb_id"] not in seen:
                    seen.add(m["tmdb_id"])
                    found.append(m)
        except Exception as e:  # noqa: BLE001
            engine.log.warning("collection lookup failed: %s", e)
    for want in plan.get("movies") or []:
        title = (want or {}).get("title")
        if not title:
            continue
        m = movies.resolve(title, want.get("year"))
        if m is None:
            if movies.can_lookup():
                missing.append(f"{title}{' (' + str(want['year']) + ')' if want.get('year') else ''}")
            else:  # no way to verify: keep it, matched against your library by title/year only
                m = {"tmdb_id": f"t:{title.lower()}:{want.get('year') or ''}", "title": title, "year": want.get("year"),
                     "poster": None, "release_date": None, "unverified": True}
        if m and m["tmdb_id"] not in seen:
            seen.add(m["tmdb_id"])
            found.append(m)
    found.sort(key=lambda m: (m.get("release_date") or str(m.get("year") or 9999)))
    return found, missing


# ── Unified items ──────────────────────────────────────────────────
def _wish_item(i, status=None):
    st = status or ("in_library" if i.get("plex") else "missing")
    ref = i.get("plex")
    return {"kind": "wish", "key": i["key"], "type": i.get("type") or "episode", "year": i.get("year"),
            "unverified": str(i.get("tmdb_id", "")).startswith("t:"),
            "title": i.get("title"), "show": i.get("show"),
            "season": i.get("season"), "episode": i.get("episode"), "special": i.get("special"),
            "airdate": i.get("airdate"), "thumb": i.get("image") or i.get("poster"), "status": st,
            "state": i.get("state"), "progress": i.get("progress"), "note": i.get("note"),
            "reason": i.get("reason"), "detail": i.get("detail"), "fetched": i.get("fetched", False),
            "ref": ref, "show_id": i.get("show_id"), "queue_reason": i.get("queue_reason"),
            "queue_text": i.get("queue_text"), "retries": i.get("retries") or 0, "stalled_hours": i.get("stalled_hours") or 0,
            "release": i.get("release")}


def _lib_item(obj, reason, detail, included=True):
    j = engine.item_json(obj, reason, detail)
    return {"kind": "lib", "key": j["ratingKey"], "type": j["type"], "title": j["title"], "show": j["show"],
            "season": j["season"], "episode": j["episode"], "year": j["year"], "airdate": j["aired"],
            "thumb": j["thumb"], "status": "in_library", "reason": reason, "detail": detail,
            "ref": engine.item_ref(obj), "included": included}


def _ref_key(ref):
    return engine.ref_key(ref) if ref else None


def preview(draft, server):
    """Items for an unsaved draft: online matches for named shows + library matches (movies, or whole library)."""
    items, errors = [], []
    if draft.get("wishlist_shows") or draft.get("wish_movies"):
        found, errors = wishlist.collect(draft, server)
        for d in found:
            it = _wish_item(d)
            if it["unverified"] and not d.get("plex"):
                continue  # can't grab a movie we couldn't verify, and it isn't in Plex
            it["checked"] = True
            it["_raw"] = d
            items.append(it)
    tmp = {k: v for k, v in draft.items() if k != "id"}
    need_library = draft.get("scope") == "library" or draft.get("include_movies")
    if need_library and (draft.get("keywords") or draft.get("months")):
        m = engine.compute_matches(tmp, server)
        have = {_ref_key(i["ref"]) for i in items if i.get("ref")}
        for obj, reason, detail in m.included:
            li = _lib_item(obj, reason, detail)
            if _ref_key(li["ref"]) not in have:
                li["checked"] = True
                items.append(li)
    return items, errors


def summarize(items):
    inc = [i for i in items if i.get("checked", i.get("included", True))]
    return {"total": len(items), "in_library": sum(1 for i in inc if i["status"] == "in_library"),
            "to_grab": sum(1 for i in inc if i["status"] in ("missing", "new")),
            "in_progress": sum(1 for i in inc if i["status"] in ("grabbing", "downloading", "arriving")),
            "not_found": sum(1 for i in inc if i["status"] == "not_found"),
            "episodes": sum(1 for i in inc if i["type"] == "episode"), "movies": sum(1 for i in inc if i["type"] == "movie")}


def create(draft, unchecked):
    """Save a reviewed draft as a rule, seed its items, and build it in Plex."""
    unchecked = set(unchecked or [])
    server = engine.plex()
    items, _ = preview(draft, server)
    excl = [i["ref"] for i in items if i["key"] in unchecked and i["status"] == "in_library" and i.get("ref")]
    rule = store.add_rule({**{k: v for k, v in draft.items() if k in store.RULE_DEFAULTS}, "exclude": excl})
    found = [i["_raw"] for i in items if i["kind"] == "wish" and i.get("_raw")]
    wishlist.seed(rule["id"], found, unchecked)
    event = engine.run_rule(rule["id"], trigger="manual")
    return store.get_rule(rule["id"]), event


def rule_items(rule, server):
    """Everything in a saved rule's playlist, plus what's still on its way."""
    items = []
    excluded = {engine.ref_key(r) for r in rule.get("exclude", [])}
    wish = wishlist.items_for(rule["id"])
    for i in wish:
        st = WISH_STATUS.get(i["state"], "missing")
        it = _wish_item(i, st)
        it["checked"] = st != "skipped" and not (st == "in_library" and i.get("plex") and engine.ref_key(i["plex"]) in excluded)
        if st == "in_library" and not it["checked"]:
            it["status"] = "in_library"
        items.append(it)
    have = {engine.ref_key(i["plex"]) for i in wish if i.get("plex")}
    try:
        m = engine.compute_matches(rule, server)
        for obj, reason, detail in m.included:
            if reason == "wishlist":
                continue
            li = _lib_item(obj, reason, detail)
            if _ref_key(li["ref"]) not in have:
                li["checked"] = True
                items.append(li)
        for obj, reason, detail in m.excluded:
            li = _lib_item(obj, reason, detail, included=False)
            if _ref_key(li["ref"]) not in have:
                li["checked"] = False
                items.append(li)
    except Exception as e:  # noqa: BLE001
        engine.log.warning("library preview failed: %s", e)
    return items


def toggle(rule, kind, key, on):
    """Check/uncheck one item of a saved rule."""
    if kind == "lib":
        obj = engine.plex().fetchItem(int(key))
        ref = engine.item_ref(obj)
        _set_excluded(rule, ref, not on)
        return
    w = store.load_wishlist()
    it = w["rules"].get(rule["id"], {}).get(key)
    if not it:
        return
    if it["state"] == "available" and it.get("plex"):
        _set_excluded(rule, it["plex"], not on)
    elif on:
        wishlist.act(rule, [key], "get")
    else:
        wishlist.act(rule, [key], "skip")


def _set_excluded(rule, ref, excluded):
    k = engine.ref_key(ref)
    ex = [r for r in rule.get("exclude", []) if engine.ref_key(r) != k]
    extra = rule.get("extra", [])
    if excluded:
        ex.append(ref)
        extra = [r for r in extra if engine.ref_key(r) != k]
    store.update_rule(rule["id"], {"exclude": ex, "extra": extra})


def preset_plan(preset_id):
    p = next((x for x in PRESETS if x["id"] == preset_id), None)
    if not p:
        return None
    r = p["rule"]
    return {"intent": "playlist", "title": r.get("playlist_title", p["label"]), "shows": [], "scope": "library",
            "keywords": r.get("keywords", []), "exclude_words": r.get("exclude_words", []),
            "months": r.get("months", []), "include_movies": r.get("include_movies", False),
            "season": {"start": r["season"]["start"], "end": r["season"]["end"]} if r.get("season") else {},
            "answer": f"{p['label']} preset: matches episodes and movies in your library."}


def sonarr_ready():
    return sonarr.configured()


def merge(rule, draft, unchecked):
    """Add newly found items from an 'add more' prompt to a saved rule."""
    unchecked = set(unchecked or [])
    server = engine.plex()
    current = {i["key"] for i in rule_items(rule, server)}
    items, _ = preview(draft, server)
    new = [i for i in items if i["key"] not in current]
    changes = {k: draft[k] for k in ("wishlist_shows", "wish_movies", "keywords", "exclude_words", "scope", "include_movies",
                                     "story_order") if k in draft}
    excl = rule.get("exclude", []) + [i["ref"] for i in new if i["key"] in unchecked and i["status"] == "in_library" and i.get("ref")]
    changes["exclude"] = excl
    store.update_rule(rule["id"], changes)
    found = [i["_raw"] for i in new if i["kind"] == "wish" and i.get("_raw")]
    wishlist.seed(rule["id"], found, unchecked)
    return engine.run_rule(rule["id"], trigger="manual")


def new_items_for(rule, draft, server):
    current = {i["key"] for i in rule_items(rule, server)}
    items, errors = preview(draft, server)
    return [i for i in items if i["key"] not in current], errors


def public(items):
    return [{k: v for k, v in i.items() if k != "_raw"} for i in items]
