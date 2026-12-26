"""A soundtrack's registered cues and the musical decisions they share."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
import json
import math
import sqlite3
from statistics import median

from . import config, harmony
from .model import Project
from .theory import Key


def signature(p: Project) -> dict:
    sig = {"key": p.key, "tempo": p.tempo_map().bpm_at(0), "meter": "/".join(map(str, p.time_sig))}
    parts = harmony.parts(p)
    pitched = [part for part in parts if part.notes and not part.drums]
    palette = set()
    attacks = Counter()
    for track, part in zip((t for t in p.tracks if t.kind == "midi" and not t.mute), parts):
        if not part.notes:
            continue
        device = track.instrument.label() if track.instrument else track.name
        color = track.role or device
        palette.add(color.casefold())
        if part.role == "lead" or (len(pitched) == 1 and pitched[0] is part):
            sig["lead"] = (device if color.casefold() in {"lead", "melody"} else color).casefold()
            line = part.line(top=True)[:8]
            if len(line) >= 4:
                sig["opening_intervals"] = [b[2] - a[2] for a, b in zip(line, line[1:])]
                sig["opening_rhythm"] = [round(b[0] - a[0], 3) for a, b in zip(line, line[1:])]
        attacks.update(round(a, 5) for a in part.starts)
    if palette:
        sig["palette"] = sorted(palette)
    if len(attacks) >= 4:
        beats = sorted(attacks)
        sig["onset_spacing"] = round(median(b - a for a, b in zip(beats, beats[1:])), 3)
        # Count attacks across equal quarters, including other parts joining an established pulse.
        end = max(p.end, beats[-1] + 0.001)
        counts = [0] * 4
        for b, count in attacks.items():
            counts[max(0, min(3, int(4 * b / end)))] += count
        sig["density_shape"] = [round(n / max(counts), 2) for n in counts]
    for axis in ("form", "rhythm", "shape"):
        if isinstance(p.brief.get(axis), str) and p.brief[axis].strip():
            sig[axis] = p.brief[axis].strip()
    return sig


def plan_signature(plan: dict) -> dict:
    sig = {}
    for axis, value in plan.items():
        if axis == "tempo":
            value = float(value)
            if not math.isfinite(value) or value <= 0:
                raise ValueError("tempo must be positive and finite")
        elif axis == "key" and isinstance(value, str):
            value = Key(value).text
        elif axis == "palette":
            if not isinstance(value, list) or not value or not all(isinstance(v, str) and v.strip() for v in value):
                raise ValueError("palette must list instrument families or device labels")
            value = sorted({v.strip().casefold() for v in value})
        elif axis in {"meter", "lead", "form", "rhythm", "shape"} and isinstance(value, str) and value.strip():
            value = value.strip()
        else:
            raise ValueError(f"Invalid plan axis {axis!r}. Use key, tempo, meter, lead, palette, form, rhythm or shape.")
        sig[axis] = value
    if not sig:
        raise ValueError("Supply at least one plan axis")
    return sig


def _similar(axis, a, b):
    if axis == "palette":
        return len(set(a) & set(b)) / len(set(a) | set(b)) >= 0.6
    if axis in {"tempo", "onset_spacing"}:
        return abs(a - b) <= max(a, b) * (0.08 if axis == "tempo" else 0.15)
    if axis == "density_shape":
        return max(abs(x - y) for x, y in zip(a, b)) <= 0.25
    if axis in {"opening_intervals", "opening_rhythm"}:
        return a == b
    if axis == "key":
        left, right = Key(a), Key(b)
        return (left.tonic, left.intervals) == (right.tonic, right.intervals)
    return a.casefold() == b.casefold()


def catalog(soundtrack: str, action: str, cue: str, sig: dict, theme: str | None) -> dict:
    soundtrack, cue = soundtrack.strip().casefold(), cue.strip().casefold()
    theme = theme.strip().casefold() if theme is not None else None
    if not soundtrack or (action == "save" and not cue):
        raise ValueError("Give the soundtrack and saved cue a name")
    config.HOME.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(config.HOME / "cues.sqlite3", timeout=10)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS cues
                   (soundtrack TEXT, cue TEXT, theme TEXT, signature TEXT, PRIMARY KEY(soundtrack, cue))""")
        if action == "save":
            db.execute("""INSERT INTO cues VALUES (?, ?, ?, ?)
                       ON CONFLICT(soundtrack, cue) DO UPDATE SET signature=excluded.signature,
                       theme=coalesce(excluded.theme, cues.theme)""", (soundtrack, cue, theme, json.dumps(sig)))
        entries = db.execute("SELECT cue, theme, signature FROM cues WHERE soundtrack=? ORDER BY cue",
                             (soundtrack,)).fetchall()
    if action == "list":
        return {"soundtrack": soundtrack, "cues": [{"cue": name, "theme": group, "signature": json.loads(raw)}
                                                   for name, group, raw in entries]}
    if theme is None:
        theme = next((group for name, group, _ in entries if name == cue), None)
    matches = []
    for name, group, raw in entries:
        if name == cue:
            continue
        other = json.loads(raw)
        common = sorted(sig.keys() & other.keys())
        shared = [axis for axis in common if _similar(axis, sig[axis], other[axis])]
        matches.append({"cue": name, "related_theme": bool(theme and theme == group), "shared": shared,
                        "different": [a for a in common if a not in shared], "compared": len(common),
                        "similarity": round(len(shared) / len(common), 2) if common else None})
    matches.sort(key=lambda m: (-(m["similarity"] if m["similarity"] is not None else -1), -m["compared"], m["cue"]))
    return {"soundtrack": soundtrack, "cue": cue, "saved": action == "save", "signature": sig,
            "compared_cues": len(matches), "closest": matches[:8]}
