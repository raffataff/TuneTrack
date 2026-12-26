"""Scope: the meters of OmniScope (the user's real-time analyser web app), measured offline for agents.

measure(audio, sr) on a stereo float array (2, n) returns
  loudness   integrated / momentary max / short-term max LUFS, loudness range, true peak, PLR and PSR (true peak over
             short-term loudness: how squashed the mix is, and where it is most squashed)
  stereo     correlation, width (side over mid level), mono fold-down loss, correlation dips over time, and per
             octave band: left/right balance, width, mono loss (bass that is wide or cancels in mono)
  spectrum   the tilt of the long-term spectrum (dB/oct of power density; pink noise = -3) and the third-octave
             bands that bulge out of or dip under it
  resonances narrow peaks that stand out of the spectrum around them in many frames: frequency, note, how far they
             stick out and how often; a peak at a pitch the parts hold a lot is marked as the music, not a resonance
plus warnings an agent can act on. scope_png() draws the loudness timeline, spectrum and goniometer in one image.
Ported from the ideas of OmniScope (peak-tracker, loudness meter, stereo/goniometer views), not its code: the web
app meters a live stream; this reads the whole file at once, gated and oversampled.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path

import numpy as np

from . import analysis
from .theory import note_name

EPS = 1e-20
OCT_BANDS = [(20, 44), (44, 88), (88, 177), (177, 355), (355, 710), (710, 1420), (1420, 2840), (2840, 5680),
             (5680, 11360), (11360, 20000)]
OCT_LABEL = ["31", "63", "125", "250", "500", "1k", "2k", "4k", "8k", "16k"]
THIRDS = [25 * 2 ** (i / 3) for i in range(30)]  # 25 Hz .. 12.7 kHz centres
# what a bulge in a frequency range usually sounds like, for warnings
CHARACTER = [(60, "sub rumble"), (150, "boom"), (400, "mud / boxiness"), (1000, "honk"), (3000, "nasal / forward"),
             (6000, "harshness"), (10000, "sibilance / hiss"), (1e9, "air")]


def _db10(x: float) -> float:
    return 10 * math.log10(x) if x > EPS else -200.0


def _character(f: float) -> str:
    return next(name for hi, name in CHARACTER if f < hi)


def _hz(f: float) -> str:
    return f"{f / 1000:.2g} kHz" if f >= 1000 else f"{f:.0f} Hz"


def _note(f: float) -> tuple[str, int]:
    m = 69 + 12 * math.log2(f / 440)
    r = int(round(m))
    return note_name(r), int(round((m - r) * 100))


# ---- loudness ---------------------------------------------------------------------------------------------------

def _window_lufs(cum: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    e = (cum[b] - cum[a]) / np.maximum(b - a, 1)
    return np.where(e > 1e-12, -0.691 + 10 * np.log10(np.maximum(e, 1e-30)), -200.0)


def _block_true_peak(audio: np.ndarray, block: int) -> np.ndarray:
    """4x-oversampled peak (linear) of each block of `block` samples."""
    from scipy.signal import resample_poly
    n = audio.shape[1]
    nb = -(-n // block)
    out = np.zeros(nb)
    chunk = block * max(1, (48000 * 20) // block)  # whole blocks per chunk
    for i in range(0, n, chunk):
        lo = max(0, i - 64)
        seg = audio[:, lo:i + chunk + 64].astype(np.float64)
        up = np.abs(resample_poly(seg, 4, 1, axis=1)).max(axis=0)
        up = up[4 * (i - lo):4 * (i - lo) + 4 * min(chunk, n - i)]
        k = -(-len(up) // (4 * block))
        pad = np.zeros(k * 4 * block)
        pad[:len(up)] = up
        out[i // block:i // block + k] = pad.reshape(k, -1).max(axis=1)
    return out


def loudness(audio: np.ndarray, sr: int, where: Callable[[float], str]) -> tuple[dict, list[str], dict]:
    from .listening import _k_weight
    n = audio.shape[1]
    integ = analysis.lufs(audio, sr)
    kw = _k_weight(audio, sr)
    cum = np.concatenate([[0.0], np.cumsum((kw ** 2).sum(axis=0))])
    hop = int(0.1 * sr)
    m_w, s_w = int(0.4 * sr), int(3.0 * sr)
    ends = np.arange(min(m_w, n), n + 1, hop)
    mom = _window_lufs(cum, np.maximum(ends - m_w, 0), ends)
    st_ends = np.arange(min(s_w, n), n + 1, hop)
    st = _window_lufs(cum, np.maximum(st_ends - s_w, 0), st_ends)
    tp_blocks = _block_true_peak(audio, hop)
    tp = float(tp_blocks.max(initial=0))
    tp_db = 20 * math.log10(tp) if tp > 1e-10 else -200.0
    out: dict = {"integrated_lufs": round(integ, 1) if integ > -100 else None,
                 "momentary_max_lufs": round(float(mom.max(initial=-200)), 1) if len(mom) else None,
                 "short_term_max_lufs": round(float(st.max(initial=-200)), 1) if len(st) else None,
                 "true_peak_dbtp": round(tp_db, 1)}
    warns: list[str] = []
    curves = {"t_m": ends / sr, "m": mom, "t_s": st_ends / sr, "s": st, "tp_db": tp_db}
    if integ <= -100 or not len(st):
        return out, warns, curves
    # loudness range (EBU Tech 3342): short-term values, absolute gate -70, relative gate -20 LU
    g = st[st > -70]
    if len(g):
        rel = -0.691 + 10 * math.log10(float(np.mean(10 ** ((g + 0.691) / 10)))) - 20
        g = g[g > rel]
    out["loudness_range_lu"] = round(float(np.percentile(g, 95) - np.percentile(g, 10)), 1) if len(g) >= 3 else None
    out["plr_lu"] = round(tp_db - integ, 1)
    # PSR: the window's true peak over its short-term loudness, for the windows that carry the music
    k = s_w // hop
    run = np.lib.stride_tricks.sliding_window_view(np.pad(tp_blocks, (k - 1, 0)), k).max(axis=1)
    idx = np.clip(st_ends // hop - 1, 0, len(run) - 1)
    win_tp = 20 * np.log10(np.maximum(run[idx], 1e-10))
    live = (st > -70) & (st > integ - 12)
    if live.sum() >= 3:
        psr = (win_tp - st)[live]
        t_live = (st_ends / sr)[live]
        out["psr_median_lu"] = round(float(np.median(psr)), 1)
        lo = int(np.argmin(psr))
        out["psr_min_lu"] = round(float(psr[lo]), 1)
        out["psr_min_at"] = where(max(0.0, float(t_live[lo]) - 1.5))
        med = out["psr_median_lu"]
        if med < 7:
            warns.append(f"squashed: PSR {med} LU (peak over short-term loudness; 8-13 is healthy, the lowest is "
                         f"{out['psr_min_lu']} at {out['psr_min_at']}): the limiter or bus compression is flattening "
                         f"the transients - lower target_lufs or ease compressors, ratio/threshold on the loudest parts")
        elif out["psr_min_lu"] < 6:
            warns.append(f"PSR drops to {out['psr_min_lu']} LU at {out['psr_min_at']} (median {med}): that passage "
                         f"is squashed by the limiter - turn its loudest parts down there rather than the whole mix")
        elif med > 16:
            warns.append(f"very peaky: PSR {med} LU: transients (drums, plucks) stand far above the body of the mix, "
                         f"so it will play quiet at a given peak level - tame the hits or bring the sustain up")
    if tp_db > -0.5:
        warns.append(f"true peak {round(tp_db, 1)} dBTP: inter-sample overs after encoding to ogg/mp3 - keep "
                     f"ceiling_db at -1 or lower")
    return out, warns, curves


# ---- stereo -----------------------------------------------------------------------------------------------------

def _stft(x: np.ndarray, nfft: int, hop: int) -> np.ndarray:
    """Hann-windowed rfft frames of a 1-D signal, (frames, bins), complex64; chunked to bound memory."""
    x = np.asarray(x, np.float32)
    if len(x) < nfft:
        x = np.pad(x, (0, nfft - len(x)))
    view = np.lib.stride_tricks.sliding_window_view(x, nfft)[::hop]
    win = np.hanning(nfft).astype(np.float32)
    out = np.empty((len(view), nfft // 2 + 1), np.complex64)
    for i in range(0, len(view), 256):
        out[i:i + 256] = np.fft.rfft(view[i:i + 256] * win, axis=1)
    return out


def stereo(audio: np.ndarray, sr: int, where: Callable[[float], str]) -> tuple[dict, list[str]]:
    if audio.shape[0] < 2:
        return {"mono": True}, []
    l, r = audio[0].astype(np.float64), audio[1].astype(np.float64)
    pl, pr = float((l * l).sum()), float((r * r).sum())
    if pl + pr < 1e-9:
        return {}, []
    lr = float((l * r).sum())
    corr = lr / math.sqrt(pl * pr) if pl * pr > 0 else 0.0
    pm, ps = (pl + pr + 2 * lr) / 4, (pl + pr - 2 * lr) / 4
    out: dict = {"correlation": round(corr, 2),
                 "width_pct": round(100 * math.sqrt(ps / pm), 0) if pm > EPS else None,
                 "mono_loss_db": round(_db10(2 * pm / (pl + pr)), 1),  # 0 = mono, -3 = uncorrelated, below = cancels
                 "balance_db": round(_db10(pl / pr), 1) if pr > EPS else None}  # + = left louder
    warns: list[str] = []
    # correlation over time: half-second windows that carry level
    w = int(0.5 * sr)
    nw = len(l) // w
    if nw >= 2:
        L, R = l[:nw * w].reshape(nw, w), r[:nw * w].reshape(nw, w)
        el, er = (L * L).sum(1), (R * R).sum(1)
        c = (L * R).sum(1) / np.sqrt(np.maximum(el * er, 1e-30))
        loud = (el + er) > 1e-3 * (el + er).max()
        if loud.any():
            i = int(np.argmin(np.where(loud, c, 2)))
            out["correlation_min"] = round(float(c[i]), 2)
            out["correlation_min_at"] = where(i * 0.5)
            neg = loud & (c < 0)
            if neg.sum() >= 2 or (neg.any() and c[i] < -0.3):
                warns.append(f"out-of-phase moments: stereo correlation goes negative in {int(neg.sum())} half-second "
                             f"windows (lowest {out['correlation_min']} at {out['correlation_min_at']}): that part "
                             f"hollows out or vanishes in mono - look for a stereo widener, chorus or a phase-flipped "
                             f"double there")
    # per octave band, from one STFT of each channel
    nfft, hop = 4096, 2048
    SL, SR = _stft(l, nfft, hop), _stft(r, nfft, hop)
    f = np.fft.rfftfreq(nfft, 1 / sr)
    Pll = (np.abs(SL) ** 2).sum(0)
    Prr = (np.abs(SR) ** 2).sum(0)
    Plr = (SL * np.conj(SR)).real.sum(0)
    total = float((Pll + Prr)[(f >= 20) & (f <= 20000)].sum()) or EPS
    bands = {}
    for lab, (lo, hi) in zip(OCT_LABEL, OCT_BANDS):
        m = (f >= lo) & (f < hi)
        a, b, x = float(Pll[m].sum()), float(Prr[m].sum()), float(Plr[m].sum())
        share = (a + b) / total
        if share < 0.01 or a <= EPS or b <= EPS:
            continue
        mid, side = (a + b + 2 * x) / 4, (a + b - 2 * x) / 4
        bands[lab] = {"share_pct": round(100 * share, 0), "balance_db": round(_db10(a / b), 1),
                      "width_pct": round(100 * math.sqrt(max(side, 0) / mid), 0) if mid > EPS else None,
                      "mono_loss_db": round(_db10(max(2 * mid, EPS) / (a + b)), 1)}
    out["bands"] = bands
    lop = [(k, v) for k, v in bands.items() if abs(v["balance_db"]) >= 1.5 and v["share_pct"] >= 3]
    if lop:
        k, v = max(lop, key=lambda kv: abs(kv[1]["balance_db"]))
        side = "left" if v["balance_db"] > 0 else "right"
        warns.append(f"lopsided: the {k} Hz band is {abs(v['balance_db'])} dB louder on the {side}"
                     + (f" (also {', '.join(x for x, _ in lop if x != k)})" if len(lop) > 1 else "")
                     + ": the parts living there are panned to one side with nothing answering them - pan a "
                       "counterpart the other way or bring them toward the centre")
    lows = [(k, v) for k, v in bands.items() if k in ("31", "63", "125")]
    wide = [k for k, v in lows if (v["width_pct"] or 0) > 35 and v["share_pct"] >= 3]
    if wide:
        warns.append(f"wide bass: the {', '.join(wide)} Hz band{'s are' if len(wide) > 1 else ' is'} "
                     f"{max(bands[k]['width_pct'] for k in wide):.0f}% side: low end should sit in the middle (one "
                     f"speaker in a phone or TV) - pan bass/kick centre, keep stereo reverb and wideners off them")
    cancel = [k for k, v in bands.items() if v["mono_loss_db"] < -4 and v["share_pct"] >= 3]
    if cancel:
        warns.append(f"cancels in mono: the {', '.join(cancel)} Hz band{'s lose' if len(cancel) > 1 else ' loses'} "
                     f"{min(bands[k]['mono_loss_db'] for k in cancel)} dB folded to mono (uncorrelated is -3): "
                     f"something there is out of phase between left and right")
    return out, warns


# ---- spectrum: tilt and bulges ----------------------------------------------------------------------------------

def _ltas(mono: np.ndarray, sr: int) -> tuple[np.ndarray, np.ndarray]:
    from scipy.signal import welch
    return welch(np.asarray(mono, np.float64), sr, nperseg=8192)


def spectrum(audio: np.ndarray, sr: int) -> tuple[dict, list[str], dict]:
    mono = audio.mean(axis=0)
    if len(mono) < 8192:
        return {}, [], {}
    f, p = _ltas(mono, sr)
    ok = f > 0
    tl = np.array([float(p[(f >= c * 2 ** -(1 / 6)) & (f < c * 2 ** (1 / 6))].sum()) for c in THIRDS])
    have = tl > EPS
    c = np.array(THIRDS)
    lev = np.where(have, 10 * np.log10(np.maximum(tl, EPS)), np.nan)
    fit = have & (c >= 40) & (c <= 12000)
    if fit.sum() < 6:
        return {}, [], {}
    x = np.log2(c[fit] / 1000)
    slope, icpt = np.polyfit(x, lev[fit], 1)
    # third-octave band power of pink noise is flat; its density falls 3 dB/oct (what OmniScope's raw view shows)
    tilt = round(float(slope) - 3.0, 1)
    line = slope * np.log2(c / 1000) + icpt
    dev = lev - line
    top = np.nanmax(lev)
    out: dict = {"tilt_db_oct": tilt}
    warns: list[str] = []
    bumps, dips = [], []
    for i in np.nonzero(fit & (lev > top - 45))[0]:
        if dev[i] >= 4 and (i == 0 or dev[i] >= dev[i - 1]) and (i + 1 >= len(dev) or dev[i] >= dev[i + 1]):
            bumps.append((float(c[i]), round(float(dev[i]), 1)))
        elif dev[i] <= -6 and (i == 0 or dev[i] <= dev[i - 1]) and (i + 1 >= len(dev) or dev[i] <= dev[i + 1]):
            dips.append((float(c[i]), round(float(dev[i]), 1)))
    if bumps:
        out["bumps"] = [f"{_hz(fc)} +{d}" for fc, d in sorted(bumps, key=lambda b: -b[1])[:4]]
    if dips:
        out["dips"] = [f"{_hz(fc)} {d}" for fc, d in sorted(dips, key=lambda b: b[1])[:3]]
    if tilt > -3.0:
        warns.append(f"bright / thin: spectrum tilt {tilt} dB/oct (pink noise -3; most finished mixes -4 to -5.5): "
                     f"more low-mid body or less top")
    elif tilt < -6.5:
        warns.append(f"dark / heavy: spectrum tilt {tilt} dB/oct (most finished mixes -4 to -5.5): too much low end "
                     f"or too little presence above 2 kHz")
    for fc, d in sorted(bumps, key=lambda b: -b[1])[:2]:
        if d >= 5 and fc >= 50:
            warns.append(f"{_hz(fc)} sticks out {d} dB above the mix's overall slope ({_character(fc)}): find the "
                         f"part carrying it (scope(target=<track>)) and dip it there")
    return out, warns, {"f": f[ok], "p": p[ok], "line_c": c, "line": line}


# ---- resonances (OmniScope's peak tracker, persistent over the file) ---------------------------------------------

Notes = list  # [(start s, end s, MIDI pitch)] of the music in the audio, times from its first sample
RING_S = 2.0  # how long a note may still sound after its note-off (bells, pads, reverb) when matching peaks to it


def _follows_note(f: float, t: np.ndarray, present: np.ndarray, notes: Notes) -> str | None:
    """The note a peak at f belongs to: one that sounds in most frames where the peak shows and is a harmonic match
    (fundamental to 8th partial), or one the peak appears and disappears with (a bell's or a synth's inharmonic
    partial). A resonance stays put while the notes change, so no single note covers it."""
    if not notes or not present.any():
        return None
    best = None
    for pitch in {n[2] for n in notes}:
        on = np.zeros(len(t), bool)
        for a, b, q in notes:
            if q == pitch:
                on |= (t >= a) & (t < b + RING_S)
        if not on.any():
            continue
        core = np.zeros(len(t), bool)
        for a, b, q in notes:
            if q == pitch:
                core |= (t >= a) & (t < b)
        cover = float(on[present].mean())  # of the frames that peak, how many have this note sounding (or ringing)
        follow = float(present[core].mean()) if core.any() else 0.0  # of the frames it is held, how many peak
        h = f / (440 * 2 ** ((pitch - 69) / 12))
        n_h = round(h)
        harmonic = 1 <= n_h <= 8 and abs(1200 * math.log2(h / n_h)) <= 35
        # an inharmonic partial must come and go with its note: a drone that sounds throughout proves nothing
        comes_and_goes = on.mean() <= 0.8 and (~on).any() and float(present[~on].mean()) <= 0.25
        if cover >= 0.7 and (harmonic or (follow >= 0.5 and comes_and_goes)):
            score = cover + follow
            if best is None or score > best[0]:
                tag = (f" (harmonic {n_h})" if harmonic and n_h > 1 else "" if harmonic else " (a partial of it)")
                best = (score, f"{note_name(pitch)}{tag}")
    if best:
        return best[1]
    # several notes that all have it as a harmonic (A4's 2nd and A5's 1st) cover it between them
    union = np.zeros(len(t), bool)
    names = []
    for pitch in sorted({n[2] for n in notes}):
        h = f / (440 * 2 ** ((pitch - 69) / 12))
        if 1 <= round(h) <= 5 and abs(1200 * math.log2(h / round(h))) <= 35:
            for a, b, q in notes:
                if q == pitch:
                    union |= (t >= a) & (t < b + RING_S)
            names.append(note_name(pitch))
    if len(names) > 1 and float(union[present].mean()) >= 0.7:
        return f"harmonics of {', '.join(names[:4])}"
    return None


Stems = dict  # {track name: (audio (2, n) aligned with the mix, Notes, is drums)}


def _carriers(stems: Stems, bins: list[int], rows: list[np.ndarray], active: np.ndarray, nfft: int, hop: int
              ) -> list[str | None]:
    """For each peak (its bin and the frames it shows in), the stem with the most energy there."""
    best: list[tuple[float, str | None]] = [(0.0, None)] * len(bins)
    for name, (sig, _notes, _drums) in stems.items():
        S = _stft(np.asarray(sig, np.float32).mean(axis=0), nfft, hop)
        m = min(len(S), len(active))  # a stem cut a frame short loses only frames at the end
        S = S[:m][active[:m]]
        for j, (k, r) in enumerate(zip(bins, rows)):
            rr = r[:len(S)]
            e = float((np.abs(S[rr, max(0, k - 1):k + 2]) ** 2).sum())
            if e > best[j][0]:
                best[j] = (e, name)
    return [b[1] for b in best]


def resonances(audio: np.ndarray, sr: int, notes: Notes | None = None, drums: bool = False,
               stems: Stems | None = None) -> tuple[list[dict], list[str]]:
    from scipy.ndimage import maximum_filter1d, percentile_filter
    mono = audio.mean(axis=0)
    nfft, hop = 8192, 4096
    if len(mono) < nfft * 2:
        return [], []
    S = _stft(mono, nfft, hop)
    pw = (np.abs(S) ** 2).astype(np.float32)
    f = np.fft.rfftfreq(nfft, 1 / sr)
    ppo = 48  # log grid, points per octave
    grid = 80 * 2 ** (np.arange(int(ppo * math.log2(min(16000, sr / 2.2) / 80))) / ppo)
    fe = np.sum(pw, axis=1)
    active = fe > fe.max() * 1e-4  # within 40 dB of the loudest frame
    if active.sum() < 8:
        return [], []
    t = (np.nonzero(active)[0] * hop + nfft / 2) / sr
    db = 10 * np.log10(pw[active] + 1e-20)
    # each log-grid cell takes the loudest bin inside it (bins are 6 Hz apart: below ~300 Hz a cell is narrower than a
    # bin and takes the nearest one; above, a cell spans many and a narrow peak must not fall between samples)
    lo = np.clip(np.searchsorted(f, grid * 2 ** (-1 / (2 * ppo))), 0, len(f) - 1)
    hi = np.clip(np.searchsorted(f, grid * 2 ** (1 / (2 * ppo))), 0, len(f) - 1)
    lo = np.minimum(lo, np.maximum(hi - 1, 0))
    G = np.maximum.reduceat(db[:, :hi[-1] + 1], lo, axis=1)
    # the spectrum around each point over half an octave; the upper quartile, not the median, so a sparse spectrum
    # (one instrument, gaps between partials) is not measured against its noise floor
    env = percentile_filter(G, 75, size=(1, ppo // 2 + 1), mode="nearest")
    prom = G - env
    peak = (prom >= 8) & (G == maximum_filter1d(G, size=5, axis=1)) & (G > G.max(axis=1, keepdims=True) - 50)
    hits = maximum_filter1d(peak.astype(np.uint8), size=3, axis=1).astype(bool)  # +-1 grid step: vibrato, rounding
    persist = hits.mean(axis=0)
    out = []
    taken = np.zeros(len(grid), bool)
    for i in np.argsort(-persist):
        if persist[i] < 0.2 or len(out) >= 6:
            break
        if taken[max(0, i - ppo // 6):i + ppo // 6 + 1].any():  # one per third of an octave
            continue
        taken[i] = True
        rows = hits[:, i]
        pk = prom[rows, max(0, i - 1):i + 2].max(axis=1)
        # the exact frequency: the loudest bin of the cell (and its neighbours) in the frames that peak there,
        # refined by a parabola through it and the bins either side
        a_, b_ = int(lo[max(0, i - 1)]), int(hi[min(len(hi) - 1, i + 1)]) + 1
        avg = db[rows][:, a_:b_].mean(axis=0)
        k = a_ + int(np.argmax(avg))
        fr = float(f[k])
        if 0 < k - a_ < len(avg) - 1:
            y0, y1, y2 = avg[k - a_ - 1], avg[k - a_], avg[k - a_ + 1]
            den = y0 - 2 * y1 + y2
            if den < 0:
                fr += 0.5 * (y0 - y2) / den * (f[1] - f[0])
        name, cents = _note(fr)
        r = {"hz": int(round(fr)), "note": f"{name}{cents:+d}c" if cents else name,
             "stands_out_db": round(min(float(np.median(pk)), 40.0), 1), "present_pct": int(round(100 * persist[i])),
             "_k": k, "_rows": rows}
        out.append(r)
    # in a mix: which track carries each peak, judged against that track's own notes (a bell's partials are its
    # music even while the rest of the band plays other notes)
    carry = _carriers(stems, [r["_k"] for r in out], [r["_rows"] for r in out], active, nfft, hop) \
        if stems and out else [None] * len(out)
    alone: dict[str, np.ndarray] = {}  # each carrier's own power spectrogram, without the rest of the mix
    for r, c in zip(out, carry):
        n_, d_ = (stems[c][1], stems[c][2]) if c else (notes or [], drums)
        if c:
            r["track"] = c
        why = None if d_ else _follows_note(r["hz"], t, r["_rows"], n_)
        if c and not why and not d_ and n_:
            # in the mix a part's ringing and its reverb blur when its notes start and stop; on its own they don't:
            # the frames where that part sounds at this frequency (within 20 dB of its loudest there)
            if c not in alone:
                St = _stft(np.asarray(stems[c][0], np.float32).mean(axis=0), nfft, hop)
                alone[c] = (np.abs(St) ** 2).astype(np.float32)
            pk_ = alone[c][:, max(0, r["_k"] - 1):r["_k"] + 2].max(axis=1)
            lv = 10 * np.log10(pk_ + 1e-20)
            there = lv > lv.max() - 20
            ts = (np.arange(len(lv)) * hop + nfft / 2) / sr
            if there.any():
                why = _follows_note(r["hz"], ts, there, n_)
        if why:
            r["music"] = why
        r["_drums"] = d_
        r["_notes"] = bool(n_)
    out.sort(key=lambda r: -r["present_pct"] * r["stands_out_db"])
    warns = []
    real = [r for r in out if "music" not in r and r["hz"] >= 100]
    for r in real[:2]:
        if r["present_pct"] >= 30 and r["stands_out_db"] >= 9:
            hint = (" (a drum's ring: tune or damp it, or a narrow dip)" if r["_drums"] else
                    " (it stays while the notes change)" if r["_notes"] else "")
            on = f"on '{r['track']}', which carries it" if r.get("track") else "on the part that carries it"
            warns.append(f"resonance at {r['hz']} Hz ({r['note']}): stands {r['stands_out_db']} dB out of the "
                         f"spectrum in {r['present_pct']}% of the audio{hint} - a narrow EQ cut there, Q 4-8, "
                         f"-3 to -6 dB, {on}")
    for r in out:
        for k in ("_k", "_rows", "_drums", "_notes"):
            r.pop(k)
    return out, warns


# ---- the whole report -------------------------------------------------------------------------------------------

def measure(audio: np.ndarray, sr: int, where: Callable[[float], str] | None = None, notes: Notes | None = None,
            drums: bool = False, part: bool = False, stems: Stems | None = None) -> tuple[dict, dict]:
    """Every meter for audio (2, n). where(seconds) names a moment ("bar 17"); notes = the music in it (to tell a
    note's own partials from resonances); drums: the audio is a kit; part: one track, not a mix (its tilt is its
    timbre, not a mix fault); stems: the mix's tracks, to name the one carrying each resonance and judge it by that
    track's notes. Returns (report, curves for the picture)."""
    where = where or (lambda s: f"{int(s // 60)}:{s % 60:04.1f}")
    audio = np.asarray(audio, np.float32)
    if audio.ndim == 1:
        audio = np.stack([audio, audio])
    warns: list[str] = []
    rep: dict = {"duration_s": round(audio.shape[1] / sr, 1)}
    rep["loudness"], w, curves = loudness(audio, sr, where)
    if not part:  # a drum track is peaky and a pad is not, and the ceiling is the master's: advice for a mix only
        warns += w
    rep["stereo"], w = stereo(audio, sr, where)
    warns += w
    rep["spectrum"], w, spec = spectrum(audio, sr)
    if part:  # a single part: its bumps say where to EQ it, its tilt is just its sound
        w = [x.replace("above the mix's overall slope", "above this part's overall slope")
              .replace("find the part carrying it (scope(target=<track>)) and dip it there",
                       "dip it here if the mix's scope shows the same band sticking out")
             for x in w if not x.startswith(("bright /", "dark /"))]
    warns += w
    rep["resonances"], w = resonances(audio, sr, notes, drums, stems)
    warns += w
    rep["warnings"] = warns
    return rep, {**curves, **spec}


