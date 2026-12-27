"""What one sound is like, measured: how it starts and ends, how it moves while it is held, how bright, airy and wide
it is, and which notes it plays. sounds.py plays every sound the same test (`plan`) and keeps what `measure` finds."""
from __future__ import annotations

import math

import numpy as np

from .analysis import db, lufs

VERSION = 1  # raise it when a figure changes meaning: every sound is measured again

# The test, in seconds (it is played at 60 bpm, so beats too)
SHORT = 0.25           # a short note at 0, then silence to hear it ring out
HOLD_AT, HOLD = 7.0, 16.0  # a long held note
TAIL = 8.0             # what follows it
RANGE_AT = HOLD_AT + HOLD + TAIL
RANGE_STEP, RANGE_DUR = 1.25, 0.7  # then one note in each octave, from the top: a low one may be a keyswitch
RANGE_KEYS = (96, 84, 72, 60, 48, 36, 24)
VEL = 90

FRAME = 0.05
OCTAVES = [31.25 * 2 ** i for i in range(10)]  # 31 Hz .. 16 kHz


def plan(root: int = 60, lo: int = 0, hi: int = 127, avoid: tuple = ()) -> tuple[list[tuple], float]:
    """([(pitch, start, length)], seconds) of the test for a sound that plays lo..hi."""
    notes = [(root, 0.0, SHORT), (root, HOLD_AT, HOLD)]
    keys = [k for k in RANGE_KEYS if lo <= k <= hi and k != root and k not in avoid]
    notes += [(k, RANGE_AT + i * RANGE_STEP, RANGE_DUR) for i, k in enumerate(keys)]
    return notes, RANGE_AT + len(RANGE_KEYS) * RANGE_STEP


def _env(x: np.ndarray, sr: int) -> np.ndarray:
    """Level (rms, both channels) per frame."""
    w = int(FRAME * sr)
    k = x.shape[1] // w
    return np.sqrt((x[:, :k * w].astype(np.float64) ** 2).mean(axis=0).reshape(k, w).mean(axis=1))


def _smooth(e: np.ndarray, n: int) -> np.ndarray:
    return np.sqrt(np.convolve(e ** 2, np.ones(n) / n, mode="same")) if len(e) >= n else e


def _until(env: np.ndarray, level: float) -> float:
    """Seconds until `env` last leaves `level`; its whole length when it never does."""
    above = np.nonzero(env > level)[0]
    return float((above[-1] + 1) * FRAME) if len(above) else 0.0


