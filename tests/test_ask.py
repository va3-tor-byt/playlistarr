"""Prompt → review → playlist flow, with a fake Claude. Run: python tests/test_ask.py"""
import datetime as dt
import os
import sys
import tempfile

os.environ["DATA_DIR"] = tempfile.mkdtemp()
os.environ["PLAYLISTARR_SYNC_INLINE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

from mockplex import OWNER  # noqa: E402
from fakes import FAKE, add_to_plex  # noqa: E402
from playlistarr import app as A, engine, nlp, store, wishlist  # noqa: E402

engine._plex = OWNER
c = A.app.test_client()
fails = []


def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))
    if not cond:
        fails.append(name)


# ── Built-in parser (no key) ──────────────────────────────────────
check("no Claude key → status says so", c.get("/api/status").json["claude"] is False)
r = c.post("/api/ask", json={"prompt": "hey i want to watch christmas episodes from bobs burgers"}).json
check("basic parser used", r["source"] == "basic")
check("show resolved on TVmaze", r["draft"]["wishlist_shows"][0]["title"] == "Bob's Burgers")
check("title uses the real show name", r["draft"]["playlist_title"].startswith("Bob's Burgers"), r["draft"]["playlist_title"])
check("scope is the named show", r["draft"]["scope"] == "shows")
st = {i["title"]: i["status"] for i in r["items"]}
check("one list: missing episodes marked", st.get("Christmas in the Car") == "missing" and "A River Runs Through Bob" not in st, st)
check("summary counts to-grab", r["summary"]["to_grab"] == sum(1 for i in r["items"] if i["status"] == "missing"), r["summary"])
check("movies on by default (library movie matched)", r["draft"]["include_movies"] and "Home Alone" in st, st)
check("nothing saved yet", not [x for x in store.load_rules() if x["name"].startswith("Bob")])

# Library scope
r2 = c.post("/api/ask", json={"prompt": "every christmas episode and movie in my library"}).json
check("library scope", r2["draft"]["scope"] == "library" and r2["draft"]["include_movies"])
t2 = {i["title"]: i for i in r2["items"]}
check("library matches listed as in library", t2.get("Christmas Party", {}).get("status") == "in_library"
      and t2.get("Home Alone", {}).get("type") == "movie", list(t2))

# ── Fake Claude ───────────────────────────────────────────────────
calls = []


def fake_claude(prompt, titles=None, base=None):
    calls.append((prompt, len(titles or []), bool(base)))
    if "which" in prompt.lower():
        return {"intent": "question", "title": "Christmas", "shows": [], "scope": "shows",
                "keywords": ["christmas", "xmas"], "answer": "Lots of sitcoms do Christmas episodes.",
                "suggested_shows": [{"title": "The Office", "why": "Classic office parties"},
                                    {"title": "Made Up Show That Doesn't Exist", "why": "hallucinated"}],
                "_usage": {"input": 900, "output": 120, "model": "claude-haiku-5-5"}}
    if base:
        return {"intent": "playlist", "title": "x", "shows": ["The Office"], "scope": "shows",
                "keywords": ["christmas"], "answer": "Adding The Office."}
    return {"intent": "playlist", "title": "Burgers & Office Christmas", "shows": ["Bob's Burgers", "The Office"],
            "scope": "shows", "keywords": ["christmas", "xmas", "santa"], "months": [12],
            "season": {"start": "11-15", "end": "01-07"}, "answer": "Christmas episodes from two shows."}


nlp.ask_claude = fake_claude
store.save_settings({"anthropic_api_key": "sk-test"})
check("key masked in settings", c.get("/api/settings").json["settings"]["anthropic_api_key"] == ""
      and c.get("/api/settings").json["settings"]["anthropic_has_key"])
r = c.post("/api/ask", json={"prompt": "Christmas eps from bob's burgers and the office"}).json
check("Claude used", r["source"] == "claude" and calls and calls[-1][1] > 0, r.get("claude_error"))
items = {i["title"]: i for i in r["items"]}
check("owned + missing in one list", items["Christmas Party"]["status"] == "in_library"
      and items["Christmas in the Car"]["status"] == "missing", {k: v["status"] for k, v in items.items()})
check("seasonal draft from plan", r["draft"]["season"]["enabled"] and r["draft"]["schedule_enabled"])

# Create with one episode unchecked
skip = items["Xmas Mystery"]["key"]
res = c.post("/api/drafts/create", json={"draft": r["draft"], "unchecked": [skip]})
check("create returns 201", res.status_code == 201, res.json)
rule = res.json["rule"]
w = {i["title"]: i for i in wishlist.items_for(rule["id"])}
check("unchecked episode skipped", w["Xmas Mystery"]["state"] == "skipped")
check("checked missing episodes sent to Sonarr", w["Christmas in the Car"]["state"] in ("searching", "downloaded"), w["Christmas in the Car"]["state"])
check("owned episode in the Plex playlist", "Christmas Party" in [i.title for i in engine.find_playlist(OWNER, rule["playlist_title"]).items()])

