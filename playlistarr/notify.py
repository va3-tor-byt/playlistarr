"""Alerts: Discord webhook, Home Assistant webhook, generic JSON webhook."""
import logging

import requests

log = logging.getLogger("playlistarr.notify")
TIMEOUT = 10
ORANGE, RED, GREEN = 0xF59E0B, 0xEF4444, 0x22C55E


def should_notify(settings, event):
    mode = settings.get("notify_on", "changes")
    if mode == "never":
        return False
    if event["trigger"] == "manual" and not settings.get("notify_manual"):
        return False
    if not event["ok"]:
        return True
    if mode == "errors":
        return False
    if mode == "changes":
        return event["changed"]
    return True


def _lines(event):
    out = []
    w = event.get("wishlist") or {}
    if w.get("pending"):
        out.append(f"🟡 {w['pending']} episode{'s' if w['pending'] != 1 else ''} waiting for your approval")
    if w.get("requested"):
        out.append(f"⬇️ Asked Sonarr for {w['requested']} episode{'s' if w['requested'] != 1 else ''}")
    if w.get("removed_files"):
        out.append(f"🧹 Deleted {w['removed_files']} downloaded episode file{'s' if w['removed_files'] != 1 else ''} after the season")
    for err in w.get("errors") or []:
        out.append(f"⚠️ {err}")
    r = event.get("retry")
    if r and r.get("result") == "gave_up":
        out.append(f"⚠️ Gave up on **{r['title']}**: it stalled {(r.get('max') or 3) + 1} times ({r.get('reason')}).")
    for t in event["targets"]:
        if t.get("error"):
            out.append(f"**{t['user']}**: error — {t['error']}")
        else:
            bits = [t["action"], f"{t['count']} items"]
            if t.get("added"):
                bits.append(f"+{t['added']}")
            if t.get("removed"):
                bits.append(f"−{t['removed']}")
            out.append(f"**{t['user']}**: " + ", ".join(bits))
    return out


def _discord(url, event, base_url):
    title = f"{'✅' if event['ok'] else '⚠️'} {event['rule']} → {event['playlist']}"
    if event.get("retry"):
        title = f"⚠️ Download gave up · {event['playlist']}"
    desc = "\n".join(_lines(event))
    if event.get("added_titles"):
        desc += "\n\n**Added:** " + ", ".join(event["added_titles"][:15])
        if len(event["added_titles"]) > 15:
            desc += f" (+{len(event['added_titles']) - 15} more)"
    if event.get("removed_titles"):
        desc += "\n**Removed:** " + ", ".join(event["removed_titles"][:15])
    embed = {"title": title[:250], "description": desc[:3900],
             "color": GREEN if event["ok"] and event["changed"] else (ORANGE if event["ok"] else RED),
             "footer": {"text": f"Playlistarr · {event['trigger']}"},
             "timestamp": event["at"]}
    if base_url:
        embed["url"] = base_url
    requests.post(url, json={"username": "Playlistarr", "embeds": [embed]}, timeout=TIMEOUT).raise_for_status()


def _json(url, event):
    requests.post(url, json={"source": "playlistarr", **event}, timeout=TIMEOUT).raise_for_status()


def send(settings, event, force=False):
    """Returns a list of (channel, ok, error) results."""
    if not force and not should_notify(settings, event):
        return []
    results = []
    for name, key, fn in (("discord", "discord_url", lambda u: _discord(u, event, settings.get("base_url"))),
                          ("home_assistant", "ha_url", lambda u: _json(u, event)),
                          ("webhook", "webhook_url", lambda u: _json(u, event))):
        url = (settings.get(key) or "").strip()
        if not url:
            continue
        try:
            fn(url)
            results.append((name, True, None))
        except Exception as e:  # noqa: BLE001
            log.warning("alert %s failed: %s", name, e)
            results.append((name, False, str(e)))
    return results
