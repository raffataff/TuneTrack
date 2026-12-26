"""balance(): parts are measured where they play and their faders set so each sits where asked against the lead."""
import asyncio

import pytest

from tunetrack import api, balance, listening, mcp_server, roles


@pytest.fixture
def song(tmp_path):
    api.project_new("Balance", folder=str(tmp_path / "song"), tempo=120, key="C major", brief={"genre": "house"})
    api.track_add("Tune", "synth:lead", role="lead", volume_db=-20)
    api.write("Tune", "C5:h E5 | G5:h E5 | C5:h E5 | G5:h E5")
    api.track_add("Bass", "synth:sub_bass", role="bass", volume_db=0)
    api.write("Bass", "C2:h C2 | G2:h G2 | C2:h C2 | G2:h G2")
    api.track_add("Pad", "synth:pad", role="pad", volume_db=-3)
    api.write("Pad", "(C4 E4 G4):w | (G3 B3 D4):w | (C4 E4 G4):w | (G3 B3 D4):w")
    api.automation("Pad", "volume_db", [["1:1", -12], ["3:1", 0]])
    yield tmp_path / "song"
    api.set_default_project(None)


def faders():
    return {t.name: t.volume_db for t in api.load().tracks}


def test_parts_land_where_asked_and_a_curve_keeps_its_shape(song):
    r = api.balance({"Bass": -4, "Pad": "behind"})
    assert r["applied"] and {n: x["now"] for n, x in r["parts"].items()} == pytest.approx(
        {"Tune": 0, "Bass": -4, "Pad": -9}, abs=0.3)
    fresh = api.balance({"Bass": -4, "Pad": -9}, apply=False)["parts"]  # measured again from the saved faders
    assert {n: x["was"] for n, x in fresh.items()} == pytest.approx({"Tune": 0, "Bass": -4, "Pad": -9}, abs=0.4)
    pad = api.load().track("Pad")
    (_, a), (_, b) = pad.automation["volume_db"]
    assert b - a == pytest.approx(12) and a + 12 == pytest.approx(pad.volume_db + 3, abs=0.01)


def test_roles_place_what_is_not_named(song):
    r = api.balance()
    assert {n: x["as"] for n, x in r["parts"].items()} == {"Tune": "lead", "Bass": "bass", "Pad": "pad"}
    assert {n: x["now"] for n, x in r["parts"].items()} == pytest.approx({"Tune": 0, "Bass": -5, "Pad": -8}, abs=0.3)


def test_the_old_mix_comes_back(song):
    old, curve = faders(), api.load().track("Pad").automation["volume_db"]
    api.balance()
    assert faders() != old
    api.undo()
    assert faders() == old and not api.mix_scene()["scenes"]
    r = api.balance()
    assert 'mix_scene("recall", "H"' in r["old_mix"]
    api.mix_scene("recall", "H", what=["levels"])
    assert faders() == old
    assert [v for _, v in api.load().track("Pad").automation["volume_db"]] == pytest.approx([v for _, v in curve], abs=0.01)
    api.balance({"Bass": "far"})
    assert [s["slot"] for s in api.mix_scene()["scenes"]] == ["H"]  # its own slot again, never the user's


def test_stored_mixes_are_never_overwritten(song):
    for s in "ABCDEFGH":
        api.mix_scene("save", s, f"mine {s}")
    r = api.balance()
    assert r["applied"] and r["old_mix"].startswith("undo()")
    assert [s["name"] for s in api.mix_scene()["scenes"]] == [f"mine {s}" for s in "ABCDEFGH"]


def test_keep_moves_only_the_parts_named_and_apply_false_moves_nothing(song):
    old = faders()
    assert api.balance({"Bass": -6}, rest="keep", apply=False)["applied"] is False and faders() == old
    r = api.balance({"Bass": -6}, rest="keep")
    assert r["parts"]["Bass"]["now"] == pytest.approx(-6, abs=0.3)
    assert {n: v for n, v in faders().items() if n != "Bass"} == {n: v for n, v in old.items() if n != "Bass"}
    with pytest.raises(ValueError, match="needs levels"):
        api.balance(rest="keep")


def test_a_split_kit_moves_as_one_and_a_piece_can_be_placed(song):
    api.track_add("Drums", "kit:deep-house", role="drums")
    api.add_notes("Drums", [[36, b, 0.5, 100] for b in range(16)] + [[38, b, 0.5, 100] for b in range(1, 16, 2)])
    pieces = {n: v for n, v in faders().items() if n.startswith("Drums ") and n != "Drums Bus"}
    assert pieces
    r = api.balance()
    assert r["parts"]["Drums"]["as"] == "drums" and r["parts"]["Drums"]["now"] == pytest.approx(-2, abs=0.3)
    now = faders()
    assert {n: now[n] for n in pieces} == pieces  # the kit's own balance is kept: its bus moved
    r = api.balance({"Drums": -2, "Drums Snare": -10})
    assert r["parts"]["Drums"]["now"] == pytest.approx(-2, abs=0.4)
    assert r["parts"]["Drums Snare"]["now"] == pytest.approx(-10, abs=0.4)


def test_muted_parts_and_parts_outside_the_range_are_left(song):
    api.track_add("Bell", "synth:bell")
    api.write("Bell", "C6:q", at="4:1")
    api.track_update("Pad", mute=True)
    old = faders()
    r = api.balance(start="1:1", end="3:1")
    assert set(r["not_playing"]) == {"Pad", "Bell"} and {"Tune", "Bass"} == set(r["parts"])
    assert faders()["Pad"] == old["Pad"] and faders()["Bell"] == old["Bell"]


def test_a_solo_does_not_change_the_balance_and_stays_on(song):
    api.track_update("Bass", solo=True)
    assert set(api.balance()["parts"]) == {"Tune", "Bass", "Pad"}
    assert api.load().track("Bass").solo


def test_a_change_made_meanwhile_is_not_overwritten(song, monkeypatch):
    real = balance.work_out

    def slow(*a):
        out = real(*a)
        api.track_update("Bass", volume_db=-1)
        return out
    monkeypatch.setattr(balance, "work_out", slow)
    with pytest.raises(api.ConflictError):
        api.balance()
    assert faders()["Bass"] == -1 and faders()["Tune"] == -20


def test_a_guessed_lead_is_not_pushed_to_the_front(song):
    api.track_update("Tune", role="synth", name="Line")
    p = api.load()
    assert listening.find_leads(p)[1] != "named"
    r = api.balance()
    assert r["parts"]["Line"]["as"] == "part" and "levels=" in r["notes"][0]


def test_places(song):
    assert [balance.place(v) for v in ("front", "Behind", "-6 dB", "-3", -7)] == [0, -9, -6, -3, -7]
    for bad in ("loud", 30, True, None):
        with pytest.raises(ValueError):
            balance.place(bad)
    with pytest.raises(KeyError):
        api.balance({"Nobody": -3})


def test_the_mix_seat_has_it_and_the_reviewer_does_not(song):
    assert [s for s in roles.ORDER if "balance" in roles.get(s).tools] == ["mix"]
    tool = next(t for t in asyncio.run(mcp_server.mcp.list_tools()) if t.name == "balance")
    assert not (tool.annotations and tool.annotations.read_only_hint)
