"""One list for a playlist: what you already have and what can be grabbed, for drafts and saved rules."""
import json

from . import engine, nlp, sonarr, store, wishlist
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
                titles += [x.title for x in s.search(libtype="show")]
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
    title = plan.get("title") or "New playlist"
    if plan.get("_basic") and len(resolved) == 1 and resolved[0]["match"]:
        title = title.replace(resolved[0]["query"], resolved[0]["match"]["title"], 1)
        title = title[0].upper() + title[1:]
    season = plan.get("season") or {}
    if base:
        d = json.loads(json.dumps(base))
        have = {s["id"] for s in d.get("wishlist_shows", [])}
        d["wishlist_shows"] += [s for s in shows if s["id"] not in have]
        d["keywords"] = sorted(set(d.get("keywords", [])) | set(plan.get("keywords", [])))
        d["exclude_words"] = sorted(set(d.get("exclude_words", [])) | set(plan.get("exclude_words", [])))
        if d["wishlist_shows"]:
            d["scope"] = d.get("scope") if d.get("scope") == "shows" else d.get("scope", "shows")
        if plan.get("include_movies"):
            d["include_movies"] = True
        return d, resolved
    d = json.loads(json.dumps(store.RULE_DEFAULTS))
    d.update({
        "name": title, "playlist_title": title,
        "scope": "shows" if shows and plan.get("scope") != "library" else "library",
        "wishlist_shows": shows,
        "keywords": [k.lower() for k in plan.get("keywords", []) if k.strip()],
        "exclude_words": [k.lower() for k in plan.get("exclude_words", []) if k.strip()],
        "months": [int(m) for m in plan.get("months", []) if 1 <= int(m) <= 12],
        "month_mode": "off",
        "fields": ["title", "summary"] + (["genre", "collection", "label"] if plan.get("scope") == "library" else []),
        "include_episodes": True,
        "include_movies": bool(plan.get("include_movies")),
        "sort": "show_airdate",
        "wish_ask": True, "wish_auto": False,
    })
    if season.get("start") and season.get("end"):
        d["season"] = {"enabled": True, "start": season["start"], "end": season["end"], "off_action": "delete"}
        d["schedule_enabled"] = True
        d["cron"] = "0 4 * * *"
    return d, resolved


# ── Unified items ──────────────────────────────────────────────────
def _wish_item(i, status=None):
    st = status or ("in_library" if i.get("plex") else "missing")
    ref = i.get("plex")
    return {"kind": "wish", "key": i["key"], "type": "episode", "title": i.get("title"), "show": i.get("show"),
            "season": i.get("season"), "episode": i.get("episode"), "special": i.get("special"),
            "airdate": i.get("airdate"), "thumb": i.get("image") or i.get("poster"), "status": st,
            "state": i.get("state"), "progress": i.get("progress"), "note": i.get("note"),
            "reason": i.get("reason"), "detail": i.get("detail"), "fetched": i.get("fetched", False),
            "ref": ref, "show_id": i.get("show_id")}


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
    if draft.get("scope") == "shows" and draft.get("wishlist_shows"):
        found, errors = wishlist.collect(draft, server)
        for d in found:
            it = _wish_item(d)
            it["checked"] = True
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
    found = []
    for i in items:
        if i["kind"] == "wish":
            d = {k: i.get(k) for k in ("key", "show", "show_id", "season", "episode", "title", "airdate", "reason",
                                       "detail", "special")}
            show = next((s for s in draft["wishlist_shows"] if s["id"] == i["show_id"]), {})
            d.update(tvdb_id=show.get("tvdb_id"), poster=show.get("poster"), image=i.get("thumb"), plex=i.get("ref"))
            found.append(d)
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
    changes = {k: draft[k] for k in ("wishlist_shows", "keywords", "exclude_words", "scope", "include_movies") if k in draft}
    excl = rule.get("exclude", []) + [i["ref"] for i in new if i["key"] in unchecked and i["status"] == "in_library" and i.get("ref")]
    changes["exclude"] = excl
    store.update_rule(rule["id"], changes)
    found = []
    for i in new:
        if i["kind"] == "wish":
            show = next((s for s in draft["wishlist_shows"] if s["id"] == i["show_id"]), {})
            found.append({**{k: i.get(k) for k in ("key", "show", "show_id", "season", "episode", "title", "airdate",
                                                    "reason", "detail", "special")},
                          "tvdb_id": show.get("tvdb_id"), "poster": show.get("poster"), "image": i.get("thumb"),
                          "plex": i.get("ref")})
    wishlist.seed(rule["id"], found, unchecked)
    return engine.run_rule(rule["id"], trigger="manual")


def new_items_for(rule, draft, server):
    current = {i["key"] for i in rule_items(rule, server)}
    items, errors = preview(draft, server)
    return [i for i in items if i["key"] not in current], errors
