"""compare(): what changed between two versions of a song, in the notes, the settings and the sound.

listen() judges one mix on its own. "Darker", "softer drums", "same tune" are questions about two, and a version can
pass every check of listen() without having become what was asked for. So both are rendered and measured here, and
what stayed the same is said as plainly as what moved.

Levels are K-weighted and relative, so a different loudness target or master chain does not read as every part
having moved: a part against all parts together (before the master chain, a part in a group bus with what the bus does
to it), a section against its song. Brightness is that of the finished mix.
"""
from __future__ import annotations

import copy
import math
from collections import Counter

import numpy as np

from . import analysis, takes
from .engine import Renderer
from .listening import _db, _k_weight, _span_lufs, mix_summary, section_spans
from .model import Project

STEP_DB = 1.0       # the least level change a listener notices in a mix
TONE_STEP_DB = 1.5  # the same for one octave of the whole mix
BRIGHT_STEP = 0.08  # spectral centroid: less than this is "about the same"
FLOOR_DB = -40.0    # a part further under the rest than this is not heard
CLEAR_DB = -30.0    # and one above this is


# ---- which track is which -------------------------------------------------------------------------------------------

def pair_tracks(before: dict, after: dict) -> dict[str, str]:
    """{track id before: track id after}. By name; by id too where the two share a history (a copy, a take, an older
    revision), so a renamed track is still itself. In unrelated songs an id says nothing."""
    def names(doc):
        n = Counter(t["name"].casefold() for t in doc.get("tracks", []))
        return {t["name"].casefold(): t["id"] for t in doc.get("tracks", []) if n[t["name"].casefold()] == 1}

    kind = {t["id"]: t.get("kind", "midi") for t in after.get("tracks", [])}
    b, a = names(before), names(after)
    out = {i: a[n] for n, i in b.items() if n in a}
    same_id = sum(x == y for x, y in out.items())
    if out and same_id * 2 >= len(out):
        for t in before.get("tracks", []):
            i = t["id"]
            if i not in out and kind.get(i) == t.get("kind", "midi") and i not in out.values():
                out[i] = i
    return out


def _aligned(before: dict, after: dict, pairs: dict[str, str]) -> dict:
    """The document before, with its tracks under the ids they have after."""
    doc = copy.deepcopy(before)
    takes._rename_ids(doc, {t["id"]: pairs.get(t["id"], f"before:{t['id']}") for t in doc.get("tracks", [])})
    return doc


# ---- notes and settings ---------------------------------------------------------------------------------------------

def note_changes(before: dict, after: dict) -> dict:
    """Whether it is still the same music: pitches and timing apart from how hard they are played."""
    old = {t["id"]: t for t in before.get("tracks", [])}
    bpb = takes._bpb(after)
    rewritten, played, same = {}, {}, []
    for t in after.get("tracks", []):
        b = old.get(t["id"])
        if b is None:
            continue
        x, y = takes._abs_notes(b.get("clips", [])), takes._abs_notes(t.get("clips", []))
        if not x and not y:
            continue
        if x == y:
            same.append(t["name"])
            continue
        bare = [Counter(), Counter()]
        for c, notes in zip(bare, (x, y)):
            for n, k in notes.items():
                c[n[:3]] += k
        if bare[0] == bare[1]:
            mean = [sum(n[3] * k for n, k in v.items()) / sum(v.values()) for v in (x, y)]
            played[t["name"]] = f"velocity {mean[0]:.0f} -> {mean[1]:.0f} on average"
        else:
            bars = set().union(*(takes._bars(n[1], n[1] + n[2], bpb)
                                 for n in (bare[0] - bare[1]) + (bare[1] - bare[0])))
            rewritten[t["name"]] = (f"bars {takes._fmt_bars(bars)} (+{sum((bare[1] - bare[0]).values())} "
                                    f"-{sum((bare[0] - bare[1]).values())} notes)")
    out: dict = {}
    if rewritten:
        out["rewritten"] = rewritten
    if played:
        out["same_notes_played_differently"] = played
    if same:
        out["identical"] = same
    return out


def _value(v) -> str:
    return "default" if v is None else f"{v:g}" if isinstance(v, (int, float)) and not isinstance(v, bool) else takes._brief(v)


