"""Pitch bend on the built-in synths: heard in both renderers, two semitones each way, and gone when it should be."""
import numpy as np
import pytest

from tunetrack import api, engine, live, synths

ENGINE_RUNS = pytest.mark.skipif(not live.engine_runs(), reason="the live engine is not built, or Windows will not start it (engine/README.md)")
BACKENDS = [pytest.param("engine", marks=ENGINE_RUNS), "dawdreamer"]
PITCHED = [n for n, s in synths.SYNTHS.items() if s[0] != "drums" and n != "chip_noise"]
HOLD = {"attack": 0.002, "decay": 0.1, "sustain": 1.0}  # so a plucked or struck sound still rings where it is measured


def _hz(x: np.ndarray, sr: int, lo: float, hi: float) -> float:
    """The strongest frequency between lo and hi."""
    spec = np.abs(np.fft.rfft(x * np.hanning(len(x)), sr * 4))
    f = np.fft.rfftfreq(sr * 4, 1 / sr)
    band = (f > lo) & (f < hi)
    return float(f[band][np.argmax(spec[band])])


def _cents(a: float, b: float) -> float:
    return 1200 * np.log2(a / b)


@pytest.mark.parametrize("backend", BACKENDS)
def test_every_pitched_synth_follows_the_wheel_two_semitones(tmp_path, backend):
    api.project_new("Bend", folder=str(tmp_path / "s"), tempo=120)
    for name in PITCHED:
        own = synths.SYNTHS[name][2]
        still = {**{k: v for k, v in HOLD.items() if k in own}, **{k: 0.0 for k in ("vibdepth", "detune", "spread") if k in own}}
        api.track_add(name, {"type": "synth", "name": name, "params": still})
        api.write(name, "A3:w A3:w A3:w")
        api.cc(name, "bend", "1:1", points=[["1:1", 0], ["2:1", 1], ["3:1", -0.5]])
    r = engine.Renderer(api.load(), backend=backend)
    r.run()
    sr, bar = r.sr, 2 * r.sr
    for t in r.p.tracks:
        x = r.pre[t.id].mean(axis=0)
        flat, up, down = (_hz(x[b * bar + sr // 10:b * bar + sr], sr, 185, 265) for b in range(3))
        assert abs(_cents(up, flat) - 200) < 8, (t.name, flat, up)
        assert abs(_cents(down, flat) + 100) < 8, (t.name, flat, down)


@pytest.mark.parametrize("backend", BACKENDS)
def test_the_wheel_does_not_turn_one_drum_into_another(tmp_path, backend):
    api.project_new("Drums", folder=str(tmp_path / "s"), tempo=120)
    for name in ("Plain", "Bent"):
        api.track_add(name, {"type": "synth", "name": "drums", "params": {"kdecay": 0.3}})  # plain synth:drums opens a kit
        api.write(name, "C2:q C2 C2 C2")
    api.cc("Bent", "bend", "1:1", points=[["1:1", 1]])
    r = engine.Renderer(api.load(), backend=backend)
    r.run()
    assert [t.instrument.type for t in r.p.tracks] == ["synth", "synth"]
    plain, bent = (r.pre[t.id] for t in r.p.tracks)
    assert np.abs(plain).max() > 0.1 and np.array_equal(plain, bent)


def test_a_ramped_bend_is_a_slide_not_a_staircase(tmp_path):
    api.project_new("Ramp", folder=str(tmp_path / "s"), tempo=120)
    api.track_add("Bass", "synth:sub_bass")
    api.write("Bass", "A2:w A2:w")
    for shape, end in (("linear", 1), ("swell", 0)):
        api.cc("Bass", "bend", "1:1", "1:2", 0, 1, shape=shape)
        lane = [pt for c in api.load().tracks[0].clips for pt in c.cc["bend"]]
        assert max(abs(b[1] - a[1]) for a, b in zip(lane, lane[1:])) <= 0.0251  # 5 cents of two semitones
        assert lane[-1][1] == pytest.approx(end)
    assert api.cc("Bass", "bend", "1:1", "1:2", 0, 1, resolution=0.5)["points"] == 3  # asked for: kept
    assert api.cc("Bass", 1, "1:1", "2:1", 0, 100)["points"] == 17


@ENGINE_RUNS
def test_a_loop_starts_in_tune_after_a_bend_later_in_it(tmp_path):
    """The wheel stays where the last bend left it; going back to before the first bend puts it in the middle."""
    import soundfile as sf
    api.project_new("Loop", folder=str(tmp_path / "s"), tempo=120)
    api.track_add("Bass", {"type": "synth", "name": "sub_bass", "params": {"h2": 0, "h3": 0}})
    api.write("Bass", "A3:h. r:q | A3:h. r:q")
    api.cc("Bass", "bend", "2:1", points=[["2:1", 1]])
    api.project_set(loop="1:1-3:1")
    p = api.load()
    sr = p.sample_rate
    player = live.Player(p.path, no_device=True)
    try:
        player.engine.call("loop", start=0, end=4 * sr, on=True)
        player.engine.call("pull", device_sr=sr, block=480, length=6 * sr, loop=True, out=str(tmp_path / "heard.wav"))
    finally:
        player.close()
    x = sf.read(str(tmp_path / "heard.wav"), dtype="float64", always_2d=True)[0].mean(axis=1)
    first, bent, again = (_hz(x[b * 2 * sr + sr // 10:b * 2 * sr + sr], sr, 185, 265) for b in range(3))
    assert abs(_cents(bent, first) - 200) < 5, (first, bent)
    assert abs(_cents(again, first)) < 2, (first, again)
