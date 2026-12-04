"""Turn a plain-English request into a playlist plan.

With an Anthropic API key, Claude (a fast, low-cost model) writes the plan. Without one, a small
built-in parser handles common requests like "Christmas episodes from Bob's Burgers and The Office".
Every show is then checked against TVmaze, so nothing made-up reaches Sonarr.
"""
import logging
import os
import re

import requests

from . import store, tvmaze
from .presets import PRESETS

log = logging.getLogger("playlistarr.nlp")
DEFAULT_MODEL = "claude-haiku-5-5"
API_URL = "https://api.anthropic.com/v1/messages"


def api_key():
    return os.environ.get("ANTHROPIC_API_KEY") or store.load_settings().get("anthropic_api_key") or ""


def model():
    return os.environ.get("ANTHROPIC_MODEL") or store.load_settings().get("anthropic_model") or DEFAULT_MODEL


PLAN_TOOL = {
    "name": "plan_playlist",
    "description": "Describe the playlist the user wants, or answer their question about which shows fit.",
    "input_schema": {
        "type": "object",
        "properties": {
            "intent": {"type": "string", "enum": ["playlist", "question"],
                       "description": "'playlist' when they want a playlist built; 'question' when they ask which shows/episodes fit."},
            "title": {"type": "string", "description": "Short playlist title, e.g. \"Bob's Burgers Christmas\"."},
            "shows": {"type": "array", "items": {"type": "string"},
                      "description": "TV shows the user named (official titles). Empty if they mean their whole library."},
            "scope": {"type": "string", "enum": ["shows", "library"],
                      "description": "'shows' when specific shows are named; 'library' for 'everything I have', 'my library', etc."},
            "keywords": {"type": "array", "items": {"type": "string"},
                         "description": "Lower-case words or short phrases likely to appear in matching episode titles or summaries. "
                                        "Include common synonyms (christmas, xmas, santa, …). Empty if they want every episode."},
            "exclude_words": {"type": "array", "items": {"type": "string"},
                              "description": "Words that cause false matches and should be ignored."},
            "months": {"type": "array", "items": {"type": "integer", "minimum": 1, "maximum": 12},
                       "description": "Months such episodes usually air in (e.g. [12] for Christmas). Empty if not seasonal."},
            "movies": {"type": "array", "description": "Specific movies that belong in this playlist (official title + year). "
                                                        "For a franchise or universe, list its films. Empty if movies don't fit the request.",
                       "items": {"type": "object", "properties": {"title": {"type": "string"}, "year": {"type": "integer"}},
                                 "required": ["title"]}},
            "franchise": {"type": "string", "description": "TMDB collection name if the request is a film franchise, e.g. 'The Lord of the Rings Collection'. Empty otherwise."},
            "include_movies": {"type": "boolean", "description": "Also match movies in their library by keyword. Default true; false only when they clearly want episodes only."},
            "order": {"type": "string", "enum": ["release", "story"],
                      "description": "'story' when there is a meaningful in-universe chronology that differs from release order (prequels etc.); otherwise 'release'."},
            "story_order": {"type": "array", "description": "When order is 'story': every show and movie in in-universe chronological order.",
                            "items": {"type": "object", "properties": {"type": {"type": "string", "enum": ["show", "movie"]},
                                                                       "title": {"type": "string"}, "year": {"type": "integer"}},
                                      "required": ["type", "title"]}},
            "season": {"type": "object", "description": "For holiday playlists, when the playlist should exist (MM-DD).",
                       "properties": {"start": {"type": "string"}, "end": {"type": "string"}}},
            "answer": {"type": "string", "description": "For questions: a short, friendly answer (1-3 sentences). Otherwise a one-line summary of what you understood."},
            "suggested_shows": {"type": "array", "description": "For questions: well-known shows likely to have such episodes (max 8).",
                                "items": {"type": "object", "properties": {"title": {"type": "string"}, "why": {"type": "string"}},
                                          "required": ["title"]}},
        },
        "required": ["intent", "title", "shows", "scope", "keywords", "answer"],
    },
}

SYSTEM = """You help people build Plex playlists of TV episodes (and optionally movies) with an app called Playlistarr.
Read the request and call plan_playlist once.
- Named shows go in `shows` with their official titles (fix spelling, e.g. "bobs burgers" -> "Bob's Burgers").
- Pick `keywords` that would appear in the title or summary of matching episodes, with useful synonyms; avoid words so broad they match everything.
- Add `exclude_words` only for obvious false matches.
- Use `months` for seasonal themes, and `season` start/end dates for holidays (e.g. Christmas 11-15 to 01-07).
- If the user asks which shows have such episodes, set intent to "question", answer briefly and list `suggested_shows`. Only suggest real, well-known shows.
- If they mean everything they own, use scope "library" and leave `shows` empty.
- Movies are welcome by default: list specific films in `movies` (and `franchise` for film series) whenever films fit the request
  (e.g. "all things lotr" -> the Rings of Power series plus the Lord of the Rings and Hobbit films). Missing shows and movies can be downloaded.
- For universes with prequels, set order "story" and give `story_order` covering every show and movie.
- `answer` must describe exactly what you chose: name the shows and movies. Don't say "from your library" when specific shows or movies are named,
  because anything not owned will be downloaded.
The user's library shows are listed for context; prefer those exact titles when they match."""