def _settings(b: dict, a: dict) -> list[str]:
    """What differs between two devices of the same kind."""
    x, y = b.get("params") or {}, a.get("params") or {}
    out = [f"{k} {_value(x.get(k))} -> {_value(y.get(k))}" for k in dict.fromkeys([*x, *y]) if x.get(k) != y.get(k)]
    x, y = b.get("automation") or {}, a.get("automation") or {}
    out += [f"{k} curve changed" for k in dict.fromkeys([*x, *y]) if x.get(k) != y.get(k)]
    if bool(b.get("bypass")) != bool(a.get("bypass")):
        out.append("switched off" if a.get("bypass") else "switched on")
    if any(b.get(k) != a.get(k) for k in ("sidechain", "state", "patch", "engine")):
        out.append("its " + ", ".join(k for k in ("sidechain", "state", "patch", "engine") if b.get(k) != a.get(k))
                   + " changed")
    return out


def chain_changes(before: list | None, after: list | None) -> list[str]:
    """Effects added, removed and set differently, one line each."""
    b, a = [d for d in before or []], [d for d in after or []]
    key = lambda d: (d.get("type"), d.get("name"))  # noqa: E731
    # longest common run of the same effects in the same order: what is left over was added or removed
    n, m = len(b), len(a)
    best = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            best[i][j] = 1 + best[i + 1][j + 1] if key(b[i]) == key(a[j]) else max(best[i + 1][j], best[i][j + 1])
    out, i, j = [], 0, 0
    while i < n or j < m:
        if i < n and j < m and key(b[i]) == key(a[j]):
            diff = _settings(b[i], a[j])
            if diff:
                out.append(f"{a[j]['name']}: {', '.join(diff)}")
            i, j = i + 1, j + 1
        elif j >= m or (i < n and best[i + 1][j] >= best[i][j + 1]):
            out.append(f"{b[i]['name']} removed")
            i += 1
        else:
            said = ", ".join(f"{k} {_value(v)}" for k, v in (a[j].get("params") or {}).items())
            out.append(f"{a[j]['name']} added" + (f" ({said})" if said else ""))
            j += 1
    return out


def edits(before: dict, after: dict) -> list[str]:
    """Every setting that differs: takes.changes() with the effects spelled out, less the notes (note_changes)."""
    old = {t["id"]: t for t in before.get("tracks", [])}
    now = {t["name"]: t for t in after.get("tracks", [])}
    out = []
    for c in takes.changes(before, after):
        where, what = c["where"], c["what"]
        if where in ("name", "brief") or what == "order changed" or what.startswith("notes changed"):
            continue
        t = now.get(where)
        b = old.get(t["id"]) if t else None
        if where == "master / fx":
            lines = chain_changes((before.get("master") or {}).get("fx"), (after.get("master") or {}).get("fx"))
            out += [f"master: {x}" for x in lines]
        elif b and what == "fx changed":
            out += [f"{where}: {x}" for x in chain_changes(b.get("fx"), t.get("fx"))]
        elif b and what == "sends changed":
            name = {x["id"]: x["name"] for x in [*before.get("tracks", []), *after.get("tracks", [])]}
            x, y = ({s["to"]: s.get("db", -12) for s in d.get("sends", [])} for d in (b, t))
            out += [f"{where}: send to {name.get(k, k)} {_value(x[k]) if k in x else 'none'} -> "
                    f"{_value(y[k]) if k in y else 'none'}" for k in dict.fromkeys([*x, *y]) if x.get(k) != y.get(k)]
        elif b and what.startswith("instrument settings"):
            out.append(f"{where}: instrument {', '.join(_settings(b.get('instrument') or {}, t.get('instrument') or {}))}")
        else:
            out.append(f"{where}: {what}")
    return out


# ---- the sound ------------------------------------------------------------------------------------------------------

def _centroid(mono: np.ndarray, sr: int) -> float | None:
    from scipy.signal import welch
    if len(mono) < 256:
        return None
    f, pw = welch(mono, sr, nperseg=min(8192, len(mono)))
    return float((f * pw).sum() / pw.sum()) if pw.sum() > 1e-20 else None


