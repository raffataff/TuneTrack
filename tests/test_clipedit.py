import numpy as np
import pytest
import soundfile as sf

from tunetrack import api
from tunetrack.model import Clip, Note

SR = 48000


def _proj(tmp_path, tempo=120):
    api.project_new("E", folder=str(tmp_path / "e"), tempo=tempo)
    return api.load()


def _midi(tmp_path):
    _proj(tmp_path)
    api.track_add("A", "synth:pluck")
    api.track_add("B", "synth:pluck")
    api.track_add("C", kind="audio")
    with api._Edit(None) as p:
        a = p.track("A")
        a.clips.append(Clip(id="m1", start=0, length=4, notes=[Note(60, 0, 1), Note(62, 1, 1), Note(64, 2, 1)],
                            cc={"1": [[0.5, 10], [2.5, 90]]}))
        a.clips.append(Clip(id="m2", start=4, length=4, notes=[Note(65, 0, 1), Note(67, 3.5, 2), Note(69, 5, 1)]))


def _wav(path, secs=4.0, bursts=()):
    x = np.zeros(int(secs * SR), dtype=np.float32)
    rng = np.random.default_rng(7)
    n = int(0.03 * SR)
    env = np.exp(-np.arange(n) / (0.006 * SR)).astype(np.float32)
    for t in bursts:
        i = int(round(t * SR))
        x[i:i + n] += 0.5 * env * rng.uniform(-1, 1, n).astype(np.float32)
    sf.write(str(path), x, SR)
    return path


def _audio(tmp_path, bursts=(), at=0):
    _proj(tmp_path)
    api.track_add("Gtr", kind="audio")
    f = _wav(tmp_path / "in.wav", bursts=bursts)
    return api.audio_import("Gtr", str(f), at=at)["clip"]


# ---- punch ------------------------------------------------------------------------------------------------------

def test_punch_set_clear_and_roundtrip(tmp_path):
    _proj(tmp_path)
    info = api.project_set(punch="2:1-4:1")
    assert info["punch"] == {"start": "2:1", "end": "4:1"}
    assert api.load().punch == {"start": 4.0, "end": 12.0}
    api.project_set(punch={"start": 2, "end": 6})
    assert api.load().punch == {"start": 2.0, "end": 6.0}
    with pytest.raises(ValueError):
        api.project_set(punch="5:1-2:1")
    api.project_set(punch="off")
    assert api.load().punch is None
    assert "punch" not in api.load().to_json()


# ---- lists, move, rows ------------------------------------------------------------------------------------------

def test_list_ops_are_one_undo_step(tmp_path):
    _midi(tmp_path)
    out = api.clip_edit(["m1", "m2"], "mute")
    assert out["clips"] == ["m1", "m2"] and out["created"] == [] and out["removed"] == []
    assert all(c.muted for c in api.load().track("A").clips)
    api.undo()
    assert not any(c.muted for c in api.load().track("A").clips)
    out = api.clip_edit(["m1", "m2"], "split", at=2)  # only m1 holds beat 2
    assert out["clips"] == ["m1"] and len(out["created"]) == 1
    with pytest.raises(ValueError):
        api.clip_edit(["m1", "m2"], "split", at=100)


def test_move_by_and_rows(tmp_path):
    _midi(tmp_path)
    api.clip_edit(["m1", "m2"], "move", by=2, rows=1)
    p = api.load()
    assert [c.start for c in sorted(p.track("B").clips, key=lambda c: c.start)] == [2, 6]
    assert not p.track("A").clips
    api.clip_edit("m1", "move", by=-10, rows=-5)  # clamped to beat 0 and the first track
    p = api.load()
    assert p.clip("m1")[0].name == "A" and p.clip("m1")[1].start == 0
    with pytest.raises(ValueError):
        api.clip_edit("m1", "move", rows=2)  # a MIDI clip on the audio track
    out = api.clip_edit(["m1"], "copy", by=8)
    assert api.load().clip(out["created"][0])[1].start == 8


