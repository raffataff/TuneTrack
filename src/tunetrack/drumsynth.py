"""Drum voices: one hit of a kick, snare, clap, hat, cymbal, tom or percussion piece computed from a recipe.

A recipe is a plain dict of settings (drumbook.py holds the catalog of them). Every voice is worked out offline, once
per velocity layer, and cached as a sample (drumkits.py), so a sound may use as much DSP as it needs and still cost
nothing to play. Everything here is deterministic: the same recipe, velocity and take give the same samples.

What makes a drum sound like a drum and not a tone, and where it lives here:
  a pitch that falls in two stages, the click's (2-5 ms) and the body's (10-60 ms)      sweep()
  a body that holds, then lets go, instead of one long exponential                      fall()
  a transient of its own material: tick, felt, wood, plastic, noise                     strike()
  shells and heads as sets of modes that die at their own rates                         modes()
  wires, sizzle and air as bands of noise, the high ones dying first                    bands()
  drive before the tail is shaped, computed at 4x so it does not alias                  drive()
"""
from __future__ import annotations

import zlib

import numpy as np
from scipy.signal import butter, fftconvolve, lfilter, resample_poly, sosfilt

SR = 48000
VERSION = 1  # bump when a change here should re-render every cached hit

# frequencies of an ideal round head over its lowest mode (zeros of the Bessel functions)
HEAD = (1.0, 1.593, 2.135, 2.295, 2.653, 2.917, 3.155, 3.5, 3.598, 3.652, 4.06, 4.154)


# ---- building blocks ---------------------------------------------------------------------------------------------

def _n(sec: float) -> int:
    return max(8, int(sec * SR))


def _t(n: int) -> np.ndarray:
    return np.arange(n) / SR


def _db(x: float) -> float:
    return 10.0 ** (x / 20.0)


def fall(n: int, t60: float, hold: float = 0.0, curve: float = 1.0) -> np.ndarray:
    """A decay that reaches -60 dB t60 seconds after `hold`. curve 1 = exponential; above 1 it stays up and then
    drops (tight, punchy); below 1 it drops at once and lingers (a ring)."""
    x = np.clip(_t(n) - hold, 0.0, None) / max(t60, 1e-4)
    return 10.0 ** (-3.0 * x ** curve)


def linger(n: int, t60: float, curve: float = 1.0, rest: float = 0.16) -> np.ndarray:
    """A fall in two slopes: most of it goes at once, the rest hangs on (wires, shells, claps in a room)."""
    return (1 - rest) * fall(n, t60 * 1.2, curve=curve) + rest * fall(n, t60 * 2.6)


def sweep(n: int, f: float, *stages: tuple[float, float]) -> np.ndarray:
    """A frequency that starts `semitones` above f and falls to it, one (semitones, time constant) per stage."""
    t = _t(n)
    st = sum((a * np.exp(-t / max(tau, 1e-5)) for a, tau in stages if a), np.zeros(n))
    return np.minimum(f * 2.0 ** (st / 12.0), SR * 0.45)


def osc(freq: np.ndarray, phase: float = 0.0, tri: float = 0.0, h2: float = 0.0) -> np.ndarray:
    """A sine along a frequency curve, bent towards a triangle (`tri`) and with a second harmonic (`h2`)."""
    ph = 2 * np.pi * (np.cumsum(freq) - freq[0]) / SR + phase * 2 * np.pi
    x = np.sin(ph)
    if tri:
        x = (1 - tri) * x + tri * (2 / np.pi) * np.arcsin(np.clip(np.sin(ph), -1, 1))
    if h2:
        x = x + h2 * np.sin(2 * ph)
    return x


def band(x: np.ndarray, lo: float | None = None, hi: float | None = None, order: int = 2) -> np.ndarray:
    """High-pass at lo and low-pass at hi (either may be None)."""
    if lo and lo > 12:
        x = sosfilt(butter(order, min(lo, SR * 0.45), "high", fs=SR, output="sos"), x, axis=-1)
    if hi and hi < SR * 0.45:
        x = sosfilt(butter(order, max(hi, 30), "low", fs=SR, output="sos"), x, axis=-1)
    return x


def _biquad(kind: str, f: float, gain: float, q: float) -> tuple[np.ndarray, np.ndarray]:
    a = 10 ** (gain / 40)
    w = 2 * np.pi * min(f, SR * 0.45) / SR
    c, al = np.cos(w), np.sin(w) / (2 * q)
    if kind == "peak":
        b, d = [1 + al * a, -2 * c, 1 - al * a], [1 + al / a, -2 * c, 1 - al / a]
    else:
        s, r = (1 if kind == "low" else -1), 2 * np.sqrt(a) * al
        b = [a * ((a + 1) - s * (a - 1) * c + r), s * 2 * a * ((a - 1) - s * (a + 1) * c), a * ((a + 1) - s * (a - 1) * c - r)]
        d = [(a + 1) + s * (a - 1) * c + r, -s * 2 * ((a - 1) + s * (a + 1) * c), (a + 1) + s * (a - 1) * c - r]
    return np.array(b) / d[0], np.array(d) / d[0]


def eq(x: np.ndarray, *moves: tuple) -> np.ndarray:
    """Moves: ("low" | "high", Hz, dB) shelves, (Hz, dB[, q]) bells, ("hp" | "lp", Hz) cuts."""
    for m in moves:
        if m[0] == "hp":
            x = band(x, lo=m[1])
        elif m[0] == "lp":
            x = band(x, hi=m[1])
        elif isinstance(m[0], str):
            b, a = _biquad(m[0], m[1], m[2], 0.707)
            x = lfilter(b, a, x, axis=-1)
        else:
            b, a = _biquad("peak", m[0], m[1], m[2] if len(m) > 2 else 1.0)
            x = lfilter(b, a, x, axis=-1)
    return x


