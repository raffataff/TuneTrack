"""A MODO DRUM kit split over its outputs: the kit's routing (no plugin), the tracks it makes, mute and solo, and
(where MODO DRUM and the engine are installed) each piece rendered on its own output, live the same as offline."""
import json
import shutil
from pathlib import Path

import numpy as np
import pytest

from tunetrack import api, config, engine, live, modo, plugins

from test_modo import _default_state, _tree


def _kit_state(project_kids) -> bytes:
    """A MODO state whose PROJECT holds these children (the shape MODO saves)."""
    state = _default_state()
    xml, m, comp, tree, tail, rest = modo._unpack(state)
    kids = [_tree("PROJECT", [("drumModelId", "Studio")], project_kids) if k[0] == "PROJECT" else k for k in tree[2]]
    return modo._pack(xml, m, comp, (tree[0], tree[1], kids), tail, rest)


def _slot(tag, out="0"):
    return _tree(tag, [("isEnabled", "1")], [_tree("ELEMENT", [("referencedElementId", "x")]),
                                             _tree("MIXER_CHANNEL", [("gain", "1"), ("outputIndex", out)])])


STANDARD = {g: i + 1 for i, g in enumerate(modo.SPLIT_GROUPS)}


def test_each_group_goes_to_its_output():
    state = _kit_state([_tree("MIXER_CHANNEL", [("outputIndex", "0")]),
                        _tree("OVERHEAD_BUS", (), [_tree("MIXER_CHANNEL", [("outputIndex", "0")])]),
                        _tree("ROOM_BUS", (), [_tree("MIXER_CHANNEL", [("outputIndex", "0")])]),
                        _tree("FX_BUS_LIST", (), [_tree("MIXER_CHANNEL", [("outputIndex", "0")])]),
                        _tree("BUS_LIST"),
                        _slot("Slot8RightKick"), _slot("Slot11LeftKick"), _slot("Slot14Snare"), _slot("Slot15HiHat"),
                        _slot("Slot18Tom2"), _slot("Slot19FloorTom0"), _slot("Slot6Ride"), _slot("Slot2Cymbal"),
                        _slot("SlotClap"), _slot("SlotCowbell")])
    routed, notes = modo.route_state(state, STANDARD)
    got = modo.routing(routed)
    out = lambda g: str(modo.OUT_BASE + STANDARD[g])  # noqa: E731
    assert got["Slot8RightKick"] == got["Slot11LeftKick"] == out("Kick")
    assert got["Slot14Snare"] == out("Snare") and got["Slot15HiHat"] == out("Hat")
    assert got["Slot18Tom2"] == got["Slot19FloorTom0"] == out("Toms")
    assert got["Slot6Ride"] == got["Slot2Cymbal"] == out("Cymbals")
    assert got["OVERHEAD_BUS"] == out("OH") and got["ROOM_BUS"] == out("Room")
    assert got["SlotClap"] == got["SlotCowbell"] == out("Perc")
    assert got["FX_BUS_LIST"] == "0"  # the kit's FX returns stay on the main output
    assert notes == []
    # routing again changes nothing (a state saved from the plugin's window keeps its file)
    assert modo.routing(modo.route_state(routed, STANDARD)[0]) == got
    # the rest of the state is untouched
    assert modo._unpack(routed)[3][2][1:] == modo._unpack(state)[3][2][1:]


def test_a_group_bus_goes_out_instead_of_its_pieces():
    state = _kit_state([_tree("BUS_LIST", (), [_tree("NODE", [("nodeIndex", "0")], [_tree("MIXER_CHANNEL", [("outputIndex", "0")])]),
                                               _tree("NODE", [("nodeIndex", "1")], [_tree("MIXER_CHANNEL", [("outputIndex", "0")])])]),
                        _slot("Slot18Tom2", "1"), _slot("Slot23Tom1", "1"),
                        _slot("Slot2Cymbal", "2"), _slot("Slot6Ride", "2"), _slot("Slot15HiHat", "2"),
                        _slot("Slot14Snare")])
    routed, notes = modo.route_state(state, STANDARD)
    got = modo.routing(routed)
    assert got["Slot18Tom2"] == "1" and got["Slot2Cymbal"] == "2"  # the pieces keep their group bus
    assert got["BUS1"] == str(modo.OUT_BASE + STANDARD["Toms"])
    assert got["BUS2"] == str(modo.OUT_BASE + STANDARD["Cymbals"])  # two cymbals outvote the hat
    assert got["Slot14Snare"] == str(modo.OUT_BASE + STANDARD["Snare"])
    assert len(notes) == 1 and notes[0].startswith("Hat shares the Cymbals output")


