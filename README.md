<p align="center"><img src="assets/playlistarr-unraid.png" width="128" alt="Playlistarr"></p>

<h1 align="center">Playlistarr</h1>
<p align="center">Rule-based Plex playlists and collections, with a friendly web UI.</p>

Playlistarr builds playlists like **"every Christmas episode and movie in my library"** and keeps them up to date. You write a rule with keywords, months and shows, preview what it finds, fix the misses, then apply it to Plex once or on a schedule.

**New in v3: Wishlist.** Add shows you don't own. Playlistarr finds the matching episodes (e.g. the Christmas episode from each season of *Bob's Burgers*) and has **Sonarr download only those episodes**, not 16 seasons. The playlist fills in as they arrive.

## Features

- **Wishlist (v3)**: shows can be typed in whether or not they're in your library. Episode lists come from [TVmaze](https://www.tvmaze.com/) (free, no key).
  - **Ask me first** (approval queue) and/or **Download automatically**.
  - Sonarr adds missing shows with nothing monitored, no new seasons and a `playlistarr` tag, then monitors and searches only the wanted episodes.
  - **Season-pack fallback** (optional): if an episode can't be found alone, grab its season, keep the wanted episode, delete the rest.
  - **After the season**: keep the files, or delete them (they're downloaded again next season).
  - Status for each episode: needs approval, searching, downloading with progress, waiting for Plex, in library, not found. Mismatched episode numbers are matched by title and air date, and anything unclear is flagged, never guessed.
- **Phone and desktop**: bottom tabs on phones, a sidebar on wide screens. Install it to your home screen from the browser's *Add to Home Screen*. Phones always load the newest version after an update.
- **Update notice**: a banner appears when a newer build is on GitHub.

- **TV episodes and movies**: match on title, description, genre, collection or label. For episodes, genre, collection and label come from the show.
- **Smart matching**: words to never match (no more "Doc Holiday"), plus an air-month filter. Use *AND* for fewer false hits, or *OR* to catch episodes with vague titles.
- **Preview before applying**: thumbnails, why each item matched, one-click Exclude, + Add for anything the keywords miss, and a list of what will be added or removed before you confirm.
- **Holiday presets**: Christmas, Halloween, Thanksgiving, Valentine's, New Year's and Easter.
- **Seasonal mode**: builds the playlist when the season starts and deletes or empties it after the season ends.
- **Playlists for each Plex user**: Plex Home users and friends each get their own copy, built from their library access and watch history.
- **Collections**: for movie rules, so they can be pinned to Home.
- **Ordering and size**: by show, by date, episodes or movies first, a mix (N episodes then a movie), or shuffled. Optional limit by count or total minutes, first-N or random.
- **Write labels back to Plex**: tag everything a rule matches, e.g. `Christmas`, so Plex smart filters can use it.
- **Custom poster and description** on the playlist or collection.
- **Alerts**: Discord, Home Assistant webhook, or any JSON webhook, when a scheduled run changes something or fails.
- **Run history**, **export and import of rules**, and a **playlist editor** for any user's playlists (reorder, remove, add, rename).

## Install on Unraid

1. Download the template:
   ```bash
   wget -O /boot/config/plugins/dockerMan/templates-user/my-playlistarr.xml \
     https://raw.githubusercontent.com/va3-tor-byt/playlistarr/main/unraid/playlistarr.xml
   ```
2. Go to **Docker → Add Container** and choose **playlistarr** from the *Template* dropdown.
3. Fill in **Plex URL** (e.g. `http://192.168.1.10:32400`) and **Plex Token**. Click **Apply**, then turn on **Autostart**.
4. Open the **WebUI**.

To update, use Unraid's normal **Check for Updates**, then **Apply update**.

> The token must belong to the **server owner** for per-user playlists to work. If Plex runs on the same Unraid server, this finds it:
> ```bash
> find /mnt/user/appdata -name Preferences.xml -path "*Plex Media Server*" -exec grep -o 'PlexOnlineToken="[^"]*"' {} \;
> ```

### Upgrading from v1 (the "run from source" template)

Your rules carry over. v1 rules stay TV-only until you tick *Movies*.

1. **Docker → playlistarr → Edit**.
2. Change **Repository** to `ghcr.io/va3-tor-byt/playlistarr:latest`.
3. Delete the **App source** path (`/app`), and clear **Post Arguments** (under *Advanced View*).
4. Keep **Config** pointed at `/mnt/user/appdata/playlistarr/config`. Click **Apply**.

The old `/mnt/user/appdata/playlistarr/app` folder can then be deleted.

## Docker / Compose

```yaml
services:
  playlistarr:
    image: ghcr.io/va3-tor-byt/playlistarr:latest
    container_name: playlistarr
    restart: unless-stopped
    ports: ["8585:8585"]
    environment:
      PLEX_URL: http://192.168.1.10:32400
      PLEX_TOKEN: your-token
      TZ: America/Toronto
      # APP_PASSWORD: optional-login-password
    volumes:
      - ./config:/config
```

| Variable | Meaning |
|---|---|
| `PLEX_URL` | Plex server address |
| `PLEX_TOKEN` | Server owner's X-Plex-Token |
| `TZ` | Timezone that schedules and seasons use |
| `APP_PASSWORD` | Optional browser login (any username) |
| `SONARR_URL`, `SONARR_API_KEY` | Optional; Sonarr can also be set in the app |
| `LOG_LEVEL` | `INFO` (default) or `DEBUG` |

`/config` holds `rules.json`, `settings.json`, `history.json`, `wishlist.json` and `posters/`.

## Wishlist setup

1. **Settings → Sonarr**: enter the Sonarr address (e.g. `http://192.168.1.10:8989`) and API key (Sonarr → Settings → General), then **Test connection**. Pick the quality profile and root folder for shows Playlistarr adds.
2. Open a rule → **Setup → Wishlist** → **Add show**, and choose how new matches are handled.
3. **Wishlist** tab: approve episodes, follow downloads, retry the ones not found.

Download status is checked every 10 minutes. When an episode reaches Plex, the playlist is rebuilt and an alert is sent.

> Older seasons are often only released as season packs. Turn on **Allow season packs** for those. The pack uses disk space until it's imported, and then the extra episodes are deleted.

## Alerts

**Settings → Alerts**:

- **Discord**: paste a channel webhook URL.
- **Home Assistant**: create an automation with a *Webhook* trigger (ID `playlistarr`), then paste `http://<ha>:8123/api/webhook/playlistarr`. The run details arrive as `trigger.json` (`rule`, `ok`, `changed`, `targets`, `added_titles`, `removed_titles`).
- **Any webhook**: receives the same JSON as a POST.

## Development

```bash
pip install -r requirements.txt
python tests/test_mock.py                     # end-to-end tests against a fake Plex server
python tests/test_wishlist.py                 # wishlist tests with fake TVmaze + Sonarr
DATA_DIR=./data PLEX_URL=... PLEX_TOKEN=... flask --app playlistarr.app run -p 8585
```

On every push to `main`, GitHub Actions runs the tests, then builds and publishes `ghcr.io/va3-tor-byt/playlistarr:latest` for amd64 and arm64. Pushing a tag like `v2.0.0` also publishes `:2.0.0` and `:2.0`.

## Notes

- **Apply** makes Plex match the rule exactly. Manual edits to a rule-managed playlist are replaced on the next run, so exclude or add items in the rule instead.
- Runs that change nothing leave Plex untouched and don't send an alert.
- Hand-picked and excluded items are remembered by show + season + episode number (or movie title + year), so they survive Plex re-scans.
