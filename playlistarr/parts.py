"""Multi-part episodes: "The Bleakening (1)" / "(2)", "Part One", "Pt. 2"…"""
import re

_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5}
_PATTERNS = [
    re.compile(r"^(?P<base>.+?)\s*\(\s*(?:part\s*|pt\.?\s*)?(?P<n>\d+|one|two|three|four|five|i{1,3}|iv|v)\s*\)\s*$", re.I),
    re.compile(r"^(?P<base>.+?)[\s:,\-–—]+(?:part|pt\.?)\s*(?P<n>\d+|one|two|three|four|five|i{1,3}|iv|v)\b.*$", re.I),
    re.compile(r"^(?:part|pt\.?)\s*(?P<n>\d+|one|two|three|four|five)[\s:,\-–—]+(?P<base>.+)$", re.I),
]


def _num(s):
    s = s.lower()
    return int(s) if s.isdigit() else _WORDS.get(s)


def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def part_info(title):
    """(base title, part number) or None."""
    t = (title or "").strip()
    for p in _PATTERNS:
        m = p.match(t)
        if m:
            n = _num(m.group("n"))
            base = m.group("base").strip(" :-–—,")
            if n and n <= 10 and len(norm(base)) >= 3:
                return base, n
    return None


def siblings(matched, candidates, key=lambda x: x["title"], group=lambda x: None):
    """For each matched item that is one part of a story, return the other parts from candidates.

    Returns a list of (candidate, base, part_no). `group` keeps parts within one show."""
    wanted = {}
    for m in matched:
        info = part_info(key(m))
        if info:
            wanted.setdefault((group(m), norm(info[0])), info[0])
    if not wanted:
        return []
    have = {id(m) for m in matched}
    out = []
    for c in candidates:
        if id(c) in have:
            continue
        info = part_info(key(c))
        if info and (group(c), norm(info[0])) in wanted:
            out.append((c, wanted[(group(c), norm(info[0]))], info[1]))
    return out
