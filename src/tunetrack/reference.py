"""Reference tracks: finished recordings the user points at, and what to borrow from each.

A reference is copied into the session (<session>/references/) and listed in the brief:
    brief["reference_tracks"] = [{"file": "references/song.mp3", "use": ["mix", "form"], "note": "the lift at 1:10"}]
`use` is the user's choice, and the crew is shown only what was chosen:
    mix     loudness, dynamics, tone per octave, brightness, width: listen() compares every mix with it
    form    sections (where the music changes) and how loud, bright and busy each is
    groove  tempo (with the other readings a listener could tap) and how many attacks a second
    key     the likeliest keys
    chords  the chord progression, section by section (needs the optional chord reader, chordbeat.py)

measure(file) reads a finished stereo mix with numpy and scipy, once per file (kept in the session's cache). It
says how sure it is, because this is estimation: the tempo can be read at half or double, a key is easily taken for
its relative (E minor / G major hold the same notes), and section edges are where the sound changes, not where a
musician would write a letter. It reads no melody or instruments and does not say which sections repeat. With the chord
reader installed the tempo, the bar and the section starts come from its beats and bar lines; without it there is no
metre and there are no chords.

Scored on the owner's own mixes (2026-12-26), none with vocals. With the chord reader, 29 pieces: tempo right in 26 and
listed under `also` in 1; the true key among those named in 26; 80 of 112 section starts found within a bar, 80 of 107
found ones true. Without it, 28 pieces: tempo 24 and 3; key 25; sections 73 of 108, 73 of 106.

brief["reference_file"], the older single path, still works and counts as a reference for the mix.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
from pathlib import Path

import numpy as np

from . import analysis, chordbeat
from .model import Project

USES = ("mix", "form", "groove", "key", "chords")
AUDIO_EXT = {".wav", ".flac", ".ogg", ".mp3", ".aif", ".aiff"}
VERSION = 2             # of the sheet: a new one measures every file again
MAX_SECONDS = 20 * 60
MIX_SR, SR, HOP = 48000, 22050, 512
FR = SR / HOP           # analysis frames a second
MIN_SECTION = 7.0       # s
NAMES = {"major": ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"],
         "minor": ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B"]}
# Told with the references in project_info, so a piece without any does not pay for it
HOW = ("recordings the user wants to borrow from, only what `use` names; the rest of the brief wins where they differ. "
       "form: each section's start, length, level under the loudest and attacks a second - a shape to plan from, scaled to "
       "this piece's length and tempo. groove: the tempo (`or`: the same pulse read otherwise). key: a hint. chords: by "
       "section, one a bar (? = doubtful, x4 = four times: harmony() takes neither mark), to move to this piece's key and "
       "make its own. All estimates. "
       "Borrow the shape and the sound, never a tune")
# How often each scale degree is heard in major and minor pieces (Temperley's profiles)
PROFILES = {"major": [5.0, 2.0, 3.5, 2.0, 4.5, 4.0, 2.0, 4.5, 2.0, 3.5, 1.5, 4.0],
            "minor": [5.0, 2.0, 3.5, 4.5, 2.0, 4.0, 2.0, 4.5, 3.5, 2.0, 1.5, 4.0]}


def clock(t: float) -> str:
    t = int(round(t))
    return f"{t // 60}:{t % 60:02d}"


# ---- what a recording measures ------------------------------------------------------------------------------------

def _stft_frames(x: np.ndarray, nfft: int):
    """Magnitude spectra (frames, bins) of x at HOP, a block at a time: a long song never sits in memory whole."""
    n = max(1, len(x) // HOP)
    pad = np.concatenate([np.zeros(nfft // 2, np.float32), x.astype(np.float32), np.zeros(nfft, np.float32)])
    view = np.lib.stride_tricks.sliding_window_view(pad, nfft)[::HOP][:n]
    win = np.hanning(nfft).astype(np.float32)
    for i in range(0, n, 1024):
        yield np.abs(np.fft.rfft(view[i:i + 1024] * win, axis=1)).astype(np.float32)


def _features(x: np.ndarray) -> dict:
    """Per frame: 40 log-spaced bands (log level), attack strength, and pitch-class energy (all, and the bass)."""
    from scipy.ndimage import median_filter, uniform_filter1d
    f = np.fft.rfftfreq(2048, 1 / SR)
    edges = np.geomspace(40, 10000, 41)
    masks = np.stack([(f >= lo) & (f < max(hi, lo + 12)) for lo, hi in zip(edges, edges[1:])], 1).astype(np.float32)
    bands = np.concatenate([m @ masks for m in _stft_frames(x, 2048)])
    level = np.log1p(100 * bands / max(float(bands.max()), 1e-9))
    rise = np.maximum(0, np.diff(level, axis=0, prepend=level[:1])).sum(1)
    rise = np.maximum(0, rise - uniform_filter1d(rise, 43))

    f = np.fft.rfftfreq(8192, 1 / SR)

    def folding(lo, hi):
        w = np.zeros((len(f), 12), np.float32)
        s = np.where((f >= lo) & (f <= hi))[0]
        m = 69 + 12 * np.log2(f[s] / 440)
        n = np.round(m).astype(int)
        w[s, n % 12] = np.exp(-((m - n) / 0.25) ** 2)
        return w
    tones, low = folding(110, 2000), folding(40, 220)
    top = int(np.searchsorted(f, 2100))
    chroma, bass = [], []
    for m in _stft_frames(x, 8192):
        m = m[:, :top]
        held = np.sqrt(np.minimum(m, median_filter(m, (31, 1))))  # what is sustained: drum hits drop out
        chroma.append(held @ tones[:top])
        bass.append(held @ low[:top])
    return {"level": level, "rise": rise, "chroma": np.concatenate(chroma), "bass": np.concatenate(bass)}


def _pulse(rise: np.ndarray) -> np.ndarray:
    """Autocorrelation of the attack curve (unbiased), by lag in frames."""
    o = rise - rise.mean()
    n = len(o)
    return np.fft.irfft(np.abs(np.fft.rfft(o, 2 * n)) ** 2)[:n] / np.arange(n, 0, -1)


def _tempo_scores(ac: np.ndarray, bpm: np.ndarray) -> np.ndarray:
    lag, idx = 60 * FR / bpm, np.arange(len(ac))
    s = sum(w * np.interp(lag * k, idx, ac) for k, w in ((1, 1.0), (2, 0.5), (4, 0.5), (8, 0.25)))
    return s * np.exp(-0.5 * (np.log2(bpm / 115) / 0.6) ** 2)  # people tap near 115


def groove(rise: np.ndarray, heard: dict | None = None) -> dict:
    """The pulse; `heard`: chordbeat.read()'s beats, which know it better."""
    ac = _pulse(rise)
    strength = float(ac[0]) or 1e-9
    grid = np.arange(50, 200, 0.1)
    s = _tempo_scores(ac, grid)
    best = float(grid[int(np.argmax(s))])
    # finer: many beats apart, a small tempo error adds up
    fine = np.arange(best * 0.985, best * 1.015, 0.02)
    reach = [k for k in (4, 8, 16, 32) if 60 * FR / best * k < len(ac) * 0.6]
    if reach:
        idx = np.arange(len(ac))
        best = float(fine[int(np.argmax(sum(np.interp(60 * FR / fine * k, idx, ac) for k in reach)))])
    top = float(s.max())
    own, others = best, []
    if heard and heard["tempo"]:
        best = heard["tempo"]
        top = max(1e-9, float(_tempo_scores(ac, np.arange(best * 0.98, best * 1.02, 0.1)).max()))
    for ratio in (0.5, 2.0, 2 / 3, 1.5, 0.75, 4 / 3):
        b = best * ratio
        if 45 <= b <= 210:
            near = np.arange(b * 0.98, b * 1.02, 0.1)
            v = float(_tempo_scores(ac, near).max()) / max(top, 1e-9)
            if v > 0.45:
                others.append((v, round(b, 1)))
    others = [b for _v, b in sorted(others, reverse=True)[:2]]
    if abs(own / best - 1) > 0.02 and all(abs(own / b - 1) > 0.02 for b in others):
        others = [round(own, 1), *others[:1]]
    # the tempo of each 12 s, near the best one: does it hold?
    w, local = int(12 * FR), []
    for a in range(0, max(1, len(rise) - w + 1), w):
        part = rise[a:a + w]
        if len(part) < w // 2 or part.std() < 1e-6:
            continue
        near = np.arange(best * 0.9, best * 1.1, 0.1)
        pc = _pulse(part)
        lag, idx = 60 * FR / near, np.arange(len(pc))
        local.append(float(near[int(np.argmax(sum(np.interp(lag * k, idx, pc) for k in (1, 2, 4))))]))
    held = float(np.mean([abs(b / best - 1) < 0.02 for b in local])) if local else 1.0
    lag = 60 * FR / best
    beat = max(float(np.interp(lag * k, np.arange(len(ac)), ac)) for k in (1, 2, 4)) / strength
    sure = "high" if beat > 0.3 and held > 0.7 else "medium" if beat > 0.12 and held > 0.4 else "low"
    out = {"tempo": round(best, 1), "sure": sure, "also": others,
           "attacks_per_s": round(attacks(rise) / max(len(rise) / FR, 1e-9), 1)}
    if heard and heard["tempo"]:  # beats that keep their distance
        gaps = np.diff(heard["beats"])
        even = float(np.mean(np.abs(gaps / np.median(gaps) - 1) < 0.08))
        out["sure"] = "high" if even > 0.9 else "medium" if even > 0.7 else "low"
        out["beats_per_bar"] = heard["per"]
    if held < 0.6 and local:
        out["moves"] = f"the pulse wanders ({min(local):.0f}-{max(local):.0f}): played freely, or a tempo change"
    return out


