"""The built-in drum kits (drumsynth.py, drumbook.py, drumkits.py): every sound is a drum and not a tone, and any
kit can be mixed with any other."""
import re
import time

import numpy as np
import pytest
import soundfile as sf

from tunetrack import api, drumbook, drumkits, drumsynth, engine, gear, generators, harmony, live, takes
from tunetrack.model import Device

SR = drumsynth.SR
LONG = {"boom", "arena", "cinematic", "trap", "sub", "808", "gated", "roomy"}  # words of kicks that are meant to last


def hit(s, v=1.0, dials=None, variant=""):
    return np.atleast_2d(drumsynth.render(s.kind, {**s.recipe, **s.variants.get(variant, {})}, v, 0, dials or {}))


def falls(x, db):
    """Milliseconds from the loudest moment until the level stays `db` below it."""
    e = np.sqrt(np.convolve((x ** 2).mean(0), np.ones(480) / 480, "same"))
    i = int(e.argmax())
    return 1000 * (np.nonzero(e > e[i] * 10 ** (db / 20))[0][-1] - i) / SR


@pytest.fixture
def song(tmp_path, monkeypatch):
    api.project_new(f"kit-{time.time_ns()}", tempo=120)
    return api.load(None).path


def dev(track="Drums"):
    return api.load(None).track(track).instrument


# ---- the sounds --------------------------------------------------------------------------------------------------

def test_there_is_a_real_choice_of_every_piece():
    count = {}
    for s in drumbook.SOUNDS.values():
        count[s.piece] = count.get(s.piece, 0) + 1
    assert count["kick"] >= 50 and count["snare"] >= 40
    assert min(count[p] for p in ("hat", "tom", "clap")) >= 12 and len(drumbook.KITS) >= 50
    assert len({s.name for s in drumbook.SOUNDS.values() if s.piece == "kick"}) == count["kick"]


@pytest.mark.parametrize("kind", sorted(drumsynth.VOICES))
def test_every_sound_is_heard_safe_and_over_in_time(kind):
    bad = []
    for s in (s for s in drumbook.SOUNDS.values() if s.kind == kind):
        for variant in ("", *s.variants):
            x = hit(s, variant=variant)
            peak = np.abs(x).max()
            if not (np.isfinite(x).all() and .05 < peak <= .9):
                bad.append(f"{s.id} {variant} peak {peak:.2f}")
            if np.abs(x[:, -48:]).max() > .01:
                bad.append(f"{s.id} {variant} is cut off")
            if abs(x.mean()) > .01:
                bad.append(f"{s.id} {variant} sits off centre")
    assert not bad


def test_a_kick_is_a_thump_not_a_tone():
    """What was wrong with the old one: it rang. Down 20 dB within a third of a second unless it is made to last."""
    bad = []
    for s in (s for s in drumbook.SOUNDS.values() if s.piece == "kick"):
        words = set(re.findall(r"\w+", f"{s.id} {s.name} {s.family} {s.about} {' '.join(s.tags)}".lower()))
        ms = falls(hit(s), -20)
        if ms > (1300 if words & LONG else 330):
            bad.append((s.id, int(ms)))
    assert not bad


def test_loudness_is_level_across_a_piece():
    for piece in ("kick", "snare", "hat", "tom", "clap"):
        lv = {s.id: drumsynth.loudness(hit(s), s.kind) for s in drumbook.SOUNDS.values() if s.piece == piece}
        mid = float(np.median(list(lv.values())))
        assert all(abs(v - mid) < 5 for v in lv.values()), {k: round(v - mid, 1) for k, v in lv.items() if abs(v - mid) >= 5}


def test_a_soft_hit_is_duller_not_only_quieter():
    def bright(x):
        p = np.abs(np.fft.rfft(x.mean(0), 1 << 16)) ** 2
        return float((np.fft.rfftfreq(1 << 16, 1 / SR) * p).sum() / p.sum())
    for sid in ("kick-909", "kick-rock", "snare-rock", "snare-909"):
        s = drumbook.SOUNDS[sid]
        assert bright(hit(s, .35)) < bright(hit(s, 1.0)), sid


