import json
from pathlib import Path

import numpy as np
import pytest

from tunetrack import api, listening
from tunetrack.model import Project

SR = 48000


def _tone(f0: float, secs: float = 0.6, partials: int = 6) -> np.ndarray:
    t = np.arange(int(secs * SR)) / SR
    return sum(np.sin(2 * np.pi * f0 * k * t) / k for k in range(1, partials + 1)).astype(np.float32)


def _noise_hit(lo: float, tau: float, secs: float = 3.0, seed: int = 0) -> np.ndarray:
    from scipy.signal import butter, sosfilt
    rng = np.random.default_rng(seed)
    n = int(secs * SR)
    x = sosfilt(butter(4, lo, "highpass", fs=SR, output="sos"), rng.standard_normal(n))
    return (x * np.exp(-np.arange(n) / (tau * SR))).astype(np.float32)


# ---- probe measurements -------------------------------------------------------------------------------------------

def test_pitch_offset_reads_tuning_and_octaves():
    a3 = _tone(220.0)  # MIDI 57
    assert listening.pitch_offset(a3, SR, 57) == 0
    assert listening.pitch_offset(a3, SR, 55) == 2  # written G3, sounds A3
    assert listening.pitch_offset(a3, SR, 69) == -12  # written A4, sounds an octave lower
    assert listening.pitch_offset(a3, SR, 45) == 12  # written A2, nothing at 110 Hz


def test_pitch_offset_ignores_the_previous_notes_tail():
    tail = 3 * _tone(196.0)  # a louder G3 still ringing
    note = _tone(220.0) + 0.6 * tail
    assert listening.pitch_offset(note, SR, 57, pre=tail) == 0


def test_drum_classes():
    n = int(3 * SR)
    t = np.arange(n) / SR
    kick = (np.sin(2 * np.pi * 55 * t) * np.exp(-t / 0.3)).astype(np.float32)
    click = np.zeros(n, np.float32)
    click[:480] = np.sin(2 * np.pi * 2000 * t[:480])
    assert listening.drum_class(kick, SR)[0] == "kick"
    assert listening.drum_class(_noise_hit(7000, 0.05), SR)[0] == "hat"
    assert listening.drum_class(_noise_hit(4000, 0.6), SR)[0] == "cymbal"
    assert listening.drum_class(click, SR)[0] == "click"


# ---- mix measurements ---------------------------------------------------------------------------------------------

def test_masking_finds_a_buried_lead_and_a_low_end_clash():
    secs = 4
    t = np.arange(secs * SR) / SR
    rng = np.random.default_rng(1)
    from scipy.signal import butter, sosfilt
    band = sosfilt(butter(4, [700, 1400], "bandpass", fs=SR, output="sos"), rng.standard_normal(len(t)))
    sources = {
        "Lead": 0.01 * np.sin(2 * np.pi * 1000 * t),
        "Pad": 0.5 * band,
        "Kick": 0.4 * np.sin(2 * np.pi * 60 * t),
        "Bass": 0.4 * np.sin(2 * np.pi * 65 * t),
    }
    spectra = {k: listening.Spectrum(v.astype(np.float32), SR) for k, v in sources.items()}
    frames = len(spectra["Lead"].times)
    tracks, pairs, warns = listening.masking(spectra, set(), {"Lead"}, np.ones(frames, int), np.ones(frames, bool))
    assert tracks["Lead"]["vs_rest_db"] < -10 and tracks["Lead"]["covered_by"] == "Pad"
    assert any("'Lead' (lead)" in w for w in warns)
    assert any(set(p["tracks"]) == {"Kick", "Bass"} and p["band"] == "63 Hz" for p in pairs)


