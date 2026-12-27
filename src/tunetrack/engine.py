"""Rendering: per-track renders (cached, parallel, isolated in worker processes), mixing (volume/pan automation,
sends, buses), master chain, loudness normalisation, limiting, seamless loops, stems and layer exports."""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import struct
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import numpy as np
import soundfile as sf

from . import analysis, config, drumkits, eqmap, plugins
from .model import Device, Project, Track, file_lock
from .synths import fx_dsp, synth_dsp


# ---- device resolution ------------------------------------------------------------------------------------

def resolve_device(dev: Device, p: Project, instrument: bool, groups: list[str] | None = None) -> dict | None:
    """Device -> fully resolved spec the worker can load (paths, states, compiled DSP text). Its automation rides
    along as written (beats), so a changed lane renders the track again. groups: only these pieces of a built-in kit."""
    spec = _resolve_device(dev, p, instrument, groups)
    if spec is not None and dev.automation:
        spec["automation"] = dev.to_json().get("automation", {})
    return spec


def _resolve_device(dev: Device, p: Project, instrument: bool, groups: list[str] | None = None) -> dict | None:
    if dev.bypass:
        return None
    if dev.type == "synth":
        return {"type": "synth", "dsp": synth_dsp(dev.name, dev.params), "voices": 32}
    if dev.type == "builtin" and dev.name == "eq":
        eng = eqmap.engine_for(dev, p)
        entry = eqmap.plugin_entry(eng)
        if entry:  # the same settings on SSL Channel Strip 2 / TDR Nova (eqmap.warnings reports a missing plugin)
            return {"type": "vst3", "path": entry["path"], "host": entry["host"], "shell": entry.get("shell"),
                    "state": None, "params": eqmap.translate(eng, dev.params)[0], "name": entry["name"]}
    if dev.type == "builtin":
        spec = {"type": "faust", "dsp": fx_dsp(dev.name, dev.params, p.tempo, song_end=p.end)}
        if dev.sidechain and not instrument:
            spec["dsp_sc"] = fx_dsp(dev.name, dev.params, p.tempo, sidechain=True)
            spec["sidechain"] = dev.sidechain  # a track id; Renderer swaps it for the key track's render
        return spec
    if dev.type in ("kit", "drum"):  # worked out once, then a sampled instrument like any other
        build = drumkits.build_kit if dev.type == "kit" else drumkits.build_keys
        only = {"groups": groups} if dev.type == "kit" and groups is not None else {}
        return {"type": "sfz", "path": str(build(dev.name, dev.params, **only).resolve())}
    if dev.type == "sfz":
        path = Path(dev.name)
        if not path.is_absolute():
            for base in [p.root] + [Path(d) for d in config.load_config().get("sample_dirs", [])]:
                if base and (Path(base) / path).exists():
                    path = Path(base) / path
                    break
        if not path.exists():
            raise FileNotFoundError(f"SFZ file not found: {dev.name}")
        return {"type": "sfz", "path": str(path.resolve())}
    if dev.type == "vst3":
        state = None
        name = dev.name
        extra = {}
        if dev.patch:
            meta = plugins.get_patch(dev.patch)
            name = meta["plugin"]
            sfile = plugins.state_file(meta)
            state = str(sfile) if sfile and sfile.exists() else None
            if meta.get("channel"):  # a slot of a multitimbral plugin (HALion: slot N listens on channel N)
                extra["channel"] = int(meta["channel"])
        if dev.state:  # what was set in the plugin's window for this device
            own = device_state_path(p, dev.state)
            if not Path(own).exists():
                raise FileNotFoundError(f"{dev.name}: its saved settings are missing ({dev.state})")
            state = own
        entry = plugins.resolve(name)
        if instrument and entry["kind"] != "instrument":
            raise ValueError(f"{entry['name']} is an effect, not an instrument")
        if dev.sidechain and not instrument:
            extra["sidechain"] = dev.sidechain  # a track id; Renderer swaps it for the key track's render
        return {"type": "vst3", "path": entry["path"], "host": entry["host"], "shell": entry.get("shell"),
                "state": state, "params": dev.params, "name": entry["name"], **extra}
    raise ValueError(f"Unknown device type {dev.type!r}")


def outputs_of(p: Project, t: Track) -> list[Track]:
    """The output tracks fed by `t`'s instrument (a drum kit split into its pieces), in track order."""
    return [x for x in p.tracks if x.kind == "output" and (x.feed or {}).get("track") == t.id]


def kit_groups(p: Project, t: Track) -> list[str] | None:
    """The groups (drumkits.GROUPS) of a split built-in kit that strip `t` plays: an output track its own, the kit's
    own track what has no output track. None for any other track: it plays all its instrument has."""
    if t.kind == "output":
        src = next((x for x in p.tracks if x.id == (t.feed or {}).get("track")), None)
        if src is None or src.instrument is None or src.instrument.type != "kit":
            return None
        return [g for g in [(t.feed or {}).get("group")] if g in drumkits.GROUPS]
    if t.kind != "midi" or t.instrument is None or t.instrument.type != "kit" or not (outs := outputs_of(p, t)):
        return None
    out = {(x.feed or {}).get("group") for x in outs}
    return [g for g in drumkits.GROUPS if g not in out]


def strip_track(p: Project, t: Track) -> Track:
    """The track as its strip plays it. Each strip of a split built-in kit is an instrument track of its own, with
    the kit's notes for its pieces; any other track is itself."""
    groups = kit_groups(p, t)
    if groups is None:
        return t
    src = t if t.kind == "midi" else p.track(t.feed["track"])
    notes = drumkits.group_notes(groups)
    clips = [replace(c, notes=[n for n in c.notes if n.pitch in notes]) for c in src.clips]
    return replace(t, kind="midi", instrument=src.instrument, clips=clips)


def feeds_outputs(spec: dict | None) -> bool:
    """True when a track's render spec plays its instrument with the outputs switched on."""
    return bool(((spec or {}).get("instrument") or {}).get("outs"))


def device_state_path(p: Project, rel: str) -> str:
    """The file a device's own state (Device.state) is kept in, spelt as every spec gives it: the live engine
    keeps a plugin playing across reloads only while its state file's name stays the same."""
    return str(Path(p.root) / rel)


def offline_backend() -> str:
    """Who renders offline: "engine" (the live engine in engine/, so agents measure what the owner hears) or
    "dawdreamer" (the original worker). The library config's `offline_engine` picks; "auto" (the default) is the
    engine when it is built."""
    want = str(config.load_config().get("offline_engine", "auto")).lower()
    if want == "dawdreamer":
        return "dawdreamer"
    from .live import BLOCKED, engine_exe, engine_runs
    if engine_exe() is None:
        if want == "engine":
            raise RuntimeError("offline_engine is 'engine' but the engine is not built (see engine/README.md)")
        return "dawdreamer"
    if not engine_runs():
        if want == "engine":
            raise RuntimeError(BLOCKED)
        return "dawdreamer"
    return "engine"


def _is_sfz(spec: dict) -> bool:
    return (spec.get("instrument") or {}).get("type") == "sfz"


def _fingerprint(obj) -> str:
    def files(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("state", "path", "audio_in") and isinstance(v, str) and Path(v).exists():
                    st = Path(v).stat()
                    yield f"{v}:{st.st_mtime_ns}:{st.st_size}"
                else:
                    yield from files(v)
        elif isinstance(o, list):
            for v in o:
                yield from files(v)
    blob = json.dumps(obj, sort_keys=True, default=str) + "|".join(files(obj)) + config.ENGINE_VERSION
    return hashlib.sha1(blob.encode()).hexdigest()[:20]


# ---- MIDI ------------------------------------------------------------------------------------------------

def _track_events(p: Project, t: Track, tpb: int, channel: int = 0) -> tuple[list, int]:
    """(tick, order, message) events for a track's notes, CCs and pitch bend; notes past a clip's end are hidden."""
    import mido
    events = []
    count = 0
    for c in t.clips:
        if c.muted or c.kind != "midi":
            continue
        for n in c.notes:
            if n.start >= c.length - 1e-9:
                continue
            on = c.start + n.start
            off = c.start + min(n.end, c.length + 8)
            if off <= on:
                continue
            events.append((int(round(on * tpb)), 2, mido.Message("note_on", note=int(n.pitch), velocity=int(n.vel), channel=channel)))
            events.append((int(round(off * tpb)), 1, mido.Message("note_off", note=int(n.pitch), velocity=0, channel=channel)))
            count += 1
        for lane, pts in c.cc.items():
            for b, v in pts:
                tick = int(round((c.start + b) * tpb))
                if lane == "bend":
                    msg = mido.Message("pitchwheel", pitch=int(max(-8192, min(8191, v * 8191))), channel=channel)
                else:
                    msg = mido.Message("control_change", control=int(lane), value=int(max(0, min(127, v))), channel=channel)
                events.append((tick, 0, msg))
    return events, count


def _tempo_events(p: Project, tpb: int) -> list:
    import mido
    tm = p.tempo_map()
    return [(int(round(b * tpb)), 0, mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm))) for b, bpm in zip(tm.beats, tm.bpms)]


def _to_track(events: list, head: list | None = None):
    import mido
    tr = mido.MidiTrack()
    for m in head or []:
        tr.append(m)
    last = 0
    for tick, _o, msg in sorted(events, key=lambda e: (e[0], e[1])):
        tr.append(msg.copy(time=tick - last))
        last = tick
    return tr


def write_midi(p: Project, t: Track, path: Path, channel: int = 0) -> int:
    """Write a track's clips to a type-0 MIDI file with the project's tempo map. Returns the note count."""
    import mido
    tpb = 960
    events, count = _track_events(p, t, tpb, channel)
    mf = mido.MidiFile(ticks_per_beat=tpb)
    mf.tracks.append(_to_track(_tempo_events(p, tpb) + events))
    mf.save(str(path))
    return count


# ---- audio helpers -------------------------------------------------------------------------------------------