def test_rows_skip_the_buses(tmp_path):
    """The Desk shows the buses under every other track, so a clip dragged one lane down goes to the next track."""
    _proj(tmp_path)
    api.track_add("Hall", kind="bus")
    api.track_add("A", "synth:pluck")
    api.track_add("Echo", kind="bus")
    api.track_add("B", "synth:pluck")
    with api._Edit(None) as p:
        p.track("A").clips.append(Clip(id="m1", start=0, length=4, notes=[Note(60, 0, 1)]))
    api.clip_edit("m1", "move", rows=1)
    assert api.load().clip("m1")[0].name == "B"
    api.clip_edit("m1", "move", rows=-9)  # stops at the first track, not at the bus above it
    assert api.load().clip("m1")[0].name == "A"


# ---- trim -------------------------------------------------------------------------------------------------------

def test_trim_audio_offset_and_clamp(tmp_path):
    cid = _audio(tmp_path, at=4)
    end = api.load().clip(cid)[1].end
    api.clip_edit(cid, "trim", at=5)
    c = api.load().clip(cid)[1]
    assert c.start == 5 and c.offset == pytest.approx(0.5) and c.end == pytest.approx(end)
    out = api.clip_edit(cid, "trim", at=1)
    c = api.load().clip(cid)[1]
    assert out["clamped"] and c.start == pytest.approx(4) and c.offset == pytest.approx(0)
    assert c.end == pytest.approx(end)
    with pytest.raises(ValueError):
        api.clip_edit(cid, "trim", at=end)


def test_trim_midi_shifts_and_drops_notes(tmp_path):
    _midi(tmp_path)
    api.clip_edit("m1", "trim", at=1)
    c = api.load().clip("m1")[1]
    assert (c.start, c.length) == (1, 3)
    assert [(n.pitch, n.start) for n in c.notes] == [(62, 0), (64, 1)]
    assert c.cc["1"] == [[1.5, 90]]
    api.clip_edit("m1", "trim", at=0)
    c = api.load().clip("m1")[1]
    assert [(n.pitch, n.start) for n in c.notes] == [(62, 1), (64, 2)] and c.length == 4


# ---- glue -------------------------------------------------------------------------------------------------------

def test_glue_midi(tmp_path):
    _midi(tmp_path)
    out = api.clip_edit("m1", "glue")
    assert out["clip"] == "m1" and out["removed"] == ["m2"]
    c = api.load().clip("m1")[1]
    assert c.length == 8
    got = [(n.pitch, n.start, n.dur) for n in c.notes]
    assert (65, 4, 1) in got and (67, 7.5, 0.5) in got and all(n.pitch != 69 for n in c.notes)


def test_glue_audio_after_split_and_refused_with_a_gap(tmp_path):
    cid = _audio(tmp_path)
    length = api.load().clip(cid)[1].length
    right = api.clip_edit(cid, "split", at=2)["created"]
    out = api.clip_edit([cid, right], "glue")
    c = api.load().clip(cid)[1]
    assert out["removed"] == [right] and c.length == pytest.approx(length) and len(api.load().track("Gtr").clips) == 1
    right = api.clip_edit(cid, "split", at=2)["created"]
    api.clip_edit(right, "move", by=1)
    with pytest.raises(ValueError, match="cut from one recording"):
        api.clip_edit([cid, right], "glue")


# ---- quantize ---------------------------------------------------------------------------------------------------

def test_quantize_midi_to_the_song_grid(tmp_path):
    _proj(tmp_path)
    api.track_add("A", "synth:pluck")
    with api._Edit(None) as p:
        p.track("A").clips.append(Clip(id="q", start=0.5, length=4,
                                       notes=[Note(60, 0.1, 1), Note(62, 0.55, 1), Note(64, 1.3, 1)]))
    out = api.clip_edit("q", "quantize", grid=0.5, swing=0.3)
    assert out["moved"] == 3
    c = api.load().clip("q")[1]
    # absolute 0.6 -> step 1 (odd: swung by 0.3*0.5/3 = 0.05) = 0.55; 1.05 -> 1.0; 1.8 -> 2.0
    assert [round(n.start, 6) for n in c.notes] == [0.05, 0.5, 1.5]
    with api._Edit(None) as p:
        p.clip("q")[1].notes = [Note(60, 0.1, 1), Note(62, 0.7, 1)]
    api.clip_edit("q", "quantize", grid=0.5, strength=0.5, notes=[1])
    c = api.load().clip("q")[1]
    assert [round(n.start, 6) for n in c.notes] == [0.1, 0.6]  # 1.2 -> halfway to 1.0


# ---- audio hits -------------------------------------------------------------------------------------------------