def test_section_spans_and_contrast():
    p = Project(name="x", markers=[{"at": 8.0, "name": "A"}, {"at": 40.0, "name": "B"}, {"at": 72.0, "name": "A2"}])
    spans = listening.section_spans(p, 104.0)
    assert [s[0] for s in spans] == ["Start", "A", "B", "A2"]
    assert listening.section_spans(p, 64.0, section_bars=8) == [("bars 1-8", 0.0, 32.0), ("bars 9-16", 32.0, 64.0)]

    def sec(name):
        return {"name": name, "lufs": -18.0, "brightness_hz": 2000, "notes_per_bar": 12.0, "_beats": 32.0,
                "_active": {"Lead", "Pad"}}
    assert listening.contrast_warnings([sec("A"), sec("B")], 4.0)
    assert not listening.contrast_warnings([sec("A - Theme"), sec("A' - Again")], 4.0)
    louder = {**sec("B"), "lufs": -15.0}
    assert not listening.contrast_warnings([sec("A"), louder], 4.0)


# ---- end to end -----------------------------------------------------------------------------------------------------

@pytest.fixture()
def song(tmp_path):
    api.project_new("Listen Song", folder=str(tmp_path / "song"), tempo=120, key="A minor")
    api.markers(add=[{"at": "1:1", "name": "A"}, {"at": "3:1", "name": "B"}])
    api.track_add("Lead", "synth:lead", role="lead", volume_db=-6)
    api.track_add("Bass", "synth:sub_bass", role="bass", volume_db=-8)
    api.track_add("Drums", {"type": "synth", "name": "drums"}, role="drums")
    api.write("Lead", "A4:q!mf C5 E5 D5 | C5:h A4:h | E5:q G5 A5 G5 | E5:w", at="1:1")
    api.write("Bass", "A2:h A2 | F2:h G2 | A2:h A2 | E2:w", at="1:1")
    api.drums("Drums", {"kick": "x...x...x...x...", "hat": "..x...x...x...x."}, at="1:1", bars=4)
    api.add_notes("Drums", [[49, "3:1", 0.25, 110]])  # a crash written as a 16th (choked in per-sample mode)
    return tmp_path


def _per_sample(monkeypatch, on: bool) -> None:
    from tunetrack import config
    real = config.load_config
    monkeypatch.setattr(config, "load_config", lambda: {**real(), "synth_per_sample": on})


def test_listen_end_to_end(song, monkeypatch):
    # per-sample synths free a releasing voice at its first near-silent sample, so the old drum synth chokes the
    # crash at its note-off: a stand-in for a sampled kit that really does stop there
    _per_sample(monkeypatch, True)
    rep = api.listen()
    assert [s["name"] for s in rep["sections"]] == ["A", "B"]
    assert len(rep["bar_lufs"]) == 4 and all(v is not None for v in rep["bar_lufs"])
    assert {"Lead", "Bass", "Drums"} <= set(rep["masking"]["tracks"])
    lead = rep["verify"]["Lead"]
    assert lead["probe"]["pitches_probed"] == 6 and "silent_pitches" not in lead and "sounds_transposed" not in lead
    notes = rep["verify"]["Drums"]["drum_notes"]
    assert any(n.startswith("C2 (36) kick: low thump") for n in notes)
    assert any("('crash') stops when its note ends" in w for w in rep["warnings"])
    assert not [w for w in rep["warnings"] if "make no sound" in w or "failed" in w]
    assert (Path(api.load().path) / "renders" / "listen.json").exists()
    # second run comes from the caches
    assert api.listen()["verify"]["Lead"]["probe"]["rendered"] == "cached"


def test_a_built_in_crash_rings_past_a_short_note(song, monkeypatch):
    _per_sample(monkeypatch, False)  # the default since 2026-11-16: releases ring out
    rep = api.listen()
    assert not any("('crash') stops when its note ends" in w for w in rep["warnings"])


def test_listen_compares_with_a_reference(song):
    mix = api.render(out=str(song / "ref.wav"))["files"][0]
    rep = api.listen(reference=mix, probe=False)
    ref = rep["reference"]
    assert ref["reference"]["lufs"] == pytest.approx(-16.0, abs=1.5)
    assert abs(ref["this_mix"]["brightness_hz"] - ref["reference"]["brightness_hz"]) < 0.25 * ref["reference"]["brightness_hz"]
    assert not [d for d in ref["differences"] if "band balance" in d or "darker" in d or "brighter" in d]
    assert "verify" in rep and "probe" not in rep["verify"].get("Lead", {})


