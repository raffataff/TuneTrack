"""Warp markers on audio clips (Clip.warp = [[file second, beat in the clip], ...]): each pins a moment of the
audio file to a place in the clip, and the audio between two neighbours is stretched or squeezed (pitch kept) so
that both land where they were put. Before the first marker the clip runs from its start (its `offset` in the
file at beat 0); after the last one the file plays at its own speed again (or at the tempo it follows).

Between two pins the file runs straight against the clip's own clock: song seconds for a clip that keeps its own
speed, beats for one that follows the tempo (`bpm`). The engine stretches each stretch between pins on its own
(engine._time_stretch), so moving one marker only changes the audio on either side of it."""
from __future__ import annotations

from .model import Clip, Project

MIN_GAP = 0.004  # seconds of file between two markers (and after the clip's start)
MIN_BEATS = 1 / 64  # beats between two markers in the clip


def _tm(p):
    """The tempo map: of a Project, or one given as it is (the engine has only that). Every `p` here is either."""
    return p.tempo_map() if hasattr(p, "tempo_map") else p


def _u(p: Project, c: Clip, beat: float) -> float:
    """A beat in the clip on the clip's own clock: beats when it follows the tempo, else song seconds from its
    start."""
    if c.bpm:
        return beat
    tm = _tm(p)
    return tm.sec(c.start + beat) - tm.sec(c.start)


def _beat(p: Project, c: Clip, u: float) -> float:
    if c.bpm:
        return u
    tm = _tm(p)
    return tm.beat(tm.sec(c.start) + u) - c.start


def _rate(c: Clip) -> float:
    """Clock units a second of file takes at its own speed."""
    return c.bpm / 60 if c.bpm else 1.0


def anchors(p: Project, c: Clip) -> list[tuple[float, float]]:
    """(file second, clock) points the clip runs straight between: its start, each marker and its end."""
    pts = [(c.offset, 0.0)] + [(s, _u(p, c, b)) for s, b in c.warp]
    ue = _u(p, c, c.length)
    s, u = pts[-1]
    if ue > u + 1e-12:
        pts.append((s + (ue - u) / _rate(c), ue))
    return pts


def src_at(p: Project, c: Clip, beat: float) -> float:
    """The file second the clip plays at a beat in it (before its start and after its end: at its own speed)."""
    u = _u(p, c, beat)
    if u <= 0:
        return c.offset + u / _rate(c)
    pts = anchors(p, c)
    for (s0, u0), (s1, u1) in zip(pts, pts[1:]):
        if u <= u1:
            return s0 + (s1 - s0) * (u - u0) / (u1 - u0)
    s, u0 = pts[-1]
    return s + (u - u0) / _rate(c)


def beat_of(p: Project, c: Clip, src: float) -> float:
    """The beat in the clip where it plays a file second (inverse of src_at)."""
    pts = anchors(p, c)
    if src <= c.offset:
        u = (src - c.offset) * _rate(c)
    else:
        u = None
        for (s0, u0), (s1, u1) in zip(pts, pts[1:]):
            if src <= s1:
                u = u0 + (u1 - u0) * (src - s0) / (s1 - s0)
                break
        if u is None:
            s, u0 = pts[-1]
            u = u0 + (src - s) * _rate(c)
    return _beat(p, c, u)


def src_end(p: Project, c: Clip) -> float:
    return src_at(p, c, c.length)


def clean(c: Clip, marks) -> list[list[float]]:
    """Markers sorted and made valid: inside the clip (after its start, up to its end), each later than the one
    before in both the file and the clip (by MIN_GAP / MIN_BEATS). One that is not is left out."""
    out: list[list[float]] = []
    ps, pb = c.offset, 0.0
    for s, b in sorted(((float(s), float(b)) for s, b in marks), key=lambda m: (m[1], m[0])):
        if b > c.length + 1e-9 or s < ps + MIN_GAP - 1e-9 or b < pb + MIN_BEATS - 1e-9:
            continue
        b = min(b, c.length)
        out.append([s, b])
        ps, pb = s, b
    return out


# ---- what other edits do to the markers ---------------------------------------------------------------------------

def cut_end(p: Project, c: Clip, new_len: float) -> None:
    """Before a clip's end moves in to new_len: pin where it ends now so the audio up to it does not change."""
    if c.warp and new_len < c.length and any(b > new_len + 1e-9 for _, b in c.warp):
        s = src_at(p, c, new_len)
        c.warp = [m for m in c.warp if m[1] < new_len - 1e-9] + [[s, new_len]]
        c.warp = clean(c, c.warp)


def move_start(p: Project, c: Clip, new: float) -> None:
    """Move a warped clip's left edge to `new` (a song beat) with its audio staying where it is in song time.
    Sets offset, start, length and the markers; the caller has checked the file reaches back that far."""
    old, end = c.start, c.end
    s = src_at(p, c, new - old)
    marks = [[a, b + old - new] for a, b in c.warp]
    if new < old:
        marks.insert(0, [c.offset, old - new])  # pin the old start: the audio after it plays as it did
    c.offset, c.start, c.length = s, new, end - new
    c.warp = clean(c, [m for m in marks if m[1] > MIN_BEATS / 2])


def split(p: Project, c: Clip, right: Clip, cut: float) -> None:
    """Share a warped clip's markers between its two halves when it is cut `cut` beats in (right is the new
    right half, its start already set). Sets right.offset."""
    right.offset = src_at(p, c, cut)
    right.warp = clean(right, [[s, b - cut] for s, b in c.warp if b > cut + 1e-9])
    cut_end(p, c, cut)


