"""Small Sonarr v3/v4 API client."""
import os

import requests

from . import store


class SonarrError(Exception):
    pass


def config():
    s = store.load_settings()
    url = (os.environ.get("SONARR_URL") or s.get("sonarr_url") or "").rstrip("/")
    key = os.environ.get("SONARR_API_KEY") or s.get("sonarr_api_key") or ""
    return url, key


def configured():
    url, key = config()
    return bool(url and key)


class Sonarr:
    def __init__(self, url=None, key=None):
        if url is None:
            url, key = config()
        if not url or not key:
            raise SonarrError("Sonarr isn't set up yet. Add its address and API key in Settings.")
        self.url, self.key = url.rstrip("/"), key
        self._v3 = None

    def _req(self, method, path, **kw):
        try:
            r = requests.request(method, f"{self.url}/api/v3{path}", headers={"X-Api-Key": self.key},
                                 timeout=kw.pop("timeout", 30), **kw)
        except requests.RequestException as e:
            raise SonarrError(f"Can't reach Sonarr: {e}") from e
        if r.status_code == 401:
            raise SonarrError("Sonarr rejected the API key")
        if r.status_code >= 400:
            try:
                msg = r.json()
                msg = msg[0].get("errorMessage") if isinstance(msg, list) and msg else msg.get("message", r.text)
            except Exception:  # noqa: BLE001
                msg = r.text
            raise SonarrError(f"Sonarr {r.status_code}: {str(msg)[:200]}")
        return r.json() if r.content else None

    # ── Info ──
    def status(self):
        return self._req("GET", "/system/status")

    def is_v3(self):
        if self._v3 is None:
            self._v3 = str(self.status().get("version", "4")).startswith("3")
        return self._v3

    def profiles(self):
        return [{"id": p["id"], "name": p["name"]} for p in self._req("GET", "/qualityprofile")]

    def root_folders(self):
        return [{"path": f["path"], "free": f.get("freeSpace")} for f in self._req("GET", "/rootfolder")]

    def ensure_tag(self, label):
        for t in self._req("GET", "/tag"):
            if t["label"].lower() == label.lower():
                return t["id"]
        return self._req("POST", "/tag", json={"label": label})["id"]

    # ── Series ──
    def series_by_tvdb(self, tvdb_id):
        res = self._req("GET", "/series", params={"tvdbId": int(tvdb_id)}) or []
        res = [s for s in res if int(s.get("tvdbId") or 0) == int(tvdb_id)]
        return res[0] if res else None

    def add_series(self, tvdb_id, profile_id, root, tag_id):
        found = self._req("GET", "/series/lookup", params={"term": f"tvdb:{int(tvdb_id)}"}) or []
        if not found:
            raise SonarrError(f"Sonarr can't find TVDB show {tvdb_id}")
        s = found[0]
        body = {**s, "qualityProfileId": int(profile_id), "rootFolderPath": root, "monitored": True,
                "seasonFolder": True, "monitorNewItems": "none", "tags": [tag_id],
                "seasons": [{**x, "monitored": False} for x in s.get("seasons", [])],
                "addOptions": {"monitor": "none", "searchForMissingEpisodes": False,
                               "searchForCutoffUnmetEpisodes": False}}
        if self.is_v3():
            langs = self._req("GET", "/languageprofile") or [{"id": 1}]
            body["languageProfileId"] = langs[0]["id"]
        return self._req("POST", "/series", json=body)

    def set_series_monitored(self, series):
        series = {**series, "monitored": True}
        return self._req("PUT", f"/series/{series['id']}", json=series)

    # ── Episodes ──
    def episodes(self, series_id):
        return [{"id": e["id"], "season": e["seasonNumber"], "episode": e["episodeNumber"],
                 "title": e.get("title") or "", "airdate": e.get("airDate"), "hasFile": bool(e.get("hasFile")),
                 "fileId": e.get("episodeFileId") or 0, "monitored": bool(e.get("monitored"))}
                for e in self._req("GET", "/episode", params={"seriesId": int(series_id)}) or []]

    def monitor(self, episode_ids, monitored=True):
        if episode_ids:
            self._req("PUT", "/episode/monitor", json={"episodeIds": list(episode_ids), "monitored": monitored})

    def delete_file(self, file_id):
        if file_id:
            self._req("DELETE", f"/episodefile/{int(file_id)}")

    # ── Commands & queue ──
    def episode_search(self, episode_ids):
        return self._req("POST", "/command", json={"name": "EpisodeSearch", "episodeIds": list(episode_ids)})["id"]

    def season_search(self, series_id, season):
        return self._req("POST", "/command", json={"name": "SeasonSearch", "seriesId": int(series_id),
                                                   "seasonNumber": int(season)})["id"]

    def command_status(self, cmd_id):
        try:
            return self._req("GET", f"/command/{int(cmd_id)}").get("status", "completed")
        except SonarrError:
            return "completed"  # old commands are purged; treat as done

    def queue(self):
        data = self._req("GET", "/queue", params={"pageSize": 2000, "includeUnknownSeriesItems": False}) or {}
        out = {}
        for r in data.get("records", []):
            if r.get("episodeId"):
                size = r.get("size") or 0
                left = r.get("sizeleft") or 0
                out[r["episodeId"]] = {"progress": round(100 * (1 - left / size)) if size else 0,
                                       "status": r.get("trackedDownloadState") or r.get("status")}
        return out
