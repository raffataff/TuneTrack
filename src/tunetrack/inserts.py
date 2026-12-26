"""The physics and maths inserts: built-in effects that move, bend and grow sound (synths.py holds the plain ones).

Each is Faust code like every built-in effect, so the offline renderer and the live engine play the same thing. After
changing one, run `python engine/tools/gen_faust.py` and rebuild the engine.

House rules, so that a session can carry many of them:
- no oversampling, FFT or lookahead: where a curve would alias, it is integrated in closed form instead (origami);
- settings are worked out once per block, outside the sample loop; what glides per sample is the finished coefficient;
- sines inside the loop are polynomials (s1), tangents rational (tg); feedback paths are lossless structures times a
  gain below 1 (rotations, normalised allpasses), so no setting can make them run away.

The song's clock. An effect whose code reads `song_beat` is locked to the song: the engine gives it the beat at the
start of every 32 samples (live._clock_lanes, it follows tempo changes, seeks and loops) and `song_bps`, beats per
second. Without an engine both are constants and the song starts at beat 0. cyc(n) turns that into a phase that runs
0..1 every n beats, always the same at the same bar.
"""
from __future__ import annotations

LIB = """
SR = ma.SR;
first = 1 - 1';
fr(x) = x - float(int(x));                 // fraction, x >= 0
fr1(x) = x - (x >= 1) + (x < 0);           // the same for x within one turn of 0..1
clip(lo, hi, x) = max(lo, min(hi, x));
lerp(t, a, b) = a + t * (b - a);
pole(sec) = 1 - exp(-1 / (sec * SR));
glide(k, x) = lp ~ _ with { lp(y) = select2(first, y + k * (x - y), x); };
sm(x) = glide(pole(0.006), x);             // a setting without zipper noise, there from the first sample
lpk(f) = 1 - exp(-2 * ma.PI * min(f, 0.45 * SR) / SR);
lp1(k, x) = lp ~ _ with { lp(y) = y + k * (x - y); };
s1(p) = y * (0.775 + 0.225 * abs(y)) with { t = 2 * fr(p) - 1; y = -4 * t * (1 - abs(t)); };  // sin(2 pi p), p >= 0
c1(p) = s1(p + 0.25);
two(x) = exp(0.6931472 * x);
lin(x) = exp(0.1151293 * x);
tg(f) = w * (15 - w * w) / (15 - 6 * w * w) with { w = ma.PI * clip(5, 0.42 * SR, f) / SR; };
// zero-delay state variable filter: low, band (times k = unity peak), high
svf(g, k, x) = (tick ~ (_, _)) : (!, !, _, _, _) with {
    a = 1 / (1 + g * (g + k));
    tick(s1, s2) = 2 * v1 - s1, 2 * v2 - s2, v2, v1, x - k * v1 - v2 with { v1 = a * (s1 + g * (x - s2)); v2 = s2 + g * v1; };
};
env(at, rel, x) = e ~ _ with { ka = pole(at); kr = pole(rel); e(y) = y + select2(abs(x) > y, kr, ka) * (abs(x) - y); };
rd1(n, d, x) = a + (d - i) * (b - a) with { i = int(d); a = x : de.delay(n, i); b = x : de.delay(n, i + 1); };
rd4(n, d, x) = ((c3 * f + c2) * f + c1x) * f + b with {  // four-point Hermite, d >= 1
    i = int(d); f = d - i;
    a = x : de.delay(n, i - 1); b = x : de.delay(n, i); c = x : de.delay(n, i + 1); e = x : de.delay(n, i + 2);
    c1x = 0.5 * (c - a); c2 = a - 2.5 * b + 2 * c - 0.5 * e; c3 = 0.5 * (e - a) + 1.5 * (b - c);
};
osc(f) = (+(f / SR) : fr1) ~ _;
cyco(n, off) = ph ~ _ with {
    inc = song_bps / (n * SR);
    want = ma.frac((song_beat + off) / n);
    step = song_beat - song_beat';
    jump = first | (step < 0) | (step > 128 * song_bps / SR + 0.002);   // a seek or the loop going round
    pull = (step > 0) & (n == n');
    ph(p) = select2(jump, fr1(free + pull * 0.03 * e), want) with {
        free = fr1(p + inc); w = want - free; e = w - (w > 0.5) + (w < -0.5);
    };
};
cyc(n) = cyco(n, 0);
"""

# Reflections between twelve lengths of tube, for vocal tracts whose first three resonances are those of oo, oh, ah,
# eh, ee as spoken by men (Peterson and Barney's averages): solved from the lossless tube's own equation, D(f) = 0.
_TRACT = [
    [0.507, 0.439, 0.110, -0.193, -0.131, -0.022, -0.132, -0.193, 0.110, 0.439, 0.507],
    [0.372, 0.448, 0.037, -0.396, -0.321, -0.225, -0.320, -0.395, 0.037, 0.447, 0.372],
    [0.239, 0.250, -0.038, -0.273, -0.283, -0.258, -0.283, -0.273, -0.038, 0.250, 0.239],
    [-0.088, -0.163, -0.173, -0.067, 0.103, 0.182, 0.103, -0.067, -0.173, -0.163, -0.088],
    [-0.361, -0.400, -0.140, 0.214, 0.316, 0.314, 0.316, 0.213, -0.140, -0.400, -0.361],
]


