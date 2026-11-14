"""Turn a search like "me and my son in the park 2019 videos" into structured parts.

People are matched by their name or aliases (set in the People page). "me"/"myself"/"I" map to the
person the signed-in user marked as "This is me". Places ("Pokhara", "Japan") are matched against the places the
household has photos from. Whatever is left ("in the park") is the scene text.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

FILLER = {"and", "with", "&", "+", "photo", "photos", "picture", "pictures", "pic", "pics", "image", "images",
          "show", "find", "all", "of", "my", "our", "together", "both"}
WEAK = {"in", "at", "on", "the", "a", "an", "to", "from", "during", "by"}
VIDEO_WORDS = {"video", "videos", "clip", "clips"}
ME_WORDS = ["me", "myself", "i"]
# media types (collections) people search for; checked as phrases before the words are split
MEDIA_TYPES = [(r"live ?photos?", "live"), (r"selfies?", "selfies"), (r"screen ?shots?", "screenshots"),
               (r"panoramas?|panos?", "panoramas"), (r"portraits?(?: mode)?", "portrait"), (r"slo-?mo|slow[- ]motion", "slomo"),
               (r"time-?lapses?", "timelapse"), (r"bursts?", "bursts"), (r"raw(?: photos?)?", "raw")]


@dataclass
class Parsed:
    person_ids: list[str] = field(default_factory=list)
    text: str = ""
    year: int | None = None
    videos_only: bool = False
    collection: str | None = None  # "selfies", "screenshots", ... (see MEDIA_TYPES)
    place: str | None = None       # a place collection: "in:np" (Nepal), "in:np:pokhara"
    place_name: str = ""
    unknown_me: bool = False  # user typed "me" but hasn't marked themselves yet


def parse(q: str, people: list[dict], email: str | None, places: dict[str, tuple[str, str]] | None = None) -> Parsed:
    """places: {lower-case name: (collection key, name)} of the places the household has photos from."""
    out = Parsed()
    s = " " + q.lower().strip() + " "

    year = re.search(r"\b(19[5-9]\d|20\d\d)\b", s)
    if year:
        out.year = int(year.group(1))
        s = s[: year.start()] + " " + s[year.end():]

    for pattern, coll in MEDIA_TYPES:
        m = re.search(r"(?<![\w'])(?:" + pattern + r")(?![\w'])", s)
        if m:
            out.collection = coll
            s = s[: m.start()] + " " + s[m.end():]
            break

    # alias -> person id; longest aliases first so "my son" beats "son"
    alias: dict[str, str] = {}
    me_pid = None
    for p in people:
        if p.get("hidden") or p.get("merged_into"):
            continue
        for a in [p.get("name", "")] + list(p.get("aliases", [])):
            a = a.strip().lower()
            if a:
                alias.setdefault(a, p["id"])
        if email and email.lower() in [e.lower() for e in p.get("me_for", [])]:
            me_pid = p["id"]
    for w in ME_WORDS:
        if me_pid:
            alias.setdefault(w, me_pid)

    for a in sorted(alias, key=len, reverse=True):
        pat = re.compile(r"(?<![\w'])" + re.escape(a) + r"(?:'s)?(?![\w'])")
        if pat.search(s):
            if alias[a] not in out.person_ids:
                out.person_ids.append(alias[a])
            s = pat.sub(" ", s)
    if not me_pid and re.search(r"(?<![\w'])(me|myself)(?![\w'])", s):
        out.unknown_me = True
        s = re.sub(r"(?<![\w'])(me|myself)(?![\w'])", " ", s)

    for name in sorted(places or {}, key=len, reverse=True):  # longest first: "new york" before "york"
        pat = re.compile(r"(?<![\w'])" + re.escape(name) + r"(?![\w'])")
        if pat.search(s):
            out.place, out.place_name = places[name]
            s = pat.sub(" ", s)
            break

    words = re.findall(r"[\w'-]+", s)
    if any(w in VIDEO_WORDS for w in words):
        out.videos_only = True
    words = [w for w in words if w not in FILLER and w not in VIDEO_WORDS]
    # drop leading/trailing weak words ("in the park" -> keep; "in the" -> nothing)
    while words and words[0] in WEAK and all(x in WEAK for x in words):
        words.pop(0)
    out.text = " ".join(words).strip()
    return out