def test_listen_for_a_bar_range_reports_only_those_bars(song):
    whole = api.listen(probe=False)
    n = len(whole["bar_lufs"])
    assert n >= 4 and "energy_arc" in whole
    part = api.listen(probe=False, start="2:1", end="4:1", section_bars=1)
    assert part["bars"] == "2-3" and part["bar_lufs"] == whole["bar_lufs"][1:3]
    assert [s["bars"] for s in part["sections"]] == ["2-2", "3-3"]
    assert "energy_arc" not in part  # a block per bar already says each bar's level
    assert len(json.dumps(part)) < len(json.dumps(api.listen(probe=False, section_bars=1)))
    with pytest.raises(ValueError):
        api.listen(probe=False, start="4:1", end="2:1")



# ---- verify: bars with notes but no sound -------------------------------------------------------------------------

def _slow_horn(p: Project, notes: list, attack: float = 0.08) -> np.ndarray:
    """Pre-fader audio of a slow-attack part: each note sounds `attack` s after its onset, for its length."""
    tm = p.tempo_map()
    out = np.zeros((2, int(tm.sec(40) * SR)), np.float32)
    for n in notes:
        a, e = int((tm.sec(n.start) + attack) * SR), int(tm.sec(n.start + n.dur) * SR)
        out[:, a:e] = 0.3 * _tone(220.0, (e - a) / SR)
    return out


def test_a_late_pickup_on_a_slow_instrument_is_not_called_silent():
    # seen live: one horn note humanised to 22 ms before the next bar read as "bar 20 has notes but no sound"
    from tunetrack.model import Clip, Note, Track
    p = Project(name="v", tempo=120)
    notes = [Note(57, b * 4.0, 2.0) for b in range(8)] + [Note(57, 8 * 4.0 - 0.045, 1.0)]
    t = Track(id="t1", name="Horns", clips=[Clip(id="c1", start=0, length=40, notes=notes)])
    out, warns = listening.verify_track(p, t, _slow_horn(p, notes), None)
    assert "bars_without_sound" not in out and not warns


def test_a_bar_that_really_makes_no_sound_is_still_found():
    from tunetrack.model import Clip, Note, Track
    p = Project(name="v", tempo=120)
    notes = [Note(57, b * 4.0, 2.0) for b in range(8)]
    pre = _slow_horn(p, [n for n in notes if n.start != 12.0])  # bar 4 is written but silent (CC1 at 0, say)
    t = Track(id="t1", name="Horns", clips=[Clip(id="c1", start=0, length=40, notes=notes)])
    out, _ = listening.verify_track(p, t, pre, None)
    assert out["bars_without_sound"] == "4"


# ---- leads, dynamics, tonal balance by style ------------------------------------------------------------------------

def test_leads_are_named_or_inferred_from_the_notes(tmp_path):
    api.project_new("Leads", folder=str(tmp_path / "p"), tempo=120, key="C major")
    api.track_add("Violin I", "synth:lead", role="violin")
    api.track_add("Strings", "synth:pad", role="viola")
    api.track_add("Cello", "synth:pad", role="cello")
    api.write("Violin I", "E5:q G5 A5 G5 | E5:q D5 C5 D5 | E5:w", at="1:1")
    api.write("Strings", "(C4 E4 G4):w | (D4 F4 A4):w | (C4 E4 G4):w", at="1:1")
    api.write("Cello", "C3:q E3 G3 E3 | D3:q F3 A3 F3 | C3:w", at="1:1")
    assert listening.find_leads(api.load()) == ({"Violin I"}, "inferred")
    api.track_update("Cello", role="cello lead")
    assert listening.find_leads(api.load()) == ({"Cello"}, "named")


