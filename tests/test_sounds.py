"""Finding sounds by how they sound: what the meter measures, the words, the search, favourites, presets, the scan."""
import json
from types import SimpleNamespace

import numpy as np
import pytest

from tunetrack import api, config, gear, live, plugins, soundmeter, sounds, synths

SR = 48000
STEP = 1 / SR


def _play(voice, stereo=False):
    """The meter's test played by voice(frequency, times) -> samples."""
    notes, length = soundmeter.plan()
    x = np.zeros((2, int(length * SR)), dtype=np.float32)
    for k, s, d in notes:
        a, n = int(s * SR), int(d * SR)
        got = voice(440 * 2 ** ((k - 69) / 12), np.arange(n) * STEP)
        x[:, a:a + n] += got if stereo else np.stack([got, got])
    return soundmeter.measure(x, SR, notes)


def _saw(f, t, top=6000):
    return 0.1 * sum(np.sin(2 * np.pi * f * h * t) / h for h in range(1, max(2, int(top / f))))


# ---- the meter ---------------------------------------------------------------------------------------------------

def test_the_meter_tells_a_still_tone_from_ones_that_move():
    still = _play(_saw)
    assert max(still["slow"], still["pulse"], still["fast"]) < 0.3 and still["lasts_s"] == soundmeter.HOLD
    assert still["width"] < 0.01 and still["air"] < 0.1 and still["offset"] == 0
    trem = _play(lambda f, t: _saw(f, t) * (1 + 0.5 * np.sin(2 * np.pi * 5 * t)))
    assert trem["fast"] > 3 > trem["slow"] and trem["rate_hz"] == pytest.approx(5, abs=0.2)
    drift = _play(lambda f, t: _saw(f, t) * (1 + 0.6 * np.sin(2 * np.pi * 0.2 * t)))
    assert drift["slow"] > 3 > drift["fast"] and drift["rate_hz"] < 0.4


def test_the_meter_tells_bright_from_dark_airy_from_pure_and_a_pluck_from_a_pad():
    assert _play(_saw)["bright_hz"] > _play(lambda f, t: _saw(f, t, 900))["bright_hz"]
    rng = np.random.default_rng(1)
    noise = _play(lambda f, t: 0.1 * rng.standard_normal((2, len(t))), stereo=True)
    assert noise["air"] > 0.7 and noise["width"] > 0.4
    pluck = _play(lambda f, t: _saw(f, t) * np.exp(-6 * t))
    assert pluck["lasts_s"] < 2 and pluck["attack_s"] < 0.05
    assert _play(lambda f, t: _saw(f, t) * np.minimum(t / 2, 1))["attack_s"] > 0.8
    assert _play(lambda f, t: _saw(2 * f, t))["offset"] == 12
    assert _play(lambda f, t: 0 * t) == {"silent": True}


def test_a_sound_that_only_plays_high_says_which_note_to_try():
    got = _play(lambda f, t: _saw(f, t) * (f > 900))
    assert got["silent"] and got["try"] in (84, 96)


# ---- the words ---------------------------------------------------------------------------------------------------

def _asked(text):
    got, names = sounds.words(text)
    return {a: (round(v, 2), w) for a, v, w in got}, names


def test_words_become_what_is_wanted_of_the_figures():
    asked, names = _asked("very dark, wide, slowly moving pad with a long tail that leaves room for the bass")
    assert asked == {"bright": (0, 1.6), "width": (1, 1), "slow": (1, 1), "ring": (1, 1), "low": (0, 1)}
    assert names == ["pad"]
    assert _asked("not airy")[0] == {"air": (0, 1)} and _asked("not too bright")[0] == {"bright": (0, 1)}
    assert _asked("slightly bright")[0] == {"bright": (0.75, 1)}
    assert _asked("slow attack")[0] == {"attack": (1, 1)}
    assert _asked("brass section") == ({}, ["brass", "section"])
    assert _asked("") == ({}, [])


# ---- finding -----------------------------------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def look_again():
    sounds._listed.clear()
    yield
    sounds._listed.clear()