def test_the_dials_do_what_they_say():
    k = drumbook.SOUNDS["kick-909"]
    assert falls(hit(k, dials={"decay": .5}), -20) < falls(hit(k), -20) < falls(hit(k, dials={"decay": 1.8}), -20)
    t = drumbook.SOUNDS["tom-rock"]

    def pitch(x):
        p = np.abs(np.fft.rfft(x.mean(0)[4800:], 1 << 17))
        return float(np.fft.rfftfreq(1 << 17, 1 / SR)[p.argmax()])
    assert 1.7 < pitch(hit(t, dials={"tune": 12})) / pitch(hit(t)) < 2.3


def test_the_same_hit_is_the_same_file_every_time():
    s = drumbook.SOUNDS["snare-909"]
    assert np.array_equal(hit(s), hit(s))


# ---- kits --------------------------------------------------------------------------------------------------------

def test_every_kit_is_made_of_sounds_there_are():
    for k, v in drumbook.KITS.items():
        rows = {r["slot"]: r for r in drumkits.layout(k)}
        assert rows["kick"]["sound"] and rows["snare"]["sound"] or rows["clap"]["sound"], k
        assert rows["hat"]["sound"], k
        for r in rows.values():
            assert r["sound"] is None or r["sound"] in drumbook.SOUNDS
        assert v["name"] and v["about"] and v["style"]


def test_every_drum_the_step_sequencer_names_plays():
    text = drumkits.build_kit(drumbook.DEFAULT_KIT).read_text(encoding="utf-8")
    keys = {int(k) for k in re.findall(r"key=(\d+)", text)}
    assert set(generators.GM_DRUMS.values()) <= keys


def test_a_kit_is_worked_out_once(monkeypatch):
    f = drumkits.build_kit("606")
    for m in set(re.findall(r"sample=(\S+)", f.read_text(encoding="utf-8"))):
        assert (f.parent / m).is_file()
    monkeypatch.setattr(drumsynth, "render", lambda *a, **k: pytest.fail("worked out again"))
    assert drumkits.build_kit("606") == f


def test_mixing_kits(song):
    api.track_add("Drums", "kit:808", role="drums")
    api.track_update("Drums", instrument_params={"snare": "kit:909", "hat": "hat-trap", "kick.tune": -2, "cowbell": "off"})
    slots = {r["slot"]: r for r in drumkits.layout(dev().name, dev().params)}
    nine = {r["slot"]: r for r in drumkits.layout("909")}
    assert slots["snare"]["sound"] == nine["snare"]["sound"] and slots["hat"]["sound"] == "hat-trap"
    assert slots["cowbell"]["sound"] is None and slots["kick"]["dials"] == {"tune": -2.0}
    api.track_update("Drums", instrument_params={"snare": "", "kick.tune": None})
    assert dev().params == {"hat": "hat-trap", "cowbell": "off"}
    got = api.drum_kits(track="Drums")
    assert got["slots"]["hat"] == "hat-trap" and got["slots"]["cowbell"] == "off"


def test_a_wrong_setting_says_what_there_is(song):
    api.track_add("Drums", "kit:909")
    for params, says in (({"snair": "snare-909"}, "Slots"), ({"kick.tuen": 1}, "Dials"), ({"kick.tune": 40}, "-12 to 12"),
                         ({"kick": "kick-990"}, "kick-909"), ({"kick": "kit:809"}, "808")):
        with pytest.raises((KeyError, ValueError), match=says):
            api.track_update("Drums", instrument_params=params)
    with pytest.raises(KeyError, match="drum_kits"):
        api.track_add("More", "kit:nothing-like-it")
    assert dev().params == {}


