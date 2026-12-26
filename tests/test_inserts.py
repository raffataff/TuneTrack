"""The physics and maths inserts (inserts.py): locked to the song, safe at any setting, the same in both engines."""
import re
from pathlib import Path

import numpy as np
import pytest

from tunetrack import api, bench, gear, inserts, live, synths

SR = 48000
NAMES = list(inserts.INSERTS)
needs_engine = pytest.mark.skipif(not live.engine_runs(), reason="the live engine is not built, or Windows will not start it")


def play(dsp: str, x: np.ndarray, sr: int = SR) -> np.ndarray:
    import dawdreamer as daw
    eng = daw.RenderEngine(sr, 512)
    src = eng.make_playback_processor("in", x.astype(np.float32))
    fx = eng.make_faust_processor("fx")
    fx.set_dsp_string(dsp)
    assert fx.compile()
    eng.load_graph([(src, []), (fx, ["in"])])
    eng.render(x.shape[1] / sr)
    return eng.get_audio()[:, :x.shape[1]]


def noise(sec: float, level: float = 0.1, sr: int = SR) -> np.ndarray:
    return np.random.default_rng(1).normal(size=(2, int(sec * sr))) * level


def rms(x) -> float:
    return 20 * np.log10(max(1e-9, float(np.sqrt(np.mean(np.square(x))))))


def test_every_insert_is_wired_everywhere():
    gen = (Path(__file__).parents[1] / "engine/gen/tt_faust_gen.h").read_text(encoding="utf-8")
    for name, (_kind, desc, params, _code) in inserts.INSERTS.items():
        assert f'"{name}") return new TtFx_{name}()' in gen, f"{name}: run engine/tools/gen_faust.py"
        assert desc and gear.EFFECT_TYPES.count(inserts.TYPES[name]) == 1
        knobs = {s["name"]: s for s in bench._settings(name, {})}
        assert set(knobs) == set(params) == set(synths.FX[name][1])
        for p, (dflt, lo, hi, _unit, step, log) in params.items():
            assert lo <= dflt <= hi and step > 0 and (lo > 0 or not log), (name, p)
            assert (knobs[p]["lo"], knobs[p]["hi"]) == (lo, hi)
            assert re.search(rf"\b{p}\b", synths.FX[name][2]), (name, p)


