"""A loop region cut from the middle of a song: the export holds the loop and its own tails, nothing that comes later."""
import numpy as np
import pytest
import soundfile as sf

from tunetrack import api, engine


def _song(tmp_path, name: str, later: bool) -> str:
    """Two bars that loop, with a reverb. `later`: the song goes on after them, louder and in another place."""
    folder = str(tmp_path / name)
    api.project_new(name, folder=folder, tempo=120, key="C major")
    api.track_add("Room", kind="bus", fx=["builtin:reverb"])
    api.track_add("Pad", "synth:pad", fx=["builtin:filter"])
    api.track_update("Pad", sends=[{"to": "Room", "db": -6}])
    api.write("Pad", "C4:w | (E4 G4):w" + (" | (C3 C5):w!ff | (F4 A4):w!ff" if later else ""))
    api.automation("Pad", "volume_db", [["1:1", -12], ["2:1", -6]] + ([["3:1", -6], ["3:2", 6]] if later else []))
    if later:
        api.track_add("Drop", "synth:lead")
        api.write("Drop", "C5:q D5 E5 F5 | G5:w", at="3:1")
        api.automation("Room", "volume_db", [["3:1", 0], ["3:2", 9]])
        api.project_set(tempo_changes=[["3:1", 60]])
    api.project_set(loop="1:1-3:1")
    return folder


def _export(folder, tmp_path, name, **kw):
    rep = engine.render_project(api.load(folder), str(tmp_path / f"{name}.wav"), bits=32, normalize=False, **kw)
    return rep, sf.read(rep["files"][0], dtype="float32", always_2d=True)[0].T


def test_music_after_the_loop_is_not_mixed_into_its_start(tmp_path):
    alone, want = _export(_song(tmp_path, "alone", False), tmp_path, "a")
    cut, got = _export(_song(tmp_path, "cut", True), tmp_path, "b")
    assert cut["loop_mode"] == alone["loop_mode"] == "loop"
    assert got.shape == want.shape == (2, 4 * 48000)
    assert np.abs(want[:, :4800]).max() > 0.003  # the reverb and the release of bar 2 do ring over the start
    assert np.abs(got - want).max() < 1e-4
    assert not any("Drop" in w for w in cut["warnings"]), cut["warnings"]
    # the song itself is untouched: without the loop everything plays
    whole, song = _export(str(tmp_path / "cut"), tmp_path, "c", loop="off")
    assert song.shape[1] > 12 * 48000 and np.abs(song[:, 5 * 48000:8 * 48000]).max() > 0.05


def test_a_loop_with_nothing_after_it_is_rendered_as_it_is(tmp_path):
    p = api.load(_song(tmp_path, "alone", False))
    assert engine.loop_part(p) is p  # the same renders, from the same cache


def test_what_crosses_the_loop_end_rings_on(tmp_path):
    p = api.load(_song(tmp_path, "cut", True))
    t = p.track("Pad")
    t.clips[0].notes[0].dur = 9.0  # C4 held from bar 1 to a beat past the loop end
    t.clips[0].cc = {"64": [[7.0, 127], [8.5, 0]], "11": [[0, 100], [8.5, 40], [9.5, 90]]}
    got = engine.loop_part(p).track("Pad")
    assert sorted((n.pitch, n.start, n.dur) for n in got.clips[0].notes) == [(60, 0.0, 9.0), (64, 4.0, 4.0), (67, 4.0, 4.0)]
    # its pedal comes up and its swell goes on until the held note ends; the bars after that are gone
    assert got.clips[0].cc == {"64": [[7.0, 127], [8.5, 0]], "11": [[0, 100], [8.5, 40]]}
    assert got.automation["volume_db"][-1] == [9.0, 6.0]
    assert len(t.clips[0].notes) == 7 and t.automation["volume_db"][-1] == [9.0, 6.0]  # the project is not changed


def test_a_drone_under_the_whole_song_is_let_go_at_the_loop_end(tmp_path):
    p = api.load(_song(tmp_path, "cut", True))
    p.track("Pad").clips[0].notes[0].dur = 16.0
    t = engine.loop_part(p).track("Pad")
    assert t.clips[0].notes[0].dur == 8.0 and t.automation["volume_db"][-1] == [8.0, -6.0]


def test_a_pedal_held_over_the_loop_end_still_comes_up(tmp_path):
    p = api.load(_song(tmp_path, "cut", True))
    p.track("Pad").clips[0].cc = {"64": [[7.0, 127], [8.0, 0], [8.1, 127], [12.0, 0]]}
    assert engine.loop_part(p).track("Pad").clips[0].cc == {"64": [[7.0, 127], [8.0, 0]]}


@pytest.mark.parametrize("bars, rings", [(1, True), (6, False)])
def test_a_recording_that_goes_on_is_cut_at_the_loop_end(tmp_path, bars, rings):
    """A crash that starts just before the loop end rings over it like a note; a take of the whole song does not."""
    folder = _song(tmp_path, "song", False)
    sr = 48000
    n = bars * 2 * sr
    sf.write(str(tmp_path / "rec.wav"), 0.3 * np.sin(2 * np.pi * 220 * np.arange(n) / sr), sr)
    api.track_add("Rec", kind="audio")
    api.audio_import("Rec", str(tmp_path / "rec.wav"), at="2:3" if rings else "1:1")
    p = engine.loop_part(api.load(folder))
    x = engine.audio_track_input(p, p.track("Rec"), 14 * sr)
    after = np.abs(x[0, 4 * sr:])
    if rings:
        assert after[:sr - 100].max() > 0.29 and np.count_nonzero(after) > 0.95 * sr
    else:
        assert after[int(0.011 * sr):].max() == 0 and np.abs(x[0, 3 * sr:4 * sr]).max() > 0.29
        assert 0 < after[:480].max() < 0.31  # a 10 ms fade: no click where the loop comes round