def _figures(**kw):
    f = {"root": 60, "level_db": -18.0, "attack_s": 0.0, "lasts_s": 16.0, "ring_s": 0.3, "bright_hz": 800, "air": 0.1,
         "width": 0.1, "low_pct": 5, "bands": [-60, -60, -40, -6, 0, -10, -20, -40, -60, -60], "slow": 0.2, "pulse": 0.2,
         "fast": 0.2, "rate_hz": None, "notes": 0.0, "offset": 0, "range": [24, 96]}
    return {**f, **kw}


LOW = [-20, 0, 0, -10, -30, -40, -60, -60, -60, -60]
HIGH = [-60, -60, -60, -60, -40, -20, -5, 0, -5, -20]
POOL = {
    "patch:drift": ("Drift Pad", ["pads"], _figures(bright_hz=300, width=.4, slow=5, attack_s=1.2, ring_s=6)),
    "patch:glass": ("Glass Pad", ["pads"], _figures(bright_hz=2500, width=.35, slow=3, ring_s=5, bands=HIGH, air=.4)),
    "patch:sub": ("Sub Bass", ["bass"], _figures(bright_hz=90, width=0, low_pct=95, bands=LOW, range=[24, 48])),
    "patch:bell": ("Bell", ["bells"], _figures(bright_hz=1800, lasts_s=1.5, ring_s=2, width=.2)),
    "patch:arp": ("Arp Pad", ["pads"], _figures(bright_hz=320, width=.4, slow=5, attack_s=1, ring_s=6, notes=.6)),
    "patch:organ": ("Organ", ["keys"], _figures(bright_hz=700)),
}


@pytest.fixture()
def pool(monkeypatch):
    its = [{"id": i, "source": "patch", "name": n, "by": "Surge XT", "tags": t} for i, (n, t, _f) in POOL.items()]
    monkeypatch.setattr(sounds, "items", lambda: its)
    for f in ("sounds.sqlite3", "favourites.json"):
        (config.HOME / f).unlink(missing_ok=True)
    sounds._keep([(i["id"], sounds._stamp(i), POOL[i["id"]][2]) for i in its])
    yield its
    for f in ("sounds.sqlite3", "favourites.json"):
        (config.HOME / f).unlink(missing_ok=True)


def _ids(r):
    return [s["id"] for s in r["sounds"]]


def test_find_by_words_names_and_notes(pool):
    r = sounds.find("dark, wide, slowly moving, long tail")
    assert _ids(r)[0] == "patch:drift" and "note" not in r
    assert _ids(r).index("patch:arp") > 0                            # it plays a sequence nobody asked for
    assert _ids(sounds.find("arpeggiated pad"))[0] == "patch:arp"
    assert _ids(sounds.find("bright pad"))[0] == "patch:glass" and len(_ids(sounds.find("bright pads"))) == 3
    assert sounds.find("warm flurble")["ignored"] == ["flurble"]
    assert "patch:sub" not in _ids(sounds.find("", plays="C5-G5")) and len(_ids(sounds.find("", count=2))) == 2


def test_a_slow_sound_has_no_range_and_drums_wait_to_be_asked_for(pool, monkeypatch):
    have = sounds._measured()
    slow = {**have["patch:drift"][1], "range": [60, 60]}  # too slow for the test's short notes
    tick = {**have["patch:sub"][1], "bright_hz": 9000}
    monkeypatch.setattr(sounds, "_measured", lambda: {**have, "patch:drift": ("", slow), "preset:x/hat": ("", tick)})
    every = [*sounds._all(), {"id": "preset:x/hat", "source": "preset", "name": "Tick", "by": "x", "tags": ["Drums"]}]
    monkeypatch.setattr(sounds, "_all", lambda fresh=False: every)
    row = next(r for r in sounds.find("pad", plays="C2-G5")["sounds"] if r["id"] == "patch:drift")
    assert "range" not in row
    assert "preset:x/hat" not in _ids(sounds.find("very bright"))
    assert _ids(sounds.find("drums")) == ["preset:x/hat"]
    every.append({**every[-1], "id": "preset:x/hat2", "name": "Tock"})
    monkeypatch.setattr(sounds, "_measured", lambda: {**have, "preset:x/hat": ("", tick),
                                                      "preset:x/hat2": ("", {**tick, "bright_hz": 8000})})
    assert "preset:x/hat" in _ids(sounds.find(like="preset:x/hat2"))


