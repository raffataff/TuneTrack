"""Guitar (and bass) tab from MIDI parts: a playable string and fret for every note.

fret() places each group of notes that start together (an event) on the strings with a Viterbi search over the
fingerings each event allows: a fingering costs its stretch, how high up the neck it sits and its skipped strings;
moving between fingerings costs the hand's travel and cutting off a string that is still ringing. Notes the
instrument cannot reach move by octaves (whole part first, then note by note) and are marked as moved.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass

# open strings, lowest first (MIDI)
TUNINGS: dict[str, tuple[str, list[int]]] = {
    "standard": ("Standard E", [40, 45, 50, 55, 59, 64]),
    "drop_d": ("Drop D", [38, 45, 50, 55, 59, 64]),
    "half_down": ("E♭ standard", [39, 44, 49, 54, 58, 63]),
    "d_standard": ("D standard", [38, 43, 48, 53, 57, 62]),
    "drop_c": ("Drop C", [36, 43, 48, 53, 57, 62]),
    "dadgad": ("DADGAD", [38, 45, 50, 55, 57, 62]),
    "open_g": ("Open G", [38, 43, 50, 55, 59, 62]),
    "open_d": ("Open D", [38, 45, 50, 54, 57, 62]),
    "seven": ("7-string", [35, 40, 45, 50, 55, 59, 64]),
    "bass": ("Bass (4)", [28, 33, 38, 43]),
    "bass5": ("Bass (5)", [23, 28, 33, 38, 43]),
}
NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
MAX_FRET = 22
SAME = 1 / 48  # notes this close together start "together"
KEEP = 24  # fingerings kept per event


@dataclass
class _Ev:
    at: float
    notes: list[dict]  # {"p", "dur", "moved"}
    dropped: int = 0


def _pitch_name(p: int) -> str:
    return NAMES[p % 12]


def strings_of(tuning: str | list[int]) -> list[int]:
    if isinstance(tuning, str):
        if tuning not in TUNINGS:
            raise ValueError(f"unknown tuning {tuning!r}; one of {', '.join(TUNINGS)}")
        return list(TUNINGS[tuning][1])
    s = [int(x) for x in tuning]
    if not 3 <= len(s) <= 8:
        raise ValueError("a tuning has 3 to 8 strings")
    return sorted(s)


def _octave_fit(pitches: list[int], low: int, high: int) -> int:
    """The whole-part octave shift (in octaves) that leaves the fewest notes out of reach, where moving the whole part
    is only worth it to bring back a quarter of it; ties favour no shift, then up."""
    if not pitches:
        return 0
    each = max(1.0, 0.25 * len(pitches))

    def out(k):
        return sum(1 for p in pitches if not low <= p + 12 * k <= high) + abs(k) * each
    return min(range(-3, 4), key=lambda k: (out(k), abs(k), -k))


def _events(notes: list[tuple[int, float, float]], low: int, high: int, shift: int, n_str: int) -> list[_Ev]:
    evs: list[_Ev] = []
    for p, at, dur in sorted(notes, key=lambda n: (n[1], n[0])):
        q, moved = p + 12 * shift, 0
        while q < low:
            q += 12; moved += 1
        while q > high:
            q -= 12; moved -= 1
        if evs and at - evs[-1].at < SAME:
            ev = evs[-1]
            same = next((n for n in ev.notes if n["p"] == q), None)
            if same:  # a doubled note (octave folding can make one): keep the longer
                same["dur"] = max(same["dur"], dur)
                continue
            ev.notes.append({"p": q, "dur": dur, "moved": moved})
        else:
            evs.append(_Ev(at, [{"p": q, "dur": dur, "moved": moved}]))
    for ev in evs:
        ev.notes.sort(key=lambda n: n["p"])
        if len(ev.notes) > n_str:  # more notes than strings: keep the bass and the top
            keep = [ev.notes[0]] + ev.notes[-(n_str - 1):]
            ev.dropped += len(ev.notes) - len(keep)
            ev.notes = keep
    return evs


def _cost(fing: tuple) -> float:
    fr = [f for _, f in fing if f > 0]
    c = 0.0
    if fr:
        lo, hi = min(fr), max(fr)
        span = hi - lo
        if span > (4 if lo < 7 else 5):  # frets are narrower up the neck
            return float("inf")
        c += 0.25 * span * span + (0.6 if hi > 15 else 0)
    if len(fing) > 1:
        ss = sorted(s for s, _ in fing)
        c += 0.4 * sum(b - a - 1 for a, b in zip(ss, ss[1:]))
    return c


def _fingerings(pitches: list[int], strings: list[int], max_fret: int) -> list[tuple]:
    """Every way to put these pitches on distinct strings, cheapest first (pruned). Each: ((string, fret), ...) in
    the pitches' order."""
    opts = [[(s, p - o) for s, o in enumerate(strings) if 0 <= p - o <= max_fret] for p in pitches]
    out = []
    for combo in itertools.product(*opts):
        if len({s for s, _ in combo}) == len(combo):
            c = _cost(combo)
            if c < float("inf"):
                out.append((c, combo))
    out.sort(key=lambda x: x[0])
    return out[:KEEP]