def measure(p: Project, span: tuple[float, float] | None = None, section_bars: int | None = None) -> dict:
    """One version's sound: the whole (or the span), its sections, and each part in both by track id."""
    r = Renderer(p)
    rep = r.run()
    try:
        sr, tm, bpb = r.sr, r.tm, p.beats_per_bar
        end = max(p.end, bpb)
        lo, hi = span or (0.0, end)
        hi = min(hi, end)
        n = r.master.shape[1]
        at = lambda beat: max(0, min(n, int(round(tm.sec(beat) * sr))))  # noqa: E731
        a0, a1 = at(lo), at(hi)
        kw = _k_weight(r.master, sr)
        secs = [(name, max(s, lo), min(e, hi)) for name, s, e in section_spans(p, end, section_bars)
                if e > lo + 1e-6 and s < hi - 1e-6]
        bars = [(b * bpb, min(hi, (b + 1) * bpb)) for b in range(int(lo // bpb), math.ceil(hi / bpb - 1e-9))]
        rows = [(at(s), at(e)) for _, s, e in secs] + [(at(max(s, lo)), at(e)) for s, e in bars]

        # each part's energy in every row, then as it leaves the group bus it runs through
        power: dict[str, np.ndarray] = {}
        for tid, sig in r.post.items():
            if float(np.abs(sig).max(initial=0)) > 1e-6:
                k = _k_weight(sig, sr)
                power[tid] = np.array([float((k[:, a:b] ** 2).sum()) for a, b in rows])
        by_id = {t.id: t for t in p.tracks}
        buses = {t.id for t in p.tracks if t.kind == "bus"}
        fed = {b: [t.id for t in p.tracks if t.output == b and t.id in power] for b in buses}

        def gain(tid: str, seen: tuple = ()) -> np.ndarray:
            bus = by_id[tid].output
            if bus not in buses or bus in seen:
                return np.ones(len(rows))
            if bus not in power:
                return np.zeros(len(rows))
            into = sum(power[x] for x in fed[bus])
            return power[bus] / np.maximum(into, 1e-20) * gain(bus, (*seen, bus))

        level = {tid: v * gain(tid) for tid, v in power.items()}
        whole = sum((v for tid, v in power.items() if by_id[tid].output not in buses), np.zeros(len(rows)))
        k = len(secs)

        def over(part: np.ndarray, all_: np.ndarray) -> float | None:
            v = _db(float(part.sum()) / max(float(all_.sum()), 1e-20))
            return v if v >= FLOOR_DB else None

        parts = {}
        for tid, v in level.items():
            on = v[k:] > max(float(v[k:].max(initial=0)) * 10 ** -2.5, 1e-12)  # the bars it plays in
            parts[tid] = {"level": over(v[k:][on], whole[k:][on]) if on.any() else None,
                          "sections": [over(v[i:i + 1], whole[i:i + 1]) for i in range(k)]}
        seg = r.master[:, a0:a1]
        mix = mix_summary(seg, sr) if a1 - a0 >= sr // 2 and float(np.abs(seg).max(initial=0)) > 1e-6 else None
        lu = analysis.lufs(seg, sr) if mix else None
        out = []
        for (name, s, e), (a, b) in zip(secs, rows):
            v = _span_lufs(kw, a, b)
            out.append({"name": name, "bars": f"{int(s // bpb) + 1}-{math.ceil(e / bpb - 1e-9)}",
                        "level": None if v is None or lu is None else v - lu,
                        "bright": _centroid(r.master[:, a:b].mean(axis=0), sr)})
        return {"mix": mix, "seconds": tm.sec(hi) - tm.sec(lo), "sections": out, "parts": parts,
                "target": float(p.master.get("target_lufs", -16.0)), "warnings": rep["warnings"]}
    finally:
        r.close()


def _moved(b: float | None, a: float | None) -> float | str | None:
    """The change between two levels: dB, "now heard" / "no longer heard", or None when nothing can be said."""
    if b is None or a is None:
        if (a if b is None else b) is None or (a if b is None else b) < CLEAR_DB:
            return None
        return "now heard" if b is None else "no longer heard"
    return None if max(a, b) < CLEAR_DB else round(a - b, 1) + 0.0  # never -0.0


def _bright(b: float | None, a: float | None) -> str | None:
    if not b or not a:
        return None
    x = a / b - 1
    word = "about the same" if abs(x) < BRIGHT_STEP else f"{abs(x) * 100:.0f}% {'darker' if x < 0 else 'brighter'}"
    return f"{b:.0f} -> {a:.0f} Hz, {word}"


def sound_changes(b: dict, a: dict, pairs: dict[str, str], names: dict[str, str]) -> dict:
    """measure() of two versions side by side. names: track id after -> its name."""
    x, y = b["mix"], a["mix"]
    if not x or not y:
        return {"sound": f"the version {'before' if not x else 'after'} is silent here: only notes and settings compared"}
    clock = lambda s: f"{int(round(s)) // 60}:{int(round(s)) % 60:02d}"  # noqa: E731
    mix = {"length": f"{clock(b['seconds'])} -> {clock(a['seconds'])}" if abs(a["seconds"] - b["seconds"]) >= 1 else "same",
           "loudness": f"{b['target']:g} -> {a['target']:g} LUFS" if abs(a["target"] - b["target"]) >= 0.1 else "same target",
           "brightness": _bright(x["brightness_hz"], y["brightness_hz"])}
    tone = {k: round(v - x["tone_db"][k], 1) for k, v in y["tone_db"].items()
            if max(v, x["tone_db"][k]) >= -45 and abs(v - x["tone_db"][k]) >= TONE_STEP_DB}
    mix["tone_db"] = tone or "same in every octave"
    for key, name, step, up, down in (("crest_db", "punch", 1.0, "punchier", "denser"),
                                      ("loudness_range_lu", "level_range", 1.0, "moves more", "steadier"),
                                      ("stereo_correlation", "width", 0.05, "narrower", "wider")):
        if x.get(key) is None or y.get(key) is None:
            continue
        d = y[key] - x[key]
        mix[name] = "about the same" if abs(d) < step else f"{up if d > 0 else down} ({key} {x[key]:g} -> {y[key]:g})"

    back = {v: k for k, v in pairs.items()}
    parts, same = {}, []
    for tid, now in a["parts"].items():
        was = b["parts"].get(back.get(tid, ""))
        if tid in back:
            d = _moved(was and was["level"], now["level"])
            if d is None:
                continue
            if isinstance(d, str) or abs(d) >= STEP_DB:
                parts[tid] = d
            else:
                same.append(names[tid])
    for old, new in pairs.items():
        if new not in a["parts"] and old in b["parts"] and _moved(b["parts"][old]["level"], None):
            parts[new] = "no longer heard"
    out: dict = {"mix": mix, "parts_db": {names[i]: d for i, d in
                                          sorted(parts.items(), key=lambda kv: -abs(kv[1]) if not isinstance(kv[1], str) else -99)}}
    if same:
        out["parts_same_level"] = same

    seen: Counter = Counter()
    then = {}
    for i, s in enumerate(b["sections"]):
        then[(s["name"], seen[s["name"]])] = i
        seen[s["name"]] += 1
    seen.clear()
    rows, only = [], []
    for j, s in enumerate(a["sections"]):
        i = then.pop((s["name"], seen[s["name"]]), None)
        seen[s["name"]] += 1
        if i is None:
            only.append(s["name"])
            continue
        o = b["sections"][i]
        row = {"name": s["name"], "bars": s["bars"] if s["bars"] == o["bars"] else f"{o['bars']} -> {s['bars']}",
               "brightness": _bright(o["bright"], s["bright"])}
        if s["level"] is not None and o["level"] is not None and abs(s["level"] - o["level"]) >= STEP_DB:
            row["level_in_song_db"] = round(s["level"] - o["level"], 1)
        apart = {}
        for tid in a["parts"]:
            old = back.get(tid)
            if old not in b["parts"]:
                continue
            d = _moved(b["parts"][old]["sections"][i], a["parts"][tid]["sections"][j])
            all_ = _moved(b["parts"][old]["level"], a["parts"][tid]["level"])
            if d is not None and (isinstance(d, str) or isinstance(all_, str) or abs(d - (all_ or 0)) >= STEP_DB):
                apart[names[tid]] = d
        if apart:
            row["parts_db"] = apart
        rows.append(row)
    out["sections"] = rows
    if only:
        out["sections_added"] = only
    if then:
        out["sections_gone"] = [n for n, _ in then]
    return out


# ---- the report -----------------------------------------------------------------------------------------------------

def report(before: Project, after: Project, spans: tuple = (None, None)) -> dict:
    """What `after` changed. spans: the range to hear in each, in beats; notes and settings are always the whole."""
    b_doc, a_doc = before.to_json(), after.to_json()
    pairs = pair_tracks(b_doc, a_doc)
    old = _aligned(b_doc, a_doc, pairs)
    bars = None if before.markers and after.markers else 8  # sections by name need markers on both sides
    b = measure(before, spans[0], bars)
    a = measure(after, spans[1], bars)
    names = {t.id: t.name for t in after.tracks}
    out = {"before": f"{before.name} (revision {before.rev})", "after": f"{after.name} (revision {after.rev})",
           "notes": note_changes(old, a_doc), **sound_changes(b, a, pairs, names), "edits": edits(old, a_doc)}
    new = [w for w in a["warnings"] if w not in b["warnings"]]
    if new:
        out["new_warnings"] = new
    return out
