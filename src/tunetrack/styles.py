"""Genre style sheets: how each seat does one genre properly. One markdown file per style in `skill/styles/`: a
front matter (title, the genre words that pick it, one line about it) and a section per seat (`## composer`).

A session has a main style and may have a second one to borrow from (`blend`): `brief["style"]` and
`brief["style2"]` when the Producer or the user set them ("none" for none), else what the words of
`brief["genre"]` name. A launched agent's brief carries its seat's section of both. `craft.GENRES` stays the overview
every seat that plans or chooses sounds reads; a sheet is the detail for the seat doing the work.

The words of a sheet's front matter:
  match    names the genre ("synthwave").
  loose    fits, but says little beside a real genre name ("electronic", "epic"): main only when no `match` word is
           there; can still be the second style.
  setting  a mood, place or instrument ("dark", "space"): counts only when the genre holds nothing else, so
           "space rock" is rock and "dark polka" gets no sheet instead of the horror one.
  leads    "yes" for a style that is the sound of the whole piece wherever it stands: "lo-fi jazz" is lo-fi.
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from . import config

DIR = config.ROOT / "skill" / "styles"
LEVELS = ("match", "loose", "setting")
_cache: dict = {"key": None, "styles": {}, "phrases": {}}


def _parse(text: str) -> dict:
    meta, body = {}, text
    m = re.match(r"---\s*\n(.*?)\n---\s*\n", text, re.S)
    if m:
        body = text[m.end():]
        for line in m.group(1).splitlines():
            k, _, v = line.partition(":")
            if v.strip():
                meta[k.strip()] = v.strip()
    sections: dict[str, str] = {}
    for part in re.split(r"^## +", body, flags=re.M)[1:]:
        head, _, rest = part.partition("\n")
        if rest.strip():
            sections[head.strip().lower()] = rest.strip()
    return {"title": meta.get("title", ""), "about": meta.get("about", ""), "leads": meta.get("leads") == "yes",
            **{k: [w.strip().lower() for w in meta.get(k, "").split(",") if w.strip()] for k in LEVELS},
            "sections": sections}


def styles() -> dict[str, dict]:
    """Every style sheet by name (its file's stem), read again when a file changes."""
    files = sorted(DIR.glob("*.md")) if DIR.is_dir() else []
    key = tuple((f.name, f.stat().st_mtime_ns) for f in files)
    if key != _cache["key"]:
        out = {}
        for f in files:
            s = _parse(f.read_text(encoding="utf-8"))
            s["title"] = s["title"] or f.stem
            out[f.stem] = s
        _cache.update(key=key, styles=out, phrases=_phrases(out))
    return _cache["styles"]


def names() -> list[str]:
    return list(styles())


def style_list() -> list[dict]:
    """The styles a session can be set to: name, title, one line about it, the genre words that pick it;
    by title."""
    return [{"name": k, "title": s["title"], "about": s["about"], "match": s["match"] + s["loose"]}
            for k, s in sorted(styles().items(), key=lambda kv: kv[1]["title"].lower())]


def check(name) -> str | None:
    """A style as stored in a brief: a known name, "none" for no sheet, or None to go by the genre ("", "auto")."""
    n = str(name or "").strip().lower()
    if n in ("", "auto"):
        return None
    if n != "none" and n not in styles():
        raise ValueError(f"Unknown style {name!r}: one of {', '.join(names())}, none (no sheet) or auto (by the genre)")
    return n


# ---- reading a genre

NOT = {"no", "not", "non", "without", "minus"}  # "synthwave, no rock"
SPLIT = {"|", "and", "with", "meets", "plus", "x", "vs"}  # what comes first is the main style: "rock with strings"
FILLER = {"a", "an", "the", "of", "in", "for", "to", "style", "styled", "music", "song", "track", "theme", "tune", "loop",
          "cue", "score", "soundtrack", "game", "menu", "main", "level", "slow", "fast", "vibe", "vibes", "feel", "very",
          "background"}


def _tokens(text: str) -> list[str]:
    """Lower-case words; "|" where punctuation divides the genre ("synthwave / rock", "film score, rock")."""
    s = re.sub(r"[/,;:+()\[\].|\u2013\u2014]|\s-\s", " | ", str(text).lower())
    return re.sub(r"[^a-z0-9&|]+", " ", s).replace(" & ", " and ").split()


def _phrases(sheets: dict) -> dict[tuple, tuple]:
    """Every genre phrase, as words -> (style, level)."""
    out = {}
    for name, s in sheets.items():
        out.update({tuple(_tokens(w)): (name, lv) for lv in reversed(LEVELS) for w in s[lv]})
    return out


def _hits(genre) -> tuple[list[dict], bool]:
    """The styles a genre's words name, in order: style, word, level and which part of the genre it stands in. The
    longest phrase wins ("lo-fi hip hop" is not hip hop). And whether every word was understood."""
    styles()  # fills the phrase table
    known, toks, out = _cache["phrases"], _tokens(genre), []
    longest = max(map(len, known), default=0)
    i, part, whole, off = 0, 0, True, False
    while i < len(toks):
        n = next((n for n in range(min(longest, len(toks) - i), 0, -1) if tuple(toks[i:i + n]) in known), 0)
        if n:
            name, level = known[tuple(toks[i:i + n])]
            if not off:
                out.append({"style": name, "word": " ".join(toks[i:i + n]), "level": level, "part": part})
        elif toks[i] in SPLIT:
            part += 1
        elif toks[i] not in FILLER | NOT:
            whole = False
        off = toks[i] in NOT
        i += n or 1
    return out, whole


def _most(hits: list[dict]) -> dict:
    """The style with the most words, then the first."""
    count = Counter(h["style"] for h in hits)
    return max(hits, key=lambda h: count[h["style"]])


def _read(genre) -> tuple[dict | None, list[dict]]:
    """The hit that names the main style, and the others that could be the second, best first. In English the
    genre is the last word of its phrase ("orchestral rock", "space funk") and the main one is said first
    ("rock with electronic")."""
    hits, whole = _hits(genre)
    named, loose = ([h for h in hits if h["level"] == lv] for lv in LEVELS[:2])
    if named:
        first = [h for h in named if h["part"] == named[0]["part"]]
        main = ([h for h in first if styles()[h["style"]]["leads"]] or first)[-1]
    elif loose:
        main = _most(loose)
    else:
        return (_most(hits) if hits and whole else None), []
    return main, [h for h in named + loose if h["style"] != main["style"]]


def _resolve(brief: dict | None) -> tuple[dict | None, dict | None]:
    """The main and the second style as hits; one that was set by hand has no "word"."""
    brief = brief or {}
    st, st2 = (str(brief.get(k) or "").strip().lower() for k in ("style", "style2"))
    if st == "none":
        return None, None
    main, others = _read(brief.get("genre") or "")
    if st in styles():
        # the user chose the main one: only a genre the text names outright is added to it unasked
        others = [h for h in ([main] if main else []) + others if h["style"] != st and h["level"] == "match"]
        main = {"style": st}
    second = {"style": st2} if st2 in styles() else None if st2 == "none" else next(iter(others), None)
    if main is None:
        return second, None
    return main, second if second and second["style"] != main["style"] else None


def blend(brief: dict | None) -> tuple[str | None, str | None]:
    """The main style of a brief and the second one it borrows from; None where there is none."""
    main, second = _resolve(brief)
    return main and main["style"], second and second["style"]


def pick(brief: dict | None) -> str | None:
    """The main style of a brief, None when nothing fits."""
    return blend(brief)[0]


def label(brief: dict | None) -> str:
    """The sheets a session works from in a few words: "Rock, with Synthwave", or "none"."""
    return ", with ".join(styles()[n]["title"] for n in blend(brief) if n) or "none"


def style_match(genre: str = "", style: str = "", style2: str = "") -> dict:
    """What a genre and the two style settings come to, for the dialogs: main and second ({name, title}, None for
    none), what each would be on auto, and a line that says why."""
    brief = {"genre": genre, "style": style, "style2": style2}
    main, second = _resolve(brief)
    auto, _ = _resolve({"genre": genre})
    _, auto2 = _resolve({**brief, "style2": ""})

    def card(h):
        return h and {"name": h["style"], "title": styles()[h["style"]]["title"]}

    def why(h):
        return card(h)["title"] + (f' (from "{h["word"]}")' if h.get("word") else "")

    if main:
        note = why(main) + (f", with touches of {why(second)}" if second else "") + "."
    elif str(style or "").strip().lower() == "none":
        note = "No guide: the crew writes it from what it knows."
    elif str(genre or "").strip():
        note = f'No guide fits "{str(genre).strip()}": the crew writes it from what it knows, or pick the closest one.'
    else:
        note = "No genre yet: its words pick the guide."
    return {"main": card(main), "second": card(second), "auto": card(auto), "auto2": card(auto2), "note": note}


def section(name: str | None, seat: str, second: str | None = None) -> str:
    """What a seat reads for its session's styles: "Style: <title>." and its section of the main sheet, then its
    section of the second one, to borrow from. "" when there is nothing for it."""
    a, b = (styles().get(n or "") for n in (name, second))
    out = []
    if a and seat in a["sections"]:
        out.append(f"Style: {a['title']}.\n{a['sections'][seat]}")
    if a and b and seat in b["sections"]:
        out.append(f"Blended with {b['title']}: borrow what makes it recognisable (a sound, a groove, a harmonic "
                   f"colour). Where the two disagree, on tempo, form, drums or loudness, {a['title']} wins and nothing "
                   f"it asks for is a fault.\n{b['sections'][seat]}")
    return "\n\n".join(out)