def attacks(rise: np.ndarray, floor: float | None = None) -> int:
    """How many attacks stand out of the curve."""
    if len(rise) < 3:
        return 0
    floor = _floor(rise) if floor is None else floor
    r = rise
    peak = (r[1:-1] > r[:-2]) & (r[1:-1] >= r[2:]) & (r[1:-1] > floor)
    return int(peak.sum())


def _floor(rise: np.ndarray) -> float:
    return 0.2 * float(np.percentile(rise, 98)) if len(rise) else 0.0


def keys(chroma: np.ndarray, bass: np.ndarray) -> dict:
    c = chroma.mean(0)
    if float(c.max(initial=0)) <= 0:
        return {"keys": [], "sure": "low"}
    got = sorted(((float(np.corrcoef(c, np.roll(pr, r))[0, 1]), r, m) for m, pr in PROFILES.items() for r in range(12)),
                 reverse=True)
    v, r, m = got[0]
    rel = ((r + 9) % 12, "minor") if m == "major" else ((r + 3) % 12, "major")
    b = bass.mean(0)
    if b[rel[0]] > 1.25 * b[r] and next(g[0] for g in got if g[1:] == rel) > v - 0.12:
        (r, m), rel = rel, (r, m)  # same notes; the bass sits on the other one's home
    outside = next((g for g in got if (g[1], g[2]) not in ((r, m), rel)), None)
    gap = v - outside[0]
    out = [f"{NAMES[m][r]} {m}", f"{NAMES[rel[1]][rel[0]]} {rel[1]}"]
    if gap < 0.06:
        out.append(f"{NAMES[outside[2]][outside[1]]} {outside[2]}")
    return {"keys": out, "sure": "medium" if v > 0.75 and gap > 0.06 else "low"}