def drive(x: np.ndarray, db: float, kind: str = "tanh") -> np.ndarray:
    """Saturation at 4x oversampling, back at the level it came in with. kind: tanh (tape), tube (one side first,
    so even harmonics), clip (hard, bright), fold (turns back on itself: hardcore), square (a fuzz)."""
    peak = float(np.abs(x).max(initial=0))
    if db <= 0 or peak < 1e-9:
        return x
    y = resample_poly(x / peak, 4, 1, axis=-1) * _db(db)
    if kind == "tube":
        y = np.tanh(y + 0.35) - np.tanh(0.35)
    elif kind == "clip":
        y = np.clip(y, -1, 1)
    elif kind == "fold":
        y = np.sin(np.pi / 2 * y) * np.exp(-0.02 * np.abs(y))
    elif kind == "square":
        y = np.tanh(y * 3) * 0.7 + 0.3 * np.tanh(y)
    else:
        y = np.tanh(y)
    y = resample_poly(y, 1, 4, axis=-1)[..., :x.shape[-1]]
    if kind == "tube":
        y = band(y, lo=18, order=1)
    return y * (peak / max(float(np.abs(y).max()), 1e-9))


def crush(x: np.ndarray, bits: float = 12, rate: float = 26040) -> np.ndarray:
    """An old sampler's converter: fewer bits, held samples (the images above `rate`/2 are the sound of it)."""
    peak = max(float(np.abs(x).max(initial=0)), 1e-9)
    n = x.shape[-1]
    at = (np.floor(np.arange(n) * rate / SR) * SR / rate).astype(int)
    q = 2.0 ** (bits - 1)
    return np.round(x[..., np.minimum(at, n - 1)] / peak * q) / q * peak


def follow(x: np.ndarray, ms: float) -> np.ndarray:
    """The level of a signal, smoothed."""
    k = np.exp(-1.0 / (ms * 0.001 * SR))
    return lfilter([1 - k], [1, -k], np.abs(x), axis=-1)


def punch(x: np.ndarray, db: float) -> np.ndarray:
    """A transient shaper: the first moments up (or down) against the rest."""
    if not db:
        return x
    m = np.abs(x).max(axis=0) if x.ndim > 1 else np.abs(x)
    fast, slow = follow(m, 1.0), follow(m, 28.0)
    amt = np.clip((fast - slow) / (fast + slow + 1e-6), 0, 1)
    return x * 10 ** (db * amt / 20)


def squash(x: np.ndarray, db: float, attack: float = 8.0, release: float = 90.0) -> np.ndarray:
    """A 4:1 compressor with `db` of gain reduction on the loudest part, made up again: brings up body and room."""
    if db <= 0:
        return x
    m = np.abs(x).max(axis=0) if x.ndim > 1 else np.abs(x)
    env = np.maximum(follow(m, attack), 1e-6)
    ka = np.exp(-1.0 / (release * 0.001 * SR))
    held = lfilter([1], [1, -ka], np.maximum(np.diff(env, prepend=0), 0)) if release else env
    env = np.maximum(env, 0.7 * held * (env.max() / max(held.max(), 1e-9)))
    over = np.clip(20 * np.log10(env / env.max()) + db * 4 / 3, 0, None)
    return x * 10 ** (-(over * 0.75) / 20) * _db(db * 0.5)


def bands(rng, n: int, *parts: tuple, env=fall) -> np.ndarray:
    """Noise in bands, each (low Hz, high Hz, level, t60[, curve]) with its own fall."""
    out = np.zeros(n)
    for p in parts:
        lo, hi, amp, t60 = p[:4]
        if amp:
            x = band(rng.standard_normal(n), lo, hi)
            out += x / max(float(np.sqrt(np.mean(x * x))), 1e-9) * 0.25 * amp * env(n, t60, curve=p[4] if len(p) > 4 else 1.0)
    return out


def modes(rng, n: int, f0: float, ratios, amps, t60s, drop: float = 0.0, drop_t: float = 0.02,
          loose: float = 0.004) -> np.ndarray:
    """A struck body: one decaying partial per ratio of f0. drop: semitones the pitch starts high (a head hit hard
    is stretched). loose: how far a hit strays from the last one, in pitch and level."""
    glide = sweep(n, 1.0, (drop, drop_t))
    ph = 2 * np.pi * np.cumsum(glide) / SR
    out = np.zeros(n)
    for r, a, t in zip(ratios, amps, t60s):
        f = f0 * r * (1 + rng.normal(0, loose))
        if f < SR * 0.45 and a:
            out += a * (1 + rng.normal(0, loose * 12)) * np.sin(ph * f + rng.uniform(0, 0.4)) * fall(n, t)
    return out