def glue(p: Project, clips: list[Clip]) -> list[list[float]]:
    """The markers of clips glued into the first: each one's own, and a pin where one meets the next."""
    first, out = clips[0], []
    for i, c in enumerate(clips):
        d = c.start - first.start
        out += [[s, b + d] for s, b in c.warp]
        if i + 1 < len(clips):
            out.append([src_end(p, c), c.end - first.start])
    return out


def rebpm(p: Project, c: Clip, new_bpm: float | None, new_len: float) -> None:
    """A warped clip's markers after its own tempo changes (stretch op): each keeps its place in proportion."""
    if not c.warp:
        return
    old = [_u(p, c, b) / _rate(c) for _, b in c.warp]  # seconds from the start at the file's own speed
    bpm, length = c.bpm, c.length
    c.bpm, c.length = new_bpm, new_len
    marks = [[s, _beat(p, c, t * _rate(c))] for (s, _), t in zip(c.warp, old)]
    c.bpm, c.length = bpm, length
    c.warp = marks


# ---- quantize -----------------------------------------------------------------------------------------------------

def quantize(p: Project, c: Clip, grid: float, strength: float = 1.0, swing: float = 0.0,
             sensitivity: float = 0.5) -> dict:
    """Audio quantize without cutting: a marker on each hit (found now unless the clip has markers already), each
    moved toward the song grid. The audio before the first hit keeps its own speed: the clip's start moves with
    that hit. Two hits that would land on one grid line: the later one is left where it falls."""
    from . import clipedit
    if c.kind != "audio" or not c.file:
        raise clipedit.Skip("audio quantize is for audio clips")
    marks = [list(m) for m in c.warp]
    found = len(marks)
    if not marks:
        hits = clipedit.hit_secs(p, c, sensitivity)
        marks = [[s, beat_of(p, c, s)] for s in hits]
        found = len(marks)
    if not marks:
        return {"hits": 0, "moved": 0, "markers": 0}
    tm = _tm(p)
    tgt = []
    for _, b in marks:
        a = c.start + b
        tgt.append(max(0.0, a + (clipedit.grid_target(a, grid, swing) - a) * strength))
    end, s0 = c.end, marks[0][0]
    pre = s0 - c.offset  # file seconds before the first hit
    start = tgt[0] - pre * c.bpm / 60 if c.bpm else tm.beat(max(0.0, tm.sec(tgt[0]) - pre))
    offset = c.offset
    if c.bpm and start < 0:
        offset, start = s0 - tgt[0] * 60 / c.bpm, 0.0
    elif not c.bpm and tm.sec(tgt[0]) < pre:
        offset, start = s0 - tm.sec(tgt[0]), 0.0
    before = [c.start + b for _, b in marks]
    c.offset, c.start, c.length = offset, start, end - start
    c.warp = clean(c, [[s, t - start] for (s, _), t in zip(marks, tgt)])
    kept = {round(s, 9): c.start + b for s, b in c.warp}
    moved = sum(1 for (s, _), b in zip(marks, before) if round(s, 9) in kept and abs(kept[round(s, 9)] - b) > 1e-6)
    # the first hit landed on the clip's start: on the grid, with no marker of its own
    at_start = round(s0, 9) not in kept and tgt[0] - start < MIN_BEATS
    return {"hits": found, "moved": moved, "markers": len(c.warp), "on_grid": len(c.warp) + at_start}


def detect(p: Project, c: Clip, sensitivity: float = 0.5) -> dict:
    """Put a marker on each hit where it plays now (nothing moves yet), replacing any markers."""
    from . import clipedit
    if c.kind != "audio" or not c.file:
        raise clipedit.Skip("hit markers are for audio clips")
    c.warp = clean(c, [[s, beat_of(p, c, s)] for s in clipedit.hit_secs(p, c, sensitivity)])
    return {"hits": len(c.warp), "markers": len(c.warp)}


# ---- rendering ----------------------------------------------------------------------------------------------------

def plan(p: Project, c: Clip, sr: int) -> tuple[int, list[tuple[int, float]], set[int]]:
    """(file samples the clip plays from its offset, [(first file sample, speed)] per piece, the pieces that
    start at a marker). Pieces run between pins, cut at tempo changes when the clip follows the tempo; a piece's
    speed is its file length over its song length, so each pin lands on its sample."""
    tm = _tm(p)
    s0 = tm.sec(c.start)
    pts = anchors(p, c)

    def out_at(u: float) -> float:  # samples of song time from the clip's start
        return (tm.sec(c.start + u) - s0 if c.bpm else u) * sr

    segs: list[tuple[int, float]] = []
    marked: set[int] = set()
    for k, ((sa, ua), (sb, ub)) in enumerate(zip(pts, pts[1:])):
        cuts = [ua]
        if c.bpm:
            cuts += [b - c.start for b in tm.beats if ua + 1e-9 < b - c.start < ub - 1e-9]
        cuts.append(ub)
        for j, (a, b) in enumerate(zip(cuts, cuts[1:])):
            i0 = int(round((sa + (sb - sa) * (a - ua) / (ub - ua) - c.offset) * sr))
            i1 = int(round((sa + (sb - sa) * (b - ua) / (ub - ua) - c.offset) * sr))
            o = out_at(b) - out_at(a)
            if i1 <= i0 or o <= 0.5:
                continue
            if segs and i0 <= segs[-1][0]:
                continue
            if j == 0 and 0 < k <= len(c.warp):
                marked.add(len(segs))
            segs.append((i0, (i1 - i0) / o))
    total = int(round((pts[-1][0] - c.offset) * sr))
    if not segs:
        segs = [(0, 1.0)]
    return total, segs, marked
