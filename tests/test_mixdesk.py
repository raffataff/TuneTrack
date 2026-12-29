"""The console's tools: moving inserts, pre-fader sends, solo safe, fader groups, copying a strip, scenes, the input
stage, gate and limiter, and what the live engine reports for the meters."""
from pathlib import Path

import numpy as np
import pytest

from tunetrack import api, bench, engine, live, livehost, synths, takes
from tunetrack.model import Project

ENGINE_RUNS = pytest.mark.skipif(not live.engine_runs(),
                                 reason="the live engine is not built, or Windows will not start it (engine/README.md)")
SR = 48000


@pytest.fixture
def song(tmp_path):
    api.project_new("Mix", folder=str(tmp_path / "song"), tempo=120)
    api.track_add("Pad", "synth:pad", fx=["builtin:eq", "builtin:compressor", "builtin:gain"])
    api.write("Pad", "C4:w | E4:w")
    api.track_add("Pluck", "synth:pluck")
    api.write("Pluck", "C4:q E4 G4 C5 | C4:q E4 G4 C5")
    api.track_add("Hall", kind="bus", fx=["builtin:reverb"])
    return tmp_path / "song"


def names(track):
    p = api.load()
    return [f.name for f in (p.master["fx"] if track == "master" else p.track(track).fx)]


# ---- inserts ---------------------------------------------------------------------------------------------------

def test_an_insert_moves_along_its_chain_with_everything_it_has(song):
    api.fx_update("Pad", 0, params={"mid_gain": -4})
    api.automation("Pad", "mid_gain", [["1:1", -4], ["2:1", 2]], device=0)
    assert api.fx_move("Pad", 0, 2) == {"moved": "builtin:eq", "track": "Pad", "index": 2,
                                        "fx": ["builtin:compressor", "builtin:gain", "builtin:eq ~mid_gain"]}
    eq = api.load().track("Pad").fx[2]
    assert eq.params["mid_gain"] == -4 and eq.automation["mid_gain"] == [[0.0, -4.0], [4.0, 2.0]]
    api.fx_move("Pad", 2, 0)
    assert names("Pad") == ["eq", "compressor", "gain"]
    api.fx_move("Pad", 0)  # no place given: the end of the chain
    assert names("Pad") == ["compressor", "gain", "eq"]
    api.undo()
    assert names("Pad") == ["eq", "compressor", "gain"]
    with pytest.raises(IndexError):
        api.fx_move("Pad", 7, 0)


def test_an_insert_moves_or_copies_to_another_strip(song):
    res = api.fx_move("Pad", 1, 0, to_track="Hall")
    assert names("Pad") == ["eq", "gain"] and names("Hall") == ["compressor", "reverb"]
    assert res["from"] == ["builtin:eq", "builtin:gain"]
    api.fx_move("Pad", 0, to_track="master", copy=True)
    assert names("Pad") == ["eq", "gain"] and names("master") == ["eq"]
    api.fx_update("master", 0, params={"mid_gain": 3})
    assert "mid_gain" not in api.load().track("Pad").fx[0].params  # a copy is its own effect


def test_a_keyed_insert_does_not_move_onto_its_key(song):
    api.fx_update("Pad", 1, sidechain="Pluck")
    with pytest.raises(ValueError, match="Disconnect its sidechain"):
        api.fx_move("Pad", 1, 0, to_track="Pluck")
    assert names("Pad") == ["eq", "compressor", "gain"]
    api.fx_move("Pad", 1, 0)  # along its own chain is fine
    assert api.load().track("Pad").fx[0].sidechain == api.load().track("Pluck").id


def test_the_order_of_a_chain_is_the_sound(song):
    """A limiter before +12 dB and after it: 12 dB apart."""
    api.track_update("Pad", mute=True)
    api.fx_add("Pluck", {"type": "builtin", "name": "limiter", "params": {"ceiling": -30}})
    api.fx_add("Pluck", {"type": "builtin", "name": "gain", "params": {"gain_db": 12}})

    def peak():
        r = engine.Renderer(api.load())
        r.run()
        return 20 * np.log10(np.abs(r.master).max())

    before = peak()
    api.fx_move("Pluck", 0, 1)
    assert before - peak() == pytest.approx(12, abs=0.3)


# ---- sends, solo, groups ---------------------------------------------------------------------------------------

