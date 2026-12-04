"""Playlistarr web app — Flask routes and scheduler."""
import json
import logging
import os
import threading
from datetime import datetime, timezone

import requests
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from flask import Flask, Response, abort, jsonify, request, send_file, send_from_directory

from . import drafts, engine, libcache, movies, nlp, notify, sonarr, store, tvmaze, updates, wishlist
from .presets import PRESETS

VERSION = updates.APP_VERSION
BUILD = updates.BUILD
APP_PASSWORD = os.environ.get("APP_PASSWORD", "")
HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
ICONS = os.path.join(STATIC, "icons")

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"),
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("playlistarr")
logging.getLogger("apscheduler").setLevel(logging.WARNING)

app = Flask(__name__, static_folder=STATIC, static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = 12 * 1024 * 1024
scheduler = BackgroundScheduler()


# ── Scheduler ──────────────────────────────────────────────────────
def reschedule():
    for job in scheduler.get_jobs():
        if job.id not in ("housekeeping", "wishlist"):
            job.remove()
    for r in store.load_rules():
        if r.get("schedule_enabled") and r.get("cron"):
            try:
                scheduler.add_job(engine.run_rule, CronTrigger.from_crontab(r["cron"]),
                                  args=[r["id"], "schedule"], id=r["id"], replace_existing=True,
                                  misfire_grace_time=3600, coalesce=True)
            except ValueError as e:
                log.warning("bad cron for %s: %s", r["name"], e)


def next_runs():
    return {j.id: j.next_run_time.isoformat() if j.next_run_time else None
            for j in scheduler.get_jobs()}


# ── Auth & errors ──────────────────────────────────────────────────
@app.before_request
def basic_auth():
    if not APP_PASSWORD or request.path in ("/site.webmanifest", "/sw.js") or request.path.startswith("/icons/"):
        return None
    auth = request.authorization
    if auth and auth.password == APP_PASSWORD:
        return None
    return Response("Login required", 401, {"WWW-Authenticate": 'Basic realm="Playlistarr"'})


@app.errorhandler(Exception)
def handle_error(e):
    code = getattr(e, "code", 500)
    if not isinstance(code, int):
        code = 500
    if code == 500:
        log.exception("request failed")
    msg = getattr(e, "description", None) or str(e)
    return jsonify(error=msg), code


def body():
    return request.get_json(force=True, silent=True) or {}


def need_rule(rule_id):
    r = store.get_rule(rule_id)
    if r is None:
        abort(404, "Rule not found")
    return r


# ── Static & icons ─────────────────────────────────────────────────
ASSET_V = BUILD if BUILD not in ("dev", "") else str(int(datetime.now().timestamp()))


@app.get("/")
def index():
    with open(os.path.join(STATIC, "index.html")) as f:
        html = f.read().replace("__V__", ASSET_V)
    return Response(html, mimetype="text/html", headers={"Cache-Control": "no-cache"})


@app.get("/sw.js")
def service_worker():
    resp = send_from_directory(STATIC, "sw.js", mimetype="application/javascript", max_age=0)
    resp.headers["Cache-Control"] = "no-cache"
    resp.headers["Service-Worker-Allowed"] = "/"
    return resp


@app.after_request
def cache_headers(resp):
    if request.path.startswith("/static/"):
        resp.headers["Cache-Control"] = ("public, max-age=31536000, immutable"
                                         if request.args.get("v") == ASSET_V else "no-cache")
    return resp


@app.get("/favicon.ico")
def favicon():
    return send_from_directory(ICONS, "favicon.ico")


@app.get("/site.webmanifest")
def manifest():
    return send_from_directory(ICONS, "site.webmanifest", mimetype="application/manifest+json")


@app.get("/icons/<path:name>")
def icons(name):
    return send_from_directory(ICONS, name)


# ── Status ─────────────────────────────────────────────────────────
@app.get("/api/status")
def status():
    try:
        p = engine.plex()
        secs = engine.media_sections(p)
        return jsonify(ok=True, server=p.friendlyName, version=VERSION, build=BUILD,
                       sonarr=sonarr.configured(), claude=bool(nlp.api_key()),
                       radarr=movies.radarr_configured(), tmdb=bool(movies.tmdb_key()),
                       libraries=[{"title": s.title, "type": s.type} for s in secs])
    except Exception as e:  # noqa: BLE001
        engine.reset_connection()
        return jsonify(ok=False, error=str(e), plex_url=engine.PLEX_URL, version=VERSION)


@app.get("/api/thumb")
def thumb():
    path = request.args.get("path", "")
    if not path.startswith(("/library/", "/playlists/")):
        abort(400, "bad path")
    try:
        url = engine.plex().transcodeImage(path, height=240, width=160)
        r = requests.get(url, timeout=15)
    except Exception:  # noqa: BLE001
        return Response(status=404)
    return Response(r.content, r.status_code,
                    {"Content-Type": r.headers.get("Content-Type", "image/jpeg"),
                     "Cache-Control": "max-age=86400"})


@app.get("/api/users")
def users():
    try:
        return jsonify(ok=True, users=engine.plex_users())
    except Exception as e:  # noqa: BLE001
        return jsonify(ok=False, users=[], error=str(e))


# ── Rules ──────────────────────────────────────────────────────────
EDITABLE = {"name", "playlist_title", "output", "description", "include_episodes", "include_movies",
            "libraries", "only_shows", "keywords", "exclude_words", "fields", "months", "month_mode",
            "unwatched_only", "sort", "interleave_every", "limit_mode", "limit_value", "limit_pick",
            "include_owner", "users", "write_label", "extra", "exclude", "schedule_enabled", "cron",
            "season", "wishlist_shows", "wish_ask", "wish_auto", "wish_after", "wish_packs", "scope",
            "wish_movies", "story_order"}


def clean(b):
    out = {k: v for k, v in b.items() if k in EDITABLE}
    if out.get("schedule_enabled") and out.get("cron"):
        try:
            CronTrigger.from_crontab(out["cron"])
        except ValueError as e:
            abort(400, f"Invalid cron: {e}")
    if "playlist_title" in out and not str(out["playlist_title"]).strip():
        abort(400, "Playlist title is required")
    season = out.get("season")
    if season and season.get("enabled"):
        try:
            for k in ("start", "end"):
                mo, d = engine._md(season[k])
                datetime(2024, mo, d)
        except Exception:  # noqa: BLE001
            abort(400, "Season dates must look like MM-DD, e.g. 11-15")
    return out


@app.get("/api/presets")
def presets():
    return jsonify([{"id": p["id"], "label": p["label"], "emoji": p["emoji"]} for p in PRESETS])


@app.get("/api/rules")
def list_rules():
    nr = next_runs()
    return jsonify([{**r, "next_run": nr.get(r["id"]), "in_season": engine.in_season(r),
                     "wish_counts": wishlist.counts(r["id"]) if r.get("wishlist_shows") else None}
                    for r in store.load_rules()])


@app.post("/api/rules")
def create_rule():
    b = body()
    preset = next((p for p in PRESETS if p["id"] == b.get("preset")), None)
    base = json.loads(json.dumps(preset["rule"])) if preset else {}
    rule = store.add_rule({**base, **clean(b.get("rule") or {})})
    reschedule()
    return jsonify(rule), 201


@app.put("/api/rules/<rule_id>")
def put_rule(rule_id):
    old = need_rule(rule_id)
    changes = clean(body())
    if "description" in changes and changes["description"] != old.get("description"):
        changes["meta_dirty"] = True
    rule = store.update_rule(rule_id, changes)
    reschedule()
    if request.args.get("sync", "1") == "1":
        request_sync(rule_id)
    return jsonify(rule)


@app.delete("/api/rules/<rule_id>")
def delete_rule(rule_id):
    r = need_rule(rule_id)
    if r.get("poster"):
        try:
            os.remove(os.path.join(store.POSTER_DIR, r["poster"]))
        except OSError:
            pass
    store.delete_rule(rule_id)
    wishlist.forget_rule(rule_id)
    reschedule()
    return jsonify(ok=True)


@app.post("/api/rules/<rule_id>/duplicate")
def duplicate_rule(rule_id):
    r = need_rule(rule_id)
    copy = {k: v for k, v in r.items() if k in EDITABLE}
    copy["name"] = r["name"] + " (copy)"
    copy["playlist_title"] = r["playlist_title"] + " (copy)"
    rule = store.add_rule(copy)
    reschedule()
    return jsonify(rule), 201


@app.post("/api/rules/<rule_id>/preview")
def preview(rule_id):
    rule = need_rule(rule_id)
    targets = engine.targets_for(rule)
    uid, who = (targets[0] if targets else (None, "You"))
    if rule.get("output") == "collection":
        uid, who = None, "Library"
    server = engine.user_server(uid)
    m = engine.compute_matches(rule, server)
    d = engine.diff(rule, server, m.included)
    total_ms = sum(getattr(t[0], "duration", 0) or 0 for t in m.included)
    return jsonify(
        included=[engine.item_json(*t) for t in m.included],
        excluded=[engine.item_json(*t) for t in m.excluded],
        missing=[engine.ref_label(r) for r in m.missing],
        warnings=m.warnings, trimmed=m.trimmed, diff=d, preview_for=who,
        targets=[n for _, n in targets] if rule.get("output") != "collection" else ["Library"],
        in_season=engine.in_season(rule), total_minutes=round(total_ms / 60000))


@app.post("/api/rules/<rule_id>/toggle")
def toggle(rule_id):
    """Body: {ratingKey, action: exclude|include|add|remove_extra}"""
    b = body()
    rule = need_rule(rule_id)
    obj = engine.plex().fetchItem(int(b["ratingKey"]))
    ref = engine.item_ref(obj)
    k = engine.ref_key(ref)
    extra, exclude = list(rule["extra"]), list(rule["exclude"])
    strip = lambda lst: [r for r in lst if engine.ref_key(r) != k]  # noqa: E731
    action = b.get("action")
    if action == "exclude":
        extra, exclude = strip(extra), strip(exclude) + [ref]
    elif action == "include":
        exclude = strip(exclude)
    elif action == "add":
        exclude, extra = strip(exclude), strip(extra) + [ref]
    elif action == "remove_extra":
        extra = strip(extra)
    else:
        abort(400, "bad action")
    out = store.update_rule(rule_id, {"extra": extra, "exclude": exclude})
    if b.get("sync", True):
        request_sync(rule_id)
    return jsonify(out)


@app.post("/api/rules/<rule_id>/apply")
def apply(rule_id):
    need_rule(rule_id)
    return jsonify(engine.run_rule(rule_id, trigger="manual"))


@app.post("/api/rules/<rule_id>/poster")
def upload_poster(rule_id):
    rule = need_rule(rule_id)
    f = request.files.get("file")
    if not f or not f.filename:
        abort(400, "No file")
    ext = os.path.splitext(f.filename)[1].lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        abort(400, "Poster must be PNG, JPG or WebP")
    os.makedirs(store.POSTER_DIR, exist_ok=True)
    if rule.get("poster"):
        try:
            os.remove(os.path.join(store.POSTER_DIR, rule["poster"]))
        except OSError:
            pass
    name = f"{rule_id}{ext}"
    f.save(os.path.join(store.POSTER_DIR, name))
    return jsonify(store.update_rule(rule_id, {"poster": name, "meta_dirty": True}))


@app.get("/api/rules/<rule_id>/poster")
def get_poster(rule_id):
    rule = need_rule(rule_id)
    if not rule.get("poster"):
        abort(404, "No poster")
    return send_file(os.path.join(store.POSTER_DIR, rule["poster"]), max_age=0)


@app.delete("/api/rules/<rule_id>/poster")
def delete_poster(rule_id):
    rule = need_rule(rule_id)
    if rule.get("poster"):
        try:
            os.remove(os.path.join(store.POSTER_DIR, rule["poster"]))
        except OSError:
            pass
    return jsonify(store.update_rule(rule_id, {"poster": None}))


@app.get("/api/rules/export")
def export_rules():
    data = [{k: v for k, v in r.items() if k in EDITABLE} for r in store.load_rules()]
    stamp = datetime.now().strftime("%Y%m%d")
    return Response(json.dumps({"playlistarr": VERSION, "rules": data}, indent=2),
                    mimetype="application/json",
                    headers={"Content-Disposition": f'attachment; filename="playlistarr-rules-{stamp}.json"'})


@app.post("/api/rules/import")
def import_rules():
    b = body()
    rules = b.get("rules") if isinstance(b, dict) else b
    if not isinstance(rules, list):
        abort(400, "Expected a Playlistarr export file")
    added = [store.add_rule({k: v for k, v in r.items() if k in EDITABLE})
             for r in rules if isinstance(r, dict)]
    reschedule()
    return jsonify(imported=len(added))


# ── Browsing ───────────────────────────────────────────────────────
@app.get("/api/search")
def search():
    q = request.args.get("q", "").strip()
    if len(q) < 2:
        return jsonify(shows=[], items=[])
    shows, items = [], []
    for s in engine.media_sections(engine.plex()):
        if s.type == "show":
            shows += [{"ratingKey": str(x.ratingKey), "title": x.title, "year": x.year,
                       "thumb": x.thumb, "library": s.title}
                      for x in s.search(title=q, libtype="show", maxresults=20)]
            items += [engine.item_json(e) for e in s.search(title=q, libtype="episode", maxresults=40)]
        else:
            items += [engine.item_json(m) for m in s.search(title=q, libtype="movie", maxresults=30)]
    return jsonify(shows=shows[:20], items=items[:80])


@app.get("/api/shows/<int:key>/episodes")
def show_episodes(key):
    show = engine.plex().fetchItem(key)
    return jsonify(title=show.title, episodes=[engine.item_json(e) for e in show.episodes()])


# ── Playlists (any user) ───────────────────────────────────────────
def srv():
    return engine.user_server(request.args.get("user") or None)


def get_playlist(key):
    pl = srv().fetchItem(key)
    if getattr(pl, "TYPE", None) != "playlist":
        abort(404, "Not a playlist")
    return pl


def editable(pl):
    if pl.smart:
        abort(400, "Smart playlists are read-only")


@app.get("/api/playlists")
def playlists():
    managed = {r["playlist_title"]: r["name"] for r in store.load_rules() if r.get("output") != "collection"}
    return jsonify([{"ratingKey": str(p.ratingKey), "title": p.title, "smart": bool(p.smart),
                     "count": p.leafCount, "duration": p.duration, "rule": managed.get(p.title)}
                    for p in srv().playlists(playlistType="video")])


def playlist_json(pl):
    return jsonify(title=pl.title, smart=bool(pl.smart),
                   items=[engine.item_json(i) for i in pl.items()])


@app.get("/api/playlists/<int:key>")
def playlist_items(key):
    return playlist_json(get_playlist(key))


@app.post("/api/playlists/<int:key>/remove")
def playlist_remove(key):
    pl = get_playlist(key)
    editable(pl)
    keys = {str(k) for k in body().get("ratingKeys", [])}
    pl.removeItems([i for i in pl.items() if str(i.ratingKey) in keys])
    return playlist_json(get_playlist(key))


@app.post("/api/playlists/<int:key>/add")
def playlist_add(key):
    pl = get_playlist(key)
    editable(pl)
    s = srv()
    pl.addItems([s.fetchItem(int(k)) for k in body().get("ratingKeys", [])])
    return playlist_json(get_playlist(key))


@app.post("/api/playlists/<int:key>/move")
def playlist_move(key):
    pl = get_playlist(key)
    editable(pl)
    b = body()
    items = {str(i.ratingKey): i for i in pl.items()}
    item = items.get(str(b.get("ratingKey")))
    if item is None:
        abort(404, "Item not in playlist")
    after = items.get(str(b.get("afterRatingKey"))) if b.get("afterRatingKey") else None
    pl.moveItem(item, after=after)
    return playlist_json(get_playlist(key))


@app.post("/api/playlists/<int:key>/rename")
def playlist_rename(key):
    pl = get_playlist(key)
    title = (body().get("title") or "").strip()
    if not title:
        abort(400, "Title required")
    pl.editTitle(title)
    return jsonify(ok=True)


@app.delete("/api/playlists/<int:key>")
def playlist_delete(key):
    get_playlist(key).delete()
    return jsonify(ok=True)


# ── History & settings ─────────────────────────────────────────────
@app.get("/api/history")
def history():
    return jsonify(store.load_history())


@app.delete("/api/history")
def clear_history():
    store.clear_history()
    return jsonify(ok=True)


def public_settings():
    s = dict(store.load_settings())
    s["sonarr_has_key"] = bool(s.get("sonarr_api_key") or os.environ.get("SONARR_API_KEY"))
    s["sonarr_api_key"] = ""
    s["sonarr_env"] = bool(os.environ.get("SONARR_URL"))
    s["radarr_has_key"] = bool(s.get("radarr_api_key") or os.environ.get("RADARR_API_KEY"))
    s["radarr_api_key"] = ""
    s["radarr_env"] = bool(os.environ.get("RADARR_URL"))
    if os.environ.get("RADARR_URL"):
        s["radarr_url"] = os.environ["RADARR_URL"]
    s["tmdb_has_key"] = bool(s.get("tmdb_api_key") or os.environ.get("TMDB_API_KEY"))
    s["tmdb_env"] = bool(os.environ.get("TMDB_API_KEY"))
    s["tmdb_api_key"] = ""
    s["anthropic_has_key"] = bool(s.get("anthropic_api_key") or os.environ.get("ANTHROPIC_API_KEY"))
    s["anthropic_env"] = bool(os.environ.get("ANTHROPIC_API_KEY"))
    s["anthropic_api_key"] = ""
    s["anthropic_default_model"] = nlp.DEFAULT_MODEL
    if os.environ.get("SONARR_URL"):
        s["sonarr_url"] = os.environ["SONARR_URL"]
    return s


@app.get("/api/settings")
def get_settings():
    return jsonify(settings=public_settings(), version=VERSION, build=BUILD,
                   plex_url=engine.PLEX_URL, password=bool(APP_PASSWORD))


@app.put("/api/settings")
def put_settings():
    b = body()
    for k in ("sonarr_api_key", "anthropic_api_key", "radarr_api_key", "tmdb_api_key"):
        if not b.get(k):
            b.pop(k, None)   # blank = keep the saved key
        elif b[k] == "__clear__":
            b[k] = ""
    store.save_settings(b)
    return jsonify(settings=public_settings())


@app.post("/api/settings/test")
def test_alert():
    s = {**store.load_settings(), **{k: v for k, v in body().items() if k in store.SETTINGS_DEFAULTS}}
    event = {"rule": "Test alert", "rule_id": "test", "playlist": "Playlistarr", "trigger": "test",
             "at": datetime.now(timezone.utc).isoformat(), "ok": True, "changed": True,
             "targets": [{"user": "You", "action": "updated", "count": 12, "added": 2, "removed": 1}],
             "added_titles": ["Example Show S01E10 – A Very Special Episode", "Example Movie (2003)"],
             "removed_titles": ["Another Show S02E05 – Not Festive"]}
    res = notify.send(s, event, force=True)
    if not res:
        abort(400, "No alert URLs set")
    return jsonify(results=[{"channel": c, "ok": o, "error": e} for c, o, e in res])


# ── Automatic sync to Plex ─────────────────────────────────────────
_sync_lock = threading.Lock()
SYNC = {}


def request_sync(rule_id):
    """Sync a rule's playlist to Plex in the background; repeated requests while syncing are coalesced."""
    with _sync_lock:
        st = SYNC.setdefault(rule_id, {"state": "idle"})
        if st["state"] == "syncing":
            st["again"] = True
            return st
        st.update(state="syncing", again=False, error=None)
    if os.environ.get("PLAYLISTARR_SYNC_INLINE"):  # tests: sync before returning
        _do_sync(rule_id)
    else:
        threading.Thread(target=_do_sync, args=(rule_id,), daemon=True).start()
    return SYNC[rule_id]


def _do_sync(rule_id):
    while True:
        err = None
        try:
            if store.get_rule(rule_id) is None:
                err = "Rule deleted"
            else:
                ev = engine.run_rule(rule_id, trigger="edit", scan=False, record=False)
                errs = [t["error"] for t in ev["targets"] if t.get("error")]
                err = "; ".join(errs) or None
        except Exception as e:  # noqa: BLE001
            log.exception("sync failed")
            err = str(e)
        with _sync_lock:
            st = SYNC[rule_id]
            if st.get("again"):
                st["again"] = False
                continue
            st.update(state="error" if err else "ok", error=err, at=datetime.now(timezone.utc).isoformat())
            return


def sync_status(rule_id, with_pending=True):
    with _sync_lock:
        st = dict(SYNC.get(rule_id) or {"state": "idle"})
    rule = store.get_rule(rule_id)
    if rule is None:
        abort(404, "Rule not found")
    if not st.get("at") and (rule.get("last_run") or {}).get("at"):
        st["at"] = rule["last_run"]["at"]
    if with_pending and st["state"] != "syncing":
        try:
            targets = engine.targets_for(rule)
            uid = targets[0][0] if targets else None
            server = engine.user_server(uid)
            m = engine.compute_matches(rule, server)
            d = engine.diff(rule, server, m.included)
            st["pending"] = (len(d["added"]) + len(d["removed"]) + (1 if d["reordered"] else 0)) if d["exists"] else (
                len(m.included))
            st["exists"] = d["exists"]
        except Exception as e:  # noqa: BLE001
            st["pending"] = None
            st["check_error"] = str(e)
    return st


@app.get("/api/rules/<rule_id>/sync")
def get_sync(rule_id):
    st = sync_status(rule_id, request.args.get("pending", "1") == "1")
    st["library_at"] = libcache.status()["newest_at"]
    return jsonify(st)


@app.post("/api/rules/<rule_id>/sync")
def post_sync(rule_id):
    need_rule(rule_id)
    request_sync(rule_id)
    return jsonify(sync_status(rule_id, with_pending=False))


# ── Ask (natural language) & drafts ────────────────────────────────
def _verify_suggestions(plan, draft, server):
    out = []
    for sug in (plan.get("suggested_shows") or [])[:6]:
        r = nlp.resolve_show(sug.get("title", ""))
        m = r.get("match")
        if not m:
            continue
        tmp = {**draft, "wishlist_shows": [{"id": m["id"], "title": m["title"], "year": m.get("year"),
                                            "tvdb_id": m.get("tvdb_id"), "poster": m.get("poster")}]}
        try:
            found, _ = wishlist.collect(tmp, server)
        except Exception:  # noqa: BLE001
            found = []
        if found:
            out.append({"show": m, "why": sug.get("why", ""), "matches": len(found),
                        "in_library": sum(1 for f in found if f.get("plex")),
                        "examples": [f["title"] for f in found[:3]]})
    return out


@app.post("/api/ask")
def ask():
    b = body()
    prompt = (b.get("prompt") or "").strip()
    if not prompt:
        abort(400, "Type what you'd like to watch")
    server = engine.plex()
    base = store.get_rule(b["rule_id"]) if b.get("rule_id") else None
    try:
        titles = drafts.library_titles(server)
    except Exception:  # noqa: BLE001
        titles = []
    plan, source, err = nlp.interpret(prompt, titles, base)
    draft, resolved = drafts.build_draft(plan, base)
    if base:
        items, errors = drafts.new_items_for(base, draft, server)
    else:
        items, errors = drafts.preview(draft, server)
    suggestions = _verify_suggestions(plan, draft, server) if plan.get("intent") == "question" else []
    return jsonify(intent=plan.get("intent", "playlist"), answer=plan.get("answer", ""), source=source,
                   claude_error=err, usage=plan.get("_usage"), draft=draft, items=drafts.public(items),
                   summary=drafts.summarize(items), resolved=resolved, errors=errors, suggestions=suggestions,
                   sonarr=sonarr.configured(), radarr=movies.radarr_configured())


@app.post("/api/draft/preview")
def draft_preview():
    b = body()
    draft = b.get("draft") or {}
    server = engine.plex()
    if b.get("rule_id"):
        rule = need_rule(b["rule_id"])
        items, errors = drafts.new_items_for(rule, draft, server)
    else:
        items, errors = drafts.preview(draft, server)
    return jsonify(items=drafts.public(items), summary=drafts.summarize(items), errors=errors, sonarr=sonarr.configured(),
                   radarr=movies.radarr_configured())


@app.post("/api/draft/preset")
def draft_preset():
    plan = drafts.preset_plan(body().get("preset"))
    if not plan:
        abort(404, "Unknown preset")
    draft, _ = drafts.build_draft(plan)
    items, errors = drafts.preview(draft, engine.plex())
    return jsonify(intent="playlist", answer=plan["answer"], source="preset", draft=draft, items=drafts.public(items),
                   summary=drafts.summarize(items), resolved=[], errors=errors, suggestions=[],
                   sonarr=sonarr.configured(), radarr=movies.radarr_configured())


@app.post("/api/drafts/create")
def draft_create():
    b = body()
    draft = {k: v for k, v in (b.get("draft") or {}).items() if k in EDITABLE}
    if not (draft.get("playlist_title") or "").strip():
        abort(400, "Give the playlist a name")
    draft["name"] = draft.get("name") or draft["playlist_title"]
    clean(draft)  # validates cron / season / title
    rule, event = drafts.create(draft, b.get("unchecked") or [])
    reschedule()
    return jsonify(rule=rule, event=event), 201


@app.get("/api/rules/<rule_id>/items")
def rule_items(rule_id):
    rule = need_rule(rule_id)
    items = drafts.rule_items(rule, engine.plex())
    return jsonify(items=items, summary=drafts.summarize(items), sonarr=sonarr.configured(), radarr=movies.radarr_configured(),
                   library_at=libcache.status()["newest_at"])


@app.post("/api/rules/<rule_id>/items/toggle")
def rule_item_toggle(rule_id):
    rule = need_rule(rule_id)
    b = body()
    try:
        drafts.toggle(rule, b.get("kind"), str(b.get("key")), bool(b.get("on")))
    except sonarr.SonarrError as e:
        abort(502, str(e))
    request_sync(rule_id)
    items = drafts.rule_items(store.get_rule(rule_id), engine.plex())
    return jsonify(items=items, summary=drafts.summarize(items))


@app.post("/api/rules/<rule_id>/merge")
def rule_merge(rule_id):
    rule = need_rule(rule_id)
    b = body()
    event = drafts.merge(rule, b.get("draft") or {}, b.get("unchecked") or [])
    return jsonify(event=event, rule=store.get_rule(rule_id))


# ── Sonarr, TVmaze & wishlist ──────────────────────────────────────
@app.post("/api/sonarr/test")
def sonarr_test():
    b = body()
    url, key = sonarr.config()
    url = (b.get("url") or url or "").rstrip("/")
    key = b.get("key") or key
    try:
        son = sonarr.Sonarr(url, key)
        st = son.status()
        return jsonify(ok=True, version=st.get("version"), profiles=son.profiles(), roots=son.root_folders())
    except sonarr.SonarrError as e:
        return jsonify(ok=False, error=str(e))


@app.post("/api/radarr/test")
def radarr_test():
    b = body()
    url, key = movies.radarr_config()
    url = (b.get("url") or url or "").rstrip("/")
    key = b.get("key") or key
    try:
        rad = movies.Radarr(url, key)
        st = rad.status()
        return jsonify(ok=True, version=st.get("version"), profiles=rad.profiles(), roots=rad.root_folders())
    except movies.RadarrError as e:
        return jsonify(ok=False, error=str(e))


@app.get("/api/movies/search")
def movie_search():
    q = request.args.get("q", "").strip()
    if len(q) < 2:
        return jsonify([])
    try:
        return jsonify(movies.search(q))
    except Exception as e:  # noqa: BLE001
        abort(502, f"Movie search failed: {e}")


@app.get("/api/tvmaze/search")
def tvmaze_search():
    q = request.args.get("q", "").strip()
    if len(q) < 2:
        return jsonify([])
    try:
        return jsonify(tvmaze.search(q))
    except Exception as e:  # noqa: BLE001
        abort(502, f"TVmaze search failed: {e}")


@app.get("/api/rules/<rule_id>/wishlist")
def rule_wishlist(rule_id):
    need_rule(rule_id)
    return jsonify(items=wishlist.items_for(rule_id), counts=wishlist.counts(rule_id),
                   sonarr=sonarr.configured())


@app.post("/api/rules/<rule_id>/wishlist/scan")
def rule_wishlist_scan(rule_id):
    rule = need_rule(rule_id)
    summary = wishlist.scan(rule, engine.plex())
    return jsonify(summary=summary, items=wishlist.items_for(rule_id), counts=wishlist.counts(rule_id),
                   sonarr=sonarr.configured())


@app.post("/api/rules/<rule_id>/wishlist/act")
def rule_wishlist_act(rule_id):
    rule = need_rule(rule_id)
    b = body()
    if b.get("action") not in ("approve", "get", "retry", "skip", "unskip", "delete_file", "another", "cancel"):
        abort(400, "bad action")
    try:
        started = wishlist.act(rule, b.get("keys") or [], b["action"])
    except (sonarr.SonarrError, movies.RadarrError) as e:
        abort(502, str(e))
    return jsonify(started=started, items=wishlist.items_for(rule_id), counts=wishlist.counts(rule_id))


@app.get("/api/wishlist")
def all_wishlist():
    out = []
    for r in store.load_rules():
        if r.get("wishlist_shows"):
            out.append({"rule_id": r["id"], "rule": r["name"], "playlist": r["playlist_title"],
                        "items": wishlist.items_for(r["id"]), "counts": wishlist.counts(r["id"])})
    return jsonify(rules=out, counts=wishlist.counts(), sonarr=sonarr.configured())


@app.post("/api/wishlist/refresh")
def wishlist_refresh():
    gained = refresh_job()
    return jsonify(gained=sorted(gained), counts=wishlist.counts())


def refresh_job():
    try:
        gained = wishlist.refresh(engine.plex())
    except Exception:  # noqa: BLE001
        log.exception("wishlist refresh failed")
        return set()
    for rid in gained:
        try:
            engine.run_rule(rid, trigger="wishlist")
        except Exception:  # noqa: BLE001
            log.exception("rebuild after download failed")
    return gained


# ── Library snapshot (speed) ───────────────────────────────────────
_warm_lock = threading.Lock()


def warm_library():
    """Re-read every Plex library into the snapshot in the background, so views never wait on Plex."""
    if not _warm_lock.acquire(blocking=False):
        return
    try:
        p = engine.plex()
        libcache.warm(p, engine.media_sections(p))
        uids = {uid for r in store.load_rules() for uid, _ in engine.targets_for(r) if uid}
        for uid in uids:
            try:
                srv = engine.user_server(uid)
                libcache.warm(srv, engine.media_sections(srv))
            except Exception as e:  # noqa: BLE001
                log.info("warming library for user %s failed: %s", uid, e)
    except Exception as e:  # noqa: BLE001
        log.warning("library warm-up failed: %s", e)
    finally:
        _warm_lock.release()


@app.get("/api/library")
def library_status():
    return jsonify(libcache.status())


@app.post("/api/library/refresh")
def library_refresh():
    """'Refresh from Plex': re-read now (in the background) and serve fresh results once done."""
    libcache.invalidate()
    threading.Thread(target=warm_library, daemon=True).start()
    return jsonify(libcache.status())


@app.get("/api/update")
def update_check():
    return jsonify(updates.check(force=request.args.get("force") == "1"))


# ── Startup ────────────────────────────────────────────────────────
def start():
    if not store.rules_exist():
        christmas = next(p for p in PRESETS if p["id"] == "christmas")
        store.add_rule(json.loads(json.dumps(christmas["rule"])))
    scheduler.add_job(engine.housekeeping, CronTrigger(hour=3, minute=15), id="housekeeping",
                      replace_existing=True, misfire_grace_time=6 * 3600, coalesce=True)
    scheduler.add_job(refresh_job, "interval", minutes=10, id="wishlist", replace_existing=True,
                      coalesce=True, max_instances=1)
    if libcache.ENABLED and not os.environ.get("PLAYLISTARR_SYNC_INLINE"):
        scheduler.add_job(warm_library, "interval", minutes=int(os.environ.get("LIBRARY_REFRESH_MINUTES", "5") or 5),
                          id="library", replace_existing=True, coalesce=True, max_instances=1,
                          next_run_time=datetime.now())
    reschedule()
    if not scheduler.running:
        scheduler.start()
    log.info("Playlistarr %s (%s) started — Plex at %s", VERSION, BUILD, engine.PLEX_URL)


start()