def _place(ev: _Ev, strings: list[int], max_fret: int) -> list[tuple[float, tuple, list[dict]]]:
    """Candidate fingerings for an event, dropping inner notes if the whole chord cannot be played."""
    notes = ev.notes
    for drop in range(len(notes)):
        if drop == 0:
            subsets = [notes]
        else:  # keep the bass and the top as long as possible
            inner = list(range(1, len(notes) - 1)) or list(range(len(notes)))
            subsets = [[n for i, n in enumerate(notes) if i not in gone]
                       for gone in itertools.combinations(inner, min(drop, len(inner)))]
        found = []
        for sub in subsets:
            for c, fing in _fingerings([n["p"] for n in sub], strings, max_fret):
                found.append((c + 3 * drop, fing, sub))
        if found:
            found.sort(key=lambda x: x[0])
            return found[:KEEP]
    return []


def _hands(fing: tuple, top: int) -> list[tuple[int, float]]:
    """The index-finger frets (hand positions) a fingering can be played from, each with its cost: higher up the neck
    costs a little, and the little finger reaching past position + 3 costs a stretch. Open strings fit any."""
    fr = [f for _, f in fing if f > 0]
    if not fr:
        return [(p, 0.1 * p) for p in range(1, top + 1)]
    lo, hi = min(fr), max(fr)
    out = []
    for p in range(max(1, hi - (5 if lo >= 7 else 4)), lo + 1):
        stretch = hi - p - 3
        out.append((p, 0.1 * p + (0 if stretch <= 0 else (0.5 if p >= 7 else 1.0) * stretch)))
    return out


def _shift(pa: int, pb: int, gap: float) -> float:
    if pa == pb:
        return 0.0
    return (1.5 + 0.3 * abs(pa - pb)) * (1.0 if gap <= 0.5 else 0.8 if gap <= 1 else 0.6)


def _ring(a, b, ev_a: _Ev, ev_b: _Ev) -> float:
    """Cutting off a string that is still ringing from the event before."""
    (_, fa, na), (_, fb, _) = a, b
    ringing = {s for (s, _f), n in zip(fa, na) if ev_a.at + n["dur"] > ev_b.at + SAME}
    return 0.8 * sum(1 for s, _ in fb if s in ringing) if ringing else 0.0


def fret(notes: list[tuple[int, float, float]], tuning: str | list[int] = "standard", capo: int = 0,
         octave: int | None = None) -> dict:
    """Place (pitch, start beat, length) notes on a fretboard. octave: shift the whole part by octaves (None: the
    shift that fits most notes). Returns {"strings", "octave", "events": [{"at", "notes": [{"s", "f", "p", "dur",
    "moved"}], "dropped"}], "moved", "dropped"}: s counts from the lowest string (0), f from the capo."""
    strings = [o + int(capo) for o in strings_of(tuning)]
    max_fret = max(5, MAX_FRET - int(capo))
    low, high = strings[0], strings[-1] + max_fret
    shift = _octave_fit([n[0] for n in notes], low, high) if octave is None else int(octave)
    evs = _events(notes, low, high, shift, len(strings))
    cands = [_place(ev, strings, max_fret) for ev in evs]
    top = max(1, max_fret - 3)
    # Viterbi over the events; a state is (fingering, hand position). An event with no fingering is skipped.
    states: list[list[tuple[int, int, float]]] = [[(ci, p, c[0] + pc) for ci, c in enumerate(cs)
                                                    for p, pc in _hands(c[1], top)] for cs in cands]
    best: list[list[tuple[float, int]]] = []
    prev_i = None
    for i, st in enumerate(states):
        if prev_i is None:
            row = [(s[2], -1) for s in st]
        else:
            ps, pb = states[prev_i], best[prev_i]
            gap = evs[i].at - evs[prev_i].at
            ring = [[_ring(a, b, evs[prev_i], evs[i]) for b in cands[i]] for a in cands[prev_i]]
            row = []
            for ci, p, sc in st:
                bc, bj = float("inf"), -1
                for j, (cj, pj, _) in enumerate(ps):
                    v = pb[j][0] + ring[cj][ci] + (0.0 if pj == p else _shift(pj, p, gap))
                    if v < bc:
                        bc, bj = v, j
                row.append((bc + sc, bj))
        best.append(row)
        if st:
            prev_i = i
    pick: dict[int, tuple[int, int]] = {}
    j = None
    for i in range(len(evs) - 1, -1, -1):
        if not states[i]:
            continue
        if j is None or j < 0:
            j = min(range(len(best[i])), key=lambda k: best[i][k][0])
        pick[i] = states[i][j][:2]
        j = best[i][j][1]
    out, moved, dropped = [], 0, 0
    for i, ev in enumerate(evs):
        if i not in pick:
            dropped += len(ev.notes) + ev.dropped
            continue
        ci, pos = pick[i]
        _, fing, sub = cands[i][ci]
        d = ev.dropped + len(ev.notes) - len(sub)
        dropped += d
        row = [{"s": s, "f": f, "p": n["p"], "dur": round(n["dur"], 4), "moved": n["moved"]}
               for (s, f), n in zip(fing, sub)]
        moved += sum(1 for n in row if n["moved"])
        e = {"at": round(ev.at, 4), "pos": pos, "notes": sorted(row, key=lambda n: n["s"])}
        if d:
            e["dropped"] = d
        out.append(e)
    return {"strings": strings, "octave": shift, "events": out, "moved": moved, "dropped": dropped}