BURSTS = [0.515, 1.012, 1.53, 2.26]  # seconds at 120 bpm: beats 1.03, 2.024, 3.06, 4.52


def test_slice_at_hits(tmp_path):
    cid = _audio(tmp_path, bursts=BURSTS)
    out = api.clip_edit(cid, "slice")
    assert out["hits"] == 4 and len(out["created"]) == 4
    clips = sorted(api.load().track("Gtr").clips, key=lambda c: c.start)
    for c, t in zip(clips[1:], BURSTS):
        assert c.offset == pytest.approx(t, abs=0.001)
        assert c.start == pytest.approx(t * 2, abs=0.002)


def _hits_heard(p, t, secs=3.0):
    from tunetrack import clipedit, engine
    y = engine.audio_track_input(p, t, int(secs * SR)).mean(axis=0)
    return [n / SR for n in clipedit._onsets(y, SR, 0.5)]


def test_audio_quantize_moves_hit_markers_without_cutting(tmp_path):
    cid = _audio(tmp_path, bursts=BURSTS)
    out = api.clip_edit(cid, "quantize", grid=0.25)
    assert out["clip"] == cid and out["hits"] == 4 and out["markers"] == 4 and "created" not in out
    p = api.load()
    t, c = p.clip(cid)
    assert len(t.clips) == 1 and c.start == 0 and c.length == pytest.approx(8)
    assert [s for s, _ in c.warp] == pytest.approx(BURSTS, abs=0.001)
    assert [b for _, b in c.warp] == pytest.approx([1, 2, 3, 4.5])
    heard = _hits_heard(p, t)
    assert heard == pytest.approx([0.5, 1.0, 1.5, 2.25], abs=0.0015)  # each hit lands on its grid line
    again = api.clip_edit(cid, "quantize", grid=0.25)  # the markers it has are used, nothing new found
    assert again["markers"] == 4 and again["moved"] == 0


def test_quantize_strength_and_a_late_first_hit_moves_the_clip(tmp_path):
    cid = _audio(tmp_path, bursts=[0.04, 0.53, 1.02])  # first hit 40 ms after the clip's start
    api.clip_edit(cid, "quantize", grid=1, strength=1)
    c = api.load().clip(cid)[1]
    assert c.start == 0 and c.offset == pytest.approx(0.04, abs=0.001)  # the 40 ms before it are left out
    assert c.length == pytest.approx(8)  # the end stays put
    assert [b for _, b in c.warp] == pytest.approx([1, 2])
    cid2 = _audio(tmp_path / "x", bursts=BURSTS)
    api.clip_edit(cid2, "quantize", grid=0.25, strength=0.5)
    c = api.load().clip(cid2)[1]
    assert [b for _, b in c.warp] == pytest.approx([1.015, 2.012, 3.03, 4.51], abs=0.002)  # halfway


def test_warp_markers_survive_split_trim_resize_and_glue(tmp_path):
    from tunetrack import warp
    cid = _audio(tmp_path, bursts=BURSTS)
    api.clip_edit(cid, "quantize", grid=0.5)
    p = api.load()
    c0 = Clip.from_json(p.clip(cid)[1].to_json())
    where = lambda b: warp.src_at(p, c0, b - c0.start)  # noqa: E731 - file second heard at a song beat
    probe = [0.3, 1.2, 1.9, 2.6, 3.4, 4.1, 5.0, 7.5]
    out = api.clip_edit(cid, "split", at=2.5)
    p = api.load()
    for cl in p.track("Gtr").clips:
        for b in probe:
            if cl.start <= b <= cl.end:
                assert warp.src_at(p, cl, b - cl.start) == pytest.approx(where(b), abs=1e-6)
    api.clip_edit([cid, out["created"]], "glue")
    p = api.load()
    t, c = p.clip(cid)
    assert len(t.clips) == 1 and c.length == pytest.approx(8)
    for b in probe:
        assert warp.src_at(p, c, b) == pytest.approx(where(b), abs=1e-6)
    api.clip_edit(cid, "trim", at=1.5)
    api.clip_edit(cid, "resize", length=2)  # ends at 3.5, inside a stretched piece: pinned there
    p = api.load()
    c = p.clip(cid)[1]
    for b in (1.6, 2.2, 3.0, 3.49):
        assert warp.src_at(p, c, b - c.start) == pytest.approx(where(b), abs=1e-6)
    api.clip_edit(cid, "trim", at=0)  # back out to the start: the audio after the old edge is as it was
    p = api.load()
    c = p.clip(cid)[1]
    for b in (1.5, 1.6, 2.2, 3.0):
        assert warp.src_at(p, c, b - c.start) == pytest.approx(where(b), abs=1e-6)


