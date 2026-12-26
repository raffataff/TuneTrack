"""Performance measurements on written MIDI, before rendering or mix processing."""
from __future__ import annotations

from itertools import groupby
from statistics import mean, pstdev

from . import harmony
from .model import Project, Track


def measure(p: Project, track: Track, start: float, end: float | None, grid: float) -> dict:
    tm = p.tempo_map()
    stop = float("inf") if end is None else end
    notes = []
    lanes = {"11": [], "64": []}
    for clip in track.clips:
        if clip.muted or clip.kind != "midi":
            continue
        for n in clip.notes:
            at = clip.start + n.start
            off = clip.start + min(n.end, clip.length + 8)
            if start <= at < stop and n.start < clip.length - 1e-9 and off > at and n.vel > 0:
                notes.append((at, n.pitch, off, n.vel))
        for lane, events in lanes.items():
            events.extend((clip.start + b, v) for b, v in clip.cc.get(lane, []) if clip.start + b < stop)
    notes.sort()
    velocities = [n[3] for n in notes]
    examples = {}
    gaps, overlaps = [], []
    touches = restrikes = 0
    drums = harmony._is_drums(track)
    previous = {}
    offsets = []
    for at, group in groupby(notes, key=lambda n: n[0]):
        offsets.append(1000 * (tm.sec(at) - tm.sec(round(at / grid) * grid)))
        if drums:
            continue
        current = {pitch: off for _, pitch, off, _ in group}
        # Chords have no single next voice. Compare their repeated pitches only.
        pairs = [(pitch, previous[pitch], True) for pitch in current if pitch in previous]
        if not pairs and len(previous) == len(current) == 1:
            pairs = [(next(iter(current)), next(iter(previous.values())), False)]
        for pitch, off, repeated in pairs:
            gap = 1000 * (tm.sec(at) - tm.sec(off))
            if abs(gap) > 350:  # a rest or a held backing voice, outside the local articulation window
                continue
            if abs(gap) <= 3:
                touches += 1
                if not repeated:
                    continue
                restrikes += 1
                kind = "restrike"
            elif gap > 0:
                gaps.append(gap)
                kind = "gap"
            else:
                overlaps.append(-gap)
                kind = "overlap"
            samples = examples.setdefault(kind, [])
            if len(samples) < 4:
                samples.append({"at": p.fmt_pos(at), "pitch": pitch, "gap_ms": round(gap, 1)})
        previous = current

    # A CC lane keeps its value across clips and across the start of a selected section.
    motion = presses = 0
    for lane, events in lanes.items():
        last = None if lane == "11" else 0
        for at, value in sorted(events, key=lambda event: event[0]):
            if at >= start and last is not None:
                if lane == "11":
                    motion += abs(value - last)
                elif last < 64 <= value:
                    presses += 1
            last = value
    return {"id": track.id, "track": track.name, "notes": len(notes),
            "velocity_span": max(velocities) - min(velocities) if velocities else None,
            "timing_spread_ms": round(pstdev(offsets), 2) if offsets else None,
            "mean_abs_grid_offset_ms": round(mean(map(abs, offsets)), 2) if offsets else None,
            "cc11_movement": motion, "pedal_presses": presses, "line_measured": not drums,
            "gaps": len(gaps), "overlaps": len(overlaps), "touching": touches, "restrikes": restrikes,
            "mean_gap_ms": round(mean(gaps), 2) if gaps else None,
            "mean_overlap_ms": round(mean(overlaps), 2) if overlaps else None, "examples": examples}