def strike(rng, n: int, kind: str = "tick", f: float = 3500.0, t60: float = 0.012) -> np.ndarray:
    """What hits the drum. tick: a machine's pulse; noise: a burst; felt, wood, plastic: beaters with weight and a
    contact time; blip: a tiny falling chirp; stick: wood on a head."""
    m = min(n, _n(max(t60 * 2.5, 0.02)))
    if kind == "tick":
        x = np.zeros(m)
        x[: _n(0.0004)] = 1.0
        x = band(x, 30, f) * 1.6
    elif kind == "noise":
        x = bands(rng, m, (f * 0.6, f * 2.2, 2.2, t60))
    elif kind == "blip":
        x = osc(sweep(m, f * 0.35, (28, t60 * 0.25))) * fall(m, t60)
    elif kind == "felt":
        x = bands(rng, m, (f * 0.25, f, 2.2, t60 * 1.4, 1.3)) + 0.5 * osc(sweep(m, f * 0.3, (7, 0.004))) * fall(m, t60)
    elif kind == "wood":
        x = modes(rng, m, f * 0.5, (1, 1.62, 2.4), (0.6, 0.45, 0.2), (t60, t60 * 0.7, t60 * 0.5)) \
            + bands(rng, m, (f * 0.6, f * 2, 1.0, t60 * 0.6))
    elif kind == "plastic":
        x = modes(rng, m, f, (0.62, 1, 1.7, 2.3), (0.35, 0.6, 0.35, 0.2), (t60, t60 * 0.8, t60 * 0.5, t60 * 0.4)) \
            + bands(rng, m, (f, f * 3, 1.4, t60 * 0.5))
    elif kind == "stick":
        x = modes(rng, m, f * 0.45, (1, 1.9, 2.7), (0.4, 0.4, 0.25), (t60, t60 * 0.6, t60 * 0.4)) \
            + bands(rng, m, (900, 9000, 1.8, t60 * 0.7))
    else:
        raise KeyError(f"no strike called {kind!r}")
    return np.pad(x, (0, n - m))


# ---- rooms -------------------------------------------------------------------------------------------------------

# t60, how far the first walls are (ms), high-pass, low-pass, density of the tail, gate (s, 0 = none)
SPACES = {
    "booth": (0.12, 3.0, 180, 9000, 0.5, 0), "room": (0.38, 7.0, 130, 8000, 0.8, 0),
    "wood": (0.55, 9.0, 110, 6500, 0.9, 0), "garage": (0.7, 11.0, 150, 9500, 1.0, 0),
    "hall": (1.9, 22.0, 90, 6000, 1.0, 0), "arena": (2.8, 32.0, 80, 5200, 1.0, 0),
    "plate": (1.2, 1.0, 280, 10500, 1.2, 0), "gated": (1.6, 4.0, 160, 9500, 1.3, 0.24),
    "gated_short": (1.2, 3.0, 180, 10000, 1.3, 0.14), "ware": (1.3, 16.0, 60, 3200, 1.0, 0),
    "spring": (0.9, 14.0, 300, 4500, 0.7, 0),
}
_IR: dict[str, np.ndarray] = {}


def _space(name: str) -> np.ndarray:
    """A room as an impulse response in stereo: a few early walls, then a tail whose top dies first."""
    if name not in _IR:
        t60, pre, lo, hi, dens, gate = SPACES[name]
        rng = np.random.default_rng(zlib.crc32(name.encode()))
        n = _n(min(t60 * 1.05, 3.0))
        ir = np.zeros((2, n))
        for ch in range(2):
            tail = band(rng.standard_normal(n), None, hi) * fall(n, t60) * 0.45 \
                + rng.standard_normal(n) * fall(n, t60 * 0.35) * 0.55
            ramp = np.clip((_t(n) - pre * 0.001) / 0.012, 0, 1)
            ir[ch] = tail * ramp * dens * 0.09
            for k in range(9):
                at = _n(pre * 0.001 * (1 + k * 0.62 + rng.uniform(0, 0.5)))
                if at < n:
                    ir[ch, at] += rng.choice((-1, 1)) * 0.5 * 0.78 ** k
            if name == "spring":  # a spring answers in chirps
                c = _n(0.045)
                chirp = np.sin(2 * np.pi * np.cumsum(np.linspace(3600, 500, c)) / SR) * fall(c, 0.09)
                for at in (0.021, 0.064, 0.108, 0.151):
                    i = _n(at * (1 + 0.03 * ch))
                    ir[ch, i:i + c] += 0.16 * chirp[: n - i] * (1 - at * 4)
        if gate:
            g = _n(gate)
            flat = 10 ** (1.5 * _t(n) / t60)  # a gated room barely falls before it shuts
            ir = ir * flat * np.clip((g - np.arange(n)) / _n(0.02), 0, 1)
            ir = ir[:, : g + 8]
        ir = band(ir, lo, hi if name != "spring" else 4500)
        _IR[name] = ir / np.sqrt((ir ** 2).sum(axis=1)).mean()
    return _IR[name]


def room(x: np.ndarray, name: str, mix: float) -> np.ndarray:
    """The sound in a room, in stereo; mix 0..1 (0.3 = clearly a room, 1 = as loud as the drum)."""
    if mix <= 0:
        return x
    ir = _space(name)
    dry = x if x.ndim == 2 else np.stack([x, x])
    wet = np.stack([fftconvolve(dry[c], ir[c]) for c in range(2)])
    wet[:, : dry.shape[1]] += dry / max(mix, 1e-6)
    return wet * mix


# ---- voices ------------------------------------------------------------------------------------------------------
# Each takes (r, v, rng): the recipe over the voice's defaults, velocity 0..1, random numbers for this take.

KICK = dict(f=50, sweep=22, sweep_t=0.016, snap=26, snap_t=0.0028, sag=0, sag_t=0.12, len=0.32, hold=0.02, curve=1.25,
            phase=0.0, tri=0.0, h2=0.0, drive=0, shape="tanh", click=0.35, strike="tick", click_f=4000, click_t=0.01,
            noise=0.0, noise_lo=80, noise_hi=1200, noise_t=0.06, body=1.0, head=0.0, head_f=0, head_t=0.12, head_drop=1.5,
            sub=0.0, sub_f=0, sub_len=0.4, sub_at=0.03, pre=())


