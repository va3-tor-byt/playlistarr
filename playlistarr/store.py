"""JSON-file storage for rules, settings and run history."""
import json
import os
import threading
import uuid

DATA_DIR = os.environ.get("DATA_DIR", "/config")
RULES_FILE = os.path.join(DATA_DIR, "rules.json")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
HISTORY_FILE = os.path.join(DATA_DIR, "history.json")
WISHLIST_FILE = os.path.join(DATA_DIR, "wishlist.json")
POSTER_DIR = os.path.join(DATA_DIR, "posters")
HISTORY_MAX = 300

_lock = threading.RLock()

RULE_DEFAULTS = {
    "name": "New rule",
    "playlist_title": "New Playlist",
    "output": "playlist",            # playlist | collection
    "description": "",
    "poster": None,                  # filename in POSTER_DIR
    "include_episodes": True,
    "include_movies": False,
    "libraries": [],                 # empty = all TV + movie libraries
    "only_shows": [],
    "keywords": [],
    "exclude_words": [],
    "fields": ["title", "summary"],  # title summary genre collection label
    "months": [],                    # 1-12
    "month_mode": "off",             # off | and | or
    "unwatched_only": False,
    "sort": "show_airdate",          # show_airdate airdate movies_first episodes_first interleave random
    "interleave_every": 3,
    "limit_mode": "none",            # none | count | minutes
    "limit_value": 0,
    "limit_pick": "first",           # first | random
    "include_owner": True,
    "users": [],                     # Plex user ids (str)
    "write_label": "",               # label written back to matched items ("" = off)
    "extra": [],                     # refs: {type, show, season, episode, title} | {type, title, year}
    "exclude": [],
    "schedule_enabled": False,
    "cron": "0 4 * * *",
    "season": {"enabled": False, "start": "11-15", "end": "01-07", "off_action": "delete"},
    "last_run": None,
    "scope": "library",              # library = search what you own; shows = the named shows (owned or not)
    "wishlist_shows": [],            # [{id (tvmaze), title, year, tvdb_id, poster}]
    "wish_movies": [],               # [{tmdb_id, title, year, poster, release_date}]
    "story_order": [],               # [{type: show|movie, title, year}] for sort == "story"
    "wish_ask": True,                # new matches wait for approval
    "wish_auto": False,              # send to Sonarr without asking (when ask is off)
    "wish_after": "keep",            # keep | delete  (after the season)
    "wish_packs": False,             # season-pack fallback
    "labelled_keys": [],
    "labelled_label": "",
    "meta_dirty": False,
}

SETTINGS_DEFAULTS = {
    "discord_url": "",
    "ha_url": "",
    "webhook_url": "",
    "notify_on": "changes",          # changes | always | errors | never
    "notify_manual": False,
    "base_url": "",
    "sonarr_url": "",
    "sonarr_api_key": "",
    "sonarr_profile_id": None,
    "sonarr_root": "",
    "sonarr_tag": "playlistarr",
    "radarr_url": "",
    "radarr_api_key": "",
    "radarr_profile_id": None,
    "radarr_root": "",
    "tmdb_api_key": "",
    "stall_hours": 4,
    "max_retries": 3,
    "anthropic_api_key": "",
    "anthropic_model": "",
}


def _read(path, default):
    if not os.path.exists(path):
        return default
    with open(path) as f:
        return json.load(f)


def _write(path, data):
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


def normalize_rule(r):
    """Fill in fields added in later versions (v1 rules were TV-only)."""
    out = json.loads(json.dumps(RULE_DEFAULTS))
    if "include_movies" not in r:          # migrating a v1 rule
        out["include_movies"] = False
        if "match_summary" in r:
            out["fields"] = ["title", "summary"] if r["match_summary"] else ["title"]
        if r.get("sort") not in (None, "show_airdate", "airdate", "random"):
            r["sort"] = "show_airdate"
    out.update({k: v for k, v in r.items() if k != "match_summary"})
    season = dict(RULE_DEFAULTS["season"])
    season.update(r.get("season") or {})
    out["season"] = season
    for ref in out["extra"] + out["exclude"]:
        ref.setdefault("type", "episode")
    return out


def new_id():
    return uuid.uuid4().hex[:8]


def load_rules():
    with _lock:
        return [normalize_rule(r) for r in _read(RULES_FILE, [])]


def save_rules(rules):
    with _lock:
        _write(RULES_FILE, rules)


def rules_exist():
    return os.path.exists(RULES_FILE)


def get_rule(rule_id):
    for r in load_rules():
        if r["id"] == rule_id:
            return r
    return None


def update_rule(rule_id, changes):
    with _lock:
        rules = load_rules()
        for i, r in enumerate(rules):
            if r["id"] == rule_id:
                rules[i] = {**r, **changes, "id": rule_id}
                save_rules(rules)
                return rules[i]
    return None


def add_rule(rule):
    with _lock:
        rules = load_rules()
        rule = normalize_rule({**rule, "id": new_id()})
        rules.append(rule)
        save_rules(rules)
        return rule


def delete_rule(rule_id):
    with _lock:
        save_rules([r for r in load_rules() if r["id"] != rule_id])


def load_settings():
    with _lock:
        return {**SETTINGS_DEFAULTS, **_read(SETTINGS_FILE, {})}


def save_settings(changes):
    with _lock:
        s = {**load_settings(), **{k: v for k, v in changes.items() if k in SETTINGS_DEFAULTS}}
        _write(SETTINGS_FILE, s)
        return s


def add_history(entry):
    with _lock:
        h = _read(HISTORY_FILE, [])
        h.insert(0, entry)
        _write(HISTORY_FILE, h[:HISTORY_MAX])


def load_history():
    with _lock:
        return _read(HISTORY_FILE, [])


def clear_history():
    with _lock:
        _write(HISTORY_FILE, [])


# ── Wishlist state: {"rules": {rule_id: {key: item}}, "packs": {pack_key: pack}} ──
def load_wishlist():
    with _lock:
        w = _read(WISHLIST_FILE, {})
        w.setdefault("rules", {})
        w.setdefault("packs", {})
        return w


def save_wishlist(w):
    with _lock:
        _write(WISHLIST_FILE, w)