@pytest.fixture
def kit(tmp_path):
    plugins.save_patch({"id": "modo-test-kit", "name": "Test Kit", "plugin": "MODO DRUM", "kind": "instrument",
                        "tags": ["modo drum"], "role": "drums"})
    api.project_new("Split", folder=str(tmp_path / "song"), tempo=120)
    return tmp_path


def _names(p):
    return [(t.name, t.kind, t.output) for t in p.tracks]


def test_a_modo_kit_is_split_by_default(kit):
    res = api.track_add("Drums", "patch:modo-test-kit", role="drums")
    assert res["made"][0] == "Drums Bus" and len(res["made"]) == 9
    p = api.load()
    by = {t.name: t for t in p.tracks}
    assert [t.name for t in p.tracks] == ["Drums"] + [f"Drums {g}" for g in modo.SPLIT_GROUPS] + ["Drums Bus"]
    bus = by["Drums Bus"]
    assert bus.kind == "bus" and by["Drums"].output == bus.id
    for i, g in enumerate(modo.SPLIT_GROUPS):
        o = by[f"Drums {g}"]
        assert o.kind == "output" and o.output == bus.id and o.feed == {"track": by["Drums"].id, "bus": i + 1, "group": g}
    # it survives a save and a load
    assert api.load().to_json()["tracks"][1]["feed"]["group"] == "Kick"
    # not split on request, and nothing but a kit splits
    assert "made" not in api.track_add("Plain", "patch:modo-test-kit", split=False)
    assert "made" not in api.track_add("Pad", "synth:pad")
    with pytest.raises(ValueError):
        api.track_add("Out", kind="output")


def test_split_and_unsplit_later(kit):
    api.track_add("Drums", "patch:modo-test-kit", split=False)
    assert len(api.load().tracks) == 1
    assert len(api.track_update("Drums", split=True)["made"]) == 9
    assert "already split" in api.track_update("Drums", split=True)["notes"][0]
    api.track_update("Drums", split=False)
    assert [t.name for t in api.load().tracks] == ["Drums", "Drums Bus"]
    api.track_update("Drums", split=True)
    assert len(api.load().tracks) == 10  # the bus is used again, not made twice
    # another MODO kit keeps the split; another instrument takes it away
    api.track_update("Drums", instrument="patch:modo-test-kit")
    assert len(api.load().tracks) == 10
    # a built-in kit has the same pieces but no mics, and a clap; what both have keeps its mix
    api.track_update("Drums Snare", volume_db=-3)
    res = api.track_update("Drums", instrument="kit:909")
    assert "added Drums Clap, removed Drums OH, Drums Room" in res["notes"][0]
    assert api.load().track("Drums Snare").volume_db == -3 and len(api.load().tracks) == 9
    api.track_update("Drums", instrument="patch:modo-test-kit")
    assert len(api.load().tracks) == 10 and api.load().track("Drums OH").feed["group"] == "OH"
    res = api.track_update("Drums", instrument="synth:lead")
    assert "removed the kit's output tracks" in res["notes"][0]
    assert [t.kind for t in api.load().tracks] == ["midi", "bus"]
    with pytest.raises(ValueError):
        api.track_update("Drums", split=True)


def test_removing_the_kit_removes_its_outputs(kit):
    api.track_add("Drums", "patch:modo-test-kit")
    res = api.track_remove("Drums")
    assert len(res["also_removed"]) == 8
    assert [t.name for t in api.load().tracks] == ["Drums Bus"]


def test_outputs_mute_and_solo_with_their_kit(kit):
    api.track_add("Drums", "patch:modo-test-kit")
    api.track_add("Bass", "synth:analog_bass")
    p = api.load()
    ids = {t.name: t.id for t in p.tracks}
    outs = {ids[f"Drums {g}"] for g in modo.SPLIT_GROUPS}
    assert outs <= engine.soloed_sources(p)
    api.track_update("Drums", solo=True)
    assert engine.soloed_sources(api.load()) == outs | {ids["Drums"]}
    api.track_update("Drums", solo=False)
    api.track_update("Drums Snare", solo=True)
    assert engine.soloed_sources(api.load()) == {ids["Drums Snare"]}
    api.track_update("Drums Snare", solo=False)
    api.track_update("Drums", mute=True)
    assert engine.soloed_sources(api.load()) == {ids["Drums"], ids["Bass"]}  # the kit's own strip: its fader mutes it