def kick(r, v, rng):
    """body: a falling oscillator; head: a drum's modes (acoustic); strike: the click; noise: air and grit; sub: a
    clean low tail kept out of the drive; pre: EQ before the drive."""
    n = _n(max(r["len"] * 1.15 + r["hold"], r["sub_len"] * 1.1 + r["sub_at"] if r["sub"] else 0, r["head_t"] * 1.3 if r["head"] else 0, 0.08))
    hard = 0.72 + 0.28 * v
    f = sweep(n, r["f"], (r["sweep"] * hard, r["sweep_t"]), (r["snap"] * hard, r["snap_t"]), (r["sag"], r["sag_t"]))
    x = osc(f, r["phase"], r["tri"], r["h2"]) * fall(n, r["len"], r["hold"], r["curve"]) * r["body"]
    if r["head"]:
        f0 = r["head_f"] or r["f"]
        # two coupled heads: a near-harmonic series pushed up a little, thick and dull above 250 Hz
        ratios = [1, 1.86, 2.72, 3.58, 4.4, 5.3, 6.4, 7.7, 9.2, 11.1, 13.3]
        amps = [1, 0.62, 0.42, 0.3, 0.22, 0.17, 0.13, 0.1, 0.075, 0.055, 0.04]
        t = [r["head_t"] / (1 + 0.34 * i) for i in range(len(ratios))]
        x = x + r["head"] * hard * modes(rng, n, f0, ratios, [a * v ** (0.12 * i) for i, a in enumerate(amps)], t,
                                         r["head_drop"] * (0.4 + 0.6 * v), 0.03)
    if r["noise"]:
        x = x + r["noise"] * bands(rng, n, (r["noise_lo"], r["noise_hi"], 1.6, r["noise_t"]))
    x = x + r["click"] * (0.35 + 0.65 * v) * strike(rng, n, r["strike"], r["click_f"] * (0.8 + 0.2 * v), r["click_t"])
    if r["pre"]:
        x = eq(x, *r["pre"])
    x = drive(x, r["drive"] * (0.55 + 0.45 * v), r["shape"])
    if r["sub"]:
        m = len(x)
        rise = np.clip((_t(m) - r["sub_at"]) / 0.03, 0, 1)
        x = x + r["sub"] * osc(np.full(m, r["sub_f"] or r["f"]), 0.0) * rise * fall(m, r["sub_len"], r["sub_at"] + 0.03, 1.2)
    return x


SNARE = dict(f=185, f2=1.8, tone=0.7, tone2=0.4, tone_t=0.11, tone2_t=0.075, drop=7, drop_t=0.012, tri=0.0,
             head=0.0, head_t=0.16, head_drop=1.2, ring=0.0, ring_f=620, ring_t=0.25,
             wires=0.8, wire_t=0.17, wire_lo=1400, wire_mid=4200, wire_hi=12000, bright=0.8, wire_low=0.5, buzz=0.35,
             curve=1.0, late=0.0015, crack=0.5, strike="stick", crack_f=2600, crack_t=0.01, drive=0, shape="tanh", clap=0.0)


def snare(r, v, rng):
    """tone/tone2: a machine's two shell oscillators; head: a real head's modes; ring: the shell; wires: noise in
    three bands that ride on the shell's motion (buzz); crack: the stick; clap: claps layered on top."""
    long = max(r["wire_t"] * 2.4 if r["wires"] else 0, r["tone_t"] * 1.4, r["head_t"] * 1.3 if r["head"] else 0,
               r["ring_t"] * 1.1 if r["ring"] else 0, 0.08)
    n = _n(long)
    hard = 0.6 + 0.4 * v
    x = np.zeros(n)
    if r["tone"] or r["tone2"]:
        d = (r["drop"] * hard, r["drop_t"])
        x += r["tone"] * osc(sweep(n, r["f"], d), 0.0, r["tri"]) * fall(n, r["tone_t"] * 1.25, 0.006, 1.1)
        x += r["tone2"] * osc(sweep(n, r["f"] * r["f2"], d), 0.0, r["tri"]) * fall(n, r["tone2_t"] * 1.2, 0.003, 1.1)
    if r["head"]:
        amps = [1, 0.7, 0.62, 0.4, 0.36, 0.3, 0.24, 0.2, 0.17, 0.15, 0.12, 0.1]
        t = [r["head_t"] * (0.55 if i == 0 else 1.0 / (1 + 0.16 * i)) for i in range(len(HEAD))]
        at = rng.uniform(0.75, 1.0, len(HEAD))  # where on the head the stick lands
        x += r["head"] * modes(rng, n, r["f"], HEAD, [a * s * v ** (0.1 * i) for i, (a, s) in enumerate(zip(amps, at))], t,
                               r["head_drop"] * v, 0.018)
    if r["ring"]:
        x += r["ring"] * hard * modes(rng, n, r["ring_f"], (1, 1.52, 2.04, 2.71, 3.6), (1, 0.6, 0.45, 0.3, 0.2),
                                      [r["ring_t"] / (1 + 0.3 * i) for i in range(5)])
    if r["wires"]:
        t, b = r["wire_t"], r["bright"] * (0.55 + 0.45 * v)
        w = bands(rng, n, (r["wire_lo"] * 0.35, r["wire_lo"], r["wire_low"], t * 0.7, r["curve"]),
                  (r["wire_lo"], r["wire_mid"], 1.0, t, r["curve"]), (r["wire_mid"], r["wire_hi"], b, t * 0.85, r["curve"]),
                  (r["wire_hi"], None, b * 0.5, t * 0.55, r["curve"]), env=linger)
        if r["buzz"]:  # the wires leave the head and land again with every swing of the shell
            w *= 1 - r["buzz"] * (0.5 + 0.5 * np.sin(2 * np.pi * r["f"] * _t(n))) * fall(n, t * 1.4)
        w *= np.clip(_t(n) / max(r["late"], 1e-4), 0, 1)
        x += r["wires"] * (0.7 + 0.3 * v) * w
    x += r["crack"] * (0.3 + 0.7 * v) * strike(rng, n, r["strike"], r["crack_f"], r["crack_t"])
    x = drive(x, r["drive"] * hard, r["shape"])
    if r["clap"]:
        y = clap({**CLAP, "len": r["wire_t"]}, v, rng).mean(axis=0) * r["clap"]
        m = max(len(x), len(y))
        x = np.pad(x, (0, m - len(x))) + np.pad(y, (0, m - len(y)))
    return x