def test_warp_op_sets_finds_and_clears_markers(tmp_path):
    cid = _audio(tmp_path, bursts=BURSTS)
    assert api.clip_edit(cid, "warp", markers="hits")["markers"] == 4
    c = api.load().clip(cid)[1]
    assert [b for _, b in c.warp] == pytest.approx([1.03, 2.024, 3.06, 4.52], abs=0.003)  # where they play now
    # out of order, outside the clip, crossing the one before: left out
    r = api.clip_edit(cid, "warp", markers=[[1.0, 2.2], [0.5, 1.0], [0.6, 0.9], [3.0, 20]])
    assert r["markers"] == 2
    assert api.load().clip(cid)[1].warp == [[0.6, 0.9], [1.0, 2.2]]
    api.clip_edit(cid, "warp", markers=[])
    assert "warp" not in api.load().clip(cid)[1].to_json()


def test_warped_clip_follows_a_new_own_tempo(tmp_path):
    cid = _audio(tmp_path, bursts=BURSTS)
    api.clip_edit(cid, "warp", markers=[[1.0, 2.5]])
    api.clip_edit(cid, "stretch", bpm=120)  # follows the tempo now, at the tempo it is: nothing moves
    c = api.load().clip(cid)[1]
    assert c.warp == [[1.0, pytest.approx(2.5)]]
    api.clip_edit(cid, "stretch", bpm=60)  # played at 60: half as long in a 120 song
    c = api.load().clip(cid)[1]
    assert c.length == pytest.approx(4) and c.warp[0][1] == pytest.approx(1.25)


# ---- fade / gain ------------------------------------------------------------------------------------------------

def test_fade_and_gain_clamp(tmp_path):
    cid = _audio(tmp_path)  # 4 s
    out = api.clip_edit(cid, "fade", fade_in=3, fade_out=3)
    assert out["fade_in"] == 3 and out["fade_out"] == pytest.approx(1) and out["clamped"]
    api.clip_edit(cid, "fade", fade_in=-1)
    assert api.load().clip(cid)[1].fade_in == 0
    assert api.clip_edit(cid, "gain", gain_db=40)["gain_db"] == 24
    assert api.clip_edit(cid, "gain", gain_db=-90)["gain_db"] == -60
    api.track_add("Keys", "synth:pluck")
    with api._Edit(None) as p:
        p.track("Keys").clips.append(Clip(id="k", start=0, length=4))
    with pytest.raises(ValueError, match="fades are for audio"):
        api.clip_edit("k", "fade", fade_in=1)


def test_agent_tool_quantize_unwarp_and_fade_pair(tmp_path):
    from tunetrack import mcp_server
    cid = _audio(tmp_path, bursts=BURSTS)
    fn = getattr(mcp_server.clip_edit, "fn", mcp_server.clip_edit)
    assert fn(cid, "quantize", grid=0.25)["markers"] == 4
    assert fn(cid, "quantize_hits", grid=0.25)["moved"] == 0  # the old name still means it
    fn(cid, "unwarp")
    assert api.load().clip(cid)[1].warp == []
    fn(cid, "fade", fade=[0.002, None])
    c = api.load().clip(cid)[1]
    assert c.fade_in == pytest.approx(0.002) and c.fade_out == 0


def test_moving_one_marker_stretches_only_its_neighbours_again(tmp_path, monkeypatch):
    from tunetrack import engine
    cid = _audio(tmp_path, bursts=BURSTS)
    api.clip_edit(cid, "quantize", grid=0.25)
    p = api.load()
    t, c = p.clip(cid)
    engine.audio_track_input(p, t, 4 * SR)
    calls = []
    real = engine._rubberband
    monkeypatch.setattr(engine, "_rubberband", lambda *a, **k: calls.append(1) or real(*a, **k))
    c.warp[1][1] += 0.1  # the second marker: the pieces before and after it change
    engine.audio_track_input(p, t, 4 * SR)
    assert len(calls) == 2