# ---- with MODO DRUM and the engine ---------------------------------------------------------------------------

REAL = config.ROOT / "library"
REAL_KIT = "modo-drum-custom-90s-rock"


def _real_registry():
    f = REAL / "plugins.json"
    if not f.exists():
        return None
    reg = json.loads(f.read_text(encoding="utf-8"))
    modo_entry = next((p for p in reg.get("plugins", []) if p["name"] == "MODO DRUM"), None)
    return reg if modo_entry and Path(modo_entry["path"]).exists() else None


needs_modo = pytest.mark.skipif(not live.engine_runs() or _real_registry() is None
                                or not (REAL / "patches" / f"{REAL_KIT}.state").exists(),
                                reason="needs the engine, MODO DRUM and its patches (the owner's machine)")


@needs_modo
def test_each_piece_plays_on_its_own_track(kit, monkeypatch):
    reg = _real_registry()
    monkeypatch.setattr(plugins, "load_registry", lambda: reg)
    for ext in ("json", "state"):
        shutil.copy(REAL / "patches" / f"{REAL_KIT}.{ext}", config.PATCH_DIR / f"{REAL_KIT}.{ext}")
    api.track_add("Drums", f"patch:{REAL_KIT}", role="drums")
    api.drums("Drums", {"kick": "x...............", "snare": "....x...........", "hat": "........x.......",
                        "tom_high": "............x...", "clap": "..............x."}, bars=1)
    p = api.load()
    r = engine.Renderer(p, backend="engine")
    report = r.run()
    assert not [w for w in report["warnings"] if "SILENT" in w or "MISSING" in w], report["warnings"]
    ids = {t.name: t.id for t in p.tracks}
    sr, beat = p.sample_rate, 0.5  # 120 bpm

    def peak(name, step):  # the loudest sample in the 16th step of a 16-step bar (a quarter beat each)
        a = r.pre[ids[name]][:, int(step * beat / 4 * sr):int((step + 2) * beat / 4 * sr)]
        return float(np.abs(a).max(initial=0))

    for name, step in (("Kick", 0), ("Snare", 4), ("Hat", 8), ("Toms", 12), ("Perc", 14)):
        assert peak(f"Drums {name}", step) > 0.01, name
    assert peak("Drums Kick", 4) < 0.2 * peak("Drums Snare", 4)  # a snare hit is not on the kick's output
    assert peak("Drums OH", 4) > 0.01  # the overheads hear the whole kit
    # live playback is the same mix
    eng = live.Engine(no_device=True)
    try:
        eng.load(p)
        out = Path(p.root) / "live.wav"
        eng.render(out, r.n)
    finally:
        eng.close()
    import soundfile as sf
    got, _ = sf.read(str(out), dtype="float32", always_2d=True)
    assert live.compare(r.master, got.T, sr)["residual_db"] < -90
    # listen() hears the pieces against what is outside the kit: not buried under their own bus or each other
    heard = api.listen()
    assert not [w for w in heard["warnings"] if "Drums" in w and ("under" in w or "fight" in w)], heard["warnings"]


def test_a_key_on_a_split_kit_is_its_kick(kit):
    api.track_add("Drums", "patch:modo-test-kit", split=False)
    api.track_add("Bass", "synth:analog_bass")
    api.fx_add("Bass", "builtin:compressor", sidechain="Drums")
    ids = lambda: {t.name: t.id for t in api.load().tracks}  # noqa: E731
    key = lambda: api.load().track("Bass").fx[0].sidechain  # noqa: E731
    assert key() == ids()["Drums"]
    assert "now key from 'Drums Kick'" in " ".join(api.track_update("Drums", split=True)["notes"])
    assert key() == ids()["Drums Kick"]  # the kit's own strip has only its FX returns
    api.track_update("Drums", split=False)
    assert key() == ids()["Drums"]  # the whole kit again
    api.track_update("Drums", split=True)
    res = api.fx_add("Bass", "builtin:compressor", sidechain="Drums")
    assert "keyed from 'Drums Kick'" in res["notes"][0] and api.load().track("Bass").fx[1].sidechain == ids()["Drums Kick"]