def ascii_tab(parts: list[dict], beats_per_bar: float, tuning: str | list[int] = "standard", capo: int = 0,
              bars_per_line: int = 4, title: str = "", chords: list | None = None) -> str:
    """Plain-text tab: one block of strings per part, a 16th note per column. parts: [{"name", "events"}] from
    fret(); chords: [(beat, name)] written above the first part."""
    opens = strings_of(tuning)
    labels = [_pitch_name(o) for o in opens]
    w = max(len(x) for x in labels)
    labels = [x.ljust(w) for x in labels]
    end = 0.0
    for part in parts:
        for e in part["events"]:
            end = max(end, e["at"] + max((n["dur"] for n in e["notes"]), default=0))
    bars = max(1, int(-(-end // beats_per_bar)))
    cols = max(1, round(beats_per_bar * 4))  # 16ths per bar
    cw = 3
    tname = next((v[0] for k, v in TUNINGS.items() if v[1] == opens), " ".join(_pitch_name(o) for o in opens))
    head = [title] if title else []
    head.append(f"Tuning: {tname} ({' '.join(_pitch_name(o) for o in opens)})" + (f"  ·  Capo {capo}" if capo else ""))
    lines = head + [""]
    for b0 in range(0, bars, bars_per_line):
        b1 = min(bars, b0 + bars_per_line)
        width = (b1 - b0) * (cols * cw + 1)
        num = [" "] * width
        for b in range(b0, b1):
            for i, ch in enumerate(str(b + 1)):
                if (b - b0) * (cols * cw + 1) + i < width:
                    num[(b - b0) * (cols * cw + 1) + i] = ch
        lines.append(" " * (w + 1) + "".join(num).rstrip())
        for pi, part in enumerate(parts):
            if len(parts) > 1:
                lines.append(f"[{part.get('name', '')}]")
            if chords and pi == 0:
                row = [" "] * (width + 8)
                for at, name in chords:
                    if b0 * beats_per_bar <= at < b1 * beats_per_bar:
                        x = _col(at, b0, beats_per_bar, cols, cw)
                        for i, ch in enumerate(str(name)):
                            if x + i < len(row):
                                row[x + i] = ch
                lines.append(" " * (w + 1) + "".join(row).rstrip())
            grid = [["-"] * width for _ in opens]
            for b in range(b0, b1 + 1):
                x = (b - b0) * (cols * cw + 1) - 1
                if 0 <= x < width:
                    for g in grid:
                        g[x] = "|"
            for e in part["events"]:
                if not b0 * beats_per_bar <= e["at"] < b1 * beats_per_bar:
                    continue
                x = _col(e["at"], b0, beats_per_bar, cols, cw)
                for n in e["notes"]:
                    txt = str(n["f"])
                    for i, ch in enumerate(txt):
                        if x + i < width and grid[n["s"]][x + i] != "|":
                            grid[n["s"]][x + i] = ch
            for s in range(len(opens) - 1, -1, -1):  # the high string on top, as tab is read
                lines.append(f"{labels[s]}|" + "".join(grid[s]))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _col(at: float, b0: int, bpb: float, cols: int, cw: int) -> int:
    bar = int(at // bpb + 1e-9)
    step = round((at - bar * bpb) * 4)
    if step >= cols:
        bar, step = bar + 1, 0
    return (bar - b0) * (cols * cw + 1) + step * cw