def _tract_code() -> str:
    n = 12
    f, b = [f"f{i}" for i in range(n)], [f"b{i}" for i in range(n)]
    table = "".join(f"R{i}(v) = " + " + ".join(f"near({k}, v) * ({_TRACT[k][i]})" for k in range(5)) + ";\n"
                    for i in range(n - 1))
    morph = "".join(f"r{i} = lerp(m, sm(R{i}(vowel)), sm(R{i}(to)));\n" for i in range(n - 1))
    out = [f"x + 0.88 * B0"] + [f"F{i} + w{i}" for i in range(n - 1)]
    back = [f"B{i + 1} + w{i}" for i in range(n - 1)] + ["-0.9 * lp1(lips, F11)"]
    inner = "".join(f"F{i} = dl(f{i}); B{i} = dl(b{i});\n" for i in range(n))
    inner += "".join(f"w{i} = r{i} * (F{i} - B{i + 1});\n" for i in range(n - 1))
    return (table + morph + f"tube(x) = (step ~ si.bus({2 * n})) : (si.block({2 * n}), _) with {{\n"
            f"step({', '.join(f + b)}) = {', '.join(out + back)}, F11 with {{\n{inner}}};\n}};\n")


def _modes_code() -> str:
    """Partials of five struck things, as ratios to the lowest: a string (whole numbers), a round membrane (zeros of
    Bessel functions), a free bar (the squares of its beam numbers), a square plate (m^2 + n^2), a church bell."""
    kinds = [
        [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12],
        [1, 1.5933, 2.1355, 2.2954, 2.6531, 2.9173, 3.1555, 3.5001, 3.5985, 3.6475, 4.0589, 4.1317],
        [1, 2.7565, 5.4039, 8.9330, 13.3443, 18.6379, 24.8138, 31.8720, 3.9, 6.7, 11.1, 15.9],
        [1, 2.5, 4, 5, 6.5, 8.5, 9, 10, 12.5, 13, 14.5, 16],
        [1, 2, 2.4, 3, 4, 5, 5.33, 6, 6.67, 8, 10.7, 13.3],
    ]
    return "".join(f"q{i} = " + " + ".join(f"near({k}, material) * {float(kinds[k][i])}" for k in range(5)) + ";\n"
                   for i in range(12))


_NEAR = "near(k, v) = max(0, 1 - abs(v - k));\n"
_HILBERT = """
ap2(c, x) = y ~ _ with { k = c * c; y(z) = k * (x + z') - x''; };
ssb(sh, x) = b * c1(ph) - a * s1(ph) with {   // one sideband only: every partial moves by the same number of Hz
    ph = osc(sh);
    a = x : ap2(0.6923878) : ap2(0.9360654322959) : ap2(0.9882295226860) : ap2(0.9987488452737) : mem;
    b = x : ap2(0.4021921162426) : ap2(0.8561710882420) : ap2(0.9722909545651) : ap2(0.9952884791278);
};
"""

_BEATS = (0.0625, 64, "beats", 0.0625, True)
_01 = (0, 1, "", 0.01, False)

