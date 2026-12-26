"""DAW-style clip edits on a Project: move/copy by beats or rows, trim, glue, quantize (MIDI notes, audio clips;
audio hits are warp.py's), slice at hits, fades and gain. Pure functions; api.clip_edit wraps them in one undoable edit."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from . import edit, tracking, warp
from .model import Clip, Note, Project, Track

MIN_LEN = 1 / 16  # beats: the shortest a trim may leave
EDGE = 0.010  # seconds: a hit this close to a clip edge is not cut
GAP = 0.050  # seconds: the closest two hits may be
FLOOR_DB = -50.0  # hits quieter than this are ignored
FRAME, HOP = 1024, 256


class Skip(ValueError):
    """The op does not apply to this clip (a list edit skips it; a single-clip edit raises it)."""


# ---- helpers --------------------------------------------------------------------------------------------------

def _src_len(p: Project, c: Clip) -> float:
    """Seconds of the source file the clip plays."""
    if c.warp:
        return warp.src_end(p, c) - c.offset
    if c.bpm:
        return c.length * 60 / c.bpm
    tm = p.tempo_map()
    return tm.sec(c.end) - tm.sec(c.start)


def _secs(p: Project, c: Clip) -> float:
    """The clip's duration in song seconds."""
    tm = p.tempo_map()
    return tm.sec(c.end) - tm.sec(c.start)


def grid_target(beat: float, grid: float, swing: float = 0.0) -> float:
    """The nearest song-grid line to a beat; swing pushes every odd step (from beat 0) later by swing*grid/3."""
    k = round(beat / grid)
    return k * grid + (swing * grid / 3.0 if swing and k % 2 == 1 else 0.0)


def _check_kind(c: Clip, dest: Track) -> None:
    if dest.kind == "bus" or dest.kind != c.kind:
        raise ValueError(f"a {c.kind} clip can't go on '{dest.name}' ({dest.kind} track)")


def dest_track(p: Project, t: Track, c: Clip, track: str | None = None, rows: int | None = None) -> Track:
    if track:
        d = p.track(track)
    elif rows:
        # rows are counted without the buses: they hold no clips, and the Desk shows them under all the others
        able = [x for x in p.tracks if x.kind != "bus" or x is t]
        d = able[min(len(able) - 1, max(0, able.index(t) + int(rows)))]
    else:
        return t
    if d is not t:
        _check_kind(c, d)
    return d


# ---- move / copy ------------------------------------------------------------------------------------------------

def move(p: Project, t: Track, c: Clip, by: float = 0.0, track: str | None = None, rows: int | None = None) -> None:
    d = dest_track(p, t, c, track, rows)
    c.start = max(0.0, c.start + by)
    if d is not t:
        t.clips.remove(c)
        d.clips.append(c)


def copy(p: Project, t: Track, c: Clip, by: float = 0.0, track: str | None = None, rows: int | None = None) -> Clip:
    d = dest_track(p, t, c, track, rows)
    n = Clip.from_json(c.to_json())
    n.id = p.new_id("c")
    n.start = max(0.0, c.start + by)
    d.clips.append(n)
    return n


# ---- trim -------------------------------------------------------------------------------------------------------

def trim(p: Project, t: Track, c: Clip, at: float) -> dict:
    """Move the clip's left edge to `at`; its content and end stay where they are in song time."""
    end, old = c.end, c.start
    new = max(0.0, at)
    if end - new < MIN_LEN - 1e-9:
        raise Skip(f"trim point must be at least 1/16 beat before the clip's end ({p.fmt_pos(end)})")
    res: dict = {}
    if c.kind == "audio" and c.warp:
        if warp.src_at(p, c, new - old) < -1e-9:  # the file starts later than that: stop where it begins
            new, res["clamped"] = max(0.0, old + warp.beat_of(p, c, 0.0)), True
        warp.move_start(p, c, new)
        c.fade_in = min(c.fade_in, max(0.0, _secs(p, c) - c.fade_out))
        return res
    if c.kind == "audio":
        tm = p.tempo_map()
        delta = (lambda b: (b - old) * 60 / c.bpm) if c.bpm else (lambda b: tm.sec(b) - tm.sec(old))
        if c.offset + delta(new) < -1e-9:  # the file starts later than that: stop where it begins
            new = old - c.offset * c.bpm / 60 if c.bpm else tm.beat(max(0.0, tm.sec(old) - c.offset))
            new = max(0.0, new)
            res["clamped"] = True
        c.offset = max(0.0, c.offset + delta(new))
    else:
        shift = old - new
        c.notes = [Note(n.pitch, n.start + shift, n.dur, n.vel) for n in c.notes if n.start + shift >= -1e-9]
        for n in c.notes:
            n.start = max(0.0, n.start)
        c.cc = {k: [[b + shift, v] for b, v in pts if b + shift >= -1e-9] for k, pts in c.cc.items()}
    c.start, c.length = new, end - new
    if c.kind == "audio":
        dur = _secs(p, c)
        c.fade_in = min(c.fade_in, max(0.0, dur - c.fade_out))
    return res


