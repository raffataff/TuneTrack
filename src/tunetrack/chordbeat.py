"""Beats, bar lines and chords of a finished recording, read by two small trained models: the optional part of a
reference's sheet (reference.py).

Needs onnxruntime (`uv sync --inexact --extra chords`); without it available() is False and the sheet goes without. The
models are in models/ (models/README.md: whose they are, their licences, how they were converted):
    beats.onnx   beat_this, small version: 30 s of mel spectrum -> how likely a beat, and a bar line, is every 20 ms
    chords.onnx  BTC, large vocabulary: 10 s of constant-Q spectrum -> the odds of 170 chords, 108 times
mel() and cqt() make what each was trained on (torchaudio's and librosa's output, rebuilt in numpy).

Scored on 29 of the owner's own mixes (2026-12-26), none with vocals: chords right 91% of the time as major/minor and
80% with their sevenths (20 songs with a chord track); beats F 0.94, bar lines F 0.95. The odds are honest: under DOUBT
a chord is right about 3 times in 4, at the top 19 in 20. Pieces in 6/8 or played freely get unsteady bar lines: then
`beats_per_bar` is None and the chords are told as a list of changes. No commercial recording has been scored.
"""
from __future__ import annotations

from collections import Counter
from functools import lru_cache
from pathlib import Path

import numpy as np