# name: (what kind, what it is, {setting: (default, low, high, unit, step, log)}, code). A unit of words apart by | names
# the values 0, 1, 2 ... on the console
INSERTS: dict[str, tuple[str, str, dict, str]] = {
    # ---- sweeps ------------------------------------------------------------------------------------------------
    "sweep": ("sweep", "Build that lands on the bar: in the last `beats` of every `every` beats the track is swept, "
              "flanged and chopped, then dropped back clean on the downbeat. shape 0 = low-pass, 1 = band, 2 = "
              "high-pass; jet = a flange closing through zero; roll = a gate that doubles its speed; offset moves the "
              "landing", dict(
        every=(16, 1, 128, "beats", 1, True), beats=(8, 0.5, 64, "beats", 0.5, True), offset=(0, -64, 64, "beats", 0.5, False),
        start=(60, 20, 20000, "Hz", 1, True), end=(3500, 20, 20000, "Hz", 1, True), curve=(0.2, -1, 1, "", 0.01, False),
        shape=(2, 0, 2, "LP|BP|HP", 0.01, False), res=(0.45, *_01), jet=(0.5, *_01), roll=(0.0, *_01), amount=(1, *_01)),
        """
len = min(beats, every);
p = cyco(every, offset) * every;
u = clip(0, 1, (p - (every - len)) / len);
w1 = 1 - u;
t = u + abs(curve) * (select2(curve > 0, 1 - w1 * w1 * w1, u * u * u) - u);
wet = glide(pole(0.0015), (p >= every - len) * min(1, u * 10) * amount);
g = tg(start * exp(t * log(end / start)));
k = sm(2 - 1.88 * res);
wl = sm(max(0, 1 - shape)); wb = k * sm(1 - abs(shape - 1)); wh = sm(max(0, shape - 1));
d = 1 + (1 - t) * (1 - t) * 0.006 * SR;
j = sm(jet);
beat = u * len;
q = fr(beat * float(1 << int(min(3, u * 4))));
gate = min(1, q * 25) * (1 - min(1, max(0, q - 0.55) * 25));
chop = 1 - sm(roll) * (1 - gate);
ch(x) = x + wet * (y - x) with {
    f = (x + 0.85 * j * rd1(2048, d, x)) / (1 + 0.45 * j);
    y = (svf(g, k, f) : (*(wl), *(wb), *(wh)) :> _) * chop;
};
process = ch, ch;"""),

    "riser": ("sweep", "Makes the sweep itself, on any track or an empty bus: noise and a climbing tone that arrive "
              "on the downbeat, then a boom and a falling tail. beats = length of the climb at the end of every "
              "`every` beats; note (MIDI) climbs by `climb` semitones; the track's own sound passes untouched", dict(
        every=(16, 1, 128, "beats", 1, True), beats=(8, 0.5, 64, "beats", 0.5, True), offset=(0, -64, 64, "beats", 0.5, False),
        noise=(0.6, *_01), tone=(0.4, *_01), note=(45, 24, 84, "MIDI", 1, False), climb=(24, -48, 48, "st", 1, False),
        boom=(0.5, *_01), fall=(4, 0.25, 32, "beats", 0.25, True), level=(-12, -48, 6, "dB", 0.1, False)),
        """
len = min(beats, every);
p = cyco(every, offset) * every;
up = (p >= every - len) & (song_beat < song_end + 0.02);   // none after the song, or its tail would never end
u = clip(0, 1, (p - (every - len)) / len);
came = land ~ _ with { land(y) = select2(p < p' - 0.5 * every, y, up' & (p' > 0.99 * every)); };   // a boom only where a climb got there
v = clip(0, 1, p / min(fall, every - len + 0.001));
dn = came * (1 - up) * (v < 1);
go = glide(pole(0.002), up * u * u);
tail = (1 - v) * (1 - v) * (1 - v);
f = select2(up, 9000 * exp(-4.2 * v), 180 * exp(4.1 * u));
g = tg(f);
ns(i) = no.noises(2, i) : svf(g, 0.5 - 0.3 * u) : (!, *(0.55), *(0.12)) :> _;
nl = noise * (go + 0.35 * dn * tail);
hz = 440 * two((note - 69 + climb * u * u * (3 - 2 * u)) / 12);
part(r) = s1(ph + 0.22 * u * (1 + s1(ph))) with { ph = osc(min(0.4 * SR, hz * r)); };
tl = tone * go * 0.22;
sub = s1(osc(38 + 130 * max(0, 1 - 7 * v) * max(0, 1 - 7 * v))) * boom * glide(pole(0.001), dn * tail);
out = sm(lin(level)) * 2;
process(l, r) = l + (out * (ns(0) * nl + tl * (part(1) + part(1.503) + part(2.008) + part(2.996)) + sub) : fi.dcblocker),
                r + (out * (ns(1) * nl + tl * (part(1.006) + part(1.497) + part(1.994) + part(3.007)) + sub) : fi.dcblocker);"""),

    "penrose": ("sweep", "Endless sweep (the Shepard-Risset staircase as a filter): eight resonances an octave apart "
                "climb for ever, each fading in at the bottom and out at the top. beats = time per octave; dir 1 = "
                "up, 0 = down; depth above 0 dB sings, below it phases; spread turns the right side against the "
                "left", dict(
        beats=(8, *_BEATS), dir=(1, 0, 1, "down|up", 1, False), depth=(15, -40, 24, "dB", 0.5, False), q=(5, 0.7, 20, "", 0.1, True),
        spread=(0.5, *_01), mix=(1, *_01)), """
ph0 = cyc(beats);
ph = select2(dir > 0.5, 1 - ph0, ph0);
m = sm((lin(depth) - 1) / q);                    // gain above the band's own peak of q
k = sm(1 / q);
over = max(0, lin(depth) - 1);
trim = sm(1 / sqrt(1 + 0.8 * over * over / q));  // about as loud as it came in
bell(i, c, x) = w * w * bp with {                // side by side, not in a row: overlapping bells add, they never multiply
    at = (i + c) / 8; w = 4 * at * (1 - at);
    bp = svf(tg(44 * two(c) * float(1 << i)), k, x) : (!, _, !);
};
ch(c, x) = x + sm(mix) * ((x + m * sum(i, 8, bell(i, c, x))) * trim - x);
process = ch(ph), ch(fr1(ph + sm(spread) * 0.999));"""),

    # ---- movement ----------------------------------------------------------------------------------------------
    "orbit": ("motion", "The track flies round your head on a Kepler orbit: slow far away, then whipping past, with "
              "true Doppler, distance, and two ears. beats = one revolution; gravity = how stretched the orbit is; "
              "size in metres; air = how far off sounds go dull", dict(
        beats=(8, *_BEATS), gravity=(0.5, 0, 0.8, "", 0.01, False), size=(5, 0.5, 40, "m", 0.1, True), doppler=(1, 0, 2, "", 0.01, False),
        air=(0.4, *_01), mix=(1, *_01)), """
e = sm(gravity);
b = sqrt(1 - e * e);
anom = (kepler ~ _) with { M = cyc(beats); kepler(y) = M + e * 0.1591549 * s1(y + 1); };   // E = M + e sin E, one step a sample
a = sm(size);
px = a * (c1(anom + 1) - e);  py = a * b * s1(anom + 1);
near0 = a * (1 - e);
vmax = 6.2832 * size * gravity / sqrt(1 - gravity * gravity) * song_bps / beats;
dop = sm(min(doppler, 110 / max(1, vmax)) * SR / 343);
loud = a * sqrt(b);                            // 1/r^2 averaged over a Kepler orbit is 1/(a^2 b): this keeps the power
ks = lpk(900); ka = lpk(3500);
ear(side, x) = body + hf * shade + (top * far - top) with {
    y = py - side * 0.0875;
    r = sqrt(px * px + y * y + 0.02);
    s = (x : rd4(65536, 2 + dop * max(0, r - near0 + 0.0875 + 0.15))) * min(4, loud / r);
    body = lp1(ks, s); hf = s - body;
    shade = 1 + 0.85 * side * py / r;          // the head's shadow: treble only
    top = (s - lp1(ka, s)) * shade; far = 1 / (1 + sm(air) * r * 0.25);
};
process(l, r) = lerp(w, l, ear(1, m)), lerp(w, r, ear(-1, m)) with { m = 0.5 * (l + r); w = sm(mix); };"""),

    "strange": ("motion", "Chaos you can play: the Lorenz weather equations steer filter, pitch and place. It circles "
                "one wing, then flips to the other when it likes, never twice the same yet always the same render. "
                "speed = how fast it circles; sweep = octaves of filter; wobble = ms of pitch bend", dict(
        speed=(0.6, 0.02, 20, "Hz", 0.01, True), centre=(900, 60, 8000, "Hz", 1, True), sweep=(2, 0, 4, "oct", 0.01, False),
        res=(0.5, *_01), wobble=(1.5, 0, 12, "ms", 0.1, False), pan=(0.5, *_01), mix=(1, *_01)), """
dt = speed * 0.75 / SR;                        // the wings go round about once every 0.75 time units
xyz = (go ~ (_, _, _)) with {
    go(dx, dy, dz) = dx + dt * 10 * (y - x), dy + dt * (x * (28 - z) - y), dz + dt * (x * y - 2.6666667 * z)
        with { x = dx - 8; y = dy - 9; z = dz + 25; };
};
X = (xyz : (_, !, !)) - 8 : /(18);  Y = (xyz : (!, _, !)) - 9 : /(24);  Z = (xyz : (!, !, _)) + 25 : -(24) : /(20);
k = sm(2 - 1.8 * res);
cf(v) = tg(centre * two(sm(sweep) * v));
wob = sm(wobble) * 0.0005 * SR;
pn = sm(pan) * X;
ch(v, w, gain, x) = lerp(sm(mix), x, (x : rd4(8192, 2 + wob * (1.05 + w)) : svf(cf(v), k) : (_, *(0.35 * k), !) :> _) * gain);
process = ch(X, clip(-1, 1, Z), 1 - pn), ch(Y, clip(-1, 1, 0 - Z), 1 + pn);"""),

    "euclid": ("motion", "Rhythm gate from Euclid: `hits` spread as evenly as they go over `steps` (3 of 8 tresillo, 5 "
               "of 8 cinquillo, 5 of 16 bossa), each opening a vactrol low-pass gate that rings shut like a plucked "
               "thing. beats = one pattern; colour = filter rather than volume; spread turns the right side's "
               "pattern", dict(
        hits=(5, 1, 32, "", 1, False), steps=(8, 1, 32, "", 1, False), rotate=(0, 0, 31, "steps", 1, False), beats=(4, *_BEATS),
        decay=(0.18, 0.01, 2, "s", 0.01, True), colour=(0.6, *_01), spread=(0, *_01), depth=(1, *_01)), """
n = max(1, int(steps + 0.5)); h = min(n, int(hits + 0.5));
ph = cyc(beats) * n;
i = int(ph); f = ph - i;
open = f < min(0.5, 0.012 * n * song_bps / beats);
ka = pole(0.0025); kd = pole(decay * 0.35);
vac(turn) = e ~ _ with {                       // light on: quick. Light off: quick, then slower and slower
    on = open & ((((i + turn) % n) * h % n) < h);
    e(y) = y + select2(on, 0 - y * kd * (0.22 + 0.78 * y), ka * (1 - y));
};
col = sm(colour); dep = sm(depth);
ch(turn, x) = x + dep * (y - x) with {
    v = vac(turn); s = sqrt(v);
    y = (svf(tg(18000 * exp(-5.6 * col * (1 - s))), 1.5, x) : (_, !, !)) * lerp(col, v, s) * 1.12;
};
process = ch(int(rotate)), ch(int(rotate) + int(spread * 0.5 * n + 0.5));"""),

    "glitch": ("motion", "Cuts time up on the grid: some steps stutter, run backwards, stop like a tape or jump an "
               "octave. The pattern repeats every `loop` beats, so it becomes part of the groove; a new seed is a new "
               "pattern. kind 0 = all of them, 1 stutter, 2 reverse, 3 tape stop, 4 octaves", dict(
        step=(0.5, 0.125, 4, "beats", 0.125, True), chance=(0.45, *_01), kind=(0, 0, 4, "all|stutter|reverse|tape stop|octaves", 1, False), slices=(4, 2, 16, "", 1, False),
        loop=(8, 1, 64, "beats", 1, True), seed=(1, 0, 99, "", 1, False), mix=(1, *_01)), """
S = max(64, min(190000, step * SR / song_bps));   // a step in samples
i = int(cyc(loop) * loop / step + 0.0005);
new = first | (i != i');
c = (count ~ _) with { count(y) = select2(new, y + 1, 0); };   // samples since the step began
hash(a) = ((((i + 3) * (int(seed) * 7 + a) * 31 + i * i * 17 + a * 53) % 1009) * 211 % 997) / 997.0;
hit = hash(11) < chance;
pick = 1 + int(hash(29) * 3.999);
md = hit * select2(kind < 0.5, int(kind + 0.5), pick);
cut = float(1 << int(hash(41) * 2.0)) * int(slices) * 0.5;
G = int(S / max(1, cut));
x1 = c / S;
inG = c % max(16, G);
back = select2(hash(53) < 0.5, S - c, 0.5 * c);           // an octave up (chasing the present) or down
d = select2(md == 1, 0, c - inG) + select2(md == 2, 0, 2 * c) + select2(md == 3, 0, 0.5 * c * x1) + select2(md == 4, 0, back);
edge = 0.002 * SR;
win = select2(md == 1, min(1, min(c, max(0, S - c)) / edge), min(1, min(inG, G - inG) / edge));
stop = select2(md == 3, 1, min(1, 3 * (1 - x1)));
w = glide(pole(0.0006), select2(md > 0, 1, max(0, win) * stop));
ch(x) = lerp(sm(mix), x, w * rd1(400000, clip(0, 399000, d), x));
process = ch, ch;"""),

    "spiral": ("motion", "Echoes that climb or sink for ever: each pass moves every partial by the same number of Hz, "
               "so chords melt into bells. Under about 0.02 beats it is an endless barber-pole phaser; a few Hz "
               "drifts, hundreds clang. mirror sends the right side the other way", dict(
        shift=(12, -2000, 2000, "Hz", 0.1, False), time=(0.375, 0.001, 2, "beats", 0.001, True), feedback=(0.65, 0, 0.97, "", 0.01, False),
        damping=(7000, 200, 20000, "Hz", 1, True), mirror=(1, *_01), mix=(0.4, *_01)), _HILBERT + """
d = glide(pole(0.05), clip(1, 131000, time * SR / song_bps));
fb = sm(feedback); kd = lpk(damping);
soft(x) = x / (1 + max(0, abs(x) - 1));
ch(sh, x) = lerp(sm(mix), x, loop ~ _) with { loop(y) = x + fb * soft(lp1(kd, y)) : rd1(131072, d) : ssb(sh); };
process = ch(shift), ch(shift * (1 - 2 * mirror));"""),

    # ---- colour ------------------------------------------------------------------------------------------------
    "throat": ("colour", "Plays the track through a human vocal tract (twelve lengths of tube, not formant EQ), "
               "sliding between two vowels: 0 oo, 1 oh, 2 ah, 3 eh, 4 ee. beats = there and back; follow = loud "
               "opens the mouth instead; size 0.6 a child, 1.6 a giant", dict(
        vowel=(0, 0, 4, "oo|oh|ah|eh|ee", 0.01, False), to=(2.5, 0, 4, "oo|oh|ah|eh|ee", 0.01, False), beats=(2, *_BEATS), follow=(0, *_01),
        size=(1, 0.6, 1.6, "", 0.01, False), drive=(6, 0, 36, "dB", 0.1, False), mix=(1, *_01)), _NEAR + """
lev(l, r) = env(0.004, 0.12, 0.5 * (l + r));
D = 2 * size * SR / 48000 - 1;                 // one sample of each length's delay is the feedback's own
di = int(max(0, D - 0.15)); df = D - di; eta = (1 - df) / (1 + df);
dl(x) = y ~ _ with { z = 0.996 * x : de.delay(16, di); y(q) = eta * (z - q) + z'; };
lips = lpk(6500);
process(l, r) = lerp(w, l, say(l)), lerp(w, r, say(r)) with {
w = sm(mix);
m = lerp(sm(follow), 0.5 - 0.5 * c1(cyc(beats)), min(1, 3.5 * lev(l, r)));
pre = sm(lin(drive)); post = 0.38 / sm(lin(drive * 0.6));
loud(v) = lin(0 - (near(0, v) * (13.6) + near(1, v) * (-3.5) + near(2, v) * (-9.5) + near(3, v) * (-12.0) + near(4, v) * (-11.8)));          // every vowel equally loud
even = lerp(m, sm(loud(vowel)), sm(loud(to)));
say(x) = tube(x * pre / (1 + 0.5 * abs(x * pre))) * post * even : fi.dcblocker;
""" + _tract_code() + "};"),

    "origami": ("colour", "Folds the wave back on itself like paper, so harmonics bloom and wilt as it moves; "
                "alias-suppressed by exact calculus rather than oversampling. lfo and follow open the fold over "
                "`beats` or with loudness; dynamics 0 folds quiet notes as hard as loud ones; bias adds even "
                "harmonics", dict(
        fold=(0.35, *_01), bias=(0.1, *_01), lfo=(0.3, *_01), beats=(4, *_BEATS), follow=(0.2, *_01), dynamics=(0.4, *_01),
        tone=(9000, 200, 20000, "Hz", 1, True), mix=(1, *_01)), """
kt = lpk(tone);
process(l, r) = ch(l), ch(r) with {
    e = env(0.001, 0.15, max(abs(l), abs(r)));
    n = lerp(sm(dynamics), 0.7 / max(0.02, e), 1);
    am = clip(0, 1, sm(fold) + sm(lfo) * 0.5 * (1 - c1(cyc(beats))) + sm(follow) * min(1, 2 * e));
    G = n * (1 + 13 * am * am); back = 0.42 / n;
    off = sm(bias) * 1.2;
    ch(x) = lerp(sm(mix), x, y) with {
        // the mean of sin over the step from u' to u is sin(middle) sin(half) / half: no aliasing-prone corners, and
        // none of the cancellation that dividing a difference of antiderivatives brings
        // the harder it is driven the less of the top is folded: up there every fold would land past the last octave
        u = 1.5707963 * (x + (G - 1) * lp1(min(1, 90000 / (SR * max(1, G))), x));
        h = 0.5 * (u - u'); tiny = abs(h) < 0.0005;
        y = (sin(0.5 * (u + u') + off) * select2(tiny, sin(h) / (h + tiny), 1) - sin(off)) * back : fi.dcblocker : lp1(kt);
    };
};"""),

    "shock": ("colour", "What makes loud brass blaze: high pressure travels faster than low, so a wave steepens as it "
              "goes until it is a shock front. Soft notes stay round, loud ones catch fire. push = how far it "
              "travels; dynamics 1 = only loud notes burn; loss = what the air takes back", dict(
        push=(0.5, *_01), dynamics=(0.6, *_01), loss=(0.25, *_01), lean=(0, -1, 1, "", 0.01, False), mix=(1, *_01)), """
B = 0.00047 * SR * push * push * 2.2 + 0.001;     // samples per stage at full pressure
b1 = sm(B); kl = sm(1 - 0.75 * loss);
process(l, r) = ch(l), ch(r) with {
    e = env(0.002, 0.2, max(abs(l), abs(r)));
    n = lerp(sm(dynamics), 0.8 / max(0.03, e), 1.6);
    ln = sm(lean) * 0.35;
    stage(x) = x : rd4(1024, 1 + b1 * (1 - clip(-1, 1, n * x + ln * n * abs(x)))) : lp1(kl);
    ch(x) = lerp(sm(mix), rd1(4096, 3 * (1 + b1), x), x : seq(i, 3, stage) : fi.dcblocker);
};"""),

    "prism": ("colour", "Sound through glass: high notes arrive first, low ones trail, so every hit becomes a falling "
              "laser chirp (as lightning does on its way through space). disperse = thickness; ripple bends the glass "
              "over `beats`; sear lets the sound bend it itself; time and feedback send it round again", dict(
        disperse=(0.6, *_01), ripple=(0.15, *_01), beats=(4, *_BEATS), sear=(0, *_01), time=(0.25, 0.002, 2, "beats", 0.001, True),
        feedback=(0.35, 0, 0.95, "", 0.01, False), mix=(0.6, *_01)), """
ph = cyc(beats);
d = glide(pole(0.05), clip(1, 131000, time * SR / song_bps));
dis = sm(disperse); rip = sm(ripple); se = sm(sear) * 0.6; fb = sm(feedback);
ch(p, x) = lerp(sm(mix), x, loop ~ _) with {
    q = clip(0, 1, 1 - dis - rip * s1(p) * 0.5);
    a = clip(-0.985, 0.6, 0.985 * (q * q - 1) + se * x);
    c = sqrt(1 - a * a);                        // each stage is a rotation: energy kept however fast a moves
    st(v) = (f ~ _) : (!, _) with { f(s) = c * v - a * s, a * v + c * s; };
    soft(v) = v / (1 + max(0, abs(v) - 1));
    loop(y) = x + fb * soft(rd1(131072, d, y) : fi.dcblocker) : seq(i, 32, st);
};
process = ch(ph), ch(ph + 0.25);"""),

    "matter": ("colour", "Turns the track into the thing that strikes an object: 0 string, 1 drumhead, 2 metal bar, 3 "
               "plate, 4 church bell, and anything between. note (MIDI) tunes it, bright = how long the high modes "
               "ring, strike = only attacks excite it", dict(
        note=(48, 12, 96, "MIDI", 1, False), material=(2, 0, 4, "string|drumhead|bar|plate|bell", 0.01, False), decay=(1.6, 0.05, 20, "s", 0.01, True),
        bright=(0.5, *_01), strike=(0.5, *_01), spread=(0.7, *_01), mix=(0.5, *_01)), _NEAR + _modes_code() + """
f0 = 440 * two((note - 69) / 12);
damp = 0.6 * (1 - bright) * (1 - bright) + 0.01;
wid = sm(spread);
mode(q, i, x) = (go ~ (_, _)) with {            // a decaying rotation: retuning it never clicks
    f = f0 * q; ok = f < 0.45 * SR;
    r = exp(-6.9078 * (1 + damp * (q - 1) * (1 + 0.1 * q)) / (decay * SR));
    a = 2 * ma.PI * min(0.49, f / SR); cr = r * cos(a); ci = r * sin(a);
    g = ok * sqrt(1 - r) * 0.62 / sqrt(1 + 0.35 * i);
    go(re, im) = cr * re - ci * im + g * x, ci * re + cr * im;
};
process(l, r) = (l, r, (bank ~ (_, _))) : mixed with {
    w = sm(mix); m = 0.5 * (l + r);
    mixed(a, b, y, z) = lerp(w, a, y), lerp(w, b, z);
    hit = max(0, env(0.0008, 0.05, m) - env(0.03, 0.09, m)) / (0.02 + env(0.0008, 0.05, m));
    struck = m * lerp(sm(strike), 1, min(2, 3 * hit));
bank(y, z) = L, R with {
    x = struck / (1 + 3 * env(0.005, 0.4, 0.5 * (abs(y) + abs(z))));   // the louder it rings the less it takes in
    Z(i, q) = mode(q, i, x);
    even = Z(0, q0), Z(2, q2), Z(4, q4), Z(6, q6), Z(8, q8), Z(10, q10) :> (_, _);
    odd = Z(1, q1), Z(3, q3), Z(5, q5), Z(7, q7), Z(9, q9), Z(11, q11) :> (_, _);
    er = even : (_, !); ei = even : (!, _); dr = odd : (_, !); di = odd : (!, _);
    L = er + dr * (1 - 0.6 * wid) + 0.6 * wid * ei; R = dr + er * (1 - 0.6 * wid) + 0.6 * wid * di;
};
};"""),

    "imprint": ("colour", "Stamps one sound's shape on another. With a sidechain key (fx_add sidechain=<track>) the key "
                "speaks through this track: drums through a pad, a voice through a synth. Without one the track's "
                "own shape is moved by `shift` semitones: giants and insects. sharp = narrower bands, speed = how "
                "fast it follows", dict(
        shift=(7, -36, 36, "st", 0.1, False), sharp=(0.5, *_01), speed=(0.03, 0.002, 1, "s", 0.001, True), air=(0.15, *_01),
        level=(0, -24, 24, "dB", 0.1, False), mix=(1, *_01)), "@IMPRINT@ process(l, r) = body(l, r, l, r);"),

    # ---- space -------------------------------------------------------------------------------------------------
    "tarab": ("space", "Seven sympathetic strings behind the track, tuned to a chord, that wake when it plays: sitar and "
              "hurdy-gurdy halo. note = lowest string (MIDI); chord 0 fifths, 1 minor, 2 major, 3 open ninth, 4 raga; "
              "buzz = the curved jawari bridge", dict(
        note=(38, 24, 72, "MIDI", 1, False), chord=(0, 0, 4, "fifths|minor|major|open 9th|raga", 1, False), decay=(5, 0.2, 30, "s", 0.1, True), buzz=(0.4, *_01),
        bright=(0.6, *_01), mix=(0.35, *_01)), """
semi(i) = ba.selectn(5, int(clip(0, 4, chord) + 0.5),
    (0, 7, 12, 19, 24, 31, 36 : ba.selector(i, 7)), (0, 7, 12, 15, 19, 24, 27 : ba.selector(i, 7)),
    (0, 7, 12, 16, 19, 24, 28 : ba.selector(i, 7)), (0, 7, 14, 19, 24, 26, 31 : ba.selector(i, 7)),
    (0, 7, 12, 13, 19, 24, 28 : ba.selector(i, 7)));
c = 0.25 + 0.7 * bright;
str(i, x) = loop ~ _ with {
    P = SR / (440 * two((note + semi(i) - 69) / 12));
    g = exp(-6.9078 * P / (decay * SR));
    d = sm(max(1, P - 1 - (1 - c) / c));
    bz = sm(buzz * 0.012 * P);
    in(y) = x * sqrt(1 - g) * 0.9 / (1 + 4 * env(0.01, 0.4, y));   // a string held on its own note would ring up for ever
    // the string shortens as it wraps on to the bridge, on one side of its swing only. A read between two samples is
    // never larger than either, so whatever the buzz does the string can only lose
    loop(y) = g * lp1(c, rd1(8192, max(0, d - bz * min(1, max(0, 14 * y))), in(y) + y));
};
process(l, r) = l + (w * (e + 0.35 * o) : fi.dcblocker), r + (w * (o + 0.35 * e) : fi.dcblocker) with {
    w = sm(mix) * 1.1; x = 0.5 * (l + r) : fi.highpass(1, 120);
    e = str(0, x), str(2, x), str(4, x), str(6, x) :> _; o = str(1, x), str(3, x), str(5, x) :> _;
};"""),

    "fractal": ("space", "128 echoes from seven delays, each a scaled copy of the last: a self-similar cloud whose two "
                "sides together are perfectly flat, so it never colours the mix. ratio 0.5 stays on the grid, 0.333 "
                "is Cantor's dust, 0.618 the golden ratio that never repeats; bloom = how the energy spreads", dict(
        time=(1, 0.05, 4, "beats", 0.01, True), ratio=(0.618, 0.2, 0.8, "", 0.001, False), bloom=(0.4, *_01),
        feedback=(0.3, 0, 0.98, "", 0.01, False), damping=(6000, 200, 20000, "Hz", 1, True), mix=(0.35, *_01)), """
T = clip(1, 131000, time * SR / song_bps);
th = bloom * 1.5707963; c = sm(cos(th)); s = sm(sin(th));
kd = lpk(damping); fb = sm(feedback); w = sm(mix);
stage(i, a, b) = c * a + s * b, (c * b - s * a : de.delay(131072, int(T * pow(ratio, 6 - i))));   // turn, then delay one side
cloud(l, r) = (loop ~ (_, _)) with { loop(y, z) = l + fb * echo(z), r + fb * echo(y) : seq(i, 7, stage(i)); };
echo(x) = lp1(kd, x) : de.delay(131072, int(T));
process(l, r) = l, r, cloud(l, r) : mixer with { mixer(a, b, y, z) = lerp(w, a, y), lerp(w, b, z); };"""),

    "amber": ("space", "A moment held still: a slowly turning hall whose reflections are rotated, never lost. hold 1 "
              "keeps what is in it for ever and lets nothing new in (automate it to catch a chord); shimmer sends it up "
              "an octave each time round; bloom keeps it down while the track plays and lets it rise in the gaps", dict(
        size=(0.6, *_01), decay=(8, 0.3, 60, "s", 0.1, True), hold=(0, *_01), shimmer=(0.25, *_01), drift=(0.4, *_01),
        damping=(6500, 200, 20000, "Hz", 1, True), bloom=(0.3, *_01), mix=(0.35, *_01)), """
len(i) = int((0.35 + 0.9 * size) * SR * ba.take(i + 1, (0.0297, 0.0371, 0.0411, 0.0437, 0.0533, 0.0617, 0.0719, 0.0797)));
h = sm(hold);
ga(i) = lerp(h, sm(exp(-6.9078 * len(i) / (decay * SR))), 1);
kd = lerp(h, sm(lpk(damping)), 1);
damp(x) = lp ~ _ with { lp(y) = y + kd * (x - y); };
// a turn by an exact fraction of a circle (t -> (1 - t^2, 2 t) / (1 + t^2)): the energy is the same whatever t does
turn(i, a, b) = c * a + s * b, c * b - s * a with {
    t = 0.5 * sm(drift) * (1.6 * abs(2 * osc(0.07 + 0.031 * i) - 1) - 0.8);
    n = 1 / (1 + t * t); c = (1 - t * t) * n; s = 2 * t * n;
};
W = 4096;
up(x) = gr(p) + gr(fr1(p + 0.5)) with {         // an octave up: two reads that gain a sample every sample
    p = (+(1) : %(W)) ~ _ : /(W);
    gr(q) = (x : de.delay(4096, int(W * (1 - q)))) * (1 - abs(2 * q - 1));
};
sh = sm(shimmer) * (1 - h) * 0.8;
line(i, x) = damp(x) * ga(i) : de.delay(32768, max(1, len(i) - 1));
lines = par(i, 8, line(i));
fly(n) = si.bus(2 * n) <: (si.bus(2 * n) :> si.bus(n)), (si.bus(n), par(i, n, *(-1)) :> si.bus(n));
hadamard = fly(4) : fly(2), fly(2) : par(i, 4, fly(1)) : par(i, 8, *(0.35355339));
spin = par(i, 4, turn(i));
lift = _, _, _, _, _, _, oct, oct with { oct(x) = x + sh * (up(x) - x); };
process(l, r) = l + w * duck * out(0), r + w * duck * out(1) with {
    w = sm(mix) * 1.4;
    duck = 1 - sm(bloom) * min(1, 3 * env(0.01, 0.35, 0.5 * (abs(l) + abs(r))));
    lc = l : fi.dcblocker; rc = r : fi.dcblocker;
    feed(x0, x1, x2, x3, x4, x5, x6, x7) = x0 + a, x1 + b, x2 + a, x3 - b, x4 - a, x5 + b, x6, x7 with {
        in = (1 - h) / (1 + 2 * env(0.01, 0.5, 0.5 * (abs(x6) + abs(x7)))); a = in * lc; b = in * rc;   // a full hall takes in less
    };
    tank = (step ~ si.bus(8)) with { step = feed : lines : lift : spin : hadamard; };
    out(0) = tank : (_, !, _, !, _, !, _, !) :> *(0.6);
    out(1) = tank : (!, _, !, _, !, _, !, _) :> *(0.6);
};"""),
}