CLAP = dict(hands=4, gap=0.0105, loose=0.18, lo=750, hi=2600, top=0.45, burst=0.011, len=0.2, tail=0.55, body=0.0, body_f=420,
            wide=0.35, drive=0, shape="tanh", people=1, scatter=0.0)


def clap(r, v, rng):
    """A few bursts of noise a hand's width apart and the room they leave behind; people > 1: a crowd of them."""
    n = _n(r["len"] * 1.2 + r["hands"] * r["gap"] + r["scatter"] + 0.03)
    out = np.zeros((2, n))
    for _ in range(int(r["people"])):
        late = rng.uniform(0, r["scatter"]) if r["scatter"] else 0.0
        tint = rng.uniform(0.85, 1.18) if r["people"] > 1 else 1.0
        pan = rng.uniform(-1, 1) if r["people"] > 1 else 0.0
        env, at = np.zeros(n), late
        for h in range(int(r["hands"])):
            i, last = min(int(at * SR), n - 9), h == r["hands"] - 1
            env[i:] = np.maximum(env[i:] * 0.35, fall(n - i, r["burst"] * (1.6 if last else 1), curve=0.9) * (1 if last else 0.75 + 0.1 * h))
            at += r["gap"] * (1 + rng.uniform(-r["loose"], r["loose"]))
        i = min(int((late + r["gap"] * (r["hands"] - 1)) * SR), n - 9)
        env[i:] += r["tail"] * fall(n - i, r["len"])
        mid = rng.standard_normal(n)
        for ch in range(2):
            src = mid * (1 - r["wide"]) + rng.standard_normal(n) * r["wide"]
            y = band(src, r["lo"] * tint, r["hi"] * tint) + r["top"] * (0.5 + 0.5 * v) * 0.4 * band(src, r["hi"] * tint, 11000)
            if r["body"]:
                y = y + r["body"] * band(src, r["body_f"] * 0.8 * tint, r["body_f"] * 1.3 * tint)
            out[ch] += y * env * (1 + pan * (0.4 if ch else -0.4))
    return drive(out, r["drive"], r["shape"])


# the six square oscillators behind the TR-808's metal, and the TR-606's
METAL = {"808": (205.3, 304.4, 369.6, 522.7, 540.0, 800.0), "606": (245.0, 306.0, 365.0, 415.0, 437.0, 619.0),
         "cr": (316.0, 420.0, 553.0, 711.0, 868.0, 1021.0)}

HAT = dict(src="808", f=1.0, metal=0.8, noise=0.35, lo=7000, hi=16000, mid=0.25, mid_f=3400, len=0.055, curve=1.0, tick=0.25,
           tail=0.0, tail_t=0.2, plate=0.0, plate_n=90, sizzle=0.0, drive=0, shape="tanh", wide=0.0, foot=0.0)


def _squares(freqs, f: float, n: int, rng) -> np.ndarray:
    """Square oscillators at 4x, so their beating is metal and not aliasing."""
    t = np.arange(n * 4) / (SR * 4)
    x = sum(np.sign(np.sin(2 * np.pi * (h * f * t + rng.uniform()))) for h in freqs)
    return resample_poly(x, 1, 4)[:n] / len(freqs)


def _plate(rng, n: int, lo: float, hi: float, count: int, t60: float, slope: float, peak: float, rise: float, seed: int) -> np.ndarray:
    """A bronze plate: many partials that belong together badly, the high ones dying first and speaking later."""
    own = np.random.default_rng(seed)  # the cymbal is the same cymbal every hit
    fs = np.sort(lo * (hi / lo) ** own.uniform(0, 1, count) ** 0.75)
    amp = np.exp(-0.5 * (np.log2(fs / peak) / 1.25) ** 2) * own.uniform(0.3, 1.0, count)
    out = np.zeros(n)
    hit = np.zeros(n)
    hit[0] = 1.0
    for f, a in zip(fs, amp * rng.uniform(0.7, 1.3, count)):
        t = t60 * (f / 1000.0) ** -slope * own.uniform(0.6, 1.3)
        m = min(n, _n(t * 1.1))
        w, rad = 2 * np.pi * f / SR, 10 ** (-3 / (t * SR))
        y = lfilter([a * np.sin(w)], [1, -2 * rad * np.cos(w), rad * rad], hit[:m])
        if rise:
            k = min(m, _n(rise * (f / 5000.0) ** 0.5 * 7))
            y[:k] *= 1 - 0.85 * np.exp(-_t(k) / (rise * (f / 5000.0) ** 0.5))
        out[:m] += y
    return out / np.sqrt(count) * 3


