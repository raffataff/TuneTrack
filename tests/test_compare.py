"""compare(): what changed between two versions of a song, and what did not."""
import asyncio
import shutil

import pytest

from tunetrack import api, compare, mcp_server, roles


@pytest.fixture
def song(tmp_path):
    api.project_new("Before", folder=str(tmp_path / "before"), tempo=120, key="C major")
    api.track_add("Tune", "synth:lead", role="lead", volume_db=-8)
    api.write("Tune", "C5:h E5 | G5:h E5 | C5:h E5 | G5:h E5")
    api.track_add("Pad", "synth:pad", role="pad", volume_db=-14)
    api.write("Pad", "(C4 E4 G4):w | (G3 B3 D4):w | (C4 E4 G4):w | (G3 B3 D4):w")
    api.track_add("Bass", "synth:sub_bass", role="bass", volume_db=-10)
    api.write("Bass", "C2:h C2 | G2:h G2 | C2:h C2 | G2:h G2")
    api.markers(add=[{"at": "1:1", "name": "A"}, {"at": "3:1", "name": "B"}])
    yield tmp_path / "before"
    api.set_default_project(None)


def copy_of(song, name="after"):
    out = song.parent / name
    out.mkdir()
    shutil.copy2(song / "project.json", out)
    api.project_open(str(out))
    return out


def test_an_untouched_copy_says_nothing_moved(song):
    copy_of(song)
    r = api.compare(str(song))
    assert r["notes"] == {"identical": ["Tune", "Pad", "Bass"]} and r["edits"] == [] and r["parts_db"] == {}
    assert set(r["parts_same_level"]) == {"Tune", "Pad", "Bass"}
    assert r["mix"]["length"] == "same" and r["mix"]["brightness"].endswith("about the same")
    assert r["mix"]["tone_db"] == "same in every octave" and [s["name"] for s in r["sections"]] == ["A", "B"]
    assert not any("parts_db" in s for s in r["sections"])


def test_a_slower_softer_darker_version_of_the_same_tune(song):
    copy_of(song)
    api.project_set(tempo=100, target_lufs=-19)
    api.notes_edit("Pad", "velocity", scale=0.7)
    api.track_update("Bass", volume_db=-16)
    api.fx_add("master", {"type": "builtin", "name": "filter", "params": {"cutoff": 500}})
    r = api.compare(str(song))
    assert set(r["notes"]) == {"same_notes_played_differently", "identical"}  # nothing was rewritten
    assert list(r["notes"]["same_notes_played_differently"]) == ["Pad"]
    assert r["mix"]["length"] == "0:08 -> 0:10" and r["mix"]["loudness"] == "-16 -> -19 LUFS"
    assert r["mix"]["brightness"].endswith("darker") and all(s["brightness"].endswith("darker") for s in r["sections"])
    assert r["parts_db"]["Bass"] < -2  # 6 dB lower itself, but it was most of what it is measured against
    assert any(e.startswith("master: filter added") for e in r["edits"])


def test_a_louder_target_and_master_chain_do_not_move_the_parts(song):
    copy_of(song)
    api.project_set(target_lufs=-10)
    api.fx_add("master", {"type": "builtin", "name": "gain", "params": {"gain_db": -9}})
    assert api.compare(str(song))["parts_db"] == {}


def test_a_group_fader_moves_the_parts_inside_it(song):
    api.track_add("Band", kind="bus")
    for t in ("Pad", "Bass"):
        api.track_update(t, output="Band")
    copy_of(song)
    api.track_update("Band", volume_db=-12)
    r = api.compare(str(song))["parts_db"]
    assert r["Pad"] < -5 and r["Bass"] == pytest.approx(r["Pad"], abs=2.5) and r["Band"] < -5 and r.get("Tune", 0) >= 0


def test_a_section_reports_only_what_moved_differently_there(song):
    copy_of(song)
    api.automation("Pad", "volume_db", [["1:1", -14], ["2:4.9", -14], ["3:1", -2], ["4:4", -2]])
    r = api.compare(str(song))
    a, b = r["sections"]
    assert r["parts_db"]["Pad"] > 5 and a["parts_db"]["Pad"] == pytest.approx(0, abs=0.5)
    assert "Pad" not in b["parts_db"]  # B moved as the song did: said once
    only = api.compare(str(song), section="A")
    assert [s["name"] for s in only["sections"]] == ["A"] and "Pad" in only["parts_same_level"]


def test_an_earlier_revision_of_the_same_song(song):
    rev = api.project_info()["rev"]
    api.write("Tune", "C5:h D5", at="2:1", mode="replace")
    api.track_update("Pad", name="Strings")
    r = api.compare(rev)
    assert r["before"] == f"Before (revision {rev})"
    assert list(r["notes"]["rewritten"]) == ["Tune"] and r["notes"]["rewritten"]["Tune"].startswith("bars 2 ")
    assert "Strings" in r["notes"]["identical"]  # renamed, still the same track
    assert api.compare(f"rev {rev}", section="B")["notes"] == r["notes"]
    with pytest.raises(ValueError, match="not in its undo history"):
        api.compare(9999)
    with pytest.raises(ValueError, match="is the version it is compared with"):
        api.compare(str(song))


def test_parts_that_come_and_go(song):
    copy_of(song)
    api.track_remove("Pad")
    api.track_update("Bass", mute=True)
    api.track_add("Bell", "synth:bell")
    api.write("Bell", "C6:w | G5 | C6 | G5")
    r = api.compare(str(song))
    assert r["parts_db"]["Bass"] == "no longer heard"
    assert "Pad: track removed" in r["edits"] and any(e.startswith("Bell: new midi track") for e in r["edits"])


def test_a_silent_side_still_compares_notes_and_settings(song):
    copy_of(song)
    for t in ("Tune", "Pad", "Bass"):
        api.track_update(t, mute=True)
    r = api.compare(str(song))
    assert "after is silent" in r["sound"] and len(r["edits"]) == 3


def test_unrelated_songs_are_not_paired_by_id():
    doc = lambda *names: {"tracks": [{"id": f"t{i}", "name": n} for i, n in enumerate(names)]}  # noqa: E731
    assert compare.pair_tracks(doc("Bass", "Harp", "Horn"), doc("Oboe", "Drums", "Bass")) == {"t0": "t2"}
    assert compare.pair_tracks(doc("Bass", "Harp", "Horn"), doc("Bass", "Lyre", "Horn")) == {"t0": "t0", "t1": "t1", "t2": "t2"}


def test_effects_are_lined_up_not_compared_by_place():
    fx = lambda name, **params: {"type": "builtin", "name": name, "params": params}  # noqa: E731
    assert compare.chain_changes([fx("eq", hpf=100), fx("filter", cutoff=9000)],
                                 [fx("saturator", drive=3), fx("eq", hpf=100), fx("filter", cutoff=4000)]) == [
        "saturator added (drive 3)", "filter: cutoff 9000 -> 4000"]
    assert compare.chain_changes([fx("eq"), fx("filter")], [fx("filter")]) == ["eq removed"]


def test_who_gets_it():
    assert [s for s in roles.ORDER if "compare" in roles.get(s).tools] == ["mix", "review"]
    tool = next(t for t in asyncio.run(mcp_server.mcp.list_tools()) if t.name == "compare")
    assert tool.annotations.read_only_hint and tool.input_schema["required"] == ["before"]