def test_a_pre_fader_send_does_not_follow_the_fader(song):
    api.fx_remove("Hall", 0)
    api.track_update("Pluck", mute=True)

    def levels(pre):
        api.track_update("Pad", volume_db=-60, pan=-1, sends=[{"to": "Hall", "db": -6, "pre": pre}])
        r = engine.Renderer(api.load())
        r.run()
        t = api.load()
        return r.pre[t.track("Pad").id], r.post[t.track("Hall").id]

    dry, hall = levels(True)
    assert np.allclose(hall, dry * 10 ** (-6 / 20), atol=1e-5)  # neither the fader nor the pan
    dry, hall = levels(False)
    assert np.abs(hall).max() < 2e-3 * np.abs(dry).max()
    assert api.load().track("Pad").sends == [{"to": api.load().track("Hall").id, "db": -6.0}]


def test_solo_safe_keeps_a_track_playing(song):
    ids = {t.name: t.id for t in api.load().tracks}
    api.track_update("Pluck", solo=True)
    assert engine.soloed_sources(api.load()) == {ids["Pluck"]}
    api.track_update("Pad", solo_safe=True)
    assert engine.soloed_sources(api.load()) == {ids["Pluck"], ids["Pad"]}
    api.track_update("Pad", mute=True)  # safe from a solo, not from its own mute
    spec, _ = live.build_spec(api.load())
    assert {t["name"]: t["on"] for t in spec["tracks"]} == {"Pad": False, "Pluck": True, "Hall": True}


def test_groups(song):
    api.track_update("Pad", group="b")
    assert api.load().track("Pad").group == "B"
    api.track_update("Pad", group="")
    assert api.load().track("Pad").group is None
    with pytest.raises(ValueError, match="No group"):
        api.track_update("Pad", group="Z")


def test_copying_a_strip(song):
    api.track_update("Pad", volume_db=-7, pan=0.5, sends=[{"to": "Hall", "db": -9}])
    res = api.mix_copy("Pad", ["Pluck"])
    t = api.load().track("Pluck")
    assert res["to"] == ["Pluck"] and names("Pluck") == ["eq", "compressor", "gain"]
    assert t.pan == 0.5 and t.sends[0]["db"] == -9 and t.volume_db == 0
    api.mix_copy("Pad", "Pluck", ["level"])
    assert api.load().track("Pluck").volume_db == -7
    api.fx_update("Pad", 1, sidechain="Pluck")
    with pytest.raises(ValueError, match="cannot go onto 'Pluck'"):
        api.mix_copy("Pad", "Pluck", ["inserts"])


# ---- scenes ----------------------------------------------------------------------------------------------------

def test_a_scene_brings_the_mix_back(song):
    api.track_update("Pad", volume_db=-5, sends=[{"to": "Hall", "db": -9, "pre": True}])
    api.project_set(master_volume_db=-2)
    api.mix_scene("save", "a", "verse")
    listed = api.mix_scene()["scenes"]
    assert [(s["slot"], s["name"], s["now"]) for s in listed] == [("A", "verse", True)]

    api.track_update("Pad", volume_db=2, pan=-0.4, mute=True, sends=[])
    api.fx_move("Pad", 0, 2)
    api.project_set(master_volume_db=1)
    api.track_add("Late", "synth:sub_bass", volume_db=-3)
    api.mix_scene("save", "B")
    assert [(s["slot"], s["now"]) for s in api.mix_scene()["scenes"]] == [("A", False), ("B", True)]

    res = api.mix_scene("recall", "A")
    p = api.load()
    t = p.track("Pad")
    assert (t.volume_db, t.pan, t.mute) == (-5, 0, False) and t.sends[0]["pre"] is True
    assert names("Pad") == ["eq", "compressor", "gain"] and p.master["volume_db"] == -2
    assert p.track("Late").volume_db == -3 and "Late" in res["notes"][0]
    assert api.mix_scene()["scenes"][0]["now"] is True
    api.undo()  # one edit
    assert api.load().track("Pad").volume_db == 2

    api.mix_scene("recall", "A", what=["levels"])
    t = api.load().track("Pad")
    assert t.volume_db == -5 and t.mute is True and names("Pad") == ["compressor", "gain", "eq"]