_IMPRINT = """
NB = 14;
fs(i) = 95 * pow(1.4, i);                       // 95 Hz to 7.5 kHz
kq = 1 / (3 + 7 * sharp);
bp2(f, x) = x : one : one with {                 // two resonators, plain two-pole ones: 28 of them a side, and none is swept
    o = 2 * ma.PI * min(0.44 * SR, max(20, f)) / SR; al = 0.5 * kq * sin(o); n = 1 / (1 + al);
    b = al * n; a1 = 2 * cos(o) * n; a2 = (1 - al) * n;
    one(v) = y ~ _ with { y(z) = b * (v - v'') + a1 * z - a2 * z'; };
};
rel = pole(speed);
fol(x) = e ~ _ with { ka = pole(min(speed, 0.004)); e(y) = y + select2(x > y, rel, ka) * (x - y); };
w = sm(mix); lv = sm(lin(level)); ai = sm(air);
body(l, r, kl, kr) = lerp(w, l, L), lerp(w, r, R) with {
    k = 0.5 * (kl + kr);
    // what each band holds now is divided out before the other's shape goes on, so the stamp is clean
    band(i) = v * bl, v * br with {
        bl = bp2(fs(i), l); br = bp2(fs(i), r);
        v = min(6, fol(abs(bp2(fs(i) * two(0 - shift / 12), k))) / (0.004 + fol(abs(0.5 * (bl + br)))));
    };
    all = par(i, NB, band(i)) :> (_, _);
    hiss(x) = x - lp1(lpk(8000), x);
    L = lv * 2.6 * (all : (_, !)) + ai * hiss(kl);  R = lv * 2.6 * (all : (!, _)) + ai * hiss(kr);
};
"""