SR = 22050
MODELS = Path(__file__).parent / "models"
FPS = 50                     # of the beat model
CHUNK, BORDER = 1500, 6      # its frames, and how many at each end it was never taught
STEP = 10 / 108              # s between two chord readings
DOUBT = 0.5                  # a chord under these odds is marked "?"
STEADY = 0.8                 # the share of bars that must agree on their beats
ROOTS = (["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"],
         ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"])
# the model's chord types in its order, as TuneTrack writes them
TYPES = ["m", "", "dim", "aug", "m6", "6", "m7", "mmaj7", "maj7", "7", "dim7", "m7b5", "sus2", "sus4"]
HOW_TO = "chords need the chord reader: run `uv sync --inexact --extra chords` in the TuneTrack folder, then restart TuneTrack"


@lru_cache(maxsize=1)
def missing() -> str | None:
    """Why chords cannot be read here, or None when they can."""
    lost = [n for n in ("beats", "chords") if not (MODELS / f"{n}.onnx").is_file()]
    if lost:
        return f"the chord reader's {' and '.join(lost)} model is not in {MODELS}"
    try:
        import onnxruntime  # noqa: F401
    except ModuleNotFoundError:
        return HOW_TO
    except Exception as e:  # there, but its libraries do not load
        return f"the chord reader does not start: {e}"
    return None


def available() -> bool:
    return missing() is None


def _model(name: str):
    import onnxruntime as ort
    ort.disable_telemetry_events()
    opts = ort.SessionOptions()
    opts.log_severity_level = 3
    s = ort.InferenceSession(str(MODELS / f"{name}.onnx"), opts, providers=["CPUExecutionProvider"])
    key = s.get_inputs()[0].name
    return lambda x: s.run(None, {key: x[None].astype(np.float32)})[0][0]


# ---- what the models hear --------------------------------------------------------------------------------------------

def mel(x: np.ndarray) -> np.ndarray:
    """(frames, 128) log mel magnitudes at 50 frames a second, 30 Hz - 11 kHz (Slaney's mel scale)."""
    n, hop = 1024, SR // FPS
    log = 27 / np.log(6.4)
    lo, hi = 30 * 3 / 200, 15 + np.log(11) * log
    m = np.linspace(lo, hi, 130)
    p = np.where(m < 15, m * 200 / 3, 1000 * np.exp((m - 15) / log))
    f = np.fft.rfftfreq(n, 1 / SR)[:, None]
    d = np.diff(p)
    bank = np.maximum(0, np.minimum((f - p[:-2]) / d[:-1], (p[2:] - f) / d[1:])).astype(np.float32)
    win = np.hanning(n + 1)[:-1].astype(np.float32)
    view = np.lib.stride_tricks.sliding_window_view(np.pad(x.astype(np.float32), n // 2, mode="reflect"), n)[::hop]
    return np.concatenate([np.log1p(1000 / np.sqrt(n) * np.abs(np.fft.rfft(view[i:i + 2048] * win, axis=1)) @ bank)
                           for i in range(0, len(view), 2048)]).astype(np.float32)


@lru_cache(maxsize=1)
def _wavelets():
    """144 constant-Q filters (24 an octave from C1) as spectra: sparse, one row a filter."""
    from scipy.sparse import csr_matrix
    n, r = 32768, 2 ** (1 / 12)
    q = (r + 1) / (r - 1)
    rows = []
    for k in range(144):
        f = 32.70319566257483 * 2 ** (k / 24)
        size = q * SR / f
        t = np.arange(-size // 2, size // 2)
        g = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(len(t)) / len(t))) * np.exp(2j * np.pi * f / SR * t)
        g *= np.sqrt(size) / np.abs(g).sum()
        z = np.zeros(n, complex)
        a = n // 2 + int(t[0])
        z[a:a + len(g)] = g
        s = np.conj(np.fft.fft(z))[:n // 2 + 1] / n
        s[np.abs(s) < np.abs(s).max() * 1e-4] = 0
        rows.append(csr_matrix(s.astype(np.complex64)))
    from scipy.sparse import vstack
    return vstack(rows).tocsr()


def cqt(x: np.ndarray) -> np.ndarray:
    """(frames, 144) log constant-Q magnitudes, 108 frames for each 10 s (as the model was taught: 2048 samples apart,
    starting again every 10 s)."""
    n, bank, out = 32768, _wavelets(), []
    ten = 10 * SR
    pad = np.concatenate([np.zeros(n // 2, np.float32), x.astype(np.float32), np.zeros(n + ten, np.float32)])
    for c in range(0, len(x), ten):
        frames = min(108, 1 + (len(x) - c) // 2048)
        view = np.lib.stride_tricks.sliding_window_view(pad[c:c + 107 * 2048 + n], n)[::2048][:frames]
        out.append(np.abs(bank @ np.fft.rfft(view, axis=1).T.astype(np.complex64)).T)
    return np.log(np.concatenate(out) + 1e-6)


# ---- beats and bars --------------------------------------------------------------------------------------------------

def _peaks(v: np.ndarray) -> np.ndarray:
    """Times of the maxima (within 70 ms) that are more likely than not; neighbours count as one."""
    from scipy.ndimage import maximum_filter1d
    at = np.where((v == maximum_filter1d(v, 7, mode="constant", cval=-1000)) & (v > 0))[0]
    if not len(at):
        return np.zeros(0)
    return np.array([g.mean() for g in np.split(at, np.where(np.diff(at) > 1)[0] + 1)]) / FPS


def beats(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(every beat, the ones that start a bar), in seconds."""
    m, model = mel(x), _model("beats")
    n = len(m)
    starts = np.arange(-BORDER, max(1, n - BORDER), CHUNK - 2 * BORDER)
    if n > CHUNK - 2 * BORDER:
        starts[-1] = n - (CHUNK - BORDER)
    odds = np.full((n, 2), -1000.0, np.float32)
    for a in starts[::-1]:  # where two overlap the earlier one counts, as its authors do it
        z = np.zeros((CHUNK, m.shape[1]), np.float32)
        i, j = max(a, 0), min(a + CHUNK, n)
        z[i - a:j - a] = m[i:j]
        i, j = a + BORDER, min(a + CHUNK - BORDER, n)
        odds[i:j] = model(z)[BORDER:BORDER + j - i]
    b, d = _peaks(odds[:, 0]), _peaks(odds[:, 1])
    return b, np.unique([b[np.abs(b - t).argmin()] for t in d]) if len(b) else d


def tempo(b: np.ndarray) -> float | None:
    """Over 16 beats at a time, because each beat is only known to 20 ms."""
    k = min(16, len(b) - 1)
    return None if k < 4 else float(60 * k / np.median(b[k:] - b[:-k]))


def metre(b: np.ndarray, d: np.ndarray) -> int | None:
    """Beats in a bar, when most bars agree."""
    got = Counter(int(((b >= s - 0.01) & (b < e - 0.01)).sum()) for s, e in zip(d, d[1:]))
    if len(d) < 5:
        return None
    n, times = got.most_common(1)[0]
    return n if n >= 2 and times >= STEADY * (len(d) - 1) else None


# ---- chords ----------------------------------------------------------------------------------------------------------

def odds(x: np.ndarray) -> np.ndarray:
    """(readings, 170): how likely each chord is, every STEP seconds."""
    q, model = cqt(x), _model("chords")
    n = len(q)
    q = np.pad(q, ((0, -n % 108), (0, 0)), constant_values=np.log(1e-6)).reshape(-1, 108, 144)
    return np.concatenate([model(z) for z in q])[:n]


def name(k: int, flats: bool) -> str:
    return "N.C." if k >= 168 else ROOTS[flats][k // 14] + TYPES[k % 14]


def _best(p: np.ndarray, s: float, e: float) -> tuple[int, float]:
    i = min(int(round(s / STEP)), len(p) - 1)
    m = p[i:max(i + 1, int(round(e / STEP)))].mean(0)
    k = int(m.argmax())
    return k, float(m[k])


def by_bar(p: np.ndarray, b: np.ndarray, d: np.ndarray, per: int, end: float) -> list[dict]:
    """[{from, to, chords: [[chord, beats, odds]]}] a bar: one chord, or one for each half when they differ and both
    halves are the surer for it."""
    lines = list(d)
    bar = float(np.median(np.diff(d)))
    while lines[0] > bar * 0.75:  # bars before the first one it was sure of
        lines.insert(0, lines[0] - bar)
    if lines[0] > 0.1:
        lines.insert(0, 0.0)  # a pick-up
    if end - lines[-1] > 0.1:
        lines.append(end)
    out = []
    for s, e in zip(lines, lines[1:]):
        inner = b[(b > s + 0.05) & (b < e - 0.05)]
        whole = _best(p, s, e)
        got = [[whole[0], per, whole[1]]]
        if per % 2 == 0 and len(inner) == per - 1:
            mid = float(inner[per // 2 - 1])
            one, two = _best(p, s, mid), _best(p, mid, e)
            if one[0] != two[0] and min(one[1], two[1]) > max(DOUBT, whole[1]):
                got = [[one[0], per // 2, one[1]], [two[0], per // 2, two[1]]]
        out.append({"from": s, "to": e, "chords": got})
    return out


def by_change(p: np.ndarray, b: np.ndarray, end: float) -> list[dict]:
    """The same where no steady bar was found: [{from, to, chords: [[chord, None, odds]]}] for each chord that holds
    two beats or more."""
    lines = [0.0, *(t for t in b if 0.05 < t < end - 0.05), end] if len(b) > 8 else [*np.arange(0, end, 1.0), end]
    out: list[dict] = []
    for s, e in zip(lines, lines[1:]):
        k, v = _best(p, s, e)
        if out and out[-1]["chords"][0][0] == k:
            out[-1]["to"] = e
            out[-1]["n"] += 1
            out[-1]["chords"][0][2] = max(v, out[-1]["chords"][0][2])
        else:
            out.append({"from": s, "to": e, "n": 1, "chords": [[k, None, v]]})
    held = [x for x in out if x.pop("n") > 1] or out[:1]
    for x, y in zip(held, held[1:]):
        x["to"] = y["from"]
    return held


def told(bars: list[dict], flats: bool) -> str:
    """Chords as harmony() takes them (one a bar, "Dm:2 Bb:2" for two in one), a doubtful one with "?", and what repeats
    said once: "(Dm Bb F C) x4"."""
    toks = [" ".join(name(k, flats) + ("?" if v < DOUBT else "") + (f":{n}" if len(b["chords"]) > 1 else "")
                     for k, n, v in b["chords"]) for b in bars]
    out, i = [], 0
    plain = [t.replace("?", "") for t in toks]
    while i < len(toks):
        best = (0, 1, 1)  # (bars it saves, period, times)
        for n in (1, 2, 4, 8, 3, 6):
            times = 1
            while plain[i:i + n] == plain[i + n * times:i + n * (times + 1)] and i + n * (times + 1) <= len(toks):
                times += 1
            best = max(best, (n * (times - 1), n, times), key=lambda z: z[0])
        _, n, times = best
        rounds = [toks[i + r * n:i + (r + 1) * n] for r in range(times)]
        # a chord heard surely in any round is no longer in doubt
        once = " ".join(min(alike, key=lambda t: t.count("?")) for alike in zip(*rounds))
        out.append(once if times == 1 else f"({once}) x{times}" if " " in once else f"{once} x{times}")
        i += n * times
    return " ".join(out)


def read(x: np.ndarray) -> dict:
    """Beats, bars and chord odds of a mono recording at SR."""
    end = len(x) / SR
    b, d = beats(x)
    per = metre(b, d)
    p = odds(x)
    return {"beats": b, "bars": d, "per": per, "tempo": tempo(b),
            "chords": by_bar(p, b, d, per, end) if per else by_change(p, b, end)}