def test_a_scene_survives_tracks_that_are_gone_and_moves_an_automated_fader(song):
    api.fx_update("Pad", 1, sidechain="Pluck")
    api.track_update("Pad", sends=[{"to": "Hall", "db": -9}], output="Hall")
    api.automation("Pad", "volume_db", [["1:1", -10], ["2:1", -4]])
    api.mix_scene("save", "C")
    api.track_update("Pad", volume_db=3)
    api.track_remove("Hall")
    api.track_remove("Pluck")
    res = api.mix_scene("recall", "C")
    t = api.load().track("Pad")
    assert t.output == "master" and t.sends == [] and t.fx[1].sidechain is None
    assert t.automation["volume_db"] == [[0.0, -10.0], [4.0, -4.0]]
    assert len(res["notes"]) == 3
    with pytest.raises(KeyError, match="empty"):
        api.mix_scene("recall", "H")
    with pytest.raises(ValueError, match="No scene slot"):
        api.mix_scene("save", "Q")
    api.mix_scene("delete", "C")
    assert api.mix_scene() == {"scenes": []} and "scenes" not in api.load().to_json()


def test_scenes_and_strip_fields_merge_from_a_take(song):
    tk = takes.take_new("mix", use=False, session=str(song))["take"]
    d = str(song / "takes" / tk)
    api.track_update("Pad", project=d, solo_safe=True, group="A")
    api.mix_scene("save", "A", "mine", project=d)
    api.track_update("Pad", volume_db=-3)  # the session goes on meanwhile
    lines = [f"{c['where']} {c['what']}" for c in takes.changes(takes._read_json(Path(d) / "base.json"),
                                                               takes._read_json(Path(d) / "project.json"))]
    assert "Pad solo_safe False -> True" in lines and "scene A stored" in lines
    merged, conflicts, _ = takes.merge(takes._read_json(Path(d) / "base.json"), takes._read_json(Path(d) / "project.json"),
                                       takes._read_json(song / "project.json"))
    p = Project.from_json(merged)
    assert not conflicts and p.track("Pad").solo_safe and p.track("Pad").group == "A"
    assert p.track("Pad").volume_db == -3 and p.scenes["A"]["name"] == "mine"


# ---- the effects -----------------------------------------------------------------------------------------------

def run_fx(name, x, params):
    r = engine.Renderer(api.load())
    r.n = x.shape[1]
    from tunetrack.model import Device
    try:
        return r.render_fx(x.astype(np.float32), [Device("builtin", name, params=params)], f"t-{name}")
    finally:
        r.close()