def edges(f: dict, seconds: float, tempo: float, heard: dict | None = None) -> list[float]:
    """Where the music changes: the times its sound (level per band, how much it moves) before and after differ most.
    Looked for in blocks of two beats laid on the attacks, because music changes on its own grid; where the bar lines
    are known (heard: chordbeat.read()), only at those."""
    rise = f["rise"]
    length = 120 / tempo * FR
    phase = max(range(int(length)), key=lambda o: float(
        rise[np.minimum(np.round(np.arange(o, len(rise) - 1, length)).astype(int), len(rise) - 1)].mean()), default=0)
    st = np.round(np.arange(phase, len(rise), length)).astype(int)
    line = None
    if heard and heard["per"]:
        at, line, k = [], [], 0
        for t in heard["beats"]:
            k = 0 if np.abs(heard["bars"] - t).min() < 0.01 else k
            if k % 2 == 0:
                at.append(min(int(round(t * FR)), len(rise) - 1))
                line.append(k == 0)
            k += 1
        st = np.array(at)
        length = float(np.median(np.diff(st)))
    n = len(st) - 1
    if seconds < 2 * MIN_SECTION or n < 8:
        return []
    x = np.array([np.concatenate([f["level"][a:b].mean(0), f["level"][a:b].std(0)]) for a, b in zip(st, st[1:])])
    x = (x - x.mean(0)) / (x.std(0) + 1e-6)
    cs = np.concatenate([np.zeros((1, x.shape[1])), np.cumsum(x, 0)])
    nov = np.zeros(n)
    for w in (8, 16):  # 16 and 32 beats either side
        for i in range(2, n - 1):
            a, b = max(0, i - w), min(n, i + w)
            before, after = (cs[i] - cs[a]) / (i - a), (cs[b] - cs[i]) / (b - i)
            # few blocks on one side make a loud difference by chance
            nov[i] += float(np.linalg.norm(after - before)) * math.sqrt(min(i - a, b - i) / w)
    floor = float(nov[2:n - 1].mean() + (0.3 * nov[2:n - 1].std() if line is None else 0))
    if line is not None:
        nov[~np.array(line[:n])] = 0
    gap = max(2, math.ceil(MIN_SECTION * FR / length))
    kept: list[int] = []
    for i in sorted(range(2, n - 1), key=lambda i: -nov[i]):
        if (nov[i] > floor and nov[i] == nov[max(0, i - 2):i + 3].max() and all(abs(i - j) >= gap for j in kept)
                and MIN_SECTION / 2 < st[i] / FR < seconds - MIN_SECTION / 2):
            kept.append(i)
    return [round(float(st[i] / FR), 2) for i in sorted(kept)]