def hat(r, v, rng):
    """metal: a machine's squares; plate: real bronze; noise; tick: the stick; sizzle: two plates rattling (open);
    foot: closed by the pedal. src picks the squares."""
    n = _n(max(r["len"] * 1.2, r["tail_t"] * 1.1 if r["tail"] else 0, 0.03))
    env = fall(n, r["len"], 0.001, r["curve"])
    if r["tail"]:
        env = env + r["tail"] * fall(n, r["tail_t"])
    chans = []
    metal = _squares(METAL[r["src"]], r["f"], n, rng) if r["metal"] else np.zeros(n)
    plate = _plate(rng, n, 420 * r["f"], 15500, int(r["plate_n"]), r["len"] * 2.1, 0.32, 7500 * r["f"], 0, 11) if r["plate"] else 0.0
    shared = rng.standard_normal(n)
    for _ in range(2 if r["wide"] else 1):
        nz = shared * (1 - r["wide"]) + rng.standard_normal(n) * r["wide"]
        raw = r["metal"] * metal * 1.4 + r["noise"] * nz * 0.45
        x = band(raw, r["lo"], r["hi"], 3) + r["mid"] * band(raw, r["mid_f"] * 0.75, r["mid_f"] * 1.35)
        x = x * env
        if r["plate"]:
            x = x + r["plate"] * band(plate, r["lo"] * 0.35, r["hi"]) * fall(n, r["len"], 0.002, max(r["curve"], 1.0))
        if r["sizzle"]:
            rattle = 0.5 + 0.5 * np.abs(np.sin(2 * np.pi * 37 * _t(n) + 3 * np.sin(2 * np.pi * 11 * _t(n))))
            x = x + r["sizzle"] * band(nz, 6500, 15000) * 0.3 * rattle * fall(n, r["len"] * 0.9)
        if r["foot"]:
            x = x + r["foot"] * bands(rng, n, (500, 2400, 0.7, 0.03), (3000, 9000, 1.2, 0.035))
        chans.append(x + r["tick"] * (0.2 + 0.8 * v) * strike(rng, n, "noise", 6500, 0.005))
    x = np.stack(chans) if len(chans) > 1 else chans[0]
    x = x if v > 0.95 else band(x, None, 7000 + 11000 * v, 1)
    return drive(x, r["drive"], r["shape"])


CYMBAL = dict(size=1.0, count=230, lo=260, hi=16500, len=1.7, slope=0.42, peak=5200, rise=0.006, wash=0.45, wash_t=0.9,
              wash_lo=2600, ping=0.0, ping_f=3100, ping_t=0.35, bell=0.0, bell_f=780, bell_t=1.0, trash=0.0, tick=0.35, seed=1,
              machine=0.0, src="808", drive=0, shape="tanh")


def cymbal(r, v, rng):
    """plate partials and a wash of noise, in stereo; ping: the stick on a ride; bell: its cup; trash: a china's bark;
    machine: the squares of an analogue box instead of bronze."""
    n = _n(max(r["len"] * 1.25, r["wash_t"] * 1.1, r["bell_t"] if r["bell"] else 0))
    out = np.zeros((2, n))
    mid = rng.standard_normal(n)
    sq = _squares(METAL[r["src"]], 1.0 / r["size"], n, rng) if r["machine"] else None
    ping = np.zeros(n)
    if r["ping"]:
        ping += r["ping"] * modes(rng, n, r["ping_f"], (1, 1.37, 1.93, 2.58, 3.3), (0.7, 0.6, 0.5, 0.3, 0.2),
                                  [r["ping_t"] / (1 + 0.4 * i) for i in range(5)])
    if r["bell"]:
        ping += r["bell"] * modes(rng, n, r["bell_f"], (1, 1.51, 2.08, 2.73, 3.62, 4.7), (0.8, 0.7, 0.6, 0.45, 0.3, 0.2),
                                  [r["bell_t"] / (1 + 0.25 * i) for i in range(6)])
    for ch in range(2):
        x = np.zeros(n)
        if r["machine"] < 1 and r["count"]:
            x += (1 - r["machine"]) * _plate(rng, n, r["lo"] / r["size"], r["hi"], int(r["count"]), r["len"] * (0.6 + 0.4 * v), r["slope"],
                                             r["peak"] / r["size"] * (0.75 + 0.25 * v), r["rise"], r["seed"] * 10 + ch)
        if sq is not None:
            x += r["machine"] * (band(sq, 2600, 6000) * fall(n, r["len"]) * 0.9 + band(sq, 7500, 15000) * fall(n, r["len"] * 0.55) * 1.5)
        if r["wash"]:
            w = 0.6 * mid + 0.8 * rng.standard_normal(n)
            swell = 1 - 0.6 * np.exp(-_t(n) / max(r["rise"] * 2, 1e-4))
            x += r["wash"] * v ** 0.4 * swell * (band(w, r["wash_lo"], 7000) * 0.35 * fall(n, r["wash_t"], curve=0.8)
                                                 + band(w, 7000, 17000) * 0.3 * fall(n, r["wash_t"] * 0.6, curve=0.8))
        if r["trash"]:
            x += r["trash"] * drive(band(x, 500, 4500), 14, "square") * fall(n, r["len"] * 0.5)
        out[ch] = x
    out += ping + r["tick"] * (0.3 + 0.7 * v) * strike(rng, n, "stick", 5200, 0.008)
    return drive(out, r["drive"], r["shape"])


TOM = dict(f=110, sweep=5, sweep_t=0.05, snap=14, snap_t=0.003, len=0.42, hold=0.01, curve=1.1, tone=1.0, tri=0.0, head=0.0,
           head_t=0.5, head_drop=1.6, noise=0.12, noise_lo=300, noise_hi=3500, noise_t=0.06, click=0.35, strike="stick",
           click_f=2600, click_t=0.012, drive=0, shape="tanh")


