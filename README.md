<p align="center"><img src="assets/playlistarr-unraid.png" width="128" alt="Playlistarr"></p>

<h1 align="center">Playlistarr</h1>
<p align="center">Rule-based Plex playlists and collections, with a friendly web UI.</p>

Tell Playlistarr what you want to watch, e.g. **"Christmas episodes from Bob's Burgers"** or **"all things Lord of the Rings, in story order"**. It shows one list: episodes and movies already **in your library**, and the ones it **will grab**, episodes through Sonarr (one at a time, not whole seasons) and movies through Radarr. Untick anything you don't want, create the playlist, and it fills in as downloads arrive.

## How it works

1. **Ask** in plain English on the Home screen:
   - *"Halloween episodes from The Simpsons and Futurama"*
   - *"All things LOTR"* (the series plus every Middle-earth film, in story or release order)
   - *"Every Thanksgiving episode in my library"*
   - *"Which shows have great Christmas episodes?"* (suggests real shows, checked against TVmaze)
2. **Review** one list grouped by show. Each item is marked *In library* or *Will grab*. Tick or untick, rename, add shows, or open **Customize**.
3. **Create.** The Plex playlist is built from what you have, and Sonarr starts grabbing the rest. Follow progress on the playlist or in **Downloads**. Ticking or unticking items, and saving Customize changes, update Plex straight away, and a status line shows "Plex is up to date".
4. **Add more** at any time from the playlist page ("also The Office"). New matching episodes that air later wait for your OK, or are grabbed automatically if you prefer.

With an Anthropic API key (Settings → Claude), requests are understood by Claude using a fast, low-cost model. Without one, a built-in parser handles the common "*X episodes from Show A and Show B*" phrasing.

## Features

- **Prompt-first** creation with full manual control under **Customize**: keywords, never-match words, air months, movies, libraries, who gets it, schedule/season, output and order.
- **Movies too**: Claude names the films that fit (and whole franchises with an optional TMDB key). Each is checked on TMDB/Radarr, then marked in library or grabbed by Radarr. Movies are on by default; untick what you don't want.
- **Story or release order**: for universes with prequels, Claude suggests the in-story order and you can rearrange it.
- **One list for owned and missing episodes.** Sonarr adds missing shows with nothing monitored, no new seasons and a `playlistarr` tag, then grabs only the episodes you ticked. Optional **season-pack fallback** keeps the episode you wanted and deletes the rest. **After the season** you can keep the files or have them deleted.
- **Multi-part episodes stay together**: if *The Bleakening (1)* matches, *The Bleakening (2)* comes with it ("(1)/(2)", "Part One", "Pt. 2").
- **Stuck downloads are handled**: each download shows why it's waiting (stalled, no seeders / queued / paused / import blocked). A download with no progress for 4 hours (configurable) gets its release blocklisted and a new search, up to 3 times, then a season pack (if allowed) or *Not found* plus an alert. Every retry is listed in Downloads → Activity, and *Another release* / *Cancel* buttons are on each item.
- **Fast**: Playlistarr keeps a snapshot of your Plex libraries in memory and refreshes it in the background, so opening a playlist or checking whether Plex is up to date takes a moment instead of reading all of Plex each time. Changes in Plex are picked up straight away, scheduled checks always read Plex fresh, and *Refresh from Plex* (playlist ⋯ menu) re-reads on demand.
- **Episode matching** between TVmaze, Sonarr and Plex by number, air date and title. Anything unclear is flagged, never guessed.
- **Whole-library playlists** too, plus holiday presets (Christmas, Halloween, Thanksgiving, Valentine's, New Year's, Easter) with seasonal auto-removal.
- **Per-user playlists** for Plex Home users and friends, **labels** written back to Plex, custom **poster/description**.
- **Downloads** tab: everything being grabbed, retries, and run history. **Alerts** to Discord, Home Assistant or any webhook.
- **Phone and desktop**: bottom tabs on phones, a sidebar on wide screens, installable to your home screen. An **update banner** appears when a new build is out.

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
| `RADARR_URL`, `RADARR_API_KEY` | Optional; Radarr can also be set in the app |
| `TMDB_API_KEY` | Optional; complete film series and movie checks (same key as Pocketarr) |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | Optional; Claude for plain-English requests (default model `claude-haiku-5-5`) |
| `LIBRARY_CACHE_SECONDS` | How long a library snapshot is reused before re-reading Plex (default `600`). Library changes in Plex are picked up straight away regardless |
| `LIBRARY_REFRESH_MINUTES` | How often the snapshot is refreshed in the background (default `5`) |
| `LIBRARY_CACHE` | Set to `0` to turn the snapshot off and read Plex on every view |
| `LOG_LEVEL` | `INFO` (default) or `DEBUG` |

`/config` holds `rules.json`, `settings.json`, `history.json`, `wishlist.json` and `posters/`.

## Setup for grabbing episodes

1. **Settings → Sonarr**: enter the Sonarr address (e.g. `http://192.168.1.10:8989`) and API key (Sonarr → Settings → General), then **Test connection**. Pick the quality profile and root folder for shows Playlistarr adds.
2. **Settings → Radarr**: the same for movies. A 1080p profile is a sensible default.
3. Optional: **Settings → Claude** (Anthropic API key) for smarter requests, and **Settings → TMDB** for complete film series.

Download status is checked every 10 minutes. When an episode reaches Plex, the playlist is rebuilt and an alert is sent.

> Older seasons are often only released as season packs. Turn on **Allow season packs** (Customize → New episodes) for those.

## Alerts

**Settings → Alerts**:

- **Discord**: paste a channel webhook URL.
- **Home Assistant**: create an automation with a *Webhook* trigger (ID `playlistarr`), then paste `http://<ha>:8123/api/webhook/playlistarr`. The run details arrive as `trigger.json` (`rule`, `ok`, `changed`, `targets`, `added_titles`, `removed_titles`).
- **Any webhook**: receives the same JSON as a POST.

## Development

```bash
pip install -r requirements.txt
python tests/test_mock.py                     # end-to-end tests against a fake Plex server
python tests/test_wishlist.py                 # grabbing episodes with fake TVmaze + Sonarr
python tests/test_ask.py                      # prompt → review → playlist, with a fake Claude
python tests/test_movies.py                   # movies: TMDB + Radarr fakes, story/release order
python tests/test_v33.py                      # multi-part episodes, automatic sync, stuck downloads
DATA_DIR=./data PLEX_URL=... PLEX_TOKEN=... flask --app playlistarr.app run -p 8585
```

On every push to `main`, GitHub Actions runs the tests, then builds and publishes `ghcr.io/va3-tor-byt/playlistarr:latest` for amd64 and arm64. Pushing a tag like `v2.0.0` also publishes `:2.0.0` and `:2.0`.

## Notes

- **Apply** makes Plex match the rule exactly. Manual edits to a rule-managed playlist are replaced on the next run, so exclude or add items in the rule instead.
- Runs that change nothing leave Plex untouched and don't send an alert.
- Hand-picked and excluded items are remembered by show + season + episode number (or movie title + year), so they survive Plex re-scans.