def test_dynamics_flags_squashed_drums_and_a_part_that_jumps_out():
    t = np.arange(8 * SR) / SR
    steady = 0.1 * np.sin(2 * np.pi * 440 * t)
    jumpy = steady.copy()
    jumpy[int(4 * SR):int(4.4 * SR)] *= 8  # one note ~18 dB over the rest
    hits = np.zeros_like(t)
    for k in range(16):  # a hit every half second, then clipped flat
        a = int(k * 0.5 * SR)
        hits[a:a + int(0.2 * SR)] = np.sin(2 * np.pi * 60 * t[:int(0.2 * SR)])
    squashed = np.clip(3 * hits, -0.3, 0.3) + 0.25 * np.sign(hits)
    sigs = {n: np.stack([x, x]).astype(np.float32) for n, x in
            {"Pad": steady, "Lead": jumpy, "Kick": squashed}.items()}
    dyn, warns = listening.dynamics(sigs, SR, {"Kick"}, lambda secs: (np.asarray(secs) // 2).astype(int) + 1)
    assert "jumps" not in dyn["Pad"] and dyn["Lead"]["jumps"] == "3"
    assert any("'Lead' jumps" in w and "bars 3" in w for w in warns)
    assert dyn["Kick"]["crest_db"] < listening.SQUASHED_CREST and any("'Kick'" in w for w in warns)
    assert not any("'Pad'" in w for w in warns)


def test_band_warnings_move_with_the_style():
    from tunetrack import analysis
    t = np.arange(4 * SR) / SR
    dark = (0.3 * np.sin(2 * np.pi * 300 * t) + 0.3 * np.sin(2 * np.pi * 900 * t)
            + 0.06 * np.sin(2 * np.pi * 3000 * t)).astype(np.float32)
    audio = np.stack([dark, dark])
    assert any("dull" in w for w in analysis.audio_report(audio, SR)["warnings"])
    assert not any("dull" in w for w in analysis.audio_report(audio, SR, "lofi")["warnings"])
    assert not any("dull" in w for w in analysis.audio_report(audio, SR, "rock", "lofi")["warnings"])  # a blend
    assert analysis.tonal_limits("lofi", "rock")["harsh"] == analysis.TONAL["harsh"]  # the wider of the two
    assert analysis.tonal_limits("lofi")["harsh"] == analysis.TONAL_BY_STYLE["lofi"]["harsh"]


def test_the_briefs_reference_file_is_compared_by_default(song):
    mix = api.render(out=str(song / "ref.wav"))["files"][0]
    with pytest.raises(ValueError):
        api.project_set(brief={"reference_file": str(song / "missing.wav")})
    api.project_set(brief={"reference_file": mix})
    rep = api.listen(probe=False)
    assert rep["reference"]["file"] == mix
    assert rep["leads"] == ["Lead"] and {"Lead", "Bass", "Drums"} <= set(rep["dynamics"])


def test_render_warns_when_a_track_or_bus_peaks_over_0_dbfs():
    from tunetrack import engine
    from tunetrack.model import Track
    p = Project(name="Overs")
    p.tracks = [Track("t1", "Lead"), Track("t2", "Pad"), Track("b1", "Verb", kind="bus")]
    one = np.ones((2, 100), np.float32)
    pre = {"t1": 1.5 * one, "t2": 0.5 * one}
    post = {"t1": 1.5 * one, "t2": 1.2 * one, "b1": 0.5 * one}
    warns = engine.over_warnings(p, pre, post)
    assert len(warns) == 2
    assert "'Lead' peaks at +3.5 dBFS out of its instrument and inserts" in warns[0]
    assert "'Pad' peaks at +1.6 dBFS after its fader" in warns[1]


def test_a_hot_fader_shows_in_the_render_warnings(song):
    api.track_update("Lead", volume_db=24)
    rep = api.render(normalize=True)
    assert any("track 'Lead' peaks at" in w and "after its fader" in w for w in rep["warnings"])
    assert not any("'Bass' peaks at" in w for w in rep["warnings"])