# ---- glue -------------------------------------------------------------------------------------------------------

def next_clip(t: Track, c: Clip) -> Clip | None:
    later = [o for o in t.clips if o is not c and o.lane == c.lane and o.start > c.start + 1e-9]
    return min(later, key=lambda o: o.start) if later else None


def glue(p: Project, pairs: list[tuple[Track, Clip]]) -> tuple[Clip, list[Clip]]:
    """Join clips on one track into the earliest; returns (kept, removed)."""
    if len(pairs) < 2:
        raise ValueError("glue needs two or more clips (or one clip with another after it on its track)")
    t = pairs[0][0]
    if any(tt is not t for tt, _ in pairs):
        raise ValueError("glue: the clips must all be on one track")
    clips = sorted((c for _, c in pairs), key=lambda c: c.start)
    first = clips[0]
    if any(c.kind != first.kind for c in clips):
        raise ValueError("glue: the clips must all be MIDI or all audio")
    end = max(c.end for c in clips)
    if first.kind == "audio":
        for a, b in zip(clips, clips[1:]):
            ok = (a.file == b.file and (a.bpm or None) == (b.bpm or None) and a.pitch == b.pitch
                  and a.gain_db == b.gain_db and abs(a.end - b.start) < 1e-6
                  and abs(a.offset + _src_len(p, a) - b.offset) < 0.002)
            if not ok:
                raise ValueError("Audio clips can only be glued where they were cut from one recording "
                                 "(same file, back to back)")
        if any(c.warp for c in clips):
            marks = warp.glue(p, clips)
            first.length = end - first.start
            first.warp = warp.clean(first, marks)
        first.fade_out = clips[-1].fade_out
    else:
        notes, cc = [], {}
        for c in clips:
            d = c.start - first.start
            notes += [Note(n.pitch, n.start + d, min(n.dur, c.length - n.start), n.vel)
                      for n in c.notes if n.start < c.length - 1e-9]
            for k, pts in c.cc.items():
                cc.setdefault(k, []).extend([[b + d, v] for b, v in pts if b <= c.length + 1e-9])
        first.notes, first.cc = notes, cc
        edit.trim_overlaps(first.notes)
        first.sort()
    first.length = end - first.start
    for c in clips[1:]:
        t.clips.remove(c)
    return first, clips[1:]


# ---- quantize ---------------------------------------------------------------------------------------------------

def quantize_midi(c: Clip, grid: float, strength: float = 1.0, swing: float = 0.0, ends: bool = False,
                  notes: list[int] | None = None) -> int:
    """Quantize note starts (and ends) to the song grid; returns how many notes moved."""
    c.sort()
    if notes is not None:
        bad = [i for i in notes if not 0 <= int(i) < len(c.notes)]
        if bad:
            raise Skip(f"note indices {bad} are out of range (the clip has {len(c.notes)} notes)")
        sel = [c.notes[int(i)] for i in notes]
    else:
        sel = list(c.notes)
    moved = 0
    for n in sel:
        a, e = c.start + n.start, c.start + n.end
        new = max(0.0, a + (grid_target(a, grid, swing) - a) * strength)
        if abs(new - a) > 1e-9:
            moved += 1
        n.start = max(0.0, new - c.start)
        if ends:
            n.dur = max(grid * 0.5, round(e / grid) * grid - (c.start + n.start))
    c.sort()
    return moved


def quantize_start(c: Clip, grid: float, strength: float = 1.0, swing: float = 0.0) -> bool:
    new = max(0.0, c.start + (grid_target(c.start, grid, swing) - c.start) * strength)
    moved = abs(new - c.start) > 1e-9
    c.start = new
    return moved


# ---- hits / slice -----------------------------------------------------------------------------------------------

def _onsets(x: np.ndarray, sr: int, sensitivity: float) -> list[int]:
    """Onset sample positions in a mono signal: spectral flux with a local median + k*MAD threshold."""
    if len(x) < FRAME:
        return []
    s = min(1.0, max(0.0, float(sensitivity)))
    nfr = 1 + (len(x) - FRAME) // HOP
    win = np.hanning(FRAME).astype(np.float32)
    prev, flux = None, np.zeros(nfr)
    for a in range(0, nfr, 2048):
        b = min(nfr, a + 2048)
        idx = np.arange(FRAME)[None, :] + HOP * np.arange(a, b)[:, None]
        mag = np.log1p(100.0 * np.abs(np.fft.rfft(x[idx] * win, axis=1)))
        d = np.diff(mag, axis=0, prepend=mag[:1] if prev is None else prev[None, :])
        flux[a:b] = np.maximum(d, 0).sum(axis=1)
        prev = mag[-1]
    if flux.max() <= 0:
        return []
    w = max(1, int(round(0.15 * sr / HOP)))
    pad = np.pad(flux, w, mode="edge")
    view = np.lib.stride_tricks.sliding_window_view(pad, 2 * w + 1)
    med = np.median(view, axis=1)
    mad = np.median(np.abs(view - med[:, None]), axis=1)
    k = 1.0 + 9.0 * (1.0 - s)
    thr = med + k * mad + (0.3 * (1.0 - s) + 0.02) * flux.max()
    floor = 10 ** (FLOOR_DB / 20)
    gap = int(GAP * sr)
    found: list[tuple[int, float]] = []
    for i in range(1, nfr - 1):
        if not (flux[i] > thr[i] and flux[i] > flux[i - 1] and flux[i] >= flux[i + 1]):
            continue
        n = _refine(x, i, sr)
        if np.abs(x[n:n + gap]).max(initial=0.0) < floor:
            continue
        if found and n - found[-1][0] < gap:
            if flux[i] > found[-1][1]:
                found[-1] = (n, flux[i])
            continue
        found.append((n, flux[i]))
    return [n for n, _ in found]