def _trim(audio: np.ndarray, sr: int) -> tuple[int, int]:
    """First and last sample above -60 dB of the peak: silence around a recording is not part of its dynamics."""
    loud = np.abs(audio).max(axis=0)
    on = np.where(loud > float(loud.max(initial=0)) * 1e-3)[0]
    if not len(on):
        return 0, audio.shape[1]
    return max(0, int(on[0]) - sr // 20), min(audio.shape[1], int(on[-1]) + sr // 20)


def read(file: str | Path, sr: int = MIX_SR) -> np.ndarray:
    """The recording without the silence around it, (2, n) at sr."""
    import soundfile as sf

    from .engine import _read
    try:
        seconds = sf.info(str(file)).duration
    except sf.LibsndfileError as e:
        raise ValueError(f"{Path(file).name} could not be read as audio: damaged, or not what its name says") from e
    if seconds > MAX_SECONDS:
        raise ValueError(f"{Path(file).name} is {clock(seconds)} long: a reference is one piece of music, at most "
                         f"{MAX_SECONDS // 60} minutes")
    a = _read(Path(file), sr)
    if a.shape[1] < 5 * sr or float(np.abs(a).max(initial=0)) < 1e-4:
        raise ValueError(f"{Path(file).name} is silent or under 5 seconds: nothing to measure")
    i, j = _trim(a, sr)
    return a[:, i:j]


def measure(file: str | Path) -> dict:
    """The whole sheet of a recording: mix, groove, key, form (see the module's notes), and `detail`, what listen()
    needs to compare one section."""
    from scipy.signal import resample_poly

    from . import listening
    a = read(file)
    seconds = a.shape[1] / MIX_SR
    mono = resample_poly(a.mean(axis=0), 147, 320)  # 48000 -> 22050
    f = _features(mono)
    heard = chordbeat.read(mono) if chordbeat.available() else None
    g = groove(f["rise"], heard)
    cuts = [0.0, *edges(f, seconds, g["tempo"], heard), seconds]
    kw = listening._k_weight(a, MIX_SR)
    floor = _floor(f["rise"])
    secs, detail = [], []
    for s, e in zip(cuts, cuts[1:]):
        i, j = int(s * MIX_SR), int(e * MIX_SR)
        fi, fj = int(s * FR), max(int(s * FR) + 1, int(e * FR))
        m = listening.mix_summary(a[:, i:j], MIX_SR)
        detail.append({"from": round(s, 2), "to": round(e, 2), "level": listening._span_lufs(kw, i, j), "mix": m})
        secs.append({"at": clock(s), "seconds": round(e - s, 1),
                     "attacks_per_s": round(attacks(f["rise"][fi:fj], floor) / max(e - s, 1e-9), 1),
                     "brightness_hz": m["brightness_hz"]})
    loudest = max((d["level"] for d in detail if d["level"] is not None), default=0.0)
    for row, d in zip(secs, detail):
        d["under"] = None if d["level"] is None else round(d["level"] - loudest, 1)
        row.update(level_db=d["under"], beats=int(round(row["seconds"] * g["tempo"] / 60)))
    # a level curve for the page: 0 = the loudest moment, dB
    n = 120
    step = max(1, a.shape[1] // n)
    curve = [listening._span_lufs(kw, k * step, (k + 1) * step) for k in range(n)]
    top = max((v for v in curve if v is not None), default=0.0)
    key = keys(f["chroma"], f["bass"])
    return {"version": VERSION, "seconds": round(seconds, 1), "mix": listening.mix_summary(a, MIX_SR), "groove": g,
            "key": key, "form": {"sections": secs}, "chords": heard and chords(heard, cuts, key["keys"]),
            "curve": [None if v is None else round(max(-40.0, v - top), 1) for v in curve], "detail": detail}


def chords(heard: dict, cuts: list[float], names: list[str]) -> dict:
    """The progression of each section, spelled for the likeliest key; `main`: the four heard longest, in order;
    `doubtful`: the share of the time marked "?"."""
    from .theory import Key
    flats = Key(names[0]).flats if names else False
    got = heard["chords"]
    long = [x["to"] - x["from"] for x in got]
    unsure = sum(t for x, t in zip(got, long) if min(c[2] for c in x["chords"]) < chordbeat.DOUBT)
    held: dict[int, float] = {}
    for x, t in zip(got, long):
        for k, _n, _v in x["chords"]:
            held[k] = held.get(k, 0) + t / len(x["chords"])
    most = sorted((k for k in held if k < 168), key=held.get, reverse=True)[:4]
    main = [chordbeat.name(k, flats) for k in held if k in most]
    out = []
    for s, e in zip(cuts, cuts[1:]):
        if heard["per"]:
            part = [x for x in got if s <= x["from"] + 0.5 < e]
        else:
            part = [x for x in got if min(x["to"], e) - max(x["from"], s) > min(1.0, (x["to"] - x["from"]) / 2)]
        if part:
            out.append({"at": clock(s), **({"bars": len(part)} if heard["per"] else {}),
                        "chords": chordbeat.told(part, flats)})
    return {"by": "bar" if heard["per"] else "change", "main": main, "sections": out,
            "doubtful": round(unsure / max(sum(long), 1e-9), 2)}


# ---- in a session ---------------------------------------------------------------------------------------------------

def folder(p: Project) -> Path:
    return p.root / "references"


def find(p: Project, file: str) -> Path:
    """A reference's file: absolute, or relative to the project folder or the session's (a take reads the session's)."""
    path = Path(str(file)).expanduser()
    if path.is_absolute():
        return path
    own = p.path / path
    return own if own.is_file() else p.root / path


def rows(p: Project) -> list[dict]:
    """The brief's references as {file, use, note, path}; brief["reference_file"] counts as one for the mix."""
    brief = p.brief or {}
    out = [{**r, "path": find(p, r["file"])} for r in brief.get("reference_tracks") or [] if r.get("file")]
    one = str(brief.get("reference_file") or "").strip()
    if one and all(find(p, one) != r["path"] for r in out):
        out.append({"file": one, "use": ["mix"], "path": find(p, one)})
    return out


def _uses(use) -> list[str]:
    got = [str(u).strip().lower() for u in (use.replace("+", ",").split(",") if isinstance(use, str) else use)]
    got = [u for u in got if u]
    if "all" in got:
        return list(USES)
    bad = [u for u in got if u not in USES]
    if bad or not got:
        raise ValueError(f"use {', '.join(bad) or 'is empty'}: what to borrow is any of {', '.join(USES)} (or all)")
    return [u for u in USES if u in got]


def _which(p: Project, which) -> int:
    """The place in rows() of a reference: its number (from 1), its file as listed, or its name."""
    got = rows(p)
    s = str(which).strip()
    if s.isdigit():
        i = int(s) - 1
    else:
        i = next((k for k, r in enumerate(got) if r["file"] == s), -1)
        if i < 0 and not set(s) & set("/\\"):
            i = next((k for k, r in enumerate(got) if s.lower() in (r["path"].name.lower(), r["path"].stem.lower())), -1)
    if not 0 <= i < len(got):
        raise ValueError(f"No reference track {which!r}: " + (", ".join(f"{k}. {r['path'].name}" for k, r in
                                                                       enumerate(got, 1)) or "there are none"))
    return i


def known(p: Project, file) -> bool:
    """Whether `file` names a reference that is here (else it is a path to add)."""
    try:
        _which(p, file)
        return True
    except ValueError:
        if not Path(str(file)).suffix and not Path(str(file)).expanduser().is_file():
            raise  # a number or a name, not a recording's path
        return False


def check(file: str | Path) -> Path:
    src = Path(str(file)).expanduser()
    if src.suffix.lower() not in AUDIO_EXT:
        raise ValueError(f"{src.name}: a reference track is one of {', '.join(sorted(AUDIO_EXT))}")
    if not src.is_file():
        raise FileNotFoundError(f"No file {src}")
    return src


def add(p: Project, file: str | Path, use=None, note: str | None = None) -> dict:
    """Copy a recording into the session and list it in the brief (the caller saves the project)."""
    from .picture import _dest
    src = check(file)
    dst = src if folder(p).resolve() in src.resolve().parents else _dest(folder(p), src)
    if dst != src and not dst.exists():
        shutil.copy2(src, dst)
    rel = dst.resolve().relative_to(p.root.resolve()).as_posix()
    refs = [dict(r) for r in p.brief.get("reference_tracks") or []]
    row = next((r for r in refs if r["file"] == rel), None)
    if row is None:
        row = {"file": rel, "use": ["mix"]}
        refs.append(row)
    change(row, use, note)
    p.brief["reference_tracks"] = refs
    return row


def change(row: dict, use=None, note: str | None = None) -> None:
    if use is not None:
        row["use"] = _uses(use)
    if note is not None:
        row["note"] = note.strip()
        if not row["note"]:
            row.pop("note")


def receive(p: Project, name: str, part: Path) -> Path:
    """Keep a file the page sent: under its own name, or the same recording that is already here."""
    import filecmp
    src = folder(p) / re.sub(r'[<>:"|?*\x00-\x1f]', "_", name.replace("\\", "/").rsplit("/", 1)[-1])
    if src.suffix.lower() not in AUDIO_EXT:
        raise ValueError(f"{src.name}: a reference track is one of {', '.join(sorted(AUDIO_EXT))}")
    dst, n = src, 2
    while dst.exists():
        if filecmp.cmp(dst, part, shallow=False):
            part.unlink()
            return dst
        dst, n = src.with_name(f"{src.stem}-{n}{src.suffix}"), n + 1
    os.replace(part, dst)
    return dst


def adopt(p: Project) -> None:
    """Turn the older brief["reference_file"] into a listed reference, so it can be changed like the others."""
    one = p.brief.get("reference_file")
    if one and find(p, one).is_file():
        p.brief.pop("reference_file")
        add(p, find(p, one))


def edit(p: Project, which, use=None, note: str | None = None, remove: bool = False) -> None:
    i, refs = _which(p, which), [dict(r) for r in p.brief.get("reference_tracks") or []]
    if i >= len(refs):  # brief["reference_file"], and adopt() did not find its file
        if not remove:
            raise ValueError(f"no file at {rows(p)[i]['path']}")
        p.brief.pop("reference_file")
    elif remove:  # the file stays in the session folder: a take may still list it
        del refs[i]
    else:
        change(refs[i], use, note)
    if refs:
        p.brief["reference_tracks"] = refs
    else:
        p.brief.pop("reference_tracks", None)


def _kept(p: Project, path: Path) -> Path:
    st = path.stat()
    mark = f"{path.name}|{st.st_size}|{st.st_mtime_ns}|{VERSION}"  # the copy in the session keeps all three
    if chordbeat.available():
        mark += "|chords"  # installed later: measured again
    return p.root / "cache" / f"reference-{hashlib.sha1(mark.encode()).hexdigest()[:16]}.json"


def sheet(p: Project, path: Path, now: bool = True) -> dict | None:
    """What a recording measures, from the session's cache, or measured now (now=False: None when it is not there)."""
    if not path.is_file():
        return None
    kept = _kept(p, path)
    try:
        return json.loads(kept.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        if not now:
            return None
    got = measure(path)
    kept.parent.mkdir(parents=True, exist_ok=True)
    tmp = kept.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(got), encoding="utf-8")
    os.replace(tmp, kept)
    return got


def line(p: Project, r: dict, now: bool = False) -> dict:
    """A reference in few words, for project_info: what every seat needs of what is borrowed."""
    out = {"file": Path(r["file"]).name, "use": r["use"], **({"note": r["note"]} if r.get("note") else {})}
    s = sheet(p, r["path"], now)
    if not s:
        return {**out, "missing" if not r["path"].is_file() else "not_measured": True}
    g = s["groove"]
    if "groove" in r["use"]:
        out["groove"] = (f"{g['tempo']:g} bpm ({g['sure']} confidence" + (f"; or {', '.join(f'{b:g}' for b in g['also'])}"
                         if g["also"] else "") + f"), " + (f"{g['beats_per_bar']} beats a bar, " if g.get("beats_per_bar") else "")
                         + f"{g['attacks_per_s']} attacks/s")
    if "key" in r["use"]:
        out["key"] = f"{' or '.join(s['key']['keys'])} ({s['key']['sure']} confidence)" if s["key"]["keys"] else "unclear"
    if "chords" in r["use"]:
        c = s["chords"]
        out["chords"] = " | ".join(f"{x['at']} {x['chords']}" for x in c["sections"]) if c else chordbeat.missing()
        if c and c["by"] == "change":
            out["chords"] += " (in order; no steady bar found, so how long each lasts is not told)"
    if "form" in r["use"]:  # start, length, level under the loudest section, attacks a second
        out["form"] = " | ".join(f"{x['at']} {x['seconds']:g}s {x['level_db']}dB {x['attacks_per_s']}/s"
                                 for x in s["form"]["sections"])
    if "mix" in r["use"]:
        out["mix"] = "listen() compares with it"
    return out