def test_find_something_like_this_but_different(pool):
    r = sounds.find(like="patch:drift")
    assert "patch:drift" not in _ids(r) and _ids(r)[0] == "patch:arp" and r["like"].startswith("very dark")
    assert _ids(r).index("patch:glass") > 1
    brighter = _ids(sounds.find("much brighter", like="patch:drift"))
    assert "patch:glass" in brighter and not {"patch:arp", "patch:sub"} & set(brighter)
    with pytest.raises(KeyError):
        sounds.find(like="patch:nothing")


def test_find_what_fits_beside_a_part_and_a_set_that_keeps_apart(pool):
    assert _ids(sounds.find(beside=["patch:sub"]))[-1] == "patch:sub"
    trio = _ids(sounds.find(together=3))
    assert len(trio) == 3 and {"patch:sub", "patch:glass"} <= set(trio)


def test_favourites_lead_and_filter(pool):
    assert _ids(sounds.find("dark wide pad"))[0] == "patch:drift"
    sounds.favourite("patch:organ")
    assert _ids(sounds.find(only_favourites=True)) == ["patch:organ"]
    assert sounds.find("")["sounds"][0] == {**sounds.find("")["sounds"][0], "id": "patch:organ", "favourite": True}
    assert _ids(sounds.find("dark wide pad"))[0] == "patch:drift"     # taste leans, it does not decide
    assert sounds.favourite("patch:organ", False) == {"favourites": []}
    with pytest.raises(KeyError):
        sounds.favourite("synth:nothing")


def test_nothing_measured_says_how_to_start(pool):
    (config.HOME / "sounds.sqlite3").unlink()
    assert "scan" in sounds.find("dark")["note"]


def test_a_sound_that_changed_is_measured_again(pool):
    assert sounds.scan_state() == {"sounds": 6, "to_scan": 0, "scanning": False}
    pool[0]["key"] = "other settings"
    assert sounds.scan_state()["to_scan"] == 1


# ---- presets nobody imported ----------------------------------------------------------------------------------------

@pytest.fixture()
def preset(tmp_path, monkeypatch):
    chunk = b"sub3 a sound"
    f = tmp_path / "patches_factory" / "Pads" / "Ghost.fxp"
    f.parent.mkdir(parents=True)
    f.write_bytes((b"CcnK" + b"\0" * 4 + b"FPCh").ljust(56, b"\0") + len(chunk).to_bytes(4, "big") + chunk)
    (tmp_path / "patches_factory" / "Templates").mkdir()
    (tmp_path / "patches_factory" / "Templates" / "Init.fxp").write_bytes(f.read_bytes())
    monkeypatch.setattr(sounds, "preset_roots", lambda: {"Surge XT": [tmp_path / "patches_factory"]})
    (config.HOME / "favourites.json").unlink(missing_ok=True)
    yield "preset:Surge XT/patches_factory/Pads/Ghost"
    plugins.patch_path("surge-xt-pads-ghost").unlink(missing_ok=True)
    (config.PATCH_DIR / "surge-xt-pads-ghost.state").unlink(missing_ok=True)
    (config.HOME / "favourites.json").unlink(missing_ok=True)


def test_a_preset_becomes_a_patch_when_it_is_used_and_not_before(preset):
    assert [i["id"] for i in sounds.items() if i["source"] == "preset"] == [preset]
    sounds.favourite(preset)
    assert next(i for i in gear.catalog()["items"] if i["id"] == preset)["favourite"]
    heard = gear.audition_project(preset).tracks[0].instrument
    assert heard.state and not heard.patch and not plugins.patch_path("surge-xt-pads-ghost").exists()
    dev = api.parse_device(preset)
    assert dev.patch == "surge-xt-pads-ghost" and plugins.get_patch(dev.patch)["tags"] == ["pads"]
    assert api.parse_device(preset).patch == dev.patch                # the same one again, not a copy
    assert sounds.favourites() == ["patch:surge-xt-pads-ghost"]
    assert not [i for i in sounds.items() if i["source"] == "preset"]  # it is listed once, as the patch