def test_the_clock_follows_seeks_loops_and_tempo():
    # beats as the engine sends them: one value for every 32 samples. 2 s from beat 3, a seek to 9.5, back to 1, slower
    parts = [(3.0, 2.0), (9.5, 2.0), (1.0, 1.0)]
    n = 32 * 3000
    beat = np.concatenate([b0 + np.arange(n) // 32 * 32 * bps / SR for b0, bps in parts])
    true = np.concatenate([b0 + np.arange(n) * bps / SR for b0, bps in parts])
    bps = np.concatenate([np.full(n, b) for _b0, b in parts])
    x = np.stack([beat, bps])
    # the library reads the clock by name, so it goes inside the scope that has the names
    dsp = ('import("stdfaust.lib");\nprocess(song_beat, song_bps) = cyc(4), cyco(4, 1) with {\n' + inserts.LIB + "\n};")
    y = play(dsp, x)
    for ch, off in ((0, 0), (1, 1)):
        want = ((true + off) / 4) % 1
        err = np.abs(y[ch] - want)
        err = np.minimum(err, 1 - err)
        assert err.max() < 0.001, (ch, int(err.argmax()), float(err.max()))


@pytest.mark.parametrize("name", NAMES)
def test_no_setting_runs_away_and_silence_stays_silent(name):
    ps = inserts.INSERTS[name][2]
    x = noise(2.0, 0.3)
    x[:, SR:] = 0
    for end in (1, 2):  # every setting at its lowest, then at its highest
        y = play(synths.fx_dsp(name, {k: v[end] for k, v in ps.items()}), x)
        assert np.isfinite(y).all() and np.abs(y).max() < 30, (name, end)
    y = play(synths.fx_dsp(name), x)
    assert np.isfinite(y).all() and np.abs(y).max() < 4 and abs(y.mean()) < 0.005
    if name != "riser":  # it makes its own sound
        assert not np.abs(play(synths.fx_dsp(name), np.zeros((2, SR)))).max() > 1e-6


@pytest.mark.parametrize("name", [n for n in NAMES if n not in ("riser", "euclid")])
def test_putting_one_in_keeps_the_track_about_as_loud(name):
    x = noise(6.0)
    lo = np.fft.rfft(x)  # pink, as music is
    f = np.fft.rfftfreq(x.shape[1], 1 / SR)
    lo /= np.sqrt(np.maximum(f, 20))
    x = np.fft.irfft(lo, x.shape[1])
    x *= 0.1 / np.sqrt((x ** 2).mean())
    assert abs(rms(play(synths.fx_dsp(name), x)) - rms(x)) < 4.5


def test_sweep_leaves_the_bars_before_the_build_alone_and_lands_clean():
    x = noise(9.0)
    y = play(synths.fx_dsp("sweep", {"every": 16, "beats": 8}), x)   # 120 bpm: the build is seconds 4 to 8
    assert np.abs(y - x)[:, : 4 * SR].max() < 1e-6
    assert rms((y - x)[:, 6 * SR: 8 * SR]) > -30
    assert np.abs(y - x)[:, int(8.05 * SR):].max() < 1e-3


def test_riser_climbs_to_the_downbeat():
    y = play(synths.fx_dsp("riser", {"every": 16, "beats": 8}), np.zeros((2, 11 * SR)))
    level = [rms(y[:, int(t * SR): int((t + 0.5) * SR)]) for t in (1.0, 4.5, 6.0, 7.4)]
    assert level[0] < -90 and level[1] < level[2] - 6 < level[3] - 9
    assert rms(y[:, 8 * SR: int(8.3 * SR)]) > -30   # the boom


def test_riser_stops_with_the_song():
    y = play(synths.fx_dsp("riser", {"every": 16, "beats": 8}, song_end=16), np.zeros((2, 18 * SR)))
    assert rms(y[:, 8 * SR: int(8.3 * SR)]) > -30 and rms(y[:, 11 * SR:]) < -90   # it lands, falls, and stays down
    y = play(synths.fx_dsp("riser", {"every": 16, "beats": 8}, song_end=12), np.zeros((2, 9 * SR)))
    assert rms(y[:, 5 * SR: 6 * SR]) > -60 and rms(y[:, int(6.1 * SR):]) < -90    # cut short: no boom without the climb


def test_amber_holds_a_chord_and_fractal_keeps_the_energy():
    x = np.zeros((2, 6 * SR))
    x[:, 100] = 0.5
    # the tail of a held hall neither grows nor falls: hold is set while the sound is in it
    dsp = synths.fx_dsp("amber", {"mix": 1, "bloom": 0, "shimmer": 0})
    held = re.sub(r"\bhold = 0\.0;", "hold = float((ba.time > 24000));", dsp)
    assert held != dsp
    y = play(held, x)
    a, b = rms(y[:, 2 * SR: 3 * SR]), rms(y[:, 5 * SR:])
    assert a > -80 and abs(a - b) < 0.5
    y = play(synths.fx_dsp("fractal", {"mix": 1, "feedback": 0, "time": 0.5}), np.stack([x[0], 0 * x[0]]))
    assert np.sum(y ** 2) == pytest.approx(0.25, rel=0.01)


def test_imprint_keyed_sends_the_key_through_this_track(tmp_path):
    api.project_new("Key", folder=str(tmp_path / "s"), tempo=120, key="C major")
    api.track_add("Pad", "synth:pad")
    api.track_add("Beat", "synth:drums")
    api.fx_add("Pad", "builtin:imprint", sidechain="Beat")
    fx = api.load().track("Pad").fx[0]
    assert fx.sidechain and fx.params["shift"] == 0
    api.fx_add("Pad", "builtin:imprint")
    assert "shift" not in api.load().track("Pad").fx[1].params


@pytest.fixture
def song(tmp_path):
    import soundfile as sf
    x = noise(7.0) + 0.1 * np.sin(2 * np.pi * 220 * np.arange(7 * SR) / SR)
    sf.write(str(tmp_path / "n.wav"), x.T.astype(np.float32), SR, subtype="FLOAT")
    api.project_new("Ins", folder=str(tmp_path / "song"), tempo=100, key="A minor")

    def add(track, fx, **params):
        api.track_add(track, kind="audio")
        api.audio_import(track, str(tmp_path / "n.wav"), at="1:1")
        api.fx_add(track, {"type": "builtin", "name": fx, "params": params})
    return add


@needs_engine
def test_both_engines_play_the_same(song):
    for n in NAMES:
        song(n, n)
    got = live.null_tracks(api.load())
    loose = {"riser": -30}  # two free-running oscillators, a few degrees apart after some seconds
    bad = {k: v["residual_db"] for k, v in got.items() if v["residual_db"] > loose.get(k, -70)}
    assert len(got) == len(NAMES) and not bad


@needs_engine
def test_the_engine_keeps_them_on_the_beat_through_tempo_changes(song, tmp_path):
    import soundfile as sf
    song("Gate", "euclid", hits=1, steps=1, beats=1, decay=0.03, colour=0)
    p = api.load()
    p.tempo_changes = [[4.0, 150.0], [7.0, 80.0]]
    spec, warnings = live.build_spec(p)
    lanes = next(t for t in spec["tracks"] if t["name"] == "Gate")["fx"][0]["auto"]
    assert not warnings and set(lanes) == {"song_beat", "song_bps"}
    eng = live.Engine(no_device=True, per_sample=True)
    try:
        assert not eng.load(p).get("warnings")
        eng.render(tmp_path / "e.wav", 6 * SR)
    finally:
        eng.close()
    y, _ = sf.read(str(tmp_path / "e.wav"), dtype="float32", always_2d=True)
    tm = p.tempo_map()
    for b in range(1, 9):
        s = int(tm.sec(b) * SR)
        assert rms(y[s - 1200: s - 48]) < rms(y[s + 240: s + 1440]) - 15, b