def test_a_song_keeps_its_own_copy_of_a_saved_kit(song):
    api.track_add("Drums", "kit:trap")
    api.track_update("Drums", instrument_params={"snare": "snare-rock", "snare.decay": .7})
    api.drum_kits(track="Drums", save="Night Kit")
    api.track_add("Two", "kit:Night Kit")
    api.track_add("Three", {"type": "kit", "name": "rock", "params": {"snare": "kit:night-kit"}})
    assert drumkits.kits()[0]["name"] == "Night Kit" and dev("Two").label() == "kit:Night Kit"
    before = [engine._resolve_device(dev(t), api.load(None), True) for t in ("Two", "Three")]
    api.drum_delete("Night Kit")
    assert [engine._resolve_device(dev(t), api.load(None), True) for t in ("Two", "Three")] == before
    assert dev("Three").params == {"snare": "snare-rock", "snare.decay": .7}
    with pytest.raises(ValueError, match="built-in"):
        drumkits.delete("909")


def test_a_crash_follows_the_one_it_was_swapped_with():
    rows = {r["slot"]: r["sound"] for r in drumkits.layout("808", {"crash": "crash-rock"})}
    if "crash2" not in drumbook.KITS["808"]["slots"]:
        assert rows["crash2"] == "crash-rock"


# ---- in a song ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("backend", [None, "worker"])
def test_a_kit_plays_and_the_closed_hat_stops_the_open_one(song, backend):
    api.track_add("Drums", "kit:rock", role="drums", split=False)
    api.add_notes("Drums", [["C2", 0, .25, 110], ["F#2", 2, .25, 100], ["A#2", 4, 1, 100], ["A#2", 8, 1, 100], ["F#2", 8.25, .1, 100]])
    p = api.load(None)
    r = engine.Renderer(p, backend=backend)
    assert not r.run()["warnings"]
    x = r.pre[p.track("Drums").id]

    def lv(a, b):
        return float(np.sqrt((x[:, int(a * r.sr / 2):int(b * r.sr / 2)] ** 2).mean()))
    assert lv(0, .3) > .01 and lv(2, 2.1) > .001
    assert lv(9, 9.3) < .1 * lv(5, 5.3)  # half a second after it opened, choked and not


def test_one_drum_over_the_keys_is_in_tune(song):
    api.track_add("Bass", "drum:kick-808-trap")
    api.add_notes("Bass", [["A1", 0, 2, 110], ["E2", 4, 2, 110]])
    p = api.load(None)
    r = engine.Renderer(p, backend="worker")
    r.run()
    x = r.pre[p.track("Bass").id].mean(0)
    for at, want in ((0, 55.0), (4, 82.41)):
        i = int((at * .5 + .25) * r.sr)
        seg = x[i:i + int(.6 * r.sr)]
        sp = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), 1 << 18))
        got = np.fft.rfftfreq(1 << 18, 1 / r.sr)[sp.argmax()]
        assert abs(1200 * np.log2(got / want)) < 35, (want, got)


def test_a_song_made_with_the_old_drum_machine_keeps_it(song):
    api.track_add("Old", {"type": "synth", "name": "drums", "params": {"kdecay": .1}})
    api.track_add("New", "synth:drums")
    assert dev("Old") == Device("synth", "drums", params={"kdecay": .1}) and dev("New").type == "kit"
    assert "drums" not in api.synths_list()["synths"] and "drums" not in api.library_status()["builtin_synths"]
    assert harmony._is_drums(api.load(None).track("New"))


def test_kits_are_in_the_gear_list():
    kits = {i["id"]: i for i in gear.catalog(kind="instrument")["items"] if i["source"] == "kit"}
    assert set(kits) == {f"kit:{k['id']}" for k in drumkits.kits()}
    assert gear._phrase_for("kit:909") == "drums" and gear._phrase_for("drum:kick-808-trap") == "bass"
    assert all(i["type"] == "Drums / Percussion" and "new" not in i for i in kits.values())