def test_a_preset_id_cannot_leave_its_folder(preset, tmp_path):
    (tmp_path / "out.fxp").write_bytes(b"x")
    for bad in ("preset:Surge XT/patches_factory/../out", "preset:Surge XT/out", "preset:Other/patches_factory/Pads/Ghost"):
        with pytest.raises(KeyError):
            sounds.preset_device(bad)


# ---- the scan -------------------------------------------------------------------------------------------------------

def test_a_plugin_that_crashes_costs_only_itself(monkeypatch, tmp_path):
    import soundfile as sf
    started = []

    class Engine:
        def __init__(self, **_kw):
            started.append(self)
            self.proc = SimpleNamespace(pid=0, kill=lambda: None)

        def alive(self):
            return True

        def load(self, p):
            self.p = p
            return {}

        def call(self, _cmd, taps=None, length=0, **_kw):
            if any(t.name == "bell" for t in self.p.tracks):
                raise RuntimeError("the engine stopped")
            t = np.arange(length) * STEP
            for f in taps.values():
                sf.write(f, np.stack([_saw(262, t)] * 2, axis=1), SR)

        def close(self):
            pass

    monkeypatch.setattr(live, "Engine", Engine)
    monkeypatch.setattr(sounds, "lower_priority", lambda pid=None: None)
    lab = sounds._Scanner(1)
    lab.dir = tmp_path
    batch = [{"id": f"synth:{n}", "source": "synth", "name": n, "by": "built-in", "tags": []} for n in ("pad", "bell", "organ")]
    pad, bell, organ = lab.play(batch)
    assert "stopped" in bell["error"] and "bands" in pad and "bands" in organ and len(started) > 1
    assert not list(tmp_path.glob("*.wav"))


@pytest.mark.skipif(not live.engine_runs(), reason="the live engine is not built, or Windows will not start it (engine/README.md)")
def test_scanning_the_built_in_synths(monkeypatch):
    monkeypatch.setattr(synths, "SYNTHS", {k: synths.SYNTHS[k] for k in ("dark_pad", "pluck", "sub_bass")})
    monkeypatch.setattr(sounds, "preset_roots", dict)
    monkeypatch.setattr(plugins, "list_patches", lambda *a, **k: [])  # other tests leave theirs
    (config.HOME / "sounds.sqlite3").unlink(missing_ok=True)
    try:
        said = []
        assert sounds.scan("synth", progress=said.append)["to_scan"] == 0 and said
        got = {i: f for i, (_s, f) in sounds._measured().items()}
        assert got["synth:dark_pad"]["ring_s"] > got["synth:pluck"]["ring_s"]
        assert got["synth:sub_bass"]["width"] < 0.05 and got["synth:pluck"]["lasts_s"] < 4
        assert _ids(sounds.find("dark, slow attack, long tail"))[0] == "synth:dark_pad"
        assert json.loads(json.dumps(sounds.find("dark")))            # plain values an agent can be sent
        assert not (config.HOME / "sound-scan").exists()
    finally:
        (config.HOME / "sounds.sqlite3").unlink(missing_ok=True)


def test_the_studio_and_the_agents_can_ask(pool):
    assert api.sounds_find("dark wide")["sounds"] and api.sounds_scan()["to_scan"] == 0
    assert api.sounds_about("patch:bell")["sound"].startswith("bright")
    with pytest.raises(ValueError):
        api.sounds_scan("everything")


def test_an_sfz_range_ends_where_its_file_does(tmp_path):
    f = tmp_path / "erhu.sfz"
    f.write_text("<region> lokey=62 hikey=81 pitch_keycenter=69 sample=*sine\n")
    assert sounds._to_file_limits({"root": 72, "range": [72, 72]}, f)["range"] == [62, 81]
    slow = sounds._to_file_limits({"root": 72, "range": [72, 72], "attack_s": 0.95}, f)
    assert sounds._reach(slow) == [62, 81]
    f.write_text("<region> lokey=40 hikey=90 pitch_keycenter=69 sample=*sine\n")
    assert sounds._to_file_limits({"root": 60, "range": [60, 84]}, f)["range"] == [60, 90]  # C3 was not heard