def tom(r, v, rng):
    """tone: a falling oscillator (machines); head: a real drum's modes; the rest as in a kick."""
    n = _n(max(r["len"] * 1.15, r["head_t"] * 1.15 if r["head"] else 0))
    hard = 0.6 + 0.4 * v
    x = np.zeros(n)
    if r["tone"]:
        f = sweep(n, r["f"], (r["sweep"] * hard, r["sweep_t"]), (r["snap"] * hard, r["snap_t"]))
        x += r["tone"] * osc(f, 0.0, r["tri"]) * fall(n, r["len"], r["hold"], r["curve"])
    if r["head"]:
        amps = [1, 0.75, 0.42, 0.34, 0.26, 0.2, 0.16, 0.12, 0.1, 0.09, 0.07, 0.05]
        t = [r["head_t"] / (1 + 0.42 * i) for i in range(len(HEAD))]
        at = rng.uniform(0.8, 1.0, len(HEAD))
        x += r["head"] * modes(rng, n, r["f"], HEAD, [a * s * v ** (0.16 * i) for i, (a, s) in enumerate(zip(amps, at))], t,
                               r["head_drop"] * v, 0.05)
    if r["noise"]:
        x += r["noise"] * bands(rng, n, (r["noise_lo"], r["noise_hi"], 1.4, r["noise_t"]))
    x += r["click"] * (0.3 + 0.7 * v) * strike(rng, n, r["strike"], r["click_f"], r["click_t"])
    return drive(x, r["drive"] * hard, r["shape"])


PERC = dict(f=800, ratios=(1,), amps=(1,), len=0.1, tilt=0.3, drop=0, drop_t=0.01, noise=0.0, lo=3000, hi=12000, noise_t=0.05,
            curve=1.0, attack=0.0, grains=0, grain_t=0.006, spread_t=0.05, square=0.0, click=0.3, strike="tick", click_f=5000,
            click_t=0.006, drive=0, shape="tanh", rasp=0.0, fade=0.0, wide=0.0)


def perc(r, v, rng):
    """Anything small: partials (ratios, amps) dying at their own rates (tilt: how much sooner the high ones),
    noise with an attack, grains (beads, jingles; rasp: evenly spaced, a guiro's teeth; fade: they run down)."""
    n = _n(max(r["len"] * 1.15, r["noise_t"] * 1.2 + r["attack"] if r["noise"] or r["grains"] else 0, r["spread_t"] + r["grain_t"] * 2 if r["grains"] else 0, 0.03))
    x = np.zeros(n)
    if r["square"]:
        sq = sum(np.sign(np.sin(2 * np.pi * r["f"] * q * _t(n))) * a for q, a in zip(r["ratios"], r["amps"]))
        x += r["square"] * band(sq, r["f"] * 0.8, r["f"] * 5) * fall(n, r["len"], curve=0.75) * 0.6
    elif r["len"] > 0 and r["f"]:
        t = [r["len"] / (1 + r["tilt"] * i) for i in range(len(r["ratios"]))]
        x += modes(rng, n, r["f"], r["ratios"], r["amps"], t, r["drop"] * (0.5 + 0.5 * v), r["drop_t"])
    chans = []
    for _ in range(2 if r["wide"] else 1):
        y = x.copy()
        if r["noise"]:
            e = fall(n, r["noise_t"], r["attack"], r["curve"]) * np.clip(_t(n) / max(r["attack"], 5e-4), 0, 1) ** 1.5
            y += r["noise"] * band(rng.standard_normal(n), r["lo"], r["hi"]) * e * 0.5
        if r["grains"]:
            g = np.zeros(n)
            total = int(r["grains"])
            for k in range(total):
                at = k / total * r["spread_t"] if r["rasp"] else rng.beta(1.3, 2.6) * r["spread_t"]
                i, m = int(at * SR), _n(r["grain_t"] * 2)
                if i + m < n:
                    f = rng.uniform(r["lo"], r["hi"])
                    lvl = np.sin(np.pi * min(1, (k + 1) / total)) + 0.3 if r["rasp"] else rng.uniform(0.3, 1)
                    if r["fade"]:
                        lvl = 10 ** (-r["fade"] * k / total) * rng.uniform(0.8, 1)
                    g[i:i + m] += lvl * np.sin(2 * np.pi * f * _t(m) + rng.uniform(0, 6)) * fall(m, r["grain_t"])
            y += g * 0.5
        chans.append(y)
    x = np.stack(chans) if len(chans) > 1 else chans[0]
    x = x + r["click"] * (0.4 + 0.6 * v) * strike(rng, n, r["strike"], r["click_f"], r["click_t"])
    return drive(x, r["drive"], r["shape"])


VOICES = {"kick": (kick, KICK), "snare": (snare, SNARE), "clap": (clap, CLAP), "hat": (hat, HAT), "cymbal": (cymbal, CYMBAL),
          "tom": (tom, TOM), "perc": (perc, PERC)}

# settings every recipe may also carry: the channel strip after the voice
STRIP = dict(eq=(), comp=0, snap_db=0, crush=None, space="room", room=0.0, gate=0.0, level=0.0)

# ---- the dials a person turns ------------------------------------------------------------------------------------