def ask_claude(prompt, library_titles=None, base=None):
    key = api_key()
    if not key:
        return None
    context = ""
    if library_titles:
        context += "Shows in the user's library: " + "; ".join(sorted(library_titles)[:400]) + "\n"
    if base:
        context += (f"They are adding to an existing playlist '{base.get('name')}' with shows "
                    f"{[s['title'] for s in base.get('wishlist_shows', [])]} and keywords {base.get('keywords')}.\n")
    body = {"model": model(), "max_tokens": 1200, "system": SYSTEM, "tools": [PLAN_TOOL],
            "tool_choice": {"type": "tool", "name": "plan_playlist"},
            "messages": [{"role": "user", "content": f"{context}Request: {prompt}"}]}
    r = requests.post(API_URL, json=body, timeout=45,
                      headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    if r.status_code >= 400:
        try:
            msg = r.json().get("error", {}).get("message", r.text)
        except Exception:  # noqa: BLE001
            msg = r.text
        raise RuntimeError(f"Claude API {r.status_code}: {msg[:200]}")
    data = r.json()
    plan = next((c["input"] for c in data.get("content", []) if c.get("type") == "tool_use"), None)
    if not plan:
        raise RuntimeError("Claude didn't return a plan")
    usage = data.get("usage", {})
    plan["_usage"] = {"input": usage.get("input_tokens", 0), "output": usage.get("output_tokens", 0), "model": data.get("model")}
    return plan


# ── Built-in parser (no API key) ───────────────────────────────────
THEMES = [
    ("christmas", ("christmas", "xmas", "x-mas", "holiday", "holidays", "festive", "santa")),
    ("halloween", ("halloween", "spooky", "scary", "horror", "haunted")),
    ("thanksgiving", ("thanksgiving",)),
    ("valentines", ("valentine", "valentines", "valentine's", "romantic")),
    ("newyear", ("new year", "new years", "new year's", "nye")),
    ("easter", ("easter",)),
]
STOP = {"the", "a", "an", "episodes", "episode", "eps", "all", "every", "some", "watch", "want", "i", "to", "me", "my",
        "please", "playlist", "make", "create", "build", "of", "from", "in", "and", "with", "for", "hey", "hi", "can",
        "you", "show", "shows", "series", "tv", "specials", "special", "like", "would", "id", "i'd", "lets", "let's"}
LIBRARY_WORDS = ("my library", "everything i have", "all my shows", "whole library", "in my library", "i own", "i have")


def parse_basic(prompt):
    text = " " + re.sub(r"\s+", " ", prompt.strip()) + " "
    low = text.lower()
    theme = next((pid for pid, words in THEMES if any(re.search(rf"\b{re.escape(w)}\b", low) for w in words)), None)
    preset = next((p["rule"] for p in PRESETS if p["id"] == theme), None) if theme else None

    question = bool(re.match(r"\s*(which|what) (shows|series)", low)) or low.strip().endswith("?") and "which" in low
    scope = "library" if any(w in low for w in LIBRARY_WORDS) else "shows"

    shows = []
    m = re.search(r"\b(?:from|of|in|on)\s+(.+?)\s*[.!?]?\s*$", text, re.I)
    if m and scope == "shows":
        part = re.sub(r"\b(please|thanks|thank you)\b", "", m.group(1), flags=re.I)
        for s in re.split(r",|\s+and\s+|\s*&\s*|\s+plus\s+", part, flags=re.I):
            s = s.strip(" .!?'\"")
            if s and s.lower() not in STOP and len(s) > 1:
                shows.append(s)
    if not shows and scope == "shows" and not question:
        scope = "library"

    if preset:
        keywords = list(preset.get("keywords", []))
        months = list(preset.get("months", []))
        season = dict(preset.get("season") or {})
        exclude = list(preset.get("exclude_words", []))
        title = f"{shows[0] if len(shows) == 1 else 'My'} {next(p['label'] for p in PRESETS if p['id'] == theme)}".strip()
    else:
        topic = re.split(r"\b(?:from|of|in|on)\b", low)[0]
        topic = re.sub(r"\b(about|with|where|that|featuring)\b", " ", topic)
        keywords = [w for w in re.findall(r"[a-z0-9']+", topic) if w not in STOP and len(w) > 2][:5]
        months, season, exclude = [], {}, []
        title = (" ".join(keywords).title() or "New") + " Episodes"
        if len(shows) == 1:
            title = f"{shows[0]} – {title}"
    answer = ("Built-in parser: add a Claude API key in Settings for smarter requests."
              if not question else "Add a Claude API key in Settings to get show suggestions.")
    return {"intent": "question" if question else "playlist", "title": title, "shows": shows, "scope": scope,
            "keywords": keywords, "exclude_words": exclude, "months": months, "season": season,
            "include_movies": True, "movies": [], "franchise": "", "order": "release", "story_order": [],
            "answer": answer, "suggested_shows": [], "_basic": True}


# ── Resolve shows on TVmaze ────────────────────────────────────────
def resolve_show(name):
    try:
        results = tvmaze.search(name)
    except Exception as e:  # noqa: BLE001
        log.warning("tvmaze search failed for %s: %s", name, e)
        return {"query": name, "match": None, "alternatives": [], "error": str(e)}
    norm = lambda s: re.sub(r"[^a-z0-9]", "", (s or "").lower())  # noqa: E731
    exact = [r for r in results if norm(r["title"]) == norm(name)]
    best = (exact or results or [None])[0]
    return {"query": name, "match": best, "alternatives": [r for r in results if r is not best][:4]}


def interpret(prompt, library_titles=None, base=None):
    """Returns (plan, source, error). Falls back to the built-in parser if Claude fails."""
    err = None
    if api_key():
        try:
            return ask_claude(prompt, library_titles, base), "claude", None
        except Exception as e:  # noqa: BLE001
            log.warning("Claude failed, using built-in parser: %s", e)
            err = str(e)
    return parse_basic(prompt), "basic", err