def test_the_picker_hears_a_hit():
    from starlette.testclient import TestClient
    from tunetrack import server
    c = TestClient(server.app, base_url="http://127.0.0.1:7373")
    a = c.get("/api/drum", params={"kit": "909", "slot": "snare", "params": '{"snare.level": -6}'})
    assert a.status_code == 200 and a.content[:4] == b"RIFF" and a.headers["X-Level"] == "-6"
    assert c.get("/api/drum", params={"sound": "hat-909", "variant": "open"}).status_code == 200
    assert c.get("/api/drum", params={"kit": "909", "slot": "snare", "params": '{"snare": "off"}'}).status_code == 204
    assert c.get("/api/drum", params={"kit": "nope", "slot": "snare"}).status_code == 400


def test_the_cache_clears_what_is_no_longer_used(monkeypatch):
    import os
    f = drumkits.hit_file("woodblock" if "woodblock" in drumbook.SOUNDS else "kick-606")
    keep = drumkits.hit_file("kick-909")
    old = time.time() - 40 * 86400
    os.utime(f.parent, (old, old))
    monkeypatch.setattr(drumkits, "KEEP_MB", 0)
    monkeypatch.setattr(drumkits, "_touched", {})
    drumkits._prune()
    assert not f.exists() and keep.exists() and sf.info(str(keep)).samplerate == SR


# ---- a kit over several mixer tracks -----------------------------------------------------------------------------

PIECES = [f"Drums {g}" for g in drumkits.GROUPS]
BEAT = [(36, 0, .2, 110), (42, 0, .1, 80), (46, .5, .4, 100), (42, 1, .1, 90), (38, 1, .2, 110), (39, 1, .2, 100),
        (45, 2, .3, 100), (49, 3, 1, 100), (54, 3.5, .2, 90), (36, 2.5, .2, 100), (38, 3, .2, 60), (38, 3, .2, 100)]


def mixed(backend=None):
    r = engine.Renderer(api.load(None), backend=backend)
    try:
        r.run()
        return r.mix(r.pre)[0], r
    finally:
        r.close()


def test_every_slot_plays_on_one_track():
    slots = [s for g in drumkits.GROUPS.values() for s in g]
    assert sorted(slots) == sorted(drumkits.SLOTS)
    for a in drumkits.GROUPS:  # no note on two tracks
        for b in drumkits.GROUPS:
            assert a == b or not drumkits.group_notes([a]) & drumkits.group_notes([b])


def test_a_new_kit_is_split_like_modo(song):
    made = api.track_add("Drums", "kit:909")["made"]
    p = api.load(None)
    assert [t.name for t in p.tracks] == ["Drums", *PIECES, "Drums Bus"] and sorted(made) == sorted([*PIECES, "Drums Bus"])
    bus = p.track("Drums Bus")
    assert all(t.output == bus.id for t in p.tracks[:-1]) and bus.output == "master"
    assert "made" not in api.track_add("Plain", "kit:909", split=False)
    # another kit keeps the split and the mix
    api.track_update("Drums Kick", volume_db=-4)
    api.track_update("Drums", instrument="kit:trap")
    assert api.load(None).track("Drums Kick").volume_db == -4 and len(api.load(None).tracks) == len(PIECES) + 3


@pytest.mark.parametrize("backend", [None, "worker"])
def test_splitting_does_not_change_the_sound(song, backend):
    api.track_add("Drums", "kit:909", split=False, volume_db=-5, pan=.3)
    api.fx_add("Drums", {"type": "builtin", "name": "compressor", "params": {"threshold": -20, "ratio": 4}})
    api.add_notes("Drums", BEAT)
    before, _ = mixed(backend)
    res = api.track_update("Drums", split=True)
    p = api.load(None)
    assert p.track("Drums Bus").volume_db == -5 and len(p.track("Drums Bus").fx) == 1 and not p.track("Drums").fx
    assert "sounds as it did" in " ".join(res["notes"])
    after, r = mixed(backend)
    assert np.abs(after - before).max() < 2e-3 * np.abs(before).max()
    assert p.track("Drums").id not in r.pre and all(p.track(n).id in r.pre for n in PIECES)
    # a piece that is taken away plays on the kit's own strip again
    api.track_remove("Drums Hat")
    again, r = mixed(backend)
    assert np.abs(again - before).max() < 2e-3 * np.abs(before).max() and p.track("Drums").id in r.pre