# name: (low, high, default, what it does)
DIALS = {
    "tune": (-12.0, 12.0, 0.0, "pitch, semitones"),
    "decay": (0.2, 3.0, 1.0, "length, 1 = as designed"),
    "tone": (-1.0, 1.0, 0.0, "dark to bright"),
    "punch": (-1.0, 1.0, 0.0, "soft to hard attack"),
    "drive": (0.0, 1.0, 0.0, "extra saturation"),
    "room": (0.0, 1.0, 0.0, "extra room around it"),
}
_PITCHED = ("f", "head_f", "sub_f", "ring_f", "ping_f", "bell_f", "body_f")
_LENGTHS = ("len", "sub_len", "head_t", "noise_t", "tone_t", "tone2_t", "wire_t", "ring_t", "tail_t", "wash_t", "ping_t", "bell_t")


def _dialled(kind: str, r: dict, dials: dict) -> dict:
    """The recipe with tune and decay worked in where the sound is made, so a longer kick is a longer kick."""
    r = dict(r)
    ratio, long = 2 ** (dials.get("tune", 0.0) / 12), dials.get("decay", 1.0)
    if ratio != 1:
        if kind == "hat":
            r["f"], r["lo"], r["mid_f"] = r["f"] * ratio, r["lo"] * ratio ** 0.6, r["mid_f"] * ratio
        elif kind == "cymbal":
            r["size"] /= ratio
            r["ping_f"], r["bell_f"] = r["ping_f"] * ratio, r["bell_f"] * ratio
        elif kind == "clap":
            r["lo"], r["hi"], r["body_f"] = r["lo"] * ratio, r["hi"] * ratio, r["body_f"] * ratio
        else:
            for k in _PITCHED:
                if r.get(k):
                    r[k] = r[k] * ratio
            if kind == "perc":
                r["lo"], r["hi"] = r["lo"] * ratio, r["hi"] * ratio
    if long != 1:
        for k in _LENGTHS:
            if r.get(k):
                r[k] = r[k] * long
    return r


def _k_weight(x: np.ndarray) -> np.ndarray:
    return eq(x, ("high", 1700, 4.0), ("hp", 38))


def loudness(x: np.ndarray, kind: str) -> float:
    """How loud a hit reads, in dB: the loudest 60 ms. Lows count in full for kicks and toms, as they are felt."""
    y = x if kind in ("kick", "tom") else _k_weight(x)
    p = (y ** 2).mean(axis=0) if y.ndim > 1 else y ** 2
    w = _n(0.06)
    if len(p) < w:
        p = np.pad(p, (0, w - len(p)))
    c = np.cumsum(np.concatenate([[0.0], p]))
    return 10 * np.log10(max(float((c[w:] - c[:-w]).max() / w), 1e-12))


TARGET = {"kick": -10.0, "snare": -15.0, "clap": -17.0, "hat": -23.5, "cymbal": -19.0, "tom": -13.0, "perc": -20.0}
CEILING = 0.89


def render(kind: str, recipe: dict, vel: float = 1.0, take: int = 0, dials: dict | None = None) -> np.ndarray:
    """One hit: float32, (n,) or (2, n) when it is stereo, trimmed and levelled for its kind."""
    fn, defaults = VOICES[kind]
    unknown = set(recipe) - set(defaults) - set(STRIP)
    if unknown:
        raise KeyError(f"{kind} recipe has no setting {', '.join(sorted(unknown))}")
    dials = {k: float(v) for k, v in (dials or {}).items()}
    r = _dialled(kind, {**defaults, **{k: v for k, v in recipe.items() if k in defaults}}, dials)
    s = {**STRIP, **{k: v for k, v in recipe.items() if k in STRIP}}
    rng = np.random.default_rng([zlib.crc32(repr(sorted(recipe.items())).encode()), int(vel * 1000), take])
    x = fn(r, vel, rng)
    x = x / max(float(np.abs(x).max()), 1e-9)
    if s["eq"]:
        x = eq(x, *s["eq"])
    if d := dials.get("drive", 0.0):
        x = drive(x, 3 + 21 * d, "tanh" if kind in ("kick", "tom") else "tube")
    if s["comp"]:
        x = squash(x, s["comp"])
    if p := s["snap_db"] + 9 * dials.get("punch", 0.0):
        x = punch(x, p)
    if s["crush"]:
        x = crush(x, *s["crush"])
    if t := dials.get("tone", 0.0):
        x = eq(x, ("high", 2500, 9 * t), ("low", 160, -3 * t))
    wet = min(1.2, s["room"] + 0.8 * dials.get("room", 0.0))
    if wet:
        x = room(x, s["space"], wet)
    if s["gate"]:
        n = x.shape[-1]
        x = x * np.clip((s["gate"] * dials.get("decay", 1.0) - _t(n)) / 0.015, 0, 1)
    x = band(x, 24, None)
    # trim: silence below -66 dB, and a fade so no file ends on a step
    m = np.abs(x).max(axis=0) if x.ndim > 1 else np.abs(x)
    loud = np.nonzero(follow(m, 2.0) > m.max() * 5e-4)[0]
    end = min(x.shape[-1], (int(loud[-1]) if len(loud) else 0) + _n(0.01))
    x = x[..., :end].copy()
    k = min(_n(0.012), end)
    x[..., end - k:] *= np.linspace(1, 0, k) ** 2
    g = _db(TARGET[kind] + s["level"] - loudness(x, kind))
    x *= g
    top = float(np.abs(x).max())
    if top > CEILING:  # round the tip off rather than turn the drum down; past 5 dB, turn it down
        x *= min(1.0, CEILING * 1.78 / top)
        knee = CEILING * 0.6
        over = np.abs(x) > knee
        x[over] = np.sign(x[over]) * (knee + (CEILING - knee) * np.tanh((np.abs(x[over]) - knee) / (CEILING - knee)))
    if x.ndim > 1 and np.allclose(x[0], x[1]):
        x = x[0]
    return x.astype(np.float32)
