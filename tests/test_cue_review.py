import json
import os
import subprocess
import sys

import pytest

from tunetrack import api, config, mcp_server, roles
from tunetrack.model import Clip, Note, Project, Track


@pytest.fixture
def cue(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "HOME", tmp_path / "library")
    monkeypatch.setattr(api, "_default_project", None)
    notes = [Note(60, 0, 1, 50), Note(60, 1, 0.8, 70), Note(62, 2, 1.1, 80), Note(64, 3, 1, 90)]
    clip = Clip("c1", notes=notes, cc={"11": [[0, 40], [1, 60], [2, 55]], "64": [[0, 127], [1, 0], [3, 127]]})
    track = Track("t1", "Flute", role="flute", clips=[clip])
    p = Project("Forest", path=tmp_path / "forest", brief={"game": "Valley"}, tempo_changes=[[2, 60]], tracks=[track])
    p.save()
    return p


def test_catalog_round_trip_through_tools(cue):
    path = str(cue.path)
    saved = mcp_server.cue_catalog(action="save", project=path, theme="Home")
    assert saved["signature"]["opening_intervals"] == [0, 2, 2]
    assert saved["compared_cues"] == 0
    match = api.cue_catalog(soundtrack="VALLEY", theme="home", plan={"key": "C ionian", "palette": ["Flute"],
                            "tempo": 150})["closest"][0]
    assert match["shared"] == ["key", "palette"] and match["different"] == ["tempo"]
    assert match["related_theme"] and match["compared"] == 3
    take = cue.path / "takes" / "tk1"
    cue.path = take
    cue.tempo = 160
    cue.save()
    assert api.cue_catalog(action="check", project=str(take))["signature"]["tempo"] == 160
    assert api.cue_catalog(action="save", project=str(take))["signature"]["tempo"] == 120
    entries = api.cue_catalog("list", "valley")["cues"]
    assert len(entries) == 1 and entries[0]["theme"] == "home"
    assert api.cue_catalog("list", "another game")["cues"] == []
    out = subprocess.check_output([sys.executable, "-m", "tunetrack.cli", "call", "cue_catalog",
                                   json.dumps({"action": "list", "soundtrack": "Valley"})],
                                  env={**os.environ, "TUNETRACK_HOME": str(config.HOME)})
    assert json.loads(out)["cues"][0]["cue"] == "forest"


def test_phrasing_tempo_mutes_controllers_and_deltas(cue):
    t = cue.tracks[0]
    t.clips.append(Clip("muted", muted=True, notes=[Note(60, 1, 1)]))
    t.clips[0].notes.append(Note(60, 4, 1))  # hidden beyond clip
    cue.save()
    row = mcp_server.phrasing_report(project=str(cue.path))["tracks"][0]
    assert row["notes"] == 4 and row["velocity_span"] == 40
    assert row["restrikes"] == 1 and row["mean_gap_ms"] == row["mean_overlap_ms"] == 100
    assert row["examples"]["gap"][0]["at"] == "1:3"
    assert row["cc11_movement"] == 25 and row["pedal_presses"] == 2
    span = api.phrasing_report(start=1, end=3, project=str(cue.path))["tracks"][0]
    assert span["notes"] == 2 and span["pedal_presses"] == 0 and span["cc11_movement"] == 25
    cue.path = cue.path / "takes" / "tk1"
    t.name = "Flute take"
    t.clips[0].notes[1].dur = 1
    cue.save()
    take = api.phrasing_report(project=str(cue.path), tracks=["Flute take"], compare="session")
    assert take["tracks"][0]["delta"]["gaps"] == -1 and take["tracks"][0]["delta"]["touching"] == 1
    reverse = api.phrasing_report(project=str(cue.path.parent.parent), compare="tk1")
    assert reverse["tracks"][0]["delta"]["gaps"] == 1
    assert "phrasing_report" in roles.tools_for("arranger") and "cue_catalog" in roles.tools_for("producer")


def test_chords_and_percussion(cue):
    cue.tracks[0].clips = [Clip("c1", notes=[Note(pitch, at, 1) for at, pitches in
                           [(0, [48, 52, 55]), (1, [48, 53, 57])] for pitch in pitches])]
    cue.tracks.append(Track("t2", "Drums", clips=cue.tracks[0].clips))
    cue.save()
    chord, drums = api.phrasing_report(project=str(cue.path))["tracks"]
    assert chord["touching"] == chord["restrikes"] == 1
    assert drums["notes"] == 6 and not drums["line_measured"] and drums["restrikes"] == 0