def mix_warnings(audio: np.ndarray, sr: int, where: Callable[[float], str], notes: Notes | None,
                 stems: Stems | None = None) -> list[str]:
    """What listen() adds from the scope: the delivered mix's dynamics, stereo and resonance warnings."""
    rep, _ = measure(audio, sr, where, notes, stems=stems)
    # band balance covers tone, render() the true peak
    return [w for w in rep["warnings"] if not w.startswith(("bright /", "dark /", "true peak"))]


# ---- picture ----------------------------------------------------------------------------------------------------

def scope_png(audio: np.ndarray, sr: int, rep: dict, curves: dict, path: str | Path, title: str = "",
              marks: list[tuple[float, str]] | None = None) -> str:
    """Loudness over time (momentary, short-term, true peak), the spectrum (mid and side, +3 dB/oct so a balanced
    mix reads flat, resonances marked) and a goniometer, in one PNG."""
    from PIL import Image, ImageDraw
    W, H = 1600, 900
    bg, grid, txt = (20, 22, 27), (48, 52, 60), (170, 176, 188)
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)
    font = analysis._font(14)
    small = analysis._font(12)
    lo = rep.get("loudness", {})
    st_ = rep.get("stereo", {})
    head = (f"{title}   integrated {lo.get('integrated_lufs')} LUFS   LRA {lo.get('loudness_range_lu')} LU   "
            f"TP {lo.get('true_peak_dbtp')} dBTP   PSR {lo.get('psr_median_lu')} LU   "
            f"corr {st_.get('correlation')}   width {st_.get('width_pct')}%   "
            f"tilt {rep.get('spectrum', {}).get('tilt_db_oct')} dB/oct")
    d.text((16, 10), head, fill=(230, 232, 238), font=font)

    # loudness timeline
    x0, y0, x1, y1 = 60, 40, W - 20, 400
    dur = max(audio.shape[1] / sr, 1e-3)
    lmin, lmax = -50.0, 0.0
    X = lambda t: x0 + (x1 - x0) * t / dur  # noqa: E731
    Y = lambda v: y1 - (y1 - y0) * (min(max(v, lmin), lmax) - lmin) / (lmax - lmin)  # noqa: E731
    for v in range(-50, 1, 10):
        d.line([(x0, Y(v)), (x1, Y(v))], fill=grid)
        d.text((10, Y(v) - 7), f"{v}", fill=txt, font=small)
    for t, lab in marks or []:
        d.line([(X(t), y0), (X(t), y1)], fill=(40, 44, 52))
        d.text((X(t) + 2, y1 - 14), lab, fill=(110, 116, 128), font=small)
    for key, tk, col in (("m", "t_m", (70, 140, 200)), ("s", "t_s", (240, 180, 60))):
        if key in curves and len(curves[key]) > 1:
            pts = [(X(t - (0.2 if key == "m" else 1.5)), Y(v)) for t, v in zip(curves[tk], curves[key])]
            d.line(pts, fill=col, width=1 if key == "m" else 2)
    if lo.get("integrated_lufs") is not None:
        d.line([(x0, Y(lo["integrated_lufs"])), (x1, Y(lo["integrated_lufs"]))], fill=(120, 200, 120))
    if curves.get("tp_db", -200) > lmin:
        d.line([(x0, Y(curves["tp_db"])), (x1, Y(curves["tp_db"]))], fill=(220, 80, 80))
    d.text((x0 + 6, y0 + 4), "momentary", fill=(70, 140, 200), font=small)
    d.text((x0 + 90, y0 + 4), "short-term", fill=(240, 180, 60), font=small)
    d.text((x0 + 180, y0 + 4), "integrated", fill=(120, 200, 120), font=small)
    d.text((x0 + 270, y0 + 4), "true peak", fill=(220, 80, 80), font=small)

    # spectrum, mid and side, +3 dB/oct
    sx0, sy0, sx1, sy1 = 60, 440, 1100, H - 30
    fmin, fmax = 20.0, min(20000.0, sr / 2)
    FX = lambda fr: sx0 + (sx1 - sx0) * math.log(max(fr, fmin) / fmin) / math.log(fmax / fmin)  # noqa: E731
    from scipy.signal import welch
    mid, side = audio.mean(axis=0), (audio[0] - audio[-1]) / 2
    curves_db = []
    for sig, col in ((mid, (90, 200, 220)), (side, (200, 110, 200))):
        if len(sig) < 8192:
            continue
        f, p = welch(np.asarray(sig, np.float64), sr, nperseg=8192)
        m = (f >= fmin) & (f <= fmax)
        f, p = f[m], p[m]
        grid_f = np.geomspace(fmin, fmax, sx1 - sx0)
        # smooth to 1/12 octave so the line reads, then tilt +3 dB/oct around 1 kHz
        cs = np.concatenate([[0], np.cumsum(p)])
        lo_i = np.searchsorted(f, grid_f * 2 ** (-1 / 24))
        hi_i = np.maximum(np.searchsorted(f, grid_f * 2 ** (1 / 24)), lo_i + 1)
        hi_i = np.minimum(hi_i, len(p))
        pv = (cs[hi_i] - cs[lo_i]) / np.maximum(hi_i - lo_i, 1)
        thin = (hi_i - lo_i) <= 1  # below ~300 Hz a cell holds one bin or none: interpolate instead of stepping
        pv[thin] = np.interp(grid_f[thin], f, p)
        dbv = 10 * np.log10(pv + 1e-20) + 3 * np.log2(grid_f / 1000)
        curves_db.append((grid_f, dbv, col))
    if curves_db:
        top = max(float(np.nanmax(c[1])) for c in curves_db)
        smin, smax = top - 60, top + 5
        SY = lambda v: sy1 - (sy1 - sy0) * (min(max(v, smin), smax) - smin) / (smax - smin)  # noqa: E731
        for fr in (50, 100, 200, 500, 1000, 2000, 5000, 10000):
            if fr < fmax:
                d.line([(FX(fr), sy0), (FX(fr), sy1)], fill=grid)
                d.text((FX(fr) + 2, sy1 + 4), _hz(fr).replace(" ", ""), fill=txt, font=small)
        for v in range(int(smax) // 10 * 10, int(smin), -10):
            d.line([(sx0, SY(v)), (sx1, SY(v))], fill=(36, 39, 46))
        for gf, dbv, col in curves_db:
            d.line([(FX(a), SY(b)) for a, b in zip(gf, dbv)], fill=col, width=2)
        for r in rep.get("resonances", []):
            colr = (120, 120, 130) if "music" in r else (240, 90, 90)
            d.line([(FX(r["hz"]), sy0), (FX(r["hz"]), sy1)], fill=colr)
            d.text((FX(r["hz"]) + 3, sy0 + 2), f"{r['hz']}", fill=colr, font=small)
        d.text((sx0 + 6, sy0 + 2), "mid", fill=(90, 200, 220), font=small)
        d.text((sx0 + 40, sy0 + 2), "side", fill=(200, 110, 200), font=small)
        d.text((sx0 + 80, sy0 + 2), "(+3 dB/oct: a balanced mix reads roughly flat)", fill=txt, font=small)

    # goniometer: density of (side, mid) sample pairs
    gx0, gy0, gs = 1160, 440, H - 30 - 440
    n = audio.shape[1]
    step = max(1, n // 400000)
    lch, rch = audio[0, ::step], audio[-1, ::step]
    pk = float(max(np.abs(lch).max(initial=0), np.abs(rch).max(initial=0))) or 1.0
    gxv = (rch - lch) / math.sqrt(2) / pk  # left-only sound lies on the upper-left diagonal, as on a hardware scope
    gyv = (lch + rch) / math.sqrt(2) / pk
    hist, _, _ = np.histogram2d(-gyv, gxv, bins=gs, range=[[-1.1, 1.1], [-1.1, 1.1]])
    hist = np.log1p(hist)
    hist = (255 * hist / max(hist.max(), 1e-9)).astype(np.uint8)
    rgb = np.stack([hist // 3, hist, (hist.astype(np.uint16) * 3 // 4).astype(np.uint8)], axis=-1)
    img.paste(Image.fromarray(rgb), (gx0, gy0))
    c0 = (gx0 + gs / 2, gy0 + gs / 2)
    d.line([(c0[0], gy0), (c0[0], gy0 + gs)], fill=grid)
    d.line([(gx0, gy0), (gx0 + gs, gy0 + gs)], fill=(38, 41, 48))
    d.line([(gx0 + gs, gy0), (gx0, gy0 + gs)], fill=(38, 41, 48))
    d.text((gx0 + 4, gy0 + 2), "L", fill=txt, font=small)
    d.text((gx0 + gs - 12, gy0 + 2), "R", fill=txt, font=small)
    d.text((c0[0] + 4, gy0 + 2), "M", fill=txt, font=small)
    d.text((gx0 + 4, gy0 + gs - 16), "goniometer", fill=txt, font=small)
    img.save(str(path))
    return str(path)