def _stft(x: np.ndarray, sr: int, win: float, hop: float) -> tuple[np.ndarray, np.ndarray]:
    """(frequencies, power [bin, frame]), both channels added."""
    n, h = int(win * sr), int(hop * sr)
    k = max(0, 1 + (x.shape[1] - n) // h)
    w = np.hanning(n)
    out = np.zeros((n // 2 + 1, k))
    for ch in x:
        fr = np.lib.stride_tricks.sliding_window_view(ch, n)[::h][:k] if k else np.zeros((0, n))
        out += (np.abs(np.fft.rfft(fr * w, axis=1)) ** 2).T
    return np.fft.rfftfreq(n, 1 / sr), out


def _bands(f: np.ndarray, power: np.ndarray, lo: float, hi: float, per_octave: int) -> tuple[np.ndarray, np.ndarray]:
    """(centres, power summed in bands of 1/per_octave octave)."""
    n = int(round(math.log2(hi / lo) * per_octave))
    edges = lo * 2 ** (np.arange(n + 1) / per_octave)
    rows = [power[(f >= a) & (f < b)].sum(axis=0) for a, b in zip(edges, edges[1:])]
    return np.sqrt(edges[:-1] * edges[1:]), np.array(rows)


def movement(x: np.ndarray, sr: int) -> dict:
    """How much a held note changes, in dB of its bands' levels around their own trend, split by speed: slow (under
    0.6 Hz: drifting, evolving), pulse (0.6-3 Hz) and fast (3-10 Hz: shimmer, tremolo); rate_hz: that of the strongest.
    notes: how often the notes themselves change (0-1), for a patch that plays a sequence from one key."""
    out = {"slow": 0.0, "pulse": 0.0, "fast": 0.0, "rate_hz": None, "notes": 0.0}
    if x.shape[1] < 2.5 * sr:
        return out
    f, p = _stft(x, sr, 0.1, FRAME)
    _c, b = _bands(f, p, 60, 12000, 2)
    mean = b.mean(axis=1)
    if mean.max(initial=0) <= 0:
        return out
    level = 10 * np.log10(np.maximum(b, mean.max() * 1e-6))
    weight = mean ** 0.4 * (mean > mean.max() * 1e-5)
    weight = weight / weight.sum()
    t = np.arange(level.shape[1])
    level = level - np.array([np.polyval(np.polyfit(t, row, 1), t) for row in level])
    spec = np.abs(np.fft.rfft(level, axis=1)) ** 2 * 2 / level.shape[1] ** 2  # its sum is the variance
    rate = np.fft.rfftfreq(level.shape[1], FRAME)
    var = (weight[:, None] * spec).sum(axis=0)
    for name, a, z in (("slow", 0.0, 0.6), ("pulse", 0.6, 3.0), ("fast", 3.0, 10.1)):
        out[name] = round(float(np.sqrt(var[(rate > a) & (rate <= z)].sum())), 2)
    lo, hi = {"slow": (0.0, 0.6), "pulse": (0.6, 3.0), "fast": (3.0, 10.1)}[max(("slow", "pulse", "fast"), key=out.get)]
    if var[1:].sum() > 0.25:  # half a dB: less has no rate worth telling
        out["rate_hz"] = round(float(rate[int(np.argmax(np.where((rate > lo) & (rate <= hi), var, 0.0)))]), 2)
    f, p = _stft(x, sr, 0.25, 0.25)
    keep = (f >= 100) & (f <= 2500)
    pc = np.round(12 * np.log2(f[keep] / 440.0)).astype(int) % 12
    chroma = np.array([p[keep][pc == k].sum(axis=0) for k in range(12)]) ** 0.5
    norm = np.linalg.norm(chroma, axis=0)
    chroma = chroma[:, norm > norm.max(initial=0) * 0.05] / np.maximum(norm[norm > norm.max(initial=0) * 0.05], 1e-12)
    if chroma.shape[1] > 4:
        out["notes"] = round(float(np.mean((chroma[:, 1:] * chroma[:, :-1]).sum(axis=0) < 0.7)), 2)
    return out


def character(x: np.ndarray, sr: int) -> dict:
    """bright_hz: the middle of its spectrum as heard; air: 0 (pure tone) to 1 (noise); width: 0 (mono) to about 0.5
    (as much side as middle); low_pct: energy under 150 Hz; bands: its level per octave, dB under its loudest."""
    from scipy.signal import welch
    f, p = welch(x.astype(np.float64), sr, nperseg=min(16384, x.shape[1]), axis=1)
    p = p.sum(axis=0)
    c, third = _bands(f, p, 31.25, 16000, 3)
    w = np.sqrt(third)
    bright = 2 ** float((w * np.log2(c)).sum() / max(w.sum(), 1e-20))
    air = weight = 0.0
    top = third.max(initial=0)
    for fc, e in zip(c, third):
        if e < top * 1e-6:
            continue
        weight += math.sqrt(e)
        if fc < 200:  # too few lines down there to tell noise from tone: taken as tone
            continue
        band = p[(f >= fc * 2 ** (-1 / 6)) & (f < fc * 2 ** (1 / 6))]
        air += math.sqrt(e) * min(1.0, float(np.median(band) / max(band.mean(), 1e-30)))
    octave = np.array([p[(f >= o / 2 ** 0.5) & (f < o * 2 ** 0.5)].sum() for o in OCTAVES])
    m, s = (float(np.sqrt(np.mean(((x[0] + k * x[-1]) / 2).astype(np.float64) ** 2))) for k in (1, -1))
    return {"bright_hz": int(bright), "air": round(air / weight, 2) if weight else 0.0,
            "width": round(s / max(m + s, 1e-12), 2),
            "low_pct": int(round(100 * float(p[f < 150].sum() / max(p.sum(), 1e-30)))),
            "bands": [max(-60, int(round(10 * math.log10(max(o, 1e-30) / max(octave.max(), 1e-30))))) for o in octave]}


def _range(x: np.ndarray, sr: int, notes: list[tuple], root: int, level: float) -> list[int]:
    """The lowest and highest note of the test that is heard about as well as the held one, with no gap between."""
    from .listening import _new_power
    mono = x.mean(axis=0)
    good = {root}
    for pitch, at, dur in notes[2:]:
        a, n = int(at * sr), int(dur * sr)
        seg, pre = mono[a:a + n], mono[max(0, a - int(0.5 * sr)):a - int(0.02 * sr)]
        new, total = _new_power(pre, seg, sr)
        if new < 0.1 * total or 10 * math.log10(max(new, 1e-20)) < level - 26:
            continue
        good.add(pitch)
    lo = hi = root
    keys = sorted({k for k, _a, _d in notes})
    for k in keys[keys.index(root):]:
        if k not in good:
            break
        hi = k
    for k in reversed(keys[:keys.index(root) + 1]):
        if k not in good:
            break
        lo = k
    return [lo, hi]


def measure(x: np.ndarray, sr: int, notes: list[tuple]) -> dict:
    """The figures of a sound from the audio (channels, samples) of its test (`plan`)."""
    from .listening import pitch_offset
    x = np.atleast_2d(x)
    if float(np.abs(x).max(initial=0)) < 1e-4:
        return {"silent": True}
    root = notes[0][0]
    a, z = int(HOLD_AT * sr), int((HOLD_AT + HOLD) * sr)
    env = _env(x, sr)
    fa, fz = int(HOLD_AT / FRAME), int((HOLD_AT + HOLD) / FRAME)
    hold = env[fa:fz]
    top = float(_smooth(hold, 5).max(initial=0))
    if top < 1e-4:  # it may still play elsewhere: the test's loudest other note, to be tried instead
        loud = [(float(np.abs(x[:, int(s * sr):int((s + d) * sr)]).max(initial=0)), k) for k, s, d in notes[2:]]
        return {"silent": True, **({"try": max(loud)[1]} if loud and max(loud)[0] > 1e-3 else {})}
    attack = float(np.nonzero(_smooth(hold, 3) >= top * 0.5)[0][0] * FRAME)
    end = float(hold[-20:].mean())
    lasts = HOLD if end > top * 0.1 else _until(_smooth(hold, 5), top * 0.1)
    # how long it rings on once let go: after the held note if that still sounded, and after the short one
    floor = 1e-4
    ring = 0.0
    if end > top * 0.1:
        ring = _until(env[fz:int(RANGE_AT / FRAME)], max(end * 0.0316, floor))
    first = env[:fa]
    ring = max(ring, _until(first, max(float(first.max(initial=0)) * 0.0316, floor)) - SHORT)
    # the part of the held note that shows what it is like: once it has come in, while it still sounds
    s0 = a + int(min(attack + 0.3, 4.0) * sr) if lasts > 3 else a
    body = x[:, s0:max(min(z, a + int(lasts * sr)), s0 + int(0.3 * sr))]
    mono = x.mean(axis=0)
    p0 = a + int(min(attack + 0.05, 6.0) * sr)
    offset = pitch_offset(mono[p0:p0 + sr], sr, root)
    if offset is not None and offset % 12:  # a semitone or two out is a chord, a detune or a guess
        offset = None
    out = {"root": root, "level_db": round(max(lufs(x[:, a:a + max(int(min(lasts, HOLD) * sr), sr)], sr), -90.0), 1),
           "attack_s": round(attack, 2), "lasts_s": round(lasts, 1), "ring_s": round(max(0.0, ring), 1),
           **character(body, sr), **movement(body, sr), "offset": offset}
    out["range"] = _range(x, sr, notes, root, db(top))
    return out
