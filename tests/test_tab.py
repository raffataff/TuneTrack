"""Guitar tab: fretting MIDI parts on a playable hand."""
from __future__ import annotations

from tunetrack import api, tab

STD = [40, 45, 50, 55, 59, 64]


def _pitch(n, strings=STD):
    return strings[n["s"]] + n["f"]


def test_every_note_keeps_its_pitch():
    notes = [(p, i * 0.5, 0.5) for i, p in enumerate([64, 67, 69, 71, 72, 74, 76, 79, 81])]
    r = tab.fret(notes)
    assert r["octave"] == 0 and not r["moved"] and not r["dropped"]
    got = [_pitch(n) for e in r["events"] for n in e["notes"]]
    assert got == [n[0] for n in notes]


def test_open_e_minor_chord_is_the_cowboy_shape():
    r = tab.fret([(p, 0, 4) for p in [40, 47, 52, 55, 59, 64]])
    frets = [n["f"] for n in r["events"][0]["notes"]]
    assert frets == [0, 2, 2, 0, 0, 0]


def test_c_major_scale_stays_in_one_position():
    notes = [(p, i * 0.5, 0.5) for i, p in enumerate([60, 62, 64, 65, 67, 69, 71, 72])]
    fr = [n["f"] for e in tab.fret(notes)["events"] for n in e["notes"] if n["f"] > 0]
    assert max(fr) - min(fr) <= 4  # no shifting up and down the neck for a one-octave scale


def test_chord_notes_go_on_distinct_strings_within_a_reach():
    r = tab.fret([(p, 0, 2) for p in [48, 52, 55, 60, 64]] + [(p, 2, 2) for p in [43, 47, 50, 55, 59, 67]])
    for e in r["events"]:
        assert len({n["s"] for n in e["notes"]}) == len(e["notes"])
        fr = [n["f"] for n in e["notes"] if n["f"]]
        assert max(fr) - min(fr) <= 4


def test_bass_part_moves_up_an_octave_on_guitar_but_not_on_bass():
    notes = [(p, i, 1) for i, p in enumerate([28, 33, 35, 36, 38])]  # E1..D2
    g = tab.fret(notes)
    assert g["octave"] == 1 and not g["moved"]
    b = tab.fret(notes, "bass")
    assert b["octave"] == 0 and [n["f"] for e in b["events"] for n in e["notes"]][0] == 0


def test_single_out_of_reach_notes_fold_and_are_marked():
    r = tab.fret([(p, i, 1) for i, p in enumerate([64, 65, 67, 100])])
    last = r["events"][-1]["notes"][0]
    assert last["moved"] < 0 and r["moved"] == 1


def test_capo_counts_frets_from_the_capo():
    r = tab.fret([(42, 0, 1)], capo=2)  # F#2 is the open low string with a capo on 2
    assert r["events"][0]["notes"][0] == {"s": 0, "f": 0, "p": 42, "dur": 1, "moved": 0}


def test_too_many_notes_keep_bass_and_top():
    r = tab.fret([(p, 0, 1) for p in [40, 45, 50, 52, 55, 59, 62, 64]])
    ps = [n["p"] for n in r["events"][0]["notes"]]
    assert 40 in ps and 64 in ps and r["dropped"] >= 2


def test_ascii_tab_layout():
    r = tab.fret([(64, 0, 1), (67, 1, 1), (40, 4, 4)])
    txt = tab.ascii_tab([{"name": "Lead", **r}], 4, chords=[(0, "Em")])
    lines = txt.splitlines()
    strings = [ln for ln in lines if "|" in ln and ln[0] in "EADGB"]
    assert len(strings) == 6 and strings[0].startswith("E|0") and strings[-1].startswith("E|")
    assert "Em" in txt and "Tuning: Standard E" in txt
    assert all(len(s) == len(strings[0]) for s in strings)


def test_api_guitar_tab(tmp_path):
    api.project_new("Tab Song", folder=str(tmp_path / "song"), tempo=100, key="E minor")
    api.track_add("Riff", "synth:lead")
    api.track_add("Low", "synth:analog_bass")
    api.write("Riff", "E4:q G4 A4 B4 | (E3 B3 E4):w")
    api.write("Low", "E1:h A1:h")
    api.harmony("Em", at="1:1", end="3:1")
    r = api.guitar_tab(text=True)
    assert [p["name"] for p in r["parts"]] == ["Riff", "Low"]
    assert r["parts"][1]["octave"] == 1
    assert r["parts"][0]["events"][0]["notes"][0]["p"] == 64
    assert "[Riff]" in r["text"] and "Em" in r["text"]
    c = api.guitar_tab(tracks=["Riff", "Low"], combine=True, tuning="drop_d")
    assert len(c["parts"]) == 1 and c["labels"][0] == "D"