def test_an_edit_renders_only_its_piece(song):
    api.track_add("Drums", "kit:909")
    api.add_notes("Drums", BEAT)

    def keys():
        p = api.load(None)
        r = engine.Renderer(p)
        return {t.name: r.key(s) for t in p.tracks if t.kind != "bus" and (s := r.track_spec(t))}
    was = keys()
    assert set(was) == set(PIECES)
    api.add_notes("Drums", [(42, 3.75, .1, 70)])
    now = keys()
    assert {n for n in now if now[n] != was[n]} == {"Drums Hat"}


def test_sends_keys_and_solo_follow_the_pieces(song):
    api.track_add("Verb", kind="bus")
    api.track_add("Drums", "kit:909", split=False)
    api.track_add("Bass", "synth:sub_bass")
    api.track_update("Drums", sends=[{"to": "Verb", "db": -9}])
    api.fx_add("Bass", "builtin:compressor", sidechain="Drums")
    api.track_update("Drums", split=True)
    p = api.load(None)
    assert not p.track("Drums").sends and all(p.track(n).sends[0]["db"] == -9 for n in PIECES)
    assert p.track("Bass").fx[0].sidechain == p.track("Drums Kick").id
    api.add_notes("Drums", BEAT)
    api.track_update("Drums Kick", solo=True)
    p = api.load(None)
    assert set(mixed()[1].pre) >= {p.track("Drums Kick").id} and p.track("Drums Hat").id not in mixed()[1].pre
    api.track_update("Drums", split=False)
    p = api.load(None)
    assert [t.name for t in p.tracks if t.kind == "output"] == [] and p.track("Drums").sends[0]["db"] == -9
    assert p.track("Bass").fx[0].sidechain == p.track("Drums").id


def test_the_engine_gets_each_note_once(song):
    api.track_add("Drums", "kit:909")
    api.add_notes("Drums", BEAT)
    p = api.load(None)
    for tracking in (None, {p.track("Drums").id: {"arm": True}}):
        spec, warnings = live.build_spec(p, tracking=tracking)
        strips = {t["name"]: t for t in spec["tracks"]}
        assert not warnings and strips["Drums"]["source"] is None
        assert all(strips[n]["kind"] == "midi" and strips[n]["source"] for n in PIECES)
        assert all(bool(strips[n]["source"].get("thru")) == bool(tracking) for n in PIECES)
        ons = sum(ev & 0xF0 == 0x90 for n in PIECES for ev in strips[n]["source"]["events"][1::4])
        assert ons == len(BEAT)


@pytest.mark.skipif(not live.engine_runs(), reason="the live engine is not built, or Windows will not start it")
def test_a_split_kit_plays_the_same_live(song, tmp_path):
    api.track_add("Drums", "kit:909", split=False)
    api.add_notes("Drums", BEAT)
    heard = []
    for split in (False, True):
        if split:
            api.track_update("Drums", split=True)
        eng = live.Engine(no_device=True, per_sample=True)
        try:
            assert not eng.load(api.load(None)).get("warnings")
            eng.render(tmp_path / f"{split}.wav", 3 * 48000)
        finally:
            eng.close()
        heard.append(sf.read(tmp_path / f"{split}.wav")[0])
    assert np.abs(heard[0]).max() > .1 and np.abs(heard[1] - heard[0]).max() < 1e-4


def test_a_take_brings_a_split_kit_over(song):
    base = api.load(None).to_json()
    api.track_add("Drums", "kit:909")
    src = api.load(None).to_json()
    dst = {**base, "tracks": [{"id": src["tracks"][0]["id"], "name": "Lead", "kind": "midi"}], "next_id": src["next_id"]}
    doc = takes.merge(base, src, dst)[0]
    kit = next(t for t in doc["tracks"] if t["name"] == "Drums")
    assert [t["feed"]["track"] for t in doc["tracks"] if t.get("feed")] == [kit["id"]] * len(PIECES)