def test_input_stage(song):
    t = np.arange(SR) / SR
    x = np.stack([0.2 * np.sin(2 * np.pi * 1000 * t)] * 2)
    assert np.allclose(run_fx("input", x, {}), x, atol=1e-6)  # at rest it is a wire
    assert np.allclose(run_fx("input", x, {"phase": 1, "trim": 6}), -x * 10 ** (6 / 20), atol=1e-5)
    low = np.stack([0.2 * np.sin(2 * np.pi * 40 * t)] * 2)
    out = run_fx("input", low, {"hpf": 160})
    assert 20 * np.log10(np.abs(out[:, SR // 2:]).max() / 0.2) == pytest.approx(-24, abs=1)  # two octaves, 12 dB each


def test_gate_and_limiter(song):
    t = np.arange(SR) / SR
    loud = np.stack([0.5 * np.sin(2 * np.pi * 500 * t)] * 2)
    quiet = loud * 0.004
    assert np.abs(run_fx("gate", loud, {"threshold": -30})[:, SR // 2:]).max() == pytest.approx(0.5, abs=0.01)
    assert np.abs(run_fx("gate", quiet, {"threshold": -30, "range": 20})[:, SR // 2:]).max() == pytest.approx(0.0002, abs=3e-5)
    out = run_fx("limiter", loud, {"gain": 12, "ceiling": -6})
    assert np.abs(out).max() <= 10 ** (-6 / 20) + 1e-4 and np.abs(out).max() > 0.45
    assert "gate" in synths.SIDECHAIN_FX


# ---- the bench and the engine ----------------------------------------------------------------------------------

def test_the_bench_tells_the_console(song):
    api.fx_update("Pad", 1, sidechain="Pluck")
    api.track_update("Pad", sends=[{"to": "Hall", "db": -9, "pre": True}], group="A", solo_safe=True)
    api.mix_scene("save", "A", "one")
    b = bench.seat_bench("mix", take="session")
    pad = b["tracks"][0]
    assert pad["fx"][1]["key"] == "Pluck" and pad["sends"][0]["pre"] is True
    assert pad["group"] == "A" and pad["solo_safe"] is True
    assert b["scenes"][0]["slot"] == "A" and b["scenes"][0]["now"] is True


def _spec(path: Path, **strip) -> dict:
    import soundfile as sf
    t = np.arange(SR * 2) / SR
    tone = 0.5 * np.sin(2 * np.pi * 500 * t)
    sf.write(str(path), np.stack([tone, tone], axis=1).astype(np.float32), SR)
    base = {"db": 0.0, "pan": 0.0, "vol_auto": [], "pan_auto": [], "fx": [], "out": "master", "on": True, "sends": []}
    return {"sr": SR, "block": 512, "ts": [4, 4], "end": len(t), "tempo": [[0, 0.0, 120.0]], "loop": None,
            "tracks": [{**base, "id": "t1", "name": "Tone", "kind": "audio", "source": {"type": "stem", "file": str(path)}, **strip},
                       {**base, "id": "b1", "name": "Bus", "kind": "bus", "source": None}],
            "master": {"db": 0.0, "fx": []}}


def _heard(eng, tmp):
    import soundfile as sf
    eng.call("pull", timeout=120, device_sr=SR, block=480, length=SR // 2, out=str(tmp / "h.wav"))
    return sf.read(str(tmp / "h.wav"), dtype="float64", always_2d=True)[0][4800:]


def _db(x):
    return 20 * np.log10(max(1e-9, np.sqrt(np.mean(x ** 2)) / (0.5 / np.sqrt(2))))


@ENGINE_RUNS
def test_the_engine_sends_before_the_fader_and_mutes_it_with_the_strip(tmp_path):
    eng = live.Engine(no_device=True)
    try:
        eng.load_spec(_spec(tmp_path / "t.wav", db=-60.0, sends=[["b1", -6.0, True]]), tmp_path / "s.json")
        assert _db(_heard(eng, tmp_path)) == pytest.approx(-6, abs=0.1)
        eng.call("mix", set=[{"id": "t1", "on": False}])
        assert _db(_heard(eng, tmp_path)) < -100
        eng.call("mix", set=[{"id": "t1", "on": True}, {"id": "t1", "to": "b1", "db": -12.0}])
        assert _db(_heard(eng, tmp_path)) == pytest.approx(-12, abs=0.1)
        eng.load_spec(_spec(tmp_path / "t2.wav", db=-60.0, sends=[["b1", -6.0]]), tmp_path / "s2.json")
        assert _db(_heard(eng, tmp_path)) < -55
    finally:
        eng.close()


@ENGINE_RUNS
def test_a_built_in_knob_is_heard_while_it_is_dragged(tmp_path):
    eng = live.Engine(no_device=True)
    try:
        fx = [{"type": "faust", "name": "gain", "params": {"gain_db": 0}}]
        eng.load_spec(_spec(tmp_path / "t.wav", fx=fx), tmp_path / "s.json")
        assert _db(_heard(eng, tmp_path)) == pytest.approx(0, abs=0.05)
        eng.call("mix", set=[{"id": "t1", "ref": "t1/fx/0", "params": {"gain_db": -9}}])
        assert _db(_heard(eng, tmp_path)) == pytest.approx(-9, abs=0.05)
        assert eng.call("mix", set=[{"id": "t1", "ref": "t1/fx/4", "params": {"gain_db": -9}}])["problems"]
    finally:
        eng.close()


def test_a_dragged_knob_names_the_right_effect(song):
    api.fx_update("Pad", 0, bypass=True)
    p = api.load()
    pad = p.track("Pad").id
    assert livehost._fx_change(p, pad, 1, {"threshold": -200, "nonsense": 1}) == {
        "id": pad, "ref": f"{pad}/fx/0", "params": {"threshold": -80.0}}  # the bypassed EQ before it is not loaded
    assert livehost._fx_change(p, pad, 0, {"mid_gain": 1}) is None and livehost._fx_change(p, pad, 9, {}) is None


@ENGINE_RUNS
def test_the_control_room_changes_what_is_heard(tmp_path):
    eng = live.Engine(no_device=True)
    try:
        eng.load_spec(_spec(tmp_path / "t.wav", pan=-1.0), tmp_path / "s.json")
        x = _heard(eng, tmp_path)
        assert np.abs(x[:, 1]).max() < 1e-6 and _db(x[:, 0]) == pytest.approx(0, abs=0.05)
        eng.call("mix", set=[{"id": "monitor", "db": -20.0, "mono": True}])
        x = _heard(eng, tmp_path)
        assert np.allclose(x[:, 0], x[:, 1]) and _db(x[:, 0]) == pytest.approx(-26, abs=0.1)
        eng.call("mix", set=[{"id": "monitor", "db": 0.0, "mono": False}])
        assert _db(_heard(eng, tmp_path)[:, 0]) == pytest.approx(0, abs=0.05)
    finally:
        eng.close()


@ENGINE_RUNS
def test_the_engine_reports_gain_reduction_and_the_stereo_picture(tmp_path):
    import time
    fx = [{"type": "faust", "name": "compressor", "params": {"threshold": -26, "ratio": 4, "attack": 0.001,
                                                            "release": 0.1, "makeup": 6, "mix": 1}},
          {"type": "faust", "name": "gain", "params": {"gain_db": 0}}]
    eng = live.Engine(no_device=True)
    try:
        eng.load_spec(_spec(tmp_path / "t.wav", fx=fx), tmp_path / "s.json")
        _heard(eng, tmp_path)
        eng.tick = {}
        eng.call("ticks", hz=20)
        for _ in range(60):
            if eng.tick.get("gr") is not None:
                break
            time.sleep(0.05)
        gr, stereo = eng.tick["gr"], eng.tick["stereo"]
        assert set(gr) == {"t1/fx/0"} and 10 < gr["t1/fx/0"] < 20  # about 20 dB over at 4:1
        assert len(stereo) == 3 and stereo[2] == pytest.approx(1, abs=0.01) and stereo[0] > 0.02
    finally:
        eng.close()


@ENGINE_RUNS
def test_live_and_offline_agree_on_the_new_parts(song, tmp_path):
    api.track_update("Pad", mute=True)  # its oscillators start at random phases per engine
    api.fx_add("Pluck", {"type": "builtin", "name": "input", "params": {"trim": 3, "phase": 1, "hpf": 120}})
    api.fx_add("Pluck", {"type": "builtin", "name": "gate", "params": {"threshold": -40, "range": 30}})
    api.fx_add("Pluck", {"type": "builtin", "name": "limiter", "params": {"gain": 6, "ceiling": -9}})
    api.track_update("Pluck", volume_db=-9, pan=0.3, sends=[{"to": "Hall", "db": -8, "pre": True}])
    res = live.null_test(api.load(), per_sample=True, keep=tmp_path / "e.wav")
    assert not res["warnings"] and res["residual_db"] < -60, res


def test_the_control_room_is_kept_for_the_next_engine():
    try:
        assert livehost.monitor(dim=True, mono=True, db=-90) == {"dim": True, "mono": True, "db": -60.0}
        assert livehost.state()["monitor"]["dim"] is True
    finally:
        livehost.monitor(dim=False, mono=False, db=0)


# ---- instruments recorded in their seats ---------------------------------------------------------------------------

def test_panning_a_bbc_orchestra_track_is_answered_with_a_note(song):
    bbc = {"type": "vst3", "name": "BBC Symphony Orchestra (64 Bit)"}
    seated = lambda r: any("already sits" in n for n in r.get("notes", []))  # noqa: E731
    assert not seated(api.track_add("Celli", bbc))
    assert seated(api.track_add("Harp", bbc, pan=-0.4))
    assert seated(api.track_update("Celli", pan=0.3))
    assert not seated(api.track_update("Celli", volume_db=-6))
    assert not seated(api.track_update("Celli", pan=0))
    assert seated(api.automation("Celli", "pan", [["1:1", 0], ["2:1", 0.5]]))
    assert not seated(api.automation("Celli", "pan", clear=True))
    assert not seated(api.track_update("Pad", pan=0.3))
    assert seated(api.track_update("Pad", instrument=bbc))  # the pan was there before the instrument