# Four inputs: the track, then its key
SIDECHAIN = {"imprint": LIB + _IMPRINT + "process(l, r, kl, kr) = body(l, r, kl, kr);"}

FX = {k: (desc, {p: v[0] for p, v in ps.items()}, LIB + code.replace("@IMPRINT@", _IMPRINT))
      for k, (_kind, desc, ps, code) in INSERTS.items()}
RANGES = {k: {p: (v[1], v[2], "" if "|" in v[3] else v[3]) for p, v in ps.items()}
          for k, (_kind, _d, ps, _c) in INSERTS.items()}
# the console's knobs, as bench._RANGE_FX has them: (low, high, step, unit, log)
KNOBS = {(k, p): (float(v[1]), float(v[2]), float(v[4]), v[3], v[5])
         for k, (_kind, _d, ps, _c) in INSERTS.items() for p, v in ps.items()}
KINDS = {k: v[0] for k, v in INSERTS.items()}
TYPES = {"sweep": "Filter", "riser": "Filter", "penrose": "Filter", "throat": "Filter", "matter": "Filter",  # gear.py's
         "imprint": "Filter", "orbit": "Stereo / Spatial", "strange": "Modulation", "euclid": "Modulation",
         "glitch": "Modulation", "prism": "Modulation", "spiral": "Pitch", "origami": "Distortion / Saturation",
         "shock": "Distortion / Saturation", "tarab": "Reverb", "amber": "Reverb", "fractal": "Delay"}
# These need the song's clock: the beat and the tempo, or the tempo alone. song_end: the beat the song ends at
CLOCKED = {k: (("song_beat",) if "cyc" in v[3] else ()) + ("song_bps",) + (("song_end",) if "song_end" in v[3] else ())
           for k, v in INSERTS.items() if "cyc" in v[3] or "song_bps" in v[3]}