ri = c.get(f"/api/rules/{rule['id']}/items").json
st = {i["title"]: i["status"] for i in ri["items"]}
check("rule items show progress statuses", st["Christmas in the Car"] == "grabbing" and st["Xmas Mystery"] == "skipped", st)

# Uncheck an owned episode → excluded from playlist; re-check → back
party = next(i for i in ri["items"] if i["title"] == "Christmas Party")
c.post(f"/api/rules/{rule['id']}/items/toggle", json={"kind": party["kind"], "key": party["key"], "on": False})
c.post(f"/api/rules/{rule['id']}/apply")
check("unchecked owned episode leaves the playlist", "Christmas Party" not in [i.title for i in engine.find_playlist(OWNER, rule["playlist_title"]).items()])
c.post(f"/api/rules/{rule['id']}/items/toggle", json={"kind": party["kind"], "key": party["key"], "on": True})
c.post(f"/api/rules/{rule['id']}/apply")
check("re-checked owned episode returns", "Christmas Party" in [i.title for i in engine.find_playlist(OWNER, rule["playlist_title"]).items()])
# Re-check a skipped one → goes to Sonarr
n = len(FAKE.searches)
c.post(f"/api/rules/{rule['id']}/items/toggle", json={"kind": "wish", "key": skip, "on": True})
w = {i["title"]: i for i in wishlist.items_for(rule["id"])}
check("checking a skipped episode requests it", w["Xmas Mystery"]["state"] in ("searching", "unmatched") and len(FAKE.searches) >= n)

# Question → verified suggestions only
q = c.post("/api/ask", json={"prompt": "which shows have good christmas episodes?"}).json
check("question answered", q["intent"] == "question" and q["answer"])
check("made-up show dropped, real one verified", [s["show"]["title"] for s in q["suggestions"]] == ["The Office"], q["suggestions"])
check("token usage returned", q["usage"]["input"] == 900)

# Add more to an existing rule (base) → only new items returned
r0 = c.post("/api/ask", json={"prompt": "christmas episodes from bobs burgers"}).json  # Claude fake returns 2 shows; fine
nlp.ask_claude = lambda p, t=None, b=None: {"intent": "playlist", "title": "x", "shows": ["Bob's Burgers"], "scope": "shows",
                                            "keywords": ["christmas", "xmas"], "answer": "ok"}
r1 = c.post("/api/ask", json={"prompt": "christmas from bobs burgers"}).json
cr = c.post("/api/drafts/create", json={"draft": r1["draft"], "unchecked": []}).json["rule"]
nlp.ask_claude = fake_claude
more = c.post("/api/ask", json={"prompt": "also the office", "rule_id": cr["id"]}).json
titles = [i["title"] for i in more["items"]]
check("add-more lists only new items", titles == ["Christmas Party"], titles)
c.post(f"/api/rules/{cr['id']}/merge", json={"draft": more["draft"], "unchecked": []})
check("merged show added to rule", len(store.get_rule(cr["id"])["wishlist_shows"]) == 2)
check("merged item in playlist", "Christmas Party" in [i.title for i in engine.find_playlist(OWNER, cr["playlist_title"]).items()])

# Claude failure falls back to basic parser
def boom(*a, **k):
    raise RuntimeError("Claude API 401: invalid x-api-key")
nlp.ask_claude = boom
fb = c.post("/api/ask", json={"prompt": "christmas episodes from bobs burgers"}).json
check("Claude error falls back to built-in parser", fb["source"] == "basic" and "401" in fb["claude_error"])

# Preset and validation
pr = c.post("/api/draft/preset", json={"preset": "halloween"}).json
check("preset draft", pr["draft"]["scope"] == "library" and "halloween" in pr["draft"]["keywords"])
check("empty prompt rejected", c.post("/api/ask", json={"prompt": " "}).status_code == 400)
check("create needs a title", c.post("/api/drafts/create", json={"draft": {**r1["draft"], "playlist_title": ""}}).status_code == 400)
d2 = {**r1["draft"], "wishlist_shows": []}
pv = c.post("/api/draft/preview", json={"draft": d2}).json
check("preview recalculates after removing shows", pv["summary"]["episodes"] == 0, pv["summary"])

A.scheduler.shutdown(wait=False)
print(f"\n{len(fails)} failed" if fails else "\nAll ask tests passed")
sys.exit(1 if fails else 0)