def _read(path: Path, sr: int) -> np.ndarray:
    data, fsr = sf.read(str(path), dtype="float32", always_2d=True)
    if data.shape[1] == 1:
        data = np.repeat(data, 2, axis=1)
    data = data[:, :2].T
    if fsr != sr:
        from math import gcd
        from scipy.signal import resample_poly
        g = gcd(sr, fsr)
        data = resample_poly(data, sr // g, fsr // g, axis=1).astype(np.float32)
    return data


def audio_track_input(p: Project, t: Track, n: int) -> np.ndarray:
    sr = p.sample_rate
    tm = p.tempo_map()
    buf = np.zeros((2, n), dtype=np.float32)
    for c in t.clips:
        if c.muted or c.kind != "audio" or not c.file:
            continue
        f = Path(c.file)
        if not f.is_absolute():
            f = p.root / f
        if c.bpm or c.pitch or c.warp:
            start = int(round(tm.sec(c.start) * sr))
            seg = _stretched_clip(p, c, f, tm, sr)
            if seg is None:
                continue
        else:
            data = _read(f, sr)
            a = int(round(c.offset * sr))
            start = int(round(tm.sec(c.start) * sr))
            length = int(round((tm.sec(c.end) - tm.sec(c.start)) * sr))
            seg = data[:, a:a + length].copy()
            if seg.shape[1] == 0:
                continue
        seg *= 10 ** (c.gain_db / 20)
        k = min(int(c.fade_in * sr), seg.shape[1])
        if k > 0:
            seg[:, :k] *= np.linspace(0, 1, k)[None, :]
        k = min(int(c.fade_out * sr), seg.shape[1])
        if k > 0:
            seg[:, -k:] *= np.linspace(1, 0, k)[None, :]
        end = min(n, start + seg.shape[1])
        if start < n:
            buf[:, start:end] += seg[:, : end - start]
    return buf


TAIL_FLOOR_DB = -80.0  # a one-shot's sound has died away once the master stays this far under its peak
TAIL_HOLD = 1.0  # seconds kept after it has, so nothing that lingers is cut
TAIL_FADE = 0.5  # seconds faded out at the very end (all of it already under the floor): no click
_STRETCH_PAD = 0.25  # seconds of source context either side of a tempo segment, dropped after stretching
_STRETCH_XF = 0.01  # crossfade where two tempo segments meet


def _stretch_plan(c, tm, sr: int) -> tuple[int, list[tuple[int, float]]]:
    """(source samples, [(first source sample, stretch factor)] per constant-tempo stretch of a clip)."""
    if not c.bpm:
        return int(round((tm.sec(c.end) - tm.sec(c.start)) * sr)), [(0, 1.0)]
    segs = [(0, tm.bpm_at(c.start) / c.bpm)]
    for b, bpm in zip(tm.beats, tm.bpms):
        if c.start + 1e-9 < b < c.end - 1e-9:
            i = int(round((b - c.start) * 60 / c.bpm * sr))
            if i > segs[-1][0]:
                segs.append((i, bpm / c.bpm))
            else:
                segs[-1] = (segs[-1][0], bpm / c.bpm)
    return int(round(c.length * 60 / c.bpm * sr)), segs


_STRETCH_CAL: dict[tuple, tuple[float, float]] = {}  # (sr, factor, pitch) -> (pitch nudge, drift)


def _rubberband(x: np.ndarray, sr: int, f: float, pitch: float) -> np.ndarray:
    import pedalboard
    return pedalboard.time_stretch(np.ascontiguousarray(x, dtype=np.float32), sr, stretch_factor=float(f),
                                   pitch_shift_in_semitones=float(pitch), high_quality=True,
                                   preserve_formants=False)  # formant keeping drops a pure tone ~9 dB


def _stretch_drift(sr: int, f: float, pitch: float) -> float:
    """How far Rubber Band's real rate is off the asked one (its realtime engine rounds its hops: up to ~0.3%,
    so ~10 ms late or early per 3 s), measured on a click train: output seconds of error per output second."""
    per = int(0.25 * max(1.0, f) * sr)
    x = np.zeros((2, per * 24), np.float32)  # shorter trains misjudge it: the rate settles over seconds
    burst = (0.8 * np.sin(2 * np.pi * 3000 * np.arange(96) / sr)).astype(np.float32)
    for i in range(0, x.shape[1], per):
        x[:, i:i + 96] = burst
    e = np.abs(_rubberband(x, sr, f, pitch)[0])
    want = np.arange(1, 23) * per / f / sr
    got, drift, win = [], 0.0, int(0.1 * sr)
    for s in want:  # follow the drift so far so a click is always found near where it now is
        c = int(round(s * (1 + drift) * sr))
        w = e[max(0, c - win):c + win]
        if w.size == 0 or w.max() <= 0:
            break
        got.append((max(0, c - win) + int(np.argmax(w > 0.5 * w.max()))) / sr)
        if len(got) > 2:
            drift = np.polyfit(want[:len(got)], np.array(got) - want[:len(got)], 1)[0]
    return float(drift) if len(got) > 4 else 0.0


def _stretch_cal(sr: int, f: float, pitch: float) -> tuple[float, float]:
    """(pitch nudge in semitones, drift) to run a stretch with. The drift is undone by resampling, which moves
    the pitch by the same ratio; a nudge of a few hundredths of a semitone is picked so that what is left of
    both is below ~0.5 cent."""
    k = (sr, round(f, 9), round(pitch, 6))
    if k not in _STRETCH_CAL:
        best = None
        for nudge in (0.0, 0.01, -0.01, 0.02, -0.02, 0.03, -0.03):
            d = _stretch_drift(sr, f, pitch + nudge)
            err = abs(nudge / 12 * math.log(2) + math.log1p(d))
            if best is None or err < best[0]:
                best = (err, nudge, d)
            if err < 5e-4:
                break
        _STRETCH_CAL[k] = (best[1], best[2])
    return _STRETCH_CAL[k]


def _rescale(y: np.ndarray, r: float) -> np.ndarray:
    """y played r times as fast (r close to 1), by band-limited resampling."""
    from fractions import Fraction

    from scipy.signal import resample_poly
    q = Fraction(1 / r).limit_denominator(5000)
    if q == 1:
        return y
    return resample_poly(y, q.numerator, q.denominator, axis=1).astype(np.float32)


_PIECES: "OrderedDict[tuple, np.ndarray]" = OrderedDict()  # stretched warp pieces, most recent last
_PIECES_MAX = 2 * 48000 * 240  # samples kept (about 4 stereo minutes)
_WARP_QUICK = 2.0  # seconds: a warp piece shorter than this skips the rate calibration (its error is under ~6 ms)
_WARP_XF = 0.001  # seconds: the crossfade into a piece that starts on a hit (short: the stretcher smears a hit a
_WARP_LEAD = 0.00025  # little back in time, so only the last moment before it may come from that piece) and how
#                       long before the hit it ends


def _time_stretch(src: np.ndarray, sr: int, segs: list[tuple[int, float]], pitch: float,
                  marked: frozenset | set = frozenset(), ck: str | None = None, head: int = 0,
                  tail: int = 0) -> np.ndarray:
    """Rubber Band stretch. Each constant-tempo segment is stretched on its own with a constant factor (exact
    timing; a per-sample factor array lags tempo steps by tens of ms) and the pieces crossfade at the seams.
    Rubber Band's rate error is measured once per factor and pitch and resampled away.

    Warp markers (warp.plan): `marked` pieces start at a marker, on a hit; the crossfade into one ends just before
    the hit so the hit itself is never a blend of two pieces. ck (the source's cache key) keeps each stretched
    piece in memory, so moving one marker only stretches the pieces either side of it again. head/tail: samples
    of src before the first piece and after the last one, there only as context (a hit right at the start would
    otherwise be the first thing the stretcher hears, and comes out softened)."""

    def run(x, f, lo=0, hi=0):
        if abs(f - 1) < 1e-12 and not pitch:
            return x
        key = (ck, lo, hi, round(f, 12), pitch) if ck else None
        if key in _PIECES:
            _PIECES.move_to_end(key)
            return _PIECES[key]
        if ck and x.shape[1] / f < _WARP_QUICK * sr:
            y = _rubberband(x, sr, f, pitch)
        else:
            nudge, d = _stretch_cal(sr, f, pitch)
            y = _rubberband(x, sr, f, pitch + nudge)
            y = _rescale(y, 1 + d) if abs(d) > 1e-5 else y
        if key:
            _PIECES[key] = y
            n = sum(v.size for v in _PIECES.values())
            while n > _PIECES_MAX and len(_PIECES) > 1:
                n -= _PIECES.popitem(last=False)[1].size
        return y
    if len(segs) == 1 and not head and not tail:
        return run(src, segs[0][1], 0, src.shape[1])
    L = src.shape[1]
    segs = [(i + head, f) for i, f in segs]
    bounds = [i for i, _ in segs] + [L - tail]
    outs = [0.0]
    for k, (i0, f) in enumerate(segs):
        outs.append(outs[-1] + (bounds[k + 1] - i0) / f)
    total = int(round(outs[-1]))
    out = np.zeros((2, total), np.float32)
    pad, h = int(_STRETCH_PAD * sr), max(1, int(_STRETCH_XF * sr / 2))
    last = len(segs) - 1
    # each seam's crossfade: (first output sample, length); one into a hit ends just before it
    xf = [(0, 0)] + [(int(round(outs[k])) - int(_WARP_LEAD * sr) - int(_WARP_XF * sr), int(_WARP_XF * sr))
                     if k in marked else (int(round(outs[k])) - h, 2 * h) for k in range(1, len(segs))] + [(total, 0)]
    prev = None  # (first output sample, samples) of the piece placed last
    for k, (i0, f) in enumerate(segs):
        lo, hi = max(0, i0 - pad), min(L, bounds[k + 1] + pad)
        if k + 1 in marked:  # the next piece starts on a hit: silence after this one, not the hit, or the
            hi = bounds[k + 1]  # stretcher smears a faint copy of the hit in before it (pre-echo)
            y = run(np.pad(src[:, lo:hi], ((0, 0), (0, pad))), f, lo, -hi)
        else:
            y = run(src[:, lo:hi], f, lo, hi)
        g0 = 0 if k == 0 else max(0, xf[k][0])
        g1 = total if k == last else min(total, sum(xf[k + 1]))
        if g1 <= g0:
            continue
        y0 = int(round((i0 - lo) / f - outs[k])) + g0  # index in y of output sample g0
        piece = np.zeros((2, g1 - g0), np.float32)
        a, b = max(0, y0), min(y.shape[1], y0 + g1 - g0)
        if b > a:
            piece[:, a - y0:b - y0] = y[:, a:b]
        out[:, g0:g1] = piece
        if prev is not None:
            e = min(g0 + xf[k][1], g1, prev[0] + prev[1].shape[1])
            if e > g0:
                out[:, g0:e] = _xfade(prev[1][:, g0 - prev[0]:e - prev[0]], piece[:, :e - g0], xf[k][1])
        prev = (g0, piece)
    return out


def _xfade(a: np.ndarray, b: np.ndarray, n: int) -> np.ndarray:
    """a fading into b over n samples (a and b are its first samples). Two stretched pieces of the same sound are
    only partly in phase, so a plain linear crossfade dips: the gains are raised by how alike the two are, which
    keeps the level steady (a correlation-compensated crossfade)."""
    t = np.linspace(0, 1, n, dtype=np.float32)[:a.shape[1]]
    den = float(np.sqrt(np.sum(a * a) * np.sum(b * b)))
    rho = min(1.0, max(-0.6, float(np.sum(a * b)) / den)) if den > 1e-12 else 1.0
    g = 1 / np.sqrt(np.maximum((1 - t) ** 2 + t ** 2 + 2 * rho * t * (1 - t), 0.25))
    return (a * (1 - t) + b * t) * g


def _stretch_key(c, f: Path, tm, sr: int) -> str:
    """The cache key of a stretched audio clip (cache/stretch-<key>.wav)."""
    import pedalboard
    span = int(round((tm.sec(c.end) - tm.sec(c.start)) * sr))
    src_len, segs, marked = _plan(c, tm, sr)
    st = f.stat()
    what = {"file": str(f.resolve()), "mtime": st.st_mtime_ns, "size": st.st_size, "offset": c.offset,
            "src": src_len, "bpm": c.bpm, "pitch": c.pitch, "sr": sr, "segs": segs, "span": span,
            "pedalboard": pedalboard.__version__, "v": 1}
    if c.warp:
        what.update(marked=sorted(marked), ctx=_STRETCH_PAD)
    return hashlib.sha1(json.dumps(what, sort_keys=True).encode()).hexdigest()[:20]


def _plan(c, tm, sr: int) -> tuple[int, list[tuple[int, float]], set[int]]:
    """_stretch_plan, or warp.plan for a clip with hit markers: (source samples, pieces, pieces at a marker)."""
    if c.warp:
        from . import warp
        return warp.plan(tm, c, sr)
    n, segs = _stretch_plan(c, tm, sr)
    return n, segs, set()


def _stretched_clip(p: Project, c, f: Path, tm, sr: int) -> np.ndarray | None:
    """An audio clip with `bpm` (follows the tempo map) and/or `pitch` (semitones), fitted to its song span,
    before gain and fades. Stretched audio is cached as cache/stretch-<key>.wav. None: nothing to play."""
    import os
    import uuid

    span = int(round((tm.sec(c.end) - tm.sec(c.start)) * sr))
    if span <= 0:
        return None
    src_len, segs, marked = _plan(c, tm, sr)
    passthrough = not c.pitch and all(abs(x - 1.0) < 1e-12 for _, x in segs)

    def fit(y: np.ndarray) -> np.ndarray:
        if y.shape[1] < span:
            y = np.pad(y, ((0, 0), (0, span - y.shape[1])))
        return np.ascontiguousarray(y[:, :span], dtype=np.float32)

    out = p.root / "cache" / f"stretch-{_stretch_key(c, f, tm, sr)}.wav"
    if not passthrough and out.exists():
        try:
            return fit(sf.read(str(out), dtype="float32", always_2d=True)[0].T)
        except (OSError, RuntimeError):
            pass  # half-written or locked: stretch again
    data = _read(f, sr)
    a = int(round(c.offset * sr))
    if a >= data.shape[1]:
        return None
    src = data[:, a:a + src_len]
    if src.shape[1] < src_len:
        src = np.pad(src, ((0, 0), (0, src_len - src.shape[1])))
    if passthrough:
        return fit(src.copy())
    ck, head = None, 0
    if c.warp:  # context either side, from the file where it has some
        st, head = f.stat(), int(_STRETCH_PAD * sr)
        ck = f"{f.resolve()}|{st.st_mtime_ns}|{st.st_size}|{sr}|{a - head}"
        pre = data[:, max(0, a - head):a]
        post = data[:, a + src_len:a + src_len + head]
        src = np.concatenate([np.zeros((2, head - pre.shape[1]), np.float32), pre, src, post,
                              np.zeros((2, head - post.shape[1]), np.float32)], axis=1)
    y = fit(_time_stretch(src, sr, segs, c.pitch, marked, ck, head, head))
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(f"{out.stem}.{os.getpid()}-{uuid.uuid4().hex[:8]}.part.wav")
    try:
        sf.write(str(part), y.T, sr, subtype="FLOAT")
        part.replace(out)
    except OSError:
        part.unlink(missing_ok=True)  # another process won the race; its file is the same audio
    return y


def _env(points: list[list[float]], p: Project, n: int, default: float) -> np.ndarray | float:
    if not points:
        return default
    tm = p.tempo_map()
    xs = np.array([tm.sec(b) * p.sample_rate for b, _ in sorted(points)])
    ys = np.array([v for _, v in sorted(points)])
    return np.interp(np.arange(n), xs, ys).astype(np.float32)


def _pan(audio: np.ndarray, pan) -> np.ndarray:
    """Balance-style pan for stereo sources: centre = unity, hard side = other channel silent."""
    pan = np.clip(pan, -1, 1)
    gl = np.minimum(1.0, 1.0 - pan)
    gr = np.minimum(1.0, 1.0 + pan)
    return np.stack([audio[0] * gl, audio[1] * gr])


def limiter(audio: np.ndarray, sr: int, ceiling_db: float = -1.0, lookahead_ms: float = 5.0) -> tuple[np.ndarray, float]:
    """Brick-wall lookahead limiter: the true peak (between the samples too) stays at or under the ceiling.
    Returns (audio, max gain reduction dB)."""
    from scipy.ndimage import minimum_filter1d, uniform_filter1d
    ceil = 10 ** (ceiling_db / 20)
    peak = np.abs(audio).max(axis=0)
    if float(peak.max(initial=0)) <= ceil / 4:  # 12 dB under: nothing between the samples gets there
        return audio, 0.0
    peak = np.maximum(peak, analysis.true_peak_env(audio))
    req = np.minimum(1.0, ceil / np.maximum(peak, 1e-9))
    if req.min() >= 1.0:
        return audio, 0.0
    L = max(1, int(lookahead_ms * sr / 1000))
    g = minimum_filter1d(req, size=2 * L + 1, mode="nearest")
    hold = int(0.03 * sr)
    g = minimum_filter1d(g, size=hold, mode="nearest", origin=(hold - 1) // 2)  # hold ~30 ms after each peak
    g = uniform_filter1d(g, size=L, mode="nearest")
    g = np.minimum(g, req)
    out = (audio * g[None, :]).astype(np.float32)
    # a moving gain reshapes the wave a little, which can leave a peak a hair over: take that off the whole
    trim = min(1.0, ceil / max(analysis.true_peak(out), 1e-9))
    return (out * np.float32(trim)), float(-20 * math.log10(max(g.min() * trim, 1e-9)))


def write_audio(path: Path, audio: np.ndarray, sr: int, fmt: str = "wav", bits: int = 24,
                loop: tuple[int, int] | None = None) -> str:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = np.clip(audio.T, -1, 1)
    fmt = fmt.lower()
    if fmt == "wav":
        sf.write(str(path), data, sr, subtype={16: "PCM_16", 24: "PCM_24", 32: "FLOAT"}[bits])
        if loop:
            _add_smpl_chunk(path, sr, loop[0], loop[1])
    elif fmt == "flac":
        sf.write(str(path), data, sr, subtype="PCM_24" if bits >= 24 else "PCM_16")
    elif fmt in ("ogg", "mp3"):
        # libsndfile crashes on large single writes to lossy encoders; feed it in blocks
        kind = ("OGG", "VORBIS") if fmt == "ogg" else ("MP3", "MPEG_LAYER_III")
        with sf.SoundFile(str(path), "w", sr, data.shape[1], format=kind[0], subtype=kind[1]) as f:
            for i in range(0, len(data), 8192):
                f.write(np.ascontiguousarray(data[i:i + 8192], dtype=np.float32))
    else:
        raise ValueError("format must be wav, ogg, flac or mp3")
    return str(path)


def _add_smpl_chunk(path: Path, sr: int, start: int, end: int) -> None:
    """Embed a forward loop (start..end-1, in samples) so engines/samplers that read 'smpl' loop it natively."""
    body = struct.pack("<9I", 0, 0, int(1e9 / sr), 60, 0, 0, 0, 1, 0) + struct.pack("<6I", 0, 0, start, end - 1, 0, 0)
    with open(path, "r+b") as f:
        f.seek(0, 2)
        f.write(b"smpl" + struct.pack("<I", len(body)) + body)
        size = f.tell()
        f.seek(4)
        f.write(struct.pack("<I", size - 8))


def loop_wrap(audio: np.ndarray, ls: int, le: int, keep_intro: bool) -> np.ndarray:
    """Cut audio to [0 or ls, le) and fold everything after le (release/reverb tails) back onto the loop start,
    so the file loops with no gap or cut-off tails."""
    tail = audio[:, le:]
    body = audio[:, (0 if keep_intro else ls):le].copy()
    at = ls if keep_intro else 0
    span = le - ls
    off = 0
    while off < tail.shape[1] and span > 0:
        k = min(span, tail.shape[1] - off)
        body[:, at:at + k] += tail[:, off:off + k]
        off += k
    return body


LOOP_RING = 8.0  # an audio clip this short (seconds) rings on over the loop end like a note: a crash, a hit
LOOP_CUT = 0.01  # seconds a longer one takes to fade out once it is cut there


def _lane_until(pts: list, end: float) -> list:
    """Automation points up to `end`, where the lane keeps the value it has there."""
    pts = sorted(pts, key=lambda q: q[0])
    kept = [q for q in pts if q[0] < end - 1e-6]
    if len(kept) == len(pts):
        return pts
    b1, v1 = pts[len(kept)]
    if not kept:
        return [[end, v1]]
    b0, v0 = kept[-1]
    if isinstance(v0, str) or isinstance(v1, str):  # a setting a plugin shows as text holds until the next one
        return kept
    return kept + [[end, v0 + (v1 - v0) * (end - b0) / (b1 - b0)]]


def _cc_until(lane: str, pts: list, end: float, bar: float) -> list:
    """A clip's CC or bend points before `end`. A pedal still down there comes up where it was going to, a bar
    later at most."""
    pts = sorted(pts, key=lambda q: q[0])
    kept = [q for q in pts if q[0] < end - 1e-6]
    if lane in ("64", "66") and kept and kept[-1][1] >= 64:
        up = next((q for q in pts[len(kept):] if q[1] < 64), None)
        if up:
            kept.append([min(up[0], end + bar), up[1]])
    return kept


def loop_part(p: Project) -> Project:
    """The project as its loop plays it: what starts at or after the loop end is left out and automation holds the
    value it has there, so only the loop's own tails are folded back onto its start (loop_wrap). Notes that cross
    the end by up to a bar ring on, with their track's controllers and automation, and longer ones are let go there;
    short audio clips ring on too, and longer ones are cut there. Returns `p` itself when nothing comes after the loop."""
    if not p.loop:
        return p
    q = copy.deepcopy(p)
    le, eps = float(p.loop["end"]), 1e-6
    q.tempo_changes = [c for c in q.tempo_changes if c[0] < le - eps]
    tm = q.tempo_map()

    def hold(lanes: dict, end: float) -> None:
        for name, pts in lanes.items():
            if any(b > end + eps for b, _ in pts):
                lanes[name] = _lane_until(pts, end)

    for t in q.tracks:
        until = le  # where the last note that starts in the loop ends
        t.clips = [c for c in t.clips if c.start < le - eps]
        for c in t.clips:
            if c.kind == "midi":
                c.notes = [n for n in c.notes if c.start + n.start < le - eps]
                for n in c.notes:
                    if c.start + n.end > le + p.beats_per_bar + eps:  # a drone under the whole song
                        n.dur = le - c.start - n.start
                until = max([until] + [c.start + n.end for n in c.notes if n.start < c.length and not c.muted])
            elif c.end > le + eps and tm.sec(c.end) - tm.sec(c.start) > LOOP_RING:
                c.length, c.fade_out = tm.beat(tm.sec(le) + LOOP_CUT) - c.start, LOOP_CUT
        for c in t.clips:
            c.cc = {k: _cc_until(k, pts, until - c.start, p.beats_per_bar) for k, pts in c.cc.items()}
        for lanes in [t.automation] + [d.automation for d in (t.instrument, *t.fx) if d is not None]:
            hold(lanes, until)
    for d in q.master.get("fx", []):
        if isinstance(d, Device):
            hold(d.automation, le)
    if p.end <= le + eps and q.to_json() == p.to_json():
        return p
    q.length = le
    return q


# ---- main render --------------------------------------------------------------------------------------------

@contextmanager
def _cache_entry(out: Path):
    """Render one cache file safely when several processes share the cache (agents working in takes, the editor).

    Yields the path to write to, or None when someone else finished the same render while we waited for the lock.
    The file gets its real name only once it is complete, so a killed worker never leaves a half-written entry
    that later looks like a finished render."""
    lock = out.with_suffix(".lock")
    with file_lock(lock, timeout=1900.0):
        if out.exists():
            yield None
        else:
            part = out.with_name(f"{out.stem}.part{out.suffix}")
            try:
                yield part
                if part.exists():
                    part.replace(out)
            finally:
                part.unlink(missing_ok=True)
    try:
        lock.unlink()
    except OSError:  # another process is waiting on it
        pass


class Renderer:
    def __init__(self, p: Project, progress=None, backend: str | None = None):
        self.p = p
        self.song = p  # the whole project, when `p` is only its loop (loop_part)
        self.sr = p.sample_rate
        self.tm = p.tempo_map()
        self.progress = progress or (lambda msg: None)
        cache_bars = 4 * p.beats_per_bar
        end = max(p.end, p.beats_per_bar)
        self.render_end_beat = math.ceil(end / cache_bars - 1e-9) * cache_bars
        self.duration = self.tm.sec(self.render_end_beat) + p.tail
        self.n = int(round(self.duration * self.sr))
        self.cache = p.root / "cache"
        self.cache.mkdir(parents=True, exist_ok=True)
        self.key_fp: dict[str, str] = {}  # track id -> render cache key, for tracks that key a sidechain
        self.failed: set[str] = set()
        self.backend = backend or offline_backend()
        self.by = None  # what rendered it, in every engine cache key (None: the worker, keys as they always were)
        # SFZ instruments play in the engine (sfizz) when it is built with it; else TuneTrack's own SFZ player
        # renders them in the worker and the engine plays that as a stem
        self.sfz_in_engine = False
        if self.backend == "engine":
            from .live import engine_plays_sfz, engine_stamp
            self.by = engine_stamp()
            self.sfz_in_engine = engine_plays_sfz()
        self._fx_eng = None  # the engine bus and master chains render in, kept for one run() or export()
        # an instrument's extra outputs (a split MODO DRUM kit) play only in the engine; live.build_spec sets it
        self.multi_out = self.backend == "engine"

    def _worker_only(self, spec: dict) -> bool:
        """A job the worker renders whoever renders the rest: an SFZ instrument with no inserts, when the engine
        does not play SFZ itself (TuneTrack's own SFZ player; the engine plays the result as a stem)."""
        return _is_sfz(spec) and not spec.get("fx") and not self.sfz_in_engine

    def key(self, spec: dict) -> str:
        """The cache key of a render spec. The engine's renders are kept apart from the worker's (a voice or a
        sample may differ), from those of another engine build, and SFZ played by sfizz from SFZ played by
        TuneTrack's own player."""
        if self.by and not self._worker_only(spec):
            by = {"rendered_by": self.by}
            if self.sfz_in_engine and _is_sfz(spec):
                by["sfz_player"] = "sfizz"
            return _fingerprint({**spec, **by})
        return _fingerprint(spec)

    def close(self) -> None:
        if self._fx_eng is not None:
            self._fx_eng.close()
            self._fx_eng = None

    def _base(self) -> dict:
        return {"sr": self.sr, "bpm": self.p.tempo, "tempo": [self.tm.beats, self.tm.bpms], "duration": round(self.duration, 4)}

    def _key_for(self, kid: str, owner: str, warnings: list | None) -> str:
        """The render fingerprint of a sidechain key track, or "silent" when it has no audio."""
        fp = self.key_fp.get(kid)
        if fp and kid not in self.failed:
            return fp
        if warnings is not None:
            name = next((t.name for t in self.p.tracks if t.id == kid), kid)
            warnings.append(f"{owner}: sidechain key '{name}' has no audio (no notes, or it failed to render); "
                            f"the effect hears silence")
        return "silent"

    def _job_fx(self, fx: list[dict]) -> list[dict]:
        """FX specs as the worker reads them: sidechain keys become the key track's cached render file."""
        out = []
        for d in fx:
            d = {k: v for k, v in d.items() if k != "sidechain"}  # an unlinked key (direct render_track calls)
            k = d.pop("sidechain_key", None)
            if k:
                d["sidechain_in"] = "silent" if k == "silent" else str(self.cache / f"{k}.wav")
            out.append(d)
        return out

    def track_spec(self, t: Track) -> dict | None:
        """Resolved, hashable description of everything that affects a track's pre-fader audio."""
        fx = [s for s in (resolve_device(d, self.p, False) for d in t.fx) if s]
        spec = {**self._base(), "fx": fx}
        groups, t = kit_groups(self.p, t), strip_track(self.p, t)
        if t.kind == "midi":
            if not t.instrument or not any(c.notes for c in t.clips if not c.muted):
                return None
            spec["instrument"] = self._split(t, resolve_device(t.instrument, self.p, True, groups))
            spec["clips"] = [c.to_json() for c in t.clips if not c.muted]
            for c in spec["clips"]:
                c.pop("name", None), c.pop("color", None), c.pop("id", None)
        elif t.kind == "output":
            # one output of another track's instrument: what that instrument plays, heard on output `bus`
            feed = t.feed or {}
            src = next((x for x in self.p.tracks if x.id == feed.get("track")), None)
            ps = self.track_spec(src) if src is not None and src.kind == "midi" else None
            if not feeds_outputs(ps):
                return None
            spec.update(instrument=ps["instrument"], clips=ps["clips"], feed={"track": src.id, "bus": int(feed.get("bus", 1))})
        elif t.kind == "audio":
            clips = [c for c in t.clips if not c.muted and c.kind == "audio"]
            if not clips:
                return None
            spec["clips"] = [{**c.to_json(), "mtime": (self.p.root / c.file).stat().st_mtime_ns
                              if c.file and (self.p.root / c.file).exists() else None} for c in clips]
        return spec

    def _split(self, t: Track, inst: dict | None) -> dict | None:
        """A MODO DRUM kit with output tracks: its state routed so each group plays on its output (modo.route_state),
        and its outputs switched on ("outs"). A state already routed so (one saved from the plugin's window) is used
        as it is, so the plugin is not reloaded."""
        outs = {x.feed["group"]: int(x.feed.get("bus", 1)) for x in outputs_of(self.p, t) if (x.feed or {}).get("group")}
        if not outs or not self.multi_out or not inst or inst.get("type") != "vst3" \
                or "modo drum" not in str(inst.get("name", "")).lower() or not inst.get("state"):
            return inst
        from . import modo
        raw = Path(inst["state"]).read_bytes()
        want, _notes = modo.route_state(raw, outs)
        if modo.routing(want) == modo.routing(raw):
            return {**inst, "outs": True}
        f = self.cache / f"modo-split-{hashlib.sha1(want).hexdigest()[:16]}.state"
        if not f.exists():
            tmp = f.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_bytes(want)
            os.replace(tmp, f)
        return {**inst, "state": str(f), "outs": True}

    def render_track(self, t: Track, spec: dict) -> tuple[np.ndarray, dict]:
        """A track's audio before the fader (instrument and inserts), from the cache or rendered now."""
        key = self.key(spec)
        out = self.cache / f"{key}.wav"
        info = {"cached": out.exists(), "key": key}
        audio = None
        if not out.exists():
            with _cache_entry(out) as part:
                if part is None:  # another process (a second agent's take, the editor) rendered it while we waited
                    info["cached"] = True
                elif self.backend == "engine" and not self._worker_only(spec):
                    res = self._engine_tracks([(t, spec, part)])
                    got = res["tracks"][t.id]
                    if got.get("error"):
                        raise RuntimeError(got["error"])
                    audio = got.pop("audio", None)
                    info.update(got, warnings=got.get("warnings", []) + res["warnings"])
                else:
                    info.update(self._worker_track(t, spec, key, part))
        return self._fit(_read(out, self.sr) if audio is None else audio), info

    def _fit(self, audio: np.ndarray) -> np.ndarray:
        if audio.shape[1] < self.n:
            audio = np.pad(audio, ((0, 0), (0, self.n - audio.shape[1])))
        return audio[:, : self.n]

    def _worker_track(self, t: Track, spec: dict, key: str, part: Path) -> dict:
        """Render one track in a worker process (DawDreamer, or the SFZ player) into `part`."""
        t = strip_track(self.p, t)
        job = {k: v for k, v in spec.items() if k not in ("clips",)}
        job["fx"] = self._job_fx(spec.get("fx", []))
        job["out"] = str(part)
        if t.kind == "midi":
            midi = self.cache / f"{key}.mid"
            write_midi(self.p, t, midi, (spec.get("instrument") or {}).get("channel", 1) - 1)
            job["midi"] = str(midi)
        else:
            inp = self.cache / f"{key}.in.wav"
            sf.write(str(inp), audio_track_input(self.p, t, self.n).T, self.sr, subtype="FLOAT")
            job["audio_in"] = str(inp)
            job.pop("instrument", None)
        jf = self.cache / f"{key}.job.json"
        jf.write_text(json.dumps(job), encoding="utf-8")
        t0 = time.time()
        try:
            res = plugins.run_worker("render", str(jf), timeout=1800)
        finally:
            jf.unlink(missing_ok=True)
            (self.cache / f"{key}.in.wav").unlink(missing_ok=True)
        return {"seconds": round(time.time() - t0, 1), "warnings": res.get("warnings", [])}

    # ---- rendering in the engine ------------------------------------------------------------------------------

    def _engine_spec(self, strips: list[dict]) -> dict:
        """An engine spec for offline jobs: every strip switched off and sent nowhere that matters, so the only
        product is what the taps write (each strip's audio before its fader)."""
        from . import live
        head = live.spec_head(self)
        quiet = {"db": 0.0, "pan": 0.0, "vol_auto": [], "pan_auto": [], "out": "master", "sends": [], "on": False}
        return {**head, "loop": None, "tracks": [{**s, **quiet} for s in strips], "master": {"db": 0.0, "fx": []}}

    def _key_stem(self, kid: str) -> str | None:
        """The rendered pre-fader file of a sidechain key track, when there is one."""
        k = self.key_fp.get(kid)
        if not k or k == "silent" or kid in self.failed:
            return None
        f = self.cache / f"{k}.wav"
        return str(f) if f.exists() else None

    def _engine_tracks(self, batch: list[tuple[Track, dict, Path]]) -> dict:
        """Render tracks before the fader in the engine: batch = (track, render spec, file to write). Tracks that
        key each other's sidechains share an engine; the rest are spread over `render_workers` engines that run at
        once. Returns {"tracks": {id: info}, "warnings": [...]}: an info carries `error` when the track failed, and
        `audio` (the render, not kept in the cache) when it came out silent or its instrument never settled, so the
        next render tries again instead of reading a bad file forever."""
        from . import live
        out: dict = {"tracks": {}, "warnings": []}
        jobs = {t.id: (t, spec, part) for t, spec, part in batch}
        strips: dict[str, dict] = {}

        # when the engine does not play SFZ itself, the worker first renders, in parallel, the dry SFZ stems the
        # engine plays under these tracks' inserts (one without inserts never gets here: _worker_only)
        def worker_side(tid: str) -> None:
            t, spec, _part = jobs[tid]
            try:
                self.render_track(t, {**spec, "fx": []})
            except Exception as e:  # noqa: BLE001
                out["tracks"][tid] = {"error": str(e)}

        sfz = [] if self.sfz_in_engine else [tid for tid, (_t, spec, _p) in jobs.items() if _is_sfz(spec)]
        if sfz:
            with ThreadPoolExecutor(max_workers=max(1, int(config.load_config().get("render_workers", 4)))) as ex:
                list(ex.map(worker_side, sfz))
        for tid, (t, spec, part) in jobs.items():
            if tid in out["tracks"]:
                continue  # failed in the worker
            w: list[str] = []
            try:
                strips[tid] = {"id": tid, "name": t.name, "kind": t.kind, **live.strip_source(self, t, spec, w)}
                out["tracks"][tid] = {"warnings": [x.removeprefix(f"track '{t.name}': ").removeprefix(f"track '{t.name}' ")
                                                   for x in w]}
            except Exception as e:  # noqa: BLE001
                out["tracks"][tid] = {"error": str(e)}
        if not strips:
            return out
        # an output track needs the instrument it comes from in its engine: that track joins the batch, untapped,
        # when it is not rendered itself (cached, or not heard)
        extra: set[str] = set()
        for tid, s in list(strips.items()):
            of = s.get("of")
            if s.get("kind") != "output" or not of or of in strips:
                continue
            try:
                src = next(x for x in self.p.tracks if x.id == of)
                strips[of] = {"id": of, "name": src.name, "kind": src.kind,
                              **live.strip_source(self, src, self.track_spec(src), [])}
                extra.add(of)
            except Exception as e:  # noqa: BLE001
                out["tracks"][tid] = {"error": f"its instrument track did not load: {e}"}
                del strips[tid]

        # groups: a track and every track whose audio keys one of its inserts render in one engine
        parent = {tid: tid for tid in strips}

        def find(x: str) -> str:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        keys: dict[str, str] = {}  # key track id -> stem file, for keys rendered earlier
        same = {self.key_fp[tid]: tid for tid in strips if tid in self.key_fp}
        for tid, s in strips.items():
            for d in s["fx"]:
                kid = d.get("key")
                if not kid or kid == "silent":
                    continue
                if kid not in strips and self.key_fp.get(kid) in same:
                    kid = d["key"] = same[self.key_fp[kid]]  # an identical track renders for both (_run_engine)
                if kid in strips:
                    parent[find(kid)] = find(tid)
                elif (f := self._key_stem(kid)) is not None:
                    keys[kid] = f
                else:
                    d["key"] = "silent"
        for tid, s in strips.items():
            if s.get("kind") == "output" and s.get("of") in strips:
                parent[find(tid)] = find(s["of"])
        groups: dict[str, list[str]] = {}
        for tid in strips:
            groups.setdefault(find(tid), []).append(tid)
        workers = max(1, min(int(config.load_config().get("render_workers", 4)), len(groups)))
        # each engine computes its strips side by side too: the cores are shared out between the engines
        self._engine_threads = engine_threads(workers)
        loads: list[list[str]] = [[] for _ in range(workers)]
        cost = {"vst3": 3, "sfz": 2}
        weight = lambda ids: sum(cost.get((strips[i].get("source") or {}).get("type"), 1) for i in ids)  # noqa: E731
        for ids in sorted(groups.values(), key=weight, reverse=True):
            min(loads, key=weight).extend(ids)

        def run(ids: list[str]) -> None:
            names = {i: strips[i]["name"] for i in ids}
            group = [strips[i] for i in ids]
            for kid, f in keys.items():
                if any(d.get("key") == kid for i in ids for d in strips[i]["fx"]):
                    group.append({"id": kid, "name": kid, "kind": "audio", "source": {"type": "stem", "file": f},
                                  "fx": []})
            res = self._engine_render(self._engine_spec(group), {i: jobs[i][2] for i in ids if i not in extra},
                                      names, None)
            for i in ids:
                if i in extra:
                    continue
                info = out["tracks"][i]
                if res.get("error"):
                    info["error"] = res["error"]
                    continue
                info["seconds"] = res["seconds"]
                info["warnings"] += res["by_strip"].get(i, [])
                peak = float(res["taps"].get(i, 0.0))
                if peak > 8:
                    info["warnings"].append(f"output peaked at {peak:.1f} (+{20 * math.log10(peak):.0f} dBFS) - "
                                            f"check gain staging/feedback")
                if i in res["unready"] or i in res["silent"]:
                    # heard this once, not kept: a plugin that had not finished loading must not stay silent
                    part = jobs[i][2]
                    info["audio"] = _read(part, self.sr) if part.exists() else np.zeros((2, self.n), np.float32)
                    part.unlink(missing_ok=True)
            out["warnings"].extend(res.get("other", []))

        if len(loads) == 1:
            run(loads[0])
        else:
            with ThreadPoolExecutor(max_workers=len(loads)) as ex:
                list(ex.map(run, [ids for ids in loads if ids]))
        return out

    def _engine_render(self, spec: dict, taps: dict[str, Path], names: dict[str, str], eng) -> dict:
        """Load `spec` into an engine (`eng`, or a new one closed afterwards) and render the taps. Returns
        {"taps": {id: peak}, "seconds", "unready": {id}, "silent": {id}, "by_strip": {id: [warnings]},
        "other": [warnings]} or {"error": text}; a failed render leaves no tap files behind."""
        from . import live
        import uuid
        own = eng is None
        path = self.cache / f"engine-{uuid.uuid4().hex[:10]}.json"
        t0 = time.time()
        seen = 0
        try:
            if own:
                eng = live.Engine(no_device=True, per_sample=live.synth_per_sample(),
                                  threads=getattr(self, "_engine_threads", None))
            seen = len(eng.late_warnings)
            loaded = eng.load_spec(spec, path)
            res = eng.render(None, self.n, taps={k: str(v) for k, v in taps.items()})
            events = eng.late_warnings[seen:]
        except Exception as e:  # noqa: BLE001 - a plugin that crashes the engine fails only these tracks
            for f in taps.values():
                Path(f).unlink(missing_ok=True)
            return {"error": str(e)}
        finally:
            path.unlink(missing_ok=True)
            if own and eng is not None:
                eng.close()
        by: dict[str, list[str]] = {}
        other: list[str] = []
        unready = set()
        for w in list(loaded.get("warnings", [])) + events + list(res.get("unready", [])):
            ref, _, text = str(w).partition(": ")
            sid, _, where = ref.partition("/")
            if sid in names and text:
                place = {"inst": "instrument"}.get(where, where.replace("/", " "))
                by.setdefault(sid, []).append(f"{place}: {text}")
                if w in res.get("unready", []):
                    unready.add(sid)
            else:
                other.append(str(w))
        return {"taps": res.get("taps") or {}, "seconds": round(time.time() - t0, 1), "unready": unready,
                "silent": set(res.get("silent_ids", [])), "by_strip": by, "other": other}

    def _engine_fx(self, audio: np.ndarray, devices: list[Device], owner: str, warnings: list | None,
                   part: Path) -> None:
        """Run `audio` through an insert chain (a bus's, the master's) in the engine, into `part`."""
        from . import live
        inp = part.with_name(f"{part.stem}.in.wav")
        sf.write(str(inp), audio.T, self.sr, subtype="FLOAT")
        w: list[str] = []
        fx = live.fx_chain(self.p, devices, owner, w)
        strips = [{"id": "in", "name": owner, "kind": "audio", "source": {"type": "stem", "file": str(inp)}, "fx": fx}]
        for d in fx:
            kid = d.get("key")
            if not kid or kid == "silent":
                continue
            f = self._key_stem(kid)
            if f is None:
                d["key"] = "silent"  # render_fx has said so (_key_for)
            elif not any(s["id"] == kid for s in strips):
                strips.append({"id": kid, "name": kid, "kind": "audio", "source": {"type": "stem", "file": f}, "fx": []})
        if self._fx_eng is None or not self._fx_eng.alive():
            # one chain at a time, in order: nothing to share out
            self._fx_eng = live.Engine(no_device=True, per_sample=live.synth_per_sample(), threads=1)
        try:
            res = self._engine_render(self._engine_spec(strips), {"in": part}, {"in": owner}, self._fx_eng)
        finally:
            inp.unlink(missing_ok=True)
        if res.get("error"):
            self.close()  # it may be gone; the next chain starts a new one
            raise RuntimeError(f"{owner}: {res['error']}")
        if warnings is not None:
            warnings += w + [f"{owner}: {x}" for x in res["by_strip"].get("in", []) + res["other"]]

    def render_fx(self, audio: np.ndarray, devices: list[Device], tag: str, owner: str = "",
                  warnings: list | None = None) -> np.ndarray:
        specs = [s for s in (resolve_device(d, self.p, False) for d in devices) if s]
        if not specs:
            return audio
        for s in specs:
            if "sidechain" in s:
                s["sidechain_key"] = self._key_for(s.pop("sidechain"), owner or tag, warnings)
        key = self.key({**self._base(), "fx": specs, "in": hashlib.sha1(audio.tobytes()).hexdigest()})
        out = self.cache / f"{tag}-{key}.wav"
        if not out.exists():
            with _cache_entry(out) as part:
                if part is not None and self.backend == "engine":
                    self._engine_fx(audio, devices, owner or tag, warnings, part)
                elif part is not None:
                    inp = self.cache / f"{tag}-{key}.in.wav"
                    sf.write(str(inp), audio.T, self.sr, subtype="FLOAT")
                    jf = self.cache / f"{tag}-{key}.job.json"
                    jf.write_text(json.dumps({**self._base(), "fx": self._job_fx(specs), "audio_in": str(inp),
                                              "out": str(part)}), encoding="utf-8")
                    try:
                        res = plugins.run_worker("render", str(jf), timeout=1800)
                    finally:
                        jf.unlink(missing_ok=True)
                        inp.unlink(missing_ok=True)
                    if warnings is not None:
                        warnings += [f"{owner or tag}: {w}" for w in res.get("warnings", [])]
        return self._fit(_read(out, self.sr))

    def run(self) -> dict:
        p = self.p
        t0 = time.time()
        sources = [t for t in p.tracks if t.kind != "bus"]
        playing = soloed_sources(p)
        audible = [t for t in sources if not t.mute and t.id in playing]
        report: dict = {"tracks": {}, "warnings": []}
        # Sidechain keys play into the effect whatever their own mute/solo/fader say (so a muted "ghost kick" can
        # pump a pad), so they're rendered even when they aren't heard.
        keyed = sidechain_links(p)
        key_ids = {kid for _o, _d, kid in keyed}
        key_only = [t for t in sources if t.id in key_ids and t not in audible]
        if keyed:
            names = {t.id: t.name for t in p.tracks}
            report["sidechains"] = [f"{o}: {d.label()} <- {names.get(kid, kid)}" for o, d, kid in keyed]
        report["warnings"] += sidechain_switch_warnings(p)
        report["warnings"] += eqmap.warnings(p)
        if not self.multi_out:
            for t in sources:
                if t.kind == "midi" and outputs_of(p, t) and kit_groups(p, t) is None:
                    report["warnings"].append(
                        f"track '{t.name}' plays its whole kit on its own strip and its output tracks are silent: "
                        f"the '{self.backend}' renderer has no multi-out (the engine has)")
        specs = {}
        missing: list[str] = []  # tracks with notes that are not in the mix: first in the warnings, and `missing`
        for t in audible + key_only:
            try:
                s = self.track_spec(t)
            except Exception as e:  # noqa: BLE001 - one broken track shouldn't stop the mix
                missing.append(f"track '{t.name}': {e}")
                report.setdefault("missing", []).append(t.name)
                continue
            if s is not None:
                specs[t.id] = s
        deps = self._link_sidechains(specs, report["warnings"])
        pre: dict[str, np.ndarray] = {}
        todo = [t for t in audible + key_only if t.id in specs]
        heard = {t.id for t in audible}
        self.progress(f"rendering {len(todo)} tracks")
        results = self._run_engine(todo, specs, report) if self.backend == "engine" else self._run_worker(todo, specs, deps)
        try:
            for t, audio, info, err in results:
                if err:
                    self.failed.add(t.id)
                    missing.append(f"track '{t.name}' failed to render: {err}")
                    report.setdefault("missing", []).append(t.name)
                    continue
                for w in info.get("warnings", []):
                    report["warnings"].append(f"track '{t.name}': {w}")
                if t.id not in heard:
                    continue  # rendered only as a sidechain key
                pre[t.id] = audio
                report["tracks"][t.name] = {"render": "cached" if info["cached"] else f"{info.get('seconds')}s",
                                            **analysis.stem_stats(audio)}
                if float(np.abs(audio).max(initial=0)) < 1e-4 and not feeds_outputs(specs.get(t.id)):
                    report["warnings"].append(
                        f"track '{t.name}' rendered SILENT though it has notes - instrument loaded no sound "
                        f"(empty plugin slot? capture a patch with a program loaded) or notes out of its range")
            self.pre = pre
            self.master, self.post = self.mix(pre, report)
            report["warnings"] += over_warnings(self.p, pre, self.post)
        finally:
            self.close()
            report["warnings"][:0] = [f"TRACK MISSING FROM THE MIX: {m}" for m in missing]
        report["render_seconds"] = round(time.time() - t0, 1)
        self.report = report
        return report

    def _run_worker(self, todo: list[Track], specs: dict[str, dict], deps: dict[str, set[str]]):
        """(track, audio, info, error) per track, rendered by worker processes. A track renders once every track
        keying its sidechains has (the key's render is its input), so they go in rounds; the caller marks failures
        in self.failed between rounds."""
        workers = int(config.load_config().get("render_workers", 4))

        def job(t):
            bad = [x.name for x in self.p.tracks if x.id in deps.get(t.id, set()) & self.failed]
            if bad:
                return t, None, None, f"its sidechain key '{bad[0]}' failed to render"
            try:
                return t, *self.render_track(t, specs[t.id]), None
            except Exception as e:  # noqa: BLE001
                return t, None, None, str(e)

        finished: set[str] = set()
        while todo:
            ready = [t for t in todo if deps.get(t.id, set()) <= finished] or todo
            todo = [t for t in todo if t not in ready]
            with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
                for res in ex.map(job, ready):
                    finished.add(res[0].id)
                    yield res

    def _run_engine(self, todo: list[Track], specs: dict[str, dict], report: dict) -> list:
        """(track, audio, info, error) per track: cached renders read, every other track rendered in one engine
        batch (keys and the tracks they key in the same graph, so no rounds). Each cache file is locked while it
        is rendered, in name order so that two processes cannot wait on each other. A lock is not re-entrant, so
        nothing here may ask for a file twice: tracks exactly alike share one render, and what the worker renders
        whole (_worker_only) is done before, as it may be the dry stem of a track in the batch too."""
        from contextlib import ExitStack
        keys = {t.id: self.key(specs[t.id]) for t in todo}
        cached = {t.id for t in todo if (self.cache / f"{keys[t.id]}.wav").exists()}
        infos: dict[str, dict] = {}
        first: dict[str, Track] = {}  # cache key -> the track that renders it
        for t in todo:
            if t.id not in cached:
                first.setdefault(keys[t.id], t)

        def alone(t: Track) -> None:
            try:
                infos[t.id] = self.render_track(t, specs[t.id])[1]
            except Exception as e:  # noqa: BLE001
                infos[t.id] = {"error": str(e)}

        if solo := [t for t in first.values() if self._worker_only(specs[t.id])]:
            with ThreadPoolExecutor(max_workers=max(1, int(config.load_config().get("render_workers", 4)))) as ex:
                list(ex.map(alone, solo))
        with ExitStack() as stack:
            batch = []
            for t in sorted((t for t in first.values() if t.id not in infos), key=lambda t: keys[t.id]):
                part = stack.enter_context(_cache_entry(self.cache / f"{keys[t.id]}.wav"))
                if part is None:  # another process rendered it while we waited
                    cached.add(t.id)
                else:
                    batch.append((t, specs[t.id], part))
            if batch:
                res = self._engine_tracks(batch)
                infos.update(res["tracks"])
                report["warnings"] += res["warnings"]
                for t, _spec, part in batch:
                    if infos.get(t.id, {}).get("error"):
                        part.unlink(missing_ok=True)  # whatever a failed render left must not become the cache
        out = []
        for t in todo:
            by = first.get(keys[t.id], t).id
            info = {"cached": by in cached, "key": keys[t.id], **infos.get(by, {})}
            if info.get("error"):
                out.append((t, None, None, info["error"]))
                continue
            audio = info.pop("audio", None)
            try:
                audio = self._fit(audio if audio is not None else _read(self.cache / f"{keys[t.id]}.wav", self.sr))
            except Exception as e:  # noqa: BLE001 - a render that wrote nothing
                out.append((t, None, None, f"no audio came back ({e})"))
                continue
            out.append((t, audio, info, None))
        return out

    def _link_sidechains(self, specs: dict[str, dict], warnings: list) -> dict[str, set[str]]:
        """Replace each insert's sidechain track id with that track's render fingerprint (keys first, so a key
        that is itself keyed gets its final fingerprint). Returns track id -> ids of the key tracks it needs."""
        names = {t.id: t.name for t in self.p.tracks}
        deps: dict[str, set[str]] = {}

        def link(tid: str, stack: frozenset) -> None:
            if tid in self.key_fp:
                return
            deps[tid] = set()
            for fx in specs[tid].get("fx", []):
                kid = fx.pop("sidechain", None)
                if kid is None:
                    continue
                if kid in stack or kid == tid:
                    warnings.append(f"track '{names[tid]}': sidechain loop through '{names.get(kid, kid)}'; "
                                    f"that effect hears silence")
                    fx["sidechain_key"] = "silent"
                    continue
                if kid in specs:
                    link(kid, stack | {tid})
                    deps[tid].add(kid)
                fx["sidechain_key"] = self._key_for(kid, f"track '{names[tid]}'", warnings)
            self.key_fp[tid] = self.key(specs[tid])

        for tid in specs:
            link(tid, frozenset())
        return deps

    def mix(self, pre: dict[str, np.ndarray], report: dict | None = None) -> tuple[np.ndarray, dict]:
        """Faders, sends, buses (with their FX) and the master chain for the given pre-fader track signals.
        Returns (master, post-fader signals by track/bus id). Used for the full mix and for each layer/stem."""
        p = self.p
        buses = {t.id: t for t in p.tracks if t.kind == "bus"}
        sources = [t for t in p.tracks if t.kind != "bus"]
        bus_in = {bid: np.zeros((2, self.n), dtype=np.float32) for bid in buses}
        post: dict[str, np.ndarray] = {}

        def fader(t: Track, audio: np.ndarray) -> np.ndarray:
            vol = _env(t.automation.get("volume_db", []), p, self.n, t.volume_db)
            pan = _env(t.automation.get("pan", []), p, self.n, t.pan)
            out = _pan(audio * (10 ** (np.asarray(vol) / 20)), pan)
            return out.astype(np.float32)

        def route(t: Track, sig: np.ndarray, master: np.ndarray, dry: np.ndarray):
            target = t.output if t.output in buses else "master"
            if target == "master":
                master += sig
            else:
                bus_in[target] += sig
            for s in t.sends:
                if s.get("to") in buses:
                    # a pre-fader send leaves before the fader and the pan
                    bus_in[s["to"]] += (dry if s.get("pre") else sig) * np.float32(10 ** (float(s.get("db", -12)) / 20))

        master = np.zeros((2, self.n), dtype=np.float32)
        for t in sources:
            if t.id in pre:
                post[t.id] = fader(t, pre[t.id])
                route(t, post[t.id], master, pre[t.id])
        # buses in dependency order (a bus may feed another bus)
        done: set[str] = set()
        for _ in range(len(buses) + 1):
            for bid, b in buses.items():
                if bid in done:
                    continue
                feeders = [x for x in buses.values() if x.id != bid and x.id not in done and
                           (x.output == bid or any(s.get("to") == bid for s in x.sends))]
                if feeders:
                    continue
                sig = bus_in[bid]
                if b.mute:
                    done.add(bid)
                    continue
                if float(np.abs(sig).max(initial=0)) > 0:
                    sig = self.render_fx(sig, b.fx, f"bus{bid}", f"bus '{b.name}'",
                                         report["warnings"] if report is not None else None)
                post[bid] = fader(b, sig)
                route(b, post[bid], master, sig)
                done.add(bid)
        if len(done) < len(buses) and report is not None:
            report["warnings"].append("bus routing has a cycle; some buses were skipped")

        if float(np.abs(master).max(initial=0)) > 0:
            master = self.render_fx(master, [d for d in p.master.get("fx", []) if isinstance(d, Device)], "master",
                                    "master", report["warnings"] if report is not None else None)
        master = master * 10 ** (float(p.master.get("volume_db", 0)) / 20)
        return master, post

    # ---- export -------------------------------------------------------------------------------------------------
    def export(self, out_dir: Path, base: str, fmt: str = "wav", bits: int = 24, loop: str = "auto",
               normalize: bool = True, stems: bool = False, layers: bool = False, midi: bool = False) -> dict:
        """loop: "auto" (use the project loop region if set), "off", "loop" (loop body only), "intro+loop"."""
        try:
            return self._export(out_dir, base, fmt, bits, loop, normalize, stems, layers, midi)
        finally:
            self.close()  # stems and layers run the bus and master chains again

    def _export(self, out_dir: Path, base: str, fmt: str, bits: int, loop: str, normalize: bool, stems: bool,
                layers: bool, midi: bool) -> dict:
        p = self.p
        sr = self.sr
        rep = self.report
        files = []
        ls = le = None
        mode = "off"
        if p.loop and loop != "off":
            ls = int(round(self.tm.sec(p.loop["start"]) * sr))
            le = int(round(self.tm.sec(p.loop["end"]) * sr))
            mode = loop if loop in ("loop", "intro+loop") else ("intro+loop" if ls > 0 else "loop")

        end_sample, fade_n = None, int(0.05 * sr)
        if mode == "off":
            # Let every release, reverb and ambience ring out: cut TAIL_HOLD s after the last sample above
            # TAIL_FLOOR_DB under the master's peak (the level normalisation will bring to the ceiling), then fade.
            # p.tail is only the longest it may ring past the end. Stems use the same length.
            env = np.abs(self.master).max(axis=0)
            peak = float(env.max(initial=0.0))
            nz = np.nonzero(env > peak * 10 ** (TAIL_FLOOR_DB / 20))[0] if peak > 0 else np.array([], int)
            music_end = int(round(self.tm.sec(p.end) * sr))
            hard_end = int(round((self.tm.sec(p.end) + p.tail) * sr))
            last = max(music_end, (nz[-1] + 1) if len(nz) else 0)
            end_sample = min(self.n, hard_end, last + int(TAIL_HOLD * sr))
            # the fade covers only what follows the last sound, never the music itself (50 ms at least)
            fade_n = max(int(0.05 * sr), min(int(TAIL_FADE * sr), end_sample - last))
            rep["tail_s"] = round(max(0, end_sample - music_end) / sr, 2)
            if len(nz) and nz[-1] + 1 >= min(self.n, hard_end):
                rep.setdefault("warnings", []).append(
                    f"the tail was still sounding when the render hit its {p.tail:g} s limit: raise tail with "
                    "project_set(tail=...) to let it ring out")

        def shape(sig: np.ndarray) -> np.ndarray:
            if mode == "off":
                sig = sig[:, :end_sample].copy()
                k = min(fade_n, sig.shape[1])
                sig[:, -k:] *= np.linspace(1, 0, k)[None, :]
                return sig
            return loop_wrap(sig, ls, le, keep_intro=(mode == "intro+loop"))

        mix = shape(self.master)
        measure = mix[:, ls:] if mode == "intro+loop" else mix
        gain_db = 0.0
        if normalize:
            cur = analysis.lufs(measure, sr)
            if cur > -100:
                gain_db = float(p.master.get("target_lufs", -16.0)) - cur
                gain_db = max(-30.0, min(30.0, gain_db))
        g = 10 ** (gain_db / 20)
        mix = mix * g
        mix, gr = limiter(mix, sr, float(p.master.get("ceiling_db", -1.0)))
        if mode == "loop":
            loop_pts = (0, mix.shape[1])
        elif mode == "intro+loop":
            loop_pts = (ls, mix.shape[1])
        else:
            loop_pts = None
        ext = fmt.lower()
        out_dir = Path(out_dir)
        main = out_dir / f"{base}.{ext}"
        files.append(write_audio(main, mix, sr, fmt, bits, loop_pts))
        if loop_pts:
            meta = {"loop_start_sample": loop_pts[0], "loop_end_sample": loop_pts[1], "sample_rate": sr,
                    "loop_start_sec": round(loop_pts[0] / sr, 6), "loop_end_sec": round(loop_pts[1] / sr, 6),
                    "bpm": p.tempo, "time_signature": p.time_sig, "mode": mode}
            (out_dir / f"{base}.loop.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
            files.append(str(out_dir / f"{base}.loop.json"))
        # Stems and layers go through the same buses (shared reverb, bus EQ) and master chain as the full mix, get
        # the full mix's normalisation gain (so they sum back to roughly the mix level) and the master limiter.
        part_gr: dict[str, float] = {}

        def part(ids: list[str], label: str) -> np.ndarray:
            sig, _ = self.mix({i: self.pre[i] for i in ids})
            sig, red = limiter(shape(sig) * g, sr, float(p.master.get("ceiling_db", -1.0)))
            if red > 0.05:
                part_gr[label] = round(red, 1)
            return sig

        if stems:
            for t in p.tracks:
                if t.id in self.pre and t.kind != "bus":
                    files.append(write_audio(out_dir / f"{base}_stem_{_safe(t.name)}.{ext}",
                                             part([t.id], f"stem {t.name}"), sr, fmt, bits, loop_pts))
        if layers:
            groups: dict[str, list[str]] = {}
            for t in p.tracks:
                if t.id in self.pre and t.kind != "bus":
                    groups.setdefault(t.layer or "base", []).append(t.id)
            for lay, ids in groups.items():
                files.append(write_audio(out_dir / f"{base}_layer_{_safe(lay)}.{ext}", part(ids, f"layer {lay}"),
                                         sr, fmt, bits, loop_pts))
        if part_gr:
            rep["stem_limiter_reduction_db"] = part_gr
        if midi:
            files.append(export_midi(self.song, out_dir / f"{base}.mid"))
        rep["files"] = files
        # what was written, so a delivery spec ("48 kHz stereo WAV") can be checked from the report: a Producer
        # that could not see this held a finished cue back and asked the user to inspect the file
        rep["file_format"] = {"format": fmt, "sample_rate": int(sr), "channels": int(mix.shape[0]),
                              **({"bits": int(bits)} if fmt in ("wav", "flac", "aiff") else {})}
        rep["loop_mode"] = mode
        rep["normalize_gain_db"] = round(gain_db, 1)
        rep["limiter_max_reduction_db"] = round(gr, 1)
        if gr > 4:
            rep["warnings"].append(f"master limiter reduced up to {gr:.1f} dB: mix is peaky; lower the loudest parts or raise target headroom")
        from . import styles
        try:
            style = styles.blend(p.brief)
        except Exception:  # noqa: BLE001 - a broken style sheet must not stop a render
            style = (None, None)
        rep["mix"] = analysis.audio_report(mix, sr, *style)
        rep["warnings"] += rep["mix"].pop("warnings")
        if loop_pts:
            seam = analysis.loop_seam(mix[:, loop_pts[0]:], sr)
            rep["loop_seam"] = seam
            if seam.get("warning"):
                rep["warnings"].append("loop: " + seam["warning"])
        self.final = mix
        return rep


OVER_DBFS = 0.0  # where the console's clip lamp lights


def over_warnings(p: Project, pre: dict[str, np.ndarray], post: dict[str, np.ndarray]) -> list[str]:
    """Tracks and buses whose peak goes over 0 dBFS: out of their inserts (before the fader) or after the fader.
    The offline mix is floating point, so this is rarely audible distortion here, but it is what lights the clip
    lamp when the session plays live, and a plugin after a hot signal may distort it."""
    out = []
    for t in p.tracks:
        def peak(sig):
            return 20 * math.log10(max(float(np.abs(sig).max(initial=0)), 1e-10)) if sig is not None else -200.0
        a, b = peak(pre.get(t.id)), peak(post.get(t.id))
        what = "bus" if t.kind == "bus" else "track"
        if a > OVER_DBFS and t.kind != "bus":
            out.append(f"{what} '{t.name}' peaks at {a:+.1f} dBFS out of its instrument and inserts, before the "
                       f"fader (the clip lamp lights): lower it there - an insert's output or makeup gain, or a "
                       f"builtin:gain insert ahead of the plugin that clips - by about {a + 1:.0f} dB; the fader does not help a plugin that clips")
        elif b > OVER_DBFS:
            out.append(f"{what} '{t.name}' peaks at {b:+.1f} dBFS after its fader (the clip lamp lights): pull it "
                       f"down by about {b + 1:.0f} dB" + (" or lower what feeds it" if t.kind == "bus" else ""))
    return out


def engine_threads(engines: int) -> int:
    """Threads for each of `engines` engines rendering at once: the machine's cores shared out between them
    (`engine_threads` in the library config overrides)."""
    import os
    set_ = int(config.load_config().get("engine_threads", 0) or 0)
    if set_ > 0:
        return set_
    return max(1, min(8, (os.cpu_count() or 2) // max(1, engines)))


def sidechain_links(p: Project) -> list[tuple[str, Device, str]]:
    """(owner, effect, key track id) for every active effect with a sidechain key."""
    out = []
    for owner, chain in [(f"track '{t.name}'" if t.kind != "bus" else f"bus '{t.name}'", t.fx) for t in p.tracks] \
            + [("master", [d for d in p.master.get("fx", []) if isinstance(d, Device)])]:
        out += [(owner, d, d.sidechain) for d in chain if d.sidechain and not d.bypass]
    return out


def _switch_is_on(v) -> bool:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return float(v) >= 0.5
    return str(v).strip().lower() in ("on", "in", "true", "yes", "ext", "external", "1")


def sidechain_switch_warnings(p: Project) -> list[str]:
    """VST3 effects whose external sidechain switch is on with no key connected: they hear silence and do nothing."""
    out = []
    for t in p.tracks:
        for i, d in enumerate(t.fx):
            if d.type == "vst3" and not d.bypass and not d.sidechain and any(
                    plugins.is_ext_sidechain_switch(k) and _switch_is_on(v) for k, v in d.params.items()):
                out.append(f"track '{t.name}' fx {i} ({d.label()}) has its external sidechain switch on but no "
                           f"sidechain key, so it won't react: set sidechain=<track> or switch it off")
    return out


def soloed_sources(p: Project) -> set[str]:
    """Ids of the source (non-bus) tracks that play given the solo buttons. Soloing a bus plays every track that
    feeds it, directly or through other buses (via output or sends). A solo-safe track plays whatever is soloed.
    No solo anywhere = every track."""
    sources = [t for t in p.tracks if t.kind != "bus"]
    # an output track (one output of a split kit) is muted with its instrument's track, and soloed with it
    by_id = {t.id: t for t in p.tracks}
    feeder = {t.id: by_id.get((t.feed or {}).get("track")) for t in sources if t.kind == "output"}
    sources = [t for t in sources if not (feeder.get(t.id) is not None and feeder[t.id].mute)]
    soloed = [t for t in p.tracks if t.solo]
    if not soloed:
        return {t.id for t in sources}

    def targets(t: Track) -> set[str]:
        return {t.output} | {s.get("to") for s in t.sends if s.get("to")}

    keep = {t.id for t in soloed if t.kind != "bus"} | {t.id for t in sources if t.solo_safe}
    wanted = {t.id for t in soloed if t.kind == "bus"}
    if wanted:
        buses = {t.id: t for t in p.tracks if t.kind == "bus"}
        # every bus that (transitively) feeds a soloed bus counts as soloed too
        grow = True
        while grow:
            grow = False
            for b in buses.values():
                if b.id not in wanted and targets(b) & wanted:
                    wanted.add(b.id)
                    grow = True
        keep |= {t.id for t in sources if targets(t) & wanted}
    keep |= {t.id for t in sources if feeder.get(t.id) is not None and feeder[t.id].id in keep}
    return keep & {t.id for t in sources}


def _safe(name: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in name).strip("_") or "track"


def export_midi(p: Project, path: Path) -> str:
    """Multi-track type-1 MIDI file of the whole project (for finishing in Cubase or any DAW)."""
    import mido
    tpb = 960
    mf = mido.MidiFile(type=1, ticks_per_beat=tpb)
    head = [mido.MetaMessage("track_name", name=p.name, time=0),
            mido.MetaMessage("time_signature", numerator=p.time_sig[0], denominator=p.time_sig[1], time=0)]
    markers = [(int(round(m["at"] * tpb)), 1, mido.MetaMessage("marker", text=m["name"])) for m in p.markers]
    mf.tracks.append(_to_track(_tempo_events(p, tpb) + markers, head))
    channels = iter([c for c in range(16) if c != 9])
    for t in p.tracks:
        if t.kind != "midi":
            continue
        drums = (t.role or "").lower() in ("drums", "percussion") or (t.instrument and t.instrument.is_drum_kit)
        ch = 9 if drums else next(channels, 0)
        events, _ = _track_events(p, t, tpb, ch)
        mf.tracks.append(_to_track(events, [mido.MetaMessage("track_name", name=t.name, time=0)]))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    mf.save(str(path))
    return str(path)


def render_project(p: Project, out: str | None = None, fmt: str = "wav", bits: int = 24, loop: str = "auto",
                   normalize: bool = True, stems: bool = False, layers: bool = False, midi: bool = False,
                   progress=None) -> dict:
    r = Renderer(loop_part(p) if loop != "off" else p, progress)
    r.song = p
    r.run()
    if out:
        o = Path(out)
        if o.suffix:
            out_dir, base, fmt = o.parent, o.stem, o.suffix.lstrip(".")
        else:
            out_dir, base = o, _safe(p.name)
    else:
        out_dir, base = p.path / "renders", _safe(p.name)
    rep = r.export(out_dir, base, fmt, bits, loop, normalize, stems, layers, midi)
    rep["renderer"] = r
    return rep