def _refine(x: np.ndarray, i: int, sr: int) -> int:
    """The sample where the sound behind flux frame i starts: back from its peak to where it was quiet."""
    lo, hi = max(0, (i - 2) * HOP), min(len(x), i * HOP + FRAME)
    seg = np.abs(x[lo:hi])
    if not len(seg):
        return lo
    pk = int(np.argmax(seg))
    level = 0.1 * seg[pk]
    blk = 32
    j = pk
    while j > 0:
        a = max(0, j - blk)
        if seg[a:j].max() < level:
            return lo + j + int(np.argmax(seg[j:pk + 1] >= level))
        j = a
    above = np.nonzero(seg[:pk + 1] >= level)[0]
    return lo + int(above[0]) if len(above) else lo + pk


def hit_secs(p: Project, c: Clip, sensitivity: float = 0.5) -> list[float]:
    """File seconds of the hits (onsets) in what an audio clip plays, excluding its start and end."""
    import soundfile as sf
    if c.kind != "audio" or not c.file:
        raise Skip("hits are found in audio clips")
    f = Path(c.file)
    if not f.is_absolute():
        f = p.root / f
    data, sr = sf.read(str(f), dtype="float32", always_2d=True)
    x = data.mean(axis=1)
    src = _src_len(p, c)
    a = max(0, int(round(c.offset * sr)))
    b = min(len(x), int(round((c.offset + src) * sr)))
    return [a / sr + n / sr for n in _onsets(x[a:b], sr, sensitivity) if EDGE <= n / sr <= src - EDGE]


def hits(p: Project, c: Clip, sensitivity: float = 0.5) -> list[float]:
    """Song beats of the hits in what an audio clip plays, excluding its start."""
    return [c.start + warp.beat_of(p, c, s) for s in hit_secs(p, c, sensitivity)]


def slice_clip(p: Project, t: Track, c: Clip, sensitivity: float = 0.5) -> tuple[list[Clip], int]:
    """Cut an audio clip at its hits; returns (all slices in order, hits found)."""
    found = hits(p, c, sensitivity)
    tm = p.tempo_map()
    fade_in, fade_out = c.fade_in, c.fade_out
    slices, cur = [c], c
    for h in found:
        hs = tm.sec(h)
        if hs - tm.sec(cur.start) < EDGE or tm.sec(cur.end) - hs < EDGE:
            continue
        cur = tracking.split_clip(p, t, cur, h)
        slices.append(cur)
    if len(slices) > 1:
        for s in slices:
            s.fade_in = s.fade_out = tracking.DECLICK
        slices[0].fade_in, slices[-1].fade_out = fade_in, fade_out
    return slices, len(found)


# ---- fade / gain ------------------------------------------------------------------------------------------------

def fade(p: Project, c: Clip, fade_in: float | None = None, fade_out: float | None = None) -> dict:
    if c.kind != "audio":
        raise Skip("fades are for audio clips")
    if fade_in is None and fade_out is None:
        raise ValueError("fade needs fade_in and/or fade_out (seconds)")
    dur = _secs(p, c)
    want_in = c.fade_in if fade_in is None else max(0.0, float(fade_in))
    want_out = c.fade_out if fade_out is None else max(0.0, float(fade_out))
    if fade_in is not None:
        fi = min(want_in, dur if fade_out is not None else max(0.0, dur - want_out))
    else:
        fi = want_in
    fo = min(want_out, max(0.0, dur - fi))
    clamped = abs(fi - want_in) > 1e-9 or abs(fo - want_out) > 1e-9
    c.fade_in, c.fade_out = fi, fo
    return {"fade_in": round(fi, 4), "fade_out": round(fo, 4), **({"clamped": True} if clamped else {})}


def gain(c: Clip, gain_db: float | None) -> dict:
    if c.kind != "audio":
        raise Skip("gain is for audio clips (MIDI: use velocities)")
    if gain_db is None:
        raise ValueError("gain needs gain_db")
    g = min(24.0, max(-60.0, float(gain_db)))
    c.gain_db = g
    return {"gain_db": g, **({"clamped": True} if g != float(gain_db) else {})}
