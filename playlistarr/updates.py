"""Checks GitHub for a newer Playlistarr build (cached; quiet when offline)."""
import os
import threading
import time

import requests

REPO = os.environ.get("PLAYLISTARR_REPO", "va3-tor-byt/playlistarr")
APP_VERSION = "3.3.0"
BUILD = os.environ.get("PLAYLISTARR_VERSION", "dev")
TTL = 6 * 3600
_cache = {"at": 0, "data": None}
_lock = threading.Lock()


def _gh(path):
    r = requests.get(f"https://api.github.com/repos/{REPO}{path}", timeout=10,
                     headers={"Accept": "application/vnd.github+json"})
    r.raise_for_status()
    return r.json()


def check(force=False):
    with _lock:
        if not force and _cache["data"] and time.time() - _cache["at"] < TTL:
            return _cache["data"]
    data = {"version": APP_VERSION, "build": BUILD, "available": False, "latest": None,
            "url": f"https://github.com/{REPO}"}
    try:
        if BUILD.startswith("main-"):
            head = _gh("/commits/main")
            sha = head["sha"]
            data["latest"] = sha[:7]
            data["available"] = not sha.startswith(BUILD[5:12]) and not BUILD[5:].startswith(sha[:7])
            data["notes"] = (head.get("commit", {}).get("message") or "").split("\n")[0][:140]
            data["url"] = f"https://github.com/{REPO}/commits/main"
        elif BUILD not in ("dev", ""):
            rel = _gh("/releases/latest")
            tag = rel.get("tag_name", "").lstrip("v")
            data["latest"] = tag
            data["available"] = _newer(tag, BUILD.lstrip("v"))
            data["notes"] = (rel.get("name") or "")[:140]
            data["url"] = rel.get("html_url") or data["url"]
    except Exception:  # noqa: BLE001
        data["error"] = "Couldn't reach GitHub"
    with _lock:
        _cache.update(at=time.time(), data=data)
    return data


def _newer(a, b):
    def parts(v):
        return [int(x) if x.isdigit() else 0 for x in v.split(".")[:3]]
    try:
        return parts(a) > parts(b)
    except Exception:  # noqa: BLE001
        return False
